from typing import List, Optional, Any
from pydantic import BaseModel, Field


class JobItem(BaseModel):
    title: Optional[str]
    company: Optional[str]
    start: Optional[str]
    end: Optional[str]
    summary: Optional[str]


class ResumeParsed(BaseModel):
    name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    location: Optional[str]
    skills: List[str] = Field(default_factory=list)
    experience_years: Optional[float]
    summary: Optional[str]
    education: List[Any] = Field(default_factory=list)
    jobs: List[JobItem] = Field(default_factory=list)

    class Config:
        # allow arbitrary types for flexible fields
        arbitrary_types_allowed = True
