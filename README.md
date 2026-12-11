# KEYSEC Nexus Intelligence

An air-gapped intelligence platform for corrections facilities. Analysts upload inmate communications, and the system transcribes them, flags coded language and contraband slang, maps relationships between people, and drafts incident narratives for review. Transcription and the LLM both run on-premises.

> Version 0.0.4. Security-hardened and reorganised into a proper package layout.

## Layout

```
app.py  config.py  run.py  start.sh
models/     SQLAlchemy models
routes/     Flask blueprints (auth, admin, entities, comms, incidents, reports, intel, api)
services/   AI, slang, nexus graph, narrative, export, Whisper
templates/  Jinja2 templates
```

## Setup (Linux)

Requires Python 3.11/3.12, [Ollama](https://ollama.com) with a model pulled (default `qwen2.5:7b`), and `ffmpeg`.

```bash
uv venv --python 3.12 venv && uv pip install -p venv/bin/python -r requirements.txt
cp .env.example .env
./start.sh        # serves http://127.0.0.1:5000 (localhost only)
```

First login is `admin` / `ChangeMe123!`; a password change (12+ characters) is forced immediately.
Set `FLASK_HOST` to expose it beyond localhost, and put it behind TLS with `SESSION_COOKIE_SECURE=1` if you do.

## Security notes

- Debug mode is off unless `FLASK_DEBUG=1`. A random secret key is generated on first start (`instance/secret_key`).
- CSRF on all state-changing requests, role-based access (admin / supervisor / analyst / read_only), timed account lockout, per-IP login throttle, audit log, security headers and CSP.
- Never commit `.env`, `instance/`, or `*.db` (they are git-ignored).
- The UI loads Tailwind and vis.js from CDNs; vendor them locally for a truly air-gapped install.

## Features

Communications and Whisper transcription, slang detection, entities, NetworkX link analysis, incidents with LLM-drafted narratives (PDF/DOCX/TXT export), admin and CJIS-style audit trail.
