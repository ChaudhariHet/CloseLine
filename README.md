# CloseLine

Lead management, transparent rule-based lead scoring, automated follow-up drafting with human review, and real-time SQLite analytics — built with FastAPI, SQLite, and no-build React via CDN.

## Setup & Run

```bash
pip install -r requirements.txt
cp .env.example .env
# Optional: add GEMINI_API_KEY in .env (without a key, CloseLine uses built-in templates)
uvicorn app.main:app --reload --env-file .env
```

- Landing page: `http://localhost:8000/`
- Dashboard: `http://localhost:8000/app`

### Run Automated Tests (No Real AI Calls)

```bash
python -m pytest -v
```

Tests run against an isolated temporary SQLite database with `GEMINI_API_KEY` disabled / mocked `httpx` responses, covering scoring, score-gap calculation, ingest, email deduplication, CSV import, draft safety flags, stage updates, 3-day follow-up reminders, analytics, and demo reset.

## Architecture

```text
+---------------------------------------------------------------+
|  Browser (No-build CDN React 18 + htm + Tailwind CSS)         |
|  - /     static/landing.html  (Landing + Example Hot lead)    |
|  - /app  static/index.html    (Queue, Follow-ups due,         |
|                                All leads, Analytics,          |
|                                Try it live, Lead panel)       |
+-------------------------------+-------------------------------+
                                | HTTP / JSON (/api/*)
                                v
+---------------------------------------------------------------+
|  FastAPI Backend (app/main.py)                                |
|  - Ingest, CSV upload, email deduplication, stage updates     |
|  - Background auto-draft for Hot leads (guarded against       |
|    duplicate concurrent calls)                                |
|  - 3-day follow-up reminders, Demo: make due now, Demo reset  |
|  - Real SQLite analytics (/api/analytics)                     |
+---------------+-------------------------------+---------------+
                |                               |
                v                               v
+-------------------------------+  +----------------------------+
|  app/scoring.py               |  |  app/followup.py           |
|  - Fit (0-40) + Intent (0-60) |  |  - Gemini API drafting     |
|  - Hot (75+), Warm (45-74),   |  |    with template fallback  |
|    Cold (<45)                 |  |  - Rate-limit / error logs |
|  - Next action & score gap    |  |    (API key redacted)      |
|    ("What would raise score") |  |  - Draft safety checks     |
+---------------+---------------+  +----------------------------+
                |                               |
                +---------------+---------------+
                                v
+---------------------------------------------------------------+
|  SQLite Database via SQLAlchemy (app/db.py -> closeline.db)   |
|  - leads table: profile, scores, stage, first & second        |
|    drafts, draft source, reminder due dates, activity log     |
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

- **Email sending**: Clicking **Approve and send (simulated)** or **Approve and send 2nd email (simulated)** records approval, timestamps, and stage/reminder transitions in SQLite — no real email is sent.
- **Seed lead data**: On first startup (or via **Reset demo data**), CloseLine seeds 25 synthetic leads with varied capture times across the last 48 hours.
- **Try it live behaviour fields**: Website visits, pricing page views, and days since active are manually entered simulated signals so you can test scoring live.
- **Demo: make due now**: Moves a scheduled 3-day follow-up reminder to due immediately so the second-email flow can be demonstrated without waiting 3 days.

## Limitations

- **Local single-user demo**: No authentication, authorization, or multi-tenant isolation.
- **Database**: Uses a single local SQLite file (`closeline.db`) and an in-process lock to guard concurrent Hot-lead drafting (suited for single-process runs).
- **Draft safety checks**: Regex heuristics flag monetary figures, percentages, and replied/opened claims for human review, but cannot catch every possible hallucination; human approval before sending is still required.
- **CDN dependencies**: The frontend loads React, htm, and Tailwind CSS from public CDNs and requires internet access in the browser.
- **AI quota / fallback**: When `GEMINI_API_KEY` is unset or Gemini returns a rate-limit/API error, CloseLine falls back to deterministic templates and labels each draft's source (`ai` or `template`).
