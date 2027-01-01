from __future__ import annotations

import base64
import binascii
import getpass
import hashlib
import hmac
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .mqtt_bridge import MIN_MQTT_POLL_INTERVAL, MqttBridge, MqttConfig
from .profiles import (
    ProfileConfigError,
    load_profiles,
    profile_config_dir,
    profile_keychain_namespace,
    validate_profile_name,
)

__version__ = "1.0.2"

PLUGIN_SCHEMA = "==smart-plug=="
APP_ID = "kNUC97u86Zr7mt9xeZVl"
TERMINAL_NAME = "iPhone15Plus"
USER_AGENT = "SLCC/15.3.4 (IOS,appname=sunloginControlClient)"
CLIENT_SALT = "==SunLogin@2023=="
LANGUAGE = "zh-Hans_US"
MAX_OUTPUT = 480
DEFAULT_PROFILE = "default"

LOGGER = logging.getLogger("c1pro_bridge")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


TOKEN_REFRESH_MARGIN = max(0, _env_int("C1PRO_REFRESH_MARGIN", 600))
FALLBACK_REFRESH_INTERVAL = max(
    60.0, _env_float("C1PRO_FALLBACK_REFRESH_INTERVAL", 1800.0)
)
REFRESH_RETRY_INTERVAL = max(0.0, _env_float("C1PRO_REFRESH_RETRY_INTERVAL", 30.0))
STATE_CACHE_TTL = max(0.0, _env_float("C1PRO_STATE_CACHE_TTL", 5.0))
CONFIRM_TIMEOUT = max(0.0, _env_float("C1PRO_CONFIRM_TIMEOUT", 15.0))
CONFIRM_INTERVAL = max(0.1, _env_float("C1PRO_CONFIRM_INTERVAL", 1.0))
AUTH_RETRY_INTERVAL = max(1.0, _env_float("C1PRO_AUTH_RETRY_INTERVAL", 60.0))

AUTH_BASE = os.environ.get(
    "SUNLOGIN_AUTH_BASE", "https://api-std.sunlogin.oray.com"
).rstrip("/")
PLUG_BASE = os.environ.get(
    "SUNLOGIN_PLUG_BASE", "https://slapi.oray.net"
).rstrip("/")
QR_BASE = os.environ.get(
    "SUNLOGIN_QR_BASE", "https://user-api-v2.oray.com"
).rstrip("/")


class ControlError(RuntimeError):
    pass


def _base_headers() -> dict[str, str]:
    fake_host = ".".join([str(uuid.getnode()), CLIENT_SALT, "xyz"])
    fake_client_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, fake_host))
    return {
        "User-Agent": USER_AGENT,
        "X-AppID": APP_ID,
        "Accept": "application/json",
        "Accept-Language": LANGUAGE,
        "Country-Region": LANGUAGE,
        "EX-ClientId": fake_client_id,
    }


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, TimeoutError)
    return False


_SUCCESS_WORDS = {"1", "true", "ok", "success", "yes", "on", "done", "accepted", "成功", "操作成功", "请求成功"}
_FAILURE_WORDS = {"0", "false", "fail", "failed", "error", "no", "off"}
_NO_ERROR_WORDS = _SUCCESS_WORDS | {"0", "false", "none", "null"}


def _short_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).replace("\n", " ").replace("\r", " ")[:48]


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _marker_success(value: Any, *, code: bool = False) -> bool | None:
    """Return True/False for a status marker, or None when it is not one.

    ``code`` is special: some Oray endpoints use a non-numeric ``code`` field as
    the authorization grant value, not as a numeric status code.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    number = _number(value)
    if number is not None:
        if code:
            return number in (0.0, 200.0)
        return number != 0.0
    text = str(value).strip().casefold()
    if not text:
        return None
    if text in _SUCCESS_WORDS:
        return True
    if text in _FAILURE_WORDS:
        return False
    if code:
        # /authorize/code returns an opaque grant code in this field.
        return True
    return None


def _has_success_marker(parsed: dict[str, Any]) -> bool:
    if _marker_success(parsed.get("result")) is True:
        return True
    if _marker_success(parsed.get("code"), code=True) is True:
        return True
    for key in ("success", "ok"):
        if _marker_success(parsed.get(key)) is True:
            return True
    for key in (
        "access_token",
        "refresh_token",
        "devices",
        "response",
        "qrdata",
        "key",
        "qr_url",
        "qrUrl",
    ):
        if parsed.get(key) not in (None, "", [], {}):
            return True
    return False


def api_error(parsed: dict[str, Any] | None) -> str:
    """Extract an API-level error without treating success fields as failures.

    Oray endpoints use both ``{"result": 1}`` and ``{"code": 0}`` for success;
    the legacy loop treated those successful values as exceptions. Explicit
    error fields win, then failure status codes. A message is only used as a
    last resort when the payload has no success marker at all.
    """
    if not isinstance(parsed, dict) or not parsed:
        return ""
    for key in ("error", "error_code", "errcode"):
        value = parsed.get(key)
        if value is None:
            continue
        if isinstance(value, str):
            text = value.strip()
            if not text or text.casefold() in _NO_ERROR_WORDS:
                continue
            return f"{key}={_short_value(text)}"
        if isinstance(value, bool):
            if value:
                return f"{key}=true"
            continue
        if isinstance(value, (int, float)) and value == 0:
            continue
        if value in ("", [], {}):
            continue
        return f"{key}={_short_value(value)}"
    if "code" in parsed and _marker_success(parsed["code"], code=True) is False:
        return f"code={_short_value(parsed['code'])}"
    if "result" in parsed and _marker_success(parsed["result"]) is False:
        return f"result={_short_value(parsed['result'])}"
    for key in ("success", "ok"):
        if _marker_success(parsed.get(key)) is False:
            return f"{key}=false"
    if not _has_success_marker(parsed):
        for key in ("message", "msg"):
            value = parsed.get(key)
            if isinstance(value, str):
                text = value.strip()
                if text and text.casefold() not in _SUCCESS_WORDS:
                    return f"{key}={_short_value(text)}"
    return ""


def error_from(parsed: dict[str, Any] | None, fallback: str) -> str:
    if not parsed:
        return fallback
    return api_error(parsed) or fallback


def _read_response(body: bytes) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _jwt_expiry(token: str) -> int | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, TypeError, json.JSONDecodeError, binascii.Error):
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        return int(exp)
    return None


def request_json(
    method: str,
    url: str,
    timeout: float,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    if params:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}{urllib.parse.urlencode(params)}"

    request_headers = _base_headers()
    request_headers.update(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"

    for attempt in range(2):
        request = urllib.request.Request(
            url, data=payload, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                parsed = _read_response(response.read(1_048_576))
                if parsed is None:
                    return False, None, "invalid_response"
                return True, parsed, ""
        except urllib.error.HTTPError as exc:
            parsed = _read_response(exc.read(1_048_576))
            return False, parsed, error_from(parsed, f"http={exc.code}")
        except Exception as exc:
            if attempt == 0 and _is_timeout(exc):
                continue
            if isinstance(exc, urllib.error.URLError):
                return False, None, f"network={type(exc.reason).__name__}"
            return False, None, f"network={type(exc).__name__}"
    return False, None, "network=timeout"


def login_tokens(username: str, password: str, timeout: float) -> dict[str, str]:
    body = {
        "loginname": username,
        "terminal_name": TERMINAL_NAME,
        "type": "password",
        "ismd5": True,
        "password": hashlib.md5(password.encode("utf-8")).hexdigest(),
    }
    ok, parsed, error = request_json(
        "POST", f"{AUTH_BASE}/authorization", timeout, body=body
    )
    if not ok or not parsed:
        raise ControlError(f"login_{error}")
    token = parsed.get("access_token")
    if not isinstance(token, str) or not token:
        raise ControlError(f"login_{error_from(parsed, 'no_token')}")
    refresh = parsed.get("refresh_token")
    return {
        "access_token": token,
        "refresh_token": refresh if isinstance(refresh, str) else "",
    }


def grant_new_client(access_token: str, timeout: float) -> None:
    ok, parsed, error = request_json("GET", f"{AUTH_BASE}/authorize/code", timeout)
    code = parsed.get("code") if parsed else None
    if not ok or not isinstance(code, str) or not code:
        raise ControlError(f"new_client_code_{error_from(parsed, error)}")

    auth = {"Authorization": f"Bearer {access_token}"}
    ok, parsed, error = request_json(
        "POST",
        f"{AUTH_BASE}/authorize/code",
        timeout,
        headers=auth,
        body={"action": "grant", "code": code},
    )
    if not ok or (parsed and parsed.get("error")):
        raise ControlError(f"new_client_grant_{error_from(parsed, error)}")

    ok, parsed, error = request_json(
        "POST",
        f"{AUTH_BASE}/login-terminals",
        timeout,
        headers=auth,
        body={
            "code": code,
            "mac": "",
            "terminal_name": TERMINAL_NAME,
            "type": "qrcode",
        },
    )
    if not ok or (parsed and parsed.get("error")):
        raise ControlError(f"new_client_terminal_{error_from(parsed, error)}")


def refresh_tokens(
    access_token: str, refresh_token: str, timeout: float
) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {access_token}"}
    for attempt in range(2):
        ok, parsed, error = request_json(
            "POST",
            f"{AUTH_BASE}/authorize/refreshing",
            timeout,
            headers=headers,
            body={"refresh_token": refresh_token},
        )
        if ok and parsed:
            token = parsed.get("access_token")
            if isinstance(token, str) and token:
                new_refresh = parsed.get("refresh_token")
                return {
                    "access_token": token,
                    "refresh_token": (
                        new_refresh
                        if isinstance(new_refresh, str) and new_refresh
                        else refresh_token
                    ),
                }
        code = error_from(parsed, error)
        if attempt == 0 and "lt/new_device_alert" in code:
            grant_new_client(access_token, timeout)
            continue
        raise ControlError(f"refresh_{code}")
    raise ControlError("refresh_failed")


def smartplugs(token: str, timeout: float) -> list[dict[str, Any]]:
    headers = {"Authorization": f"Bearer {token}"}
    ok, parsed, error = request_json(
        "GET", f"{AUTH_BASE}/wakeup/devices", timeout, headers=headers
    )
    if not ok or not parsed:
        raise ControlError(f"devices_{error}")
    api_err = api_error(parsed)
    if api_err:
        raise ControlError(f"devices_{api_err}")
    devices = parsed.get("devices")
    if isinstance(devices, dict):
        items = list(devices.values())
    elif isinstance(devices, list):
        items = devices
    else:
        items = []
    return [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("device_type") == "sl_smartplug"
        and item.get("isenable", True)
    ]


def select_device(
    devices: list[dict[str, Any]], exact_sn: str | None, match: str | None
) -> dict[str, Any]:
    if exact_sn:
        for device in devices:
            if str(device.get("sn")) == exact_sn:
                return device
        raise ControlError("sn_not_in_account")

    if match:
        needle = match.casefold()
        found = []
        for device in devices:
            text = " ".join(
                str(device.get(key) or "")
                for key in ("sn", "model", "product_name", "name", "device_name")
            ).casefold()
            if needle in text:
                found.append(device)
    else:
        found = devices

    if len(found) == 1:
        return found[0]
    if not found:
        raise ControlError("c1pro_not_found")
    labels = []
    for device in found[:3]:
        sn = str(device.get("sn", ""))
        model = str(device.get("model") or device.get("name") or "smartplug")
        labels.append(f"{model[:24]}***{sn[-4:]}")
    raise ControlError("multiple_devices:" + ",".join(labels))


def plug_params(
    sn: str, api_name: str, extra: dict[str, Any] | None = None
) -> dict[str, Any]:
    minute = time.strftime("%m%d%H%M")
    raw = f"{sn}{PLUGIN_SCHEMA}{minute}".encode("ascii")
    params: dict[str, Any] = {
        "_api": api_name,
        "sn": sn,
        "time": minute,
        "key": hashlib.md5(raw).hexdigest(),
    }
    if extra:
        params.update(extra)
    return params


def plug_request(
    token: str,
    sn: str,
    api_name: str,
    timeout: float,
    extra: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    return request_json(
        "GET",
        f"{PLUG_BASE}/plug",
        timeout,
        headers={
            "Host": "slapi.oray.net",
            "Authorization": f"Bearer {token}",
        },
        params=plug_params(sn, api_name, extra),
    )


def relay_state(data: dict[str, Any]) -> int | None:
    relays = data.get("response")
    if not isinstance(relays, list):
        return None
    for relay in relays:
        if not isinstance(relay, dict):
            continue
        if relay.get("index") in (0, "0"):
            value = relay.get("status")
            if value in (0, 1, False, True, "0", "1"):
                return int(value)
    return None


def response_message(ok: bool, data: dict[str, Any] | None, error: str) -> str:
    api_err = api_error(data) if data is not None else ""
    if api_err:
        return api_err
    return error or "unknown_error"


class CredentialStore:
    KEYS = ("username", "password", "access_token", "refresh_token")
    KEYCHAIN_NAMES = {
        "username": "com.c1pro.bridge.account",
        "password": "com.c1pro.bridge.password",
        "access_token": "com.c1pro.bridge.access_token",
        "refresh_token": "com.c1pro.bridge.refresh_token",
    }

    def __init__(
        self,
        config_dir: str | Path | None = None,
        use_keychain: bool | None = None,
        keychain_namespace: str = "",
    ) -> None:
        if config_dir is None:
            config_dir = os.environ.get(
                "C1PRO_CONFIG_DIR", str(Path.home() / ".config" / "c1pro-bridge")
            )
        self.config_dir = Path(config_dir).expanduser()
        self.file_path = self.config_dir / "credentials.json"
        if use_keychain is None:
            use_keychain = (
                sys.platform == "darwin"
                and os.environ.get("C1PRO_DISABLE_KEYCHAIN") != "1"
            )
        self.use_keychain = use_keychain
        self.keychain_names = {}
        for key, service in self.KEYCHAIN_NAMES.items():
            if keychain_namespace:
                service = service.replace(
                    "com.c1pro.bridge.",
                    f"com.c1pro.bridge.{keychain_namespace}.",
                    1,
                )
            self.keychain_names[key] = service
        self._lock = threading.RLock()

    def _read_file(self) -> dict[str, str]:
        if not self.file_path.exists():
            return {}
        try:
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_file(self, data: dict[str, str]) -> None:
        self.config_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self.config_dir / (
            f".credentials.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.file_path)
        try:
            os.chmod(self.config_dir, 0o700)
        except OSError:
            pass

    def _keychain_get(self, service: str) -> str:
        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-s", service, "-w"],
                capture_output=True,
                text=True,
                timeout=6,
                check=False,
            )
            if result.returncode == 0:
                return result.stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError):
            pass
        return ""

    def _keychain_set(self, service: str, value: str) -> None:
        subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-a",
                os.environ.get("USER", "c1pro"),
                "-s",
                service,
                "-w",
                value,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
            check=False,
        )

    def _keychain_delete(self, service: str) -> None:
        subprocess.run(
            [
                "security",
                "delete-generic-password",
                "-a",
                os.environ.get("USER", "c1pro"),
                "-s",
                service,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
            check=False,
        )

    def get(self, key: str) -> str:
        with self._lock:
            if self.use_keychain:
                return self._keychain_get(self.keychain_names[key])
            return str(self._read_file().get(key, ""))

    def set(self, key: str, value: str) -> None:
        if not value:
            self.delete(key)
            return
        self.update({key: value})

    def update(self, values: dict[str, str]) -> None:
        """Atomically apply several credential changes to the file backend."""
        if not values:
            return
        with self._lock:
            if self.use_keychain:
                for key, value in values.items():
                    service = self.keychain_names[key]
                    if value:
                        self._keychain_set(service, value)
                    else:
                        self._keychain_delete(service)
                return
            data = self._read_file()
            for key, value in values.items():
                if value:
                    data[key] = value
                else:
                    data.pop(key, None)
            self._write_file(data)

    def delete(self, key: str) -> None:
        with self._lock:
            if self.use_keychain:
                self._keychain_delete(self.keychain_names[key])
                return
            data = self._read_file()
            if key in data:
                del data[key]
                self._write_file(data)

    def clear(self) -> None:
        with self._lock:
            for key in self.KEYS:
                self.delete(key)


def _local_ipv4() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return str(sock.getsockname()[0])
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _bridge_token() -> str:
    token = os.environ.get("C1PRO_BRIDGE_TOKEN", "")
    if token:
        return token
    path = os.environ.get("C1PRO_BRIDGE_TOKEN_FILE", "")
    if not path:
        return ""
    try:
        token_path = Path(path)
        mode = token_path.stat().st_mode & 0o777
        if mode & 0o077:
            LOGGER.warning(
                "C1PRO_BRIDGE_TOKEN_FILE %s is readable by group/others (%o); "
                "chmod 600 is recommended",
                path,
                mode,
            )
        return token_path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


class _QRHandler(BaseHTTPRequestHandler):
    svg = b""

    def log_message(self, _format: str, *_args: Any) -> None:
        return

    def do_GET(self) -> None:
        if urllib.parse.urlparse(self.path).path not in ("/", "/qr.svg"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml")
        self.send_header("Content-Length", str(len(self.svg)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(self.svg)


def run_qr_login(
    store: CredentialStore,
    qr_port: int = 8789,
    open_browser: bool | None = None,
    timeout: float = 10.0,
) -> dict[str, str]:
    try:
        import qrcode
        from qrcode.image.svg import SvgPathImage
    except ImportError as exc:
        raise ControlError("missing_qrcode_package") from exc

    ok, parsed, error = request_json(
        "GET",
        f"{QR_BASE}/qrcode/apply",
        timeout,
        params={"_t": int(time.time() * 1000)},
    )
    qrdata = parsed.get("qrdata") if parsed else None
    key = parsed.get("key") if parsed else None
    if (
        not ok
        or not isinstance(qrdata, str)
        or not qrdata
        or not isinstance(key, str)
        or not key
    ):
        raise ControlError(f"qr_apply_{error_from(parsed, error)}")

    svg = qrcode.make(qrdata, image_factory=SvgPathImage).to_string()
    handler = type("QRHandler", (_QRHandler,), {"svg": svg})
    try:
        server = ThreadingHTTPServer(("0.0.0.0", qr_port), handler)
    except OSError:
        server = ThreadingHTTPServer(("0.0.0.0", 0), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    scan_url = f"http://{_local_ipv4()}:{actual_port}/qr.svg"
    print(f"scan_url={scan_url} expires~170s", flush=True)

    if open_browser is None:
        open_browser = sys.platform == "darwin" and sys.stdin.isatty()
    if open_browser and sys.platform == "darwin":
        subprocess.run(
            ["open", scan_url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    try:
        secret: str | None = None
        for _ in range(56):
            time.sleep(3)
            ok, status_data, _ = request_json(
                "GET",
                f"{QR_BASE}/qrcode/status",
                timeout,
                params={"_t": int(time.time() * 1000), "key": key},
            )
            if not ok or not status_data:
                continue
            if status_data.get("status") == 2:
                candidate = status_data.get("secret")
                if isinstance(candidate, str) and candidate:
                    secret = candidate
                    break
        if not secret:
            raise ControlError("qr_timeout")

        ok, parsed, error = request_json(
            "POST",
            f"{QR_BASE}/qrcode/authorization",
            timeout,
            body={"key": secret, "issetcookie": True},
        )
        if not ok or not parsed:
            raise ControlError(f"qr_authorize_{error_from(parsed, error)}")
        access = parsed.get("access_token")
        if not isinstance(access, str) or not access:
            raise ControlError(f"qr_{error_from(parsed, 'no_token')}")
        refresh = parsed.get("refresh_token")
        tokens = {
            "access_token": access,
            "refresh_token": refresh if isinstance(refresh, str) else "",
        }
        store.update(
            {
                "access_token": tokens["access_token"],
                "refresh_token": tokens["refresh_token"],
            }
        )
        return tokens
    finally:
        server.shutdown()
        server.server_close()


class BridgeState:
    def __init__(
        self,
        store: CredentialStore,
        match: str | None,
        sn: str | None,
        timeout: float,
        qr_port: int,
        allow_qr: bool = False,
        require_device: bool = True,
        profile: str = "default",
        cache_ttl: float | None = None,
        confirm_timeout: float | None = None,
        confirm_interval: float | None = None,
        allow_prompt: bool = True,
    ) -> None:
        self.store = store
        self.match = match
        self.exact_sn = sn
        self.timeout = timeout
        self.qr_port = qr_port
        self.allow_qr = allow_qr
        self.require_device = require_device
        self.allow_prompt = allow_prompt
        self.profile = profile
        self.token = ""
        self.sn = ""
        self.model = ""
        self.device_name = ""
        self.last_error = ""
        self._state: int | None = None
        self._confirmed_state: int | None = None
        self._state_updated = 0.0
        self._pending = False
        self._desired: int | None = None
        self._state_source = "unknown"
        self._state_event = threading.Event()
        self._cache_ttl = (
            STATE_CACHE_TTL if cache_ttl is None else max(0.0, cache_ttl)
        )
        self._confirm_timeout = (
            CONFIRM_TIMEOUT if confirm_timeout is None else max(0.0, confirm_timeout)
        )
        self._confirm_interval = (
            CONFIRM_INTERVAL
            if confirm_interval is None
            else max(0.1, confirm_interval)
        )
        self._auth_retry_interval = AUTH_RETRY_INTERVAL
        self._last_auth_attempt = 0.0
        self._last_refresh_attempt = 0.0
        self._token_anchor = 0.0
        self._lock = threading.RLock()

    def _get_credential(self, key: str, env_name: str = "") -> str:
        if env_name and os.environ.get(env_name):
            return os.environ[env_name]
        return self.store.get(key)

    def _ensure_password_credentials(self) -> tuple[str, str]:
        username = os.environ.get("SUNLOGIN_USERNAME") or self.store.get("username")
        password = os.environ.get("SUNLOGIN_PASSWORD") or self.store.get("password")
        if username and password:
            return username, password
        if self.allow_prompt and sys.stdin.isatty():
            username = username or input("Sunlogin account: ").strip()
            password = password or getpass.getpass("Sunlogin password: ")
            if username and password:
                self.store.update({"username": username, "password": password})
                return username, password
        raise ControlError("missing_sunlogin_credentials")

    def _apply_device(self, devices: list[dict[str, Any]]) -> None:
        device = select_device(devices, self.exact_sn, self.match)
        sn = str(device.get("sn", ""))
        if not sn:
            raise ControlError("selected_device_has_no_sn")
        self.sn = sn
        self.model = str(
            device.get("model")
            or device.get("product_name")
            or device.get("name")
            or "C1Pro"
        )[:64]
        self.device_name = str(
            device.get("name") or device.get("device_name") or ""
        )[:128]

    def _save_tokens(self, tokens: dict[str, str]) -> None:
        self.store.update(
            {
                "access_token": tokens.get("access_token", ""),
                "refresh_token": tokens.get("refresh_token", ""),
            }
        )
        self._token_anchor = time.monotonic()

    def _qr_or_raise(self, exc: ControlError) -> dict[str, str]:
        code = str(exc).casefold()
        if self.allow_qr and (
            "new_device_alert" in code or "token_verify_fail" in code
        ):
            return run_qr_login(
                self.store,
                qr_port=self.qr_port,
                open_browser=sys.platform == "darwin" and sys.stdin.isatty(),
            )
        raise exc

    def _needs_refresh(self, token: str) -> bool:
        exp = _jwt_expiry(token)
        if exp is None:
            # Opaque tokens have no local expiry. Refresh on first use and then
            # at the fallback interval instead of waiting for a 401.
            if self._token_anchor == 0.0:
                return True
            return time.monotonic() - self._token_anchor >= FALLBACK_REFRESH_INTERVAL
        return time.time() >= exp - TOKEN_REFRESH_MARGIN

    def _token_expired(self, token: str) -> bool:
        exp = _jwt_expiry(token)
        return exp is not None and time.time() >= exp

    def _refresh_if_due_locked(self) -> bool:
        if self._last_refresh_attempt and (
            time.monotonic() - self._last_refresh_attempt < REFRESH_RETRY_INTERVAL
        ):
            return False
        access = self.token or self._get_credential(
            "access_token", "SUNLOGIN_TOKEN"
        )
        if not access or not self._needs_refresh(access):
            return False
        refresh = self._get_credential("refresh_token", "SUNLOGIN_REFRESH_TOKEN")
        if not refresh:
            return False
        self._last_refresh_attempt = time.monotonic()
        try:
            tokens = refresh_tokens(access, refresh, self.timeout)
        except ControlError:
            return False
        self.token = tokens["access_token"]
        self._save_tokens(tokens)
        return True

    def authenticate(self, force_refresh: bool = False) -> None:
        with self._lock:
            self._authenticate(force_refresh)

    def _authenticate(self, force_refresh: bool = False) -> None:
        try:
            if not force_refresh:
                self._refresh_if_due_locked()
            access = self._get_credential("access_token", "SUNLOGIN_TOKEN")

            if access and not force_refresh and not self._token_expired(access):
                try:
                    devices = smartplugs(access, self.timeout)
                except ControlError:
                    devices = None
                if devices is not None:
                    self.token = access
                    self._token_anchor = time.monotonic()
                    if self.require_device:
                        self._apply_device(devices)
                    self.last_error = ""
                    return

            refresh = self._get_credential(
                "refresh_token", "SUNLOGIN_REFRESH_TOKEN"
            )
            if access and refresh:
                try:
                    tokens = refresh_tokens(access, refresh, self.timeout)
                    access = tokens["access_token"]
                    self.token = access
                    devices = smartplugs(access, self.timeout)
                    if self.require_device:
                        self._apply_device(devices)
                    self._save_tokens(tokens)
                    self.last_error = ""
                    return
                except ControlError:
                    pass

            username, password = self._ensure_password_credentials()
            try:
                tokens = login_tokens(username, password, self.timeout)
            except ControlError as exc:
                raise self._qr_or_raise(exc)
            access = tokens["access_token"]
            self.token = access
            devices = smartplugs(access, self.timeout)
            if self.require_device:
                self._apply_device(devices)
            self._save_tokens(tokens)
            self.last_error = ""
        except ControlError as exc:
            self.last_error = str(exc)
            raise

    def maintain(self) -> None:
        need_auth = False
        with self._lock:
            if not self.token or not self.sn:
                now = time.monotonic()
                if now - self._last_auth_attempt >= self._auth_retry_interval:
                    self._last_auth_attempt = now
                    need_auth = True
            else:
                self._refresh_if_due_locked()
                if self._token_expired(self.token):
                    now = time.monotonic()
                    if now - self._last_auth_attempt >= self._auth_retry_interval:
                        self._last_auth_attempt = now
                        need_auth = True
        if need_auth:
            try:
                self.authenticate()
            except ControlError as exc:
                self.last_error = str(exc)
            else:
                self.last_error = ""

    def _request(
        self, api_name: str, extra: dict[str, Any] | None = None
    ) -> tuple[bool, dict[str, Any] | None, str]:
        with self._lock:
            return self._request_locked(api_name, extra)

    def _request_locked(
        self, api_name: str, extra: dict[str, Any] | None = None
    ) -> tuple[bool, dict[str, Any] | None, str]:
        if not self.token or (self.require_device and not self.sn):
            self.authenticate()
        else:
            self._refresh_if_due_locked()
        ok, data, error = plug_request(
            self.token, self.sn, api_name, self.timeout, extra
        )
        if not _auth_error(data, error):
            return ok, data, error
        self.authenticate(force_refresh=True)
        return plug_request(self.token, self.sn, api_name, self.timeout, extra)

    def _read_cloud_state_locked(self) -> int:
        ok, data, error = self._request("get_plug_status")
        if not ok or data is None:
            raise ControlError(response_message(ok, data, error))
        state = relay_state(data)
        if state is None:
            raise ControlError(error_from(data, "status_unknown"))
        return state

    def _current_state_locked(self) -> tuple[int | None, dict[str, Any]]:
        now = time.monotonic()
        if self._state is None:
            return None, {
                "cached": False,
                "pending": self._pending,
                "age_ms": 0,
                "source": self._state_source,
            }
        return self._state, {
            "cached": True,
            "pending": self._pending,
            "age_ms": int(max(0.0, now - self._state_updated) * 1000),
            "source": self._state_source,
        }

    def current_state(self) -> tuple[int | None, dict[str, Any]]:
        with self._lock:
            return self._current_state_locked()

    def poll_status(self, force: bool = False) -> tuple[int, dict[str, Any]]:
        with self._lock:
            now = time.monotonic()
            if self._pending and self._state is not None:
                return self._state, {
                    "cached": True,
                    "pending": True,
                    "age_ms": int(max(0.0, now - self._state_updated) * 1000),
                    "source": self._state_source,
                }
            if (
                not force
                and self._state is not None
                and now - self._state_updated < self._cache_ttl
            ):
                return self._state, {
                    "cached": True,
                    "pending": False,
                    "age_ms": int(max(0.0, now - self._state_updated) * 1000),
                    "source": self._state_source,
                }
            value = self._read_cloud_state_locked()
            self._confirmed_state = value
            self._state = value
            self._state_updated = time.monotonic()
            self._state_source = "cloud"
            self._pending = False
            self._desired = None
            self._last_error = ""
            return value, {
                "cached": False,
                "pending": False,
                "age_ms": 0,
                "source": "cloud",
            }

    def status(self, force: bool = False) -> int:
        return self.poll_status(force=force)[0]

    def set_state(self, value: int) -> None:
        ok, data, error = self._request(
            "set_plug_status", {"index": 0, "status": value}
        )
        if not ok or data is None:
            raise ControlError(response_message(ok, data, error))
        api_err = api_error(data)
        if api_err:
            raise ControlError(api_err)

    def request_state(self, value: int) -> tuple[int, dict[str, Any]]:
        if value not in (0, 1):
            raise ControlError("invalid_state")
        with self._lock:
            if self._state is not None and not self._pending:
                self._confirmed_state = self._state
            self._state = value
            self._desired = value
            self._pending = True
            self._state_source = "optimistic"
            self._state_updated = time.monotonic()
            self._last_error = ""
            self._state_event.set()
            return self._current_state_locked()

    def process_pending_command(self) -> None:
        with self._lock:
            if not self._pending or self._desired is None:
                return
            target = self._desired
        try:
            ok, data, error = self._request(
                "set_plug_status", {"index": 0, "status": target}
            )
            if not ok or data is None:
                raise ControlError(response_message(ok, data, error))
            api_err = api_error(data)
            if api_err:
                raise ControlError(api_err)
        except ControlError as exc:
            with self._lock:
                if self._desired == target:
                    self._pending = False
                    self._state = self._confirmed_state
                    self._state_updated = time.monotonic()
                    self._state_source = "error"
                    self._last_error = str(exc)
            return

        last: int | None = None
        last_error = ""
        deadline = time.monotonic() + self._confirm_timeout
        while True:
            with self._lock:
                if self._desired != target:
                    return
            try:
                last = self._read_cloud_state_locked()
            except ControlError as exc:
                last_error = str(exc)
            else:
                if last == target:
                    break
            if time.monotonic() >= deadline:
                break
            time.sleep(self._confirm_interval)

        with self._lock:
            if self._desired != target:
                return
            self._pending = False
            if last is not None:
                self._state = last
                self._confirmed_state = last
                self._state_source = "confirmed" if last == target else "cloud"
                self._state_updated = time.monotonic()
                if last == target:
                    self._last_error = ""
                else:
                    self._last_error = "state_not_confirmed"
            else:
                self._state = self._confirmed_state
                self._state_updated = time.monotonic()
                self._state_source = "error"
                self._last_error = last_error or "confirm_timeout"

    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self.token:
                self.authenticate()
            else:
                self._refresh_if_due_locked()
            try:
                raw_devices = smartplugs(self.token, self.timeout)
            except ControlError:
                self.authenticate(force_refresh=True)
                raw_devices = smartplugs(self.token, self.timeout)
            summaries: list[dict[str, Any]] = []
            for device in raw_devices:
                sn = str(device.get("sn", ""))
                outletcount = device.get("outletcount")
                if not isinstance(outletcount, int):
                    outletcount = None
                summaries.append(
                    {
                        "sn": sn,
                        "model": str(
                            device.get("model")
                            or device.get("product_name")
                            or "C1Pro"
                        )[:64],
                        "name": str(
                            device.get("name") or device.get("device_name") or ""
                        )[:128],
                        "outletcount": outletcount,
                        "selected": bool(self.sn and sn == self.sn),
                    }
                )
            return summaries

    @property
    def pending(self) -> bool:
        with self._lock:
            return self._pending

    def profile_info(self) -> dict[str, Any]:
        with self._lock:
            info: dict[str, Any] = {
                "profile": self.profile,
                "device": self.model,
                "name": self.device_name,
                "sn": self.sn,
                "sn_last4": self.sn[-4:],
                "available": bool(self.sn),
                "error": self.last_error,
                "pending": self._pending,
                "source": self._state_source,
            }
            if self._state is None:
                info["state"] = "unknown"
                info["age_ms"] = 0
            else:
                info["state"] = "on" if self._state else "off"
                info["age_ms"] = int(
                    max(0.0, time.monotonic() - self._state_updated) * 1000
                )
            return info

    @property
    def identity(self) -> dict[str, str]:
        with self._lock:
            return {"device": self.model, "sn_last4": self.sn[-4:]}


class BridgePool:
    """One or more BridgeState objects addressable by profile name."""

    def __init__(self, states: dict[str, BridgeState], default: str) -> None:
        if not states:
            raise ControlError("no_profiles")
        if default not in states:
            raise ControlError("default_profile_not_found")
        self.states = states
        self.default = default

    def get(self, name: str | None = None) -> BridgeState:
        if not name:
            name = self.default
        state = self.states.get(name)
        if state is None:
            raise ControlError("profile_not_found")
        return state

    def all_states(self) -> list[BridgeState]:
        return list(self.states.values())

    def profile_infos(self, refresh: bool = False) -> list[dict[str, Any]]:
        states = self.all_states()
        infos = [state.profile_info() for state in states]
        if not refresh:
            return infos
        pending = [
            (index, state)
            for index, state in enumerate(states)
            if state.sn
        ]
        if not pending:
            return infos
        workers = min(4, len(pending))
        with ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="c1pro-profile-poll"
        ) as executor:
            futures = {
                executor.submit(state.poll_status, True): (index, state)
                for index, state in pending
            }
            for future, (index, _state) in futures.items():
                info = infos[index]
                try:
                    value, meta = future.result()
                except ControlError as exc:
                    info["state"] = "unknown"
                    info["error"] = str(exc)
                else:
                    info["state"] = "on" if value else "off"
                    info["pending"] = bool(meta.get("pending"))
                    info["source"] = str(meta.get("source", ""))
                    info["error"] = ""
        return infos


_AUTH_ERROR_MARKERS = (
    "new_device_alert",
    "token_verify_fail",
    "token_expired",
    "expired_token",
    "invalid_token",
    "invalid_grant",
    "token expired",
    "expired token",
    "token has expired",
    "unauthorized",
    "unauthenticated",
    "not_authorized",
    "access_denied",
    "forbidden",
)


def _auth_error(data: dict[str, Any] | None, error: str) -> bool:
    """Return True only for structured authentication/authorization failures.

    Do not search arbitrary message text for "token" or "expire": a transient
    socket timeout should not discard a valid session and trigger a new-device
    login. Forwarded HTTP 401/403 failures are handled explicitly.
    """
    lowered = (error or "").strip().casefold()
    if lowered.startswith(("http=401", "http=403")):
        return True
    if not isinstance(data, dict):
        return False
    for key in ("error", "error_code", "errcode", "code"):
        value = data.get(key)
        if value is None or isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            if int(value) in (401, 403):
                return True
            continue
        text = str(value).strip().casefold()
        if not text:
            continue
        if text.isdigit() and int(text) in (401, 403):
            return True
        if any(marker in text for marker in _AUTH_ERROR_MARKERS):
            return True
    return False


class BridgeHTTPServer(ThreadingHTTPServer):
    """Keep-alive capable server with daemon request threads."""

    daemon_threads = True
    allow_reuse_address = True


def _bridge_handler(pool: BridgePool, auth_token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"C1ProBridge/{__version__}"

        def log_message(self, _format: str, *_args: Any) -> None:
            return

        protocol_version = "HTTP/1.1"

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(
                payload, ensure_ascii=True, separators=(",", ":")
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self) -> bool:
            if not auth_token:
                return True
            supplied = self.headers.get("X-Bridge-Token", "")
            if not supplied:
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    supplied = auth[7:]
            return hmac.compare_digest(supplied, auth_token)

        def route(self) -> str:
            return urllib.parse.urlparse(self.path).path.rstrip("/") or "/"

        def query(self) -> dict[str, list[str]]:
            return urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

        def profile(self) -> str | None:
            values = self.query().get("profile")
            return values[0] if values else None

        def fresh(self) -> bool:
            query = self.query()
            values = query.get("fresh") or query.get("refresh")
            if not values:
                return False
            return values[0].strip().lower() in ("1", "true", "yes", "on")

        def state_payload(
            self, state: BridgeState, value: int, meta: dict[str, Any]
        ) -> dict[str, Any]:
            return {
                "ok": True,
                "profile": state.profile,
                "state": "on" if value else "off",
                **state.identity,
                "pending": bool(meta.get("pending")),
                "cached": bool(meta.get("cached")),
                "source": str(meta.get("source", "")),
                "age_ms": int(meta.get("age_ms", 0)),
            }

        def failure(self, exc: ControlError) -> None:
            message = str(exc)
            status = 502
            if "profile_not_found" in message:
                status = 404
            elif "profile_unavailable" in message:
                status = 503
            self.send_json(status, {"ok": False, "error": message[:160]})

        def do_GET(self) -> None:
            route = self.route()
            if route == "/healthz":
                self.send_json(
                    200,
                    {
                        "ok": True,
                        "service": "c1pro-bridge",
                        "version": __version__,
                    },
                )
                return
            if not self.authorized():
                self.send_json(401, {"ok": False, "error": "unauthorized"})
                return
            try:
                if route in ("/", "/health"):
                    state = pool.get(self.profile())
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "service": "c1pro-bridge",
                            "version": __version__,
                            "profile": state.profile,
                            **state.identity,
                        },
                    )
                    return
                if route == "/profiles":
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "service": "c1pro-bridge",
                            "version": __version__,
                            "default": pool.default,
                            "profiles": pool.profile_infos(refresh=self.fresh()),
                        },
                    )
                    return
                if route in ("/status", "/switch"):
                    state = pool.get(self.profile())
                    current, meta = state.poll_status(force=self.fresh())
                    self.send_json(200, self.state_payload(state, current, meta))
                    return
                if route == "/devices":
                    state = pool.get(self.profile())
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "profile": state.profile,
                            "selected": state.identity,
                            "devices": state.devices(),
                        },
                    )
                    return
                self.send_json(404, {"ok": False, "error": "not_found"})
            except ControlError as exc:
                self.failure(exc)

        def switch_body(self) -> str | None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if length <= 0 or length > 1024:
                return None
            raw = self.rfile.read(length).decode("utf-8", "replace").strip()
            if raw.startswith("{"):
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    return None
                if not isinstance(payload, dict):
                    return None
                raw = str(payload.get("state", "")).strip()
            return {
                "on": "on",
                "1": "on",
                "true": "on",
                "off": "off",
                "0": "off",
                "false": "off",
            }.get(raw.lower())

        def do_POST(self) -> None:
            if not self.authorized():
                self.send_json(401, {"ok": False, "error": "unauthorized"})
                return
            route = self.route()
            if route == "/switch":
                wanted = self.switch_body()
                if wanted is None:
                    self.send_json(
                        400, {"ok": False, "error": "expected_on_or_off"}
                    )
                    return
                target = 1 if wanted == "on" else 0
            else:
                if route not in ("/on", "/off"):
                    self.send_json(404, {"ok": False, "error": "not_found"})
                    return
                target = 1 if route == "/on" else 0
            try:
                state = pool.get(self.profile())
                value, meta = state.request_state(target)
                self.send_json(200, self.state_payload(state, value, meta))
            except ControlError as exc:
                self.failure(exc)

    return Handler


def _config_base_dir(config_dir: str | None) -> Path:
    if config_dir:
        return Path(config_dir).expanduser()
    return Path(
        os.environ.get(
            "C1PRO_CONFIG_DIR", str(Path.home() / ".config" / "c1pro-bridge")
        )
    ).expanduser()


def _build_bridge_pool(args: Any) -> BridgePool:
    base = _config_base_dir(getattr(args, "config_dir", None))
    profiles_file = getattr(args, "profiles_file", None) or os.environ.get(
        "C1PRO_PROFILES_FILE"
    )
    if not profiles_file:
        candidate = base / "profiles.json"
        if candidate.is_file():
            profiles_file = str(candidate)

    if profiles_file:
        if getattr(args, "match", None) or getattr(args, "sn", None):
            raise ProfileConfigError(
                "--match/--sn cannot be combined with a profiles file"
            )
        config = load_profiles(profiles_file)
        default = (
            getattr(args, "default_profile", None)
            or os.environ.get("C1PRO_DEFAULT_PROFILE")
            or config.default
        )
        names = {profile.name for profile in config.profiles}
        if default not in names:
            raise ProfileConfigError(f"default profile not found: {default}")
        states: dict[str, BridgeState] = {}
        for profile in config.profiles:
            store = CredentialStore(
                str(profile_config_dir(base, profile.name)),
                keychain_namespace=profile_keychain_namespace(profile.name),
            )
            state = BridgeState(
                store,
                match=profile.match,
                sn=profile.sn,
                timeout=args.timeout,
                qr_port=args.qr_port,
                allow_qr=args.qr_on_alert,
                profile=profile.name,
                allow_prompt=False,
            )
            try:
                state.authenticate()
            except ControlError as exc:
                state.last_error = str(exc)
            states[profile.name] = state
        return BridgePool(states, default)

    match = getattr(args, "match", None) or os.environ.get("C1PRO_MATCH") or None
    sn = getattr(args, "sn", None) or os.environ.get("C1PRO_SN") or None
    state = BridgeState(
        CredentialStore(str(base)),
        match=match,
        sn=sn,
        timeout=args.timeout,
        qr_port=args.qr_port,
        allow_qr=args.qr_on_alert,
        profile=DEFAULT_PROFILE,
        allow_prompt=False,
    )
    state.authenticate()
    return BridgePool({DEFAULT_PROFILE: state}, DEFAULT_PROFILE)


def _store_for_profile(
    config_dir: str | None, profile: str | None
) -> CredentialStore:
    base = _config_base_dir(config_dir)
    if not profile:
        return CredentialStore(str(base))
    validate_profile_name(profile)
    return CredentialStore(
        str(profile_config_dir(base, profile)),
        keychain_namespace=profile_keychain_namespace(profile),
    )


def _start_mqtt(pool: BridgePool, args: Any) -> Any:
    enabled = bool(getattr(args, "mqtt", False)) or _env_bool("C1PRO_MQTT", False)
    if not enabled:
        return None
    try:
        host = (
            getattr(args, "mqtt_host", None)
            or os.environ.get("C1PRO_MQTT_HOST")
            or "127.0.0.1"
        )
        port = getattr(args, "mqtt_port", None)
        if port is None:
            port = int(os.environ.get("C1PRO_MQTT_PORT") or 1883)
        username = (
            getattr(args, "mqtt_username", None)
            or os.environ.get("C1PRO_MQTT_USERNAME")
            or ""
        )
        password = (
            getattr(args, "mqtt_password", None)
            or os.environ.get("C1PRO_MQTT_PASSWORD")
            or ""
        )
        topic_prefix = (
            getattr(args, "mqtt_topic_prefix", None)
            or os.environ.get("C1PRO_MQTT_TOPIC_PREFIX")
            or "c1pro-bridge"
        )
        discovery_prefix = (
            getattr(args, "mqtt_discovery_prefix", None)
            or os.environ.get("C1PRO_MQTT_DISCOVERY_PREFIX")
            or "homeassistant"
        )
        discovery = getattr(args, "mqtt_discovery", None)
        if discovery is None:
            discovery = _env_bool("C1PRO_MQTT_DISCOVERY", True)
        tls = bool(
            getattr(args, "mqtt_tls", False)
            or _env_bool("C1PRO_MQTT_TLS", False)
        )
        ca_certs = (
            getattr(args, "mqtt_ca_certs", None)
            or os.environ.get("C1PRO_MQTT_CA_CERTS")
            or ""
        )
        certfile = (
            getattr(args, "mqtt_certfile", None)
            or os.environ.get("C1PRO_MQTT_CERTFILE")
            or ""
        )
        keyfile = (
            getattr(args, "mqtt_keyfile", None)
            or os.environ.get("C1PRO_MQTT_KEYFILE")
            or ""
        )
        tls_insecure = bool(
            getattr(args, "mqtt_tls_insecure", False)
            or _env_bool("C1PRO_MQTT_TLS_INSECURE", False)
        )
        poll_interval = getattr(args, "mqtt_poll_interval", None)
        if poll_interval is None:
            poll_interval = float(
                os.environ.get("C1PRO_MQTT_POLL_INTERVAL") or 30
            )
        poll_interval = max(MIN_MQTT_POLL_INTERVAL, float(poll_interval))
        client_id = (
            getattr(args, "mqtt_client_id", None)
            or os.environ.get("C1PRO_MQTT_CLIENT_ID")
            or ""
        )
        config = MqttConfig(
            host=host,
            port=port,
            username=username,
            password=password,
            topic_prefix=topic_prefix,
            discovery_prefix=discovery_prefix,
            discovery=discovery,
            tls=tls,
            poll_interval=poll_interval,
            client_id=client_id,
            bridge_version=__version__,
            ca_certs=ca_certs,
            certfile=certfile,
            keyfile=keyfile,
            tls_insecure=tls_insecure,
        )
        manager = MqttBridge(pool, config)
        manager.start()
        print(
            f"mqtt=enable host={host}:{port} "
            f"prefix={config.topic_prefix} discovery={int(config.discovery)} "
            f"tls={int(config.tls)} poll={manager.poll_interval:.0f}s",
            flush=True,
        )
        return manager
    except Exception as exc:
        print(f"error=mqtt:{exc}"[:MAX_OUTPUT])
        return None


def _state_worker(
    state: BridgeState, stop_event: threading.Event, mqtt: Any = None
) -> None:
    while not stop_event.is_set():
        state._state_event.wait(timeout=2.0)
        state._state_event.clear()
        try:
            state.process_pending_command()
        except Exception:
            LOGGER.exception("command worker failed for profile %s", state.profile)
        try:
            state.maintain()
        except Exception:
            LOGGER.exception("token maintenance failed for profile %s", state.profile)
        if mqtt is not None:
            try:
                mqtt.publish_if_changed(state)
            except Exception:
                LOGGER.exception("mqtt publish failed for profile %s", state.profile)


def _start_workers(
    pool: BridgePool, stop_event: threading.Event, mqtt: Any = None
) -> list[threading.Thread]:
    threads: list[threading.Thread] = []
    for state in pool.all_states():
        thread = threading.Thread(
            target=_state_worker,
            args=(state, stop_event, mqtt),
            name=f"c1pro-worker-{state.profile}",
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    return threads


def serve(args: Any) -> int:
    host = args.host or os.environ.get("C1PRO_HOST") or "127.0.0.1"
    port = (
        args.port
        if args.port is not None
        else int(os.environ.get("C1PRO_PORT") or 8787)
    )
    token = _bridge_token()
    if host not in ("127.0.0.1", "localhost", "::1") and not token:
        print("error=set_C1PRO_BRIDGE_TOKEN_or_FILE_before_LAN_bind")
        return 2
    try:
        pool = _build_bridge_pool(args)
    except ProfileConfigError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 2
    except ControlError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 1

    try:
        server = BridgeHTTPServer((host, port), _bridge_handler(pool, token))
    except OSError as exc:
        print(f"error=bind_failed:{exc}"[:MAX_OUTPUT])
        return 2
    actual_port = server.server_address[1]
    multi = len(pool.states) > 1
    if multi:
        message = (
            f"listening=http://{host}:{actual_port} "
            f"profiles={len(pool.states)} default={pool.default}"
        )
    else:
        identity = pool.get().identity
        message = (
            f"listening=http://{host}:{actual_port} "
            f"device={identity['device']} sn=***{identity['sn_last4']}"
        )
    if not token:
        message += " auth=none"
    print(message[:MAX_OUTPUT], flush=True)
    if multi:
        for name, state in pool.states.items():
            info = state.identity
            if state.sn:
                print(
                    f"profile={name} device={info['device']} "
                    f"sn=***{info['sn_last4']}"
                )
            else:
                print(f"profile={name} error={state.last_error}"[:MAX_OUTPUT])

    stop_event = threading.Event()
    mqtt_manager = _start_mqtt(pool, args)
    workers = _start_workers(pool, stop_event, mqtt_manager)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        if mqtt_manager is not None:
            try:
                mqtt_manager.stop()
            except Exception:
                LOGGER.exception("failed to stop MQTT client")
        server.server_close()
        for worker in workers:
            worker.join(timeout=5)
    return 0


def _bridge_http(args: Any, method: str, route: str) -> tuple[int, dict[str, Any]]:
    profile = getattr(args, "profile", None)
    if profile:
        separator = "&" if "?" in route else "?"
        route = f"{route}{separator}profile={urllib.parse.quote(profile, safe='')}"
    url = args.url.rstrip("/") + route
    headers = {}
    token = getattr(args, "token", "") or _bridge_token()
    if token:
        headers["X-Bridge-Token"] = token
    request = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            parsed = _read_response(response.read(65536)) or {}
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        parsed = _read_response(exc.read(65536)) or {}
        return exc.code, parsed
    except Exception as exc:
        return 0, {"ok": False, "error": f"network={type(exc).__name__}"}


def _print_request_error(parsed: dict[str, Any], fallback: str) -> int:
    message = error_from(parsed, fallback)
    print(message if message.startswith("error=") else f"error={message}")
    return 1


def _http_client(args: Any, method: str, route: str) -> int:
    code, parsed = _bridge_http(args, method, route)
    if code == 0:
        print(f"error={parsed.get('error', 'request_failed')}")
        return 1
    if not parsed.get("ok"):
        return _print_request_error(parsed, f"http={code}")
    print(f"c1pro={parsed.get('state', 'unknown')}")
    return 0


def cmd_devices(args: Any) -> int:
    try:
        store = _store_for_profile(
            args.config_dir, getattr(args, "profile", None)
        )
    except ProfileConfigError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 2
    state = BridgeState(
        store,
        match=None,
        sn=None,
        timeout=args.timeout,
        qr_port=8789,
        allow_qr=False,
        require_device=False,
        profile=getattr(args, "profile", None) or DEFAULT_PROFILE,
    )
    try:
        devices = state.devices()
    except ControlError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 1
    for device in devices:
        name = str(device.get("name", "")).replace("\n", " ").replace("\r", " ")
        print(
            f"device={device.get('model', '')} "
            f"sn={device.get('sn', '')} "
            f"name={name} "
            f"outlets={device.get('outletcount')}"
        )
    if not devices:
        print("devices=0")
    return 0


def cmd_login(args: Any) -> int:
    try:
        store = _store_for_profile(
            args.config_dir, getattr(args, "profile", None)
        )
    except ProfileConfigError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 2
    account = (
        args.account
        or os.environ.get("SUNLOGIN_USERNAME")
        or input("Sunlogin account: ").strip()
    )
    password = os.environ.get("SUNLOGIN_PASSWORD") or getpass.getpass(
        "Sunlogin password: "
    )
    try:
        tokens = login_tokens(account, password, args.timeout)
    except ControlError as exc:
        code = str(exc).casefold()
        if "new_device_alert" in code or "token_verify_fail" in code:
            store.update({"username": account, "password": password})
            print("verification=required")
            return cmd_login_qr(args)
        print(f"error={exc}"[:MAX_OUTPUT])
        return 1
    store.update(
        {
            "username": account,
            "password": password,
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
        }
    )
    print("login=ok tokens_saved=1")
    return 0


def cmd_login_qr(args: Any) -> int:
    try:
        store = _store_for_profile(
            args.config_dir, getattr(args, "profile", None)
        )
    except ProfileConfigError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 2
    try:
        run_qr_login(
            store,
            qr_port=args.qr_port,
            open_browser=(
                False if getattr(args, "no_browser", False) else None
            ),
        )
    except ControlError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 1
    print("login=ok tokens_saved=1")
    return 0


def cmd_logout(args: Any) -> int:
    try:
        store = _store_for_profile(
            args.config_dir, getattr(args, "profile", None)
        )
    except ProfileConfigError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 2
    store.clear()
    print("logged_out=1")
    return 0

