# KEYSEC Nexus Intelligence

An on-premises intelligence platform for corrections facilities. Analysts upload inmate communications (audio and documents). The system transcribes them, flags coded language and contraband slang, maps relationships between people, and drafts incident narratives that a human reviews and approves. Transcription and the LLM both run locally, so no data has to leave the machine.

> **Status: v0.0.4, early development.** It runs end to end and has been security-tested locally (see [Security](#security)), but it has no automated test suite and has not had an independent audit. Do not put real facility data into it without your own review.

## Contents

- [Features](#features)
- [Screens](#screens)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Choosing an LLM](#choosing-an-llm)
- [Roles and permissions](#roles-and-permissions)
- [Project layout](#project-layout)
- [How it works](#how-it-works)
- [Security](#security)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Features

| Area | What it does |
|---|---|
| **Communications** | Upload audio (mp3, wav, m4a, ogg, flac, mp4), documents (pdf, docx, txt, csv) and images. Audio is transcribed locally with OpenAI Whisper in a background job queue, so work survives page navigation. Reviewers mark communications as reviewed. |
| **Slang and coded language** | Keyword, regex, phonetic and optional AI-assisted matching against a managed dictionary. Each term has a category (drug, weapon, contraband, gang, communication, evasion, violence, financial, other) and a risk level. A starter set is seeded on first run. Analysts can add terms from the UI. |
| **Entities** | People and other entities with aliases, tags, a risk level, a timeline view and CSV import. |
| **Nexus link analysis** | A NetworkX graph of entity relationships (associate, family, gang, financial, communication, conflict, witness, victim, co-defendant). Shortest paths and degrees of separation, centrality ranking, cluster detection, risk propagation and an interactive vis.js graph. |
| **Incidents and narratives** | Log incidents with PREA, use-of-force and gang flags. An LLM drafts DOC-style narratives from templates: initial report, supplemental, intelligence summary, PREA, use of force, chain of custody, gang intelligence and contraband. Analysts edit, a supervisor approves, and approved narratives export to **PDF, DOCX or TXT**. Every draft records the model and a prompt hash for auditability. |
| **Admin** | User management with roles, a system config view, a health check and a CJIS-style audit trail of significant actions. |
| **Dashboard** | Counts of high-risk entities, open incidents and unreviewed flagged communications. |

## Screens

> All screenshots use **entirely fictional demo data**. Names, doc numbers and communications are invented.

**Dashboard**: open incidents, flagged communications, high-risk entities and a live audit feed.

![Dashboard](docs/screenshots/dashboard.png)

**Nexus link analysis**: an interactive relationship graph with path finding, clustering and centrality.

![Nexus graph](docs/screenshots/nexus-graph.png)

**Communication review**: transcript, risk score, flags and reviewer workflow.

![Communication detail](docs/screenshots/communication-detail.png)

**Incident and narrative**: LLM-drafted narrative with the model, prompt hash and approval trail, exportable to PDF, DOCX and TXT.

![Narrative](docs/screenshots/narrative.png)

**Slang and coded-language dictionary**: categorised terms with risk levels and hit counts.

![Slang dictionary](docs/screenshots/slang-dictionary.png)

<details>
<summary>More screens</summary>

| | |
|---|---|
| ![Login](docs/screenshots/login.png) | ![Entities](docs/screenshots/entities.png) |
| ![Entity detail](docs/screenshots/entity-detail.png) | ![Communications](docs/screenshots/communications.png) |
| ![Incidents](docs/screenshots/incidents.png) | ![Incident detail](docs/screenshots/incident-detail.png) |
| ![Narrative composer](docs/screenshots/narrative-composer.png) | ![Audit log](docs/screenshots/admin-audit-log.png) |

</details>

## Quick start

**Requirements:** Linux or macOS, Python 3.11 or 3.12 (Whisper does not install on 3.13+), [Ollama](https://ollama.com), and `ffmpeg`.

```bash
git clone https://github.com/Nrichdav/keysec-nexus-intelligence.git
cd keysec-nexus-intelligence

# 1. Python environment
python3.12 -m venv venv
venv/bin/pip install -r requirements.txt

# 2. Config
cp .env.example .env

# 3. A local model
ollama pull qwen2.5:7b

# 4. Run (binds to 127.0.0.1 only)
./start.sh          # or: FLASK_HOST=127.0.0.1 venv/bin/python run.py
```

Open **http://127.0.0.1:5000**. Sign in as `admin` / `ChangeMe123!`. The app forces you to choose a new password (12+ characters) before it lets you do anything else. **Change it immediately.**

Optional, for audio transcription:

```bash
venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
venv/bin/pip install openai-whisper
```

CLI helpers (run from the project folder):

```bash
flask init-db         # create tables and seed default data
flask create-admin    # create or reset an admin account
flask reset-db        # DROP everything and recreate (development only)
```

## Configuration

Settings come from environment variables, usually via `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | auto-generated | Session signing key. If unset, a random key is created in `instance/secret_key` (mode 600). |
| `FLASK_ENV` | `production` | `development`, `production` or `testing`. |
| `FLASK_DEBUG` | unset | Set to `1` to enable the Werkzeug debugger. **Never on a reachable host.** |
| `FLASK_HOST` / `FLASK_PORT` | `127.0.0.1` / `5000` | Bind address. Only change the host if you understand the exposure. |
| `SESSION_COOKIE_SECURE` | `0` | Set to `1` when serving over HTTPS. |
| `ACTIVE_MODEL_PROFILE` | `llama3.2` | Which LLM profile to use (see below). |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama endpoint. |
| `LLM_TEMPERATURE` / `LLM_MAX_TOKENS` / `LLM_TIMEOUT` | `0.3` / `2048` / `120` | Generation settings. |
| `FACILITY_NAME` / `FACILITY_ID` | placeholders | Shown in the UI and exports; the ID prefixes incident numbers. |
| `WHISPER_MODEL_SIZE` / `WHISPER_DEVICE` / `WHISPER_LANGUAGE` | `medium` / `cpu` / `en` | Transcription settings. Use `cuda` if you have a GPU. |
| `NEXUS_MAX_DEPTH` / `NEXUS_MIN_EDGE_WEIGHT` / `NEXUS_HIGH_RISK_THRESHOLD` | `4` / `1.0` / `7.5` | Link-analysis tuning. |
| `CJIS_MODE` / `PREA_COMPLIANCE` | `true` / `true` | Compliance feature flags. |
| `DATABASE_URL` | SQLite file | Any SQLAlchemy URL. |

## Choosing an LLM

Set `ACTIVE_MODEL_PROFILE` to one of: `llama3.2`, `llama3.1-8b`, `llama3.1-70b`, `qwen2.5-7b`, `qwen2.5-14b`, `mistral-7b`, `phi3-mini`, `lmstudio-default`. Providers supported: **Ollama**, **LM Studio**, **vLLM** and any **OpenAI-compatible** server (`CUSTOM_LLM_BASE_URL`). To add a model, add an entry to `MODEL_PROFILES` in `config.py` and pull it into your provider.

A 7B model on a laptop GPU is usable for narratives and slang analysis. Larger models give better prose but are slower.

## Roles and permissions

| Role | Can do |
|---|---|
| `read_only` | View everything. No changes. |
| `analyst` | Create and edit entities, communications, incidents, slang terms; generate and edit narratives. |
| `supervisor` | Approve narratives. |
| `admin` | Everything, plus user management, config and the audit log. Only admins can delete entities. |

## Project layout

```
app.py          application factory, security headers, startup seeding
config.py       configuration and the LLM model registry
run.py          entry point and CLI commands
start.sh        localhost launcher
models/         SQLAlchemy models (user, audit, entity, communication, slang, nexus, incident)
routes/         Flask blueprints (auth, admin, dashboard, entities, communications,
                incidents, reports, intelligence, api) and shared helpers
services/       ai_service, whisper_service, slang_service, nexus_engine,
                narrative_service, export_service, job_queue, background
templates/      Jinja2 templates (Tailwind via CDN)
```

## How it works

1. **Ingest.** An audio upload is saved with a sanitised name and queued. A background worker transcribes it with Whisper and runs slang detection.
2. **Detect.** The slang service matches the transcript against the dictionary and, optionally, asks the LLM for contextual analysis. Hits become flags on the communication and raise its risk.
3. **Connect.** Entities and their relationships feed the Nexus graph for path, centrality and cluster analysis.
4. **Report.** An incident plus its subjects and linked communications become a prompt for the narrative service. The draft is stored with the model name and prompt hash, edited by an analyst, approved by a supervisor, then exported.
5. **Audit.** Logins, failed logins, creates, reviews, narrative generation and approval, exports and admin changes are written to the audit log.

## Security

This version was reviewed and then tested against a running instance on localhost.

**Hardening in place:** debug off by default; localhost-only bind; auto-generated secret key; CSRF protection on every state-changing request (including JSON calls); role checks on every write route; forced password change for default and admin-set passwords; 12-character minimum; scrypt password hashing; session rotation at login; HttpOnly and SameSite cookies; POST-only logout; open-redirect protection; generic login errors with equalised timing; 15-minute account lockout and a per-IP login throttle; upload extension allowlist with `secure_filename`; no raw SQL; autoescaped templates; CSP, X-Frame-Options, nosniff, Referrer-Policy and `no-store` caching on authenticated pages.

**Pen-test coverage (102 checks, all passing at time of writing):** unauthenticated access to every route, exposure of `.env`/database/key files, CSRF, user enumeration and timing, SQL injection in login and every search box, stored and reflected XSS, template injection, role escalation and write access for each role, path traversal and dangerous file types in uploads, malformed and oversized JSON, account lockout and throttling.

This is a self-review, not a certification. It does not make the app CJIS-compliant by itself.

## Known limitations

- **Not air-gapped out of the box.** The UI loads Tailwind and vis.js from public CDNs. Vendor them into `static/` for a true offline install (and tighten the CSP in `app.py`).
- **Development server.** `run.py` uses Flask's built-in server. For anything shared, run behind a real WSGI server (waitress and eventlet are already in `requirements.txt`) and a TLS-terminating proxy, and set `SESSION_COOKIE_SECURE=1`.
- **SQLite by default.** Fine for one user; use PostgreSQL via `DATABASE_URL` for concurrent use.
- **No automated tests or migrations** yet (`flask init-db` creates tables; schema changes need a manual migration).
- **AI output needs human review.** Narratives and slang analysis are drafts. Treat them as aids, not evidence.
- Whisper is optional and heavy; without it, upload still works but transcription does not.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Narrative generation fails | Is Ollama running and the model pulled? `ollama list`, then check `ACTIVE_MODEL_PROFILE`. |
| "Too many attempts" at login | The per-IP throttle (20 failures / 5 min). Wait, or restart the app. |
| Account locked | It unlocks after 15 minutes, or an admin can unlock it, or run `flask create-admin`. |
| Port 5000 in use | Set `FLASK_PORT`. |
| Whisper will not install | Use Python 3.11 or 3.12, not 3.13+. |

## License

Apache License 2.0. See [LICENSE](LICENSE).
