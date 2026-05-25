from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Text, Enum, ForeignKey
from sqlalchemy.dialects.sqlite import JSON
from backend.database import Base
from sqlalchemy.orm import relationship
from uuid import uuid4
import enum

class EmailStatus(str, enum.Enum):
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"
    NO_EMAIL_FOUND = "no_email_found"

class RecruiterContact(Base):
    __tablename__ = 'recruiter_contacts'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    job_id = Column(String, ForeignKey("jobs.id"))

    recruiter_name = Column(String)
    recruiter_title = Column(String)
    recruiter_linkedin = Column(String)
    recruiter_email = Column(String)

    email_subject = Column(String)
    email_body = Column(Text)

    status = Column(Enum(EmailStatus))
    sent_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)

    credits_remaining = Column(Integer, nullable=True)

    # relationship back to job is defined on Job side as uselist=False
    job = relationship('Job', back_populates='recruiter_contact')
