"""Due-date reminders: one in-app notification (and optional email) per task, per due date.

Idempotent through notifications.dedupe_key, so it is safe to run on a schedule and by hand.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import utcnow
from app.db.models import JobRun, Project, Task, User
from app.services import email
from app.services.notify import notify

logger = logging.getLogger(__name__)


def run_reminders(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    horizon = today + timedelta(days=max(1, get_settings().reminder_window_hours // 24))
    job = JobRun(job="due_reminders", status="running")
    db.add(job)
    db.commit()
    sent = 0
    try:
        rows = db.scalars(
            select(Task)
            .join(Project, Project.id == Task.project_id)
            .where(
                Task.status != "done",
                Task.assignee_id.is_not(None),
                Task.due_date.is_not(None),
                Task.due_date <= horizon,
                Task.due_date >= today,
                Project.archived.is_(False),
            )
        )
        for t in rows:
            user = db.get(User, t.assignee_id)
            key = f"due:{t.id}:{t.due_date}"
            msg = f"“{t.title}” is due {'today' if t.due_date == today else t.due_date}"
            if notify(db, user, t.organization_id, "due_soon", msg, t.id, dedupe_key=key):
                sent += 1
                if user is not None and get_settings().email_enabled:
                    email.send(db, user.email, "Task due soon", msg)
        job.status, job.items = "succeeded", sent
    except Exception as exc:  # recorded for /jobs; details only in logs
        db.rollback()
        logger.exception("reminder job failed")
        job = db.merge(job)
        job.status, job.error = "failed", type(exc).__name__
    job.finished_at = utcnow()
    db.commit()
    return sent


class ReminderScheduler:
    """Small in-process scheduler (one API instance). Use `taskflow reminders` from cron when
    running several instances."""

    def __init__(self, maker: sessionmaker[Session], interval_s: int) -> None:
        self.maker, self.interval = maker, interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="reminders", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                with self.maker() as db:
                    run_reminders(db)
            except Exception:
                logger.exception("reminder scheduler iteration failed")
