#!/bin/sh
set -eu

PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
UX_PYTHON="$PROJECT_ROOT/backend/.venv/bin/python"
# One virtualenv now: the workspace service's dependencies were a strict
# subset of the engine's, so a second env bought nothing but a second thing
# to keep in sync.
TASK_ADMIN_PYTHON="$PROJECT_ROOT/backend/.venv/bin/python"

# A rebuilt workspace can reuse the already-provisioned source environments;
# a standalone checkout still uses its own venvs exactly as documented.
if [ ! -x "$UX_PYTHON" ] && [ -x "$PROJECT_ROOT/../UXFile/backend/.venv313/bin/python" ]; then
  UX_PYTHON="$PROJECT_ROOT/../UXFile/backend/.venv313/bin/python"
fi
if [ ! -x "$TASK_ADMIN_PYTHON" ] && [ -x "$PROJECT_ROOT/../demo/backend/.venv/bin/python" ]; then
  TASK_ADMIN_PYTHON="$PROJECT_ROOT/../demo/backend/.venv/bin/python"
fi

if [ ! -x "$UX_PYTHON" ]; then
  echo "Create backend/.venv first; see README.md."
  exit 1
fi
if [ ! -x "$TASK_ADMIN_PYTHON" ]; then
  echo "Create task_admin_backend/.venv first; see README.md."
  exit 1
fi

# Job control, so each background job below becomes its own process group and
# can be killed as a group. Without it the pids collected below are only the
# `( ... ) &` subshells, and killing a subshell leaves its child running:
# uvicorn (plus its reloader) and npm/vite would survive and keep holding
# :8000/:4176/:5173, so the next run failed with an address-already-in-use
# error that looks nothing like its cause. dev.ps1 solves the same problem
# with `taskkill /T`.
set -m

cleanup() {
  for pid in "${UX_PID:-}" "${TASK_ADMIN_PID:-}" "${FRONTEND_PID:-}"; do
    [ -n "$pid" ] || continue
    # A negative pid means the whole process group. Fall back to the bare pid
    # if the group has already gone away.
    kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

(
  cd "$PROJECT_ROOT/backend"
  "$UX_PYTHON" -m uvicorn --app-dir src govhub.engine.main:app --host 127.0.0.1 --port 8000
) &
UX_PID=$!

(
  cd "$PROJECT_ROOT/backend"
  GOVHUB_STORE=${GOVHUB_STORE:-postgres} PYTHONPATH=src \
    "$TASK_ADMIN_PYTHON" -m govhub.workspace.api.local_server --host 127.0.0.1 --port 4176
) &
TASK_ADMIN_PID=$!

(
  cd "$PROJECT_ROOT/frontend"
  npm run dev -- --host 127.0.0.1
) &
FRONTEND_PID=$!

printf '\n  engine    http://127.0.0.1:8000\n'
printf '  relay     http://127.0.0.1:4176\n'
printf '  frontend  http://127.0.0.1:5173\n\n'
printf '  Ctrl+C stops all three.\n'

# Exit as soon as ANY of the three dies, not once all of them have. A plain
# `wait` returns only when every job has ended, so an engine that dies on a bad
# config left the other two running: the browser still loaded :5173, the app
# looked healthy, and every request failed for no visible reason. `wait -n`
# would express this directly but needs bash 4.3+, and macOS still ships bash
# 3.2, so this polls the pids instead. The EXIT trap stops the survivors.
while kill -0 "$UX_PID" 2>/dev/null \
   && kill -0 "$TASK_ADMIN_PID" 2>/dev/null \
   && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
