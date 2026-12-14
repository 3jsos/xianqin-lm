#!/usr/bin/env bash
# One-command start for macOS / Linux:
#   bash start.sh   (or double-click start.command on macOS)
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "未找到 python3，请先安装 Python 3.10+。"
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[i] 创建虚拟环境 .venv ……"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

python bootstrap.py
exec python serve/web_server.py --port 8770 --open
