#!/usr/bin/env bash
set -euo pipefail

# QWD 入口：从环境变量注入 debug.api_token（可选），然后运行编译产物。
# QWD 只读取工作目录的 config.yml，不读取环境变量作为运行配置。

CONFIG="${QWD_CONFIG:-/app/config.yml}"

if [[ -n "${QWD_DEBUG_TOKEN:-}" ]]; then
  # config.yml 默认 api_token: ""，仅在提供 token 时替换。
  sed -i "s|api_token: \"\"|api_token: \"${QWD_DEBUG_TOKEN}\"|" "${CONFIG}"
  echo "qwd: debug.api_token injected"
else
  echo "qwd: debug.api_token empty (debug endpoints unprotected)"
fi

exec node dist/runtime/main.js
