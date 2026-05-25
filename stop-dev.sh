#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR"
echo "Stopping services..."
[ -f run/backend.pid ] && kill "$(cat run/backend.pid)" || true
[ -f run/mock_ollama.pid ] && kill "$(cat run/mock_ollama.pid)" || true
[ -f run/static.pid ] && kill "$(cat run/static.pid)" || true
sleep 0.3
pkill -f 'uvicorn backend.main' || true
pkill -f 'uvicorn backend.llm.mock_ollama' || true
pkill -f 'http.server' || true
rm -f run/*.pid || true
echo "Stopped."
