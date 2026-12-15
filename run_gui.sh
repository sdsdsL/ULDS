#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] || { echo "[ERROR] Сначала setup.sh"; exit 1; }
source .venv/bin/activate
python ulds.py gui