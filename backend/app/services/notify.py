"""In-app notifications, filtered by each user's preferences."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Notification, User

KINDS = ("assigned", "comment", "due_soon")
DEFAULT_PREFS = {k: True for k in KINDS}


def prefs(user: User) -> dict[str, bool]:
    return {
        **DEFAULT_PREFS,
        **{k: bool(v) for k, v in (user.notification_prefs or {}).items() if k in KINDS},
    }


def notify(
    db: Session,
    user: User | None,
    org_id: int,
    kind: str,
    message: str,
    task_id: int | None = None,
    dedupe_key: str | None = None,
) -> bool:
    if user is None or not user.is_active or not prefs(user).get(kind, True):
        return False
    n = Notification(
        organization_id=org_id,
        user_id=user.id,
        kind=kind,
        message=message[:500],
        task_id=task_id,
        dedupe_key=dedupe_key,
    )
    if dedupe_key is None:
        db.add(n)
        return True
    try:
        with db.begin_nested():
            db.add(n)
            db.flush()
    except IntegrityError:
        return False  # already notified (idempotent reminders)
    return True
