import os
from datetime import datetime, timezone
from sqlalchemy import (
    create_engine,
    inspect,
    text,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, sessionmaker
from .scoring import next_action, score_breakdown, score_gap
from .followup import check_draft_safety


def normalize_database_url(raw: str | None) -> str:
    url = (raw or "").strip()
    if not url:
        return "sqlite:///closeline.db"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL"))
engine = (
    create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    if DATABASE_URL.startswith("sqlite")
    else create_engine(DATABASE_URL, pool_pre_ping=True)
)
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()

def _iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(254), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    api_key_hash = Column(String(64), unique=True, index=True)
    api_key_prefix = Column(String(16))
    ai_drafts_date = Column(String(10))
    ai_drafts_today = Column(Integer, default=0, nullable=False)
    emails_sent_date = Column(String(10))
    emails_sent_today = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def public_dict(self, daily_limit: int, daily_send_limit: int = 50) -> dict:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        used = self.ai_drafts_today if self.ai_drafts_date == today else 0
        sends_used = self.emails_sent_today if self.emails_sent_date == today else 0
        return {
            "id": self.id,
            "email": self.email,
            "api_key_prefix": self.api_key_prefix,
            "daily_ai_drafts_used": used,
            "daily_ai_draft_limit": daily_limit,
            "daily_email_sends_used": sends_used,
            "daily_email_send_limit": daily_send_limit,
            "created_at": _iso(self.created_at),
        }


class Lead(Base):
    __tablename__ = "leads"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True)
    full_name, email, company_name, industry, job_title, lead_source = (Column(String) for _ in range(6))
    company_size, website_visits, pricing_page_views, last_active_days, score = (Column(Integer) for _ in range(5))
    tier = Column(String)
    score_reasons = Column(JSON)
    generated_email_subject, generated_email_body = Column(Text), Column(Text)
    draft_source = Column(String)
    status = Column(String, default="new")
    stage = Column(String, default="New", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    first_sent_at = Column(DateTime(timezone=True))
    followup_due_at = Column(DateTime(timezone=True))
    second_email_subject, second_email_body = Column(Text), Column(Text)
    second_draft_source = Column(String)
    second_sent_at = Column(DateTime(timezone=True))
    outcome = Column(String(16))
    outcome_reason = Column(Text)
    closed_at = Column(DateTime(timezone=True))
    is_synthetic = Column(Boolean, default=False, nullable=False)
    consent_status = Column(String(16), default="unknown", nullable=False)
    last_message_id = Column(String(255), index=True)
    activities = Column(JSON)

    def dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        for col in ("created_at", "first_sent_at", "followup_due_at", "second_sent_at", "closed_at"):
            d[col] = _iso(getattr(self, col))
        d["stage"] = self.stage or "New"
        d["is_synthetic"] = bool(self.is_synthetic)
        d["consent_status"] = self.consent_status or "unknown"
        due_dt = self.followup_due_at
        if due_dt is not None and due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=timezone.utc)
        d["followup_due"] = bool(
            due_dt is not None
            and self.second_sent_at is None
            and d["stage"] not in ("Qualified", "Closed")
            and due_dt <= datetime.now(timezone.utc)
        )
        b = score_breakdown(d)
        d["fit_score"] = b["fit_score"]
        d["intent_score"] = b["intent_score"]
        d["fit_reasons"] = b["fit_reasons"]
        d["intent_reasons"] = b["intent_reasons"]
        d["next_action"] = next_action(self.tier)
        d["score_gap"] = score_gap(d)
        d["draft_flags"] = check_draft_safety(self.generated_email_subject, self.generated_email_body) if self.generated_email_body else []
        d["second_draft_flags"] = check_draft_safety(self.second_email_subject, self.second_email_body) if self.second_email_body else []
        timeline = list(self.activities or [])
        if not timeline:
            created_iso = d["created_at"]
            timeline = [
                {"event": "Captured", "detail": f"Lead captured via {self.lead_source or 'web'}", "at": created_iso},
                {"event": "Scored", "detail": f"{self.score}/100 ({self.tier}) · {d['next_action']}", "at": created_iso},
            ]
            if self.generated_email_body:
                timeline.append({"event": "Drafted", "detail": f"First draft prepared ({self.draft_source or 'template'})", "at": created_iso})
            if self.status == "sent":
                timeline.append({"event": "Approved (simulated)", "detail": "First follow-up approved and sent (simulated)", "at": d["first_sent_at"] or created_iso})
        if d["followup_due"] and not any(item.get("event") == "Follow-up due" for item in timeline):
            timeline.append({"event": "Follow-up due", "detail": "Second follow-up reminder is due", "at": d["followup_due_at"]})
        d["activities"] = timeline
        return d


class Job(Base):
    __tablename__ = "jobs"
    id = Column(Integer, primary_key=True)
    type = Column(String(40), nullable=False, index=True)
    payload = Column(JSON, nullable=False, default=dict)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    lead_id = Column(Integer, index=True)
    status = Column(String(16), nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    run_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_error = Column(Text)
    locked_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def public_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "lead_id": self.lead_id,
            "run_at": _iso(self.run_at),
            "last_error": self.last_error,
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }


class Suppression(Base):
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("owner_id", "email", name="uq_suppressions_owner_email"),)
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    email = Column(String(254), index=True, nullable=False)
    reason = Column(String(32), nullable=False)
    detail = Column(Text)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def public_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "reason": self.reason,
            "detail": self.detail,
            "created_at": _iso(self.created_at),
        }


class EmailSend(Base):
    __tablename__ = "email_sends"
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    lead_id = Column(Integer, ForeignKey("leads.id"), index=True, nullable=False)
    recipient_email = Column(String(254), index=True, nullable=False)
    subject = Column(String(300))
    message_id = Column(String(255), index=True)
    provider = Column(String(32), nullable=False)
    mode = Column(String(16), nullable=False)
    sequence = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, default="sent")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def public_dict(self) -> dict:
        return {
            "id": self.id,
            "lead_id": self.lead_id,
            "recipient_email": self.recipient_email,
            "subject": self.subject or "",
            "provider": self.provider,
            "mode": self.mode,
            "sequence": self.sequence,
            "status": self.status,
            "created_at": _iso(self.created_at),
        }


def init_db(target_engine=None) -> None:
    """Create tables safely and apply idempotent column migrations for SQLite or PostgreSQL."""
    eng = target_engine or engine
    Base.metadata.create_all(eng, checkfirst=True)
    is_pg = eng.dialect.name == "postgresql"
    dt_type = "TIMESTAMPTZ" if is_pg else "DATETIME"
    lead_migrations = {
        "owner_id": "INTEGER",
        "draft_source": "VARCHAR",
        "stage": "VARCHAR DEFAULT 'New'",
        "first_sent_at": dt_type,
        "followup_due_at": dt_type,
        "second_email_subject": "TEXT",
        "second_email_body": "TEXT",
        "second_draft_source": "VARCHAR",
        "second_sent_at": dt_type,
        "outcome": "VARCHAR(16)",
        "outcome_reason": "TEXT",
        "closed_at": dt_type,
        "is_synthetic": "BOOLEAN DEFAULT FALSE" if is_pg else "BOOLEAN DEFAULT 0",
        "consent_status": "VARCHAR(16) DEFAULT 'unknown'",
        "last_message_id": "VARCHAR(255)",
        "activities": "JSON",
    }
    user_migrations = {
        "emails_sent_date": "VARCHAR(10)",
        "emails_sent_today": "INTEGER DEFAULT 0",
    }
    with eng.begin() as conn:
        existing_leads = {col["name"] for col in inspect(conn).get_columns("leads")}
        for col, col_type in lead_migrations.items():
            if col not in existing_leads:
                if is_pg:
                    conn.execute(text(f"ALTER TABLE leads ADD COLUMN IF NOT EXISTS {col} {col_type}"))
                else:
                    conn.execute(text(f"ALTER TABLE leads ADD COLUMN {col} {col_type}"))
        conn.execute(text("UPDATE leads SET stage = 'New' WHERE stage IS NULL"))
        conn.execute(
            text(
                "UPDATE leads SET is_synthetic = FALSE WHERE is_synthetic IS NULL"
                if is_pg
                else "UPDATE leads SET is_synthetic = 0 WHERE is_synthetic IS NULL"
            )
        )
        conn.execute(text("UPDATE leads SET consent_status = 'unknown' WHERE consent_status IS NULL"))

        if inspect(conn).has_table("users"):
            existing_users = {col["name"] for col in inspect(conn).get_columns("users")}
            for col, col_type in user_migrations.items():
                if col not in existing_users:
                    if is_pg:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col} {col_type}"))
                    else:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {col_type}"))
            conn.execute(text("UPDATE users SET emails_sent_today = 0 WHERE emails_sent_today IS NULL"))

        if inspect(conn).has_table("email_sends"):
            existing_sends = {col["name"] for col in inspect(conn).get_columns("email_sends")}
            if "subject" not in existing_sends:
                if is_pg:
                    conn.execute(text("ALTER TABLE email_sends ADD COLUMN IF NOT EXISTS subject VARCHAR(300)"))
                else:
                    conn.execute(text("ALTER TABLE email_sends ADD COLUMN subject VARCHAR(300)"))
