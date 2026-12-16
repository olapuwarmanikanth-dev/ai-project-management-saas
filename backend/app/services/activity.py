"""Activity history shown on tasks and used by the AI summary."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import ActivityEvent, Task


def log(
    db: Session,
    task: Task,
    actor_id: int | None,
    verb: str,
    **details: Any,
) -> None:
    db.add(
        ActivityEvent(
            organization_id=task.organization_id,
            project_id=task.project_id,
            task_id=task.id,
            actor_id=actor_id,
            verb=verb,
            details=details,
        )
    )
