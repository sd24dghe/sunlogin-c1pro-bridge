# Changelog

All notable changes to this project are documented here.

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

[0.2.0]: https://github.com/sd24dghe/sunlogin-c1pro-bridge/compare/7fa1db4...main
[0.1.0]: https://github.com/sd24dghe/sunlogin-c1pro-bridge/releases/tag/v0.1.0
