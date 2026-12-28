"""In-memory background-job tracking for recipe upload/parse requests.

A plain dict guarded by a lock is enough for a single local user — no
Celery/Redis needed. Jobs are lost on server restart, which is fine since
the frontend just re-uploads if that happens.
"""

import threading
import uuid
from dataclasses import dataclass
from typing import Optional


@dataclass
class ParseJob:
    id: str
    status: str = "pending"  # pending | running | done | error
    slug: Optional[str] = None
    error: Optional[str] = None


_lock = threading.Lock()
_jobs: dict[str, ParseJob] = {}


def create_job() -> ParseJob:
    job = ParseJob(id=uuid.uuid4().hex)
    with _lock:
        _jobs[job.id] = job
    return job


def get_job(job_id: str) -> Optional[ParseJob]:
    with _lock:
        return _jobs.get(job_id)


def update_job(job_id: str, **fields) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            return
        for key, value in fields.items():
            setattr(job, key, value)
