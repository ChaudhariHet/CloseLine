# CloseLine

Know who to contact first, and what to say.

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-121212)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-121212)
![SQLite and PostgreSQL](https://img.shields.io/badge/Database-SQLite%20%7C%20PostgreSQL-121212)

## The Problem and What CloseLine Does

Sales and founder-led teams often receive new inbound inquiries from web forms, demos, and CSV exports in a flat chronological inbox. High-fit, high-intent buyers wait behind low-priority contacts, and writing individualized first replies takes time.

CloseLine scores each incoming lead on a transparent 0–100 rule-based scale (Fit out of 40 and Intent out of 60), orders unsent leads in a **Contact now** queue with Hot leads and longest-waiting leads first, drafts first and second follow-up emails via Gemini with template fallback, checks drafts for risky claims, and requires human approval before recording a simulated send.

## Screenshots

![CloseLine landing page in dark mode](docs/screenshots/landing-dark.png)
*Dark-mode landing page with directional warm-amber and ice-blue `SideRays` lighting, the headline "Know who to contact first, and what to say.", and a clearly labelled synthetic example lead card (Priya Nair, 94/100 Hot, Call today) showing Fit 37/40, Intent 57/60, scoring reasons, and a template follow-up draft requiring human approval.*

![CloseLine landing page in light mode](docs/screenshots/landing-light.png)
*The same landing page in light mode, tuned to warm off-white surfaces with softened `SideRays` lighting, switched via the theme toggle in the top navigation bar.*

![CloseLine lead detail panel in dark mode](docs/screenshots/lead-panel.png)
*Lead panel for Meera Shah (100 · Hot, next action Call today, stage New, consent Unknown, waiting 1d 17h, synthetic demo) with Firmographic fit 40/40 (amber bar) and Behavioural intent 60/60 (ice-blue bar), an editable template-sourced follow-up draft ("Meera, faster lead follow-up at Northwind Systems"), simulated-mode notice, and Reply-To indicator.*

![CloseLine Contact now queue in dark mode](docs/screenshots/queue.png)
*Contact now queue showing 25 unsent leads ordered Hot-first then longest waiting, with 15 waiting over 24h highlighted in red, warm-accented Warm badges, top scoring reasons, next actions, and Review draft buttons, alongside the active Email: Simulated mode indicator.*

![CloseLine Analytics view in dark mode](docs/screenshots/analytics.png)
*Analytics dashboard computed from database records, displaying 25 total leads, 25 unsent in queue, 15 waiting > 24h, 0 follow-ups due, 0 approved (simulated), no median approval time yet, and breakdowns by tier (Hot 9, Warm 13, Cold 3), stage (New 25), and source (referral 9, web 9, inbound 4, demo 3).*

## Features

- **Contact now queue**: Lists unsent leads sorted by tier (`Hot`, `Warm`, `Cold`) and then longest waiting (`created_at` ascending), highlighting unsent leads waiting over 24 hours.
- **Fit and Intent breakdown**: Displays Firmographic Fit (out of 40) and Behavioural Intent (out of 60) as separate bars with point-by-point scoring reasons, plus **What would raise this score** guidance for Warm and Cold leads.
- **Rule-based next actions**: Assigns `Call today` (Hot), `Send industry example` (Warm), or `Add to nurture list` (Cold).
- **Follow-up drafting and safety review**: Generates first replies and 3-day second follow-ups via Google Gemini with automatic fallback to built-in templates, labels each draft's source (`ai` or `template`), and flags monetary figures, percentages, or replied/opened claims for human review.
- **3-day follow-up reminders**: Schedules a second follow-up 3 days after an approved first send, exposes a **Follow-ups due** queue, stops reminders automatically when a lead moves to `Qualified`, `Closed`, or `opted_out`, and includes a **Demo: make due now** trigger.
- **Mode-gated email sending (Brevo HTTP API)**: Behind `EMAIL_MODE=simulated|test|live` (default `simulated`), sends only after human approval through a generic `EmailProvider` interface with a Brevo HTTP-API implementation. Includes per-lead `consent_status` (`unknown`, `opted_in`, `opted_out` — `live` mode sends only to `opted_in` leads, while `test` mode allows `unknown`/`opted_in` on allowlisted test addresses), `Reply-To` set to the logged-in user's email while keeping `From` as the verified sender, a per-lead **Email history** list from `email_sends`, a per-user suppression list, signed expiring unsubscribe tokens with a public `/unsubscribe` page, sender name and physical address footers from env, a delivery/bounce webhook disabled unless `EMAIL_WEBHOOK_SECRET` is set, a per-user daily send cap, `EMAIL_TEST_ALLOWLIST` enforcement in `test` mode, and required-config preflight checks in `live` mode. The UI always shows the current mode and matches Approve button labels to it.
- **Lead stages and activity timeline**: Tracks `New`, `Contacted`, `Qualified`, and `Closed` stages (editable in the panel and filterable in lists) alongside a persisted per-lead activity timeline.
- **Real database analytics**: Calculates counts by tier, stage, and source, waiting > 24h count, due reminders, and median capture-to-first-approved duration directly from SQLite or PostgreSQL.
- **Outcomes and scoring calibration**: Requires a `won`/`lost` outcome and reason when moving a lead to `Closed`, provides an owner-scoped **Outcomes** view with conversion rates by tier, source, and each scoring reason, and shows an advisory-only calibration report only once at least 50 closed, non-synthetic leads exist (seeded demo and sample leads are marked synthetic and excluded; scoring weights are never changed automatically).
- **Database-backed job queue**: Persists background work in a SQL `jobs` table (`type`, `payload`, `owner_id`, `status`, `attempts`, `run_at`, `last_error`) processed by an in-process worker thread started with the app, with exponential backoff retries, stale-lock reaping, sanitized `last_error` recording (exception type or safe internal message only), and recovery of pending/interrupted jobs on restart (no Redis, Celery, or external broker).
- **CRM webhook mapping & CSV export**: `POST /api/leads/ingest` accepts native CloseLine, HubSpot-style (nested `properties` or flat), and Salesforce-style (`FirstName`/`LastName`/`Email`/`Company`/etc. or wrapped `sobject`) payloads protected by the per-user `X-API-Key`, validates them, and deduplicates by email. `GET /api/leads/export` exports only the logged-in user's leads as CSV including `score`, `tier`, `stage`, and `outcome` (with formula-injection neutralization).
- **Multi-user isolation and webhook ingestion**: Supports invite-code signup (`SIGNUP_CODE`), `bcrypt` password hashing, signed `HttpOnly` session cookies (`SECRET_KEY` / `SESSION_SECRET`), per-user `X-API-Key` webhook ingestion with key rotation, email deduplication per owner, CSV upload (up to 1 MB / 500 rows), **Try it live** testing, **Reset demo data** per account, sliding-window rate limits, daily AI draft caps, and dark/light themes.

## How Scoring Works

Scoring in [app/scoring.py](app/scoring.py) is deterministic and rule-based, not machine learning.

| Category | Signal | Condition | Points | Max |
| --- | --- | --- | --- | --- |
| Fit (40) | Company size | 1,000+ / 200–999 / 50–199 / 1–49 employees | 15 / 12 / 8 / 3 | 15 |
| Fit (40) | Target industry | `SaaS`, `FinTech`, `Manufacturing`, `Healthcare`, or `Retail` | 10 | 10 |
| Fit (40) | Role seniority | Decision-maker (`vp`, `director`, `founder`, `head`, `chief`, `ceo`, `cto`, `cmo`) / `manager` | 15 / 8 | 15 |
| Intent (60) | Pricing page views | 10 points per view | 0–30 | 30 |
| Intent (60) | Website visits | 1 point per visit | 0–15 | 15 |
| Intent (60) | Recency | Active within 7 days / 8–30 days / > 30 days | 15 / 7 / 0 | 15 |

| Tier | Total Score | Next Action |
| --- | --- | --- |
| Hot | 75–100 | `Call today` |
| Warm | 45–74 | `Send industry example` |
| Cold | 0–44 | `Add to nurture list` |

## How Follow-Ups Work

1. **First draft (`generate`)**: Hot inquiries ingested without `draft_now=true` enqueue a `draft_first` job in the `jobs` table within the same database transaction as the lead, and the worker thread drafts them in the background. Inquiries submitted with `draft_now=true` or manual **Generate draft** draft immediately via the Gemini API (`GEMINI_API_KEY`, model `GEMINI_MODEL`, default `gemini-3.5-flash-lite`) via [app/followup.py](app/followup.py).
2. **Template fallback, quota cap, and job retries**: If `GEMINI_API_KEY` is unset, the user's `DAILY_AI_DRAFT_LIMIT` is reached, or Gemini returns an error/rate limit, CloseLine falls back to a deterministic built-in template immediately (not retried by the queue) and records a safe error summary without logging keys or payloads. Job retries with exponential backoff cover exceptions raised during job execution (such as transient database errors or a concurrent draft already in progress for that lead).
3. **Source label and safety check**: Every saved draft stores `ai` or `template` and displays it above the editor. Before and during editing, `check_draft_safety` flags invented prices, percentages, or claims that the lead replied or opened an email.
4. **Human approval, email sending, and reminders**: Editing and clicking **Approve and send (`simulated` / `test` / `live`)** never runs automatically — sending happens only after a person clicks Approve. Before sending, CloseLine checks `consent_status` (`opted_out` is always blocked; `live` mode requires `opted_in`, while `test` mode keeps allowing `unknown` and `opted_in` for allowlisted addresses), the owner's suppression list, mode-specific config/allowlist rules, and the per-user daily send cap. It sets `From` to the verified sender, sets `Reply-To` to the logged-in user's email, records the send in `email_sends` (shown in the lead panel's **Email history**), and appends the configured sender name, physical address, and a signed expiring `/unsubscribe` link. On success, stage `New` transitions to `Contacted` and a `process_reminder` job is scheduled due 3 days later (unless `Qualified`, `Closed`, or `opted_out`). Moving to `Qualified`, `Closed`, or `opted_out`, unsubscribing, bouncing, or sending the second follow-up cancels pending reminder jobs.
5. **Second follow-up (`generate_second`)**: Once due (or triggered immediately with **Demo: make due now**), the user can generate, edit, and approve a second email under the same mode, consent, suppression, and cap checks.

## Architecture

```mermaid
flowchart TD
    Browser["Browser UI (frontend/dist: / landing, /app dashboard)"] -->|"Session cookie /api/*"| API["FastAPI App (app/main.py)"]
    Webhook["External Client (X-API-Key)"] -->|"POST /api/leads/ingest"| API
    API --> Auth["Security & Rate Limiter (app/security.py)"]
    API --> Scoring["Rule-Based Scoring (app/scoring.py)"]
    API --> Followup["Drafting & Safety Checks (app/followup.py)"]
    Followup -->|"HTTPS when GEMINI_API_KEY set"| Gemini["Google Gemini API"]
    API --> Email["EmailProvider & Brevo (app/email_provider.py)"]
    Email -->|"HTTPS in test/live mode"| Brevo["Brevo SMTP HTTP API"]
    Brevo -->|"Signed delivery/bounce webhook"| API
    API --> DB["SQLAlchemy ORM (app/db.py)"]
    Worker["Job worker thread (app/jobs.py)"] -->|"Polls jobs table"| DB
    Worker -->|"draft_first"| Followup
    DB -->|"Default local"| SQLite["SQLite (closeline.db)"]
    DB -->|"When DATABASE_URL set"| Postgres["PostgreSQL (psycopg)"]
```

| Layer | Technology |
| --- | --- |
| Backend API | FastAPI, Pydantic, Uvicorn |
| Auth & Rate Limiting | `bcrypt`, `itsdangerous`, in-memory sliding-window `RateLimiter` |
| Background Jobs | SQL `jobs` table + in-process `threading` worker (polling, no Redis/broker) |
| Database & ORM | SQLAlchemy 2, SQLite (default), PostgreSQL (`psycopg[binary]`) |
| LLM Integration | Google Gemini REST API via `httpx` |
| Email Delivery | Generic `EmailProvider` ABC + Brevo HTTP API via `httpx` (`EMAIL_MODE=simulated|test|live`) |
| Frontend | Vite + React 18 + Tailwind CSS (`frontend/`, multi-page build to `frontend/dist/landing.html` at `/` and `frontend/dist/index.html` at `/app`) with self-hosted Space Grotesk & Inter fonts and lazy-loaded React Bits components (`SideRays`, `FoldText`, `GlassSurface`, plus `Magnet`, `MagicBento`, `ScrollExpand`) |
| Testing & Deployment | `pytest`, `TestClient`, `Dockerfile`, `render.yaml` |

## Quick Start

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set SIGNUP_CODE and SECRET_KEY (add GEMINI_API_KEY optionally)
uvicorn app.main:app --reload --env-file .env
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set SIGNUP_CODE and SECRET_KEY (add GEMINI_API_KEY optionally)
uvicorn app.main:app --reload --env-file .env
```

Open `http://localhost:8000/` for the landing page and `http://localhost:8000/app` for the dashboard. For Render deployment with PostgreSQL, see [Dockerfile](Dockerfile) and [render.yaml](render.yaml) (which builds `frontend/dist` in a Node stage, uses `/health` for health checks, and normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://`).

### Frontend Build & Dev Workflow

```powershell
cd frontend
npm ci
npm run build   # outputs frontend/dist served by FastAPI at /app
```

For hot-reloading frontend development while the FastAPI backend runs on port `8000`:

```powershell
cd frontend
npm run dev     # Vite dev server on http://localhost:5173 (proxies /api, /unsubscribe, /health to :8000)
```

If `frontend/dist/landing.html` or `frontend/dist/index.html` is not present locally, `GET /` falls back to `static/landing.html` and `GET /app` falls back to `static/index.html`.

### Environment Variables (`.env.example`)

| Variable | Default / Example | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | empty | Optional Gemini API key; when unset, CloseLine uses built-in templates |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID used for AI follow-up drafts |
| `DATABASE_URL` | `sqlite:///closeline.db` | Database connection URL; defaults to SQLite when unset, supports PostgreSQL |
| `SIGNUP_CODE` | empty | Required invite code for `POST /api/auth/signup` (signup returns `503` if unset) |
| `SECRET_KEY` | empty | Signing secret for session cookies (`SESSION_SECRET` is also accepted; ephemeral fallback if unset) |
| `ENV` | `development` | Set to `production` to enable `Secure` session cookies and HSTS headers |
| `DAILY_AI_DRAFT_LIMIT` | `20` | Maximum AI-generated drafts per user per UTC day before falling back to templates |
| `EMAIL_MODE` | `simulated` | Email delivery mode: `simulated`, `test`, or `live` |
| `BREVO_API_KEY` | empty | Brevo API key used in `test` and `live` modes (real sending requires a verified sender in Brevo) |
| `EMAIL_SENDER_EMAIL` | empty | Verified sender email address required in `test` and `live` modes |
| `EMAIL_SENDER_NAME` | empty | Sender display name included in footer; required in `live` mode |
| `EMAIL_PHYSICAL_ADDRESS` | empty | Physical postal address included in footer; required in `live` mode |
| `EMAIL_TEST_ALLOWLIST` | empty | Comma/space-separated recipient allowlist required in `test` mode |
| `EMAIL_WEBHOOK_SECRET` | empty | HMAC-SHA256 secret for `POST /api/webhooks/email/brevo`; required in `live` mode |
| `DAILY_EMAIL_SEND_LIMIT` | `50` | Maximum approved sends per user per UTC day |
| `PUBLIC_BASE_URL` | empty | Base URL used to build `/unsubscribe?token=...` links (falls back to request base URL) |
| `UNSUBSCRIBE_TOKEN_MAX_AGE_SECONDS` | `2592000` (30 days) | Expiry window in seconds for signed unsubscribe tokens |
| `JOB_WORKER_ENABLED` | `1` | Set to `0`/`false` to disable the in-process background job worker thread |
| `JOB_POLL_SECONDS` | `1` | Polling interval in seconds for the job worker when idle |
| `JOB_MAX_ATTEMPTS` | `5` | Maximum attempts before a failing job is marked `failed` (capped at `20`) |
| `JOB_RETRY_BASE_SECONDS` | `5` | Base delay in seconds for exponential retry backoff |
| `JOB_RETRY_MAX_SECONDS` | `300` | Maximum delay cap in seconds between job retries |
| `JOB_STALE_SECONDS` | `300` | Seconds before a stale `running` job lock is re-queued |

## Running Tests

Build the frontend first if you want the Vite bundle serving test to run (otherwise that test skips itself when `frontend/dist/index.html` is absent):

```bash
cd frontend
npm ci
npm run build
cd ..
python -m pytest -v
```

Runs [tests/test_closeline.py](tests/test_closeline.py) against an isolated temporary SQLite database with `GEMINI_API_KEY` disabled or mocked `httpx` responses (no real AI calls or real emails), including queue retry/backoff, restart recovery, reminder jobs, outcomes/calibration, consent blocking, suppression, unsubscribe token validation, allowlist, daily send cap, webhook signature verification, and Vite build serving tests.

## API Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Runs `SELECT 1` and returns database dialect status |
| `GET` | `/` | Public | Serves `frontend/dist/landing.html` (falls back to [static/landing.html](static/landing.html)) |
| `GET` | `/app` | Public | Serves `frontend/dist/index.html` (falls back to [static/index.html](static/index.html)) |
| `POST` | `/api/auth/signup` | Public (`SIGNUP_CODE`) | Creates user, seeds 25 demo leads, sets cookie, returns `api_key` once |
| `POST` | `/api/auth/login` | Public | Verifies password and sets signed `HttpOnly` session cookie |
| `POST` | `/api/auth/logout` | Public | Clears the session cookie |
| `GET` | `/api/auth/me` | Session cookie | Returns current user info and daily AI draft usage |
| `POST` | `/api/auth/api-key/rotate` | Session cookie | Rotates the user's webhook API key and returns the new key once |
| `GET` | `/api/leads` | Session cookie | Lists the logged-in user's leads sorted by score descending |
| `GET` | `/api/leads/export` | Session cookie | Exports only the logged-in user's leads as CSV with `score`, `tier`, `stage`, and `outcome` |
| `GET` | `/api/analytics` | Session cookie | Computes tier, stage, source, overdue, and median approval metrics |
| `GET` | `/api/analytics/outcomes` | Session cookie | Computes owner-scoped win/loss conversion rates by tier, source, and scoring reason plus an advisory calibration report (requires ≥ 50 non-synthetic closed leads) |
| `POST` | `/api/leads/ingest` | `X-API-Key` | Webhook endpoint mapping native, HubSpot-style, and Salesforce-style lead payloads, validating them, and deduplicating by email |
| `POST` | `/api/leads/try-live` | Session cookie | Ingests a lead from the **Try it live** form and drafts immediately |
| `POST` | `/api/leads/sample` | Session cookie | Generates and stores one synthetic sample lead |
| `POST` | `/api/leads/upload-csv` | Session cookie | Imports and deduplicates leads from a CSV (max 1 MB, 500 rows) |
| `POST` | `/api/leads/{lead_id}/generate-followup` | Session cookie | Generates or regenerates the first email draft |
| `POST` | `/api/leads/{lead_id}/send-followup` | Session cookie | Approves and sends the first follow-up per `EMAIL_MODE` (checks consent, suppression, allowlist, live config, daily cap) |
| `PATCH` | `/api/leads/{lead_id}/stage` | Session cookie | Updates lead stage (`New`, `Contacted`, `Qualified`, `Closed`); requires `outcome` (`won`/`lost`) and `outcome_reason` when moving to `Closed` |
| `PATCH` | `/api/leads/{lead_id}/consent` | Session cookie | Updates lead `consent_status` (`unknown`, `opted_in`, `opted_out`); `opted_out` stops reminders and blocks sending |
| `GET` | `/api/suppressions` | Session cookie | Lists email addresses on the logged-in user's suppression list |
| `GET` | `/api/leads/{lead_id}/emails` | Session cookie | Lists owner-scoped `email_sends` history (`created_at`, `subject`, `status`, `mode`) for one lead |
| `POST` | `/api/leads/{lead_id}/generate-second-followup` | Session cookie | Generates or regenerates the second follow-up email draft |
| `POST` | `/api/leads/{lead_id}/send-second-followup` | Session cookie | Approves and sends the second follow-up per `EMAIL_MODE` and clears the reminder |
| `GET` / `POST` | `/unsubscribe` | Public (signed token) | Expiring signed unsubscribe confirmation page that suppresses the address and marks matching leads `opted_out` |
| `POST` | `/api/webhooks/email/brevo` | HMAC-SHA256 signature | Disabled (`503`) unless `EMAIL_WEBHOOK_SECRET` is set; records `delivered` and bounce/spam/unsubscribe events and suppresses bounces/unsubscribes (signing untested against live Brevo deliveries) |
| `POST` | `/api/leads/{lead_id}/make-due-now` | Session cookie | Demo helper that sets a scheduled follow-up reminder as due immediately |
| `GET` | `/api/jobs` | Session cookie | Lists the logged-in user's background jobs (filterable by `status` and `lead_id`) |
| `GET` | `/api/jobs/{job_id}` | Session cookie | Returns status and retry metadata for one job owned by the logged-in user |
| `POST` | `/api/demo/reset` | Session cookie | Deletes only the current user's leads and re-seeds 25 synthetic leads |

## What Is Simulated and Limitations

- **Email sending modes, webhook signing caveat, and compliance caveat**: Default `EMAIL_MODE=simulated` records approvals in the database only; no email leaves the system. Real sending (`test` or `live`) uses Brevo's HTTP API and **requires a verified sender in Brevo** (plus `EMAIL_TEST_ALLOWLIST` in `test` mode, and `EMAIL_SENDER_NAME`, `EMAIL_PHYSICAL_ADDRESS`, `EMAIL_WEBHOOK_SECRET`, and `consent_status=opted_in` in `live` mode). The delivery/bounce webhook endpoint (`POST /api/webhooks/email/brevo`) is disabled (`503`) unless `EMAIL_WEBHOOK_SECRET` is set, and **Brevo webhook signing is untested against live Brevo deliveries** — HMAC-SHA256 verification against `X-CloseLine-Signature` / `X-Brevo-Signature` has only been tested with synthetic signed requests in unit tests. Although CloseLine includes consent tracking, unsubscribe links, physical address footers, and suppression lists, **CloseLine is not described or certified as legally compliant** with CAN-SPAM, GDPR, DPDP, or any other messaging regulation — you are responsible for verifying lawful basis, sender authentication (SPF/DKIM/DMARC), and regulatory requirements before sending real emails.
- **Simulated behaviour signals**: **Try it live** fields (`website_visits`, `pricing_page_views`, `last_active_days`) are entered manually rather than collected from live web analytics.
- **Synthetic seed data**: Each new account and **Reset demo data** action seeds 25 synthetic leads with randomized attributes and capture times in the last 48 hours.
- **Assumed scoring weights (not trained)**: Fit and Intent point weights and tier thresholds (`75` and `45`) are hardcoded assumptions, not trained on historical close data. The **Outcomes** calibration report is strictly advisory, requires at least 50 closed non-synthetic leads before suggesting adjustments, warns that small samples are unreliable, excludes seeded demo/sample leads, and never changes weights automatically.
- **AI drafts require human review**: Regex checks in `check_draft_safety` catch common pricing, percentage, and reply/open patterns, but are not exhaustive and cannot guarantee factual accuracy.
- **No OAuth CRM sync**: CloseLine maps incoming HubSpot-style and Salesforce-style webhook payloads at `POST /api/leads/ingest` and exports per-user CSVs via `GET /api/leads/export`, but it does not implement OAuth sync. **Live CRM sync needs a registered app for each CRM** (for example, a HubSpot app and a Salesforce Connected App) with OAuth credentials and permissions.
- **Single-process worker, limits, and frontend fallbacks**: The job worker runs as one daemon thread per app process polling every `JOB_POLL_SECONDS`; claiming uses a conditional `UPDATE` and stale `running` locks expire after `JOB_STALE_SECONDS`, while startup recovery assumes a single app process (it re-queues all `running` jobs at startup) with at-least-once execution (handlers are idempotent) and `last_error` stores only exception class names or safe internal messages (never raw exception text). In-memory sliding-window rate limits also assume a single process. Both `/` and `/app` are bundled with Vite using self-hosted Latin font subsets (no runtime CDN scripts in built mode); `static/landing.html` and `static/index.html` remain only as unbuilt fallbacks. WebGL2 `SideRays`, `FoldText`, `Magnet`, `ScrollExpand`, and refractive `GlassSurface` automatically fall back to static CSS/frosted glass on phones, low-power devices, or when `prefers-reduced-motion: reduce` is enabled.

## Roadmap

- Company-level workspaces with shared team queues and role-based permissions.
- Additional email providers beyond Brevo and custom sender domain verification tooling.
- Registered HubSpot/Salesforce OAuth apps for live bidirectional CRM sync.
- Human-reviewed scoring weight profiles and A/B validation once sufficient real outcome data accumulates.

## Author

Het Chaudhari, Adani University, Ahmedabad. Built for the SVC AIML Buildathon 2026.
