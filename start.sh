#!/bin/bash
# Launch KEYSEC Nexus on localhost only. Uses the venv built in ~/KEYSEC-NEXUS/venv.
cd "$(dirname "$0")"
export FLASK_HOST=127.0.0.1
exec "$HOME/KEYSEC-NEXUS/venv/bin/python" run.py
