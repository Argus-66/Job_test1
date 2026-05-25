#!/usr/bin/env python3
"""Clear previous data, search RemoteOK for Data Engineer roles, import, score, and force-submit.

Runs inside the project's venv. This performs visible automation using your Chrome profile
and will click submit when possible (force submit enabled).
"""
import asyncio
import os
import sys
import httpx

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, repo_root)

from backend.config import config


async def fetch_remoteok_jobs(limit=50):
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
        jobs.append({
            "title": title,
            "company": company,
            "url": url,
            "platform": "remoteok",
            "work_mode": "remote",
            "location": item.get("location") or "Remote",
            "description_raw": (item.get("description") or "")[:1000],
            "required_skills": tags,
            "experience_level": "mid",
        })
    return jobs


async def main():
    # Ensure repo import path
    from backend.database import AsyncSessionLocal
    from backend.services.job_pipeline import import_jobs, score_active_resume_jobs, apply_ready_jobs

    print("Clearing existing jobs, apply_logs, screenshots, and filesystem artifacts...")
    db = os.path.join(repo_root, "backend/data/db/autoapply.db")
    if os.path.exists(db):
        import sqlite3
        conn = sqlite3.connect(db)
        cur = conn.cursor()
        cur.executescript("DELETE FROM apply_logs; DELETE FROM screenshots; DELETE FROM jobs; VACUUM;")
        conn.commit()
        conn.close()

    # Remove screenshots
    ssdir = os.path.join(repo_root, "data/screenshots")
    if os.path.isdir(ssdir):
        for f in os.listdir(ssdir):
            try:
                os.remove(os.path.join(ssdir, f))
            except Exception:
                pass

    # Fetch RemoteOK and filter for Data Engineer
    print("Fetching RemoteOK and filtering for Data Engineer...")
    jobs = await fetch_remoteok_jobs(100)
    filtered = [j for j in jobs if "data engineer" in j["title"].lower() or ("data" in j["title"].lower() and "engineer" in j["title"].lower())]
    print(f"Found {len(filtered)} data-engineer-like jobs; importing...")
    if not filtered:
        print("No data-engineer jobs found on RemoteOK. Exiting.")
        return
    created = await import_jobs(filtered)
    print("Imported job ids:", created)

    # Score and apply
    print("Scoring jobs for active resume...")
    scored = await score_active_resume_jobs(limit=20)
    print(f"Scored {len(scored)} jobs")

    print("Enabling force-submit and running apply-ready...")
    config.automation_force_submit = True
    applied = await apply_ready_jobs(limit=20)
    print("Apply-ready results:")
    for a in applied:
        print(a)


if __name__ == '__main__':
    asyncio.run(main())
