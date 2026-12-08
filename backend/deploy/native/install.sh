#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' '需要系统 Python 3.12+。Ubuntu 24.04 可先执行：sudo apt install python3 python3-venv'
  exit 1
fi
exec python3 "$SCRIPT_DIR/install.py" "$@"
