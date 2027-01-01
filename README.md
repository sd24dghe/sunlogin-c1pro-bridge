# Sunlogin C1Pro Bridge

Local HTTP control bridge for Sunlogin C1Pro smart plugs. It runs on Linux and macOS and exposes simple local endpoints for `status`, `on`, and `off`.

> **Important:** Stock `C1Pro-BLE-V3` firmware does not expose a LAN control port. This project provides a **local command API** that talks to Oray's HTTP service and handles token refresh, QR verification, and credential storage. It is not an official Oray product and does not bypass Oray's account or device verification.

## Features

- Local HTTP API: `GET /status`, `POST /on`, `POST /off`
- Linux and macOS
- macOS Keychain or Linux `0600` JSON credential storage
- Access-token reuse and refresh-token renewal
- Interactive QR login fallback for new-device verification
- Optional bearer-token protection when binding to a LAN interface
- No raw API responses or credentials are printed

## Install

Requires Python 3.10 or newer.

```bash
python3 -m pip install .
```

For an isolated install:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

## Login

### Password login

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

The password is read with hidden input and stored only in Keychain (macOS) or in a `0600` file (Linux). If Oray requires new-device verification, the command starts a temporary QR page.

### QR login

```bash
c1pro-bridge login-qr
```

The command prints a `scan_url`, serves a temporary SVG QR code, and waits for confirmation. Scan it with the Sunlogin mobile app. On macOS it also opens the URL in the browser when running interactively.

Tokens are stored after login. Later starts normally use the saved access token and refresh token without prompting.

## Run

Default local-only mode:

```bash
c1pro-bridge serve --match 1234
```

The service listens on `http://127.0.0.1:8787`.

```bash
curl http://127.0.0.1:8787/status
curl -X POST http://127.0.0.1:8787/on
curl -X POST http://127.0.0.1:8787/off
```

Command-line shortcuts are also available:

```bash
c1pro-bridge status
c1pro-bridge on
c1pro-bridge off
```

Omit `--match` when the account has only one smart plug. Use `--sn` for an exact serial number.

### LAN mode

Set a private bridge token before binding to a non-loopback interface:

```bash
export C1PRO_BRIDGE_TOKEN='generate-a-long-random-value'
c1pro-bridge serve --host 0.0.0.0 --port 8787 --match 1234
```

Send the token with each request:

```bash
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/status
curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/on
```

Do not expose this service directly to the internet.

## systemd

Example unit: [`systemd/c1pro-bridge.service`](systemd/c1pro-bridge.service).

Suggested layout:

```text
/opt/c1pro-bridge/              application and virtualenv
/etc/c1pro-bridge/bridge.env    C1PRO_BRIDGE_TOKEN and C1PRO_MATCH
/var/lib/c1pro-bridge/          credentials and tokens (0600)
```

Create a dedicated `c1pro` system user, install the unit, then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now c1pro-bridge
sudo journalctl -u c1pro-bridge -f
```

## Credential Storage

- **macOS:** Keychain services under `com.c1pro.bridge.*`
- **Linux:** `${C1PRO_CONFIG_DIR:-~/.config/c1pro-bridge}/credentials.json`, mode `0600`

Log out and remove stored credentials:

```bash
c1pro-bridge logout
```

## Environment Variables

- `SUNLOGIN_USERNAME`, `SUNLOGIN_PASSWORD`: preload account credentials
- `SUNLOGIN_TOKEN`, `SUNLOGIN_REFRESH_TOKEN`: preload tokens
- `C1PRO_CONFIG_DIR`: Linux credential directory
- `C1PRO_DISABLE_KEYCHAIN=1`: force file storage on macOS (useful for testing)
- `C1PRO_BRIDGE_TOKEN`: require a bridge token for HTTP endpoints
- `C1PRO_MATCH`: used by the sample systemd unit
- `SUNLOGIN_AUTH_BASE`, `SUNLOGIN_PLUG_BASE`, `SUNLOGIN_QR_BASE`: endpoint overrides for testing

## Development

```bash
python3 -m pip install .
python3 -m unittest discover -s tests -v
```

## Disclaimer

This is an unofficial interoperability project, not affiliated with Oray. Oray's private HTTP API can change at any time. Use it only with devices and accounts you own. No license circumvention or verification bypass is included.

