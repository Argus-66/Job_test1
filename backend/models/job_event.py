from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, ForeignKey
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import relationship
from uuid import uuid4

from backend.database import Base


class JobEvent(Base):
    __tablename__ = 'job_events'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    job_id = Column(String, ForeignKey('jobs.id'), nullable=False, index=True)
    event_type = Column(String, nullable=False)
    message = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    job = relationship('Job', back_populates='events')