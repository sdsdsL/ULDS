#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] || { echo "[ERROR] Сначала setup.sh"; exit 1; }
source .venv/bin/activate
export PORT="${PORT:-5000}"
echo "Откройте http://localhost:$PORT"
python web_server.py