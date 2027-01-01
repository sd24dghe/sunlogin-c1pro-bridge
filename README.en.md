<div align="center">

# Sunlogin C1Pro Local Bridge

**Turn a Sunlogin C1Pro smart plug into a local switch that any script, HA instance, or MQTT hub can call.**

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/sd24dghe/sunlogin-c1pro-bridge)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/ghcr.io-sunlogin--c1pro--bridge-2496ED?logo=docker&logoColor=white)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/pkgs/container/sunlogin-c1pro-bridge)

</div>

> A headless local HTTP bridge, CLI, optional MQTT publisher, and optional Home Assistant integration. It handles Sunlogin login, token refresh, QR verification, device selection, and state confirmation. Your automation only needs `curl`, Home Assistant, MQTT, or a few lines of script.

**Quick links:** [One-click install](#one-click-install) · [Multi-account](#login-and-multi-account) · [HTTP API](#http-api) · [Home Assistant](#home-assistant) · [MQTT](#mqtt) · [NAS disk power](#nas-disk-power) · [Security](#security)

---

## Why this project exists

Stock C1Pro-BLE-V3 firmware has no LAN control port. Control requests go through the Sunlogin cloud. From a script, that means account login, expiring tokens, new-device verification, device selection, and state confirmation.

This project wraps all of that in a small local daemon:

- Runs on a NAS, N1/Armbian box, Raspberry Pi, router, or Mac;
- Logs in to your Sunlogin account and exposes a local REST API;
- Optionally publishes state to MQTT with Home Assistant discovery;
- Ships a small Home Assistant custom integration that discovers every account profile on the bridge;
- Your scripts, Home Assistant, Node-RED, monitoring, or cron only talk to `http://127.0.0.1:8787`.

The author runs it on a **Phicomm N1 (Armbian, arm64)** to control the power feed of NAS hard disks. This is not an official Oray/Sunlogin product and does not bypass Oray's account or device verification.

## Where this fits in the ecosystem

Two good projects already cover the Sunlogin ecosystem:

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin): a Home Assistant custom integration (HACS) that handles Sunlogin inside HA.
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl): a closed-source Windows/macOS GUI control center for Mijia devices and Sunlogin plugs.

This project occupies a different niche: a **local control plane** rather than just an HA integration or desktop app.

| Project | Form | Best for | Runs on | License |
| --- | --- | --- | --- | --- |
| **This project** | CLI + local REST + MQTT + optional HA adapter + systemd/Docker | Scripts, cron, HA, MQTT, Node-RED, custom dashboards, NAS automation | Linux / macOS / ARM64 always-on machines | MIT |
| [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin) | Home Assistant custom integration (HACS) | People whose only goal is adding an entity inside HA | Home Assistant | Apache-2.0 |
| [HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl) | Windows/macOS desktop app | People who want a GUI and also manage Mijia devices | Windows / macOS | Proprietary |

The trade-off:

- **cx3Y/sunlogin** handles Sunlogin login and cloud access inside HA. If you only need an HA entity and do not want to run another service, it may be simpler.
- **This project** keeps Oray credentials, token refresh, multi-account profiles, MQTT, and CLI in one independent daemon. HA is a thin client. Another system can use the same bridge at the same time.
- **HomeAssistantControl** is a GUI/commercial product; this project is MIT-licensed, headless, and auditable.

### What this project deliberately does not do

- No desktop GUI, remote control center, subscription, or license;
- No BLE protocol reverse engineering for stock C1Pro-BLE-V3 firmware;
- No bypass of Sunlogin account login, device verification, or access controls;
- Home Assistant never receives your Sunlogin password; the HA adapter only stores the local bridge token.

## Features

- **Local HTTP API**: `/healthz`, `/health`, `/profiles`, `/status`, `/devices`, `/on`, `/off`, `/switch`;
- **CLI first**: `login`, `login-qr`, `serve`, `status`, `on`, `off`, `devices`, `logout`;
- **State cache + optimistic updates**: `POST /on` / `/off` return immediately; a background worker sends the cloud command and polls for confirmation;
- **Proactive token refresh**: decodes the JWT `exp` and refreshes ahead of expiry; a background worker maintains the session;
- **Multi-account profiles**: one bridge process can manage several Oray accounts, each with its selected plug;
- **Optional MQTT**: state publishing, command subscription, and Home Assistant MQTT discovery;
- **Optional Home Assistant integration**: config flow, automatic profile discovery, one switch per profile;
- **Home Assistant RESTful Switch**: a YAML-only alternative without custom components;
- **Credential security**: macOS Keychain or Linux `0600` files; optional local API token; systemd hardening;
- **One-command installer**: `install.sh` offers pip + systemd or Docker + autostart;
- **Docker image**: multi-arch `amd64` / `arm64`, published on GHCR;
- **Linux / macOS / ARM64**: suitable for N1, NAS, Raspberry Pi, and routers.

## How it works

```text
                    your automation
        ┌────────────────────────────────────────────┐
        │ curl / HA / MQTT / Node-RED / cron / script │
        └───────────────┬────────────────────────────┘
                        │ local HTTP 8787 / MQTT
                        ▼
              ┌──────────────────────┐
              │    c1pro-bridge      │
              │ CLI + REST + MQTT   │
              │ state cache/worker   │
              └──────────┬───────────┘
                         │ HTTPS (Sunlogin cloud API)
                         ▼
                ┌──────────────────┐
                │ Sunlogin cloud   │
                └────────┬─────────┘
                         │
                         ▼
                  ┌────────────┐
                  │ C1Pro plug │
                  └────────────┘
```

The HA adapter and MQTT talk only to the local bridge. Oray credentials and refresh tokens stay on the bridge host. `/healthz` never calls the cloud; `/status`, `/profiles?refresh=1`, `/on`, and `/off` call it as needed.

## Supported devices and limitations

- Requires **Python 3.10+**; supports Linux and macOS;
- Verified on **Phicomm N1 / Armbian (arm64)**;
- Primary verified model: **C1Pro-BLE-V3 (stock firmware, cloud-controlled)**;
- Other Sunlogin smart plugs may appear in the device list if the cloud reports `device_type == "sl_smartplug"`, but they have not been individually verified;
- Only relay index 0 is supported (C1Pro is a single-outlet plug); multi-outlet models are not supported yet;
- Stock C1Pro-BLE-V3 firmware has no usable LAN protocol, so this project **requires the Sunlogin cloud**;
- No BLE/Wi-Fi local protocol implementation and no offline control;
- **One profile controls one selected plug.** For several plugs on one Oray account, create multiple profiles (with separate logins) or run multiple instances;
- Oray's private HTTP API can change at any time;
- The tool does not safely unmount filesystems. **Do not cut power while disks are mounted or being written**; see [NAS disk power](#nas-disk-power).

## One-click install

Download the script first so login prompts and token output remain interactive:

```bash
curl -fsSL https://raw.githubusercontent.com/sd24dghe/sunlogin-c1pro-bridge/main/install.sh -o install.sh
sudo bash install.sh
```

The script offers **pip + systemd** or **Docker + Compose**, generates the local token, installs autostart, and attempts the Sunlogin login.

Non-interactive examples:

```bash
sudo bash install.sh --pip --match 1234
sudo bash install.sh --docker --mqtt-host 192.168.1.10
sudo bash install.sh --pip --dry-run
```

The installer:

- Installs missing pip dependencies (on apt-based systems);
- Writes `/etc/c1pro-bridge/bridge.env` (pip) or `compose.yaml` + `.env` (Docker);
- Generates and prints the local API token;
- Attempts `c1pro-bridge login` when an interactive terminal is available (`--no-login` skips it);
- Configures systemd or Docker Compose autostart;
- Preserves an existing `bridge.env` / `.env` and token on reruns.

> The script installs the bridge service only. The Home Assistant custom component requires an existing HA installation; install it via HACS or manual copy as described below.

## Install A: pip / single command

```bash
git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git
cd sunlogin-c1pro-bridge

python3 -m venv .venv
. .venv/bin/activate
python -m pip install .

c1pro-bridge --version
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
c1pro-bridge serve --match 1234
```

Or install directly without cloning:

```bash
python3 -m pip install "git+https://github.com/sd24dghe/sunlogin-c1pro-bridge.git@v1.0.1"
```

The pip path remains the primary mode. `install.sh --pip` adds a system user, systemd unit, and autostart around the same CLI.

## Install B: Docker

The image is published on the **GitHub Container Registry**:

```bash
docker pull ghcr.io/sd24dghe/sunlogin-c1pro-bridge:1.0.1
```

Using the repository [`compose.yaml`](compose.yaml):

```bash
cp .env.example .env
# edit .env: set C1PRO_BRIDGE_TOKEN and, with multiple plugs, C1PRO_MATCH

docker compose pull
docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT
docker compose up -d
docker compose logs -f c1pro-bridge
```

`compose.yaml` uses `network_mode: host` so the LAN API and QR login page are reachable through the host IP. The image supports `linux/amd64` and `linux/arm64` and includes a `/healthz` healthcheck.

For restricted networks, pass a base image mirror to the build:

```bash
docker compose build --build-arg BASE_IMAGE=YOUR_MIRROR/library/python:3.12-slim
```

## Login and multi-account

### Single account

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

If Sunlogin requires new-device verification, the command prints `verification=required` and starts a temporary QR page. Scan it with the Sunlogin mobile app. Credentials are stored in the macOS Keychain or in `${C1PRO_CONFIG_DIR:-~/.config/c1pro-bridge}/credentials.json` (`0600`) on Linux.

QR login:

```bash
c1pro-bridge login-qr
```

Logout:

```bash
c1pro-bridge logout
```

### Profiles

One bridge process can manage several Oray accounts via `profiles.json`. Each profile selects one plug (`match` or exact `sn`).

Default location: `$C1PRO_CONFIG_DIR/profiles.json` (under systemd: `/var/lib/c1pro-bridge/profiles.json`). `--profiles-file` / `C1PRO_PROFILES_FILE` overrides it. See [`examples/profiles.example.json`](examples/profiles.example.json):

```json
{
  "default": "home",
  "profiles": [
    { "name": "home", "match": "1234" },
    { "name": "office", "sn": "YOUR_EXACT_SERIAL_NUMBER" }
  ]
}
```

Each profile has its own credential directory under `profiles/<name>/` and a namespaced Keychain entry on macOS. Log in separately:

```bash
c1pro-bridge login --profile home --account ACCOUNT_A
c1pro-bridge login --profile office --account ACCOUNT_B
c1pro-bridge devices --profile home
```

Start the bridge (profiles are auto-discovered):

```bash
c1pro-bridge serve
# or explicitly:
c1pro-bridge serve --profiles-file /var/lib/c1pro-bridge/profiles.json --default-profile home
```

Use a profile:

```bash
c1pro-bridge status --profile office
c1pro-bridge on --profile office
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  "http://192.168.1.50:8787/status?profile=office"
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/profiles
```

- One profile controls one selected plug;
- Profile names are limited to letters, digits, `_`, `.`, `-` (max 32 characters);
- A failed profile does not stop other profiles; it stays in an error state and is retried in the background;
- The HA integration turns every profile in `/profiles` into a switch; MQTT publishes one device per profile.

## Session refresh

- The bridge decodes the access-token JWT `exp`;
- It refreshes `C1PRO_REFRESH_MARGIN` seconds before expiry (default 600);
- A background worker checks every two seconds, and each bridge request checks before using the token;
- If refresh fails, it keeps a still-valid access token and retries after `C1PRO_REFRESH_RETRY_INTERVAL` (default 30s);
- If the refresh token is also invalid, it falls back to the stored account credentials, optionally with QR verification.

## Running the bridge

### Local mode

```bash
c1pro-bridge serve --match 1234
```

If the account has one plug, omit `--match` / `--sn`. `C1PRO_MATCH` / `C1PRO_SN` also work.

### LAN mode

A token is mandatory when binding to a non-loopback address:

```bash
export C1PRO_BRIDGE_TOKEN="$(openssl rand -hex 32)"
c1pro-bridge serve --host 0.0.0.0 --port 8787 --match 1234
```

Requests carry the token:

```bash
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/status
curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/on
```

`Authorization: Bearer <token>` is also accepted. `C1PRO_BRIDGE_TOKEN_FILE` reads the token from a file.

> Do not expose this plain-HTTP service directly to the internet. Put it behind a TLS reverse proxy if remote access is required.

### State cache and optimistic updates

- `POST /on`, `/off`, and `/switch` return immediately with `state` and `pending: true`; `source` is `optimistic`;
- A background worker sends the cloud command and polls for confirmation; `source` becomes `confirmed` (or `error` on failure);
- `/status` uses a short cache (`C1PRO_STATE_CACHE_TTL`, default 5s); add `?fresh=1` to force a cloud query;
- `GET /profiles?refresh=1` refreshes every profile; the HA adapter uses it;
- While a command is pending, `/status` returns the optimistic state and `pending: true`.

### Health checks

- `GET /healthz`: public, no cloud call, returns the service version; suitable for Docker/systemd probes;
- `GET /health`: requires the token and returns the default profile's device identity.

## HTTP API

Except for `/healthz`, every request requires the token when `C1PRO_BRIDGE_TOKEN` is set.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/healthz` | Public liveness probe; no cloud access |
| `GET` | `/health` | Authenticated default-profile identity |
| `GET` | `/profiles` | All profiles, devices, auth errors, cached state; `?refresh=1` forces cloud state |
| `GET` | `/status` | Default profile; supports `?profile=` and `?fresh=1` |
| `GET` | `/devices` | Plugs in an account; supports `?profile=` |
| `POST` | `/on` | Returns an optimistic state immediately; supports `?profile=` |
| `POST` | `/off` | Returns an optimistic state immediately; supports `?profile=` |
| `GET` / `POST` | `/switch` | HA RESTful Switch compatibility; POST body `on`/`off`; supports `?profile=` |

`POST /switch` accepts plain `on` / `off` (also `1`, `0`, `true`, `false`) or JSON `{"state":"on"}`.

### Example responses

```json
GET /healthz
{"ok":true,"service":"c1pro-bridge","version":"1.0.1"}

GET /status
{"ok":true,"profile":"home","state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234",
 "pending":false,"cached":true,"source":"cloud","age_ms":412}

GET /profiles
{"ok":true,"service":"c1pro-bridge","version":"1.0.1","default":"home","profiles":[
  {"profile":"home","device":"C1Pro-BLE-V3","name":"NAS disk power","sn":"SN...",
   "sn_last4":"1234","available":true,"error":"","pending":false,
   "source":"cloud","state":"on","age_ms":412}
]}

POST /on?profile=home
{"ok":true,"profile":"home","state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234",
 "pending":true,"cached":true,"source":"optimistic","age_ms":0}
```

Errors use `{"ok":false,"error":"..."}`:

- `401`: missing/invalid token;
- `400`: invalid `/switch` body;
- `404`: unknown path or `profile_not_found`;
- `502`: cloud request failed, token invalid, or device selection failed.

## Home Assistant

**The bridge does not require Home Assistant.** If you do not use HA, skip this section. Use one of the three options below when you want HA switches.

### Option 1: Native integration (recommended, multi-account)

The repository includes a thin HA custom integration in [`custom_components/c1pro_bridge`](custom_components/c1pro_bridge). It talks only to the local bridge and never stores Oray credentials.

**HACS:**

1. HACS → Integrations → menu → Custom repositories;
2. Add `https://github.com/sd24dghe/sunlogin-c1pro-bridge` as type **Integration**;
3. Install **Sunlogin C1Pro Bridge**;
4. Restart Home Assistant;
5. Settings → Devices & Services → Add integration → **Sunlogin C1Pro Bridge**;
6. Enter the bridge URL (for example `http://192.168.1.50:8787`) and local API token.

**Manual:** copy `custom_components/c1pro_bridge` into your HA config directory, restart HA, then add the integration.

The integration:

- Calls `/profiles?refresh=1` and discovers every account profile;
- Creates one switch per profile;
- Refreshes every 30 seconds;
- Controls devices through `/on` / `/off?profile=...`;
- Falls back to `/health` + `/status` for older 0.2.x bridges.

HA must be able to reach the bridge port. Use the bridge's LAN IP, not `127.0.0.1` (unless HA and the bridge share a network namespace). If `C1PRO_BRIDGE_TOKEN` is set, use the same token.

### Option 2: RESTful Switch (YAML only, no custom component)

```yaml
# secrets.yaml
c1pro_bridge_token: "YOUR_C1PRO_BRIDGE_TOKEN"

# configuration.yaml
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

- The RESTful Switch controls only the default profile; for multi-account use the native integration, add `?profile=...` to both resources, or use MQTT;
- RESTful Switch polls `state_resource` at HA's default interval; for a lower/configurable rate, use a `rest` sensor (`scan_interval`) plus `rest_command` and a `template` switch.

### Option 3: MQTT discovery

Enable the bridge's MQTT output; HA's MQTT integration discovers every profile automatically (a configured MQTT broker is required). See below.

> Pick one option. Enabling both the native integration and MQTT discovery creates duplicate entities.

## MQTT

Enable:

```bash
c1pro-bridge serve \
  --mqtt --mqtt-host 192.168.1.10 --mqtt-port 1883 \
  --mqtt-username USER --mqtt-password PASS
```

Or via environment (systemd/Docker friendly):

```bash
C1PRO_MQTT=1
C1PRO_MQTT_HOST=192.168.1.10
C1PRO_MQTT_PORT=1883
C1PRO_MQTT_USERNAME=USER
C1PRO_MQTT_PASSWORD=PASS
C1PRO_MQTT_TOPIC_PREFIX=c1pro-bridge
```

Behavior:

- State topic: `<topic-prefix>/<profile>_<sn-hash>/state` (`ON` / `OFF`, retained);
- Command topic: `<topic-prefix>/<profile>_<sn-hash>/set`;
- Discovery topic: `<discovery-prefix>/switch/c1pro_bridge_<profile>_<sn-hash>/config`;
- Shared availability topic: `<topic-prefix>/availability`, LWT `offline`;
- Cloud state is polled every `C1PRO_MQTT_POLL_INTERVAL` (default 30s) and published on change;
- Supports `--mqtt-tls`, `--mqtt-client-id`, and `--no-mqtt-discovery`.

When running multiple bridge instances, use distinct `C1PRO_MQTT_TOPIC_PREFIX` or `C1PRO_MQTT_CLIENT_ID` values. MQTT commands change real plug state; configure broker authentication and never expose command topics to untrusted devices.

## NAS disk power

The original use case: C1Pro controls the power feed of NAS hard disks so they can be powered down when idle.

> **Warning**
>
> This project only controls a socket. It does not manage filesystem safety. Cutting power while a filesystem is mounted or being written can corrupt btrfs/ext4, degrade RAID, or lose data. Confirm which disks the plug actually powers. If the system disk shares that socket, a remote power-off takes the whole NAS offline.

Recommended sequence:

1. Stop writes to the target disks (backups, rsync, transcoding, downloads, containers);
2. Run `sync`;
3. Safely unmount the volumes through the NAS UI or manually;
4. Confirm no process holds them, then `POST /off`;
5. Restore with `POST /on`, wait for disks, RAID/LVM, and mounts;
6. Read a directory or small file, then start dependent services.

Do not substitute this project for the NAS's safe unmount, sleep, or UPS shutdown features.

## Security

- **Loopback by default**; binding to a LAN address requires `C1PRO_BRIDGE_TOKEN`;
- `/healthz` is public and contains no device data; all other endpoints require the token;
- `C1PRO_BRIDGE_TOKEN` is a **local API token**, not your Sunlogin password;
- Token and API traffic are plain HTTP; use only on a trusted LAN, or a TLS reverse proxy with access control;
- The Sunlogin password is stored locally (Linux `0600` file, macOS Keychain) for token refresh and re-login; profiles have separate credential directories/Keychain namespaces;
- Run as a dedicated user (`c1pro`) and use the systemd hardening options;
- The HA adapter needs only the local bridge token; MQTT only talks to the local bridge; neither needs Oray credentials;
- Secure the MQTT broker: command topics can control the plug.

## Configuration

| Environment variable | Description |
| --- | --- |
| `C1PRO_CONFIG_DIR` | Base credential/config directory |
| `C1PRO_DISABLE_KEYCHAIN` | Set to `1` to force file storage on macOS |
| `C1PRO_BRIDGE_TOKEN` / `C1PRO_BRIDGE_TOKEN_FILE` | Local API token or a file containing it |
| `C1PRO_HOST` / `C1PRO_PORT` | `serve` bind address/port (default `127.0.0.1:8787`) |
| `C1PRO_MATCH` / `C1PRO_SN` | Single-account device selection |
| `C1PRO_PROFILES_FILE` / `C1PRO_DEFAULT_PROFILE` | Multi-account profiles file/default |
| `C1PRO_MQTT` / `C1PRO_MQTT_HOST` / `C1PRO_MQTT_PORT` | Enable MQTT and set the broker |
| `C1PRO_MQTT_USERNAME` / `C1PRO_MQTT_PASSWORD` | MQTT authentication |
| `C1PRO_MQTT_TOPIC_PREFIX` / `C1PRO_MQTT_DISCOVERY_PREFIX` | MQTT topic/discovery prefixes |
| `C1PRO_MQTT_DISCOVERY` / `C1PRO_MQTT_TLS` | Discovery toggle / TLS |
| `C1PRO_MQTT_POLL_INTERVAL` / `C1PRO_MQTT_CLIENT_ID` | Polling interval / client id |
| `C1PRO_REFRESH_MARGIN` / `C1PRO_REFRESH_RETRY_INTERVAL` | Proactive refresh margin/retry |
| `C1PRO_STATE_CACHE_TTL` | `/status` cache TTL (default 5s) |
| `C1PRO_CONFIRM_TIMEOUT` / `C1PRO_CONFIRM_INTERVAL` | Optimistic confirmation timeout/interval |
| `C1PRO_AUTH_RETRY_INTERVAL` | Login retry interval |
| `SUNLOGIN_USERNAME` / `SUNLOGIN_PASSWORD` | Preload Sunlogin account credentials |
| `SUNLOGIN_TOKEN` / `SUNLOGIN_REFRESH_TOKEN` | Preload tokens |
| `SUNLOGIN_AUTH_BASE` / `SUNLOGIN_PLUG_BASE` / `SUNLOGIN_QR_BASE` | Endpoint overrides |

## systemd and Docker

The repository includes [`systemd/c1pro-bridge.service`](systemd/c1pro-bridge.service) and [`systemd/bridge.env.example`](systemd/bridge.env.example). The unit reads host, port, token, match, profiles, and MQTT options from `bridge.env`.

Docker deployment uses [`compose.yaml`](compose.yaml) and the GHCR image. The image's default `/healthz` healthcheck uses the public endpoint.

For complete step-by-step commands, see the [Chinese README](README.md) or use `install.sh`, which generates both configurations.

## Development and tests

```bash
python -m pip install .
python -m unittest discover -s tests -v
```

Tests use simulated state and local HTTP servers; they never contact a Sunlogin account or toggle a real plug. They cover proactive token refresh, caching, optimistic confirmation, profiles, HTTP endpoints, and MQTT payloads.

CI runs on Ubuntu (Python 3.10–3.13) and macOS (Python 3.12), validates the HA integration with hassfest, and builds multi-arch Docker images on `v*` tags.

## FAQ

**Do I need Home Assistant?**

No. The bridge, CLI, HTTP API, MQTT, systemd, and Docker work independently. HA is optional and only needed if you want HA switch entities.

**Why did `/on` return before the plug changed?**

`pending: true` means the background worker is still confirming. Wait for `source: confirmed`, or inspect `/profiles` and the logs.

**Why is `/status` sometimes cached?**

The default cache TTL is 5 seconds. Add `?fresh=1` for a live cloud query; `/profiles?refresh=1` forces all profiles.

**How do I configure two Oray accounts?**

Create `profiles.json` with one profile per account and device, then `c1pro-bridge login --profile NAME` for each. The service auto-discovers profiles; the HA integration creates one switch per profile.

**One Oray account has several plugs?**

One profile selects one plug. Create multiple profiles for the same account with different `sn` values (each logs in separately), or run multiple instances. Per-account multi-device management is not implemented yet.

**Do other models work?**

Devices whose `device_type` is `sl_smartplug` are listed, but the implementation is verified on C1Pro-BLE-V3. Other models depend on the same cloud endpoints.

**Will it toggle by itself?**

No. The bridge has no scheduler. It only sends control requests when you call `/on`, `/off`, `/switch`, or publish an MQTT command. Read-only endpoints include `/status`, `/profiles`, and `/devices`.

**How do I upgrade?**

```bash
git pull
python -m pip install .
sudo systemctl restart c1pro-bridge
```

Or rerun `install.sh` (it preserves existing token/config); Docker users run `docker compose pull && docker compose up -d`.

**Where is the Docker image?**

`ghcr.io/sd24dghe/sunlogin-c1pro-bridge:1.0.1` (multi-arch). Build locally from the repository if GHCR is unreachable.

## Related projects

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin): Home Assistant custom integration (HACS);
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl): Windows/macOS control center for Mijia devices and Sunlogin plugs;
- [Home Assistant RESTful Switch](https://www.home-assistant.io/integrations/switch.rest/): the HA core integration used by Option 2;
- Sunlogin / Oray: the device and cloud provider (not affiliated).

## Roadmap

- Multiple devices per account in one profile;
- MQTT TLS/auth tests and more templates;
- Verify more Sunlogin smart-plug models;
- More CLI localization and diagnostics;
- Issues and pull requests are welcome.

## Disclaimer

This is an unofficial interoperability project and is not affiliated with Sunlogin/Oray. Oray's private HTTP API may change at any time. This project does not provide any way to bypass account verification, device verification, or licensing restrictions.

You are responsible for confirming wiring, target devices, and data safety when controlling real hardware, especially NAS disk power.

## License

[MIT](LICENSE)

See [`CHANGELOG.md`](CHANGELOG.md) for release notes.
