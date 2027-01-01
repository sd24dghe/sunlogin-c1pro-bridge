from __future__ import annotations

import getpass
import hashlib
import hmac
import json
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

__version__ = "0.2.0"

PLUGIN_SCHEMA = "==smart-plug=="
APP_ID = "kNUC97u86Zr7mt9xeZVl"
TERMINAL_NAME = "iPhone15Plus"
USER_AGENT = "SLCC/15.3.4 (IOS,appname=sunloginControlClient)"
CLIENT_SALT = "==SunLogin@2023=="
LANGUAGE = "zh-Hans_US"
MAX_OUTPUT = 480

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


def error_from(parsed: dict[str, Any] | None, fallback: str) -> str:
    if not parsed:
        return fallback
    for key in ("error", "error_code", "errcode", "code", "result", "message"):
        value = parsed.get(key)
        if value not in (None, "", 0, False):
            code = str(value).replace("\n", " ").replace("\r", " ")[:48]
            return f"{key}={code}"
    return fallback


def _read_response(body: bytes) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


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
    if ok and data is not None:
        return error_from(data, "unknown_error")
    return error_from(data, error)


class CredentialStore:
    KEYS = ("username", "password", "access_token", "refresh_token")
    KEYCHAIN_NAMES = {
        "username": "com.c1pro.bridge.account",
        "password": "com.c1pro.bridge.password",
        "access_token": "com.c1pro.bridge.access_token",
        "refresh_token": "com.c1pro.bridge.refresh_token",
    }

    def __init__(
        self, config_dir: str | Path | None = None, use_keychain: bool | None = None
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
                return self._keychain_get(self.KEYCHAIN_NAMES[key])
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
                    service = self.KEYCHAIN_NAMES[key]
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
                self._keychain_delete(self.KEYCHAIN_NAMES[key])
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
        return Path(path).read_text(encoding="utf-8").strip()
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
    ) -> None:
        self.store = store
        self.match = match
        self.exact_sn = sn
        self.timeout = timeout
        self.qr_port = qr_port
        self.allow_qr = allow_qr
        self.require_device = require_device
        self.token = ""
        self.sn = ""
        self.model = ""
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
        if sys.stdin.isatty():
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

    def _save_tokens(self, tokens: dict[str, str]) -> None:
        self.store.update(
            {
                "access_token": tokens.get("access_token", ""),
                "refresh_token": tokens.get("refresh_token", ""),
            }
        )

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

    def authenticate(self, force_refresh: bool = False) -> None:
        with self._lock:
            self._authenticate(force_refresh)

    def _authenticate(self, force_refresh: bool = False) -> None:
        access = self._get_credential("access_token", "SUNLOGIN_TOKEN")

        if access and not force_refresh:
            try:
                devices = smartplugs(access, self.timeout)
            except ControlError:
                devices = None
            if devices is not None:
                self.token = access
                if self.require_device:
                    self._apply_device(devices)
                return

        refresh = self._get_credential("refresh_token", "SUNLOGIN_REFRESH_TOKEN")
        if access and refresh:
            try:
                tokens = refresh_tokens(access, refresh, self.timeout)
                access = tokens["access_token"]
                self.token = access
                devices = smartplugs(access, self.timeout)
                if self.require_device:
                    self._apply_device(devices)
                self._save_tokens(tokens)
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

    def _request(
        self, api_name: str, extra: dict[str, Any] | None = None
    ) -> tuple[bool, dict[str, Any] | None, str]:
        with self._lock:
            return self._request_locked(api_name, extra)

    def _request_locked(
        self, api_name: str, extra: dict[str, Any] | None = None
    ) -> tuple[bool, dict[str, Any] | None, str]:
        if not self.token:
            self.authenticate()
        ok, data, error = plug_request(
            self.token, self.sn, api_name, self.timeout, extra
        )
        if ok and not _auth_error(data, error):
            return ok, data, error
        if not _auth_error(data, error):
            return ok, data, error
        self.authenticate(force_refresh=True)
        return plug_request(self.token, self.sn, api_name, self.timeout, extra)

    def status(self) -> int:
        ok, data, error = self._request("get_plug_status")
        if not ok or data is None:
            raise ControlError(response_message(ok, data, error))
        state = relay_state(data)
        if state is None:
            raise ControlError(error_from(data, "status_unknown"))
        return state

    def set_state(self, value: int) -> None:
        ok, data, error = self._request(
            "set_plug_status", {"index": 0, "status": value}
        )
        if not ok or data is None:
            raise ControlError(response_message(ok, data, error))
        if "result" in data and bool(data["result"]):
            raise ControlError(error_from(data, "set_failed"))

    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self.token:
                self.authenticate()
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
    def identity(self) -> dict[str, str]:
        with self._lock:
            return {"device": self.model, "sn_last4": self.sn[-4:]}


def _auth_error(data: dict[str, Any] | None, error: str) -> bool:
    text = f"{error} {data or ''}".casefold()
    return any(
        marker in text
        for marker in ("unauthorized", "token", "expire", "401", "403")
    )


def _bridge_handler(state: BridgeState, auth_token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"C1ProBridge/{__version__}"

        def log_message(self, _format: str, *_args: Any) -> None:
            return

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(
                payload, ensure_ascii=True, separators=(",", ":")
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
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

        def do_GET(self) -> None:
            if not self.authorized():
                self.send_json(401, {"ok": False, "error": "unauthorized"})
                return
            route = self.route()
            try:
                if route in ("/", "/health"):
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "service": "c1pro-bridge",
                            "version": __version__,
                            **state.identity,
                        },
                    )
                    return
                if route in ("/status", "/switch"):
                    current = state.status()
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "state": "on" if current else "off",
                            **state.identity,
                        },
                    )
                    return
                if route == "/devices":
                    self.send_json(
                        200,
                        {
                            "ok": True,
                            "selected": state.identity,
                            "devices": state.devices(),
                        },
                    )
                    return
                self.send_json(404, {"ok": False, "error": "not_found"})
            except ControlError as exc:
                self.send_json(502, {"ok": False, "error": str(exc)[:160]})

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
                state.set_state(target)
                self.send_json(
                    200,
                    {
                        "ok": True,
                        "state": "on" if target else "off",
                        **state.identity,
                    },
                )
            except ControlError as exc:
                self.send_json(502, {"ok": False, "error": str(exc)[:160]})

    return Handler


def serve(args: Any) -> int:
    host = args.host or os.environ.get("C1PRO_HOST") or "127.0.0.1"
    port = (
        args.port
        if args.port is not None
        else int(os.environ.get("C1PRO_PORT") or 8787)
    )
    match = args.match or os.environ.get("C1PRO_MATCH") or None
    sn = args.sn or os.environ.get("C1PRO_SN") or None
    token = _bridge_token()
    if host not in ("127.0.0.1", "localhost", "::1") and not token:
        print("error=set_C1PRO_BRIDGE_TOKEN_or_FILE_before_LAN_bind")
        return 2
    store = CredentialStore(args.config_dir)
    state = BridgeState(
        store,
        match=match,
        sn=sn,
        timeout=args.timeout,
        qr_port=args.qr_port,
        allow_qr=args.qr_on_alert,
    )
    try:
        state.authenticate()
    except ControlError as exc:
        print(f"error={exc}"[:MAX_OUTPUT])
        return 1

    try:
        server = ThreadingHTTPServer((host, port), _bridge_handler(state, token))
    except OSError as exc:
        print(f"error=bind_failed:{exc}"[:MAX_OUTPUT])
        return 2
    identity = state.identity
    actual_port = server.server_address[1]
    message = (
        f"listening=http://{host}:{actual_port} "
        f"device={identity['device']} sn=***{identity['sn_last4']}"
    )
    if not token:
        message += " auth=none"
    print(message[:MAX_OUTPUT], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _bridge_http(args: Any, method: str, route: str) -> tuple[int, dict[str, Any]]:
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
    store = CredentialStore(args.config_dir)
    state = BridgeState(
        store,
        match=None,
        sn=None,
        timeout=args.timeout,
        qr_port=8789,
        allow_qr=False,
        require_device=False,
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
    store = CredentialStore(args.config_dir)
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
    store = CredentialStore(args.config_dir)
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
    CredentialStore(args.config_dir).clear()
    print("logged_out=1")
    return 0

