import csv, hmac, io, os, random, statistics, threading, uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from .db import Base, engine, init_db, Session, Lead, User, Job, _iso
from . import jobs
from .scoring import (
    SCORING_SIGNALS,
    build_calibration_report,
    matched_signals,
    next_action,
    score_lead,
)
from .followup import generate, generate_second
from .security import (
    COOKIE_NAME,
    SESSION_MAX_AGE,
    client_ip,
    env_int,
    generate_api_key,
    hash_api_key,
    hash_password,
    is_production,
    rate_limiter,
    sign_session,
    verify_invite_code,
    verify_password,
    verify_session,
)

MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 500
EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"


class LeadIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    company_name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    company_size: int = Field(ge=1, le=10_000_000)
    industry: str = Field(min_length=1, max_length=80, pattern=r"\S")
    job_title: str = Field(min_length=1, max_length=120, pattern=r"\S")
    lead_source: str = Field("web", min_length=1, max_length=60)
    website_visits: int = Field(0, ge=0, le=100_000)
    pricing_page_views: int = Field(0, ge=0, le=100_000)
    last_active_days: int = Field(0, ge=0, le=36_500)


class Draft(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=10_000)


class StageUpdate(BaseModel):
    stage: Literal["New", "Contacted", "Qualified", "Closed"]
    outcome: Literal["won", "lost"] | None = None
    outcome_reason: str | None = Field(default=None, max_length=300)


class SignupIn(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=72)
    invite_code: str = Field(min_length=1, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=72)


def ensure_reminder_jobs() -> None:
    """Backfill process_reminder jobs for existing leads with a scheduled followup_due_at."""
    with Session() as s:
        leads_due = (
            s.query(Lead)
            .filter(
                Lead.followup_due_at.isnot(None),
                Lead.second_sent_at.is_(None),
                Lead.stage.notin_(("Qualified", "Closed")),
            )
            .all()
        )
        created = False
        for lead in leads_due:
            if not lead.owner_id:
                continue
            timeline = list(lead.activities or [])
            last_rem_event = next(
                (
                    item.get("event")
                    for item in reversed(timeline)
                    if item.get("event") in ("Follow-up scheduled", "Follow-up due")
                ),
                None,
            )
            if last_rem_event == "Follow-up due":
                continue
            existing = (
                s.query(Job.id)
                .filter(
                    Job.owner_id == lead.owner_id,
                    Job.lead_id == lead.id,
                    Job.type == "process_reminder",
                    Job.status.in_(("pending", "running")),
                )
                .first()
            )
            if not existing:
                jobs.enqueue(
                    s,
                    "process_reminder",
                    lead.owner_id,
                    {"lead_id": lead.id},
                    run_at=lead.followup_due_at,
                    dedupe=False,
                )
                created = True
        if created:
            s.commit()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    ensure_reminder_jobs()
    worker = None
    if jobs.worker_enabled():
        worker = jobs.Worker()
        worker.start()
    _app.state.job_worker = worker
    try:
        yield
    finally:
        if worker:
            worker.stop()
        _app.state.job_worker = None


app = FastAPI(title="CloseLine", lifespan=lifespan)

_draft_lock = threading.Lock()
_drafting_ids = set()


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    if is_production():
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=sign_session(user_id),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=is_production(),
        samesite="lax",
        path="/",
    )


def require_user(request: Request) -> User:
    token = request.cookies.get(COOKIE_NAME)
    uid = verify_session(token or "")
    if uid is None:
        raise HTTPException(401, "Authentication required.")
    with Session() as s:
        user = s.get(User, uid)
        if not user:
            raise HTTPException(401, "Authentication required.")
        return user


def require_webhook_user(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> User:
    if not x_api_key or not x_api_key.strip():
        raise HTTPException(401, "Missing X-API-Key header.")
    candidate_hash = hash_api_key(x_api_key.strip())
    with Session() as s:
        user = s.query(User).filter(User.api_key_hash == candidate_hash).first()
        if not user or not user.api_key_hash or not hmac.compare_digest(user.api_key_hash, candidate_hash):
            raise HTTPException(401, "Invalid API key.")
        return user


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


def consume_ai_quota(s, owner_id: int) -> tuple[bool, str | None]:
    if not os.getenv("GEMINI_API_KEY", "").strip():
        return False, None
    limit = env_int("DAILY_AI_DRAFT_LIMIT", 20)
    user = s.get(User, owner_id)
    if not user:
        return False, None
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if user.ai_drafts_date != today:
        user.ai_drafts_date = today
        user.ai_drafts_today = 0
    if user.ai_drafts_today >= limit:
        return False, f"Daily AI draft limit ({limit}/day) reached — used built-in template instead."
    user.ai_drafts_today += 1
    return True, None


def apply_draft(s, lead):
    allow_ai, limit_notice = consume_ai_quota(s, lead.owner_id)
    d = generate(lead.dict(), allow_ai=allow_ai, limit_notice=limit_notice)
    lead.generated_email_subject = d["subject_line"]
    lead.generated_email_body = d["email_body"]
    lead.draft_source = d["source"]
    lead.status = "drafted"
    add_activity(lead, "Drafted", f"First draft prepared ({d['source']})")
    return d.get("notice")


@jobs.register("draft_first")
def handle_draft_first(s, job):
    lead_id = job.payload["lead_id"]
    with _draft_lock:
        if lead_id in _drafting_ids:
            raise jobs.RetryableJobError("Draft already in progress")
        _drafting_ids.add(lead_id)
    try:
        lead = s.query(Lead).filter(Lead.id == lead_id, Lead.owner_id == job.owner_id).first()
        if lead and lead.status == "new" and not lead.generated_email_body:
            apply_draft(s, lead)
            s.commit()
    finally:
        with _draft_lock:
            _drafting_ids.discard(lead_id)


@jobs.register("process_reminder")
def handle_process_reminder(s, job):
    lead_id = job.payload["lead_id"]
    lead = s.query(Lead).filter(Lead.id == lead_id, Lead.owner_id == job.owner_id).first()
    if not lead:
        return
    if lead.second_sent_at or (lead.stage or "New") in ("Qualified", "Closed") or lead.followup_due_at is None:
        return
    due = jobs._aware(lead.followup_due_at)
    now = jobs.utcnow()
    if due > now:
        jobs.cancel_pending(s, job.owner_id, lead.id, "process_reminder")
        jobs.enqueue(s, "process_reminder", job.owner_id, {"lead_id": lead.id}, run_at=due, dedupe=False)
        s.commit()
        return
    timeline = list(lead.activities or [])
    last = next(
        (item for item in reversed(timeline) if item.get("event") in ("Follow-up scheduled", "Follow-up due")),
        None,
    )
    if not last or last.get("event") != "Follow-up due":
        add_activity(lead, "Follow-up due", "Second follow-up reminder is due", at=now)
        s.commit()


def save(
    item,
    owner_id: int,
    enqueue_draft: bool = False,
    created_at=None,
    draft_now: bool = False,
    is_synthetic: bool = False,
):
    data = item.model_dump()
    data["email"] = data["email"].strip().lower()
    data["full_name"] = data["full_name"].strip()
    data["company_name"] = data["company_name"].strip()
    score, tier, reasons = score_lead(data)
    notice = None
    is_duplicate = False
    job_id = None
    with Session() as s:
        existing = (
            s.query(Lead)
            .filter(Lead.owner_id == owner_id, func.lower(Lead.email) == data["email"])
            .first()
        )
        if existing:
            is_duplicate = True
            for k, v in data.items():
                setattr(existing, k, v)
            existing.score = score
            existing.tier = tier
            existing.score_reasons = reasons
            if not is_synthetic:
                existing.is_synthetic = False
            lead = existing
            add_activity(lead, "Captured", f"Repeat inquiry merged ({data.get('lead_source') or 'web'})")
            add_activity(lead, "Scored", f"{score}/100 ({tier}) · {next_action(tier)}")
        else:
            ts = created_at or datetime.now(timezone.utc)
            lead = Lead(
                **data,
                owner_id=owner_id,
                score=score,
                tier=tier,
                score_reasons=reasons,
                created_at=ts,
                is_synthetic=is_synthetic,
                activities=[
                    {"event": "Captured", "detail": f"Lead captured via {data.get('lead_source') or 'web'}", "at": _iso(ts)},
                    {"event": "Scored", "detail": f"{score}/100 ({tier}) · {next_action(tier)}", "at": _iso(ts)},
                ],
            )
            s.add(lead)
        s.flush()
        if draft_now and not lead.generated_email_body:
            acquired = False
            with _draft_lock:
                if lead.id not in _drafting_ids:
                    _drafting_ids.add(lead.id)
                    acquired = True
            if acquired:
                try:
                    notice = apply_draft(s, lead)
                    jobs.cancel_pending(s, owner_id, lead.id, "draft_first")
                finally:
                    with _draft_lock:
                        _drafting_ids.discard(lead.id)
        if enqueue_draft and not draft_now and tier == "Hot" and lead.status == "new" and not lead.generated_email_body:
            job = jobs.enqueue(s, "draft_first", owner_id, {"lead_id": lead.id})
            job_id = job.id
        s.commit()
        out = lead.dict()
    if job_id is not None:
        out["job_id"] = job_id
    out["duplicate"] = is_duplicate
    if notice:
        out["draft_notice"] = notice
    return out


def find(s, lead_id: int, owner_id: int):
    lead = s.query(Lead).filter(Lead.id == lead_id, Lead.owner_id == owner_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


init_db()


def seed_demo_leads(owner_id: int):
    random.seed(7)
    now = datetime.now(timezone.utc)
    for i in range(1, 26):
        lead_item = sample(suffix=f"{owner_id}-{i}")
        created_at = now - timedelta(seconds=random.randint(60, 48 * 3600 - 60))
        save(lead_item, owner_id=owner_id, created_at=created_at, is_synthetic=True)
    random.seed()


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": engine.dialect.name}
    except Exception:
        raise HTTPException(503, "Database unavailable")


@app.get("/")
def landing():
    return FileResponse("static/landing.html")


@app.get("/app")
def dashboard():
    return FileResponse("static/index.html")


@app.post("/api/auth/signup")
def signup(body: SignupIn, request: Request, response: Response):
    rate_limiter.check("signup", client_ip(request), env_int("RATE_LIMIT_SIGNUP", 5))
    if not verify_invite_code(body.invite_code):
        raise HTTPException(403, "Invalid invite code.")
    email = body.email.strip().lower()
    raw_key, key_hash, key_prefix = generate_api_key()
    with Session() as s:
        if s.query(User).filter(func.lower(User.email) == email).first():
            raise HTTPException(409, "An account with this email already exists.")
        user = User(
            email=email,
            password_hash=hash_password(body.password),
            api_key_hash=key_hash,
            api_key_prefix=key_prefix,
        )
        s.add(user)
        s.commit()
        user_id = user.id
        user_out = user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20))
    seed_demo_leads(owner_id=user_id)
    _set_session_cookie(response, user_id)
    return {"user": user_out, "api_key": raw_key}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    rate_limiter.check("login", client_ip(request), env_int("RATE_LIMIT_LOGIN", 10))
    email = body.email.strip().lower()
    with Session() as s:
        user = s.query(User).filter(func.lower(User.email) == email).first()
        if not user or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Invalid email or password.")
        user_id = user.id
        user_out = user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20))
    _set_session_cookie(response, user_id)
    return {"user": user_out}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax", secure=is_production(), httponly=True)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(require_user)):
    return {"user": user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20))}


@app.post("/api/auth/api-key/rotate")
def rotate_api_key(request: Request, user: User = Depends(require_user)):
    rate_limiter.check("rotate_key", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_LOGIN", 10))
    raw_key, key_hash, key_prefix = generate_api_key()
    with Session() as s:
        db_user = s.get(User, user.id)
        if not db_user:
            raise HTTPException(401, "Authentication required.")
        db_user.api_key_hash = key_hash
        db_user.api_key_prefix = key_prefix
        s.commit()
    return {"api_key": raw_key, "api_key_prefix": key_prefix}


@app.get("/api/leads")
def leads(user: User = Depends(require_user)):
    with Session() as s:
        return [l.dict() for l in s.query(Lead).filter(Lead.owner_id == user.id).order_by(Lead.score.desc())]


@app.get("/api/analytics")
def analytics(user: User = Depends(require_user)):
    now = datetime.now(timezone.utc)
    with Session() as s:
        rows = s.query(Lead).filter(Lead.owner_id == user.id).all()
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


@app.get("/api/analytics/outcomes")
def analytics_outcomes(user: User = Depends(require_user)):
    with Session() as s:
        rows = s.query(Lead).filter(Lead.owner_id == user.id).all()

    def _bucket_stats(items):
        total = len(items)
        closed = [l for l in items if (l.stage or "New") == "Closed" and l.outcome in ("won", "lost")]
        won = sum(1 for l in closed if l.outcome == "won")
        lost = len(closed) - won
        return {
            "total_leads": total,
            "closed": len(closed),
            "won": won,
            "lost": lost,
            "win_rate": round(won / len(closed), 4) if closed else None,
        }

    closed_rows = [l for l in rows if (l.stage or "New") == "Closed" and l.outcome in ("won", "lost")]
    won_count = sum(1 for l in closed_rows if l.outcome == "won")
    lost_count = len(closed_rows) - won_count
    synthetic_closed_count = sum(1 for l in closed_rows if l.is_synthetic)
    non_synthetic_closed_count = len(closed_rows) - synthetic_closed_count

    by_tier = {t: _bucket_stats([l for l in rows if l.tier == t]) for t in ("Hot", "Warm", "Cold")}

    source_groups: dict[str, list[Lead]] = {}
    for l in rows:
        src = (l.lead_source or "web").strip() or "web"
        source_groups.setdefault(src, []).append(l)
    by_source = {}
    for src, grp in sorted(
        source_groups.items(),
        key=lambda kv: (
            -sum(1 for l in kv[1] if (l.stage or "New") == "Closed" and l.outcome in ("won", "lost")),
            -len(kv[1]),
            kv[0],
        ),
    ):
        by_source[src] = _bucket_stats(grp)

    row_signals = [
        (
            l,
            set(
                matched_signals(
                    {
                        "company_size": l.company_size,
                        "industry": l.industry,
                        "job_title": l.job_title,
                        "pricing_page_views": l.pricing_page_views,
                        "website_visits": l.website_visits,
                        "last_active_days": l.last_active_days,
                    }
                )
            ),
        )
        for l in rows
    ]
    by_reason = []
    for sig in SCORING_SIGNALS:
        matched = [l for l, ks in row_signals if sig["key"] in ks]
        stats = _bucket_stats(matched)
        by_reason.append({
            "key": sig["key"],
            "label": sig["label"],
            "category": sig["category"],
            "current_points": sig["current_points"],
            **stats,
        })

    def _sort_closed_key(l):
        dt = jobs._aware(l.closed_at) or datetime.min.replace(tzinfo=timezone.utc)
        return (dt, l.id)

    recent_closed = [
        {
            "id": l.id,
            "full_name": l.full_name,
            "company_name": l.company_name,
            "tier": l.tier,
            "lead_source": (l.lead_source or "web").strip() or "web",
            "outcome": l.outcome,
            "outcome_reason": l.outcome_reason,
            "is_synthetic": bool(l.is_synthetic),
            "closed_at": _iso(l.closed_at),
        }
        for l in sorted(closed_rows, key=_sort_closed_key, reverse=True)[:10]
    ]

    calibration = build_calibration_report(
        [
            {
                "company_size": l.company_size,
                "industry": l.industry,
                "job_title": l.job_title,
                "pricing_page_views": l.pricing_page_views,
                "website_visits": l.website_visits,
                "last_active_days": l.last_active_days,
                "outcome": l.outcome,
                "is_synthetic": bool(l.is_synthetic),
            }
            for l in closed_rows
        ]
    )

    return {
        "total_leads": len(rows),
        "closed_count": len(closed_rows),
        "won_count": won_count,
        "lost_count": lost_count,
        "win_rate": round(won_count / len(closed_rows), 4) if closed_rows else None,
        "synthetic_closed_count": synthetic_closed_count,
        "non_synthetic_closed_count": non_synthetic_closed_count,
        "by_tier": by_tier,
        "by_source": by_source,
        "by_reason": by_reason,
        "recent_closed": recent_closed,
        "calibration": calibration,
    }


@app.post("/api/leads/ingest")
def ingest(
    item: LeadIn,
    request: Request,
    draft_now: bool = False,
    user: User = Depends(require_webhook_user),
):
    rate_limiter.check("ingest", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_INGEST", 60))
    if draft_now:
        rate_limiter.check("ai_draft", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_AI_DRAFT", 20))
    return save(item, owner_id=user.id, enqueue_draft=True, draft_now=draft_now)


@app.post("/api/leads/try-live")
def try_live(
    item: LeadIn,
    request: Request,
    draft_now: bool = True,
    user: User = Depends(require_user),
):
    rate_limiter.check("ingest", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_INGEST", 60))
    if draft_now:
        rate_limiter.check("ai_draft", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_AI_DRAFT", 20))
    return save(item, owner_id=user.id, enqueue_draft=True, draft_now=draft_now)


@app.post("/api/leads/sample")
def add_sample(request: Request, user: User = Depends(require_user)):
    rate_limiter.check("ingest", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_INGEST", 60))
    return save(sample(), owner_id=user.id, enqueue_draft=True, is_synthetic=True)


@app.post("/api/leads/upload-csv")
def upload(file: UploadFile, request: Request, user: User = Depends(require_user)):
    rate_limiter.check("ingest", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_INGEST", 60))
    raw = file.file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, "CSV file exceeds 1 MB limit.")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "replace"))))
    if len(rows) > MAX_CSV_ROWS:
        raise HTTPException(400, f"CSV exceeds {MAX_CSV_ROWS} rows limit.")
    added, updated, skipped = 0, 0, []
    for n, row in enumerate(rows, 2):
        try:
            clean = {k: v for k, v in row.items() if k and v}
            clean.setdefault("lead_source", "csv")
            item = LeadIn(**clean)
        except ValueError:
            skipped.append(n)
            continue
        res = save(item, owner_id=user.id, enqueue_draft=True)
        if res.get("duplicate"):
            updated += 1
        else:
            added += 1
    return {"added": added, "updated": updated, "skipped_rows": skipped}


@app.post("/api/leads/{lead_id}/generate-followup")
def regenerate(lead_id: int, request: Request, user: User = Depends(require_user)):
    rate_limiter.check("ai_draft", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_AI_DRAFT", 20))
    with _draft_lock:
        if lead_id in _drafting_ids:
            raise HTTPException(409, "A draft is already being generated for this lead.")
        _drafting_ids.add(lead_id)
    try:
        with Session() as s:
            lead = find(s, lead_id, user.id)
            notice = apply_draft(s, lead)
            s.commit()
            out = lead.dict()
            if notice:
                out["draft_notice"] = notice
            return out
    finally:
        with _draft_lock:
            _drafting_ids.discard(lead_id)


@app.post("/api/leads/{lead_id}/send-followup")
def send(lead_id: int, draft: Draft, user: User = Depends(require_user)):
    """Simulated send: records approval, no email leaves the system."""
    with Session() as s:
        lead = find(s, lead_id, user.id)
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
            jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
            jobs.enqueue(s, "process_reminder", user.id, {"lead_id": lead.id}, run_at=due, dedupe=False)
        else:
            lead.followup_due_at = None
            jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
        s.commit()
        return lead.dict()


@app.patch("/api/leads/{lead_id}/stage")
def update_stage(lead_id: int, body: StageUpdate, user: User = Depends(require_user)):
    with Session() as s:
        lead = find(s, lead_id, user.id)
        old_stage = lead.stage or "New"
        old_outcome = lead.outcome
        old_reason = lead.outcome_reason
        stopped = ""
        if body.stage == "Closed":
            if body.outcome not in ("won", "lost"):
                raise HTTPException(400, "Outcome ('won' or 'lost') is required when moving a lead to Closed.")
            reason = (body.outcome_reason or "").strip()
            if not reason:
                raise HTTPException(400, "Outcome reason is required when moving a lead to Closed.")
            now = datetime.now(timezone.utc)
            lead.stage = "Closed"
            lead.outcome = body.outcome
            lead.outcome_reason = reason
            lead.closed_at = lead.closed_at or now
            if lead.followup_due_at is not None:
                stopped = " (reminders stopped)"
            lead.followup_due_at = None
            jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
            if old_stage != "Closed":
                add_activity(lead, "Stage changed", f"{old_stage} → Closed ({body.outcome}: {reason}){stopped}", at=now)
            elif (old_outcome, old_reason) != (body.outcome, reason):
                add_activity(lead, "Outcome updated", f"{body.outcome}: {reason}", at=now)
        else:
            lead.stage = body.stage
            lead.outcome = None
            lead.outcome_reason = None
            lead.closed_at = None
            if body.stage == "Qualified":
                if lead.followup_due_at is not None:
                    stopped = " (reminders stopped)"
                lead.followup_due_at = None
                jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
            if old_stage != body.stage:
                add_activity(lead, "Stage changed", f"{old_stage} → {body.stage}{stopped}")
        s.commit()
        return lead.dict()


@app.post("/api/leads/{lead_id}/generate-second-followup")
def generate_second_draft(lead_id: int, request: Request, user: User = Depends(require_user)):
    rate_limiter.check("ai_draft", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_AI_DRAFT", 20))
    with Session() as s:
        lead = find(s, lead_id, user.id)
        allow_ai, limit_notice = consume_ai_quota(s, user.id)
        d = generate_second(lead.dict(), allow_ai=allow_ai, limit_notice=limit_notice)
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
def send_second(lead_id: int, draft: Draft, user: User = Depends(require_user)):
    """Simulated second send: records approval, no email leaves the system."""
    with Session() as s:
        lead = find(s, lead_id, user.id)
        now = datetime.now(timezone.utc)
        lead.second_email_subject = draft.subject
        lead.second_email_body = draft.body
        lead.second_sent_at = now
        lead.followup_due_at = None
        jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
        add_activity(lead, "Approved (simulated)", "Second follow-up approved and sent (simulated)", at=now)
        s.commit()
        return lead.dict()


@app.post("/api/leads/{lead_id}/make-due-now")
def make_due_now(lead_id: int, user: User = Depends(require_user)):
    """Demo helper: sets the follow-up due date to now so reminders can be shown without waiting 3 days."""
    with Session() as s:
        lead = find(s, lead_id, user.id)
        if lead.status != "sent":
            raise HTTPException(400, "Send the first follow-up (simulated) before making a reminder due.")
        if (lead.stage or "New") in ("Qualified", "Closed"):
            raise HTTPException(400, "Reminders are stopped for Qualified or Closed leads.")
        if lead.second_sent_at:
            raise HTTPException(400, "Second follow-up has already been sent (simulated).")
        now = datetime.now(timezone.utc)
        lead.followup_due_at = now - timedelta(minutes=1)
        add_activity(lead, "Follow-up due", "Reminder marked due now (demo)", at=now)
        jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
        jobs.enqueue(s, "process_reminder", user.id, {"lead_id": lead.id}, run_at=now, dedupe=False)
        s.commit()
        return lead.dict()


@app.get("/api/jobs")
def list_jobs(
    status: Literal["pending", "running", "succeeded", "failed", "cancelled"] | None = None,
    lead_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(require_user),
):
    with Session() as s:
        q = s.query(Job).filter(Job.owner_id == user.id)
        if status is not None:
            q = q.filter(Job.status == status)
        if lead_id is not None:
            q = q.filter(Job.lead_id == lead_id)
        rows = q.order_by(Job.id.desc()).limit(limit).all()
        return [j.public_dict() for j in rows]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int, user: User = Depends(require_user)):
    with Session() as s:
        job = s.query(Job).filter(Job.id == job_id, Job.owner_id == user.id).first()
        if not job:
            raise HTTPException(404, "Job not found")
        return job.public_dict()


@app.post("/api/demo/reset")
def reset_demo(user: User = Depends(require_user)):
    """Clears only the logged-in user's leads and re-seeds 25 synthetic demo leads for them."""
    with Session() as s:
        s.query(Job).filter(Job.owner_id == user.id).delete()
        s.query(Lead).filter(Lead.owner_id == user.id).delete()
        s.commit()
    seed_demo_leads(owner_id=user.id)
    with Session() as s:
        count = s.query(Lead).filter(Lead.owner_id == user.id).count()
    return {"reset": True, "count": count}
