#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

supports_python() {
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 12))' >/dev/null 2>&1
}

if [[ -n "${BIORADAR_PYTHON:-}" ]]; then
  if supports_python "$BIORADAR_PYTHON"; then
    exec "$BIORADAR_PYTHON" "$SCRIPT_DIR/install.py" "$@"
  fi
  printf 'BIORADAR_PYTHON=%s 无法运行 Python 3.12+。\n' "$BIORADAR_PYTHON" >&2
  exit 1
fi

for candidate in python3.12 /opt/bioradar-python/cpython-3.12.*/bin/python3.12 python3; do
  if supports_python "$candidate"; then
    exec "$candidate" "$SCRIPT_DIR/install.py" "$@"
  fi
done

printf '%s\n' '未找到 Python 3.12+。请安装 python3.12，或将 BIORADAR_PYTHON 设为解释器的绝对路径。' >&2
exit 1
