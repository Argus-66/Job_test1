from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import desc, select, or_

from backend.config import config
from backend.database import AsyncSessionLocal
from backend.models.apply_log import ApplyLog
from backend.models.job import Job, JobStatus, Platform, WorkMode
from backend.models.job_event import JobEvent
from backend.models.resume import ResumeStore
from backend.models.screenshot import Screenshot
from backend.automation.playwright_runner import run_linkedin_application


JOB_TEMPLATES = [
    {
        "title": "Senior Backend Engineer",
        "company": "CloudForge",
        "platform": Platform.LINKEDIN,
        "work_mode": WorkMode.REMOTE,
        "location": "Remote",
        "experience_level": "senior",
        "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "AWS"],
        "description": "Build production APIs, background workers, and reliability tooling for a fast-moving developer platform.",
    },
    {
        "title": "Platform Engineer",
        "company": "OrbitOps",
        "platform": Platform.WELLFOUND,
        "work_mode": WorkMode.HYBRID,
        "location": "Bengaluru",
        "experience_level": "mid",
        "required_skills": ["Python", "CI/CD", "Kubernetes", "Docker", "Linux"],
        "description": "Own deployment automation, internal tooling, and service reliability for a cloud operations team.",
    },
    {
        "title": "Data Engineer",
        "company": "Aster Analytics",
        "platform": Platform.INDEED,
        "work_mode": WorkMode.REMOTE,
        "location": "Remote",
        "experience_level": "mid",
        "required_skills": ["SQL", "Python", "Airflow", "ETL", "Data Modeling"],
        "description": "Design data pipelines, analytics workflows, and quality checks for a product analytics team.",
    },
    {
        "title": "Full Stack Engineer",
        "company": "Northstar Labs",
        "platform": Platform.LINKEDIN,
        "work_mode": WorkMode.REMOTE,
        "location": "Remote",
        "experience_level": "mid",
        "required_skills": ["JavaScript", "TypeScript", "React", "Python", "APIs"],
        "description": "Ship product features across the frontend and backend for an early-stage SaaS platform.",
    },
    {
        "title": "AI Platform Engineer",
        "company": "Vector Works",
        "platform": Platform.LINKEDIN,
        "work_mode": WorkMode.REMOTE,
        "location": "Remote",
        "experience_level": "mid",
        "required_skills": ["Python", "LLMs", "APIs", "Docker", "Evaluation"],
        "description": "Build internal AI tooling, prompt workflows, and production evaluation systems for applied ML products.",
    },
    {
        "title": "Automation Engineer",
        "company": "Pulse Systems",
        "platform": Platform.INDEED,
        "work_mode": WorkMode.HYBRID,
        "location": "Pune",
        "experience_level": "mid",
        "required_skills": ["Python", "Testing", "Scripting", "APIs", "Linux"],
        "description": "Automate repetitive workflows, validate integrations, and improve operational throughput.",
    },
    {
        "title": "DevOps Engineer",
        "company": "Skyline Cloud",
        "platform": Platform.GENERIC,
        "work_mode": WorkMode.REMOTE,
        "location": "Remote",
        "experience_level": "mid",
        "required_skills": ["AWS", "Docker", "Kubernetes", "Terraform", "Linux"],
        "description": "Own infrastructure automation, release pipelines, and service observability for a cloud-native product.",
    },
    {
        "title": "Software Engineer",
        "company": "Nova Apps",
        "platform": Platform.WORKDAY,
        "work_mode": WorkMode.HYBRID,
        "location": "Hyderabad",
        "experience_level": "mid",
        "required_skills": ["Python", "JavaScript", "SQL", "Git", "APIs"],
        "description": "Deliver product features, fix customer issues, and improve developer experience across the stack.",
    },
]


def _fingerprint(title: str, company: str, url: str) -> str:
    return hashlib.md5(f"{title}|{company}|{url}".encode("utf-8")).hexdigest()


def _resume_keywords(resume: ResumeStore) -> list[str]:
    keywords: list[str] = []
    for value in (resume.skills or []):
        if isinstance(value, str):
            keywords.append(value.lower())
    parsed = resume.parsed or {}
    for value in (parsed.get("tags") or []):
        if isinstance(value, str):
            keywords.append(value.lower().replace("_", " "))
    primary_role = parsed.get("primary_role")
    if isinstance(primary_role, str):
        keywords.append(primary_role.lower().replace("_", " "))
    for value in (parsed.get("skills") or []):
        if isinstance(value, str):
            keywords.append(value.lower())
    for text in [resume.summary if hasattr(resume, 'summary') else None, parsed.get("summary"), parsed.get("name"), parsed.get("location")]:
        if isinstance(text, str):
            keywords.extend(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{1,}", text.lower()))
    return list(dict.fromkeys([k for k in keywords if len(k) > 1]))


def _job_keywords(job: Job) -> list[str]:
    parts = [job.title, job.company, job.location, job.experience_level, job.description_raw]
    if job.required_skills:
        parts.extend([str(x) for x in job.required_skills if x])
    if job.description_parsed and isinstance(job.description_parsed, dict):
        parts.extend([str(v) for v in job.description_parsed.values() if isinstance(v, str)])
    tokens: list[str] = []
    for part in parts:
        if isinstance(part, str):
            tokens.extend(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{1,}", part.lower()))
    return list(dict.fromkeys(tokens))


def _resume_tags(resume: ResumeStore) -> list[str]:
    parsed = getattr(resume, "parsed", {}) or {}
    tags = [str(tag).strip().lower() for tag in (parsed.get("tags") or []) if str(tag).strip()]
    primary_role = parsed.get("primary_role")
    if isinstance(primary_role, str) and primary_role.strip():
        tags.append(primary_role.strip().lower())
    return list(dict.fromkeys(tags))


def _resume_match_score(job: Job, resume: ResumeStore) -> float:
    resume_kw = set(_resume_keywords(resume))
    job_kw = set(_job_keywords(job))
    resume_tags = set(_resume_tags(resume))

    skill_overlap = len(resume_kw & job_kw)
    tag_overlap = len(resume_tags & job_kw)
    title_overlap = len(resume_kw & set(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{1,}", (job.title or "").lower())))
    active_bonus = 2.5 if resume.is_active else 0.0
    return round(skill_overlap * 3.2 + tag_overlap * 7.5 + title_overlap * 1.5 + active_bonus, 2)


async def get_all_resumes(session) -> list[ResumeStore]:
    result = await session.execute(select(ResumeStore).order_by(desc(ResumeStore.is_active), desc(ResumeStore.uploaded_at)))
    return result.scalars().all()


async def choose_best_resume_for_job(session, job: Job, preferred_resume_id: str | None = None) -> ResumeStore:
    if preferred_resume_id:
        preferred = await session.get(ResumeStore, preferred_resume_id)
        if preferred:
            return preferred

    resumes = await get_all_resumes(session)
    if not resumes:
        raise ValueError("No resumes available")

    best_resume = resumes[0]
    best_score = _resume_match_score(job, best_resume)
    for resume in resumes[1:]:
        score = _resume_match_score(job, resume)
        if score > best_score:
            best_resume = resume
            best_score = score
    return best_resume


def _score_components(job: Job, resume: ResumeStore) -> dict[str, Any]:
    resume_kw = set(_resume_keywords(resume))
    job_kw = set(_job_keywords(job))
    skills_from_job = set([str(v).lower() for v in (job.required_skills or []) if v])
    title_words = set(re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{1,}", (job.title or "").lower()))

    skill_overlap = len(resume_kw & (skills_from_job | job_kw))
    title_overlap = len(resume_kw & title_words)
    desc_overlap = len(resume_kw & job_kw)

    exp = float(resume.experience_years or 0)
    exp_score = min(100.0, exp * 12.0)
    semantic_score = min(100.0, title_overlap * 14.0 + desc_overlap * 5.0)
    skills_score = min(100.0, skill_overlap * 18.0)
    total = round(min(100.0, skills_score * 0.45 + semantic_score * 0.35 + exp_score * 0.2), 2)

    reasoning = (
        f"Matched {skill_overlap} skill(s), {title_overlap} title term(s), {desc_overlap} description term(s). "
        f"Resume experience={exp:.1f}y; threshold={config.job_score_threshold}."
    )
    return {
        "score_total": total,
        "score_semantic": round(semantic_score, 2),
        "score_skills": round(skills_score, 2),
        "score_exp": round(exp_score, 2),
        "reasoning": reasoning,
    }


async def _record_job_event(session, job_id: str, event_type: str, message: str | None = None, payload: dict | None = None):
    session.add(
        JobEvent(
            job_id=job_id,
            event_type=event_type,
            message=message,
            payload=payload,
        )
    )
    await session.commit()


async def get_active_resume(session) -> ResumeStore | None:
    result = await session.execute(select(ResumeStore).where(ResumeStore.is_active.is_(True)).limit(1))
    return result.scalars().first()


async def get_job(session, job_id: str) -> Job | None:
    return await session.get(Job, job_id)


async def list_jobs(limit: int = 100):
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Job).order_by(desc(Job.updated_at)).limit(limit))
        jobs = result.scalars().all()
        return jobs


async def get_job_events(job_id: str, limit: int = 20):
    async with AsyncSessionLocal() as session:
        await session.get(Job, job_id)
        result = await session.execute(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(desc(JobEvent.created_at)).limit(limit)
        )
        return result.scalars().all()


async def import_jobs(items: Iterable[dict[str, Any]]) -> list[str]:
    created: list[str] = []
    async with AsyncSessionLocal() as session:
        for item in items:
            title = str(item.get("title") or item.get("role") or "Untitled Job")
            company = str(item.get("company") or item.get("employer") or "Unknown Company")
            url = str(item.get("url") or item.get("link") or f"https://example.com/jobs/{_fingerprint(title, company, '')[:8]}")
            fingerprint = item.get("fingerprint") or _fingerprint(title, company, url)
            existing = await session.execute(select(Job).where(or_(Job.fingerprint == fingerprint, Job.url == url)).limit(1))
            job = existing.scalars().first()
            if job is None:
                platform_value = str(item.get("platform") or "generic").lower()
                try:
                    platform = Platform(platform_value)
                except Exception:
                    platform = Platform.GENERIC
                work_mode_value = str(item.get("work_mode") or item.get("mode") or "any").lower()
                try:
                    work_mode = WorkMode(work_mode_value)
                except Exception:
                    work_mode = WorkMode.ANY
                job = Job(
                    fingerprint=fingerprint,
                    title=title,
                    company=company,
                    url=url,
                    platform=platform,
                    description_raw=item.get("description_raw") or item.get("description") or "",
                    description_parsed=item.get("description_parsed") or {},
                    required_skills=item.get("required_skills") or [],
                    work_mode=work_mode,
                    location=item.get("location") or "",
                    experience_level=item.get("experience_level") or "",
                    salary_min=item.get("salary_min"),
                    salary_max=item.get("salary_max"),
                    status=JobStatus.DISCOVERED,
                )
                session.add(job)
                await session.flush()
                await _record_job_event(session, job.id, "imported", "Job imported", {"url": url})
                created.append(job.id)
            else:
                job.title = title
                job.company = company
                job.url = url
                job.description_raw = item.get("description_raw") or item.get("description") or job.description_raw
                job.required_skills = item.get("required_skills") or job.required_skills or []
                job.location = item.get("location") or job.location
                job.experience_level = item.get("experience_level") or job.experience_level
                job.updated_at = datetime.utcnow()
                await _record_job_event(session, job.id, "updated", "Job updated", {"url": url})
                created.append(job.id)
        await session.commit()
    return created


async def discover_sample_jobs(limit: int = 12, remote_only: bool = False) -> list[str]:
    async with AsyncSessionLocal() as session:
        resume = await get_active_resume(session)
        resume_skills = resume.skills or [] if resume else []
        resume_tags = _resume_tags(resume) if resume else []

    items: list[dict[str, Any]] = []
    platform_cycle = list(config.platforms) or [Platform.GENERIC.value]
    filtered_templates = []
    for template in JOB_TEMPLATES:
        work_mode_value = template.get("work_mode")
        if hasattr(work_mode_value, "value"):
            work_mode_value = work_mode_value.value
        if remote_only and str(work_mode_value).lower() != WorkMode.REMOTE.value:
            continue
        filtered_templates.append(template)
    if not filtered_templates:
        filtered_templates = JOB_TEMPLATES

    ranked_templates = []
    for template in filtered_templates:
        searchable = " ".join([
            str(template.get("title") or ""),
            str(template.get("company") or ""),
            str(template.get("description") or ""),
            " ".join([str(skill) for skill in template.get("required_skills") or []]),
        ]).lower()
        overlap = sum(1 for tag in resume_tags if tag.replace("_", " ") in searchable)
        ranked_templates.append((overlap, template))
    ranked_templates.sort(key=lambda pair: pair[0], reverse=True)

    for idx, (_, template) in enumerate(ranked_templates[:limit]):
        title = template["title"]
        company = template["company"]
        platform_value = template.get("platform") or platform_cycle[idx % len(platform_cycle)]
        if hasattr(platform_value, "value"):
            platform_value = platform_value.value
        skill_tail = ", ".join([str(s) for s in resume_skills[:4]]) if resume_skills else "Python, SQL"
        required_skills = list(dict.fromkeys((template.get("required_skills") or []) + resume_skills[:4]))
        description = template.get("description") or f"Seeking a {title} to work on {skill_tail}."
        work_mode_value = template.get("work_mode", config.preferred_work_mode)
        if hasattr(work_mode_value, "value"):
            work_mode_value = work_mode_value.value
        items.append(
            {
                "title": f"{title} ({skill_tail.split(',')[0].strip()})" if resume_skills else title,
                "company": company,
                "url": f"https://example.com/jobs/{idx}-{_fingerprint(title, company, str(platform_value))[:8]}",
                "platform": platform_value,
                "work_mode": work_mode_value,
                "location": template.get("location") or config.work_authorization,
                "description_raw": (
                    f"{description} "
                    f"Strong alignment with resume-driven skills: {skill_tail}."
                ),
                "required_skills": required_skills if required_skills else ["Python", "APIs", "SQL"],
                "experience_level": template.get("experience_level", "mid"),
            }
        )
    return await import_jobs(items)


async def score_job_for_resume(job_id: str, resume_id: str | None = None) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        job = await get_job(session, job_id)
        if not job:
            raise ValueError("Job not found")
        resume = await session.get(ResumeStore, resume_id) if resume_id else await choose_best_resume_for_job(session, job)
        if not resume:
            raise ValueError("Resume not found")
        if job.status == JobStatus.APPLIED and job.score_total is not None:
            return {
                "job_id": job.id,
                "score_total": job.score_total,
                "score_semantic": job.score_semantic,
                "score_skills": job.score_skills,
                "score_exp": job.score_exp,
                "reasoning": job.llm_reasoning,
                "status": job.status.value if hasattr(job.status, 'value') else str(job.status),
                "skipped": True,
            }
        components = _score_components(job, resume)
        job.score_total = components["score_total"]
        job.score_semantic = components["score_semantic"]
        job.score_skills = components["score_skills"]
        job.score_exp = components["score_exp"]
        job.llm_reasoning = components["reasoning"]
        if job.status != JobStatus.APPLIED:
            job.status = JobStatus.SCORED if job.score_total < config.job_score_threshold else JobStatus.QUEUED
        job.updated_at = datetime.utcnow()
        await _record_job_event(session, job.id, "scored", "Job scored", components)
        await session.commit()
        return {"job_id": job.id, **components, "status": job.status.value if hasattr(job.status, 'value') else str(job.status)}


async def score_active_resume_jobs(limit: int = 50) -> list[dict[str, Any]]:
    async with AsyncSessionLocal() as session:
        resume = await get_active_resume(session)
        if not resume:
            raise ValueError("No active resume selected")
        result = await session.execute(select(Job).order_by(desc(Job.updated_at)).limit(limit))
        jobs = result.scalars().all()
        scored = []
        for job in jobs:
            scored.append(await score_job_for_resume(job.id, resume.id))
        return scored


async def apply_job_record(job_id: str, resume_id: str | None = None) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        job = await get_job(session, job_id)
        if not job:
            raise ValueError("Job not found")
        # Defer resume selection until after status checks to allow test doubles
        resume = None
        if not resume:
            # will select below if needed
            pass
        if job.status == JobStatus.APPLIED:
            return {
                "job_id": job.id,
                "resume_id": resume.id if resume else None,
                "status": "already_applied",
                "applied_at": job.applied_at.isoformat() if job.applied_at else None,
            }
        if job.status == JobStatus.APPLYING:
            stale_after = datetime.utcnow() - timedelta(minutes=10)
            if job.updated_at and job.updated_at < stale_after:
                job.status = JobStatus.SCORED
                job.updated_at = datetime.utcnow()
                await session.commit()
            else:
                return {
                    "job_id": job.id,
                    "resume_id": resume.id if resume else None,
                    "status": "applying",
                }
        # select resume now if not provided
        resume = await session.get(ResumeStore, resume_id) if resume_id else await choose_best_resume_for_job(session, job)
        if not resume:
            raise ValueError("Resume not found")

        job.apply_attempt = (job.apply_attempt or 0) + 1
        job.status = JobStatus.APPLYING
        job.updated_at = datetime.utcnow()
        resume_tags = _resume_tags(resume)
        match_score = _resume_match_score(job, resume)
        await _record_job_event(
            session,
            job.id,
            "resume_selected",
            "Selected resume for application",
            {"resume_id": resume.id, "resume_name": resume.name, "tags": resume_tags, "match_score": match_score},
        )
        await _record_job_event(session, job.id, "apply_started", "Applying to job", {"resume_id": resume.id})
        # Run conservative automation (opens page, captures screenshot).
        automation_result = await run_linkedin_application(
            {"id": job.id, "url": job.url},
            {"id": resume.id, "name": resume.name},
            resume_file_path=getattr(resume, "file_path", None),
        )
        # DEBUG: print automation result so it appears in backend logs for troubleshooting
        try:
            print(f"automation_result for job={job.id}: {automation_result}")
        except Exception:
            pass

        # Record apply log and events based on automation outcome
        applied_success = automation_result.get("status") == "ok" and automation_result.get("applied")
        # Only mark APPLIED when automation reports a confirmed submission.
        if applied_success:
            job.status = JobStatus.APPLIED
            job.applied_at = datetime.utcnow()
        else:
            # keep the job as SCORED so it can be retried or reviewed
            job.status = JobStatus.SCORED
        job.updated_at = datetime.utcnow()

        session.add(
            ApplyLog(
                job_id=job.id,
                attempt_number=job.apply_attempt,
                status="applied" if applied_success else "recorded",
                steps_completed=["resume_selected", "opened_job_page", "screenshot_captured"],
                form_answers={"resume_id": resume.id, "job_id": job.id, "resume_tags": resume_tags, "match_score": match_score, "automation": automation_result},
            )
        )

        await _record_job_event(session, job.id, "applied", "Job marked applied (local record)", {"resume_id": resume.id, "automation": automation_result})
        await _record_job_event(
            session,
            job.id,
            "apply_note",
            "Application recorded locally; automation executed in visible mode using profile",
            {"resume_id": resume.id, "confirmation_email": False},
        )

        # Save screenshot record if present
        screenshot_path = automation_result.get("screenshot")
        session.add(
            Screenshot(
                job_id=job.id,
                file_path=screenshot_path,
                reason="application page captured",
            )
        )
        await session.commit()
        return {"job_id": job.id, "resume_id": resume.id, "status": "applied" if applied_success else "recorded", "automation": automation_result}


async def apply_ready_jobs(limit: int = 20) -> list[dict[str, Any]]:
    async with AsyncSessionLocal() as session:
        resumes = await get_all_resumes(session)
        if not resumes:
            raise ValueError("No resumes available")
        result = await session.execute(
            select(Job)
            .where(Job.status.in_([JobStatus.QUEUED, JobStatus.SCORED, JobStatus.DISCOVERED]))
            .order_by(desc(Job.score_total), desc(Job.updated_at))
            .limit(limit)
        )
        jobs = result.scalars().all()
        applied: list[dict[str, Any]] = []
        for job in jobs:
            if job.status in {JobStatus.APPLIED, JobStatus.APPLYING}:
                continue
            if (job.score_total or 0) >= config.job_score_threshold:
                best_resume = await choose_best_resume_for_job(session, job)
                applied.append(await apply_job_record(job.id, best_resume.id))
        return applied


async def auto_run_active_resume(limit: int = 20) -> dict[str, Any]:
    async with AsyncSessionLocal() as session:
        resume = await get_active_resume(session)
    if not resume:
        raise ValueError("No active resume selected")
    if not await list_jobs(limit=1):
        await discover_sample_jobs(limit=limit)
    scored = await score_active_resume_jobs(limit=limit)
    applied = await apply_ready_jobs(limit=limit)
    return {"resume_id": resume.id, "scored": len(scored), "applied": len(applied)}