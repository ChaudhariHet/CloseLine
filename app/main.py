import csv, io, random
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, BackgroundTasks, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from .db import Base, engine, Session, Lead
from .scoring import score_lead
from .followup import generate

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

app = FastAPI(title="CloseLine")

def sample():
    n = random.choice("Aarav Diya Kabir Meera Rohan Isha Vivaan Anaya".split()) + " " + random.choice("Shah Patel Iyer Mehta Rao Khan".split())
    c = random.choice("Northwind Bluepeak Vertex Lumen Orchid Cobalt".split()) + " " + random.choice(["Labs", "Systems", "Group"])
    return LeadIn(full_name=n, email=f"{n.split()[0].lower()}@example.com", company_name=c,
        company_size=random.choice([20, 80, 350, 1500]), industry=random.choice(["SaaS", "FinTech", "Manufacturing", "Healthcare", "Retail", "Education"]),
        job_title=random.choice(["VP Sales", "Founder", "Marketing Manager", "Analyst", "Head of Growth"]),
        website_visits=random.randint(0, 20), pricing_page_views=random.randint(0, 4), last_active_days=random.randint(0, 45))

def apply_draft(lead):
    d = generate(lead.dict())
    lead.generated_email_subject = d["subject_line"]
    lead.generated_email_body = d["email_body"]
    lead.draft_source = d["source"]
    lead.status = "drafted"

def draft_task(lead_id):
    with Session() as s:
        lead = s.get(Lead, lead_id)
        if lead and lead.status == "new":
            apply_draft(lead)
            s.commit()

def save(item, tasks=None, created_at=None):
    data = item.model_dump()
    score, tier, reasons = score_lead(data)
    with Session() as s:
        lead = Lead(**data, score=score, tier=tier, score_reasons=reasons, created_at=created_at or datetime.now(timezone.utc))
        s.add(lead)
        s.commit()
    if tasks and tier == "Hot":
        tasks.add_task(draft_task, lead.id)
    return lead.dict()

def find(s, lead_id):
    lead = s.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead

Base.metadata.create_all(engine)
with engine.begin() as conn:
    cols = {row[1] for row in conn.execute(text("PRAGMA table_info(leads)"))}
    if "draft_source" not in cols:
        conn.execute(text("ALTER TABLE leads ADD COLUMN draft_source VARCHAR"))
with Session() as s:
    empty = not s.query(Lead).first()
if empty:
    random.seed(7)
    now = datetime.now(timezone.utc)
    for _ in range(25):
        lead_item = sample()
        created_at = now - timedelta(seconds=random.randint(60, 48 * 3600 - 60))
        save(lead_item, created_at=created_at)
    random.seed()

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

@app.post("/api/leads/ingest")
def ingest(item: LeadIn, tasks: BackgroundTasks):
    return save(item, tasks)

@app.post("/api/leads/sample")
def add_sample(tasks: BackgroundTasks):
    return save(sample(), tasks)

@app.post("/api/leads/upload-csv")
def upload(file: UploadFile, tasks: BackgroundTasks):
    added, skipped = 0, []
    for n, row in enumerate(csv.DictReader(io.StringIO(file.file.read().decode("utf-8-sig", "replace"))), 2):
        try:
            item = LeadIn(**{k: v for k, v in row.items() if k and v})
        except ValueError:
            skipped.append(n)
            continue
        save(item, tasks)
        added += 1
    return {"added": added, "skipped_rows": skipped}

@app.post("/api/leads/{lead_id}/generate-followup")
def regenerate(lead_id: int):
    with Session() as s:
        lead = find(s, lead_id)
        apply_draft(lead)
        s.commit()
        return lead.dict()

@app.post("/api/leads/{lead_id}/send-followup")
def send(lead_id: int, draft: Draft):
    """Simulated send: records approval, no email leaves the system."""
    with Session() as s:
        lead = find(s, lead_id)
        lead.generated_email_subject, lead.generated_email_body, lead.status = draft.subject, draft.body, "sent"
        s.commit()
        return lead.dict()
