from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from c1pro_bridge import app


class FakeState:
    identity = {"device": "C1Pro-BLE-V3", "sn_last4": "1234"}

    def __init__(self) -> None:
        self.calls: list[int] = []
        self.value = 1
        self.fail = False

    def status(self) -> int:
        if self.fail:
            raise app.ControlError("auth_error")
        return self.value

    def set_state(self, value: int) -> None:
        self.calls.append(value)
        self.value = value

    def devices(self):
        return [
            {
                "sn": "SN1234",
                "model": "C1Pro-BLE-V3",
                "name": "NAS plug",
                "outletcount": 1,
                "selected": True,
            }
        ]


class BridgeHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = FakeState()
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), app._bridge_handler(self.state, "secret")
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

    def test_requires_token(self) -> None:
        code, payload = self.request("/health", token=None)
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

        code, payload = self.request("/switch")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "on")

        code, payload = self.request("/devices")
        self.assertEqual(code, 200)
        self.assertEqual(payload["selected"]["sn_last4"], "1234")
        self.assertEqual(payload["devices"][0]["sn"], "SN1234")
        self.assertTrue(payload["devices"][0]["selected"])

    def test_on_off_routes(self) -> None:
        code, payload = self.request("/off", method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "off")
        code, payload = self.request("/on", method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(payload["state"], "on")
        self.assertEqual(self.state.calls, [0, 1])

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
                self.assertEqual(self.state.calls[-1], value)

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
        self.state.fail = True
        code, payload = self.request("/status")
        self.assertEqual(code, 502)
        self.assertEqual(payload["ok"], False)

    def test_without_token_server_is_open(self) -> None:
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), app._bridge_handler(self.state, "")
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
