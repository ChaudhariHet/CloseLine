import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, Column, Integer, String, Text, JSON, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker
from .scoring import next_action, score_breakdown

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///closeline.db"), connect_args={"check_same_thread": False})
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()

def _iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()

class Lead(Base):
    __tablename__ = "leads"
    id = Column(Integer, primary_key=True)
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
        return d
