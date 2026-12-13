import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, Column, Integer, String, Text, JSON, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker
from .scoring import next_action, score_breakdown

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///closeline.db"), connect_args={"check_same_thread": False})
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()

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
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    def dict(self):
        d = {c.name: getattr(self, c.name) for c in self.__table__.columns}
        if self.created_at is not None:
            dt = self.created_at
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            d["created_at"] = dt.isoformat()
        b = score_breakdown(d)
        d["fit_score"] = b["fit_score"]
        d["intent_score"] = b["intent_score"]
        d["fit_reasons"] = b["fit_reasons"]
        d["intent_reasons"] = b["intent_reasons"]
        d["next_action"] = next_action(self.tier)
        return d
