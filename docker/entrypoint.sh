#!/usr/bin/env bash
set -euo pipefail

# Admin 入口：gunicorn 监听 8443，可选挂载 TLS 证书。
# 所有监听/证书路径都可用环境变量覆盖，方便容器与宿主导出路径解耦。

BIND="${ADMIN_BIND:-0.0.0.0}"
PORT="${ADMIN_PORT:-8443}"
WORKERS="${ADMIN_WORKERS:-1}"
THREADS="${ADMIN_THREADS:-4}"
TIMEOUT="${ADMIN_TIMEOUT:-30}"
CERTFILE="${ADMIN_TLS_CERTFILE:-/opt/xysky-admin/tls/cert.pem}"
KEYFILE="${ADMIN_TLS_KEYFILE:-/opt/xysky-admin/tls/key.pem}"

ARGS=(
  gunicorn
  --bind "${BIND}:${PORT}"
  --workers "${WORKERS}"
  --threads "${THREADS}"
  --timeout "${TIMEOUT}"
  --access-logfile -
  --error-logfile -
)

if [[ -f "${CERTFILE}" && -f "${KEYFILE}" ]]; then
  ARGS+=(--certfile "${CERTFILE}" --keyfile "${KEYFILE}")
  echo "admin: TLS enabled (${CERTFILE})"
else
  echo "admin: TLS certificates not found, serving plain HTTP"
fi

ARGS+=('app:create_app()')

exec "${ARGS[@]}"
