from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Text, ForeignKey
from sqlalchemy.dialects.sqlite import JSON
from backend.database import Base
from uuid import uuid4
from sqlalchemy.orm import relationship

class ApplyLog(Base):
    __tablename__ = 'apply_logs'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    job_id = Column(String, ForeignKey("jobs.id"))

    job = relationship('Job', back_populates='apply_logs')

    attempt_number = Column(Integer)
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)

    status = Column(String)  # success, failed, captcha, partial
    steps_completed = Column(JSON)
    failure_step = Column(String, nullable=True)
    failure_reason = Column(Text, nullable=True)

    form_answers = Column(JSON)
