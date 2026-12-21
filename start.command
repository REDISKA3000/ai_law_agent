#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/uvicorn ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
.venv/bin/python provider.py
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
