<div align="center">

# Sunlogin C1Pro Local Bridge

**Turn a Sunlogin C1Pro smart plug into a local switch that any script or automation system can call.**

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20ARM64-lightgrey)](#supported-devices-and-limitations)

</div>

> A headless local HTTP bridge and CLI. It handles Sunlogin account login, access-token refresh, QR verification, and plug selection. Your automation only needs `curl`, Home Assistant REST, or a few lines of script.

**Quick links:** [Quick start](#quick-start) · [Home Assistant](#home-assistant-without-hacs) · [HTTP API](#http-api) · [NAS disk power](#nas-disk-power-use-case) · [Security](#security-notes)

---

## Why this project exists

The stock firmware of the C1Pro-BLE-V3 does not expose a LAN control port. Control requests go through the Sunlogin cloud. Using that API from a script normally means dealing with account login, expiring tokens, new-device verification, and device selection.

This project puts that plumbing into a small local daemon:

- Run it on a NAS, an N1/Armbian box, a Raspberry Pi, a router, or a Mac;
- It logs in to your Sunlogin account and wraps the cloud API as a local REST API;
- Your scripts, Home Assistant, Node-RED, monitoring system, or cron job talk to `http://127.0.0.1:8787`;
- No web UI, no database, no extra backend, and no Home Assistant installation required.

The author runs it on a **Phicomm N1 (Armbian, arm64)** to control the power feed of NAS hard disks. This is not an official Oray/Sunlogin product, and it does not bypass Oray's account or device verification.

## Where this fits in the ecosystem

Two good projects already cover the Sunlogin ecosystem:

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin): a Home Assistant custom integration (HACS) with a configuration flow. Great if you already use HA.
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl): a Windows/macOS graphical control center that manages Mijia devices and Sunlogin plugs. Closed source, with a trial and license.

**If you want a native Home Assistant entity or a desktop GUI, use one of those projects.** This project deliberately occupies a different niche:

| Project | Form | Best for | Runs on | License |
| --- | --- | --- | --- | --- |
| **This project** | CLI + local REST API + systemd / Docker | Scripts, cron, Node-RED, HA REST, custom dashboards, NAS automation | Linux / macOS / ARM64 always-on machines | MIT |
| [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin) | Home Assistant custom integration (HACS) | People who already use HA and want entities/config flow | Home Assistant | Apache-2.0 |
| [HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl) | Windows/macOS desktop app | People who want a GUI and also manage Mijia devices | Windows / macOS | Proprietary, trial + license |

In short: HA integrations and desktop clients are **user-facing entry points**; this project is a **local automation building block**. It does not bind to Home Assistant and is not trying to replace those projects. You can still use it from HA through the built-in RESTful Switch (see below), or run it on a machine without HA.

**One instance controls one selected plug.** If your account has several plugs, run `c1pro-bridge devices` first to list them, then select one with `--match` or `--sn`, or run one instance per plug with separate config directories and ports.

### What this project deliberately does not do

- It is not a Home Assistant custom component or HACS integration;
- It has no GUI, remote control center, subscription, or license;
- It does not reverse engineer the C1Pro-BLE-V3 BLE protocol or claim direct local control of stock firmware;
- It does not bypass Sunlogin account login, device verification, or access controls.

## Features

- **Local HTTP API**: `GET /status`, `POST /on`, `POST /off`, `GET /devices`;
- **Home Assistant friendly**: `/switch` supports GET state and POST control, so HA's built-in RESTful Switch works without HACS;
- **Complete CLI**: `login`, `login-qr`, `serve`, `status`, `on`, `off`, `devices`, `logout`;
- **Automatic token management**: reuses the access token and refreshes it; QR login fallback for new-device verification;
- **Device selection**: match by SN, model, or name fragment, or use an exact SN;
- **Credential storage**: macOS Keychain or a `0600` JSON file on Linux; the bridge itself is protected by a local token;
- **Built for always-on boxes**: systemd unit, systemd hardening options, environment configuration;
- **Linux / macOS / ARM64**, verified on Phicomm N1 / Armbian;
- **Loopback by default**: binding to a LAN address requires a local token;
- **Does not print raw API responses, account passwords, or tokens**.

## How it works

```text
                        your automation
        ┌───────────────────────────────────────┐
        │  curl / HA / Node-RED / cron / script │
        └───────────────────┬───────────────────┘
                            │ HTTP (loopback or LAN)
                            ▼
                 ┌──────────────────────┐
                 │    c1pro-bridge      │
                 │  HTTP API + CLI      │
                 └──────────┬───────────┘
                            │ HTTPS (Sunlogin cloud API)
                            ▼
                 ┌──────────────────────┐
                 │ Sunlogin cloud       │
                 └──────────┬───────────┘
                            │
                            ▼
                   ┌──────────────────┐
                   │  C1Pro smart plug│
                   └──────────────────┘
```

Credentials and tokens are stored locally. `/health` does not contact the cloud; `/status`, `/devices`, `/on`, and `/off` call the Sunlogin cloud API in real time, so they add network latency and require internet access.

## Supported devices and limitations

- Requires **Python 3.10+**; supports Linux and macOS;
- Verified on **Phicomm N1 / Armbian (arm64)**;
- Primary verified model: **C1Pro-BLE-V3 with stock firmware**;
- Other Sunlogin smart plugs may appear in the device list if the cloud reports them with `device_type == "sl_smartplug"`, but they have not been individually verified;
- Only relay index 0 is controlled (C1Pro is a single-outlet plug); multi-outlet models are not supported yet;
- The stock C1Pro-BLE-V3 firmware has no usable LAN protocol, so this project **requires the Sunlogin cloud**;
- No BLE/Wi-Fi local protocol implementation and no offline control;
- Oray's private HTTP API can change at any time;
- This tool does not safely unmount filesystems. **Do not cut power while disks are mounted or being written**, especially in a NAS.

## Quick start

```bash
git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git
cd sunlogin-c1pro-bridge

python3 -m venv .venv
. .venv/bin/activate
python -m pip install .

c1pro-bridge --version
```

Log in:

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

The password prompt is hidden. Credentials are saved to the macOS Keychain, or to `${C1PRO_CONFIG_DIR:-~/.config/c1pro-bridge}/credentials.json` on Linux with mode `0600`.

List the plugs in the account first (this uses the locally stored credentials and works before the bridge is running):

```bash
c1pro-bridge devices
```

Then start the bridge for one plug:

```bash
c1pro-bridge serve --match 1234
# or by exact serial number
c1pro-bridge serve --sn YOUR_EXACT_SN
```

Start the bridge:

```bash
c1pro-bridge serve --match 1234
```

It listens on `http://127.0.0.1:8787` by default. In another terminal:

```bash
curl http://127.0.0.1:8787/health
curl http://127.0.0.1:8787/status
curl -X POST http://127.0.0.1:8787/on
curl -X POST http://127.0.0.1:8787/off
```

> `on` and `off` change the real plug state. Confirm that you selected the correct device before using them, especially when the plug powers NAS disks.

## Logging in

### Password login

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

If Sunlogin requires new-device verification, the command prints `verification=required` and starts a temporary QR page. Scan it with the Sunlogin mobile app. The QR page listens on port `8789` by default (`--qr-port` changes it).

### QR login

```bash
c1pro-bridge login-qr
```

The command prints a `scan_url` and serves a temporary SVG QR page. Scan it with the Sunlogin mobile app. Use `--no-browser` on headless machines.

### Non-interactive login (optional)

```bash
export SUNLOGIN_USERNAME='YOUR_ORAY_ACCOUNT'
export SUNLOGIN_PASSWORD='YOUR_ORAY_PASSWORD'
c1pro-bridge login
```

Environment variables take priority over interactive input. They may be visible to the same user or root, so prefer interactive input unless you need automation.

### Logout

```bash
c1pro-bridge logout
```

Removes locally stored credentials and tokens. It does not affect the Sunlogin account itself.

## Running the bridge

### Local mode

```bash
c1pro-bridge serve --match 1234
```

Equivalent to:

- Listen on `127.0.0.1:8787`;
- Select the unique plug whose SN, model, or name contains `1234`;
- Control it through `/status`, `/on`, and `/off`.

If the account has only one plug, omit `--match` / `--sn`. `C1PRO_MATCH` and `C1PRO_SN` also work as environment variables; CLI arguments take priority.

### LAN mode

Binding to a non-loopback address **requires** a local token, otherwise startup fails:

```bash
export C1PRO_BRIDGE_TOKEN="$(openssl rand -hex 32)"
c1pro-bridge serve --host 0.0.0.0 --port 8787 --match 1234
```

Send the token with every request:

```bash
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/status

curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/on
```

The standard Bearer header is also accepted:

```bash
curl -H "Authorization: Bearer $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/status
```

To keep the token out of the environment, put it in a `0600` file:

```bash
export C1PRO_BRIDGE_TOKEN_FILE=/run/secrets/c1pro_bridge_token
c1pro-bridge serve --host 0.0.0.0 --match 1234
```

> Do not expose this plain-HTTP service directly to the internet. Put it behind a TLS reverse proxy and access controls if remote access is required.

## HTTP API

Except for `/health`, every request requires the token when `C1PRO_BRIDGE_TOKEN` is set. Without a token, the service should only be bound to loopback.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check; returns service version and selected plug; does not call the cloud |
| `GET` | `/status` | Live relay state of the selected plug |
| `GET` | `/devices` | List smart plugs in the account; marks the selected one |
| `POST` | `/on` | Turn the selected plug on |
| `POST` | `/off` | Turn the selected plug off |
| `GET` / `POST` | `/switch` | Home Assistant RESTful Switch compatibility: GET returns state, POST body is `on`/`off` |

### Example responses

```json
GET /health
{"ok":true,"service":"c1pro-bridge","version":"0.2.0","device":"C1Pro-BLE-V3","sn_last4":"1234"}

GET /status
{"ok":true,"state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234"}

GET /devices
{"ok":true,"selected":{"device":"C1Pro-BLE-V3","sn_last4":"1234"},"devices":[
  {"sn":"SN...","model":"C1Pro-BLE-V3","name":"NAS disk power","outletcount":1,"selected":true}
]}
```

`POST /switch` accepts plain `on` / `off` (also `1`, `0`, `true`, `false`) or JSON `{"state":"on"}`:

```bash
curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  --data 'off' http://192.168.1.50:8787/switch
```

Errors use the shape `{"ok":false,"error":"..."}`:

- `401`: missing or invalid token;
- `400`: unrecognized `/switch` body;
- `404`: unknown path or method mismatch;
- `502`: Sunlogin cloud request failed, token invalid, or device selection failed.

`GET /status` and `GET /switch` call the cloud every time; do not treat them as an instant local state source.

## Home Assistant without HACS

If you already use [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin), keeping it is fine. If you only want Home Assistant's built-in capabilities, use a **RESTful Switch**:

1. Add the bridge token to `secrets.yaml`:

```yaml
c1pro_bridge_token: "your C1PRO_BRIDGE_TOKEN"
```

2. Add to `configuration.yaml` (or a package):

```yaml
switch:
  - platform: rest
    name: "C1Pro NAS disks"
    resource: "http://192.168.1.50:8787/switch"
    state_resource: "http://192.168.1.50:8787/status"
    method: post
    body_on: "on"
    body_off: "off"
    is_on_template: "{{ value_json.state == 'on' }}"
    headers:
      X-Bridge-Token: !secret c1pro_bridge_token
    timeout: 15
```

A complete example is in [`examples/home-assistant.yaml`](examples/home-assistant.yaml).

3. Check the configuration and restart Home Assistant. A switch entity appears; its entity ID depends on the name and HA's slug rules.

Notes:

- `resource` is used for POST `on` / `off` and points to `/switch`;
- `state_resource` is used for GET state and points to `/status`;
- If Home Assistant runs in Docker, use the host's LAN address instead of `127.0.0.1` (inside the HA container, `127.0.0.1` is the container itself);
- Home Assistant must be able to reach port 8787 on the bridge host;
- This is plain YAML, not a custom component, so HACS is not needed and the bridge does not appear in the HA integrations list;
- The RESTful Switch polls `state_resource` at HA's default polling interval, and every `/status` call reaches the Sunlogin cloud. If you want a configurable or lower polling rate, use a `rest` sensor (with `scan_interval`) + `rest_command` + a `template` switch instead.

## NAS disk power use case

This project was originally built for a NAS: the C1Pro controls the power feed of the mechanical disks so they can be powered down when idle.

> **Warning**
>
> This project only controls a socket. It does not manage filesystem safety. Cutting power while a filesystem is mounted or being written can corrupt btrfs/ext4, degrade RAID, or lose data. Before connecting C1Pro to a NAS, confirm which disks it actually powers. If the system disk shares that socket, a remote power-off will take the whole NAS offline.

Recommended safe sequence:

1. Stop writes to the target disks: backups, rsync, transcoding, downloads, containers, and anything else using them;
2. Run `sync` so pending writes reach the disks;
3. Safely unmount the target volumes through the NAS UI or manually (for example `/vol2` and `/vol3`);
4. Confirm no process holds them, then call `POST /off`;
5. To restore, call `POST /on` and wait for disks to reappear, RAID/LVM to assemble, and filesystems to mount;
6. Read a directory or a small file to confirm the volumes are usable, then start dependent services.

Do not use this project as a replacement for the NAS's own safe-unmount, sleep, or UPS shutdown features. If the NAS vendor provides disk sleep or safe-eject support, prefer it. This project is for people who know exactly what they are powering and are willing to orchestrate the safe sequence themselves.

## Security notes

- **Loopback by default.** Binding to a non-loopback address requires `C1PRO_BRIDGE_TOKEN`; otherwise startup is refused;
- `C1PRO_BRIDGE_TOKEN` is a **local API token**, not your Sunlogin password. Generate it with `openssl rand -hex 32`;
- The token travels over plain HTTP. Use it only on a trusted LAN; use a TLS reverse proxy and extra access control for remote access;
- The Sunlogin account password is stored locally (a `0600` file on Linux, Keychain on macOS) so tokens can be refreshed and the bridge can log in again. Restrict access to the runtime user and host;
- Run as a dedicated system user (for example `c1pro`) and use the systemd hardening options;
- Even on loopback, setting `C1PRO_BRIDGE_TOKEN` is recommended: a malicious web page could otherwise send simple POST requests to the loopback address, and the token blocks them;
- `C1PRO_BRIDGE_TOKEN_FILE` is useful for systemd / Docker secrets so the token does not need to live in an environment variable;
- This project does not provide TLS, a user system, audit logging, or multi-tenant isolation. Put a reliable reverse proxy in front if remote access is needed.

## Configuration

| Environment variable | Description |
| --- | --- |
| `C1PRO_CONFIG_DIR` | Credential directory; defaults to `~/.config/c1pro-bridge` on Linux |
| `C1PRO_DISABLE_KEYCHAIN` | Set to `1` to force file storage on macOS (useful for tests) |
| `C1PRO_BRIDGE_TOKEN` | Local API token; required for a non-loopback bind |
| `C1PRO_BRIDGE_TOKEN_FILE` | Read the local API token from a file (lower priority than `C1PRO_BRIDGE_TOKEN`) |
| `C1PRO_HOST` | Default `serve` bind address; defaults to `127.0.0.1` |
| `C1PRO_PORT` | Default `serve` port; defaults to `8787` |
| `C1PRO_MATCH` | Plug match fragment (SN / model / name) |
| `C1PRO_SN` | Exact plug serial number |
| `SUNLOGIN_USERNAME` | Sunlogin account (pre-filled for login) |
| `SUNLOGIN_PASSWORD` | Sunlogin password (pre-filled for login; also used by `serve` to re-login) |
| `SUNLOGIN_TOKEN` | Preload an access token (usually unnecessary) |
| `SUNLOGIN_REFRESH_TOKEN` | Preload a refresh token (usually unnecessary) |
| `SUNLOGIN_AUTH_BASE` | Override the login/token endpoint (testing or proxy use) |
| `SUNLOGIN_PLUG_BASE` | Override the plug endpoint (testing or proxy use) |
| `SUNLOGIN_QR_BASE` | Override the QR endpoint (testing or proxy use) |

CLI arguments take priority over environment variables. `C1PRO_MATCH` / `C1PRO_SN` only select a device; they do not modify the Sunlogin account.

## systemd deployment

The repository includes [`systemd/c1pro-bridge.service`](systemd/c1pro-bridge.service) and [`systemd/bridge.env.example`](systemd/bridge.env.example).

```bash
# 1. Create a dedicated system user
id c1pro >/dev/null 2>&1 || \
  sudo useradd --system --home-dir /var/lib/c1pro-bridge \
  --shell /usr/sbin/nologin c1pro

# 2. Install the app in its own virtualenv
sudo git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git /opt/c1pro-bridge
sudo python3 -m venv /opt/c1pro-bridge/.venv
sudo /opt/c1pro-bridge/.venv/bin/pip install /opt/c1pro-bridge

# 3. Data directory and configuration
sudo install -d -o c1pro -g c1pro -m 0700 /var/lib/c1pro-bridge
sudo install -d -m 0755 /etc/c1pro-bridge
sudo cp /opt/c1pro-bridge/systemd/bridge.env.example /etc/c1pro-bridge/bridge.env
# Edit bridge.env: set C1PRO_BRIDGE_TOKEN and C1PRO_MATCH
sudo chmod 600 /etc/c1pro-bridge/bridge.env

# 4. Log in once as the service user
sudo -u c1pro env C1PRO_CONFIG_DIR=/var/lib/c1pro-bridge \
  /opt/c1pro-bridge/.venv/bin/c1pro-bridge login --account YOUR_ORAY_ACCOUNT

# 5. Install and start
sudo cp /opt/c1pro-bridge/systemd/c1pro-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now c1pro-bridge
sudo journalctl -u c1pro-bridge -f
```

`C1PRO_BRIDGE_TOKEN` in `bridge.env` is required for the `0.0.0.0` listener. Startup logs look like:

```text
listening=http://0.0.0.0:8787 device=C1Pro-BLE-V3 sn=***1234
```

If a USB or data disk is powered by the C1Pro, verify `status` and `on` / `off` in a controlled window before giving automation control.

## Docker deployment (optional)

Docker is mainly for Linux/NAS environments. The image runs as a non-root user and stores credentials in a named volume.

```bash
cp .env.example .env
# Edit .env: set C1PRO_BRIDGE_TOKEN and, with multiple plugs, C1PRO_MATCH

# Log in once; tokens are saved in the c1pro-data volume
docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT

# Start
docker compose up -d --build
docker compose logs -f c1pro-bridge
```

`compose.yaml` uses `network_mode: host` so the LAN API and QR login page are reachable through the host IP. Docker Desktop for macOS behaves differently; macOS users should use the native Python installation above.

If Docker Hub is difficult to reach, pass a mirror through the `BASE_IMAGE` build argument:

```bash
docker compose build --build-arg BASE_IMAGE=YOUR_MIRROR/library/python:3.12-slim
```

## Development and tests

```bash
python -m pip install .
python -m unittest discover -s tests -v
```

The tests use fake state and a local HTTP server. They never contact a Sunlogin account and never turn real plugs on or off. CI runs on Ubuntu (Python 3.10–3.13) and macOS (Python 3.12).

```bash
python -m compileall -q src
```

## FAQ

**Why do I have to scan a QR code?**

That is Sunlogin's new-device verification. This project does not bypass it. If password login reports `new_device_alert` / `token_verify_fail`, the bridge prompts for QR login; scan it with the Sunlogin mobile app.

**Why is `status` slower than a local switch?**

The stock C1Pro-BLE-V3 has no LAN control port, so `/status` calls the Sunlogin cloud. `/health` does not call the cloud and is fast, but it does not show the plug state.

**What is the difference between `C1PRO_BRIDGE_TOKEN` and the Sunlogin password?**

The first is a local API key that you generate. The second is your Sunlogin account password, stored locally and used by the bridge to obtain/refresh cloud tokens. Do not reuse the same value for both.

**Can one bridge control several plugs?**

One instance controls one selected plug. The account may contain several plugs; `c1pro-bridge devices` (no running bridge required) or `GET /devices` on a running bridge lists them. Use `--match` / `--sn` to select one. For several plugs, you can try running one instance per plug with separate `C1PRO_CONFIG_DIR` directories, ports, `--match` values, and separate logins. Whether Sunlogin allows multiple terminals online for one account depends on Oray's policy and is not fully verified by this project.

**Do C2, P1, P8 and other models work?**

The code lists devices whose `device_type` is `sl_smartplug`, but the implementation is verified on the C1Pro-BLE-V3. Other models depend on whether the cloud exposes the same `get_plug_status` / `set_plug_status` API. Test reports are welcome.

**Will the bridge toggle the plug by itself?**

No. The bridge has no scheduler and does not change state on its own; it only sends a control request when you call `/on`, `/off`, or `/switch`. `/status` and `/devices` are read-only.

**Can I expose it to the internet?**

Not recommended. It provides plain HTTP without TLS or a user system. Put it behind a trusted reverse proxy with TLS and access control if you need remote access.

**What if Oray changes the API?**

This is an unofficial project, and private API changes are a known risk. Check login and `/devices`, then open an issue with sanitized error codes. Do not post your account, password, tokens, or full serial numbers.

## Related projects

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin): Home Assistant custom integration (HACS);
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl): Windows/macOS control center for Mijia devices and Sunlogin plugs;
- [Home Assistant RESTful Switch](https://www.home-assistant.io/integrations/switch.rest/): the HA core integration used by the example above;
- Sunlogin / Oray: the device and cloud provider (this project is not affiliated).

## Roadmap

- Manage multiple devices / relays in one instance;
- Optional MQTT integration (not an HA custom component);
- Verify more Sunlogin smart-plug models;
- Better CLI localization and diagnostics;
- Issues and pull requests are welcome.

## Disclaimer

This is an unofficial interoperability project and is not affiliated with Sunlogin/Oray. Oray's private HTTP API may change at any time. This project does not provide any way to bypass account verification, device verification, or licensing restrictions.

You are responsible for confirming wiring, target devices, and data safety when controlling real hardware, especially NAS disk power. Data loss, hardware damage, or service interruptions caused by the use of this project are your own responsibility.

## License

[MIT](LICENSE)
