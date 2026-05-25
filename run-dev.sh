#!/usr/bin/env bash
set -euo pipefail
# Quick dev runner: starts mock LLM, backend, and static server with logs and pid files
ROOT_DIR=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT_DIR"
if [ ! -f .venv/bin/activate ]; then
  echo ".venv not found. Create virtualenv and install deps first." >&2
  exit 1
fi
source .venv/bin/activate
export PYTHONPATH="$ROOT_DIR"
mkdir -p run logs

echo "Starting mock LLM on 127.0.0.1:11434"
setsid .venv/bin/python -m uvicorn backend.llm.mock_ollama:app --host 127.0.0.1 --port 11434 > logs/mock_ollama.log 2>&1 < /dev/null &
echo $! > run/mock_ollama.pid

echo "Starting backend on 127.0.0.1:8000"
setsid .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 > logs/backend.log 2>&1 < /dev/null &
echo $! > run/backend.pid

echo "Starting static server on http://0.0.0.0:3000"
setsid python3 -m http.server 3000 --directory frontend/static > logs/static.log 2>&1 < /dev/null &
echo $! > run/static.pid

echo "Started. PIDs:"
cat run/*.pid
echo "Tail logs with: tail -F logs/backend.log logs/mock_ollama.log logs/static.log"

if [ "${1-}" = "test" ]; then
  echo "Running tests..."
  PYTHONPATH="$ROOT_DIR" .venv/bin/pytest -q
fi
