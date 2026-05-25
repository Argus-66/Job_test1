#!/usr/bin/env python3
"""Force submit to recent RemoteOK-imported jobs by calling apply_job_record()

This script runs locally (not via API) and will perform submits using the
configured Chrome profile. Use at your own risk. It will attempt to click
submit buttons and when `automation_force_submit` is True, treat clicks as submissions.
"""
import asyncio
import os
import sys


repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, repo_root)

from backend.config import config


async def main():
    from backend.database import AsyncSessionLocal
    from backend.services.job_pipeline import apply_job_record
    from sqlalchemy import select
    from backend.models.job import Job

    # Force confirmation behavior
    config.automation_force_submit = True

    async with AsyncSessionLocal() as session:
        # some imports stored platform differently; match by URL domain as a fallback
        result = await session.execute(select(Job).where(Job.url.like('%remoteok%')).order_by(Job.discovered_at.desc()).limit(10))
        jobs = result.scalars().all()
        print(f"Found {len(jobs)} RemoteOK jobs; attempting submit for each...")
        for job in jobs:
            try:
                print(f"Submitting job {job.id} {job.title} @ {job.url}")
                res = await apply_job_record(job.id)
                print("-> result:", res)
            except Exception as e:
                print("-> error:", e)


if __name__ == '__main__':
    asyncio.run(main())
