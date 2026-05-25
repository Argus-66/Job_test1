from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import aiofiles
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import desc, select, update

from backend.database import AsyncSessionLocal
from backend.models.resume import ResumeStore
from backend.models.resume_event import ResumeEvent
from backend.task_queue import enqueue, process_jobs
from backend.workers import capture_screenshot, process_resume_job, score_job, apply_job
from backend.services.job_pipeline import auto_run_active_resume
from backend.services.resume_parser import reparse_resume

router = APIRouter()
DATA_DIR = Path(__file__).resolve().parents[1].parent / "data"
RESUME_DIR = DATA_DIR / "resumes"
PROCESSING_DIR = DATA_DIR / "processing"
RESUME_DIR.mkdir(parents=True, exist_ok=True)
PROCESSING_DIR.mkdir(parents=True, exist_ok=True)


def _status_path(resume_id: str) -> Path:
    return PROCESSING_DIR / f"{resume_id}.json"


def _job_id_from_enqueue_result(job: Any) -> str | None:
    try:
        return getattr(job, "id", None) or getattr(job, "get_id", lambda: None)()
    except Exception:
        return job if isinstance(job, str) else None


async def _record_event(
    session,
    resume_id: str,
    event_type: str,
    message: str | None = None,
    payload: dict | None = None,
) -> None:
    session.add(
        ResumeEvent(
            resume_id=resume_id,
            event_type=event_type,
            message=message,
            payload=payload,
        )
    )
    await session.commit()


async def _get_resume_or_404(session, resume_id: str) -> ResumeStore:
    resume = await session.get(ResumeStore, resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


@router.post("/upload")
async def upload_resume(file: UploadFile = File(...)):
    if not file.filename.lower().endswith((".pdf", ".docx")):
        raise HTTPException(status_code=400, detail="Only PDF or DOCX files are supported")

    contents = await file.read()
    file_hash = hashlib.md5(contents).hexdigest()
    save_path = RESUME_DIR / f"{file_hash}_{file.filename}"

    async with aiofiles.open(save_path, "wb") as f:
        await f.write(contents)

    from backend.services.resume_parser import parse_and_store_resume

    try:
        result = await parse_and_store_resume(str(save_path), file_hash)
    except Exception as exc:
        return JSONResponse(
            {
                "filename": file.filename,
                "file_hash": file_hash,
                "saved_to": str(save_path),
                "error": str(exc),
            },
            status_code=500,
        )

    resume_id = result.get("id")
    async with AsyncSessionLocal() as session:
        await _record_event(
            session,
            resume_id,
            "uploaded",
            "Resume uploaded and parsed",
            {"filename": file.filename, "file_hash": file_hash, "saved_to": str(save_path)},
        )

    try:
        enqueue(process_resume_job, resume_id)
        enqueue(capture_screenshot, resume_id)
    except Exception:
        # If the queue is unavailable, the UI will still be able to run actions inline.
        pass

    return JSONResponse(
        {
            "filename": file.filename,
            "file_hash": file_hash,
            "saved_to": str(save_path),
            "resume_id": result.get("id"),
            "parsed": result.get("parsed"),
        }
    )


@router.post("/process-queue")
async def process_queue():
    try:
        processed = process_jobs()
        return JSONResponse({"processed": processed})
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.get("")
async def get_resume():
    files = sorted(RESUME_DIR.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise HTTPException(status_code=404, detail="No resumes uploaded")
    p = files[0]
    return JSONResponse({"path": str(p), "name": p.name})


@router.get("/list")
async def list_resumes():
    async with AsyncSessionLocal() as session:
        rows = await session.execute(select(ResumeStore).order_by(desc(ResumeStore.is_active), desc(ResumeStore.uploaded_at)))
        resumes = []
        for resume in rows.scalars().all():
            parsed = resume.parsed if isinstance(resume.parsed, dict) else {}
            resumes.append(
                {
                    "id": resume.id,
                    "file_path": resume.file_path,
                    "file_hash": resume.file_hash,
                    "name": resume.name,
                    "email": resume.email,
                    "parsed": resume.parsed,
                    "tags": parsed.get("tags") or [],
                    "primary_role": parsed.get("primary_role"),
                    "is_active": resume.is_active,
                    "uploaded_at": resume.uploaded_at.isoformat() if resume.uploaded_at else None,
                }
            )
        active = await session.execute(select(ResumeStore.id).where(ResumeStore.is_active.is_(True)).limit(1))
        active_id = active.scalar_one_or_none()
    return JSONResponse({"resumes": resumes, "active": active_id})


@router.post("/{resume_id}/tags")
async def set_resume_tags(resume_id: str, payload: dict):
    raw_tags = payload.get("tags") if isinstance(payload, dict) else None
    if raw_tags is None:
        raise HTTPException(status_code=400, detail="tags required")

    if isinstance(raw_tags, str):
        tags = [part.strip() for part in raw_tags.split(",") if part.strip()]
    elif isinstance(raw_tags, list):
        tags = [str(part).strip() for part in raw_tags if str(part).strip()]
    else:
        raise HTTPException(status_code=400, detail="tags must be a string or list")

    async with AsyncSessionLocal() as session:
        resume = await _get_resume_or_404(session, resume_id)
        parsed = dict(resume.parsed or {})
        parsed["tags"] = list(dict.fromkeys(tags))
        if not parsed.get("primary_role") and tags:
            parsed["primary_role"] = tags[0]
        resume.parsed = parsed
        await session.commit()
        await _record_event(session, resume_id, "tagged", "Resume tags updated", {"tags": parsed["tags"]})
    return JSONResponse({"id": resume_id, "tags": tags})


@router.get("/events")
async def list_events(limit: int = 100):
    async with AsyncSessionLocal() as session:
        rows = await session.execute(select(ResumeEvent).order_by(desc(ResumeEvent.created_at)).limit(limit))
        events = []
        for event in rows.scalars().all():
            events.append(
                {
                    "id": event.id,
                    "resume_id": event.resume_id,
                    "event_type": event.event_type,
                    "message": event.message,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat() if event.created_at else None,
                }
            )
    return JSONResponse({"events": events})


@router.get("/{resume_id}/events")
async def resume_events(resume_id: str, limit: int = 20):
    async with AsyncSessionLocal() as session:
        await _get_resume_or_404(session, resume_id)
        rows = await session.execute(
            select(ResumeEvent).where(ResumeEvent.resume_id == resume_id).order_by(desc(ResumeEvent.created_at)).limit(limit)
        )
        events = []
        for event in rows.scalars().all():
            events.append(
                {
                    "id": event.id,
                    "resume_id": event.resume_id,
                    "event_type": event.event_type,
                    "message": event.message,
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat() if event.created_at else None,
                }
            )
    return JSONResponse({"events": events})


@router.post("/{resume_id}/rename")
async def rename_resume(resume_id: str, payload: dict):
    new_name = payload.get("name")
    if not new_name:
        raise HTTPException(status_code=400, detail="name required")

    async with AsyncSessionLocal() as session:
        resume = await _get_resume_or_404(session, resume_id)
        resume.name = new_name
        await session.commit()
        await _record_event(session, resume_id, "renamed", f"Renamed to {new_name}", {"name": new_name})
    return JSONResponse({"id": resume_id, "name": new_name})


@router.post("/{resume_id}/reparse")
async def reparse_resume_route(resume_id: str):
    try:
        result = await reparse_resume(resume_id)
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "reparsed", "Resume reparsed from file")
        return JSONResponse(result)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{resume_id}/set-active")
async def set_active_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        resume = await _get_resume_or_404(session, resume_id)
        await session.execute(update(ResumeStore).values(is_active=False))
        resume.is_active = True
        await session.commit()
        await _record_event(session, resume_id, "set_active", "Marked as active resume")
    # Fire-and-forget so selecting a resume immediately starts job discovery/scoring/application.
    threading.Thread(
        target=lambda: asyncio.run(auto_run_active_resume(limit=12)),
        daemon=True,
    ).start()
    return JSONResponse({"active": resume_id})


@router.delete("/{resume_id}")
async def delete_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        resume = await _get_resume_or_404(session, resume_id)
        was_active = bool(resume.is_active)
        try:
            if resume.file_path and Path(resume.file_path).exists():
                Path(resume.file_path).unlink()
        except Exception:
            pass
        await _record_event(
            session,
            resume_id,
            "deleted",
            "Resume deleted",
            {"was_active": was_active, "file_path": resume.file_path},
        )
        await session.delete(resume)
        await session.commit()
    return JSONResponse({"deleted": resume_id})


@router.post("/{resume_id}/process")
async def process_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        await _get_resume_or_404(session, resume_id)
        await _record_event(session, resume_id, "process_requested", "Processing requested")

    status_path = _status_path(resume_id)

    try:
        job = enqueue(process_resume_job, resume_id)
        job_id = _job_id_from_enqueue_result(job)
        status_path.write_text(json.dumps({"status": "enqueued", "job_id": job_id, "time": datetime.utcnow().isoformat()}))
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "process_enqueued", "Processing enqueued", {"job_id": job_id})
        return JSONResponse({"enqueued": resume_id, "job_id": job_id})
    except Exception:
        def _runner(rid: str):
            try:
                status_path.write_text(json.dumps({"status": "running", "started_at": datetime.utcnow().isoformat()}))
                asyncio.run(_runner_record(rid, "process_running", "Processing started", None))
                process_resume_job(rid)
                status_path.write_text(json.dumps({"status": "done", "finished_at": datetime.utcnow().isoformat()}))
                asyncio.run(_runner_record(rid, "process_finished", "Processing finished", None))
            except Exception as exc:
                status_path.write_text(json.dumps({"status": "error", "error": str(exc), "time": datetime.utcnow().isoformat()}))
                asyncio.run(_runner_record(rid, "process_error", "Processing failed", {"error": str(exc)}))

        t = threading.Thread(target=_runner, args=(resume_id,), daemon=True)
        t.start()
        pseudo = f"local-{resume_id}-{int(datetime.utcnow().timestamp())}"
        status_path.write_text(json.dumps({"status": "running", "job_id": pseudo, "started_at": datetime.utcnow().isoformat()}))
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "process_started", "Processing started", {"job_id": pseudo, "mode": "thread"})
        return JSONResponse({"processing": resume_id, "job_id": pseudo})


async def _runner_record(resume_id: str, event_type: str, message: str, payload: dict | None):
    async with AsyncSessionLocal() as session:
        await _record_event(session, resume_id, event_type, message, payload)


@router.get("/{resume_id}/status")
async def resume_status(resume_id: str):
    status_path = _status_path(resume_id)
    if not status_path.exists():
        return JSONResponse({"status": "idle"})
    try:
        data = json.loads(status_path.read_text())
        return JSONResponse(data)
    except Exception:
        return JSONResponse({"status": "unknown"})


@router.get("/{resume_id}/logs")
async def resume_logs(resume_id: str, lines: int = 200, context: int = 3):
    log_path = Path("logs") / "backend.log"
    if not log_path.exists():
        return JSONResponse({"logs": []})
    try:
        data = log_path.read_text(errors="ignore").splitlines()
        indices = [i for i, line in enumerate(data) if resume_id in line]
        if not indices:
            return JSONResponse({"logs": []})
        selected = []
        for idx in indices:
            start = max(0, idx - context)
            end = min(len(data), idx + context + 1)
            selected.extend(data[start:end])
        dedup = []
        seen = set()
        for line in selected:
            if line not in seen:
                dedup.append(line)
                seen.add(line)
        return JSONResponse({"logs": dedup[-lines:]})
    except Exception:
        return JSONResponse({"logs": []})


@router.post("/{resume_id}/score")
async def score_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        await _get_resume_or_404(session, resume_id)
        await _record_event(session, resume_id, "score_requested", "Score requested")
    try:
        job = enqueue(score_job, resume_id)
        job_id = _job_id_from_enqueue_result(job)
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "score_enqueued", "Score enqueued", {"job_id": job_id})
        return JSONResponse({"enqueued_score": resume_id, "job_id": job_id})
    except Exception:
        try:
            score_job(resume_id)
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "score_done", "Scored inline")
            return JSONResponse({"scored": resume_id})
        except Exception as exc:
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "score_error", "Score failed", {"error": str(exc)})
            raise HTTPException(status_code=500, detail=str(exc))


@router.post("/{resume_id}/apply")
async def apply_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        await _get_resume_or_404(session, resume_id)
        await _record_event(session, resume_id, "apply_requested", "Apply requested")
    try:
        job = enqueue(apply_job, resume_id, resume_id)
        job_id = _job_id_from_enqueue_result(job)
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "apply_enqueued", "Apply enqueued", {"job_id": job_id})
        return JSONResponse({"enqueued_apply": resume_id, "job_id": job_id})
    except Exception:
        try:
            apply_job(resume_id, resume_id)
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "apply_done", "Applied inline")
            return JSONResponse({"applied": resume_id})
        except Exception as exc:
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "apply_error", "Apply failed", {"error": str(exc)})
            raise HTTPException(status_code=500, detail=str(exc))


@router.post("/{resume_id}/screenshot")
async def screenshot_resume(resume_id: str):
    async with AsyncSessionLocal() as session:
        await _get_resume_or_404(session, resume_id)
        await _record_event(session, resume_id, "screenshot_requested", "Screenshot requested")
    try:
        job = enqueue(capture_screenshot, resume_id)
        job_id = _job_id_from_enqueue_result(job)
        async with AsyncSessionLocal() as session:
            await _record_event(session, resume_id, "screenshot_enqueued", "Screenshot enqueued", {"job_id": job_id})
        return JSONResponse({"enqueued_screenshot": resume_id, "job_id": job_id})
    except Exception:
        try:
            capture_screenshot(resume_id)
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "screenshot_done", "Screenshot captured inline")
            return JSONResponse({"captured": resume_id})
        except Exception as exc:
            async with AsyncSessionLocal() as session:
                await _record_event(session, resume_id, "screenshot_error", "Screenshot failed", {"error": str(exc)})
            raise HTTPException(status_code=500, detail=str(exc))


@router.get("/job/{job_id}")
async def job_info(job_id: str):
    try:
        from rq.job import Job
        from backend.config import config
        import redis as _redis

        conn = _redis.from_url(config.redis_url)
        job = Job.fetch(job_id, connection=conn)
        return JSONResponse({"id": job.get_id(), "status": job.get_status(), "result": str(job.result)})
    except Exception:
        try:
            from backend.task_queue.mock_queue import get_job

            job = get_job(job_id)
            if not job:
                return JSONResponse({"id": job_id, "status": "unknown"})
            return JSONResponse(
                {
                    "id": job_id,
                    "status": job.get("status"),
                    "result": job.get("result"),
                    "error": job.get("error"),
                }
            )
        except Exception:
            return JSONResponse({"id": job_id, "status": "unknown"})


@router.get("/{resume_id}")
async def get_resume_by_id(resume_id: str):
    async with AsyncSessionLocal() as session:
        resume = await _get_resume_or_404(session, resume_id)
        return JSONResponse(
            {
                "id": resume.id,
                "file_path": resume.file_path,
                "file_hash": resume.file_hash,
                "parsed": resume.parsed,
                "name": resume.name,
                "is_active": resume.is_active,
                "uploaded_at": resume.uploaded_at.isoformat() if resume.uploaded_at else None,
            }
        )
