from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, ForeignKey
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import relationship
from uuid import uuid4

from backend.database import Base


class ResumeEvent(Base):
    __tablename__ = 'resume_events'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    resume_id = Column(String, ForeignKey('resumes.id'), nullable=False, index=True)
    event_type = Column(String, nullable=False)  # uploaded, renamed, active, deleted, process, score, apply, screenshot, status
    message = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    resume = relationship('ResumeStore', back_populates='events')