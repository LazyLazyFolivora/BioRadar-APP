#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
python="$PWD/.venv/bin/python"
if [[ -d .venv && ! -x .venv ]]; then
  printf '%s\n' '当前账号无法进入 backend/.venv。请检查目录的所有者和执行权限，并用运行后端的账号准备环境。' >&2
  exit 1
fi
if [[ ! -f "$python" || ! -f .env ]]; then
  printf '%s\n' '缺少 backend/.venv 或 backend/.env，请先执行 backend/deploy/native/install.sh 准备环境。' >&2
  exit 1
fi
if [[ ! -x "$python" || ! -r .env ]]; then
  printf '%s\n' '当前账号无法执行 backend/.venv/bin/python 或读取 backend/.env。请检查所有者和权限。' >&2
  exit 1
fi

"$python" deploy/native/install.py --ensure-startup-database
"$python" -m radar_backend.cli migrate
"$python" -m radar_backend.cli import-presets
if ! "$python" -m radar_backend.capacity check; then
  printf '%s\n' '容量检查未通过：API 仍会启动，但研究生成可能不可用。请按 CAPACITY.md 修复 Redis/协调状态；脚本不会自动初始化或重置名额。' >&2
fi

pids=()
stop_children() {
  if (( ${#pids[@]} )); then
    kill -TERM "${pids[@]}" 2>/dev/null || true
    wait "${pids[@]}" 2>/dev/null || true
  fi
}
trap stop_children EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"$python" -m radar_backend.cli serve &
pids+=("$!")
"$python" -m radar_backend.cli worker --schedule &
pids+=("$!")

if wait -n; then
  status=1
else
  status=$?
fi
printf '%s\n' 'API 或 worker 已退出，正在停止另一个进程。' >&2
exit "$status"
