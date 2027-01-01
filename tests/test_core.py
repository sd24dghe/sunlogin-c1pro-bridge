from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from c1pro_bridge import app


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_jwt(exp: int) -> str:
    header = _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"exp": exp}).encode())
    return f"{header}.{payload}.signature"


class CoreTests(unittest.TestCase):
    def test_plug_key_format(self) -> None:
        params = app.plug_params("SN123", "get_plug_status")
        raw = f"SN123{app.PLUGIN_SCHEMA}{params['time']}".encode("ascii")
        self.assertEqual(params["key"], hashlib.md5(raw).hexdigest())
        self.assertEqual(params["sn"], "SN123")

    def test_relay_state(self) -> None:
        self.assertEqual(
            app.relay_state({"response": [{"index": 0, "status": 1}]}), 1
        )
        self.assertEqual(
            app.relay_state({"response": [{"index": 0, "status": 0}]}), 0
        )
        self.assertIsNone(app.relay_state({"response": []}))

    def test_error_from(self) -> None:
        self.assertEqual(app.error_from({"error": "boom"}, "fallback"), "error=boom")
        self.assertEqual(app.error_from({"code": 7}, "fallback"), "code=7")
        self.assertEqual(app.error_from(None, "fallback"), "fallback")
        # Success payloads must not be converted into errors.
        self.assertEqual(app.error_from({"result": 1}, "fallback"), "fallback")
        self.assertEqual(app.error_from({"code": 0, "access_token": "x"}, "fallback"), "fallback")
        self.assertEqual(app.error_from({"message": "success"}, "fallback"), "fallback")
        self.assertEqual(app.error_from({"result": 0}, "fallback"), "result=0")
        self.assertEqual(app.error_from({"message": "boom"}, "fallback"), "message=boom")

    def test_response_message_success_is_not_result_one(self) -> None:
        self.assertNotEqual(app.response_message(True, {"result": 1}, ""), "result=1")
        self.assertEqual(app.response_message(True, {"result": 1}, ""), "unknown_error")
        self.assertEqual(app.response_message(True, {"result": 0}, ""), "result=0")
        self.assertEqual(
            app.response_message(False, None, "network=TimeoutError"),
            "network=TimeoutError",
        )

    def test_select_device(self) -> None:
        devices = [
            {"sn": "SN1234", "model": "C1Pro", "name": "Plug A"},
            {"sn": "SN5678", "model": "C1Pro", "name": "Plug B"},
        ]
        self.assertEqual(app.select_device(devices, "SN5678", None)["sn"], "SN5678")
        self.assertEqual(app.select_device(devices, None, "plug a")["sn"], "SN1234")
        with self.assertRaises(app.ControlError) as ctx:
            app.select_device(devices, None, None)
        self.assertIn("multiple_devices", str(ctx.exception))
        with self.assertRaises(app.ControlError) as ctx:
            app.select_device(devices, None, "missing")
        self.assertIn("c1pro_not_found", str(ctx.exception))
        with self.assertRaises(app.ControlError) as ctx:
            app.select_device(devices, "SN0000", None)
        self.assertIn("sn_not_in_account", str(ctx.exception))

    def test_auth_error_markers(self) -> None:
        self.assertTrue(app._auth_error(None, "http=401"))
        self.assertTrue(app._auth_error(None, "http=403"))
        self.assertTrue(app._auth_error({"error": "token_expired"}, "error=token_expired"))
        self.assertTrue(app._auth_error({"error": "lt/new_device_alert"}, ""))
        self.assertTrue(app._auth_error({"code": 401}, ""))
        self.assertFalse(app._auth_error({"response": [{"index": 0, "status": 1}]}, ""))
        self.assertFalse(app._auth_error({"result": 1, "message": "token expired"}, ""))
        self.assertFalse(app._auth_error(None, "network=TimeoutError: token expired"))
        self.assertFalse(app._auth_error({"error": "socket timeout while talking to token service"}, ""))

    def test_file_store_permissions_and_atomic_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.update(
                {
                    "username": "user",
                    "password": "pass",
                    "access_token": "token-value",
                    "refresh_token": "refresh-value",
                }
            )
            self.assertEqual(store.get("access_token"), "token-value")
            path = Path(tmp) / "credentials.json"
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["access_token"], "token-value")

            store.update({"refresh_token": ""})
            self.assertEqual(store.get("refresh_token"), "")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("refresh_token", data)

            store.set("access_token", "")
            self.assertEqual(store.get("access_token"), "")
            store.clear()
            self.assertEqual(store.get("username"), "")
            self.assertEqual(store.get("password"), "")

    def test_login_tokens_hashes_password(self) -> None:
        captured: dict[str, object] = {}

        def fake_request(
            method: str,
            url: str,
            timeout: float,
            headers: dict[str, str] | None = None,
            params: dict[str, object] | None = None,
            body: dict[str, object] | None = None,
        ) -> tuple[bool, dict[str, str], str]:
            captured.update({"method": method, "url": url, "body": body})
            return True, {"access_token": "a", "refresh_token": "r"}, ""

        with mock.patch.object(app, "request_json", fake_request):
            tokens = app.login_tokens("user", "pw", 6.0)
        self.assertEqual(tokens, {"access_token": "a", "refresh_token": "r"})
        self.assertEqual(captured["method"], "POST")
        body = captured["body"]
        assert isinstance(body, dict)
        self.assertEqual(body["loginname"], "user")
        self.assertEqual(body["password"], hashlib.md5(b"pw").hexdigest())

    def test_refresh_tokens_new_device_retry(self) -> None:
        calls = 0

        def fake_request(*_args: object, **_kwargs: object):
            nonlocal calls
            calls += 1
            if calls == 1:
                return False, {"error": "lt/new_device_alert"}, "error=lt/new_device_alert"
            return True, {"access_token": "new", "refresh_token": "new-r"}, ""

        with mock.patch.object(app, "request_json", fake_request), mock.patch.object(
            app, "grant_new_client"
        ) as grant:
            tokens = app.refresh_tokens("old", "old-r", 6.0)
        self.assertEqual(tokens, {"access_token": "new", "refresh_token": "new-r"})
        grant.assert_called_once_with("old", 6.0)
        self.assertEqual(calls, 2)

    def test_bridge_devices_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = app.BridgeState(
                app.CredentialStore(tmp, use_keychain=False),
                match=None,
                sn=None,
                timeout=6.0,
                qr_port=8789,
            )
            state.token = "token"
            state.sn = "SN1234"
            state.model = "C1Pro"
            raw = [
                {
                    "sn": "SN1234",
                    "model": "C1Pro-BLE-V3",
                    "name": "NAS plug",
                    "outletcount": 1,
                    "owner_id": "private",
                },
                {"sn": "SN9999", "name": "Other", "outletcount": "2"},
            ]
            with mock.patch.object(app, "smartplugs", return_value=raw):
                devices = state.devices()
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0]["sn"], "SN1234")
        self.assertTrue(devices[0]["selected"])
        self.assertEqual(devices[0]["outletcount"], 1)
        self.assertNotIn("owner_id", devices[0])
        self.assertEqual(devices[1]["model"], "C1Pro")
        self.assertIsNone(devices[1]["outletcount"])
        self.assertFalse(devices[1]["selected"])

    def test_cmd_devices_lists_without_selecting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(config_dir=tmp, timeout=6.0)
            raw = [
                {
                    "sn": "SN1234",
                    "model": "C1Pro-BLE-V3",
                    "name": "First\nplug",
                    "outletcount": 1,
                },
                {
                    "sn": "SN5678",
                    "model": "C1Pro",
                    "name": "Second plug",
                    "outletcount": 1,
                },
            ]
            with mock.patch.dict(
                os.environ,
                {
                    "SUNLOGIN_TOKEN": "token",
                    "SUNLOGIN_REFRESH_TOKEN": "",
                    "SUNLOGIN_USERNAME": "",
                    "SUNLOGIN_PASSWORD": "",
                    "C1PRO_DISABLE_KEYCHAIN": "1",
                },
            ), mock.patch.object(app, "smartplugs", return_value=raw):
                with contextlib.redirect_stdout(io.StringIO()) as captured:
                    code = app.cmd_devices(args)
        self.assertEqual(code, 0)
        output = captured.getvalue()
        self.assertIn("sn=SN1234", output)
        self.assertIn("name=First plug", output)
        self.assertIn("sn=SN5678", output)
        self.assertIn("name=Second plug", output)
        self.assertIn("outlets=1", output)

    def test_bridge_token_env_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token"
            path.write_text(" file-token \n", encoding="utf-8")
            path.chmod(0o600)
            with mock.patch.dict(
                os.environ,
                {"C1PRO_BRIDGE_TOKEN": "", "C1PRO_BRIDGE_TOKEN_FILE": str(path)},
            ):
                self.assertEqual(app._bridge_token(), "file-token")
            with mock.patch.dict(
                os.environ,
                {"C1PRO_BRIDGE_TOKEN": "env-token", "C1PRO_BRIDGE_TOKEN_FILE": str(path)},
            ):
                self.assertEqual(app._bridge_token(), "env-token")

    def test_lan_bind_requires_token(self) -> None:
        args = SimpleNamespace(
            host="0.0.0.0",
            port=8787,
            match=None,
            sn=None,
            timeout=6.0,
            qr_port=8789,
            qr_on_alert=False,
            config_dir=None,
        )
        with mock.patch.dict(
            os.environ,
            {"C1PRO_BRIDGE_TOKEN": "", "C1PRO_BRIDGE_TOKEN_FILE": ""},
        ):
            with contextlib.redirect_stdout(io.StringIO()) as captured:
                self.assertEqual(app.serve(args), 2)
        self.assertIn("C1PRO_BRIDGE_TOKEN", captured.getvalue())

    def test_jwt_expiry_and_refresh_margin(self) -> None:
        token = _make_jwt(int(time.time()) + 7200)
        self.assertEqual(app._jwt_expiry(token), int(time.time()) + 7200)
        state = app.BridgeState(
            app.CredentialStore(tempfile.gettempdir(), use_keychain=False),
            match=None,
            sn=None,
            timeout=6.0,
            qr_port=8789,
        )
        self.assertFalse(state._needs_refresh(token))
        near = _make_jwt(int(time.time()) + 300)
        self.assertTrue(state._needs_refresh(near))

    def test_authenticate_refreshes_near_expiry_before_use(self) -> None:
        near = _make_jwt(int(time.time()) + 300)
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.update({"access_token": near, "refresh_token": "old-refresh"})
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            refreshed: list[str] = []

            def fake_refresh(access: str, refresh: str, timeout: float):
                refreshed.append(refresh)
                return {"access_token": "new-access", "refresh_token": "new-refresh"}

            def fake_devices(token: str, timeout: float):
                self.assertEqual(token, "new-access")
                return [{"sn": "SN1234", "model": "C1Pro-BLE-V3"}]

            with mock.patch.object(app, "refresh_tokens", fake_refresh), mock.patch.object(
                app, "smartplugs", fake_devices
            ), mock.patch.object(app, "login_tokens") as login:
                state.authenticate()
            self.assertEqual(refreshed, ["old-refresh"])
            self.assertEqual(state.token, "new-access")
            self.assertEqual(store.get("access_token"), "new-access")
            self.assertEqual(store.get("refresh_token"), "new-refresh")
            self.assertEqual(state.sn, "SN1234")
            login.assert_not_called()

    def test_authenticate_skips_refresh_when_token_is_fresh(self) -> None:
        fresh = _make_jwt(int(time.time()) + 7200)
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.update({"access_token": fresh, "refresh_token": "refresh"})
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            with mock.patch.object(app, "refresh_tokens") as refresh, mock.patch.object(
                app,
                "smartplugs",
                return_value=[{"sn": "SN1234", "model": "C1Pro-BLE-V3"}],
            ), mock.patch.object(app, "login_tokens"):
                state.authenticate()
        refresh.assert_not_called()
        self.assertEqual(state.token, fresh)

    def test_maintain_refreshes_near_expiry(self) -> None:
        near = _make_jwt(int(time.time()) + 300)
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.update({"access_token": near, "refresh_token": "refresh"})
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            state.token = near
            state.sn = "SN1234"
            with mock.patch.object(
                app,
                "refresh_tokens",
                return_value={"access_token": "new-access", "refresh_token": "new-refresh"},
            ) as refresh:
                state.maintain()
        refresh.assert_called_once()
        self.assertEqual(state.token, "new-access")

    def test_opaque_token_fallback_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.update({"refresh_token": "old-refresh"})
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            state.token = "opaque-access"
            self.assertTrue(state._needs_refresh("opaque-access"))
            with mock.patch.object(
                app,
                "refresh_tokens",
                return_value={"access_token": "new-access", "refresh_token": "new-refresh"},
            ) as refresh:
                self.assertTrue(state._refresh_if_due_locked())
            refresh.assert_called_once_with("opaque-access", "old-refresh", 6.0)
            self.assertEqual(state.token, "new-access")
            self.assertGreater(state._token_anchor, 0.0)
            self.assertFalse(state._needs_refresh("new-opaque-access"))

    def test_status_cache_and_force_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            state = app.BridgeState(
                store,
                match=None,
                sn=None,
                timeout=6.0,
                qr_port=8789,
                cache_ttl=5.0,
            )
            state.token = "token"
            state.sn = "SN1234"
            calls: list[str] = []

            def fake_plug(token, sn, api_name, timeout, extra=None):
                calls.append(api_name)
                return True, {"result": 1, "response": [{"index": 0, "status": 1}]}, ""

            with mock.patch.object(app, "plug_request", fake_plug):
                value, meta = state.poll_status()
                self.assertEqual(value, 1)
                self.assertFalse(meta["cached"])
                value, meta = state.poll_status()
                self.assertEqual(value, 1)
                self.assertTrue(meta["cached"])
                self.assertEqual(calls, ["get_plug_status"])
                value, meta = state.poll_status(force=True)
                self.assertEqual(value, 1)
                self.assertFalse(meta["cached"])
        self.assertEqual(calls, ["get_plug_status", "get_plug_status"])

    def test_optimistic_update_and_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            state = app.BridgeState(
                store,
                match=None,
                sn=None,
                timeout=6.0,
                qr_port=8789,
                cache_ttl=5.0,
                confirm_timeout=1.0,
                confirm_interval=0.01,
            )
            state.token = "token"
            state.sn = "SN1234"
            calls: list[str] = []
            mode = {"fail": False}

            def fake_plug(token, sn, api_name, timeout, extra=None):
                calls.append(api_name)
                if api_name == "set_plug_status":
                    if mode["fail"]:
                        return False, {"error": "boom"}, "error=boom"
                    return True, {"result": 1}, ""
                return True, {"result": 1, "response": [{"index": 0, "status": 0}]}, ""

            with mock.patch.object(app, "plug_request", fake_plug):
                value, meta = state.request_state(0)
                self.assertEqual(value, 0)
                self.assertTrue(meta["pending"])
                self.assertEqual(calls, [])
                self.assertEqual(state.current_state()[0], 0)
                self.assertTrue(state.pending)
                state.process_pending_command()
                self.assertFalse(state.pending)
                self.assertEqual(state.current_state()[0], 0)
                self.assertEqual(calls, ["set_plug_status", "get_plug_status"])

                # Establish a confirmed state, then fail the next command.
                state.poll_status(force=True)
                self.assertEqual(state.current_state()[0], 0)
                calls.clear()
                mode["fail"] = True
                state.request_state(1)
                state.process_pending_command()
                self.assertFalse(state.pending)
                self.assertEqual(state.current_state()[0], 0)
                self.assertEqual(state.current_state()[1]["source"], "error")

    def test_set_state_success_and_api_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            state.token = "token"
            state.sn = "SN1234"
            with mock.patch.object(
                app, "plug_request", return_value=(True, {"result": 1}, "")
            ):
                state.set_state(1)
            with mock.patch.object(
                app, "plug_request", return_value=(True, {"result": 0}, "")
            ):
                with self.assertRaises(app.ControlError) as ctx:
                    state.set_state(1)
            self.assertEqual(str(ctx.exception), "result=0")

    def test_request_retries_only_structured_auth_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            state = app.BridgeState(
                store, match=None, sn=None, timeout=6.0, qr_port=8789
            )
            state.token = "token"
            state.sn = "SN1234"
            with mock.patch.object(
                app,
                "plug_request",
                return_value=(False, None, "network=TimeoutError"),
            ) as plug, mock.patch.object(state, "authenticate") as authenticate:
                ok, _data, error = state._request_locked("get_plug_status")
            self.assertFalse(ok)
            self.assertEqual(error, "network=TimeoutError")
            authenticate.assert_not_called()
            plug.assert_called_once()

            with mock.patch.object(
                app,
                "plug_request",
                side_effect=[
                    (False, {"error": "token_expired"}, "error=token_expired"),
                    (True, {"result": 1}, ""),
                ],
            ) as plug, mock.patch.object(state, "authenticate") as authenticate:
                ok, _data, error = state._request_locked("get_plug_status")
            self.assertTrue(ok)
            self.assertEqual(error, "")
            authenticate.assert_called_once_with(force_refresh=True)
            self.assertEqual(plug.call_count, 2)

    def test_profiles_loader_and_pool_builder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profiles.json"
            path.write_text(
                json.dumps(
                    {
                        "default": "home",
                        "profiles": [
                            {"name": "home", "match": "1234"},
                            {"name": "office", "sn": "SN5678", "mqtt_node_id": "office"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            config = app.load_profiles(path)
            self.assertEqual(config.default, "home")
            self.assertEqual([p.name for p in config.profiles], ["home", "office"])
            self.assertEqual(config.profiles[1].sn, "SN5678")
            args = SimpleNamespace(
                config_dir=tmp,
                timeout=6.0,
                qr_port=8789,
                qr_on_alert=False,
                match=None,
                sn=None,
                profiles_file=str(path),
                default_profile=None,
            )
            with mock.patch.object(app.BridgeState, "authenticate", return_value=None):
                pool = app._build_bridge_pool(args)
        self.assertEqual(pool.default, "home")
        self.assertEqual(set(pool.states), {"home", "office"})
        self.assertEqual(pool.get("office").exact_sn, "SN5678")
        self.assertTrue(
            pool.get("office").store.config_dir.name == "office"
            and pool.get("office").store.config_dir.parent.name == "profiles"
        )

    def test_profiles_reject_match_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profiles.json"
            path.write_text(
                json.dumps({"profiles": [{"name": "home"}]}), encoding="utf-8"
            )
            args = SimpleNamespace(
                config_dir=tmp,
                timeout=6.0,
                qr_port=8789,
                qr_on_alert=False,
                match="1234",
                sn=None,
                profiles_file=str(path),
                default_profile=None,
            )
            with self.assertRaises(app.ProfileConfigError):
                app._build_bridge_pool(args)

    def test_profile_keychain_namespace(self) -> None:
        store = app.CredentialStore(
            tempfile.gettempdir(),
            use_keychain=False,
            keychain_namespace="profile.home",
        )
        self.assertEqual(
            store.keychain_names["access_token"],
            "com.c1pro.bridge.profile.home.access_token",
        )



if __name__ == "__main__":
    unittest.main()
