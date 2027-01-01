#!/usr/bin/env bash
set -euo pipefail

VERSION="1.0.2"
REPO_URL="${C1PRO_REPO_URL:-https://github.com/sd24dghe/sunlogin-c1pro-bridge.git}"
REF="${C1PRO_REF:-v${VERSION}}"
IMAGE="${C1PRO_IMAGE:-ghcr.io/sd24dghe/sunlogin-c1pro-bridge:${VERSION}}"

MODE=""
INSTALL_DIR=""
PORT="8787"
MATCH=""
SN=""
TOKEN=""
ACCOUNT=""
MQTT="0"
MQTT_HOST=""
MQTT_PORT="1883"
MQTT_USERNAME=""
MQTT_PASSWORD=""
MQTT_TOPIC_PREFIX="c1pro-bridge"
NO_LOGIN="0"
RELOGIN="0"
DRY_RUN="0"
PROFILE=""
PORT_SET="0"
TOKEN_SET="0"
MATCH_SET="0"
SN_SET="0"
MQTT_EXPLICIT="0"
MQTT_HOST_SET="0"
MQTT_PORT_SET="0"
MQTT_USERNAME_SET="0"
MQTT_PASSWORD_SET="0"
MQTT_TOPIC_PREFIX_SET="0"
APT_UPDATED="0"

die() {
  echo "错误: $*" >&2
  exit 1
}

have() {
  command -v "$1" >/dev/null 2>&1
}

usage() {
  cat <<'EOF'
向日葵 C1Pro 本地控制桥 一键安装脚本

用法:
  sudo bash install.sh [选项]

安装方式（二选一；不指定时交互选择，默认 pip）:
  --pip                 Python 虚拟环境 + systemd（主力命令行模式）
  --docker              Docker Compose + GHCR 镜像（开机自启）

常用选项:
  --dir DIR             安装目录（默认 /opt/c1pro-bridge）
  --port PORT           桥接服务端口（默认 8787）
  --match TEXT          设备匹配片段（SN / 型号 / 名称）
  --sn SN               精确设备 SN
  --token TOKEN         本地 API token（不填则自动生成）
  --account ACCOUNT     向日葵账号（用于安装时登录）
  --profile NAME        登录到多账号 profile（需先准备 profiles.json）
  --no-login            跳过向日葵登录，稍后手动登录
  --relogin             已有凭据时也重新登录
  --mqtt                启用 MQTT（默认连接 127.0.0.1:1883）
  --mqtt-host HOST      启用 MQTT 并指定 broker 地址
  --mqtt-port PORT      MQTT broker 端口（默认 1883）
  --mqtt-username USER  MQTT 用户名
  --mqtt-password PASS  MQTT 密码
  --mqtt-topic-prefix P MQTT topic 前缀（默认 c1pro-bridge）
  --ref REF             Git tag/分支（默认 v1.0.2）
  --image IMAGE         覆盖 Docker 镜像（同时写入 .env 的 C1PRO_IMAGE）
  --dry-run             只打印计划，不执行
  -h, --help            显示帮助

说明:
  pip 模式需要 systemd（Debian/Ubuntu/Armbian/Raspberry Pi OS 等）。
  OpenWrt 等没有 systemd 的系统请使用 --docker（需要 Docker + Compose）。
  卸载请使用仓库里的 uninstall.sh。

示例:
  sudo bash install.sh --pip --match 1234
  sudo bash install.sh --docker --mqtt-host 192.168.1.10
  curl -fsSL https://raw.githubusercontent.com/sd24dghe/sunlogin-c1pro-bridge/main/install.sh -o install.sh
  sudo bash install.sh
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --pip) MODE="pip" ;;
    --docker) MODE="docker" ;;
    --dir) [ $# -ge 2 ] || die "--dir 需要参数"; INSTALL_DIR="$2"; shift ;;
    --port) [ $# -ge 2 ] || die "--port 需要参数"; PORT="$2"; PORT_SET="1"; shift ;;
    --match) [ $# -ge 2 ] || die "--match 需要参数"; MATCH="$2"; MATCH_SET="1"; shift ;;
    --sn) [ $# -ge 2 ] || die "--sn 需要参数"; SN="$2"; SN_SET="1"; shift ;;
    --token) [ $# -ge 2 ] || die "--token 需要参数"; TOKEN="$2"; TOKEN_SET="1"; shift ;;
    --account) [ $# -ge 2 ] || die "--account 需要参数"; ACCOUNT="$2"; shift ;;
    --profile) [ $# -ge 2 ] || die "--profile 需要参数"; PROFILE="$2"; shift ;;
    --mqtt) MQTT="1"; MQTT_EXPLICIT="1" ;;
    --mqtt-host) [ $# -ge 2 ] || die "--mqtt-host 需要参数"; MQTT_HOST="$2"; MQTT="1"; MQTT_EXPLICIT="1"; MQTT_HOST_SET="1"; shift ;;
    --mqtt-port) [ $# -ge 2 ] || die "--mqtt-port 需要参数"; MQTT_PORT="$2"; MQTT="1"; MQTT_EXPLICIT="1"; MQTT_PORT_SET="1"; shift ;;
    --mqtt-username) [ $# -ge 2 ] || die "--mqtt-username 需要参数"; MQTT_USERNAME="$2"; MQTT="1"; MQTT_EXPLICIT="1"; MQTT_USERNAME_SET="1"; shift ;;
    --mqtt-password) [ $# -ge 2 ] || die "--mqtt-password 需要参数"; MQTT_PASSWORD="$2"; MQTT="1"; MQTT_EXPLICIT="1"; MQTT_PASSWORD_SET="1"; shift ;;
    --mqtt-topic-prefix) [ $# -ge 2 ] || die "--mqtt-topic-prefix 需要参数"; MQTT_TOPIC_PREFIX="$2"; MQTT="1"; MQTT_EXPLICIT="1"; MQTT_TOPIC_PREFIX_SET="1"; shift ;;
    --no-login) NO_LOGIN="1" ;;
    --relogin) RELOGIN="1" ;;
    --dry-run) DRY_RUN="1" ;;
    --ref) [ $# -ge 2 ] || die "--ref 需要参数"; REF="$2"; shift ;;
    --image) [ $# -ge 2 ] || die "--image 需要参数"; IMAGE="$2"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $1" >&2; usage; exit 2 ;;
  esac
  shift
done

if [ "$DRY_RUN" != "1" ] && [ "$(id -u)" -ne 0 ]; then
  die "请使用 root 运行：sudo bash install.sh"
fi

if [ -z "$MODE" ]; then
  if [ -t 0 ]; then
    default_choice="1"
    pip_note="（推荐，主力命令行模式）"
    if [ ! -d /run/systemd/system ] || ! have systemctl; then
      if have docker; then
        default_choice="2"
        pip_note="（本机无 systemd，不推荐）"
      else
        pip_note="（本机无 systemd，不可用）"
      fi
    fi
    printf '%s\n' "请选择安装方式:" "  1) pip + systemd${pip_note}" "  2) Docker（镜像 + 开机自启）" >&2
    printf '[%s]: ' "$default_choice" >&2
    read -r choice || true
    case "${choice:-$default_choice}" in
      1) MODE="pip" ;;
      2) MODE="docker" ;;
      *) die "无效选择" ;;
    esac
  else
    if [ -d /run/systemd/system ] && have systemctl; then
      MODE="pip"
    elif have docker; then
      MODE="docker"
    else
      MODE="pip"
    fi
  fi
fi

case "$MODE" in
  pip|docker) ;;
  *) die "安装方式必须是 pip 或 docker" ;;
esac

if [ -z "$INSTALL_DIR" ]; then
  INSTALL_DIR="/opt/c1pro-bridge"
fi
INSTALL_DIR="${INSTALL_DIR%/}"
if [ -z "$INSTALL_DIR" ] || [ "$INSTALL_DIR" = "/" ]; then
  die "安装目录不能为空或根目录"
fi
if ! [[ "$PORT" =~ ^[0-9]+$ ]]; then
  die "端口必须是数字: $PORT"
fi

if [ "$DRY_RUN" = "1" ]; then
  cat <<EOF
[dry-run] 安装方式: $MODE
[dry-run] 安装目录: $INSTALL_DIR
[dry-run] 桥接端口: $PORT
[dry-run] 版本: $VERSION (ref=$REF, image=$IMAGE)
[dry-run] MQTT: $MQTT
[dry-run] 登录: $([ "$NO_LOGIN" = "1" ] && echo 跳过 || echo 尝试交互登录)
[dry-run] 将自动生成 token（若未通过 --token 提供）
EOF
  exit 0
fi

if [ -z "$TOKEN" ]; then
  TOKEN="${C1PRO_BRIDGE_TOKEN:-}"
fi
if [ -n "$TOKEN" ]; then
  TOKEN_SET="1"
fi

generate_token() {
  if have openssl; then
    openssl rand -hex 32
  else
    head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'
  fi
}

if [ -z "$TOKEN" ]; then
  TOKEN="$(generate_token)"
fi

run_as() {
  local user="$1"
  shift
  if have runuser; then
    runuser -u "$user" -- "$@"
  elif have sudo; then
    sudo -u "$user" -- "$@"
  else
    die "需要 runuser 或 sudo 才能切换到用户 $user"
  fi
}

install_apt() {
  if have apt-get; then
    if [ "$APT_UPDATED" != "1" ]; then
      apt-get update -qq
      APT_UPDATED="1"
    fi
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$@"
  else
    die "缺少依赖: $*，请先用系统包管理器安装"
  fi
}

get_env_line() {
  local path="$1" key="$2"
  if [ -f "$path" ]; then
    sed -n "s/^${key}=//p" "$path" | head -n 1 || true
  fi
}

set_env_line() {
  local path="$1" key="$2" value="$3"
  if grep -q "^${key}=" "$path" 2>/dev/null; then
    awk -v k="$key" -v v="$value" '
      index($0, k "=") == 1 { print k "=" v; next }
      { print }
    ' "$path" > "$path.tmp"
    mv "$path.tmp" "$path"
  else
    printf '%s=%s\n' "$key" "$value" >> "$path"
  fi
}

write_env_file() {
  local path="$1"
  local existing_token existing_port existing_mqtt existing_mqtt_host existing_mqtt_port
  local existing_mqtt_user existing_mqtt_password existing_mqtt_topic
  if [ -f "$path" ]; then
    existing_token="$(get_env_line "$path" C1PRO_BRIDGE_TOKEN)"
    existing_port="$(get_env_line "$path" C1PRO_PORT)"
    existing_mqtt="$(get_env_line "$path" C1PRO_MQTT)"
    existing_mqtt_host="$(get_env_line "$path" C1PRO_MQTT_HOST)"
    existing_mqtt_port="$(get_env_line "$path" C1PRO_MQTT_PORT)"
    existing_mqtt_user="$(get_env_line "$path" C1PRO_MQTT_USERNAME)"
    existing_mqtt_password="$(get_env_line "$path" C1PRO_MQTT_PASSWORD)"
    existing_mqtt_topic="$(get_env_line "$path" C1PRO_MQTT_TOPIC_PREFIX)"

    if [ "$TOKEN_SET" != "1" ] && [ -n "$existing_token" ]; then
      TOKEN="$existing_token"
    fi
    if [ "$PORT_SET" != "1" ] && [ -n "$existing_port" ]; then
      PORT="$existing_port"
    fi
    if [ "$MQTT_EXPLICIT" != "1" ] && { [ "$existing_mqtt" = "1" ] || [ "$existing_mqtt" = "true" ]; }; then
      MQTT="1"
      if [ -z "$MQTT_HOST" ] && [ -n "$existing_mqtt_host" ]; then MQTT_HOST="$existing_mqtt_host"; fi
      if [ -n "$existing_mqtt_port" ]; then MQTT_PORT="$existing_mqtt_port"; fi
      if [ -n "$existing_mqtt_topic" ]; then MQTT_TOPIC_PREFIX="$existing_mqtt_topic"; fi
    fi

    set_env_line "$path" C1PRO_BRIDGE_TOKEN "$TOKEN"
    set_env_line "$path" C1PRO_HOST "0.0.0.0"
    set_env_line "$path" C1PRO_PORT "$PORT"
    if [ "$MATCH_SET" = "1" ]; then set_env_line "$path" C1PRO_MATCH "$MATCH"; fi
    if [ "$SN_SET" = "1" ]; then set_env_line "$path" C1PRO_SN "$SN"; fi

    if [ "$MQTT_EXPLICIT" = "1" ]; then
      set_env_line "$path" C1PRO_MQTT "1"
      if [ "$MQTT_HOST_SET" = "1" ] || [ -z "$existing_mqtt_host" ]; then
        set_env_line "$path" C1PRO_MQTT_HOST "${MQTT_HOST:-127.0.0.1}"
      fi
      if [ "$MQTT_PORT_SET" = "1" ] || [ -z "$existing_mqtt_port" ]; then
        set_env_line "$path" C1PRO_MQTT_PORT "${MQTT_PORT:-1883}"
      fi
      if [ "$MQTT_USERNAME_SET" = "1" ]; then
        set_env_line "$path" C1PRO_MQTT_USERNAME "$MQTT_USERNAME"
      fi
      if [ "$MQTT_PASSWORD_SET" = "1" ]; then
        set_env_line "$path" C1PRO_MQTT_PASSWORD "$MQTT_PASSWORD"
      fi
      if [ "$MQTT_TOPIC_PREFIX_SET" = "1" ] || [ -z "$existing_mqtt_topic" ]; then
        set_env_line "$path" C1PRO_MQTT_TOPIC_PREFIX "${MQTT_TOPIC_PREFIX:-c1pro-bridge}"
      fi
    elif [ "$MQTT" = "1" ]; then
      # Preserve an existing enabled MQTT block when no MQTT flags were given.
      set_env_line "$path" C1PRO_MQTT "1"
    fi

    if [ "$MODE" = "docker" ]; then
      set_env_line "$path" C1PRO_IMAGE "$IMAGE"
    fi
    chmod 600 "$path"
    echo "更新配置: $path"
    return 0
  fi

  (umask 077; : > "$path")
  chmod 600 "$path"
  set_env_line "$path" C1PRO_BRIDGE_TOKEN "$TOKEN"
  set_env_line "$path" C1PRO_HOST "0.0.0.0"
  set_env_line "$path" C1PRO_PORT "$PORT"
  if [ "$MATCH_SET" = "1" ]; then set_env_line "$path" C1PRO_MATCH "$MATCH"; fi
  if [ "$SN_SET" = "1" ]; then set_env_line "$path" C1PRO_SN "$SN"; fi
  if [ "$MQTT_EXPLICIT" = "1" ]; then
    set_env_line "$path" C1PRO_MQTT "1"
    set_env_line "$path" C1PRO_MQTT_HOST "${MQTT_HOST:-127.0.0.1}"
    set_env_line "$path" C1PRO_MQTT_PORT "${MQTT_PORT:-1883}"
    if [ "$MQTT_USERNAME_SET" = "1" ]; then set_env_line "$path" C1PRO_MQTT_USERNAME "$MQTT_USERNAME"; fi
    if [ "$MQTT_PASSWORD_SET" = "1" ]; then set_env_line "$path" C1PRO_MQTT_PASSWORD "$MQTT_PASSWORD"; fi
    set_env_line "$path" C1PRO_MQTT_TOPIC_PREFIX "${MQTT_TOPIC_PREFIX:-c1pro-bridge}"
  fi
  if [ "$MODE" = "docker" ]; then
    set_env_line "$path" C1PRO_IMAGE "$IMAGE"
  fi
  chmod 600 "$path"
  echo "写入配置: $path"
}

credentials_exist() {
  local config_dir="$1"
  if [ -f "$config_dir/credentials.json" ]; then
    return 0
  fi
  if [ -d "$config_dir/profiles" ] && \
    find "$config_dir/profiles" -maxdepth 2 -name credentials.json -print -quit 2>/dev/null | grep -q .; then
    return 0
  fi
  return 1
}

print_summary() {
  local mode="$1"
  echo
  echo "============================================================"
  echo " 向日葵 C1Pro 本地控制桥 已安装"
  echo "============================================================"
  echo "安装方式 : $mode"
  echo "安装目录 : $INSTALL_DIR"
  echo "监听地址 : http://0.0.0.0:$PORT"
  echo "本地 Token:"
  echo "  $TOKEN"
  echo
  echo "HA 集成:"
  echo "  1) HACS 添加本仓库（类型 Integration），或把 custom_components/c1pro_bridge 复制到 HA 配置目录"
  echo "  2) HA 中新增集成 \"Sunlogin C1Pro Bridge\"，地址填 http://<本机IP>:$PORT，Token 填上面的值"
  echo
  if [ "$MQTT" = "1" ]; then
    echo "MQTT 已启用: broker=${MQTT_HOST:-127.0.0.1}:${MQTT_PORT} topic-prefix=${MQTT_TOPIC_PREFIX}"
  fi
  echo "查看日志:"
  if [ "$mode" = "pip" ]; then
    echo "  sudo journalctl -u c1pro-bridge -f"
    echo "  sudo systemctl status c1pro-bridge"
  else
    echo "  cd $INSTALL_DIR && docker compose logs -f c1pro-bridge"
  fi
  echo
}

install_pip() {
  echo "== 准备 Python / systemd 环境 =="
  if ! have systemctl || [ ! -d /run/systemd/system ]; then
    die "pip 模式需要 systemd；OpenWrt 等无 systemd 系统请使用 --docker，或手动在 venv 中运行 c1pro-bridge"
  fi
  if ! have git; then install_apt git; fi
  if ! have python3; then install_apt python3 python3-venv; fi
  python3 - <<'PY'
import sys
if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10+ is required")
PY

  local config_dir="/var/lib/c1pro-bridge"
  local env_dir="/etc/c1pro-bridge"
  local env_file="$env_dir/bridge.env"
  local unit_file="/etc/systemd/system/c1pro-bridge.service"

  if ! getent group c1pro >/dev/null 2>&1; then
    groupadd --system c1pro
  fi
  if ! id c1pro >/dev/null 2>&1; then
    useradd --system --gid c1pro --home-dir "$config_dir" --shell /usr/sbin/nologin c1pro
  fi

  echo "== 获取项目 $REF =="
  systemctl stop c1pro-bridge >/dev/null 2>&1 || true
  if [ -d "$INSTALL_DIR/.git" ]; then
    git -C "$INSTALL_DIR" fetch --depth 1 origin "$REF"
    git -C "$INSTALL_DIR" checkout -q FETCH_HEAD
  elif [ -e "$INSTALL_DIR" ]; then
    local backup_dir
    backup_dir="${INSTALL_DIR}.backup-$(date +%Y%m%d-%H%M%S)"
    echo "发现非 git 安装目录，备份到 $backup_dir 后重新克隆"
    mv "$INSTALL_DIR" "$backup_dir"
    git clone --depth 1 --branch "$REF" "$REPO_URL" "$INSTALL_DIR"
  else
    git clone --depth 1 --branch "$REF" "$REPO_URL" "$INSTALL_DIR"
  fi

  echo "== 创建虚拟环境并安装 =="
  if [ ! -x "$INSTALL_DIR/.venv/bin/python" ]; then
    if ! python3 -m venv "$INSTALL_DIR/.venv" 2>/dev/null; then
      install_apt python3-venv
      rm -rf "$INSTALL_DIR/.venv"
      python3 -m venv "$INSTALL_DIR/.venv"
    fi
  fi
  "$INSTALL_DIR/.venv/bin/python" -m pip install --upgrade --quiet "$INSTALL_DIR"
  chmod -R a+rX "$INSTALL_DIR"

  mkdir -p "$config_dir"
  chown c1pro:c1pro "$config_dir"
  chmod 700 "$config_dir"
  mkdir -p "$env_dir"
  chmod 755 "$env_dir"
  write_env_file "$env_file"

  echo "== 生成 systemd 服务 =="
  local protect_home="ProtectHome=true"
  case "$INSTALL_DIR" in
    /home/*|/root/*) protect_home="ProtectHome=read-only" ;;
  esac
  cat > "$unit_file" <<EOF
[Unit]
Description=Sunlogin C1Pro local HTTP bridge
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=c1pro
Group=c1pro
EnvironmentFile=$env_file
Environment=C1PRO_CONFIG_DIR=$config_dir
StateDirectory=c1pro-bridge
StateDirectoryMode=0700
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/c1pro-bridge serve
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
$protect_home
ReadWritePaths=$config_dir

[Install]
WantedBy=multi-user.target
EOF

  echo "== 向日葵登录 =="
  local have_creds="0"
  local -a profile_args=()
  local profile_hint=""
  if [ -n "$PROFILE" ]; then
    profile_args=(--profile "$PROFILE")
    profile_hint=" --profile $PROFILE"
  fi
  if credentials_exist "$config_dir"; then have_creds="1"; fi
  if [ "$NO_LOGIN" = "1" ]; then
    echo "已指定 --no-login，跳过登录。"
  elif [ "$have_creds" = "1" ] && [ "$RELOGIN" != "1" ]; then
    echo "检测到已有凭据，跳过登录（需要重新登录请加 --relogin）。"
  elif [ ! -t 0 ]; then
    echo "当前不是交互终端，跳过登录。稍后执行："
    echo "  sudo runuser -u c1pro -- env C1PRO_CONFIG_DIR=$config_dir $INSTALL_DIR/.venv/bin/c1pro-bridge login --account YOUR_ORAY_ACCOUNT${profile_hint}"
  else
    local account="$ACCOUNT"
    if [ -z "$account" ]; then
      printf '向日葵账号（留空跳过登录）: ' >&2
      read -r account || true
    fi
    if [ -n "$account" ]; then
      if ! run_as c1pro env C1PRO_CONFIG_DIR="$config_dir" "$INSTALL_DIR/.venv/bin/c1pro-bridge" login --account "$account" "${profile_args[@]}"; then
        echo "警告: 登录失败或未完成，稍后可手动重新登录。" >&2
      fi
    else
      echo "跳过向日葵登录。"
    fi
  fi

  systemctl daemon-reload
  systemctl enable c1pro-bridge >/dev/null 2>&1 || true

  local started="0"
  if credentials_exist "$config_dir"; then
    systemctl restart c1pro-bridge
    started="1"
  else
    echo "未检测到有效凭据，服务已启用但未启动。登录后执行:"
    echo "  sudo systemctl start c1pro-bridge"
  fi

  if [ "$started" = "1" ]; then
    local healthy="0"
    local attempt=0
    while [ "$attempt" -lt 20 ]; do
      if "$INSTALL_DIR/.venv/bin/python" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT}/healthz', timeout=2)" >/dev/null 2>&1; then
        healthy="1"
        break
      fi
      attempt=$((attempt + 1))
      sleep 1
    done
    if [ "$healthy" = "1" ]; then
      echo "健康检查通过: http://127.0.0.1:${PORT}/healthz"
    else
      echo "警告: 健康检查未通过，最近日志如下：" >&2
      systemctl --no-pager -l status c1pro-bridge | tail -n 20 >&2 || true
    fi
  fi

  echo "== 完成 =="
  print_summary "pip"
}

docker_credentials_exist() {
  (
    cd "$INSTALL_DIR"
    docker compose run --rm -T --entrypoint sh c1pro-bridge -c \
      'if [ -f /var/lib/c1pro-bridge/credentials.json ]; then exit 0; fi; if find /var/lib/c1pro-bridge/profiles -maxdepth 2 -name credentials.json -print -quit 2>/dev/null | grep -q .; then exit 0; fi; exit 1' \
      >/dev/null 2>&1
  )
}

install_docker() {
  echo "== 检查 Docker =="
  if ! have docker; then die "未找到 Docker；请先安装 Docker Engine 和 Compose 插件"; fi
  if ! docker compose version >/dev/null 2>&1; then die "需要 Docker Compose 插件（docker compose）"; fi
  if ! docker info >/dev/null 2>&1; then
    if have systemctl; then
      systemctl enable --now docker
    else
      die "Docker 守护进程未运行"
    fi
  fi
  if have systemctl; then
    systemctl enable docker >/dev/null 2>&1 || true
  fi

  mkdir -p "$INSTALL_DIR"
  chmod 755 "$INSTALL_DIR"
  echo "== 写入 Docker Compose 配置 =="
  cat > "$INSTALL_DIR/compose.yaml" <<EOF
services:
  c1pro-bridge:
    image: \${C1PRO_IMAGE:-$IMAGE}
    restart: unless-stopped
    network_mode: host
    env_file: .env
    volumes:
      - c1pro-data:/var/lib/c1pro-bridge

volumes:
  c1pro-data:
EOF
  write_env_file "$INSTALL_DIR/.env"

  echo "== 拉取镜像 =="
  (cd "$INSTALL_DIR" && docker compose pull)

  echo "== 向日葵登录 =="
  local have_creds="0"
  local -a profile_args=()
  local profile_hint=""
  if [ -n "$PROFILE" ]; then
    profile_args=(--profile "$PROFILE")
    profile_hint=" --profile $PROFILE"
  fi
  if docker_credentials_exist; then have_creds="1"; fi
  if [ "$NO_LOGIN" = "1" ]; then
    echo "已指定 --no-login，跳过登录。"
  elif [ "$have_creds" = "1" ] && [ "$RELOGIN" != "1" ]; then
    echo "检测到已有凭据，跳过登录（需要重新登录请加 --relogin）。"
  elif [ ! -t 0 ]; then
    echo "当前不是交互终端，跳过登录。稍后执行："
    echo "  cd $INSTALL_DIR && docker compose run --rm c1pro-bridge login --account YOUR_ORAY_ACCOUNT${profile_hint}"
  else
    local account="$ACCOUNT"
    if [ -z "$account" ]; then
      printf '向日葵账号（留空跳过登录）: ' >&2
      read -r account || true
    fi
    if [ -n "$account" ]; then
      if ! (cd "$INSTALL_DIR" && docker compose run --rm c1pro-bridge login --account "$account" "${profile_args[@]}"); then
        echo "警告: 登录失败或未完成，稍后可手动重新登录。" >&2
      fi
    else
      echo "跳过向日葵登录。"
    fi
  fi

  local started="0"
  if docker_credentials_exist; then
    (cd "$INSTALL_DIR" && docker compose up -d)
    started="1"
  else
    echo "未检测到有效凭据，尚未启动容器。登录后执行："
    echo "  cd $INSTALL_DIR && docker compose up -d"
  fi

  if [ "$started" = "1" ]; then
    local healthy="0"
    local attempt=0
    while [ "$attempt" -lt 20 ]; do
      if (cd "$INSTALL_DIR" && docker compose exec -T c1pro-bridge python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT}/healthz', timeout=2)") >/dev/null 2>&1; then
        healthy="1"
        break
      fi
      attempt=$((attempt + 1))
      sleep 1
    done
    if [ "$healthy" = "1" ]; then
      echo "健康检查通过: http://127.0.0.1:${PORT}/healthz"
    else
      echo "警告: 健康检查未通过，最近日志如下：" >&2
      (cd "$INSTALL_DIR" && docker compose logs --tail=30) >&2 || true
    fi
  fi

  echo "== 完成 =="
  print_summary "docker"
}

if [ "$MODE" = "pip" ]; then
  install_pip
else
  install_docker
fi
