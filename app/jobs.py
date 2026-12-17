"""Database-backed job queue and in-process background worker."""
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import or_

from . import db as _db
from .security import env_int

logger = logging.getLogger("uvicorn.error")

HANDLERS: dict[str, Callable[..., None]] = {}
MAX_ALLOWED_ATTEMPTS = 20


class RetryableJobError(RuntimeError):
    """Controlled retryable error carrying a non-sensitive message safe for jobs.last_error."""

    def __init__(self, safe_message: str):
        super().__init__(safe_message)
        self.safe_message = safe_message


def _safe_error_message(exc: Exception) -> str:
    if isinstance(exc, RetryableJobError):
        return exc.safe_message
    return type(exc).__name__


def register(job_type: str):
    """Register a handler function for a job type."""

    def decorator(fn: Callable[..., None]):
        HANDLERS[job_type] = fn
        return fn

    return decorator


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def worker_enabled() -> bool:
    return os.getenv("JOB_WORKER_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def backoff_seconds(attempts: int) -> int:
    base = env_int("JOB_RETRY_BASE_SECONDS", 5)
    cap = env_int("JOB_RETRY_MAX_SECONDS", 300)
    exp = min(max(0, attempts - 1), 30)
    return min(base * (2 ** exp), cap)


def enqueue(
    s,
    job_type: str,
    owner_id: int,
    payload: dict,
    run_at: datetime | None = None,
    dedupe: bool = True,
):
    """Enqueue a job in the caller's database session (caller commits)."""
    lead_id = payload.get("lead_id") if isinstance(payload, dict) else None
    if dedupe and lead_id is not None:
        existing = (
            s.query(_db.Job)
            .filter(
                _db.Job.type == job_type,
                _db.Job.owner_id == owner_id,
                _db.Job.lead_id == lead_id,
                _db.Job.status.in_(("pending", "running")),
            )
            .first()
        )
        if existing:
            return existing

    now = utcnow()
    job = _db.Job(
        type=job_type,
        payload=payload,
        owner_id=owner_id,
        lead_id=lead_id,
        status="pending",
        attempts=0,
        max_attempts=min(env_int("JOB_MAX_ATTEMPTS", 5), MAX_ALLOWED_ATTEMPTS),
        run_at=_aware(run_at) or now,
        created_at=now,
        updated_at=now,
    )
    s.add(job)
    s.flush()
    return job


def cancel_pending(s, owner_id: int, lead_id: int, job_type: str) -> int:
    """Cancel pending jobs matching owner, lead, and type in the caller's session."""
    now = utcnow()
    return (
        s.query(_db.Job)
        .filter(
            _db.Job.owner_id == owner_id,
            _db.Job.lead_id == lead_id,
            _db.Job.type == job_type,
            _db.Job.status == "pending",
        )
        .update({"status": "cancelled", "updated_at": now}, synchronize_session=False)
    )


def claim_next(now: datetime | None = None) -> int | None:
    """Atomically claim the next due pending job and return its ID, or None."""
    ref_now = _aware(now) or utcnow()
    with _db.Session() as s:
        for _ in range(3):
            row = (
                s.query(_db.Job.id)
                .filter(
                    _db.Job.status == "pending",
                    _db.Job.run_at <= ref_now,
                    _db.Job.attempts < _db.Job.max_attempts,
                )
                .order_by(_db.Job.run_at.asc(), _db.Job.id.asc())
                .first()
            )
            if not row:
                return None
            job_id = row[0]
            updated = (
                s.query(_db.Job)
                .filter(
                    _db.Job.id == job_id,
                    _db.Job.status == "pending",
                    _db.Job.attempts < _db.Job.max_attempts,
                )
                .update(
                    {
                        "status": "running",
                        "locked_at": ref_now,
                        "updated_at": ref_now,
                        "attempts": _db.Job.attempts + 1,
                    },
                    synchronize_session=False,
                )
            )
            s.commit()
            if updated == 1:
                return job_id
    return None


def run_once(now: datetime | None = None) -> bool:
    """Claim and execute at most one due job. Returns True if a job was processed."""
    ref_now = _aware(now) or utcnow()
    job_id = claim_next(ref_now)
    if job_id is None:
        return False

    with _db.Session() as s:
        job_type = "unknown"
        attempts = 0
        max_attempts = 0
        try:
            job = s.get(_db.Job, job_id)
            if not job:
                return False
            job_type = job.type
            attempts = job.attempts
            max_attempts = job.max_attempts
            handler = HANDLERS.get(job_type)
            if handler is None:
                job.status = "failed"
                job.last_error = "Unknown job type"
                job.locked_at = None
                job.updated_at = utcnow()
                s.commit()
                return True

            handler(s, job)
            job = s.get(_db.Job, job_id)
            if job:
                job.status = "succeeded"
                job.last_error = None
                job.locked_at = None
                job.updated_at = utcnow()
                s.commit()
        except Exception as exc:
            s.rollback()
            err_msg = _safe_error_message(exc)
            logger.warning(
                "Job %s (%s) failed attempt %s/%s: %s",
                job_id,
                job_type,
                attempts,
                max_attempts,
                type(exc).__name__,
            )
            with _db.Session() as err_s:
                failed_job = err_s.get(_db.Job, job_id)
                if failed_job:
                    failed_job.last_error = err_msg
                    failed_job.locked_at = None
                    failed_job.updated_at = utcnow()
                    if failed_job.attempts >= failed_job.max_attempts:
                        failed_job.status = "failed"
                    else:
                        failed_job.status = "pending"
                        failed_job.run_at = ref_now + timedelta(seconds=backoff_seconds(failed_job.attempts))
                    err_s.commit()
    return True


def reap_stale_running(now: datetime | None = None, stale_after_seconds: int | None = None) -> int:
    """Re-queue or fail running jobs whose lock has expired."""
    ref_now = _aware(now) or utcnow()
    stale_secs = stale_after_seconds if stale_after_seconds is not None else env_int("JOB_STALE_SECONDS", 300)
    cutoff = ref_now - timedelta(seconds=stale_secs)
    with _db.Session() as s:
        stale = (
            s.query(_db.Job)
            .filter(
                _db.Job.status == "running",
                or_(_db.Job.locked_at.is_(None), _db.Job.locked_at <= cutoff),
            )
            .all()
        )
        for job in stale:
            job.locked_at = None
            job.updated_at = ref_now
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.last_error = "Job timed out while running"
            else:
                job.status = "pending"
                job.run_at = ref_now
                job.last_error = "Stale lock expired; re-queued"
        if stale:
            s.commit()
        return len(stale)


def recover_interrupted() -> int:
    """Re-queue or fail jobs left in 'running' state by a stopped process (single-process assumption)."""
    now = utcnow()
    with _db.Session() as s:
        stuck = s.query(_db.Job).filter(_db.Job.status == "running").all()
        for job in stuck:
            job.locked_at = None
            job.updated_at = now
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.last_error = "Interrupted (worker stopped)"
            else:
                job.status = "pending"
                job.run_at = now
                job.last_error = "Interrupted by restart; re-queued"
        if stuck:
            s.commit()
        return len(stuck)


def process_until_idle(now: datetime | None = None, max_jobs: int = 100) -> int:
    """Run due jobs sequentially until none are due or max_jobs is reached."""
    count = 0
    while count < max_jobs and run_once(now=now):
        count += 1
    return count


class Worker:
    """In-process daemon thread that polls the database jobs table and runs due jobs."""

    def __init__(self, poll_interval: float | None = None):
        self.poll_interval = poll_interval if poll_interval is not None else _env_float("JOB_POLL_SECONDS", 1.0)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.consecutive_errors = 0
        self.last_error_type: str | None = None
        self.unexpected_exit = False

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_alive:
            return
        self._stop.clear()
        self.unexpected_exit = False
        self._thread = threading.Thread(target=self._loop, name="closeline-job-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def _loop(self) -> None:
        recovered = False
        try:
            while not self._stop.is_set():
                did = False
                try:
                    if not recovered:
                        recover_interrupted()
                        recovered = True
                    reap_stale_running()
                    did = run_once()
                    self.consecutive_errors = 0
                    self.last_error_type = None
                except Exception as exc:
                    self.consecutive_errors += 1
                    self.last_error_type = type(exc).__name__
                    logger.error(
                        "Job worker loop error (%s, consecutive=%s)",
                        type(exc).__name__,
                        self.consecutive_errors,
                    )
                if not did:
                    self._stop.wait(self.poll_interval)
        except BaseException as exc:
            self.unexpected_exit = True
            self.last_error_type = type(exc).__name__
            logger.error("Job worker thread exited unexpectedly (%s)", type(exc).__name__)
            raise
