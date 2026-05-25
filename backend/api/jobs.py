from __future__ import annotations

import threading
from datetime import datetime
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import desc, select

from backend.database import AsyncSessionLocal
from backend.models.job import Job, JobStatus
from backend.models.job_event import JobEvent
from backend.services.job_pipeline import (
    apply_job_record,
    apply_ready_jobs,
    auto_run_active_resume,
    discover_sample_jobs,
    get_job,
    get_job_events,
    import_jobs,
    list_jobs,
    score_active_resume_jobs,
    score_job_for_resume,
)

router = APIRouter()

TERMINAL_JOB_STATUSES = {
    JobStatus.APPLIED,
    JobStatus.REJECTED,
    JobStatus.INTERVIEW,
    JobStatus.OFFER,
    JobStatus.WITHDRAWN,
}


def _serialize_job(job: Job) -> dict:
    return {
        "id": job.id,
        "fingerprint": job.fingerprint,
        "title": job.title,
        "company": job.company,
        "url": job.url,
        "platform": job.platform.value if hasattr(job.platform, "value") else str(job.platform),
        "description_raw": job.description_raw,
        "required_skills": job.required_skills,
        "work_mode": job.work_mode.value if getattr(job, "work_mode", None) and hasattr(job.work_mode, "value") else (str(job.work_mode) if job.work_mode else None),
        "location": job.location,
        "experience_level": job.experience_level,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "score_total": job.score_total,
        "score_semantic": job.score_semantic,
        "score_skills": job.score_skills,
        "score_exp": job.score_exp,
        "llm_reasoning": job.llm_reasoning,
        "status": job.status.value if hasattr(job.status, "value") else str(job.status),
        "apply_attempt": job.apply_attempt,
        "applied_at": job.applied_at.isoformat() if job.applied_at else None,
        "failure_reason": job.failure_reason,
        "discovered_at": job.discovered_at.isoformat() if job.discovered_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }


@router.get("/list")
async def list_jobs_route(limit: int = 100):
    jobs = await list_jobs(limit=limit)
    active = None
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Job)
            .where(~Job.status.in_(list(TERMINAL_JOB_STATUSES)))
            .order_by(desc(Job.updated_at))
            .limit(1)
        )
        current_pipeline_job = result.scalars().first()
        if current_pipeline_job:
            active = current_pipeline_job.id
    return JSONResponse({"jobs": [_serialize_job(job) for job in jobs], "active": active})


@router.get("/summary")
async def jobs_summary():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Job))
        jobs = result.scalars().all()
        counts = {}
        for job in jobs:
            key = job.status.value if hasattr(job.status, "value") else str(job.status)
            counts[key] = counts.get(key, 0) + 1
    return JSONResponse({"counts": counts, "total": sum(counts.values())})


@router.get("/events")
async def jobs_events(limit: int = 100):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(JobEvent, Job.title, Job.company)
            .join(Job, Job.id == JobEvent.job_id)
            .order_by(desc(JobEvent.created_at))
            .limit(limit)
        )
        events = []
        for event, title, company in result.all():
            events.append(
                {
                    "id": event.id,
                    "job_id": event.job_id,
                    "job_title": title,
                    "company": company,
                    "event_type": event.event_type,
                    "message": event.message,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat() if event.created_at else None,
                }
            )
    return JSONResponse({"events": events})


@router.post("/import")
async def import_jobs_route(payload: dict):
    items = payload.get("jobs") if isinstance(payload, dict) else None
    if not items:
        if isinstance(payload, list):
            items = payload
        else:
            items = [payload]
    ids = await import_jobs(items)
    return JSONResponse({"imported": ids})


@router.post("/discover")
async def discover_jobs_route(limit: int = 10, remote_only: bool = False):
    ids = await discover_sample_jobs(limit=limit, remote_only=remote_only)
    return JSONResponse({"discovered": ids})


@router.post("/score-active")
async def score_active_route(limit: int = 50):
    try:
        scored = await score_active_resume_jobs(limit=limit)
        return JSONResponse({"scored": scored})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/apply-ready")
async def apply_ready_route(limit: int = 20):
    try:
        applied = await apply_ready_jobs(limit=limit)
        return JSONResponse({"applied": applied})
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/auto-run")
async def auto_run_route(limit: int = 20):
    try:
        result = await auto_run_active_resume(limit=limit)
        return JSONResponse(result)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{job_id}")
async def job_detail(job_id: str):
    async with AsyncSessionLocal() as session:
        job = await get_job(session, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return JSONResponse(_serialize_job(job))


@router.get("/{job_id}/events")
async def job_events(job_id: str, limit: int = 20):
    events = await get_job_events(job_id, limit=limit)
    return JSONResponse(
        {
            "events": [
                {
                    "id": event.id,
                    "job_id": event.job_id,
                    "event_type": event.event_type,
                    "message": event.message,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat() if event.created_at else None,
                }
                for event in events
            ]
        }
    )


@router.post("/{job_id}/score")
async def score_job_route(job_id: str):
    try:
        result = await score_job_for_resume(job_id)
        return JSONResponse(result)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{job_id}/apply")
async def apply_job_route(job_id: str):
    try:
        result = await apply_job_record(job_id)
        return JSONResponse(result)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{job_id}/status")
async def set_job_status(job_id: str, payload: dict):
    new_status = str(payload.get("status") or "").strip().lower()
    if not new_status:
        raise HTTPException(status_code=400, detail="status required")
    try:
        status = JobStatus(new_status)
    except Exception:
        raise HTTPException(status_code=400, detail="invalid status")

    async with AsyncSessionLocal() as session:
        job = await get_job(session, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        previous = job.status.value if hasattr(job.status, "value") else str(job.status)
        job.status = status
        if status == JobStatus.APPLIED and not job.applied_at:
            job.applied_at = datetime.utcnow()
        elif status != JobStatus.APPLIED:
            job.applied_at = None
        session.add(
            JobEvent(
                job_id=job.id,
                event_type="status_changed",
                message=f"Status changed from {previous} to {status.value}",
                payload={"from": previous, "to": status.value},
            )
        )
        await session.commit()
    return JSONResponse({"job_id": job_id, "status": status.value})
