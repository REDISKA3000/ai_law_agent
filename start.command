#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/uvicorn ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
if .venv/bin/python -c 'from provider import CFG; exit(CFG["provider"] != "mlx")'; then
  if [ ! -f models/qwen4b/model.safetensors ] || [ ! -f models/qwen25/model.safetensors ]; then
    .venv/bin/python prepare.py
  fi
fi
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
