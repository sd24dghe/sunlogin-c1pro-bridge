# Changelog

All notable changes to this project are documented here.

## [1.0.1] - 2027-01-02

### Added

- Proactive access-token refresh based on the JWT `exp` claim. Tokens are
  refreshed before expiry in both request paths and a background worker, with
  retry/backoff and fallback to the stored account credentials.
- `/healthz`, a public liveness endpoint with no cloud access; the Docker image
  now uses it for `HEALTHCHECK`.
- State cache and optimistic command handling:
  - `POST /on`, `/off`, and `/switch` return immediately with `pending: true`;
  - a background worker sends the cloud command and polls for confirmation;
  - `/status` uses a short configurable cache and supports `?fresh=1`;
  - `GET /profiles?refresh=1` refreshes every profile.
- Multi-account profiles (`profiles.json`): multiple Oray accounts in one
  bridge process, per-profile credentials and Keychain namespace, per-profile
  device selection, `/profiles` endpoint, `--profile` CLI options, and
  profile-aware HTTP routing (`?profile=`).
- Optional MQTT output: state publishing, command subscription, retained state,
  bridge availability LWT, and Home Assistant MQTT discovery.
- Native Home Assistant custom integration under `custom_components/c1pro_bridge`
  with config flow, coordinator polling, one switch per profile, and legacy
  bridge fallback. Includes `hacs.json`, translations, and a hassfest workflow.
- One-command installer (`install.sh`) with pip + systemd and Docker + Compose
  modes, interactive/non-interactive login, token generation, autostart,
  dry-run, MQTT options, and preservation of existing configuration.
- Published multi-arch Docker image workflow (GHCR, `linux/amd64` +
  `linux/arm64`), plus `HEALTHCHECK`.
- New tests for proactive refresh, state cache, optimistic confirmation,
  profiles, HTTP routing, and MQTT; the suite now has 37 tests.

### Changed

- `/status` is cache-backed by default (`C1PRO_STATE_CACHE_TTL`, default 5s).
- `/on`, `/off`, and `/switch` are optimistic; the background worker confirms
  the cloud state.
- The systemd example reads `C1PRO_HOST`, `C1PRO_PORT`, profiles, and MQTT
  options from `bridge.env` instead of hard-coding host/port on the command line.
- The Docker image installs `paho-mqtt` and includes the public healthcheck.
- Version bumped to `1.0.1`.

### Fixed

- Token refresh no longer waits for a failed cloud request before refreshing.
- Background workers no longer prompt for credentials in a non-interactive
  service.
- Home Assistant integration can discover and control all profiles, not just
  the default one.

 - 2027-01-02

## [0.2.0] - 2027-01-02

### Added

- Chinese README as the primary documentation, with a full English translation.
- An explicit positioning section comparing this project with the Home Assistant
  integration [`cx3Y/sunlogin`](https://github.com/cx3Y/sunlogin) and
  [`HomeAssistantControl`](https://github.com/yuan-xin-9997/HomeAssistantControl),
  plus a "what this project does not do" section.
- `GET /devices` for LAN clients, plus a local `c1pro-bridge devices` command
  that lists plugs using stored credentials and works before the bridge starts.
- `GET /switch` and `POST /switch` for Home Assistant's built-in RESTful Switch
  (`POST` body `on` / `off`, or JSON `{"state": "on"}`).
- Home Assistant YAML example in `examples/home-assistant.yaml`.
- `C1PRO_BRIDGE_TOKEN_FILE` for systemd / Docker secret files.
- `C1PRO_HOST`, `C1PRO_PORT`, `C1PRO_MATCH`, and `C1PRO_SN` environment
  defaults for `serve`.
- Optional password/account preload for `c1pro-bridge login` from
  `SUNLOGIN_USERNAME` / `SUNLOGIN_PASSWORD`.
- Dockerfile (with a `BASE_IMAGE` build argument for mirrors), `compose.yaml`,
  and `.env.example`.
- GitHub Actions CI for Python 3.10–3.13 on Ubuntu and Python 3.12 on macOS.
- Expanded test suite: 20 tests covering API helpers, credential storage,
  token refresh, device summaries, the local `devices` command, and all HTTP
  endpoints (mocked state; no real plugs are toggled).

### Changed

- Credential file updates are now atomic per `update()` call, and the
  credential store and `BridgeState` are guarded by re-entrant locks.
- The bridge relies on `C1PRO_MATCH` from `bridge.env` in the systemd example
  instead of expanding `${C1PRO_MATCH}` into an empty argument.
- JSON responses are parsed directly instead of round-tripping through a
  temporary file.
- CLI error output no longer produces a doubled `error=error=` prefix for
  common API errors.
- Version bumped to `0.2.0`.

### Fixed

- Empty credential values (for example, a missing refresh token) now clear the
  stale value instead of being silently ignored.
- Concurrent requests can no longer race while refreshing tokens or writing the
  credentials file.
- `server_version` now follows the package version instead of a hard-coded
  `0.1`.

## [0.1.0] - 2027-01-01

- Initial release: local HTTP API, CLI, password/QR login, token refresh,
  credential storage, loopback/LAN modes, and a systemd example.

[1.0.1]: https://github.com/sd24dghe/sunlogin-c1pro-bridge/releases/tag/v1.0.1
[0.2.0]: https://github.com/sd24dghe/sunlogin-c1pro-bridge/compare/7fa1db4...e5b9d5d
[0.1.0]: https://github.com/sd24dghe/sunlogin-c1pro-bridge/commit/7fa1db4
