<div align="center">

# 向日葵 C1Pro 本地控制桥

**把向日葵 C1Pro 变成一个任何脚本、任何自动化系统都能调用的本地开关。**

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/sd24dghe/sunlogin-c1pro-bridge/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20ARM64-lightgrey)](#支持范围与限制)

</div>

> 一个无界面的本地 HTTP 桥 + CLI。它替你处理向日葵账号登录、访问令牌刷新、二维码验证和设备选择；你的自动化系统只需要 `curl`、Home Assistant REST，或者几行脚本。

**快速导航：** [快速开始](#快速开始) · [Home Assistant 接入](#home-assistant-接入无需-hacs) · [HTTP API](#http-api) · [NAS 硬盘供电场景](#nas-硬盘供电场景) · [安全说明](#安全说明)

---

## 为什么做这个项目

向日葵 C1Pro-BLE-V3 的官方固件没有暴露局域网控制端口，控制请求需要经过向日葵云端。对于「我想用脚本控制插座」的人来说，中间还隔着账号登录、令牌过期、新设备验证、设备匹配等一堆事情。

这个项目把这些事情收进一个很小的本地守护进程里：

- 它运行在你的 NAS、N1、树莓派、软路由或 Mac 上；
- 它登录你的向日葵账号，把云 API 封装成本地 REST；
- 你的脚本、Home Assistant、Node-RED、监控系统或定时任务，只需要访问 `http://127.0.0.1:8787`；
- 没有 Web 界面，没有数据库，没有额外的服务端，也不需要 Home Assistant 才能运行。

作者的实际部署环境是 **Phicomm N1（Armbian，arm64）**，用来控制 NAS 机械硬盘的供电。这个项目不是向日葵官方产品，也不绕过向日葵的账号或设备验证。

## 生态位：我们和现有项目有什么不同

向日葵生态里已经有两个很好的项目：

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin)：面向 Home Assistant 的自定义集成，可以通过 HACS 安装，配置简单，适合已经在用 HA 的用户。
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl)：Windows/macOS 图形控制中心，同时管理米家设备和向日葵插座，闭源、带试用和授权。

**如果你的需求正好是「在 Home Assistant 里添加一个实体」或者「我想在桌面上点按钮」，优先考虑它们，没必要重复造轮子。**

本项目选择的是另一个生态位：

| 项目 | 形态 | 适合谁 | 运行位置 | 授权 |
| --- | --- | --- | --- | --- |
| **本项目** | CLI + 本地 REST API + systemd / Docker | 想用脚本、cron、Node-RED、HA REST、自建平台或 NAS 自动化控制插座的人 | Linux / macOS / ARM64 常开设备 | MIT |
| [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin) | Home Assistant 自定义集成（HACS） | 已经在用 HA，希望在 HA 里直接添加设备和实体的人 | Home Assistant | Apache-2.0 |
| [HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl) | Windows/macOS 图形应用 | 想要图形界面、希望同时管理米家和向日葵设备的人 | Windows / macOS | 闭源，试用 + 授权 |

可以这样理解：

- **HA 集成 / 桌面客户端** 是面向最终用户的「入口」；
- **本项目** 是面向自动化系统的「本地控制底座」。

它不绑定 Home Assistant，也不打算替代谁。你可以在 HA 里用 RESTful Switch 接入它（见下文），也可以在完全没有 HA 的机器上用它。**一个实例专注控制一台选定的插座**；如果你的账号里有多台插座，可以先运行 `c1pro-bridge devices` 查看列表，再通过 `--match` / `--sn` 选择一台，或者为每台插座运行一个独立实例。

### 本项目明确不做的事

- 不做 Home Assistant 自定义组件 / HACS 集成，避免和 cx3Y/sunlogin 抢同一块蛋糕；
- 不做图形界面，不做远程中控，不做订阅或授权；
- 不逆向 C1Pro-BLE-V3 的 BLE 协议，不声称可以本地直连官方固件；
- 不绕过向日葵的账号登录、设备验证或任何访问控制。

## 特性

- **本地 HTTP API**：`GET /status`、`POST /on`、`POST /off`、`GET /devices`；
- **HA 友好**：`/switch` 同时支持 GET 状态和 POST 控制，可直接用 Home Assistant 自带的 RESTful Switch，无需 HACS；
- **完整 CLI**：`login`、`login-qr`、`serve`、`status`、`on`、`off`、`devices`、`logout`；
- **自动令牌管理**：复用 access token，过期后自动 refresh；需要新设备验证时支持二维码登录；
- **设备选择**：支持按 SN、型号、名称片段匹配，也支持精确 SN；
- **安全的凭据存储**：macOS Keychain 或 Linux `0600` JSON 文件；桥接服务本身使用独立 token 保护；
- **适合常开设备**：自带 systemd 单元、环境变量配置、只读文件系统和 `NoNewPrivileges` 等加固选项；
- **Linux / macOS / ARM64**：在 Phicomm N1 / Armbian 上验证；
- **默认只监听回环地址**：绑定非本地地址时必须设置本地访问 token；
- **不打印原始 API 响应、账号密码或令牌**。

## 工作原理

```text
                    你的自动化
        ┌────────────────────────────────┐
        │  curl / HA / Node-RED / cron   │
        └───────────────┬────────────────┘
                        │ HTTP（本地或局域网）
                        ▼
              ┌──────────────────────┐
              │    c1pro-bridge      │
              │  HTTP API + CLI     │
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

桥接服务会在本机保存向日葵账号凭据和令牌。`/health` 不访问云端；`/status`、`/devices`、`/on`、`/off` 会实时访问向日葵云 API，因此会有网络延迟，也需要机器能够访问互联网。

## 支持范围与限制

- 需要 **Python 3.10+**；支持 Linux 和 macOS；
- 在 **Phicomm N1 / Armbian（arm64）** 上验证；
- 主要验证型号：**C1Pro-BLE-V3（官方固件）**；
- 其他向日葵智能插座如果被云端标记为 `sl_smartplug`，可能会出现在设备列表中，但**尚未逐一验证**；
- 当前只控制第 0 路继电器（C1Pro 为单路插座）；多路插座暂不支持；
- 官方 C1Pro-BLE-V3 固件没有可用的局域网控制协议，因此本项目**必须联网使用向日葵云服务**；
- 本项目不实现本地 BLE / Wi-Fi 协议，也不提供离线控制；
- 向日葵的私有 HTTP API 可能随时变化；如果上游接口变化，需要更新本项目；
- 工具不负责 NAS 文件系统的安全卸载。**不要在有写入时直接切断硬盘供电**，详见 [NAS 硬盘供电场景](#nas-硬盘供电场景)。

## 快速开始

```bash
git clone https://github.com/sd24dghe/sunlogin-c1pro-bridge.git
cd sunlogin-c1pro-bridge

python3 -m venv .venv
. .venv/bin/activate
python -m pip install .

c1pro-bridge --version
```

登录向日葵账号：

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

密码使用隐藏输入，不会回显。凭据会保存到 macOS Keychain，或 Linux 的 `${C1PRO_CONFIG_DIR:-~/.config/c1pro-bridge}/credentials.json`（权限 `0600`）。

先列出账号下的插座（这一步直接使用本机保存的凭据，不需要桥接服务已经启动）：

```bash
c1pro-bridge devices
```

然后选择一台启动：

```bash
c1pro-bridge serve --match 1234
# 或使用精确 SN
c1pro-bridge serve --sn YOUR_EXACT_SN
```

启动桥接服务：

```bash
c1pro-bridge serve --match 1234
```

默认监听 `http://127.0.0.1:8787`。另开一个终端验证：

```bash
curl http://127.0.0.1:8787/health
curl http://127.0.0.1:8787/status
curl -X POST http://127.0.0.1:8787/on
curl -X POST http://127.0.0.1:8787/off
```

> 上述 `on` / `off` 会真实改变插座状态。请在第一次上线前确认接的是正确的设备，尤其是控制 NAS 硬盘供电的场景。

## 登录向日葵账号

### 密码登录

```bash
c1pro-bridge login --account YOUR_ORAY_ACCOUNT
```

如果向日葵要求新设备验证，命令会输出 `verification=required`，并启动一个临时二维码页面。用向日葵手机 App 扫码确认后，令牌会自动保存。二维码页面默认监听 `8789` 端口，可以用 `--qr-port` 修改。

### 二维码登录

```bash
c1pro-bridge login-qr
```

命令会打印 `scan_url`，并在本机启动一个临时 SVG 二维码页面。用向日葵手机 App 扫码确认即可。无桌面环境时使用 `--no-browser`。

### 非交互登录（可选）

```bash
export SUNLOGIN_USERNAME='YOUR_ORAY_ACCOUNT'
export SUNLOGIN_PASSWORD='YOUR_ORAY_PASSWORD'
c1pro-bridge login
```

环境变量优先于交互输入。注意：环境变量可能被同一用户或 root 读取，生产环境建议只在一次性命令或 systemd 的受限环境里使用。

### 退出

```bash
c1pro-bridge logout
```

会删除本地保存的账号密码和令牌。不会影响向日葵账号本身。

## 运行桥接服务

### 本地模式（推荐起点）

```bash
c1pro-bridge serve --match 1234
```

等价于：

- 监听 `127.0.0.1:8787`；
- 选择 SN / 型号 / 名称中包含 `1234` 的唯一插座；
- 通过 `/status`、`/on`、`/off` 控制它。

如果账号下只有一台智能插座，可以省略 `--match` / `--sn`。`C1PRO_MATCH` 和 `C1PRO_SN` 也可以作为环境变量提供，命令行参数优先。

### 局域网模式

桥接服务绑定到非回环地址时，**必须**设置本地访问 token，否则启动会失败：

```bash
export C1PRO_BRIDGE_TOKEN="$(openssl rand -hex 32)"
c1pro-bridge serve --host 0.0.0.0 --port 8787 --match 1234
```

之后每个请求都要带上 token：

```bash
curl -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/status

curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/on
```

也支持标准的 Bearer 头：

```bash
curl -H "Authorization: Bearer $C1PRO_BRIDGE_TOKEN" \
  http://192.168.1.50:8787/status
```

如果不想把 token 放进环境变量，可以把它写进权限为 `600` 的文件：

```bash
export C1PRO_BRIDGE_TOKEN_FILE=/run/secrets/c1pro_bridge_token
c1pro-bridge serve --host 0.0.0.0 --match 1234
```

> 不要把这个只支持 HTTP 的服务直接暴露到公网。如果一定要外网访问，请放在带 TLS 的反向代理后面，并配置好访问控制。

## HTTP API

除 `/health` 外，只要设置了 `C1PRO_BRIDGE_TOKEN`，所有请求都需要 token。未设置 token 时，服务只应绑定回环地址。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/health` | 健康检查，返回服务版本和当前选中的插座，不访问云端 |
| `GET` | `/status` | 实时查询当前插座的继电器状态 |
| `GET` | `/devices` | 列出账号下的智能插座，并标记当前选中的那一台 |
| `POST` | `/on` | 打开当前插座 |
| `POST` | `/off` | 关闭当前插座 |
| `GET` / `POST` | `/switch` | 兼容 Home Assistant RESTful Switch：GET 返回状态，POST body 为 `on`/`off` |

### 响应示例

```json
GET /health
{"ok":true,"service":"c1pro-bridge","version":"0.2.0","device":"C1Pro-BLE-V3","sn_last4":"1234"}

GET /status
{"ok":true,"state":"on","device":"C1Pro-BLE-V3","sn_last4":"1234"}

GET /devices
{"ok":true,"selected":{"device":"C1Pro-BLE-V3","sn_last4":"1234"},"devices":[
  {"sn":"SN...","model":"C1Pro-BLE-V3","name":"NAS 硬盘供电","outletcount":1,"selected":true}
]}
```

`POST /switch` 支持纯文本 `on` / `off`（也接受 `1`、`0`、`true`、`false`），或 JSON `{"state":"on"}`：

```bash
curl -X POST -H "X-Bridge-Token: $C1PRO_BRIDGE_TOKEN" \
  --data 'off' http://192.168.1.50:8787/switch
```

错误响应使用统一结构 `{"ok":false,"error":"..."}`：

- `401`：token 缺失或错误；
- `400`：`/switch` 的 body 不是可识别的开关状态；
- `404`：未知路径或方法不匹配；
- `502`：向日葵云端请求失败、令牌失效或设备选择失败。

`/status` 与 `/switch` 的 GET 每次都会访问云端，因此不能当作毫秒级本地状态源。

## Home Assistant 接入（无需 HACS）

如果你已经在用 [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin)，继续用它完全没问题。如果你只想用 Home Assistant 自带的能力接入这个桥，而不安装自定义组件，可以使用 **RESTful Switch**：

1. 在 `secrets.yaml` 中加入桥接 token：

```yaml
c1pro_bridge_token: "在这里填入 C1PRO_BRIDGE_TOKEN"
```

2. 在 `configuration.yaml`（或 package）中加入：

```yaml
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

3. 检查配置并重启 Home Assistant。之后 HA 里会出现一个开关实体（实体 ID 由名称和 HA 的 slug 规则决定）。

说明：

- `resource` 用于 POST `on` / `off`，对应桥接服务的 `/switch`；
- `state_resource` 用于 GET 状态，对应 `/status`；
- 如果 Home Assistant 运行在 Docker 里，`192.168.1.50` 要换成宿主机在局域网中的地址，不能写 `127.0.0.1`（那是 HA 容器自己）；
- Home Assistant 必须能够访问桥接服务所在机器的 8787 端口；
- 这只是一段 YAML，不是 HA 自定义组件，因此不需要 HACS，也不会出现在「设备与服务」的集成列表里；
- RESTful Switch 会按 HA 的默认轮询间隔访问 `state_resource`，而每次访问 `/status` 都会请求向日葵云端。如果介意云端请求频率，可以改用 `rest` 传感器（可设置 `scan_interval`）+ `rest_command` + `template` switch 的组合。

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

不要用本项目替代 NAS 自带的安全卸载、休眠或 UPS 关机流程。如果 NAS 厂商已经提供硬盘休眠/安全弹出机制，优先使用厂商机制；本项目适合的是「明确知道自己在控制什么，并且愿意自己编排安全顺序」的场景。

## 安全说明

- **默认只监听 `127.0.0.1`**。绑定 `0.0.0.0` 等非回环地址时必须设置 `C1PRO_BRIDGE_TOKEN`，否则拒绝启动；
- `C1PRO_BRIDGE_TOKEN` 是**本地 API token**，不是你的向日葵密码。请用 `openssl rand -hex 32` 生成；
- token 通过 HTTP 明文传输。只应在可信局域网使用；需要跨网访问时请使用 TLS 反向代理和额外的访问控制；
- 向日葵账号密码会保存在本机（Linux 为 `0600` 文件，macOS 为 Keychain），用于令牌刷新和自动重新登录。请限制运行用户和宿主机的访问权限；
- 建议使用专用的系统用户（例如 `c1pro`）运行，并启用 systemd 的文件系统保护；
- 如果只在本机使用，仍建议设置 `C1PRO_BRIDGE_TOKEN`：恶意网页可能向本机回环地址发送简单的 POST 请求，有 token 时这类请求会被拒绝；
- `C1PRO_BRIDGE_TOKEN_FILE` 适合用 systemd / Docker Secret 管理 token，避免把密钥写进环境变量；
- 本项目不提供 TLS、用户系统、审计日志或多租户隔离。如果需要公网访问，请自行在前面加一层可靠的反向代理。

## 配置项

| 环境变量 | 说明 |
| --- | --- |
| `C1PRO_CONFIG_DIR` | 凭据目录；Linux 默认 `~/.config/c1pro-bridge` |
| `C1PRO_DISABLE_KEYCHAIN` | 设为 `1` 时强制 macOS 使用文件存储，便于测试 |
| `C1PRO_BRIDGE_TOKEN` | 本地 API token；绑定非回环地址时必须设置 |
| `C1PRO_BRIDGE_TOKEN_FILE` | 从文件读取本地 API token（优先级低于 `C1PRO_BRIDGE_TOKEN`） |
| `C1PRO_HOST` | `serve` 的默认监听地址；默认 `127.0.0.1` |
| `C1PRO_PORT` | `serve` 的默认端口；默认 `8787` |
| `C1PRO_MATCH` | 设备匹配片段（SN / 型号 / 名称） |
| `C1PRO_SN` | 精确设备 SN |
| `SUNLOGIN_USERNAME` | 向日葵账号（登录时预填） |
| `SUNLOGIN_PASSWORD` | 向日葵密码（登录时预填；也可用于 `serve` 自动重新登录） |
| `SUNLOGIN_TOKEN` | 预加载 access token（通常不需要手动设置） |
| `SUNLOGIN_REFRESH_TOKEN` | 预加载 refresh token（通常不需要手动设置） |
| `SUNLOGIN_AUTH_BASE` | 覆盖登录/令牌端点（测试或代理用途） |
| `SUNLOGIN_PLUG_BASE` | 覆盖插座控制端点（测试或代理用途） |
| `SUNLOGIN_QR_BASE` | 覆盖二维码端点（测试或代理用途） |

命令行参数优先于环境变量。`C1PRO_MATCH` / `C1PRO_SN` 只用于选择设备，不会修改向日葵账号。

## systemd 部署

仓库自带 [`systemd/c1pro-bridge.service`](systemd/c1pro-bridge.service) 和 [`systemd/bridge.env.example`](systemd/bridge.env.example) 示例。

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
# 编辑 bridge.env：填入 C1PRO_BRIDGE_TOKEN 和 C1PRO_MATCH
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

`bridge.env` 中的 `C1PRO_BRIDGE_TOKEN` 是启动 `0.0.0.0` 监听所必需的。服务启动后会输出类似内容：

```text
listening=http://0.0.0.0:8787 device=C1Pro-BLE-V3 sn=***1234
```

如果 USB 盘或数据盘由 C1Pro 控制，建议先在一个可控窗口内验证 `status` 和 `on` / `off`，再让自动化接管。

## Docker 部署（可选）

Docker 主要用于 Linux / NAS 环境。安装程序默认以非 root 用户运行，数据保存在命名卷中。

```bash
cp .env.example .env
# 编辑 .env，至少设置 C1PRO_BRIDGE_TOKEN 和（多设备时的）C1PRO_MATCH

# 先登录一次，令牌会保存到 c1pro-data 卷
docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT

# 启动
docker compose up -d --build
docker compose logs -f c1pro-bridge
```

`compose.yaml` 使用 `network_mode: host`，这样局域网 API 和二维码登录页面可以通过宿主机 IP 访问。Docker Desktop for macOS 的 host 网络行为与 Linux 不同；macOS 用户建议直接使用上面的 Python 安装方式。

如果访问 Docker Hub 困难，可以通过 `BASE_IMAGE` 构建参数指定可用的镜像源：

```bash
docker compose build --build-arg BASE_IMAGE=YOUR_MIRROR/library/python:3.12-slim
```

## 开发与测试

```bash
python -m pip install .
python -m unittest discover -s tests -v
```

测试使用模拟状态和本地 HTTP 服务，不会访问向日葵账号，也不会打开或关闭真实插座。CI 在 Ubuntu（Python 3.10–3.13）和 macOS（Python 3.12）上运行。

如果修改了额外的部署文件，也可以顺便检查：

```bash
python -m compileall -q src
```

## 常见问题

**为什么登录还要扫码？**

这是向日葵对新设备的验证机制，本项目不会绕过它。正常密码登录后如果返回 `new_device_alert` / `token_verify_fail`，桥接服务会提示二维码登录；按提示用向日葵手机 App 扫码即可。

**`status` 为什么比本地开关慢？**

因为官方 C1Pro-BLE-V3 固件没有局域网控制端口，`status` 每次都需要经过向日葵云 API。`/health` 不访问云端，所以很快，但它不能代表插座的实时通断状态。

**`C1PRO_BRIDGE_TOKEN` 和向日葵密码有什么区别？**

前者是你自己生成、只用于访问本机 HTTP API 的密钥；后者是向日葵账号密码，只保存在本机并被桥接服务用来获取/刷新云端令牌。两者不要混用，也不要把同一个值重复使用。

**能同时控制多台插座吗？**

当前一个桥接实例只控制一台选定的插座。账号里可以有多台设备，`c1pro-bridge devices`（不需要桥接服务运行）或运行中的 `GET /devices` 会列出它们；你可以用 `--match` / `--sn` 选择目标。需要同时控制多台时，可以尝试为每台运行一个独立实例（分别设置 `C1PRO_CONFIG_DIR`、端口、`--match` 并分别登录）；向日葵是否允许同一账号多终端同时在线取决于官方策略，本项目没有对此做完整验证。

**支持 C2、P1、P8 等其他型号吗？**

代码会列出所有 `device_type == "sl_smartplug"` 的设备，但当前只在 C1Pro-BLE-V3 上完整验证。其他型号能否使用取决于向日葵云 API 是否提供相同的 `get_plug_status` / `set_plug_status` 接口；欢迎提交实测结果。

**会自己乱开关吗？**

桥接服务本身没有定时任务，也不会主动改变状态；只有你（或你的自动化系统）调用 `/on`、`/off`、`/switch` 时才会发出控制请求。`/devices`、`/status` 是只读请求。

**能直接公网访问吗？**

不建议。项目只提供 HTTP，不内置 TLS 和用户认证体系。如果确实需要外网访问，请在可信的反向代理后面加上 TLS 和访问控制。

**向日葵修改了接口导致失败怎么办？**

这是非官方项目，私有 API 变化是已知风险。请先确认能否正常登录、`/devices` 是否返回数据，并提交 issue，附上脱敏后的错误码（不要贴账号、密码、token 或完整 SN）。

## 相关项目

- [cx3Y/sunlogin](https://github.com/cx3Y/sunlogin)：Home Assistant 自定义集成（HACS）；
- [yuan-xin-9997/HomeAssistantControl](https://github.com/yuan-xin-9997/HomeAssistantControl)：支持米家和向日葵插座的 Windows/macOS 控制中心；
- [Home Assistant RESTful Switch](https://www.home-assistant.io/integrations/switch.rest/)：本项目 HA 接入方式依赖的 HA 核心能力；
- 向日葵 / Oray：设备与云服务提供方（本项目与其无关联）。

## 路线图

- 多设备 / 多路插座的单实例管理；
- 可选的 MQTT 接入（不是 HA 自定义组件）；
- 更多向日葵插座型号的兼容性验证；
- 更细的 CLI 本地化和诊断输出；
- 欢迎通过 issue / PR 参与。

## 免责声明

这是一个非官方的互操作项目，与向日葵 / Oray 没有关联。向日葵的私有 HTTP API 可能随时变化；本项目不提供任何绕过账号验证、设备验证或授权限制的能力。

使用本项目控制真实设备（尤其是 NAS 硬盘供电）时，请自行确认接线、目标设备和数据安全。因使用本项目导致的数据丢失、设备损坏或服务中断，由使用者自行承担。

## 许可证

[MIT](LICENSE)
