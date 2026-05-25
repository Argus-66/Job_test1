from types import SimpleNamespace

import pytest

from backend.models.job import JobStatus
from backend.services.job_pipeline import _score_components


@pytest.mark.asyncio
async def test_apply_job_record_skips_already_applied_jobs(monkeypatch):
    from backend.services import job_pipeline

    job = SimpleNamespace(
        id='job-1',
        status=JobStatus.APPLIED,
        applied_at=SimpleNamespace(isoformat=lambda: '2026-05-25T00:00:00'),
        apply_attempt=2,
    )
    resume = SimpleNamespace(id='resume-1')

    class DummySession:
        def __init__(self):
            self.added = []
            self.committed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def add(self, obj):
            self.added.append(obj)

        async def commit(self):
            self.committed = True

    async def fake_get_job(session, job_id):
        return job

    async def fake_get_active_resume(session):
        return resume

    monkeypatch.setattr(job_pipeline, 'AsyncSessionLocal', lambda: DummySession())
    monkeypatch.setattr(job_pipeline, 'get_job', fake_get_job)
    monkeypatch.setattr(job_pipeline, 'get_active_resume', fake_get_active_resume)

    result = await job_pipeline.apply_job_record('job-1')

    assert result['status'] == 'already_applied'
    assert result['applied_at'] == '2026-05-25T00:00:00'


@pytest.mark.asyncio
async def test_discover_sample_jobs_builds_better_candidates(monkeypatch):
    from backend.services import job_pipeline

    resume = SimpleNamespace(skills=['Python', 'FastAPI', 'SQL', 'Docker'])
    captured = {}

    class DummySession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    async def fake_import_jobs(items):
        captured['items'] = items
        return ['job-1', 'job-2']

    async def fake_get_active_resume(session):
        return resume

    monkeypatch.setattr(job_pipeline, 'AsyncSessionLocal', lambda: DummySession())
    monkeypatch.setattr(job_pipeline, 'get_active_resume', fake_get_active_resume)
    monkeypatch.setattr(job_pipeline, 'import_jobs', fake_import_jobs)

    ids = await job_pipeline.discover_sample_jobs(limit=2)

    assert ids == ['job-1', 'job-2']
    assert captured['items'][0]['title'].startswith('Senior Backend Engineer')
    assert 'production APIs' in captured['items'][0]['description_raw']
    assert captured['items'][0]['required_skills'][0] == 'Python'
    assert captured['items'][0]['work_mode'] in {'remote', 'hybrid', 'on_site', 'any'}


def test_score_components_prefers_matching_skills_and_experience():
    job = SimpleNamespace(
        title='Python Backend Engineer',
        company='CloudForge',
        location='Remote',
        experience_level='mid',
        description_raw='Looking for Python, FastAPI, SQL, Docker experience',
        description_parsed={},
        required_skills=['Python', 'FastAPI', 'SQL', 'Docker'],
    )
    resume = SimpleNamespace(
        skills=['Python', 'FastAPI', 'SQL', 'Docker'],
        parsed={'skills': ['Python', 'FastAPI', 'SQL', 'Docker'], 'summary': 'Backend engineer', 'name': 'Jane Doe'},
        experience_years=5,
        summary='Backend engineer',
    )

    score = _score_components(job, resume)

    assert score['score_total'] > 50
    assert score['score_skills'] > 0
    assert 'Matched' in score['reasoning']