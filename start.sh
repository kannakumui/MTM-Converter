#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c 'import uvicorn,fastapi,httpx,zen,pydantic' 2>/dev/null || .venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python run.py
