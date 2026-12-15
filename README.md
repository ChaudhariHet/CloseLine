# CloseLine

Lead management, transparent rule-based lead scoring, automated follow-up drafting with human review, and real-time analytics — built with FastAPI, SQLite/PostgreSQL, and no-build React via CDN.

> **Demo / Synthetic Data / Simulated Email:** CloseLine is a demo application. Seeded leads are synthetic, **Try it live** behaviour signals are manually entered, and clicking **Approve and send (simulated)** only updates the database — **no real emails are ever sent**.

## Setup & Run Locally (SQLite Default)

```bash
pip install -r requirements.txt
cp .env.example .env
# Set SIGNUP_CODE and SECRET_KEY in .env
# Optional: add GEMINI_API_KEY in .env (without a key, CloseLine uses built-in templates)
uvicorn app.main:app --reload --env-file .env
```

- Landing page: `http://localhost:8000/`
- Dashboard (requires signup/login with `SIGNUP_CODE`): `http://localhost:8000/app`
- Health check: `http://localhost:8000/health`

When `DATABASE_URL` is unset, CloseLine defaults to local SQLite (`sqlite:///closeline.db`).

### Run Automated Tests (No Real AI Calls)

```bash
python -m pytest -v
```

Tests run against an isolated temporary SQLite database with `GEMINI_API_KEY` disabled / mocked `httpx` responses, covering scoring, score-gap calculation, invite-code auth, multi-user isolation, webhook `X-API-Key` auth, CSV/rate/daily-AI limits, draft safety flags, stage/reminder flows, analytics, `/health`, and PostgreSQL URL normalization.

## Deploy on Render (PostgreSQL)

This repository includes a `Dockerfile` and `render.yaml` Blueprint for Render:

1. Push the `production` branch to GitHub (make sure `.env` and `*.db` are **not** committed).
2. In the Render dashboard, select **New + → Blueprint** and connect your repository.
3. `render.yaml` provisions a PostgreSQL database (`closeline-db`) and a Docker web service (`closeline`) with health checks on `/health`.
4. Set the remaining secret environment variables in Render when prompted:
   - `SECRET_KEY` — long random string used to sign `HttpOnly` session cookies (`Secure` and `SameSite=Lax` when `ENV=production`)
   - `SIGNUP_CODE` — invite code required on `/api/auth/signup`
   - `GEMINI_API_KEY` — optional Gemini API key (without it, built-in templates are used)
   - `GEMINI_MODEL` — optional model ID (defaults to `gemini-3.5-flash-lite`)
   - `DATABASE_URL` — wired automatically from `closeline-db` (`postgres://` and `postgresql://` prefixes are normalized to `postgresql+psycopg://`)

## Architecture

```text
+---------------------------------------------------------------+
|  Browser (No-build CDN React 18 + htm + Tailwind CSS)         |
|  - /     static/landing.html  (Landing + Example Hot lead)    |
|  - /app  static/index.html    (Auth, Queue, Follow-ups due,   |
|                                All leads, Analytics,          |
|                                Try it live, Lead panel)       |
+-------------------------------+-------------------------------+
                                | HTTP / JSON (/api/*, /health)
                                v
+---------------------------------------------------------------+
|  FastAPI Backend (app/main.py, app/security.py)               |
|  - Invite-code signup, bcrypt passwords, signed HttpOnly      |
|    session cookies, and per-user X-API-Key webhooks           |
|  - Owner-isolated leads, analytics, reminders, & demo reset   |
|  - Sliding-window rate limits, CSV/field caps, security hdrs  |
|  - Lifespan schema initialization & /health check             |
+---------------+-------------------------------+---------------+
                |                               |
                v                               v
+-------------------------------+  +----------------------------+
|  app/scoring.py               |  |  app/followup.py           |
|  - Fit (0-40) + Intent (0-60) |  |  - Gemini API drafting     |
|  - Hot (75+), Warm (45-74),   |  |    with template fallback  |
|    Cold (<45)                 |  |  - Safe error logging      |
|  - Next action & score gap    |  |    (no secrets/bodies)     |
|    ("What would raise score") |  |  - Draft safety checks     |
+---------------+---------------+  +----------------------------+
                |                               |
                +---------------+---------------+
                                v
+---------------------------------------------------------------+
|  Database via SQLAlchemy (app/db.py)                          |
|  - PostgreSQL (via psycopg) when DATABASE_URL is set          |
|  - SQLite (closeline.db) as local default                     |
|  - users & owner-scoped leads tables                          |
+---------------------------------------------------------------+
```

## Scoring Rules

- **Firmographic Fit (max 40)**: company size (3–15), target industry (+10 for SaaS, FinTech, Manufacturing, Healthcare, Retail), role (+15 decision-maker, +8 manager).
- **Behavioural Intent (max 60)**: pricing page views (+10 each, max 30), website visits (+1 each, max 15), recency (+15 if active within 7 days, +7 within 30 days).
- **Tiers & Next Actions**:
  - `Hot` (75+): **Call today**
  - `Warm` (45–74): **Send industry example**
  - `Cold` (<45): **Add to nurture list**

## What Is Simulated

- **Email sending**: Clicking **Approve and send (simulated)** or **Approve and send 2nd email (simulated)** records approval, timestamps, and stage/reminder transitions in the database — no real email leaves the system.
- **Seed lead data**: Each newly registered user receives 25 synthetic leads (and can reset only their own workspace via **Reset demo data**).
- **Try it live behaviour fields**: Website visits, pricing page views, and days since active are manually entered simulated signals for testing scoring.
- **Demo: make due now**: Moves a scheduled 3-day follow-up reminder to due immediately so the second-email flow can be demonstrated without waiting 3 days.

## Limitations

- **Single-process in-memory rate limits & draft lock**: Sliding-window rate limiting and concurrent Hot-lead draft guards live in process memory and assume a single web worker/instance.
- **Draft safety checks**: Regex heuristics flag monetary figures, percentages, and replied/opened claims for human review, but cannot catch every possible hallucination; human review before approval is required.
- **CDN dependencies**: The frontend loads React, htm, and Tailwind CSS from public CDNs and requires internet access in the browser.
- **AI quota / fallback**: When `GEMINI_API_KEY` is unset, the per-user daily cap (`DAILY_AI_DRAFT_LIMIT`) is reached, or Gemini returns an error, CloseLine falls back to deterministic templates and labels each draft's source (`ai` or `template`).
