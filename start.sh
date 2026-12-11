#!/bin/bash
# Launch KEYSEC Nexus on localhost only. Uses ./venv if present.
cd "$(dirname "$0")"
export FLASK_HOST="${FLASK_HOST:-127.0.0.1}"
PY=./venv/bin/python
[ -x "$PY" ] || PY="$HOME/KEYSEC-NEXUS/venv/bin/python"
[ -x "$PY" ] || PY=python3
exec "$PY" run.py
