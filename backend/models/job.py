import enum
from datetime import datetime
from sqlalchemy import Column, String, Text, Float, Integer, DateTime, Boolean, Enum
from sqlalchemy.dialects.sqlite import JSON
from backend.database import Base
from sqlalchemy.orm import relationship
from uuid import uuid4

class JobStatus(str, enum.Enum):
    DISCOVERED = "discovered"
    SCORED = "scored"
    QUEUED = "queued"
    REJECTED = "rejected"
    INTERVIEW = "interview"
    OFFER = "offer"
    FOLLOW_UP = "follow_up"
    WITHDRAWN = "withdrawn"
    EXCLUDED = "excluded"
    APPLYING = "applying"
    WAITING_CAPTCHA = "waiting_captcha"
    WAITING_HUMAN = "waiting_human"
    APPLIED = "applied"
    FAILED = "failed"
    PERMANENTLY_FAILED = "permanently_failed"
    SKIPPED = "skipped"

class Platform(str, enum.Enum):
    LINKEDIN = "linkedin"
    INDEED = "indeed"
    WELLFOUND = "wellfound"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    WORKDAY = "workday"
    GOOGLE = "google"
    GENERIC = "generic"

class WorkMode(str, enum.Enum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ON_SITE = "on_site"
    ANY = "any"

class Job(Base):
    __tablename__ = 'jobs'

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    fingerprint = Column(String(32), unique=True, index=True, nullable=False)

    title = Column(String, nullable=False)
    company = Column(String, nullable=False)
    url = Column(String, nullable=False)
    platform = Column(Enum(Platform), nullable=False)

    description_raw = Column(Text)
    description_parsed = Column(JSON)
    required_skills = Column(JSON)
    work_mode = Column(Enum(WorkMode))
    location = Column(String)
    experience_level = Column(String)
    salary_min = Column(Integer, nullable=True)
    salary_max = Column(Integer, nullable=True)

    score_total = Column(Float, nullable=True)
    score_semantic = Column(Float, nullable=True)
    score_skills = Column(Float, nullable=True)
    score_exp = Column(Float, nullable=True)
    llm_reasoning = Column(Text, nullable=True)

    status = Column(Enum(JobStatus), default=JobStatus.QUEUED)
    apply_attempt = Column(Integer, default=0)
    applied_at = Column(DateTime, nullable=True)
    failure_reason = Column(Text, nullable=True)

    recruiter_contacted = Column(Boolean, default=False)

    discovered_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    recruiter_contact = relationship(
        'RecruiterContact',
        back_populates='job',
        uselist=False,
        primaryjoin="Job.id==RecruiterContact.job_id",
        foreign_keys="RecruiterContact.job_id",
    )
    apply_logs = relationship('ApplyLog', back_populates='job')
    screenshots = relationship('Screenshot', back_populates='job')
    events = relationship('JobEvent', back_populates='job', cascade='all, delete-orphan')
