import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, Column, ForeignKey, Integer, String, Text, JSON, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker
from .scoring import next_action, score_breakdown, score_gap
from .followup import check_draft_safety

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///closeline.db"), connect_args={"check_same_thread": False})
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
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def public_dict(self, daily_limit: int) -> dict:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        used = self.ai_drafts_today if self.ai_drafts_date == today else 0
        return {
            "id": self.id,
            "email": self.email,
            "api_key_prefix": self.api_key_prefix,
            "daily_ai_drafts_used": used,
            "daily_ai_draft_limit": daily_limit,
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
    activities = Column(JSON)

    def dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        for col in ("created_at", "first_sent_at", "followup_due_at", "second_sent_at"):
            d[col] = _iso(getattr(self, col))
        d["stage"] = self.stage or "New"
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
