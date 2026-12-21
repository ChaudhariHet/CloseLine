import csv, hmac, html, io, json, os, random, statistics, threading, uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, text
from .db import Base, engine, init_db, Session, Lead, User, Job, Suppression, EmailSend, _iso
from . import crm, email_provider, jobs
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
    sign_unsubscribe_token,
    verify_dummy_password,
    verify_invite_code,
    verify_password,
    verify_session,
    verify_unsubscribe_token,
)

MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 500
MAX_INGEST_BYTES = 64 * 1024
MAX_WEBHOOK_BYTES = 256 * 1024
EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"


def _reject_newlines(v: str) -> str:
    if "\r" in v or "\n" in v:
        raise ValueError("Line breaks are not allowed in this field.")
    return v


def _check_password_bytes(v: str) -> str:
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password exceeds bcrypt's 72-byte UTF-8 limit.")
    return v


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
    consent_status: Literal["unknown", "opted_in", "opted_out"] = "unknown"

    @field_validator("full_name", "company_name", "industry", "job_title", "lead_source")
    @classmethod
    def no_newlines(cls, v: str) -> str:
        return _reject_newlines(v)


class Draft(BaseModel):
    subject: str = Field(min_length=1, max_length=300, pattern=r"\S")
    body: str = Field(min_length=1, max_length=10_000, pattern=r"\S")

    @field_validator("subject")
    @classmethod
    def subject_no_newlines(cls, v: str) -> str:
        return _reject_newlines(v)


class StageUpdate(BaseModel):
    stage: Literal["New", "Contacted", "Qualified", "Closed"]
    outcome: Literal["won", "lost"] | None = None
    outcome_reason: str | None = Field(default=None, max_length=300)


class ConsentUpdate(BaseModel):
    consent_status: Literal["unknown", "opted_in", "opted_out"]


class SignupIn(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=72)
    invite_code: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def password_utf8_len(cls, v: str) -> str:
        return _check_password_bytes(v)


class LoginIn(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=72)

    @field_validator("password")
    @classmethod
    def password_utf8_len(cls, v: str) -> str:
        return _check_password_bytes(v)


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
    if request.url.path.startswith("/api/") or request.url.path == "/unsubscribe":
        response.headers["Cache-Control"] = "no-store"
    if request.url.path == "/unsubscribe":
        response.headers["Referrer-Policy"] = "no-referrer"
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
    rate_limiter.check("webhook_auth", client_ip(request), env_int("RATE_LIMIT_WEBHOOK_AUTH", 60))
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


def _add_suppression(s, owner_id: int, email: str, reason: str, detail: str | None = None) -> None:
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return
    existing = (
        s.query(Suppression)
        .filter(Suppression.owner_id == owner_id, Suppression.email == clean_email)
        .first()
    )
    if existing:
        existing.reason = reason
        if detail is not None:
            existing.detail = detail
    else:
        s.add(Suppression(owner_id=owner_id, email=clean_email, reason=reason, detail=detail))


def _lead_dict_with_suppression(s, lead: Lead, suppressed_map: dict[str, str] | None = None) -> dict:
    d = lead.dict()
    clean_email = (lead.email or "").strip().lower()
    if suppressed_map is not None:
        reason = suppressed_map.get(clean_email)
    else:
        row = (
            s.query(Suppression.reason)
            .filter(Suppression.owner_id == lead.owner_id, Suppression.email == clean_email)
            .first()
        )
        reason = row[0] if row else None
    d["suppressed"] = bool(reason)
    d["suppression_reason"] = reason
    return d


def _user_email_status(user: User) -> dict:
    status = email_provider.email_mode_status()
    pub = user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20), email_provider.get_daily_send_limit())
    status["daily_sends_used"] = pub["daily_email_sends_used"]
    status["daily_send_limit"] = pub["daily_email_send_limit"]
    return status


def _consume_email_send_quota(s, owner_id: int) -> tuple[bool, int]:
    limit = email_provider.get_daily_send_limit()
    user = s.get(User, owner_id)
    if not user:
        return False, limit
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if user.emails_sent_date != today:
        user.emails_sent_date = today
        user.emails_sent_today = 0
    if user.emails_sent_today >= limit:
        return False, limit
    user.emails_sent_today += 1
    return True, limit


def _dispatch_approved_email(
    s,
    user: User,
    lead: Lead,
    subject: str,
    body: str,
    request: Request,
    sequence: int,
) -> email_provider.SendResult:
    if (lead.consent_status or "unknown") == "opted_out":
        raise HTTPException(400, "Cannot send email: this lead has opted out (consent_status is opted_out).")

    clean_email = (lead.email or "").strip().lower()
    supp = (
        s.query(Suppression)
        .filter(Suppression.owner_id == user.id, Suppression.email == clean_email)
        .first()
    )
    if supp:
        raise HTTPException(
            400,
            f"Cannot send email: {lead.email} is on your suppression list ({supp.reason}).",
        )

    try:
        mode = email_provider.get_email_mode()
    except email_provider.EmailConfigError as exc:
        raise HTTPException(503, str(exc))

    status = email_provider.email_mode_status()
    if mode == "live":
        if not status["ready"]:
            raise HTTPException(
                503,
                f"Live email mode cannot send until required settings are configured: {', '.join(status['missing'])}.",
            )
        if (lead.consent_status or "unknown") != "opted_in":
            raise HTTPException(
                400,
                f"Cannot send email in live mode: lead consent_status must be opted_in (currently {lead.consent_status or 'unknown'}).",
            )
    if mode == "test":
        if not status["ready"]:
            raise HTTPException(
                503,
                f"Test email mode requires: {', '.join(status['missing'])}.",
            )
        if clean_email not in email_provider.get_test_allowlist():
            raise HTTPException(400, "Test mode only sends to addresses listed in EMAIL_TEST_ALLOWLIST.")

    try:
        base_url = email_provider.get_public_base_url(str(request.base_url))
    except email_provider.EmailConfigError as exc:
        raise HTTPException(503, str(exc))

    allowed, limit = _consume_email_send_quota(s, user.id)
    if not allowed:
        raise HTTPException(429, f"Daily email send limit ({limit}/day) reached.")

    token = sign_unsubscribe_token(user.id, clean_email, lead.id)
    unsub_url = f"{base_url}/unsubscribe?token={token}"
    sender_name = email_provider.get_sender_name() or "CloseLine"
    sender_email = email_provider.get_sender_email() or "noreply@example.com"
    physical_address = email_provider.get_physical_address() or "(Physical address not configured)"
    text_body, html_body = email_provider.format_email_bodies(body, sender_name, physical_address, unsub_url)

    msg = email_provider.EmailMessage(
        to_email=clean_email,
        to_name=lead.full_name or clean_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        sender_email=sender_email,
        sender_name=sender_name,
        unsubscribe_url=unsub_url,
        reply_to_email=user.email,
    )
    provider = email_provider.get_provider(mode)
    try:
        result = provider.send(msg)
    except email_provider.EmailDeliveryError as exc:
        s.rollback()
        raise HTTPException(502, str(exc))

    s.add(
        EmailSend(
            owner_id=user.id,
            lead_id=lead.id,
            recipient_email=clean_email,
            subject=subject,
            message_id=result.message_id,
            provider=result.provider,
            mode=result.mode,
            sequence=sequence,
            status="sent",
        )
    )
    lead.last_message_id = result.message_id
    return result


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


ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"
FRONTEND_ASSETS_DIR = FRONTEND_DIST_DIR / "assets"


@app.get("/")
def landing():
    built = FRONTEND_DIST_DIR / "landing.html"
    if built.is_file():
        return FileResponse(built)
    return FileResponse(ROOT_DIR / "static" / "landing.html")


@app.get("/app")
def dashboard():
    built = FRONTEND_DIST_DIR / "index.html"
    if built.is_file():
        return FileResponse(built)
    return FileResponse(ROOT_DIR / "static" / "index.html")


@app.get("/app/assets/{asset_path:path}")
def frontend_asset(asset_path: str):
    assets_root = FRONTEND_ASSETS_DIR.resolve()
    if not assets_root.is_dir():
        raise HTTPException(404, "Asset not found")
    candidate = (assets_root / asset_path).resolve()
    try:
        candidate.relative_to(assets_root)
    except ValueError:
        raise HTTPException(404, "Asset not found")
    if not candidate.is_file():
        raise HTTPException(404, "Asset not found")
    return FileResponse(
        candidate,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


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
        user_out = user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20), email_provider.get_daily_send_limit())
        email_out = _user_email_status(user)
    seed_demo_leads(owner_id=user_id)
    _set_session_cookie(response, user_id)
    return {"user": user_out, "email": email_out, "api_key": raw_key}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    rate_limiter.check("login", client_ip(request), env_int("RATE_LIMIT_LOGIN", 10))
    email = body.email.strip().lower()
    with Session() as s:
        user = s.query(User).filter(func.lower(User.email) == email).first()
        if not user:
            verify_dummy_password(body.password)
            raise HTTPException(401, "Invalid email or password.")
        if not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "Invalid email or password.")
        user_id = user.id
        user_out = user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20), email_provider.get_daily_send_limit())
        email_out = _user_email_status(user)
    _set_session_cookie(response, user_id)
    return {"user": user_out, "email": email_out}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax", secure=is_production(), httponly=True)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(require_user)):
    return {
        "user": user.public_dict(env_int("DAILY_AI_DRAFT_LIMIT", 20), email_provider.get_daily_send_limit()),
        "email": _user_email_status(user),
    }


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
        suppressed_map = {
            r.email: r.reason
            for r in s.query(Suppression).filter(Suppression.owner_id == user.id).all()
        }
        rows = s.query(Lead).filter(Lead.owner_id == user.id).order_by(Lead.score.desc()).all()
        return [_lead_dict_with_suppression(s, l, suppressed_map) for l in rows]


@app.get("/api/leads/export")
def export_leads_csv(user: User = Depends(require_user)):
    columns = [
        "id",
        "full_name",
        "email",
        "company_name",
        "company_size",
        "industry",
        "job_title",
        "lead_source",
        "score",
        "tier",
        "stage",
        "outcome",
        "outcome_reason",
        "status",
        "consent_status",
        "is_synthetic",
        "created_at",
        "closed_at",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    with Session() as s:
        rows = (
            s.query(Lead)
            .filter(Lead.owner_id == user.id)
            .order_by(Lead.score.desc(), Lead.id.asc())
            .all()
        )
        for l in rows:
            writer.writerow([
                crm.csv_safe_cell(l.id),
                crm.csv_safe_cell(l.full_name),
                crm.csv_safe_cell(l.email),
                crm.csv_safe_cell(l.company_name),
                crm.csv_safe_cell(l.company_size),
                crm.csv_safe_cell(l.industry),
                crm.csv_safe_cell(l.job_title),
                crm.csv_safe_cell(l.lead_source),
                crm.csv_safe_cell(l.score),
                crm.csv_safe_cell(l.tier),
                crm.csv_safe_cell(l.stage or "New"),
                crm.csv_safe_cell(l.outcome),
                crm.csv_safe_cell(l.outcome_reason),
                crm.csv_safe_cell(l.status),
                crm.csv_safe_cell(l.consent_status or "unknown"),
                crm.csv_safe_cell(bool(l.is_synthetic)),
                crm.csv_safe_cell(_iso(l.created_at)),
                crm.csv_safe_cell(_iso(l.closed_at)),
            ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="closeline-leads.csv"'},
    )


@app.get("/api/suppressions")
def list_suppressions(user: User = Depends(require_user)):
    with Session() as s:
        rows = (
            s.query(Suppression)
            .filter(Suppression.owner_id == user.id)
            .order_by(Suppression.created_at.desc())
            .all()
        )
        return [r.public_dict() for r in rows]


@app.get("/api/leads/{lead_id}/emails")
def lead_email_history(lead_id: int, user: User = Depends(require_user)):
    with Session() as s:
        lead = find(s, lead_id, user.id)
        rows = (
            s.query(EmailSend)
            .filter(EmailSend.owner_id == user.id, EmailSend.lead_id == lead.id)
            .order_by(EmailSend.created_at.desc(), EmailSend.id.desc())
            .all()
        )
        return [r.public_dict() for r in rows]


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
async def ingest(
    request: Request,
    draft_now: bool = False,
    user: User = Depends(require_webhook_user),
):
    rate_limiter.check("ingest", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_INGEST", 60))
    if draft_now:
        rate_limiter.check("ai_draft", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_AI_DRAFT", 20))
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_INGEST_BYTES:
        raise HTTPException(413, "Payload exceeds 64 KB limit.")
    raw_body = await request.body()
    if len(raw_body) > MAX_INGEST_BYTES:
        raise HTTPException(413, "Payload exceeds 64 KB limit.")
    try:
        raw_payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(400, "Invalid JSON payload.")
    try:
        mapped, crm_format = crm.normalize_ingest_payload(raw_payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    try:
        item = LeadIn(**mapped)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False))
    out = save(item, owner_id=user.id, enqueue_draft=True, draft_now=draft_now)
    if crm_format != "native":
        out["crm_format"] = crm_format
    return out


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
    if b"\x00" in raw:
        raise HTTPException(400, "Invalid CSV format.")
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "replace"))))
    except csv.Error:
        raise HTTPException(400, "Invalid CSV format.")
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
    # Verify ownership before checking the in-memory lock to avoid leaking lead existence/state.
    with Session() as s:
        find(s, lead_id, user.id)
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
def send(lead_id: int, draft: Draft, request: Request, user: User = Depends(require_user)):
    """Approve and send the first follow-up according to EMAIL_MODE (simulated, test, or live)."""
    with Session() as s:
        lead = find(s, lead_id, user.id)
        result = _dispatch_approved_email(s, user, lead, draft.subject, draft.body, request, sequence=1)
        now = datetime.now(timezone.utc)
        lead.generated_email_subject = draft.subject
        lead.generated_email_body = draft.body
        lead.status = "sent"
        lead.first_sent_at = lead.first_sent_at or now
        if result.simulated:
            add_activity(lead, "Approved (simulated)", "First follow-up approved and sent (simulated)", at=now)
        else:
            add_activity(
                lead,
                f"Sent ({result.mode})",
                f"First follow-up approved and sent via {result.provider} ({result.mode})",
                at=now,
            )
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
        out = _lead_dict_with_suppression(s, lead)
        out["send_mode"] = result.mode
        return out


@app.patch("/api/leads/{lead_id}/consent")
def update_consent(lead_id: int, body: ConsentUpdate, user: User = Depends(require_user)):
    with Session() as s:
        lead = find(s, lead_id, user.id)
        old_consent = lead.consent_status or "unknown"
        lead.consent_status = body.consent_status
        stopped = ""
        if body.consent_status == "opted_out":
            if lead.followup_due_at is not None:
                stopped = " (reminders stopped)"
            lead.followup_due_at = None
            jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
        if old_consent != body.consent_status:
            add_activity(lead, "Consent updated", f"{old_consent} → {body.consent_status}{stopped}")
        s.commit()
        return _lead_dict_with_suppression(s, lead)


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
def send_second(lead_id: int, draft: Draft, request: Request, user: User = Depends(require_user)):
    """Approve and send the second follow-up according to EMAIL_MODE (simulated, test, or live)."""
    with Session() as s:
        lead = find(s, lead_id, user.id)
        result = _dispatch_approved_email(s, user, lead, draft.subject, draft.body, request, sequence=2)
        now = datetime.now(timezone.utc)
        lead.second_email_subject = draft.subject
        lead.second_email_body = draft.body
        lead.second_sent_at = now
        lead.followup_due_at = None
        jobs.cancel_pending(s, user.id, lead.id, "process_reminder")
        if result.simulated:
            add_activity(lead, "Approved (simulated)", "Second follow-up approved and sent (simulated)", at=now)
        else:
            add_activity(
                lead,
                f"Sent ({result.mode})",
                f"Second follow-up approved and sent via {result.provider} ({result.mode})",
                at=now,
            )
        s.commit()
        out = _lead_dict_with_suppression(s, lead)
        out["send_mode"] = result.mode
        return out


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


def _unsubscribe_page(title: str, body_html: str) -> str:
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)} — CloseLine</title>"
        "<style>body{font-family:system-ui,-apple-system,sans-serif;background:#121212;color:#f5f5f5;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:16px;}"
        ".card{max-width:440px;width:100%;background:#1a1a1a;border:1px solid #2c2c2c;border-radius:16px;padding:28px;}"
        "h1{margin:0 0 12px;font-size:20px;}p{color:#b3b3b3;line-height:1.5;font-size:14px;}"
        "button{background:#f5f5f5;color:#121212;border:none;border-radius:10px;padding:10px 18px;"
        "font-weight:600;cursor:pointer;font-size:14px;}</style></head>"
        f"<body><main class='card'><h1>{html.escape(title)}</h1>{body_html}</main></body></html>"
    )


@app.get("/unsubscribe")
def unsubscribe_page(request: Request, token: str = ""):
    rate_limiter.check("unsubscribe", client_ip(request), env_int("RATE_LIMIT_UNSUBSCRIBE", 30))
    data, err = verify_unsubscribe_token(token)
    if err == "expired":
        return HTMLResponse(
            _unsubscribe_page(
                "Unsubscribe link expired",
                "<p>This unsubscribe link has expired. Please reply to the sender to opt out.</p>",
            ),
            status_code=410,
        )
    if err or not data:
        return HTMLResponse(
            _unsubscribe_page(
                "Invalid unsubscribe link",
                "<p>This unsubscribe link is invalid or tampered with.</p>",
            ),
            status_code=400,
        )
    safe_email = html.escape(data["email"])
    safe_token = html.escape(token, quote=True)
    return HTMLResponse(
        _unsubscribe_page(
            "Unsubscribe",
            f"<p>Confirm you want to stop future emails to <strong>{safe_email}</strong>.</p>"
            "<form method='post' action='/unsubscribe'>"
            f"<input type='hidden' name='token' value='{safe_token}'>"
            "<button type='submit'>Confirm unsubscribe</button>"
            "</form>",
        ),
        status_code=200,
    )


@app.post("/unsubscribe")
async def unsubscribe_confirm(request: Request, token: str = ""):
    rate_limiter.check("unsubscribe", client_ip(request), env_int("RATE_LIMIT_UNSUBSCRIBE", 30))
    form_token = ""
    if not token:
        try:
            form = await request.form()
            form_token = str(form.get("token") or "")
        except Exception:
            form_token = ""
    raw_token = (token or form_token).strip()
    data, err = verify_unsubscribe_token(raw_token)
    if err == "expired":
        return HTMLResponse(
            _unsubscribe_page(
                "Unsubscribe link expired",
                "<p>This unsubscribe link has expired. Please reply to the sender to opt out.</p>",
            ),
            status_code=410,
        )
    if err or not data:
        return HTMLResponse(
            _unsubscribe_page(
                "Invalid unsubscribe link",
                "<p>This unsubscribe link is invalid or tampered with.</p>",
            ),
            status_code=400,
        )

    uid = data["uid"]
    email = data["email"]
    now = datetime.now(timezone.utc)
    with Session() as s:
        _add_suppression(s, uid, email, reason="unsubscribe", detail="Unsubscribed via signed link")
        matching = (
            s.query(Lead)
            .filter(Lead.owner_id == uid, func.lower(Lead.email) == email)
            .all()
        )
        for lead in matching:
            already_opted_out = (lead.consent_status or "unknown") == "opted_out"
            lead.consent_status = "opted_out"
            lead.followup_due_at = None
            jobs.cancel_pending(s, uid, lead.id, "process_reminder")
            if not already_opted_out:
                add_activity(lead, "Unsubscribed", "Opted out via unsubscribe link", at=now)
        s.commit()

    safe_email = html.escape(email)
    return HTMLResponse(
        _unsubscribe_page(
            "You are unsubscribed",
            f"<p><strong>{safe_email}</strong> has been added to the suppression list and will not receive further emails.</p>",
        ),
        status_code=200,
    )


@app.post("/api/webhooks/email/brevo")
async def brevo_webhook(request: Request):
    rate_limiter.check("email_webhook", client_ip(request), env_int("RATE_LIMIT_EMAIL_WEBHOOK", 120))
    if not email_provider.get_webhook_secret():
        raise HTTPException(503, "Email webhook endpoint is disabled until EMAIL_WEBHOOK_SECRET is set.")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Webhook payload too large.")
    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Webhook payload too large.")
    sig = request.headers.get("X-CloseLine-Signature") or request.headers.get("X-Brevo-Signature")
    if not email_provider.verify_webhook_signature(raw_body, sig):
        raise HTTPException(401, "Invalid webhook signature.")
    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(400, "Invalid JSON payload.")

    events = parsed if isinstance(parsed, list) else [parsed] if isinstance(parsed, dict) else []
    processed = 0
    now = datetime.now(timezone.utc)
    with Session() as s:
        for ev in events:
            if not isinstance(ev, dict):
                continue
            event_type = str(ev.get("event") or "").strip().lower()
            msg_id = str(ev.get("message-id") or ev.get("messageId") or ev.get("message_id") or "").strip()
            recip = str(ev.get("email") or "").strip().lower()
            send_row = None
            if msg_id:
                q = s.query(EmailSend).filter(EmailSend.message_id == msg_id)
                if recip:
                    q = q.filter(EmailSend.recipient_email == recip)
                send_row = q.order_by(EmailSend.id.desc()).first()
            elif recip:
                send_row = (
                    s.query(EmailSend)
                    .filter(EmailSend.recipient_email == recip)
                    .order_by(EmailSend.id.desc())
                    .first()
                )
            if send_row is None:
                continue
            lead = (
                s.query(Lead)
                .filter(Lead.id == send_row.lead_id, Lead.owner_id == send_row.owner_id)
                .first()
            )
            if not lead:
                continue
            if event_type == "delivered":
                if send_row.status == "sent":
                    send_row.status = "delivered"
                    add_activity(lead, "Email delivered", "Delivery confirmed by provider webhook", at=now)
                    processed += 1
            elif event_type in ("hard_bounce", "soft_bounce", "blocked", "invalid_email", "spam", "unsubscribed"):
                was_already_suppressed_event = send_row.status in ("bounced", "unsubscribed")
                send_row.status = "unsubscribed" if event_type == "unsubscribed" else "bounced"
                target_email = recip or send_row.recipient_email
                _add_suppression(
                    s,
                    send_row.owner_id,
                    target_email,
                    reason=event_type,
                    detail=f"Brevo webhook: {event_type}",
                )
                if event_type in ("unsubscribed", "spam"):
                    lead.consent_status = "opted_out"
                lead.followup_due_at = None
                jobs.cancel_pending(s, send_row.owner_id, lead.id, "process_reminder")
                if not was_already_suppressed_event:
                    if event_type == "unsubscribed":
                        add_activity(lead, "Unsubscribed", "Unsubscribed via provider webhook", at=now)
                    else:
                        add_activity(
                            lead,
                            "Email bounced",
                            f"Delivery failed ({event_type}); address added to suppression list",
                            at=now,
                        )
                    processed += 1
        s.commit()
    return {"processed": processed}


@app.post("/api/demo/reset")
def reset_demo(request: Request, user: User = Depends(require_user)):
    """Clears only the logged-in user's leads and re-seeds 25 synthetic demo leads for them."""
    rate_limiter.check("demo_reset", f"{user.id}:{client_ip(request)}", env_int("RATE_LIMIT_DEMO_RESET", 10))
    with Session() as s:
        s.query(EmailSend).filter(EmailSend.owner_id == user.id).delete()
        s.query(Job).filter(Job.owner_id == user.id).delete()
        s.query(Lead).filter(Lead.owner_id == user.id).delete()
        s.commit()
    seed_demo_leads(owner_id=user.id)
    with Session() as s:
        count = s.query(Lead).filter(Lead.owner_id == user.id).count()
    return {"reset": True, "count": count}
