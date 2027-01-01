<div align="center">

# 向日葵 C1Pro 本地控制桥

**把向日葵 C1Pro 变成一个任何脚本、任何自动化系统都能调用的本地开关。**

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/sd24dghe/sunlogin-c1pro-bridge)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Docker](https://img.shields.io/badge/ghcr.io-sunlogin--c1pro--bridge-2496ED?logo=docker&logoColor=white)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/pkgs/container/sunlogin-c1pro-bridge)

</div>

> 一个无界面的本地 HTTP 桥 + CLI + 可选 MQTT + 可选 Home Assistant 适配器。它替你处理向日葵账号登录、令牌刷新、二维码验证、设备选择和状态确认；你的自动化系统只需要 `curl`、Home Assistant、MQTT 或几行脚本。

**快速导航：** [一键安装](#一键安装) · [多账号](#登录与多账号) · [HTTP API](#http-api) · [Home Assistant](#home-assistant) · [MQTT](#mqtt) · [NAS 硬盘供电](#nas-硬盘供电场景) · [安全说明](#安全说明)

---

## 为什么做这个项目

向日葵 C1Pro-BLE-V3 的官方固件没有暴露局域网控制端口，控制请求需要经过向日葵云端。对于「我想用脚本控制插座」的人来说，中间还隔着账号登录、访问令牌过期、新设备验证、设备匹配、状态确认等一堆事情。

这个项目把这些事情收进一个很小的本地守护进程里：

- 它运行在你的 NAS、N1、树莓派、软路由或 Mac 上；
- 它登录你的向日葵账号，把云 API 封装成本地 REST；
- 它可以把状态发布到 MQTT，并带 Home Assistant 自动发现；
- 它提供一个轻量的 Home Assistant 自定义集成，能自动发现桥接里的所有账号 profile；
- 你的脚本、Home Assistant、Node-RED、监控系统或定时任务，只需要访问 `http://127.0.0.1:8787`。

作者的实际部署环境是 **Phicomm N1（Armbian，arm64）**，用来控制 NAS 机械硬盘的供电。这个项目不是向日葵官方产品，也不绕过向日葵的账号或设备验证。

## 生态位：我们和现有项目有什么不同

向日葵生态里已经有两个很好的项目：

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin)：面向 Home Assistant 的直接集成，可以通过 HACS 安装，适合只想在 HA 里添加实体的人。
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl)：Windows/macOS 图形控制中心，同时管理米家设备和向日葵插座，闭源、带试用和授权。

本项目选择的是另一个生态位：**本地控制底座**，而不是只做一个 HA 集成或桌面客户端。

| 项目 | 形态 | 适合谁 | 运行位置 | 授权 |
| --- | --- | --- | --- | --- |
| **本项目** | CLI + 本地 REST + MQTT + 可选 HA 适配器 + systemd/Docker | 想用脚本、cron、HA、MQTT、Node-RED 或自建平台控制插座的人 | Linux / macOS / ARM64 常开设备 | MIT |
| [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin) | Home Assistant 自定义集成（HACS） | 已经在用 HA，希望直接在 HA 里添加实体的人 | Home Assistant | Apache-2.0 |
| [HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl) | Windows/macOS 图形应用 | 想要图形界面、希望同时管理米家和向日葵设备的人 | Windows / macOS | 闭源，试用 + 授权 |

具体区别：

- **cx3Y/sunlogin** 在 HA 进程里直接处理向日葵登录和云 API；本项目把登录、token、多账号、MQTT、CLI 放在一个独立的本地守护进程里，HA 只是一个薄客户端。
- **HomeAssistantControl** 是带 GUI 的闭源/授权软件；本项目是 MIT 开源、无界面、可审计的常驻服务。
- **本项目** 的 HA 适配器不是必须的：你可以只用 CLI、cron、curl、Node-RED 或 MQTT；也可以把同一个桥接同时提供给 HA、MQTT 和脚本使用。

如果你只需要「在 Home Assistant 里点一下」并且不想多跑一个服务，[cx3Y/sunlogin](https://github.com/cx3Y/sunlogin) 可能更简单；如果你需要多账号、MQTT、NAS 自动化、可脚本化的控制面，或者希望把控制逻辑从 HA 里解耦出来，本项目更合适。

### 本项目明确不做的事

- 不做带界面的桌面客户端或远程中控，不做订阅/授权；
- 不逆向 C1Pro-BLE-V3 的 BLE 协议，不声称可以本地直连官方固件；
- 不绕过向日葵的账号登录、设备验证或访问控制；
- 不把向日葵账号密码交给 Home Assistant；HA 适配器只保存本地桥接 token。

## 特性

- **本地 HTTP API**：`/healthz`、`/health`、`/profiles`、`/status`、`/devices`、`/on`、`/off`、`/switch`；
- **主力 CLI**：`login`、`login-qr`、`serve`、`status`、`on`、`off`、`devices`、`logout`；
- **状态缓存 + 乐观更新**：`POST /on` / `/off` 立即返回，后台线程发送控制并轮询确认，避免前端等待云端 RTT；
- **主动刷新 token**：解析 JWT 的 `exp`，在到期前主动刷新；后台维护线程也会刷新，不依赖失败后的懒刷新；
- **多账号（profiles）**：一个桥接进程管理多个 Oray 账号，每个 profile 选择一个插座；HTTP/CLI/HA/MQTT 都支持；
- **可选 MQTT**：`--mqtt` 打开状态发布和命令订阅，自带 Home Assistant MQTT 自动发现；
- **可选 Home Assistant 集成**：`custom_components/c1pro_bridge`，HA 通过配置流添加，自动发现所有 profiles；
- **Home Assistant RESTful Switch**：不想装自定义组件时，一段 YAML 即可接入；
- **安全凭据**：macOS Keychain 或 Linux `0600` 文件；可选本地 API token；systemd 加固；
- **一键安装**：`install.sh` 可选 pip + systemd 或 Docker + 开机自启；
- **Docker 镜像**：多架构 `amd64` / `arm64`，发布在 GHCR；
- **跨平台**：Linux / macOS / ARM64；适合 N1、NAS、树莓派和软路由。

## 工作原理

```text
                    你的自动化
        ┌────────────────────────────────────────────┐
        │ curl / HA / MQTT / Node-RED / cron / 脚本   │
        └───────────────┬────────────────────────────┘
                        │ 本地 HTTP 8787 / MQTT
                        ▼
              ┌──────────────────────┐
              │    c1pro-bridge      │
              │ CLI + REST + MQTT   │
              │ 状态缓存/后台确认    │
              └──────────┬───────────┘
                         │ HTTPS（向日葵云 API）
                         ▼
                ┌──────────────────┐
                │   向日葵云服务   │
                └────────┬─────────┘
                         │
                         ▼
                  ┌────────────┐
                  │ C1Pro 插座 │
                  └────────────┘
```

HA 适配器/MQTT 只跟本地桥接通信；向日葵账号密码和 refresh token 只保存在桥接所在的机器上。`/healthz` 不访问云端；`/status`、`/profiles?refresh=1`、`/on`、`/off` 会按需访问云 API。

## 支持范围与限制

- 需要 **Python 3.10+**；支持 Linux 和 macOS；
- 在 **Phicomm N1 / Armbian（arm64）** 上验证；
- 主要验证型号：**C1Pro-BLE-V3（官方固件，云端控制）**；
- 其他向日葵智能插座如果被云端标记为 `sl_smartplug`，可能会出现在设备列表中，但**尚未逐一验证**；
- 当前只控制第 0 路继电器（C1Pro 为单路插座）；多路插座暂不支持；
- 官方 C1Pro-BLE-V3 固件没有可用的局域网控制协议，因此本项目**必须联网使用向日葵云服务**；
- 本项目不实现本地 BLE / Wi-Fi 协议，也不提供离线控制；
- **一个 profile 只控制一台选定的插座**。一个 Oray 账号有多台插座时，需要更细的多设备管理；当前可用多个 profile/实例，但每个 profile 会独立登录；
- 向日葵的私有 HTTP API 可能随时变化；
- 工具不负责 NAS 文件系统的安全卸载。**不要在有写入时直接切断硬盘供电**，详见 [NAS 硬盘供电场景](#nas-硬盘供电场景)。

## 一键安装

推荐先下载脚本再运行（这样登录、二维码、token 提示可以交互）：

```bash
curl -fsSL https://raw.githubusercontent.com/sd24dghe/sunlogin-c1pro-bridge/main/install.sh -o install.sh
sudo bash install.sh
```

脚本会让你选择 **pip + systemd** 或 **Docker + Compose**，然后自动生成 token、安装开机自启，并尝试让你登录向日葵账号。非交互运行时：有 systemd 默认 pip；没有 systemd 且 Docker 可用时默认 Docker。

> **环境要求**：pip 模式需要 **systemd + bash + apt**（Debian / Ubuntu / Armbian / Raspberry Pi OS 等）。OpenWrt 等没有 systemd 的系统请用 `--docker`（需要 Docker + Compose；这些系统通常也没有 bash，可先安装 bash，或直接参考 [`compose.yaml`](compose.yaml) 手动启动）。Docker 模式不依赖 Python 或 apt。

非交互方式：

```bash
sudo bash install.sh --pip --match 1234
sudo bash install.sh --docker --mqtt-host 192.168.1.10
sudo bash install.sh --pip --profile home --account YOUR_ORAY_ACCOUNT
sudo bash install.sh --pip --dry-run     # 只看计划，不执行
```

脚本会：

- 安装依赖（pip 模式只在缺少 `git` / `python3` / `python3-venv` 时调用 apt-get；apt-get update 每次运行最多执行一次）；
- 写入 `/etc/c1pro-bridge/bridge.env`（pip）或 `compose.yaml` + `.env`（Docker）；
- 生成并打印本地 API token；
- 尝试用 `c1pro-bridge login` 登录（需要交互终端；可以加 `--no-login` 跳过；多账号可用 `--profile NAME`）；
- 配置 systemd 或 Docker Compose 的开机自启；
- 保留已有 token/设备和 MQTT 配置；只有本次显式传入的 `--port`、`--token`、`--match`、`--sn`、`--mqtt-*` 才会更新对应键；`--image` 会写入 `.env` 的 `C1PRO_IMAGE`；
- 如果旧安装目录不是 git 仓库（例如手工复制安装），自动备份为 `<dir>.backup-<时间>` 后重新克隆，避免直接覆盖；
- Docker 模式生成只使用镜像的 compose 文件，`--image` 可通过 `.env` 覆盖。

卸载使用 [`uninstall.sh`](uninstall.sh)：

```bash
sudo bash uninstall.sh --pip            # 删除服务/程序，保留凭据和配置
sudo bash uninstall.sh --pip --purge    # 额外删除凭据、环境文件、c1pro 用户
sudo bash uninstall.sh --docker         # 停止容器并删除 compose 目录，保留数据卷
sudo bash uninstall.sh --docker --purge # 同时删除数据卷
```

> 一键脚本只安装桥接服务和 MQTT/systemd/Docker 配置；Home Assistant 自定义组件需要你已经在运行 HA，并按 [Home Assistant](#home-assistant) 一节通过 HACS 或手动复制安装。

## 安装方式 A：pip / 单命令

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

也可以直接一条命令安装（不需要先 clone）：

```bash
python3 -m pip install "git+https://github.com/sd24dghe/sunlogin-c1pro-bridge.git@v1.0.2"
```

`pip` 安装后，命令行的使用方式和 `install.sh --pip` 完全一样；区别只是 `install.sh` 会额外创建系统用户、systemd 服务和开机自启。

## 安装方式 B：Docker

镜像发布在 **GitHub Container Registry**：

```bash
docker pull ghcr.io/sd24dghe/sunlogin-c1pro-bridge:1.0.2
```

使用仓库里的 [`compose.yaml`](compose.yaml)：

```bash
cp .env.example .env
# 编辑 .env，至少设置 C1PRO_BRIDGE_TOKEN 和（多设备时的）C1PRO_MATCH

docker compose pull
docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT
docker compose up -d
docker compose logs -f c1pro-bridge
```

`compose.yaml` 使用 `network_mode: host`，这样局域网 API 和二维码登录页面可以通过宿主机 IP 访问。镜像支持 `linux/amd64` 和 `linux/arm64`，内置 `/healthz` 健康检查。

`compose.yaml` 默认只使用 GHCR 镜像；需要从源码本地构建时，叠加 [`compose.build.yaml`](compose.build.yaml)：

```bash
docker compose -f compose.yaml -f compose.build.yaml build
# 或指定基础镜像源：
docker compose -f compose.yaml -f compose.build.yaml build \
  --build-arg BASE_IMAGE=YOUR_MIRROR/library/python:3.12-slim
```

`compose.yaml` 的镜像 tag 由 `C1PRO_IMAGE_TAG` 控制（默认 `1.0.2`）；`install.sh --docker --image ...` 会把完整镜像写入 `.env` 的 `C1PRO_IMAGE`。

## 登录与多账号

### 单账号登录

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

如果向日葵要求新设备验证，命令会输出 `verification=required`，并启动临时二维码页面；用向日葵手机 App 扫码确认即可。凭据保存到 macOS Keychain 或 Linux 的 `${C1PRO_CONFIG_DIR:-~/.config/c1pro-bridge}/credentials.json`（`0600`）。

二维码登录：

```bash
c1pro-bridge login-qr
```

退出：

```bash
c1pro-bridge logout
```

### 多账号：profiles

一个桥接进程可以通过 `profiles.json` 管理多个 Oray 账号。每个 profile 选择一个设备（`match` 或精确 `sn`）。

默认配置文件位置：`$C1PRO_CONFIG_DIR/profiles.json`（systemd 默认是 `/var/lib/c1pro-bridge/profiles.json`）；也可以用 `--profiles-file` 或 `C1PRO_PROFILES_FILE` 指定。示例见 [`examples/profiles.example.json`](examples/profiles.example.json)：

```json
{
  "default": "home",
  "profiles": [
    { "name": "home", "match": "1234" },
    { "name": "office", "sn": "YOUR_EXACT_SERIAL_NUMBER" }
  ]
}
```

每个 profile 的凭据保存在本地的 `profiles/<name>/` 目录（macOS 下 Keychain 也会按 profile 命名空间隔离）。分别登录：

```bash
c1pro-bridge login --profile home --account ACCOUNT_A
c1pro-bridge login --profile office --account ACCOUNT_B

# 不启动服务也可以直接列出某个账号下的插座
c1pro-bridge devices --profile home
```

启动时自动发现 `profiles.json`：

```bash
c1pro-bridge serve
# 或指定
c1pro-bridge serve --profiles-file /var/lib/c1pro-bridge/profiles.json --default-profile home
```

使用：

```bash
# CLI 默认 profile
c1pro-bridge status
# CLI 指定 profile
c1pro-bridge status --profile office
c1pro-bridge on --profile office
c1pro-bridge off --profile office

# HTTP 默认 profile
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/status
# HTTP 指定 profile
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  "http://192.168.1.50:8787/status?profile=office"

# 所有 profile 的概览
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/profiles
```

- 一个 profile 只控制一台选定的插座；
- profile 名称只能包含字母、数字、`_`、`.`、`-`，最长 32 个字符；
- 某个 profile 登录失败不会阻止其他 profile 启动；它会进入错误状态，并由后台线程定期重试；
- HA 自定义集成会自动把 `/profiles` 里的所有 profile 建成开关；MQTT 会为每个 profile 发布一个独立设备。

## 登录状态与刷新

- 桥接服务会解析 access token（JWT）的 `exp`；
- 在到期前 `C1PRO_REFRESH_MARGIN` 秒（默认 600 秒）就会主动刷新，而不是等请求失败；
- 后台维护线程每 2 秒检查一次 token 状态，请求前也会检查；
- 如果 refresh token 也失效，会回退到保存的账号密码重新登录；需要新设备验证时按配置决定是否启动二维码登录；
- 刷新失败不会立刻丢弃仍然有效的 access token；会按 `C1PRO_REFRESH_RETRY_INTERVAL`（默认 30 秒）重试。

相关配置：`C1PRO_REFRESH_MARGIN`、`C1PRO_REFRESH_RETRY_INTERVAL`、`C1PRO_STATE_CACHE_TTL`、`C1PRO_CONFIRM_TIMEOUT`、`C1PRO_CONFIRM_INTERVAL`、`C1PRO_AUTH_RETRY_INTERVAL`。

## 运行桥接服务

### 本地模式（推荐起点）

```bash
c1pro-bridge serve --match 1234
```

如果账号下只有一台智能插座，可以省略 `--match` / `--sn`。也可以使用环境变量 `C1PRO_MATCH` / `C1PRO_SN`。

### LAN 模式

绑定到非回环地址时必须设置本地访问 token：

```bash
export C1PRO_BRIDGE_TOKEN="$(openssl rand -hex 32)"
c1pro-bridge serve --host 0.0.0.0 --port 8787 --match 1234
```

请求需要带 token：

```bash
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/status
curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://192.168.1.50:8787/on
```

也支持 `Authorization: Bearer <token>`。可以使用 `C1PRO_BRIDGE_TOKEN_FILE` 从文件读取 token（适合 systemd / Docker Secret）。

> 不要把只支持 HTTP 的服务直接暴露到公网。需要外网访问时请放在带 TLS 的反向代理后面。

### 状态缓存与乐观更新

- `POST /on`、`POST /off`、`POST /switch` 会立即返回 `state` 和 `pending: true`，响应中的 `source` 是 `optimistic`；
- 后台线程随后向向日葵云端发送控制请求，并轮询 `/status` 确认；确认成功后 `source` 变为 `confirmed`，失败则回退到上一个已确认状态并记录错误；
- `/status` 默认会使用一个很短的缓存（`C1PRO_STATE_CACHE_TTL`，默认 5 秒）；需要强制查询云端时加 `?fresh=1`；
- `GET /profiles?refresh=1` 会对所有 profile 强制刷新状态，HA 适配器使用这个接口；
- 命令执行期间，`/status` 会直接返回乐观状态和 `pending: true`，不会让前端等云端 RTT。

### 健康检查

- `GET /healthz`：**不需要 token**，不访问云端，返回服务版本；适合 Docker/K8s/systemd 探活；
- `GET /health`：需要 token，返回当前默认 profile 的设备信息和版本。

```bash
curl http://127.0.0.1:8787/healthz
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" http://127.0.0.1:8787/health
```

## HTTP API

除 `/healthz` 外，只要设置了 `C1PRO_BRIDGE_TOKEN`，所有请求都需要 token。未设置 token 时，服务只应绑定回环地址。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/healthz` | 公开存活探针，不访问云端 |
| `GET` | `/health` | 需要 token；返回默认 profile 的设备信息 |
| `GET` | `/profiles` | 列出所有 profile、设备、登录/错误状态和缓存状态；`?refresh=1` 强制刷新 |
| `GET` | `/status` | 查询默认 profile；支持 `?profile=`、`?fresh=1` |
| `GET` | `/devices` | 列出某个账号下的插座；支持 `?profile=` |
| `POST` | `/on` | 立即返回乐观状态；支持 `?profile=` |
| `POST` | `/off` | 立即返回乐观状态；支持 `?profile=` |
| `GET` / `POST` | `/switch` | HA RESTful Switch 兼容；POST body 为 `on`/`off`，支持 `?profile=` |

`POST /switch` 接受纯文本 `on` / `off`（也接受 `1`、`0`、`true`、`false`）或 JSON `{"state":"on"}`。

### 响应示例

```json
GET /healthz
{"ok":true,"service":"c1pro-bridge","version":"1.0.2"}

GET /health
{"ok":true,"service":"c1pro-bridge","version":"1.0.2","profile":"default",
 "device":"C1Pro-BLE-V3","sn_last4":"1234"}

GET /status
{"ok":true,"profile":"home","state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234",
 "pending":false,"cached":true,"source":"cloud","age_ms":412}

GET /profiles
{"ok":true,"service":"c1pro-bridge","version":"1.0.2","default":"home","profiles":[
  {"profile":"home","device":"C1Pro-BLE-V3","name":"NAS 硬盘供电","sn":"SN...",
   "sn_last4":"1234","available":true,"error":"","pending":false,
   "source":"cloud","state":"on","age_ms":412},
  {"profile":"office","device":"C1Pro","name":"","sn":"SN...","sn_last4":"5678",
   "available":true,"error":"","pending":false,"source":"unknown","state":"unknown","age_ms":0}
]}

POST /on?profile=home
{"ok":true,"profile":"home","state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234",
 "pending":true,"cached":true,"source":"optimistic","age_ms":0}
```

错误响应统一为 `{"ok":false,"error":"..."}`：

- `401`：token 缺失或错误；
- `400`：`/switch` body 不是可识别的开关状态；
- `404`：未知路径或 `profile_not_found`；
- `502`：向日葵云端请求失败、令牌失效或设备选择失败。

`GET /status` 默认走短缓存；`GET /profiles?refresh=1` 会触发云端查询。需要实时值时可加 `?fresh=1`。

## Home Assistant

**桥接服务本身不需要安装 Home Assistant**；如果你不使用 HA，可以完全忽略这一节。只有想用 HA 的开关界面时，才需要下面三种方式之一。

### 方式 1：原生 HA 集成（推荐，多账号支持）

仓库自带一个轻量的 Home Assistant 自定义集成，位于 [`custom_components/c1pro_bridge`](custom_components/c1pro_bridge)。它只跟你的本地桥接通信，不保存 Oray 账号密码。最低 Home Assistant 版本为 2024.11。

**HACS 安装：**

1. HACS → Integrations → 右上角菜单 → Custom repositories；
2. 添加 `https://github.com/sd24dghe/sunlogin-c1pro-bridge`，类型选择 **Integration**；
3. 搜索并安装 **Sunlogin C1Pro Bridge**；
4. 重启 Home Assistant；
5. 设置 → 设备与服务 → 添加集成 → 搜索 **Sunlogin C1Pro Bridge**；
6. 填写桥接地址（例如 `http://192.168.1.50:8787`）和本地 API token。

**手动安装：** 把 `custom_components/c1pro_bridge` 复制到 HA 配置目录的 `custom_components/` 下，重启 HA，再添加集成。

> **HACS 结构**：本仓库是标准 HACS Integration 仓库布局（根目录 `hacs.json` + `custom_components/c1pro_bridge/`），不是把组件放在仓库根目录。仓库已增加 HACS validation workflow；HACS 添加自定义仓库时类型选择 Integration 即可。

集成会：

- 调用 `/profiles?refresh=1` 自动发现所有账号 profile；
- 为每个 profile 创建一个开关实体；运行期间新增 profile 会自动添加实体，不需要重载集成；
- 每 30 秒刷新一次状态；
- 调用 `/on` / `/off?profile=...` 控制；
- 兼容 0.2.x 的旧桥接（自动回退到 `/health` + `/status`）；
- token 失效时通过 HA 的 reauth 流程提示重新输入；桥接地址或 token 变更可使用 Reconfigure；
- 集成层有独立的单元测试（`tests/test_ha_component.py`），覆盖 API 客户端、coordinator、switch 动态发现、config flow、setup/unload；CI 同时运行 hassfest 与 HACS validation。

HA 必须能访问桥接服务的端口；如果桥接启用了 `C1PRO_BRIDGE_TOKEN`，填写相同的 token。桥接 URL 不要填 `127.0.0.1`（除非 HA 和桥接在同一网络命名空间），一般填 NAS 的局域网 IP。

> **关于 `iot_class: local_polling`**：HA 只轮询局域网里的 c1pro-bridge，因此集成被标为本地轮询；但桥接本身仍需要访问向日葵云端，**不是离线控制**。桥接或云端不可用时，实体可能变为 unavailable。

### 方式 2：RESTful Switch（零安装 YAML）

不想装自定义组件时，使用 HA 自带的 RESTful Switch：

```yaml
# secrets.yaml
c1pro_bridge_token: "你的 C1PRO_BRIDGE_TOKEN"

# configuration.yaml
switch:
  - platform: rest
    name: "C1Pro NAS 硬盘"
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

完整示例见 [`examples/home-assistant.yaml`](examples/home-assistant.yaml)。

- RESTful Switch 默认只控制当前默认 profile；多账号请使用原生集成，或者给 `resource` / `state_resource` 加 `?profile=...`；
- RESTful Switch 会按 HA 默认间隔轮询 `state_resource`；如果介意云端请求频率，可以改用 `rest` 传感器（可设置 `scan_interval`）+ `rest_command` + `template` switch。

### 方式 3：MQTT 自动发现

启用桥接的 MQTT 输出后，HA 的 MQTT 集成会自动发现每个 profile 的设备（前提是 HA 已配置 MQTT broker），并创建开关实体。见下一节。

> 三种方式任选其一即可；同时开启原生集成和 MQTT 会自动发现会得到重复实体。建议：

> - 多账号/完整功能：原生集成；
> - 不想装任何自定义组件：RESTful Switch；
> - 已经有 MQTT 中枢，想让多个系统共享：MQTT。

## MQTT

桥接内置可选的 MQTT 出口。启用后：

- 为每个 profile 发布状态、接收命令；
- 发布 Home Assistant MQTT Discovery 配置；
- 使用 retained 状态和 discovered 配置；
- 订阅命令时忽略 retained 消息，避免 broker 上的旧命令在重连时误触发。

启用：

```bash
c1pro-bridge serve \
  --mqtt \
  --mqtt-host 192.168.1.10 \
  --mqtt-port 1883 \
  --mqtt-username USER \
  --mqtt-password PASS
```

或用环境变量（适合 systemd/Docker）：

```bash
C1PRO_MQTT=1
C1PRO_MQTT_HOST=192.168.1.10
C1PRO_MQTT_PORT=1883
C1PRO_MQTT_USERNAME=USER
C1PRO_MQTT_PASSWORD=PASS
C1PRO_MQTT_TOPIC_PREFIX=c1pro-bridge
# 可选 TLS：
# C1PRO_MQTT_TLS=1
# C1PRO_MQTT_CA_CERTS=/etc/ssl/certs/ca-certificates.crt
# C1PRO_MQTT_CERTFILE=/path/client.crt
# C1PRO_MQTT_KEYFILE=/path/client.key
# C1PRO_MQTT_TLS_INSECURE=0
```

TLS 也可以直接用命令行：

```bash
c1pro-bridge serve --mqtt --mqtt-host 192.168.1.10 --mqtt-tls \
  --mqtt-ca-certs /etc/ssl/certs/ca-certificates.crt
```

`--mqtt-certfile` / `--mqtt-keyfile` 用于 mTLS；`--mqtt-tls-insecure` 会关闭证书校验，只建议在受控测试环境使用。

行为：

- state topic：`<topic-prefix>/<profile>_<sn-hash>/state`，payload `ON` / `OFF`，retained；
- command topic：`<topic-prefix>/<profile>_<sn-hash>/set`，接收 `ON` / `OFF`；
- discovery topic：`<discovery-prefix>/switch/c1pro_bridge_<profile>_<sn-hash>/config`；
- bridge 级 availability：`<topic-prefix>/availability`，LWT 为 `offline`；
- 每 `C1PRO_MQTT_POLL_INTERVAL` 轮询云端状态（默认 30 秒，**最小 30 秒**），并在值变化时发布；最多 4 个 profile 并发轮询，单个 profile 失败后指数退避（上限 300 秒）；
- **只在云端确认后发布 state**：命令执行期间保留上一个已确认值，不会先发乐观 ON/OFF；REST API 则仍通过 `pending: true` 暴露乐观状态；
- 支持 `--mqtt-tls`、`--mqtt-ca-certs`、`--mqtt-certfile`、`--mqtt-keyfile`、`--mqtt-tls-insecure`、`--mqtt-client-id`、`--no-mqtt-discovery` 等参数。

同一台机器运行多个桥接实例时，请给它们不同的 `C1PRO_MQTT_TOPIC_PREFIX` 或 `C1PRO_MQTT_CLIENT_ID`，避免 topic 冲突。MQTT 命令会真实改变插座状态；请给 broker 配置认证，不要把命令 topic 暴露给不可信设备。

## NAS 硬盘供电场景

这是作者最早的使用场景：让 C1Pro 控制 NAS 里机械硬盘的供电，在空闲时断掉硬盘电源、需要时再上电。

> **警告**
>
> 本项目只负责开关插座，不负责文件系统安全。**硬盘仍挂载、仍在写入时直接断电，可能导致 btrfs/ext4 损坏、RAID 降级或数据丢失。** 在把 C1Pro 接入你的 NAS 之前，请先确认它到底控制哪几块盘：如果系统盘也在同一个插座上，远程断电会让整台 NAS 失联。

推荐的安全顺序：

1. 停止对目标硬盘的写入：备份、rsync、媒体转码、下载、Docker 容器等；
2. 在系统里执行 `sync`，确保写缓存落盘；
3. 通过 NAS 管理界面或手动方式安全卸载目标卷（例如 `/vol2`、`/vol3`）；
4. 确认没有进程占用后，再调用 `POST /off`；
5. 恢复时先 `POST /on`，等待硬盘重新识别、RAID/LVM 重新组装、文件系统挂载完成；
6. 读一次目录或小文件确认卷可用，再启动依赖它的服务。

不要用本项目替代 NAS 自带的安全卸载、休眠或 UPS 关机流程。如果 NAS 厂商已经提供硬盘休眠/安全弹出机制，优先使用厂商机制。

状态缓存/乐观更新不会改变云端确认结果：如果 15 秒内（默认 `C1PRO_CONFIRM_TIMEOUT`）没有确认到目标状态，`/profiles` 和 `/status` 的 `source` 会显示错误，请检查日志和插座状态。

## 安全说明

- **默认只监听 `127.0.0.1`**；绑定 `0.0.0.0` 等非回环地址时必须设置 `C1PRO_BRIDGE_TOKEN`，否则拒绝启动；
- `/healthz` 是公开的存活探针，不包含设备信息；其余接口都需要 token；
- `C1PRO_BRIDGE_TOKEN` 是**本地 API token**，不是你的向日葵密码。请用 `openssl rand -hex 32` 生成；
- token 通过 HTTP 明文传输；只应在可信局域网使用；需要跨网访问时请使用 TLS 反向代理和额外访问控制；
- `C1PRO_BRIDGE_TOKEN_FILE` 建议 `chmod 600`；如果文件对 group/other 可读，桥接会输出 warning；
- 向日葵账号密码会保存在本机（Linux 为 `0600` 文件，macOS 为 Keychain），用于令牌刷新和自动重新登录；多账号 profile 使用独立的凭据目录/Keychain 命名空间；
- Linux 上暂未接入 `systemd-creds` / Secret Service，凭据文件权限为 `0600`，请保护运行用户和磁盘（全盘加密、系统权限）；macOS 使用 Keychain；
- 建议使用专用系统用户（例如 `c1pro`）运行，并启用 systemd 的文件系统保护；
- 如果只在本机使用，仍建议设置 `C1PRO_BRIDGE_TOKEN`；
- HA 自定义集成只需要本地桥接 token；MQTT 只通过本地桥接发布状态/接收命令，都不需要向日葵账号密码；
- 保护 MQTT broker：命令 topic 可以直接控制插座，必须启用认证和网络隔离。

## 配置项

| 环境变量 | 说明 |
| --- | --- |
| `C1PRO_CONFIG_DIR` | 凭据/配置根目录；Linux 默认 `~/.config/c1pro-bridge`，systemd 默认 `/var/lib/c1pro-bridge` |
| `C1PRO_DISABLE_KEYCHAIN` | 设为 `1` 时强制 macOS 使用文件存储 |
| `C1PRO_BRIDGE_TOKEN` | 本地 API token；绑定非回环地址时必须设置 |
| `C1PRO_BRIDGE_TOKEN_FILE` | 从文件读取本地 API token（低于 `C1PRO_BRIDGE_TOKEN` 的优先级） |
| `C1PRO_HOST` | `serve` 的默认监听地址；默认 `127.0.0.1` |
| `C1PRO_PORT` | `serve` 的默认端口；默认 `8787` |
| `C1PRO_MATCH` | 单账号模式的设备匹配片段（SN / 型号 / 名称） |
| `C1PRO_SN` | 单账号模式的精确设备 SN |
| `C1PRO_PROFILES_FILE` | 多账号 profiles JSON 路径；默认自动发现 `$C1PRO_CONFIG_DIR/profiles.json` |
| `C1PRO_DEFAULT_PROFILE` | 多账号默认 profile |
| `C1PRO_MQTT` | 设为 `1` / `true` 启用 MQTT |
| `C1PRO_MQTT_HOST` | MQTT broker 地址；默认 `127.0.0.1` |
| `C1PRO_MQTT_PORT` | MQTT broker 端口；默认 `1883` |
| `C1PRO_MQTT_USERNAME` / `C1PRO_MQTT_PASSWORD` | MQTT 认证 |
| `C1PRO_MQTT_TOPIC_PREFIX` | MQTT topic 前缀；默认 `c1pro-bridge` |
| `C1PRO_MQTT_DISCOVERY_PREFIX` | Home Assistant discovery 前缀；默认 `homeassistant` |
| `C1PRO_MQTT_DISCOVERY` | 是否发布 discovery；默认开 |
| `C1PRO_MQTT_TLS` | 是否使用 MQTT TLS |
| `C1PRO_MQTT_CA_CERTS` | MQTT TLS 的 CA 文件 |
| `C1PRO_MQTT_CERTFILE` / `C1PRO_MQTT_KEYFILE` | MQTT mTLS 客户端证书/私钥 |
| `C1PRO_MQTT_TLS_INSECURE` | 关闭 MQTT TLS 证书校验（不建议） |
| `C1PRO_MQTT_POLL_INTERVAL` | MQTT 轮询云端状态的间隔；默认 30 秒，最小 30 秒 |
| `C1PRO_MQTT_CLIENT_ID` | MQTT client id |
| `C1PRO_REFRESH_MARGIN` | 提前刷新 token 的秒数；默认 600 |
| `C1PRO_REFRESH_RETRY_INTERVAL` | token 刷新失败后的重试间隔；默认 30 秒 |
| `C1PRO_FALLBACK_REFRESH_INTERVAL` | 无 JWT `exp` 的 opaque token 的兜底刷新间隔；默认 1800 秒 |
| `C1PRO_STATE_CACHE_TTL` | `/status` 缓存秒数；默认 5 |
| `C1PRO_CONFIRM_TIMEOUT` | 乐观命令的云端确认超时；默认 15 秒 |
| `C1PRO_CONFIRM_INTERVAL` | 确认轮询间隔；默认 1 秒 |
| `C1PRO_AUTH_RETRY_INTERVAL` | 登录失败后重试间隔；默认 60 秒 |
| `SUNLOGIN_USERNAME` / `SUNLOGIN_PASSWORD` | 向日葵账号密码（登录时预填/自动重新登录） |
| `SUNLOGIN_TOKEN` / `SUNLOGIN_REFRESH_TOKEN` | 预加载 token（通常不需要手动设置） |
| `SUNLOGIN_AUTH_BASE` / `SUNLOGIN_PLUG_BASE` / `SUNLOGIN_QR_BASE` | 覆盖云端端点（测试/代理用途） |

命令行参数优先于环境变量。`C1PRO_MATCH` / `C1PRO_SN` 只用于单账号模式选择设备；`profiles.json` 模式下由每个 profile 自己指定。

## systemd 部署

仓库自带 [`systemd/c1pro-bridge.service`](systemd/c1pro-bridge.service) 和 [`systemd/bridge.env.example`](systemd/bridge.env.example)。

```bash
# 1. 创建专用系统用户
id c1pro >/dev/null 2>&1 || \
  sudo useradd --system --home-dir /var/lib/c1pro-bridge \
  --shell /usr/sbin/nologin c1pro

# 2. 安装程序和独立虚拟环境
sudo git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git /opt/c1pro-bridge
sudo python3 -m venv /opt/c1pro-bridge/.venv
sudo /opt/c1pro-bridge/.venv/bin/pip install /opt/c1pro-bridge

# 3. 准备数据目录和配置
sudo install -d -o c1pro -g c1pro -m 0700 /var/lib/c1pro-bridge
sudo install -d -m 0755 /etc/c1pro-bridge
sudo cp /opt/c1pro-bridge/systemd/bridge.env.example /etc/c1pro-bridge/bridge.env
# 编辑 bridge.env：填入 C1PRO_BRIDGE_TOKEN、C1PRO_HOST/PORT、C1PRO_MATCH
sudo chmod 600 /etc/c1pro-bridge/bridge.env

# 4. 先登录一次
sudo -u c1pro env C1PRO_CONFIG_DIR=/var/lib/c1pro-bridge \
  /opt/c1pro-bridge/.venv/bin/c1pro-bridge login --account YOUR_ORAY_ACCOUNT

# 5. 安装并启动服务
sudo cp /opt/c1pro-bridge/systemd/c1pro-bridge.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now c1pro-bridge
sudo journalctl -u c1pro-bridge -f
```

unit 从 `bridge.env` 读取 `C1PRO_BRIDGE_TOKEN`、`C1PRO_HOST`、`C1PRO_PORT`、`C1PRO_MATCH`、`C1PRO_PROFILES_FILE`、MQTT 开关等变量；`ExecStart` 不再写死地址和端口。示例 `bridge.env` 已经包含 `C1PRO_HOST=0.0.0.0` 和 `C1PRO_PORT=8787`。

> 仓库里的 unit 文件假定安装目录是 `/opt/c1pro-bridge`；用 `install.sh --pip --dir /somewhere` 会自动生成对应路径的 unit。`install.sh` 生成 unit 时会针对 `/home/*`、`/root/*` 把 `ProtectHome` 调整为 `read-only`，避免服务无法读取程序目录。手工使用仓库 unit 安装到其他目录时，请同步修改 `WorkingDirectory` 和 `ExecStart`。`StateDirectory` 与手工 `install -d` 有重复，但不会造成问题。

## Docker 部署

仓库里的 [`compose.yaml`](compose.yaml) 使用 GHCR 镜像。也支持本地从源码构建：

```bash
git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git
cd sunlogin-c1pro-bridge
cp .env.example .env
# 编辑 .env
docker compose pull
docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT
docker compose up -d
```

镜像构建和运行细节：

- 基础镜像可以通过 `BASE_IMAGE` 构建参数替换；
- 镜像默认 `C1PRO_HOST=0.0.0.0`，所以必须通过 `.env` 或环境变量设置 `C1PRO_BRIDGE_TOKEN`；
- 凭据保存在 `c1pro-data` 命名卷的 `/var/lib/c1pro-bridge`；
- 多账号时把 `profiles.json` 放到同一个卷的 `/var/lib/c1pro-bridge/profiles.json`，并分别登录每个 profile；
- 镜像自带 `HEALTHCHECK`，访问 `/healthz`；`network_mode: host` 方便二维码登录和局域网访问。

## 开发与测试

```bash
python -m pip install ".[test]"
python -m unittest discover -s tests -v
```

当前共 **56 个测试**。测试使用模拟状态、本地 HTTP 服务和 Home Assistant stub，不会访问向日葵账号，也不会打开或关闭真实插座。覆盖范围包括 token 主动刷新/兜底刷新、成功响应的 result/code 解析、结构化 auth 错误、状态缓存、乐观更新确认、profiles、HTTP 端点、MQTT payload/退避、Home Assistant API/coordinator/switch/config flow/reauth/reconfigure，以及 install.sh 的环境文件同步和凭据检测。

CI 在 Ubuntu（Python 3.10–3.13）和 macOS（Python 3.12）上运行，安装 `.[test]`；另有 hassfest 与 HACS validation 检查 Home Assistant 集成，以及在 v* tag 上构建多架构 Docker 镜像。

## 常见问题

**要装 Home Assistant 才能用吗？**

不需要。桥接、CLI、HTTP API、MQTT、systemd、Docker 都可以独立运行。只有你想用 HA 的开关实体时，才需要已经有 Home Assistant，并安装本项目提供的自定义集成（或者使用 RESTful Switch / MQTT）。

**为什么 `/on` 立即返回了，插座还没变？**

响应的 `pending: true` 表示后台线程已经开始确认；请等待 `source` 变成 `confirmed`，或直接查看 `/profiles` / 日志。这是为了避免前端等待云端 RTT。

**为什么 `/status` 有时是缓存值？**

默认缓存 5 秒；需要立即查询云端时加 `?fresh=1`。`/profiles?refresh=1` 会强制刷新所有 profile。

**多账号怎么配置？**

准备 `profiles.json`，每个 profile 用 `name` 和一个设备匹配条件（`match` 或 `sn`）；然后用 `c1pro-bridge login --profile NAME` 分别登录。服务启动后会自动发现 profiles。HA 原生集成会为每个 profile 创建开关。

**一个 Oray 账号有多台插座怎么办？**

当前一个 profile 只选一台插座。你可以为同一账号创建两个 profile（分别指定不同 `sn`）并分别登录，或者运行多个实例；本项目暂不支持一个 profile 同时管理同一账号下的多台设备。

**支持 C2、P1、P8 等其他型号吗？**

代码会列出所有 `device_type == "sl_smartplug"` 的设备，但当前只在 C1Pro-BLE-V3 上完整验证；其他型号取决于云端是否支持相同的 `get_plug_status` / `set_plug_status` 接口。

**为什么用 MQTT 发送命令后，状态 topic 没有立刻变成 ON/OFF？**

MQTT 只发布云端确认后的状态，避免订阅方看到尚未确认的乐观值；命令执行期间保留上一个已确认值。REST API 仍会立即返回 `pending: true` 和乐观状态，轮询 `/status` 或 `/profiles` 可观察确认结果。

**HA 里换了桥接地址或 token 怎么办？**

在设备与服务里打开本集成，使用 Reconfigure 修改桥接地址/token；token 失效时 HA 会自动发起 reauth，只需重新输入本地 API token，不需要删除重建 entry。

**安装或升级时旧目录不是 git 仓库怎么办？**

`install.sh --pip` 会把旧目录改名为 `<dir>.backup-<时间>` 后重新克隆，原目录作为备份保留；不会直接覆盖。N1 的旧手工安装也适用。

**怎么卸载？**

使用 `uninstall.sh`：默认会删除服务/程序和 compose 目录但保留凭据与数据；加 `--purge` 才会删除凭据、数据卷、环境文件和 `c1pro` 系统用户。详见 [一键安装](#一键安装)。

**会自己乱开关吗？**

桥接服务本身没有定时任务，也不会主动改变状态；只有你（或你的自动化系统）调用 `/on`、`/off`、`/switch`，或者通过 MQTT 命令 topic 发送命令时才会发出控制请求。`/status`、`/profiles`、`/devices` 是只读请求。

**怎么升级？**

```bash
git pull
python -m pip install .
sudo systemctl restart c1pro-bridge
```

或重新运行 `install.sh`（会保留已有 `bridge.env`/`.env` 和 token），Docker 用户 `docker compose pull && docker compose up -d`。

**Docker 镜像在哪里？**

`ghcr.io/sd24dghe/sunlogin-c1pro-bridge:1.0.2`（多架构）。如果 GHCR 访问受限，可以在仓库里用 `compose.yaml` + `compose.build.yaml` 本地构建。

**向日葵修改了接口导致失败怎么办？**

这是非官方项目，私有 API 变化是已知风险。请先确认能否正常登录、`/profiles` 是否返回数据，并提交 issue，附上脱敏后的错误码（不要贴账号、密码、token 或完整 SN）。

## 相关项目

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin)：Home Assistant 自定义集成（HACS）；
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl)：支持米家和向日葵插座的 Windows/macOS 控制中心；
- [Home Assistant RESTful Switch](https://www.home-assistant.io/integrations/switch.rest/)：零安装 HA 接入方式依赖的 HA 核心能力；
- 向日葵 / Oray：设备与云服务提供方（本项目与其无关联）。

## 路线图

- 一个 profile 管理同一账号下的多台设备；
- MQTT TLS/认证测试和更多模板；
- 更多向日葵插座型号的兼容性验证；
- CLI 本地化和更细的诊断输出；
- 欢迎通过 issue / PR 参与。

## 免责声明

这是一个非官方的互操作项目，与向日葵 / Oray 没有关联。向日葵的私有 HTTP API 可能随时变化；本项目不提供任何绕过账号验证、设备验证或授权限制的能力。

使用本项目控制真实设备（尤其是 NAS 硬盘供电）时，请自行确认接线、目标设备和数据安全。因使用本项目导致的数据丢失、设备损坏或服务中断，由使用者自行承担。

## 许可证

[MIT](LICENSE)

更新记录见 [`CHANGELOG.md`](CHANGELOG.md)。
