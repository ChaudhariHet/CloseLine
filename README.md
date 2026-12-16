# CloseLine

Know who to contact first, and what to say.

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-121212)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-121212)
![SQLite](https://img.shields.io/badge/Database-SQLite-121212)

## The Problem and What CloseLine Does

Sales and founder-led teams often receive new inbound inquiries from web forms, demos, and CSV exports in a flat chronological list. High-fit, high-intent buyers wait behind lower-priority contacts, and drafting relevant first replies slows down follow-up.

CloseLine scores every incoming lead on a transparent 0–100 rule-based scale (Fit out of 40 and Intent out of 60), sorts unsent leads into a **Contact now** queue with Hot leads and longest-waiting leads first, drafts first and second follow-up emails via Gemini with a template fallback, checks drafts for risky claims, and requires human approval before recording a simulated send.

## Screenshots

![CloseLine landing page in dark mode](docs/screenshots/landing-dark.png)
*Landing page in dark mode showing the floating pill navigation, hero headline, and an Example Hot lead card with Fit (37/40), Intent (57/60), scoring reasons, and a simulated-approval draft.*

![CloseLine landing page in light mode](docs/screenshots/landing-light.png)
*Landing page in light mode switched via the persistent theme toggle.*

![CloseLine Contact now queue in dark mode](docs/screenshots/queue.png)
*Contact now queue showing 25 unsent leads ordered Hot-first then longest waiting, with 15 leads waiting over 24 hours highlighted in red, top scoring reasons, next actions, stage/tier filters, and Review draft controls.*

![CloseLine lead review panel with AI-labelled draft](docs/screenshots/lead-panel.png)
*Lead panel for a Warm lead (72/100) showing Firmographic fit (22/40), Behavioural intent (50/60), What would raise this score (+3 pts to reach Hot), stage selector, and an AI-generated draft labelled Source: ai.*

![CloseLine Try it live scoring and AI draft result](docs/screenshots/try-it-live.png)
*Try it live result card showing immediate scoring (94/100 Hot, Call today), Fit/Intent breakdowns, and an AI-generated follow-up draft labelled Source: ai.*

![CloseLine Follow-ups due view with second follow-up draft](docs/screenshots/followups-due.png)
*Follow-ups due queue displaying a due second follow-up referencing the first simulated send, an AI-generated draft labelled Source: ai, stage selector, and Approve and send 2nd email (simulated).*

![CloseLine Analytics view in dark mode](docs/screenshots/analytics.png)
*Analytics view calculated from SQLite records, showing 26 total leads, 25 unsent, 14 waiting > 24h, 1 follow-up due, 1 approved (simulated), 1d 17h median capture-to-approved time, and breakdowns by tier, stage, and source.*

## Features

- **Contact now queue**: Lists unsent leads sorted by tier (`Hot`, `Warm`, `Cold`) and then longest waiting (`created_at` ascending), highlighting unsent leads waiting over 24 hours.
- **Fit and Intent breakdown**: Displays Firmographic Fit (out of 40) and Behavioural Intent (out of 60) as separate progress bars with point-by-point scoring reasons, plus **What would raise this score** guidance for Warm and Cold leads.
- **Rule-based next actions**: Assigns `Call today` (Hot), `Send industry example` (Warm), or `Add to nurture list` (Cold).
- **Follow-up drafting and safety checks**: Generates first replies and 3-day second follow-ups via Google Gemini with automatic template fallback, labels each draft's source (`ai` or `template`), and flags monetary figures, percentages, or replied/opened claims for human review.
- **3-day follow-up reminders**: Schedules a second follow-up 3 days after a simulated first send, lists due items in **Follow-ups due**, stops reminders automatically on `Qualified` or `Closed`, and provides a **Demo: make due now** trigger.
- **Lead stages and activity timeline**: Tracks `New`, `Contacted`, `Qualified`, and `Closed` stages (editable in the lead panel and filterable in lists) alongside a persisted per-lead activity timeline.
- **Real database analytics**: Calculates counts by tier, stage, and source, waiting > 24h count, due reminders, and median capture-to-first-approved duration directly from SQLite.
- **Ingestion, deduplication, and demo tools**: Supports JSON ingestion (`/api/leads/ingest`), CSV upload, email deduplication (merging repeat inquiries), synthetic sample generation, a **Try it live** form, **Reset demo data** with confirmation, and dark/light themes.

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

1. **First reply (`generate`)**: Hot leads ingested asynchronously (or leads submitted with `draft_now=true` or manual **Generate draft**) call the Google Gemini REST API (`GEMINI_API_KEY`, model `GEMINI_MODEL`, default `gemini-3.5-flash-lite`) via [app/followup.py](app/followup.py).
2. **Template fallback**: When `GEMINI_API_KEY` is unset or Gemini fails/rate-limits, CloseLine falls back to a deterministic template and returns a friendly notice while logging the HTTP status and redacted error summary.
3. **Source label and safety check**: Saved drafts store `ai` or `template` and display it above the editor. Before and during editing, `check_draft_safety` flags monetary figures, percentages, or claims that the lead replied or opened an email.
4. **Human approval (simulated)**: Editing and clicking **Approve and send (simulated)** marks the first email as `sent`, moves stage `New` to `Contacted`, and schedules a second follow-up due 3 days later (unless the lead is `Qualified` or `Closed`).
5. **Second follow-up (`generate_second`)**: Once due (or triggered immediately via **Demo: make due now**), the user can generate, edit, and approve (simulated) a second email that refers to the first note without claiming the lead replied or opened it.

## Architecture

```mermaid
flowchart TD
    Browser["Browser UI (static/landing.html, static/index.html)"] -->|"HTTP and JSON"| API["FastAPI App (app/main.py)"]
    API --> Scoring["Rule-Based Scoring (app/scoring.py)"]
    API --> Followup["Drafting and Safety Checks (app/followup.py)"]
    Followup -->|"HTTPS when GEMINI_API_KEY set"| Gemini["Google Gemini API"]
    API --> DB["SQLAlchemy ORM (app/db.py)"]
    DB --> SQLite["SQLite (closeline.db)"]
```

| Layer | Technology |
| --- | --- |
| Backend API | FastAPI, Pydantic, Uvicorn |
| Database & ORM | SQLAlchemy, SQLite |
| LLM Integration | Google Gemini REST API via `httpx` |
| Frontend | No-build React 18, `htm`, Tailwind CSS via CDN ([static/landing.html](static/landing.html), [static/index.html](static/index.html)) |
| Testing | `pytest`, FastAPI `TestClient` |

## Quick Start

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Optional: add GEMINI_API_KEY in .env (without a key, CloseLine uses built-in templates)
uvicorn app.main:app --reload --env-file .env
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Optional: add GEMINI_API_KEY in .env (without a key, CloseLine uses built-in templates)
uvicorn app.main:app --reload --env-file .env
```

Open `http://localhost:8000/` for the landing page and `http://localhost:8000/app` for the dashboard.

### Environment Variables (`.env.example`)

| Variable | Default / Example | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | empty | Optional Gemini API key; when unset, CloseLine uses built-in templates |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID used for AI follow-up drafts |
| `DATABASE_URL` | `sqlite:///closeline.db` | SQLAlchemy database connection URL |

## Running Tests

```bash
python -m pytest -v
```

Runs [tests/test_closeline.py](tests/test_closeline.py) against an isolated temporary SQLite database with `GEMINI_API_KEY` disabled or mocked `httpx` responses (no real AI calls).

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Serves [static/landing.html](static/landing.html) |
| `GET` | `/app` | Serves [static/index.html](static/index.html) |
| `GET` | `/api/leads` | Lists all leads sorted by score descending |
| `GET` | `/api/analytics` | Returns tier, stage, source, overdue, and median approval metrics |
| `POST` | `/api/leads/ingest` | Ingests, scores, and deduplicates a lead by email |
| `POST` | `/api/leads/sample` | Generates and stores one synthetic sample lead |
| `POST` | `/api/leads/upload-csv` | Imports and deduplicates leads from an uploaded CSV file |
| `POST` | `/api/leads/{lead_id}/generate-followup` | Generates or regenerates the first email draft |
| `POST` | `/api/leads/{lead_id}/send-followup` | Records a simulated first send, sets stage/3-day reminder |
| `PATCH` | `/api/leads/{lead_id}/stage` | Updates lead stage (`New`, `Contacted`, `Qualified`, `Closed`) |
| `POST` | `/api/leads/{lead_id}/generate-second-followup` | Generates or regenerates the second follow-up email draft |
| `POST` | `/api/leads/{lead_id}/send-second-followup` | Records a simulated second send and clears the reminder |
| `POST` | `/api/leads/{lead_id}/make-due-now` | Demo helper that sets a scheduled follow-up reminder as due immediately |
| `POST` | `/api/demo/reset` | Clears leads and re-seeds 25 synthetic demo leads |

## What Is Simulated and Limitations

- **Simulated email sending**: Approving a first or second draft records status, timestamps, and timeline events in SQLite; no real email leaves the system.
- **Simulated behaviour signals**: **Try it live** fields (`website_visits`, `pricing_page_views`, `last_active_days`) are entered manually rather than tracked from live site traffic.
- **Synthetic seed data**: On empty startup or **Reset demo data**, CloseLine seeds 25 synthetic leads with capture times across the last 48 hours.
- **Assumed scoring weights**: Fit and Intent weights and tier thresholds (`75` and `45`) are hardcoded rules, not calibrated from historical outcomes.
- **AI drafts require human review**: Regex checks in `check_draft_safety` flag common pricing, percentage, and reply/open claims, but are not exhaustive.
- **Local single-user demo**: No authentication or multi-tenant isolation, single local SQLite file (`closeline.db`), and CDN frontend assets require internet access in the browser.

## Roadmap

- Login and company-level data isolation for multi-team deployments.
- Real email delivery with bounce and unsubscribe handling.
- CRM integrations to sync leads, stages, and approved activity logs.
- Scoring weights calibrated from real conversion and closed-won outcomes.

## Author

Het Chaudhari, Adani University, Ahmedabad. Built for the SVC AIML Buildathon 2026.
