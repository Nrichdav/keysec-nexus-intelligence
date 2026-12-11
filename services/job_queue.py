# ============================================================
# KEYSEC Nexus Intelligence — Background Job Queue
# File: services/job_queue.py
# ============================================================
# Simple thread-based background job runner.
# No Redis, no Celery — runs inside Flask process.
# Jobs survive tab switches and page navigation.
# ============================================================

import threading
import logging
import time
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Global job store — survives across requests in same process
_jobs = {}
_lock = threading.Lock()


class Job:
    def __init__(self, job_id, label):
        self.job_id     = job_id
        self.label      = label
        self.status     = "running"   # running | done | error
        self.progress   = 0           # 0-100
        self.message    = "Starting..."
        self.result     = None
        self.error      = None
        self.created_at = datetime.now(timezone.utc)
        self.done_at    = None

    def update(self, progress, message):
        self.progress = progress
        self.message  = message

    def complete(self, result):
        self.status   = "done"
        self.progress = 100
        self.message  = "Complete"
        self.result   = result
        self.done_at  = datetime.now(timezone.utc)

    def fail(self, error):
        self.status  = "error"
        self.message = str(error)
        self.error   = str(error)
        self.done_at = datetime.now(timezone.utc)

    def to_dict(self):
        return {
            "job_id":   self.job_id,
            "label":    self.label,
            "status":   self.status,
            "progress": self.progress,
            "message":  self.message,
            "result":   self.result,
            "error":    self.error,
        }


def submit(fn, label="Processing...", **kwargs) -> str:
    """
    Submit a function to run in a background thread.
    Returns a job_id immediately.

    Usage:
        job_id = submit(run_transcription, label="Transcribing audio...", audio_path=path)
        # Poll GET /api/v1/jobs/<job_id> for status
    """
    job_id = str(uuid.uuid4())[:8]
    job = Job(job_id, label)

    with _lock:
        _jobs[job_id] = job

    def runner():
        try:
            result = fn(job, **kwargs)
            job.complete(result)
        except Exception as e:
            logger.error(f"Job {job_id} failed: {e}")
            job.fail(e)

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    logger.info(f"Job {job_id} submitted: {label}")
    return job_id


def get(job_id) -> Job | None:
    with _lock:
        return _jobs.get(job_id)


def cleanup(max_age_seconds=3600):
    """Remove completed jobs older than max_age_seconds."""
    now = datetime.now(timezone.utc)
    with _lock:
        to_delete = [
            jid for jid, job in _jobs.items()
            if job.done_at and (now - job.done_at).total_seconds() > max_age_seconds
        ]
        for jid in to_delete:
            del _jobs[jid]
