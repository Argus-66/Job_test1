from backend.models.resume import ResumeStore
from backend.database import AsyncSessionLocal
import asyncio

def process_resume_job(resume_id: str):
    # Simple synchronous worker function for demo: fetch resume and print summary
    # Note: this runs synchronously when using the mock in-process queue.
    async def _run():
        async with AsyncSessionLocal() as session:
            r = await session.get(ResumeStore, resume_id)
            if not r:
                print(f"process_resume_job: resume {resume_id} not found")
                return
            print(f"process_resume_job: resume {resume_id} name={r.name} email={r.email}")

    asyncio.run(_run())


def score_job(job_id: str):
    """Dummy job scoring function: fetch job record and print a mock score."""
    from backend.models.job import Job

    async def _run():
        async with AsyncSessionLocal() as session:
            j = await session.get(Job, job_id)
            if not j:
                print(f"score_job: job {job_id} not found")
                return
            print(f"score_job: job {job_id} title={j.title} -> score=75")

    asyncio.run(_run())


def apply_job(job_id: str, resume_id: str):
    """Dummy apply function: simulate applying to a job with a resume."""
    async def _run():
        print(f"apply_job: applying resume {resume_id} to job {job_id}")

    asyncio.run(_run())


def capture_screenshot(job_id: str):
    """Dummy screenshot capture: print notice (placeholder for Playwright)."""
    print(f"capture_screenshot: would capture screenshot for job {job_id}")
