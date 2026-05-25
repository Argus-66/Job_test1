#!/usr/bin/env python3
"""Search RemoteOK for engineer roles related to data/ML/analytics, import, score, and force-apply.
"""
import asyncio
import os
import sys
import httpx

repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, repo_root)

from backend.config import config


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


def matches_engineer_data(job: dict) -> bool:
    t = job.get("title", "").lower()
    d = (job.get("description_raw") or "").lower()
    tags = " ".join(job.get("required_skills") or []).lower()
    if "engineer" not in t:
        return False
    # require one of these data-related keywords
    for kw in ["data", "ml", "machine learning", "etl", "analytics", "pipeline", "mlops"]:
        if kw in t or kw in d or kw in tags:
            return True
    return False


async def main():
    from backend.services.job_pipeline import import_jobs, score_active_resume_jobs, apply_ready_jobs

    print("Fetching RemoteOK (broad)...")
    jobs = await fetch_remoteok(200)
    filtered = [j for j in jobs if matches_engineer_data(j)]
    print(f"Found {len(filtered)} engineer/data-ish jobs; importing up to 50...")
    if not filtered:
        print("No matches found.")
        return
    created = await import_jobs(filtered[:50])
    print("Imported IDs:", created)

    print("Scoring active resume jobs...")
    scored = await score_active_resume_jobs(limit=50)
    print(f"Scored {len(scored)} jobs")

    print("Enabling force-submit and running apply-ready...")
    config.automation_force_submit = True
    applied = await apply_ready_jobs(limit=20)
    print("Apply-ready returned:")
    for a in applied:
        print(a)


if __name__ == '__main__':
    asyncio.run(main())
