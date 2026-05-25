#!/usr/bin/env python3
"""Autonomously search RemoteOK for jobs matching the active resume keywords plus data/engineer terms,
import them, score, and force-apply (visible, paused).

This script is aggressive: it will perform visible submissions using your Chrome profile and
will treat clicks as submits when forced. Use only when you expect live submissions.
"""
import asyncio
import os
import sys
import httpx
import re

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, repo_root)


async def fetch_remoteok(limit=200):
    url = "https://remoteok.com/api"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(url, headers={"User-Agent": "AutoApplyBot/1.0"})
        r.raise_for_status()
        data = r.json()
    jobs = []
    for item in data[1:limit+1]:
        if not item.get("position"):
            continue
        title = item.get("position")
        company = item.get("company") or "RemoteOK"
        url = item.get("url") or item.get("apply_url") or item.get("path")
        if url and url.startswith("/"):
            url = f"https://remoteok.com{url}"
        tags = item.get("tags") or []
        description = (item.get("description") or "")
        jobs.append({
            "title": title,
            "company": company,
            "url": url,
            "platform": "remoteok",
            "work_mode": "remote",
            "location": item.get("location") or "Remote",
            "description_raw": description[:1000],
            "required_skills": tags,
            "experience_level": "mid",
        })
    return jobs


def extract_resume_keywords(resume):
    keys = set()
    # skills list
    for s in (resume.get("skills") or []):
        keys.add(str(s).lower())
    parsed = resume.get("parsed") or {}
    for t in (parsed.get("tags") or []):
        keys.add(str(t).lower().replace('_', ' '))
    for f in [parsed.get("primary_role"), parsed.get("summary"), resume.get("name")]:
        if isinstance(f, str):
            for tok in re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{1,}", f.lower()):
                keys.add(tok)
    # remove short tokens
    return {k for k in keys if len(k) > 2}


def is_strict_engineering_match(job: dict, keywords: set[str]) -> bool:
    title = (job.get("title") or "").lower()
    desc = (job.get("description_raw") or "").lower()
    tags = " ".join(job.get("required_skills") or []).lower()
    haystack = f"{title} {desc} {tags}"

    # Hard exclude clearly non-engineering roles that were previously slipping through.
    blocked_terms = [
        "data entry",
        "entry clerk",
        "clerk",
        "assistant",
        "hr",
        "journalist",
        "designer",
        "recruiter",
        "writer",
        "sales",
        "marketing",
        "maintenance",
        "customer support",
    ]
    if any(term in haystack for term in blocked_terms):
        return False

    # Require explicit engineering-oriented phrases, not just the word "data".
    required_phrases = [
        "data engineer",
        "analytics engineer",
        "machine learning engineer",
        "ml engineer",
        "data platform engineer",
        "data infrastructure",
        "etl engineer",
        "data science engineer",
        "platform engineer",
        "backend engineer",
    ]

    # Also require a strong connection to the resume keywords.
    resume_hit = any(k in haystack for k in keywords if k not in {"data"})
    phrase_hit = any(phrase in haystack for phrase in required_phrases)
    engineer_hit = "engineer" in title and any(k in haystack for k in ["data", "ml", "analytics", "pipeline", "etl", "platform"])

    return resume_hit and (phrase_hit or engineer_hit)


async def main():
    from backend.database import AsyncSessionLocal
    from backend.models.resume import ResumeStore
    from backend.services.job_pipeline import import_jobs, score_active_resume_jobs, apply_ready_jobs

    print("Loading active resume from DB...")
    async with AsyncSessionLocal() as session:
        # pick most recently uploaded resume as active candidate
        from sqlalchemy import text
        res = await session.execute(text("SELECT id, file_path, parsed, skills, name FROM resumes ORDER BY uploaded_at DESC LIMIT 1"))
        row = res.fetchone()
        if not row:
            print("No resume found in DB. Upload one and mark active, then re-run.")
            return
        import json
        parsed_val = row[2] or {}
        if isinstance(parsed_val, str):
            try:
                parsed_val = json.loads(parsed_val)
            except Exception:
                parsed_val = {}
        resume = {"id": row[0], "file_path": row[1], "parsed": parsed_val or {}, "skills": row[3] or [], "name": row[4]}

    keywords = extract_resume_keywords(resume)
    print(f"Extracted keywords from resume: {sorted(list(keywords))}")

    print("Fetching RemoteOK jobs...")
    jobs = await fetch_remoteok(200)
    candidates = []
    for j in jobs:
        if is_strict_engineering_match(j, keywords):
            candidates.append(j)

    print(f"Found {len(candidates)} candidate jobs matching resume keywords + data/engineer terms")
    if not candidates:
        print("No matching jobs found on RemoteOK for your resume keywords.")
        return

    # Import and run pipeline
    created = await import_jobs(candidates[:50])
    print("Imported job ids:", created)
    print("Scoring against active resume...")
    scored = await score_active_resume_jobs(limit=50)
    print(f"Scored {len(scored)} jobs")
    print("Enabling force-submit and applying top scored candidate jobs directly...")
    from backend.config import config as _conf
    _conf.automation_force_submit = True
    # Apply the top 5 imported jobs even if below the normal threshold so we get a visible end-to-end run.
    from backend.database import AsyncSessionLocal
    from backend.models.job import Job
    from sqlalchemy import select, desc

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Job)
            .where(Job.url.like('%remoteok%'))
            .order_by(desc(Job.score_total), desc(Job.updated_at))
            .limit(5)
        )
        top_jobs = result.scalars().all()

    applied = []
    from backend.services.job_pipeline import apply_job_record
    for job in top_jobs:
        try:
            print(f"Applying top job: {job.id} -> {job.title}")
            res = await apply_job_record(job.id)
            applied.append(res)
            print(res)
        except Exception as exc:
            print(f"Apply error for {job.id}: {exc}")

    print("Apply results:")
    for a in applied:
        print(a)


if __name__ == '__main__':
    asyncio.run(main())
