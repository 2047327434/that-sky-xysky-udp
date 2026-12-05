#!/usr/bin/env bash
set -euo pipefail

# ColorSky 入口：按端口区间生成 supervisord 程序段，一个端口一个房间进程。
# 所有进程共用同一个 QWD WebSocket 地址，public_uri 用客户端可达的公网 IP。

PUBLIC_IP="${PUBLIC_IP:?PUBLIC_IP 必须设置（客户端可达的公网 IP）}"
QWD_URL="${QWD_URL:-ws://127.0.0.1:1131}"
UDP_HOST="${UDP_HOST:-0.0.0.0}"
UDP_PORT_START="${UDP_PORT_START:-19133}"
UDP_PORT_END="${UDP_PORT_END:-19162}"

mkdir -p /etc/supervisor/conf.d
CONF=/etc/supervisor/conf.d/colorsky.conf
: > "${CONF}"

for port in $(seq "${UDP_PORT_START}" "${UDP_PORT_END}"); do
  cat >> "${CONF}" <<EOF
[program:colorsky-${port}]
command=/usr/local/bin/colorsky-udp --host ${UDP_HOST} --port ${port} --qwd-url ${QWD_URL} --public-uri ${PUBLIC_IP}:${port}
autostart=true
autorestart=true
startretries=999
stdout_logfile=/dev/stdout
stdout_logfile_maxbytes=0
stderr_logfile=/dev/stderr
stderr_logfile_maxbytes=0

EOF
done

echo "colorsky: starting rooms ${UDP_PORT_START}-${UDP_PORT_END} -> ${QWD_URL} (public ${PUBLIC_IP})"
# -n 前台运行，配合默认 /etc/supervisor/supervisord.conf 的 conf.d include。
exec supervisord -n -c /etc/supervisor/supervisord.conf
