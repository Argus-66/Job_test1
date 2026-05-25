try:
    # Prefer real RQ if available
    from rq import Queue
    import redis
    from backend.config import config
    _redis_conn = redis.from_url(config.redis_url)
    _queue = Queue(connection=_redis_conn)

    def enqueue(func, *args, **kwargs):
        return _queue.enqueue(func, *args, **kwargs)

    def process_jobs(limit=None):
        raise RuntimeError("process_jobs not supported when using real RQ; run an rq worker instead")

except Exception:
    from backend.task_queue.mock_queue import enqueue, process_jobs, get_job  # type: ignore

__all__ = ["enqueue", "process_jobs"]
