from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from c1pro_bridge import app


class CoreTests(unittest.TestCase):
    def test_plug_key_format(self) -> None:
        params = app.plug_params("SN123", "get_plug_status")
        raw = f"SN123{app.PLUGIN_SCHEMA}{params['time']}".encode("ascii")
        self.assertEqual(params["key"], hashlib.md5(raw).hexdigest())
        self.assertEqual(params["sn"], "SN123")

    def test_relay_state(self) -> None:
        self.assertEqual(
            app.relay_state(
                {"response": [{"index": 0, "status": 1}]}
            ),
            1,
        )
        self.assertEqual(
            app.relay_state(
                {"response": [{"index": 0, "status": 0}]}
            ),
            0,
        )
        self.assertIsNone(app.relay_state({"response": []}))

    def test_file_store_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = app.CredentialStore(tmp, use_keychain=False)
            store.set("access_token", "token-value")
            self.assertEqual(store.get("access_token"), "token-value")
            path = Path(tmp) / "credentials.json"
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["access_token"], "token-value")
            store.clear()
            self.assertEqual(store.get("access_token"), "")


if __name__ == "__main__":
    unittest.main()
