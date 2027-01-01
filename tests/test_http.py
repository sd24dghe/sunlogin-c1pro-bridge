from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from c1pro_bridge import app


class FakeState:
    def __init__(self, profile: str = "home") -> None:
        self.profile = profile
        self.sn = "SN1234"
        self.model = "C1Pro-BLE-V3"
        self.device_name = "NAS plug"
        self.last_error = ""
        self.calls: list[int] = []
        self.poll_calls = 0
        self.value = 1
        self.fail = False

    @property
    def identity(self) -> dict[str, str]:
        return {"device": self.model, "sn_last4": self.sn[-4:]}

    def current_state(self):
        return self.value, {
            "cached": True,
            "pending": False,
            "age_ms": 0,
            "source": "cloud",
        }

    def poll_status(self, force: bool = False):
        self.poll_calls += 1
        if self.fail:
            raise app.ControlError("auth_error")
        return self.value, {
            "cached": not force,
            "pending": False,
            "age_ms": 0,
            "source": "cloud",
        }

    def request_state(self, value: int):
        self.calls.append(value)
        self.value = value
        return value, {
            "cached": True,
            "pending": True,
            "age_ms": 0,
            "source": "optimistic",
        }

    def profile_info(self):
        return {
            "profile": self.profile,
            "device": self.model,
            "name": self.device_name,
            "sn": self.sn,
            "sn_last4": self.sn[-4:],
            "available": True,
            "error": self.last_error,
            "state": "on" if self.value else "off",
            "pending": False,
            "source": "cloud",
            "age_ms": 0,
        }

    def devices(self):
        return [
            {
                "sn": self.sn,
                "model": self.model,
                "name": self.device_name,
                "outletcount": 1,
                "selected": True,
            }
        ]


class BridgeHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = FakeState("home")
        self.office = FakeState("office")
        self.pool = app.BridgePool(
            {"home": self.home, "office": self.office}, "home"
        )
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), app._bridge_handler(self.pool, "secret")
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(
        self,
        path: str,
        method: str = "GET",
        token: str | None = "secret",
        data: bytes | None = None,
    ) -> tuple[int, dict]:
        headers = {"X-Bridge-Token": token} if token else {}
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_healthz_is_public(self) -> None:
        code, payload = self.request("/healthz", token=None)
        self.assertEqual(code, 200)
        self.assertEqual(payload["service"], "c1pro-bridge")
        self.assertEqual(payload["version"], app.__version__)

    def test_requires_token(self) -> None:
        for path in ("/health", "/status", "/profiles", "/devices"):
            with self.subTest(path=path):
                code, payload = self.request(path, token=None)
                self.assertEqual(code, 401)
                self.assertEqual(payload, {"ok": False, "error": "unauthorized"})
        code, _ = self.request("/on", method="POST", token=None)
        self.assertEqual(code, 401)

    def test_accepts_header_and_bearer_token(self) -> None:
        code, payload = self.request("/health")
        self.assertEqual(code, 200)
        self.assertEqual(payload["service"], "c1pro-bridge")
        self.assertEqual(payload["version"], app.__version__)
        self.assertEqual(payload["device"], "C1Pro-BLE-V3")
        self.assertEqual(payload["profile"], "home")

        request = urllib.request.Request(
            self.base + "/status",
            headers={"Authorization": "Bearer secret"},
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read())
        self.assertEqual(payload["state"], "on")

    def test_status_and_devices(self) -> None:
        code, payload = self.request("/status")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "on")
        self.assertEqual(payload["sn_last4"], "1234")
        self.assertEqual(payload["profile"], "home")
        self.assertEqual(payload["pending"], False)
        self.assertEqual(payload["source"], "cloud")

        code, payload = self.request("/switch")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "on")

        code, payload = self.request("/devices")
        self.assertEqual(code, 200)
        self.assertEqual(payload["profile"], "home")
        self.assertEqual(payload["selected"]["sn_last4"], "1234")
        self.assertEqual(payload["devices"][0]["sn"], "SN1234")

    def test_profiles_endpoint_and_profile_routing(self) -> None:
        code, payload = self.request("/profiles")
        self.assertEqual(code, 200)
        self.assertEqual(payload["default"], "home")
        self.assertEqual(
            {profile["profile"] for profile in payload["profiles"]},
            {"home", "office"},
        )

        code, payload = self.request("/profiles?refresh=1")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(self.home.poll_calls, 1)
        self.assertGreaterEqual(self.office.poll_calls, 1)

        self.office.value = 0
        code, payload = self.request("/status?profile=office")
        self.assertEqual(code, 200)
        self.assertEqual(payload["profile"], "office")
        self.assertEqual(payload["state"], "off")

        code, _ = self.request("/status?profile=missing")
        self.assertEqual(code, 404)

    def test_on_off_optimistic(self) -> None:
        code, payload = self.request("/off", method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "off")
        self.assertEqual(payload["pending"], True)
        self.assertEqual(payload["source"], "optimistic")
        code, payload = self.request("/on", method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "on")
        self.assertEqual(self.home.calls, [0, 1])

        code, payload = self.request("/on?profile=office", method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(payload["profile"], "office")
        self.assertEqual(self.office.calls, [1])
        self.assertEqual(self.home.calls, [0, 1])

    def test_switch_route_bodies(self) -> None:
        cases = [
            (b"off", 200, "off", 0),
            (b"on", 200, "on", 1),
            (b'{"state": "off"}', 200, "off", 0),
            (b"true", 200, "on", 1),
        ]
        for body, code, state, value in cases:
            with self.subTest(body=body):
                got_code, payload = self.request("/switch", method="POST", data=body)
                self.assertEqual(got_code, code)
                self.assertEqual(payload["state"], state)
                self.assertEqual(self.home.calls[-1], value)

        for body in (None, b"maybe", b'{"state": 5}'):
            with self.subTest(body=body):
                code, payload = self.request("/switch", method="POST", data=body)
                self.assertEqual(code, 400)
                self.assertEqual(payload["error"], "expected_on_or_off")

    def test_not_found(self) -> None:
        code, payload = self.request("/nope")
        self.assertEqual(code, 404)
        self.assertEqual(payload["error"], "not_found")
        code, _ = self.request("/on")
        self.assertEqual(code, 404)

    def test_cloud_error_is_502(self) -> None:
        self.home.fail = True
        code, payload = self.request("/status")
        self.assertEqual(code, 502)
        self.assertEqual(payload["ok"], False)

    def test_without_token_server_is_open(self) -> None:
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), app._bridge_handler(self.pool, "")
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/health"
            with urllib.request.urlopen(url, timeout=5) as response:
                payload = json.loads(response.read())
            self.assertTrue(payload["ok"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
