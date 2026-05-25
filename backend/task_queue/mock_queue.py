"""Lightweight in-process queue to simulate enqueue/worker behavior for development.

Provides a simple API: enqueue(func, *args, **kwargs) returns a job id and
process_jobs() runs all queued jobs synchronously.
"""
import uuid
from collections import deque
from typing import Any, Callable, Dict

_queue = deque()
_jobs: Dict[str, Dict[str, Any]] = {}

def enqueue(func: Callable, *args, **kwargs) -> str:
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"func": func, "args": args, "kwargs": kwargs, "status": "queued"}
    _queue.append(job_id)
    return job_id

def get_job(job_id: str):
    return _jobs.get(job_id)

def process_jobs(limit: int | None = None):
    processed = []
    count = 0
    while _queue and (limit is None or count < limit):
        job_id = _queue.popleft()
        job = _jobs.get(job_id)
        if not job:
            continue
        job['status'] = 'running'
        try:
            res = job['func'](*job['args'], **job['kwargs'])
            job['result'] = res
            job['status'] = 'finished'
        except Exception as e:
            job['status'] = 'failed'
            job['error'] = str(e)
        processed.append(job_id)
        count += 1
    return processed
