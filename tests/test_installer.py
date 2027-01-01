from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"


@unittest.skipUnless(shutil.which("bash"), "bash is required for installer tests")
class InstallerTests(unittest.TestCase):
    def test_env_preserves_credentials_and_syncs_explicit_options(self) -> None:
        text = INSTALL_SH.read_text(encoding="utf-8")
        start = text.index("get_env_line() {")
        end = text.index("\nprint_summary() {", start)
        functions = text[start:end]
        script_body = r'''
set -euo pipefail
source "$1"
new_globals() {
  PORT="8787"; PORT_SET=0; TOKEN="generated"; TOKEN_SET=0
  MATCH=""; MATCH_SET=0; SN=""; SN_SET=0
  MQTT=0; MQTT_HOST=""; MQTT_PORT="1883"; MQTT_USERNAME=""; MQTT_PASSWORD=""; MQTT_TOPIC_PREFIX="c1pro-bridge"
  MQTT_EXPLICIT=0; MQTT_HOST_SET=0; MQTT_PORT_SET=0
  MQTT_USERNAME_SET=0; MQTT_PASSWORD_SET=0; MQTT_TOPIC_PREFIX_SET=0
  MODE="pip"; IMAGE="img:test"
}
work="$2"
envfile="$work/bridge.env"
cat > "$envfile" <<'EOF'
C1PRO_BRIDGE_TOKEN=old-token
C1PRO_HOST=127.0.0.1
C1PRO_PORT=8789
C1PRO_MATCH=1234
C1PRO_MQTT=1
C1PRO_MQTT_HOST=old-host
C1PRO_MQTT_PORT=1884
C1PRO_MQTT_USERNAME=old-user
C1PRO_MQTT_PASSWORD=old-pass
C1PRO_MQTT_TOPIC_PREFIX=old-prefix
EOF
new_globals
MQTT_EXPLICIT=1; MQTT=1; MQTT_HOST="new-host"; MQTT_HOST_SET=1; MODE="docker"
write_env_file "$envfile" >/dev/null
grep -q '^C1PRO_BRIDGE_TOKEN=old-token$' "$envfile"
grep -q '^C1PRO_HOST=0.0.0.0$' "$envfile"
grep -q '^C1PRO_PORT=8789$' "$envfile"
grep -q '^C1PRO_MQTT_HOST=new-host$' "$envfile"
grep -q '^C1PRO_MQTT_PORT=1884$' "$envfile"
grep -q '^C1PRO_MQTT_USERNAME=old-user$' "$envfile"
grep -q '^C1PRO_MQTT_PASSWORD=old-pass$' "$envfile"
grep -q '^C1PRO_IMAGE=img:test$' "$envfile"
test "$(grep -c '^C1PRO_MQTT_HOST=' "$envfile")" = "1"

# With no MQTT flags, keep the existing enabled block.
new_globals
envfile2="$work/bridge2.env"
cat > "$envfile2" <<'EOF'
C1PRO_BRIDGE_TOKEN=old-token
C1PRO_MQTT=1
C1PRO_MQTT_HOST=keep-host
EOF
write_env_file "$envfile2" >/dev/null
test "$MQTT" = "1"
test "$MQTT_HOST" = "keep-host"
grep -q '^C1PRO_MQTT_HOST=keep-host$' "$envfile2"

# A new file receives C1PRO_IMAGE in Docker mode.
new_globals
envfile3="$work/new.env"
TOKEN="new-token"; TOKEN_SET=1; MODE="docker"
write_env_file "$envfile3" >/dev/null
grep -q '^C1PRO_BRIDGE_TOKEN=new-token$' "$envfile3"
grep -q '^C1PRO_IMAGE=img:test$' "$envfile3"

# Credentials under profiles/<name>/ and in the default location are both found.
new_globals
mkdir -p "$work/cfg/profiles/home"
if credentials_exist "$work/cfg"; then echo "empty credentials detected"; exit 1; fi
: > "$work/cfg/profiles/home/credentials.json"
credentials_exist "$work/cfg"
rm -rf "$work/cfg/profiles"
: > "$work/cfg/credentials.json"
credentials_exist "$work/cfg"
echo "installer-env-ok"
'''
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            functions_file = tmp_path / "functions.sh"
            functions_file.write_text(functions, encoding="utf-8")
            result = subprocess.run(
                ["bash", "-c", script_body, "installer-test", str(functions_file), str(tmp_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertIn("installer-env-ok", result.stdout)

    def test_compose_uses_image_and_separate_build_overlay(self) -> None:
        compose = (REPO_ROOT / "compose.yaml").read_text(encoding="utf-8")
        overlay = (REPO_ROOT / "compose.build.yaml").read_text(encoding="utf-8")
        self.assertIn("image:", compose)
        self.assertNotIn("build:", compose)
        self.assertIn("build:", overlay)
        self.assertIn("ghcr.io/sd24dghe/sunlogin-c1pro-bridge:${C1PRO_IMAGE_TAG:-1.0.2}", compose)


if __name__ == "__main__":
    unittest.main()
