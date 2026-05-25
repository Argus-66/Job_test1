from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey
from backend.database import Base
from uuid import uuid4
from sqlalchemy.orm import relationship

class Screenshot(Base):
    __tablename__ = 'screenshots'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    job_id = Column(String, ForeignKey("jobs.id"))

    job = relationship('Job', back_populates='screenshots')

    file_path = Column(String)
    taken_at = Column(DateTime, default=datetime.utcnow)
    reason = Column(String)
