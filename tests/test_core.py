from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from c1pro_bridge import app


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
        self.assertTrue(app._auth_error({"error": "token_expired"}, "error=token_expired"))
        self.assertFalse(app._auth_error({"response": [{"index": 0, "status": 1}]}, ""))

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


if __name__ == "__main__":
    unittest.main()
