#!/usr/bin/env bash
set -euo pipefail

MODE=""
INSTALL_DIR="/opt/c1pro-bridge"
CONFIG_DIR="/var/lib/c1pro-bridge"
ENV_DIR="/etc/c1pro-bridge"
SERVICE="c1pro-bridge"
PURGE="0"
DRY_RUN="0"

die() { echo "错误: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

usage() {
  cat <<'EOF'
向日葵 C1Pro 本地控制桥 卸载脚本

用法:
  sudo bash uninstall.sh [选项]

选项:
  --pip                卸载 pip + systemd 安装
  --docker             卸载 Docker Compose 安装
  --dir DIR            安装目录（默认 /opt/c1pro-bridge）
  --purge              同时删除凭据、配置和 c1pro 系统用户
  --dry-run            只打印计划，不执行
  -h, --help           显示帮助

默认会删除服务、程序和 systemd 单元，但保留：
  /var/lib/c1pro-bridge/   （Oray 凭据）
  /etc/c1pro-bridge/       （本地 API token / 配置）
Docker 模式默认执行 docker compose down，但保留数据卷。
加 --purge 才会删除数据卷、凭据、环境文件和 c1pro 系统用户。
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --pip) MODE="pip" ;;
    --docker) MODE="docker" ;;
    --dir) [ $# -ge 2 ] || die "--dir 需要参数"; INSTALL_DIR="$2"; shift ;;
    --purge) PURGE="1" ;;
    --dry-run) DRY_RUN="1" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $1" >&2; usage; exit 2 ;;
  esac
  shift
done

INSTALL_DIR="${INSTALL_DIR%/}"
if [ -z "$INSTALL_DIR" ] || [ "$INSTALL_DIR" = "/" ]; then
  die "安装目录不能为空或根目录"
fi

if [ "$DRY_RUN" != "1" ] && [ "$(id -u)" -ne 0 ]; then
  die "请使用 root 运行：sudo bash uninstall.sh"
fi

if [ -z "$MODE" ]; then
  if [ -f "/etc/systemd/system/${SERVICE}.service" ]; then
    MODE="pip"
  elif [ -f "$INSTALL_DIR/compose.yaml" ]; then
    MODE="docker"
  else
    die "无法判断安装方式；请指定 --pip 或 --docker"
  fi
fi
case "$MODE" in
  pip|docker) ;;
  *) die "安装方式必须是 pip 或 docker" ;;
esac

run() {
  if [ "$DRY_RUN" = "1" ]; then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

remove_path() {
  local target="$1"
  if [ -e "$target" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      printf '[dry-run] rm -rf %s\n' "$target"
    else
      rm -rf -- "$target"
    fi
  fi
}

if [ "$MODE" = "pip" ]; then
  echo "== 卸载 pip + systemd 安装 =="
  if have systemctl; then
    run systemctl stop "$SERVICE" >/dev/null 2>&1 || true
    run systemctl disable "$SERVICE" >/dev/null 2>&1 || true
  fi
  remove_path "/etc/systemd/system/${SERVICE}.service"
  if [ "$DRY_RUN" != "1" ] && have systemctl; then
    systemctl daemon-reload
  fi
  remove_path "$INSTALL_DIR"
  if [ "$PURGE" = "1" ]; then
    remove_path "$ENV_DIR"
    remove_path "$CONFIG_DIR"
    if [ "$DRY_RUN" != "1" ]; then
      id c1pro >/dev/null 2>&1 && userdel c1pro >/dev/null 2>&1 || true
      getent group c1pro >/dev/null 2>&1 && groupdel c1pro >/dev/null 2>&1 || true
    else
      echo "[dry-run] userdel c1pro / groupdel c1pro"
    fi
  else
    echo "保留数据: $CONFIG_DIR 和 $ENV_DIR（加 --purge 可删除）"
  fi
else
  echo "== 卸载 Docker Compose 安装 =="
  if [ -f "$INSTALL_DIR/compose.yaml" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      if [ "$PURGE" = "1" ]; then
        echo "[dry-run] cd $INSTALL_DIR && docker compose down -v"
      else
        echo "[dry-run] cd $INSTALL_DIR && docker compose down"
      fi
    else
      if [ "$PURGE" = "1" ]; then
        (cd "$INSTALL_DIR" && docker compose down -v)
      else
        (cd "$INSTALL_DIR" && docker compose down)
      fi
    fi
  fi
  remove_path "$INSTALL_DIR"
  if [ "$PURGE" = "1" ]; then
    echo "Docker 数据卷已随 docker compose down -v 删除"
  else
    echo "保留 Docker 数据卷（加 --purge 可删除）"
  fi
fi

echo "== 卸载完成 =="
echo "注意: 导航页/Home Assistant 中指向本桥接的 c1pro.json、HA 集成或 MQTT discovery 可能需要手动清理。"
