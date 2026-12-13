import csv, io, random, statistics, threading, uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import FastAPI, BackgroundTasks, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from .db import Base, engine, Session, Lead, _iso
from .scoring import score_lead, next_action
from .followup import generate, generate_second

class LeadIn(BaseModel):
    full_name: str = Field(min_length=1, pattern=r"\S")
    email: str = Field(pattern=r"^\S+@\S+\.\S+$")
    company_name: str
    company_size: int = Field(ge=1)
    industry: str
    job_title: str
    lead_source: str = "web"
    website_visits: int = Field(0, ge=0)
    pricing_page_views: int = Field(0, ge=0)
    last_active_days: int = Field(0, ge=0)

class Draft(BaseModel):
    subject: str
    body: str

class StageUpdate(BaseModel):
    stage: Literal["New", "Contacted", "Qualified", "Closed"]

app = FastAPI(title="CloseLine")

_draft_lock = threading.Lock()
_drafting_ids = set()

def sample(suffix=None):
    first = random.choice("Aarav Diya Kabir Meera Rohan Isha Vivaan Anaya".split())
    last = random.choice("Shah Patel Iyer Mehta Rao Khan".split())
    n = f"{first} {last}"
    c = random.choice("Northwind Bluepeak Vertex Lumen Orchid Cobalt".split()) + " " + random.choice(["Labs", "Systems", "Group"])
    tag = suffix if suffix is not None else uuid.uuid4().hex[:6]
    return LeadIn(
        full_name=n,
        email=f"{first.lower()}.{last.lower()}.{tag}@example.com",
        company_name=c,
        company_size=random.choice([20, 80, 350, 1500]),
        industry=random.choice(["SaaS", "FinTech", "Manufacturing", "Healthcare", "Retail", "Education"]),
        job_title=random.choice(["VP Sales", "Founder", "Marketing Manager", "Analyst", "Head of Growth"]),
        lead_source=random.choice(["web", "inbound", "referral", "demo"]),
        website_visits=random.randint(0, 20),
        pricing_page_views=random.randint(0, 4),
        last_active_days=random.randint(0, 45),
    )

def add_activity(lead, event, detail, at=None):
    ts = _iso(at or datetime.now(timezone.utc))
    items = list(lead.activities or [])
    items.append({"event": event, "detail": detail, "at": ts})
    lead.activities = items

def apply_draft(lead):
    d = generate(lead.dict())
    lead.generated_email_subject = d["subject_line"]
    lead.generated_email_body = d["email_body"]
    lead.draft_source = d["source"]
    lead.status = "drafted"
    add_activity(lead, "Drafted", f"First draft prepared ({d['source']})")
    return d.get("notice")

def draft_task(lead_id):
    with _draft_lock:
        if lead_id in _drafting_ids:
            return
        _drafting_ids.add(lead_id)
    try:
        with Session() as s:
            lead = s.get(Lead, lead_id)
            if lead and lead.status == "new" and not lead.generated_email_body:
                apply_draft(lead)
                s.commit()
    finally:
        with _draft_lock:
            _drafting_ids.discard(lead_id)

def save(item, tasks=None, created_at=None, draft_now=False):
    data = item.model_dump()
    data["email"] = data["email"].strip().lower()
    data["full_name"] = data["full_name"].strip()
    data["company_name"] = data["company_name"].strip()
    score, tier, reasons = score_lead(data)
    notice = None
    is_duplicate = False
    with Session() as s:
        existing = s.query(Lead).filter(func.lower(Lead.email) == data["email"]).first()
        if existing:
            is_duplicate = True
            for k, v in data.items():
                setattr(existing, k, v)
            existing.score = score
            existing.tier = tier
            existing.score_reasons = reasons
            lead = existing
            add_activity(lead, "Captured", f"Repeat inquiry merged ({data.get('lead_source') or 'web'})")
            add_activity(lead, "Scored", f"{score}/100 ({tier}) · {next_action(tier)}")
        else:
            ts = created_at or datetime.now(timezone.utc)
            lead = Lead(
                **data,
                score=score,
                tier=tier,
                score_reasons=reasons,
                created_at=ts,
                activities=[
                    {"event": "Captured", "detail": f"Lead captured via {data.get('lead_source') or 'web'}", "at": _iso(ts)},
                    {"event": "Scored", "detail": f"{score}/100 ({tier}) · {next_action(tier)}", "at": _iso(ts)},
                ],
            )
            s.add(lead)
        s.flush()
        if draft_now and not lead.generated_email_body:
            with _draft_lock:
                _drafting_ids.add(lead.id)
            try:
                notice = apply_draft(lead)
            finally:
                with _draft_lock:
                    _drafting_ids.discard(lead.id)
        s.commit()
        out = lead.dict()
    if tasks and not draft_now and tier == "Hot" and out["status"] == "new" and not out["generated_email_body"]:
        tasks.add_task(draft_task, out["id"])
    out["duplicate"] = is_duplicate
    if notice:
        out["draft_notice"] = notice
    return out

def find(s, lead_id):
    lead = s.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead

MIGRATIONS = {
    "draft_source": "VARCHAR",
    "stage": "VARCHAR DEFAULT 'New'",
    "first_sent_at": "DATETIME",
    "followup_due_at": "DATETIME",
    "second_email_subject": "TEXT",
    "second_email_body": "TEXT",
    "second_draft_source": "VARCHAR",
    "second_sent_at": "DATETIME",
    "activities": "JSON",
}

Base.metadata.create_all(engine)
with engine.begin() as conn:
    cols = {row[1] for row in conn.execute(text("PRAGMA table_info(leads)"))}
    for col, col_type in MIGRATIONS.items():
        if col not in cols:
            conn.execute(text(f"ALTER TABLE leads ADD COLUMN {col} {col_type}"))
    conn.execute(text("UPDATE leads SET stage = 'New' WHERE stage IS NULL"))
def seed_demo_leads():
    random.seed(7)
    now = datetime.now(timezone.utc)
    for i in range(1, 26):
        lead_item = sample(suffix=i)
        created_at = now - timedelta(seconds=random.randint(60, 48 * 3600 - 60))
        save(lead_item, created_at=created_at)
    random.seed()

with Session() as s:
    empty = not s.query(Lead).first()
if empty:
    seed_demo_leads()

@app.get("/")
def landing():
    return FileResponse("static/landing.html")

@app.get("/app")
def dashboard():
    return FileResponse("static/index.html")

@app.get("/api/leads")
def leads():
    with Session() as s:
        return [l.dict() for l in s.query(Lead).order_by(Lead.score.desc())]

@app.get("/api/analytics")
def analytics():
    now = datetime.now(timezone.utc)
    with Session() as s:
        rows = s.query(Lead).all()
    total = len(rows)
    by_tier = {"Hot": 0, "Warm": 0, "Cold": 0}
    by_stage = {"New": 0, "Contacted": 0, "Qualified": 0, "Closed": 0}
    by_source = {}
    overdue_waiting_24h = 0
    followups_due = 0
    sent_count = 0
    durations_mins = []

    for l in rows:
        t = l.tier if l.tier in by_tier else "Cold"
        by_tier[t] += 1
        st = l.stage if l.stage in by_stage else "New"
        by_stage[st] += 1
        src = (l.lead_source or "web").strip() or "web"
        by_source[src] = by_source.get(src, 0) + 1

        created = l.created_at
        if created is not None and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if l.status == "sent":
            sent_count += 1
        elif created is not None and (now - created) > timedelta(hours=24):
            overdue_waiting_24h += 1

        due = l.followup_due_at
        if due is not None and due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        if due is not None and l.second_sent_at is None and st not in ("Qualified", "Closed") and due <= now:
            followups_due += 1

        if l.first_sent_at is not None and created is not None:
            sent_at = l.first_sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            durations_mins.append(max(0.0, (sent_at - created).total_seconds() / 60.0))

    sorted_sources = dict(sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0])))
    median_mins = round(statistics.median(durations_mins), 1) if durations_mins else None
    avg_score = round(sum(l.score for l in rows) / total) if total else 0
    return {
        "total_leads": total,
        "unsent_count": total - sent_count,
        "sent_count": sent_count,
        "average_score": avg_score,
        "overdue_waiting_24h": overdue_waiting_24h,
        "followups_due": followups_due,
        "median_capture_to_approved_minutes": median_mins,
        "approved_sample_size": len(durations_mins),
        "by_tier": by_tier,
        "by_stage": by_stage,
        "by_source": sorted_sources,
    }

@app.post("/api/leads/ingest")
def ingest(item: LeadIn, tasks: BackgroundTasks, draft_now: bool = False):
    return save(item, tasks, draft_now=draft_now)

@app.post("/api/leads/sample")
def add_sample(tasks: BackgroundTasks):
    return save(sample(), tasks)

@app.post("/api/leads/upload-csv")
def upload(file: UploadFile, tasks: BackgroundTasks):
    added, updated, skipped = 0, 0, []
    for n, row in enumerate(csv.DictReader(io.StringIO(file.file.read().decode("utf-8-sig", "replace"))), 2):
        try:
            clean = {k: v for k, v in row.items() if k and v}
            clean.setdefault("lead_source", "csv")
            item = LeadIn(**clean)
        except ValueError:
            skipped.append(n)
            continue
        res = save(item, tasks)
        if res.get("duplicate"):
            updated += 1
        else:
            added += 1
    return {"added": added, "updated": updated, "skipped_rows": skipped}

@app.post("/api/leads/{lead_id}/generate-followup")
def regenerate(lead_id: int):
    with _draft_lock:
        if lead_id in _drafting_ids:
            raise HTTPException(409, "A draft is already being generated for this lead.")
        _drafting_ids.add(lead_id)
    try:
        with Session() as s:
            lead = find(s, lead_id)
            notice = apply_draft(lead)
            s.commit()
            out = lead.dict()
            if notice:
                out["draft_notice"] = notice
            return out
    finally:
        with _draft_lock:
            _drafting_ids.discard(lead_id)

@app.post("/api/leads/{lead_id}/send-followup")
def send(lead_id: int, draft: Draft):
    """Simulated send: records approval, no email leaves the system."""
    with Session() as s:
        lead = find(s, lead_id)
        now = datetime.now(timezone.utc)
        lead.generated_email_subject = draft.subject
        lead.generated_email_body = draft.body
        lead.status = "sent"
        lead.first_sent_at = lead.first_sent_at or now
        add_activity(lead, "Approved (simulated)", "First follow-up approved and sent (simulated)", at=now)
        old_stage = lead.stage or "New"
        if old_stage == "New":
            lead.stage = "Contacted"
            add_activity(lead, "Stage changed", "New → Contacted", at=now)
        if (lead.stage or "New") not in ("Qualified", "Closed") and not lead.second_sent_at:
            due = now + timedelta(days=3)
            lead.followup_due_at = due
            add_activity(lead, "Follow-up scheduled", f"Second follow-up due {due.strftime('%Y-%m-%d')}", at=now)
        else:
            lead.followup_due_at = None
        s.commit()
        return lead.dict()

@app.patch("/api/leads/{lead_id}/stage")
def update_stage(lead_id: int, body: StageUpdate):
    with Session() as s:
        lead = find(s, lead_id)
        old_stage = lead.stage or "New"
        lead.stage = body.stage
        stopped = ""
        if body.stage in ("Qualified", "Closed"):
            if lead.followup_due_at is not None:
                stopped = " (reminders stopped)"
            lead.followup_due_at = None
        if old_stage != body.stage:
            add_activity(lead, "Stage changed", f"{old_stage} → {body.stage}{stopped}")
        s.commit()
        return lead.dict()

@app.post("/api/leads/{lead_id}/generate-second-followup")
def generate_second_draft(lead_id: int):
    with Session() as s:
        lead = find(s, lead_id)
        d = generate_second(lead.dict())
        lead.second_email_subject = d["subject_line"]
        lead.second_email_body = d["email_body"]
        lead.second_draft_source = d["source"]
        add_activity(lead, "Drafted", f"Second follow-up draft prepared ({d['source']})")
        s.commit()
        out = lead.dict()
        if d.get("notice"):
            out["draft_notice"] = d["notice"]
        return out

@app.post("/api/leads/{lead_id}/send-second-followup")
def send_second(lead_id: int, draft: Draft):
    """Simulated second send: records approval, no email leaves the system."""
    with Session() as s:
        lead = find(s, lead_id)
        now = datetime.now(timezone.utc)
        lead.second_email_subject = draft.subject
        lead.second_email_body = draft.body
        lead.second_sent_at = now
        lead.followup_due_at = None
        add_activity(lead, "Approved (simulated)", "Second follow-up approved and sent (simulated)", at=now)
        s.commit()
        return lead.dict()

@app.post("/api/leads/{lead_id}/make-due-now")
def make_due_now(lead_id: int):
    """Demo helper: sets the follow-up due date to now so reminders can be shown without waiting 3 days."""
    with Session() as s:
        lead = find(s, lead_id)
        if lead.status != "sent":
            raise HTTPException(400, "Send the first follow-up (simulated) before making a reminder due.")
        if (lead.stage or "New") in ("Qualified", "Closed"):
            raise HTTPException(400, "Reminders are stopped for Qualified or Closed leads.")
        if lead.second_sent_at:
            raise HTTPException(400, "Second follow-up has already been sent (simulated).")
        now = datetime.now(timezone.utc)
        lead.followup_due_at = now - timedelta(minutes=1)
        add_activity(lead, "Follow-up due", "Reminder marked due now (demo)", at=now)
        s.commit()
        return lead.dict()

@app.post("/api/demo/reset")
def reset_demo():
    """Clears leads and re-seeds the 25 synthetic demo leads."""
    with Session() as s:
        s.query(Lead).delete()
        s.commit()
    seed_demo_leads()
    with Session() as s:
        count = s.query(Lead).count()
    return {"reset": True, "count": count}
