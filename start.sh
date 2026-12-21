#!/bin/sh
set -eu
cd "$(dirname "$0")"
cd backend
if command -v uv >/dev/null; then
  test -d .venv || uv venv --python 3.11
  uv pip install -r local.txt
else
  test -d .venv || python3 -m venv .venv
  .venv/bin/python -m pip install -r local.txt
fi
cd ../frontend
test -d node_modules/typescript || npm ci --ignore-scripts
npm run build
cd ../backend
exec .venv/bin/python -m uvicorn app.studio.api:app --host 127.0.0.1 --port 8765
