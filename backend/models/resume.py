from datetime import datetime
from sqlalchemy import Column, String, Text, Float, DateTime, Boolean
from sqlalchemy.dialects.sqlite import JSON
from backend.database import Base
from uuid import uuid4
from sqlalchemy.orm import relationship

class ResumeStore(Base):
    __tablename__ = 'resumes'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    file_path = Column(String, nullable=False)
    file_hash = Column(String, nullable=False)

    raw_text = Column(Text)
    parsed = Column(JSON)
    embedding = Column(JSON)

    name = Column(String)
    email = Column(String)
    phone = Column(String, nullable=True)
    location = Column(String, nullable=True)
    skills = Column(JSON)
    experience_years = Column(Float)

    is_active = Column(Boolean, default=False, nullable=False)

    uploaded_at = Column(DateTime, default=datetime.utcnow)

    events = relationship('ResumeEvent', back_populates='resume', cascade='all, delete-orphan')
