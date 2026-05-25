#!/usr/bin/env python3
"""Fetch jobs from RemoteOK and import them into the app DB via import_jobs().

Run from repository root with the project's virtualenv active:
  source .venv/bin/activate
  PYTHONPATH=$(pwd) python tools/fetch_and_import_remoteok.py
"""
import asyncio
import httpx

from typing import List


async def fetch_remoteok() -> List[dict]:
    url = "https://remoteok.com/api"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.get(url, headers={"User-Agent": "AutoApplyBot/1.0"})
        r.raise_for_status()
        data = r.json()
    # The API returns a first element with metadata; jobs follow
    jobs = []
    for item in data[1:20]:
        # Some items are not job postings; skip if no position
        if not item.get("position"):
            continue
        title = item.get("position")
        company = item.get("company") or item.get("company_html") or "RemoteOK"
        url = item.get("url") or item.get("apply_url") or item.get("path")
        if url and url.startswith("/"):
            url = f"https://remoteok.com{url}"
        description = item.get("description") or item.get("tags") or ""
        tags = item.get("tags") or []
        jobs.append(
            {
                "title": title,
                "company": company,
                "url": url,
                "platform": "remoteok",
                "work_mode": "remote",
                "location": item.get("location") or "Remote",
                "description_raw": (description if isinstance(description, str) else " ".join(tags)),
                "required_skills": tags,
                "experience_level": "mid",
            }
        )
    return jobs


async def main():
    import os
    import sys

    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    sys.path.insert(0, repo_root)

    from backend.services.job_pipeline import import_jobs

    print("Fetching RemoteOK jobs...")
    jobs = await fetch_remoteok()
    print(f"Fetched {len(jobs)} jobs, importing...")
    created = await import_jobs(jobs[:10])
    print("Imported job ids:", created)


if __name__ == "__main__":
    asyncio.run(main())
