from __future__ import annotations

import argparse
import sys

from .app import (
    __version__,
    cmd_devices,
    cmd_login,
    cmd_login_qr,
    cmd_logout,
    serve,
    _http_client,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="c1pro-bridge",
        description="Local control bridge for Sunlogin C1Pro smart plugs.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="run the local HTTP bridge")
    p_serve.add_argument(
        "--host", default=None, help="bind address (default: C1PRO_HOST or 127.0.0.1)"
    )
    p_serve.add_argument(
        "--port", type=int, default=None, help="port (default: C1PRO_PORT or 8787)"
    )
    p_serve.add_argument(
        "--match", default=None, help="device SN/model/name substring"
    )
    p_serve.add_argument("--sn", default=None, help="exact device serial number")
    p_serve.add_argument("--timeout", type=float, default=6.0)
    p_serve.add_argument("--qr-port", type=int, default=8789)
    p_serve.add_argument("--qr-on-alert", action="store_true")
    p_serve.add_argument("--config-dir", default=None)
    p_serve.add_argument(
        "--profiles-file",
        default=None,
        help="JSON file with multiple account profiles (or C1PRO_PROFILES_FILE)",
    )
    p_serve.add_argument(
        "--default-profile", default=None, help="default profile name"
    )
    p_serve.add_argument(
        "--mqtt",
        action="store_true",
        help="enable the optional MQTT publisher/subscriber",
    )
    p_serve.add_argument(
        "--mqtt-host",
        default=None,
        help="MQTT broker host (default C1PRO_MQTT_HOST or 127.0.0.1)",
    )
    p_serve.add_argument("--mqtt-port", type=int, default=None)
    p_serve.add_argument("--mqtt-username", default=None)
    p_serve.add_argument("--mqtt-password", default=None)
    p_serve.add_argument(
        "--mqtt-topic-prefix", default=None, help="default c1pro-bridge"
    )
    p_serve.add_argument(
        "--mqtt-discovery-prefix", default=None, help="default homeassistant"
    )
    p_serve.add_argument(
        "--mqtt-discovery",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="publish Home Assistant MQTT discovery (default on)",
    )
    p_serve.add_argument("--mqtt-tls", action="store_true")
    p_serve.add_argument(
        "--mqtt-ca-certs",
        default=None,
        help="CA bundle for MQTT TLS (default C1PRO_MQTT_CA_CERTS)",
    )
    p_serve.add_argument(
        "--mqtt-certfile",
        default=None,
        help="client certificate for MQTT mTLS (default C1PRO_MQTT_CERTFILE)",
    )
    p_serve.add_argument(
        "--mqtt-keyfile",
        default=None,
        help="client key for MQTT mTLS (default C1PRO_MQTT_KEYFILE)",
    )
    p_serve.add_argument(
        "--mqtt-tls-insecure",
        action="store_true",
        help="disable MQTT TLS certificate verification (not recommended)",
    )
    p_serve.add_argument(
        "--mqtt-poll-interval",
        type=float,
        default=None,
        help="cloud status poll interval; minimum 30 seconds",
    )
    p_serve.add_argument("--mqtt-client-id", default=None)
    p_serve.set_defaults(func=serve)

    p_login = sub.add_parser("login", help="login with account and password")
    p_login.add_argument("--account", default=None)
    p_login.add_argument("--timeout", type=float, default=6.0)
    p_login.add_argument("--qr-port", type=int, default=8789)
    p_login.add_argument("--no-browser", action="store_true")
    p_login.add_argument("--config-dir", default=None)
    p_login.add_argument("--profile", default=None, help="account profile name")
    p_login.set_defaults(func=cmd_login)

    p_qr = sub.add_parser("login-qr", help="login by scanning a QR code")
    p_qr.add_argument("--qr-port", type=int, default=8789)
    p_qr.add_argument("--no-browser", action="store_true")
    p_qr.add_argument("--config-dir", default=None)
    p_qr.add_argument("--profile", default=None, help="account profile name")
    p_qr.set_defaults(func=cmd_login_qr)

    p_logout = sub.add_parser("logout", help="remove saved credentials and tokens")
    p_logout.add_argument("--config-dir", default=None)
    p_logout.add_argument("--profile", default=None, help="account profile name")
    p_logout.set_defaults(func=cmd_logout)

    for name, method in (("status", "GET"), ("on", "POST"), ("off", "POST")):
        p_client = sub.add_parser(name, help=f"call a running bridge ({name})")
        p_client.add_argument(
            "--url",
            default="http://127.0.0.1:8787",
            help="bridge base URL",
        )
        p_client.add_argument("--token", default=None)
        p_client.add_argument("--timeout", type=float, default=12.0)
        p_client.add_argument("--profile", default=None, help="account profile name")
        p_client.set_defaults(func=_http_client, method=method, route=f"/{name}")

    p_devices = sub.add_parser(
        "devices", help="list smart plugs in the Sunlogin account"
    )
    p_devices.add_argument("--timeout", type=float, default=6.0)
    p_devices.add_argument("--config-dir", default=None)
    p_devices.add_argument("--profile", default=None, help="account profile name")
    p_devices.set_defaults(func=cmd_devices)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in ("status", "on", "off"):
        return _http_client(args, args.method, args.route)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

