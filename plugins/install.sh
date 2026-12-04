#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${PLUGIN_DIR:-/opt/xysky/plugins}"
OWNER="${PLUGIN_OWNER:-root}"
GROUP="${PLUGIN_GROUP:-root}"
MODE="${PLUGIN_MODE:-640}"
SERVICE="${XYSKY_SERVICE:-sky-xysky}"
BACKUP_ROOT="${PLUGIN_BACKUP_DIR:-/opt/xysky/backups/plugins}"

if [ "$(id -u)" -ne 0 ]; then
  echo "请使用 root 运行，或通过 sudo 执行。" >&2
  exit 1
fi

if [ ! -d "$TARGET_DIR" ]; then
  echo "插件目录不存在：$TARGET_DIR" >&2
  exit 1
fi

stamp="$(date +%Y%m%d-%H%M%S)"
backup_dir="$BACKUP_ROOT/$stamp"
mkdir -p "$backup_dir"

for file in "$SOURCE_DIR"/*.js; do
  [ -f "$file" ] || continue
  name="$(basename "$file")"
  if [ -f "$TARGET_DIR/$name" ]; then
    cp -a "$TARGET_DIR/$name" "$backup_dir/$name"
  fi
  install -m "$MODE" -o "$OWNER" -g "$GROUP" "$file" "$TARGET_DIR/$name"
  echo "安装 $name"
done

echo "备份目录：$backup_dir"

if [ "${SKIP_RESTART:-0}" = "1" ]; then
  echo "已跳过重启；请手动重启 $SERVICE。"
  exit 0
fi

systemctl restart "$SERVICE"
systemctl is-active --quiet "$SERVICE"
sleep 2
journalctl -u "$SERVICE" -n 30 --no-pager | grep -E "Load [0-9]+ Plugins|Plugin:" || true
echo "插件安装完成，服务 $SERVICE 已重启。"
