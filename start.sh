#!/bin/sh
set -eu
cd "$(dirname "$0")"
cd backend
if command -v uv >/dev/null; then
  env_dir=.runtime/.venv
  test -x "$env_dir/bin/python" || uv venv --python 3.12 "$env_dir"
  uv pip install --python "$env_dir/bin/python" -r local.txt
else
  env_dir=.venv
  test -d .venv || python3 -m venv .venv
  .venv/bin/python -m pip install -r local.txt
fi
cd ../frontend
test -d node_modules/typescript || npm ci --ignore-scripts
npm run build
cd ../backend
exec "$env_dir/bin/python" -m uvicorn app.studio.api:app --host 127.0.0.1 --port 8765
