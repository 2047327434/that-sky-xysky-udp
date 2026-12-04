#!/usr/bin/env sh
set -eu

python3 -m py_compile app.py official_client.py season_editor.py
python3 -m py_compile scripts/bootstrap_settings.py scripts/init_bridge_secret.py scripts/db_maintenance.py
node --check plugins/admin-bridge.js
echo "Static checks passed."
