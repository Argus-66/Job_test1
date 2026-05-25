from backend.task_queue.mock_queue import enqueue, process_jobs, get_job


def sample_task(x, y):
    return x + y


def test_enqueue_and_process():
    job_id = enqueue(sample_task, 2, 3)
    assert get_job(job_id)['status'] == 'queued'
    processed = process_jobs()
    assert job_id in processed
    job = get_job(job_id)
    assert job['status'] == 'finished'
    assert job['result'] == 5
