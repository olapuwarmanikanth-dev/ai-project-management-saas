"""Dashboard, CSV export/import, notifications, audit trail and job status."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select, update

from app.api.deps import Admin, CurrentMember, DbSession, Writer, get_owned
from app.api.work import TaskIn, _project, create_task_obj
from app.core.config import get_settings
from app.db.base import utcnow
from app.db.models import (
    PRIORITIES,
    STATUSES,
    AuditEvent,
    JobRun,
    Label,
    Membership,
    Notification,
    Project,
    Task,
    User,
)
from app.services import audit
from app.services.notify import KINDS, prefs

router = APIRouter(prefix="/api/v1", tags=["reports"])


# --- dashboard ----------------------------------------------------------------------------------


class WorkloadOut(BaseModel):
    user_id: int | None
    name: str
    open: int
    overdue: int


class TrendPoint(BaseModel):
    day: date
    completed: int
    created: int


class DashboardOut(BaseModel):
    by_status: dict[str, int]
    by_priority: dict[str, int]
    overdue: int
    due_this_week: int
    workload: list[WorkloadOut]
    trend: list[TrendPoint]
    projects: int


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    member: CurrentMember,
    db: DbSession,
    project_id: int | None = None,
    days: Annotated[int, Query(ge=7, le=90)] = 14,
) -> DashboardOut:
    base = (
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .where(Task.organization_id == member.org_id, Project.archived.is_(False))
    )
    if project_id is not None:
        _project(db, member, project_id)
        base = base.where(Task.project_id == project_id)
    sub = base.subquery()
    today = date.today()
    by_status = {s: 0 for s in STATUSES} | dict(
        db.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all()
    )
    by_priority = {p: 0 for p in PRIORITIES} | dict(
        db.execute(
            select(sub.c.priority, func.count())
            .where(sub.c.status != "done")
            .group_by(sub.c.priority)
        ).all()
    )
    open_ = sub.c.status != "done"
    overdue = db.scalar(select(func.count()).where(open_, sub.c.due_date < today)) or 0
    week = (
        db.scalar(
            select(func.count()).where(
                open_, sub.c.due_date >= today, sub.c.due_date <= today + timedelta(days=7)
            )
        )
        or 0
    )
    rows = db.execute(
        select(sub.c.assignee_id, func.count(), func.count().filter(sub.c.due_date < today))
        .where(open_)
        .group_by(sub.c.assignee_id)
    ).all()
    names = {
        u.id: u.full_name
        for u in db.scalars(select(User).where(User.id.in_([r[0] for r in rows if r[0]])))
    }
    workload = sorted(
        (
            WorkloadOut(
                user_id=uid,
                name=names.get(uid, "Unassigned") if uid else "Unassigned",
                open=n,
                overdue=od,
            )
            for uid, n, od in rows
        ),
        key=lambda w: (-w.open, w.name),
    )
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time(), tzinfo=UTC)
    done: dict[Any, int] = dict(
        db.execute(
            select(func.date(sub.c.completed_at), func.count())
            .where(sub.c.completed_at >= since)
            .group_by(func.date(sub.c.completed_at))
        ).all()
    )
    created: dict[Any, int] = dict(
        db.execute(
            select(func.date(sub.c.created_at), func.count())
            .where(sub.c.created_at >= since)
            .group_by(func.date(sub.c.created_at))
        ).all()
    )
    trend = [
        TrendPoint(day=d, completed=done.get(d, 0), created=created.get(d, 0))
        for d in (start + timedelta(days=i) for i in range(days))
    ]
    projects = (
        db.scalar(
            select(func.count())
            .select_from(Project)
            .where(Project.organization_id == member.org_id, Project.archived.is_(False))
        )
        or 0
    )
    return DashboardOut(
        by_status=by_status,
        by_priority=by_priority,
        overdue=overdue,
        due_this_week=week,
        workload=workload,
        trend=trend,
        projects=projects,
    )


# --- CSV ----------------------------------------------------------------------------------------

CSV_FIELDS = [
    "id",
    "title",
    "description",
    "status",
    "priority",
    "due_date",
    "assignee_email",
    "labels",
    "parent_id",
]


def _cell(v: Any) -> str:
    """Neutralise spreadsheet formulas (CSV injection)."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@router.get("/projects/{project_id}/export.csv")
def export_csv(project_id: int, member: CurrentMember, db: DbSession) -> Response:
    p = _project(db, member, project_id)
    tasks = list(
        db.scalars(
            select(Task)
            .where(Task.project_id == p.id)
            .order_by(Task.parent_task_id.nulls_first(), Task.id)
        )
    )
    emails = {
        u.id: u.email
        for u in db.scalars(
            select(User).where(User.id.in_({t.assignee_id for t in tasks if t.assignee_id}))
        )
    }
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    for t in tasks:
        w.writerow(
            [
                _cell(x)
                for x in (
                    t.id,
                    t.title,
                    t.description,
                    t.status,
                    t.priority,
                    t.due_date.isoformat() if t.due_date else "",
                    emails.get(t.assignee_id or 0, ""),
                    ";".join(sorted(lb.name for lb in t.labels)),
                    t.parent_task_id or "",
                )
            ]
        )
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="project.export",
        entity_type="project",
        entity_id=p.id,
        details={"rows": len(tasks)},
    )
    db.commit()
    name = "".join(c if c.isalnum() else "-" for c in p.name)[:60] or "project"
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}-tasks.csv"'},
    )


class ImportRowResult(BaseModel):
    row: int
    title: str
    outcome: str  # created | would_create | skipped_duplicate | error
    message: str | None = None
    task_id: int | None = None


class ImportOut(BaseModel):
    dry_run: bool
    created: int
    skipped: int
    errors: int
    rows: list[ImportRowResult]


@router.post("/projects/{project_id}/import", response_model=ImportOut)
async def import_csv(
    project_id: int,
    member: Writer,
    db: DbSession,
    file: Annotated[UploadFile, File()],
    dry_run: bool = True,
) -> ImportOut:
    p = _project(db, member, project_id, writable=True)
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "CSV is larger than 2 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "CSV must be UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "title" not in [f.strip() for f in reader.fieldnames]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "CSV needs a 'title' column")
    members = {
        u.email: u.id
        for u in db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.organization_id == member.org_id)
        )
    }
    labels = {
        lb.name.lower(): lb.id
        for lb in db.scalars(select(Label).where(Label.organization_id == member.org_id))
    }
    seen = {
        t.lower()
        for t in db.scalars(
            select(Task.title).where(Task.project_id == p.id, Task.parent_task_id.is_(None))
        )
    }
    results: list[ImportRowResult] = []
    limit = get_settings().max_import_rows
    for n, row in enumerate(reader, start=2):  # row 1 is the header
        if n - 1 > limit:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"at most {limit} rows per import"
            )
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        title = row.get("title", "").lstrip("'")
        res = ImportRowResult(row=n, title=title[:300], outcome="error")
        results.append(res)
        try:
            body = TaskIn(
                project_id=p.id,
                title=title,
                description=row.get("description", ""),
                status=row.get("status") or "todo",
                priority=row.get("priority") or "medium",
                due_date=date.fromisoformat(row["due_date"]) if row.get("due_date") else None,
                assignee_id=_lookup(members, row.get("assignee_email", "").lower(), "assignee"),
                label_ids=[
                    _lookup(labels, x.strip().lower(), "label")
                    for x in row.get("labels", "").split(";")
                    if x.strip()
                ],
            )
        except (ValueError, KeyError) as exc:
            res.message = _short_error(exc)
            continue
        if title.lower() in seen:
            res.outcome, res.message = "skipped_duplicate", "a task with this title exists"
            continue
        seen.add(title.lower())
        if dry_run:
            res.outcome = "would_create"
            continue
        t = create_task_obj(db, member, body, verb="imported")
        res.outcome, res.task_id = "created", t.id
    out = ImportOut(
        dry_run=dry_run,
        created=sum(r.outcome in ("created", "would_create") for r in results),
        skipped=sum(r.outcome == "skipped_duplicate" for r in results),
        errors=sum(r.outcome == "error" for r in results),
        rows=results,
    )
    if not dry_run:
        audit.record(
            db,
            org_id=member.org_id,
            actor_id=member.user_id,
            action="project.import",
            entity_type="project",
            entity_id=p.id,
            details={"created": out.created, "skipped": out.skipped, "errors": out.errors},
        )
        db.commit()
    return out


def _lookup(table: dict[str, int], key: str, what: str) -> Any:
    if not key:
        return None
    if key not in table:
        raise ValueError(f"unknown {what}: {key}")
    return table[key]


def _short_error(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        return f"{'.'.join(str(x) for x in first['loc'])}: {first['msg']}"
    return str(exc)[:200]


# --- notifications ------------------------------------------------------------------------------


class NotificationOut(BaseModel):
    id: int
    kind: str
    message: str
    task_id: int | None
    read: bool
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int


@router.get("/notifications", response_model=NotificationList)
def list_notifications(
    member: CurrentMember, db: DbSession, unread_only: bool = False
) -> NotificationList:
    q = select(Notification).where(
        Notification.user_id == member.user_id, Notification.organization_id == member.org_id
    )
    unread = (
        db.scalar(
            select(func.count()).select_from(q.where(Notification.read_at.is_(None)).subquery())
        )
        or 0
    )
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    rows = db.scalars(q.order_by(Notification.id.desc()).limit(100))
    return NotificationList(
        items=[
            NotificationOut(
                id=n.id,
                kind=n.kind,
                message=n.message,
                task_id=n.task_id,
                read=n.read_at is not None,
                created_at=n.created_at,
            )
            for n in rows
        ],
        unread=unread,
    )


@router.post("/notifications/{notification_id}/read", status_code=204)
def read_notification(notification_id: int, member: CurrentMember, db: DbSession) -> Response:
    n = get_owned(db, Notification, notification_id, member, "Notification")
    if n.user_id != member.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return Response(status_code=204)


@router.post("/notifications/read-all", status_code=204)
def read_all(member: CurrentMember, db: DbSession) -> Response:
    db.execute(
        update(Notification)
        .where(
            Notification.user_id == member.user_id,
            Notification.organization_id == member.org_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=utcnow())
    )
    db.commit()
    return Response(status_code=204)


@router.get("/notifications/preferences", response_model=dict[str, bool])
def get_prefs(member: CurrentMember) -> dict[str, bool]:
    return prefs(member.user)


@router.put("/notifications/preferences", response_model=dict[str, bool])
def set_prefs(body: dict[str, bool], member: CurrentMember, db: DbSession) -> dict[str, bool]:
    unknown = set(body) - set(KINDS)
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"unknown preference: {', '.join(sorted(unknown))}",
        )
    member.user.notification_prefs = {**prefs(member.user), **body}
    db.commit()
    return prefs(member.user)


# --- audit and jobs -----------------------------------------------------------------------------


class AuditOut(BaseModel):
    id: int
    actor_id: int | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict[str, Any]
    created_at: datetime


@router.get("/audit", response_model=list[AuditOut])
def get_audit(
    member: Admin,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    action: Annotated[str | None, Query(max_length=60)] = None,
) -> list[AuditOut]:
    q = select(AuditEvent).where(AuditEvent.organization_id == member.org_id)
    if action:
        q = q.where(AuditEvent.action.startswith(action))
    rows = list(db.scalars(q.order_by(AuditEvent.id.desc()).limit(limit)))
    names = {
        u.id: u.full_name
        for u in db.scalars(
            select(User).where(User.id.in_({e.actor_id for e in rows if e.actor_id}))
        )
    }
    return [
        AuditOut(
            id=e.id,
            actor_id=e.actor_id,
            actor_name=names.get(e.actor_id) if e.actor_id else None,
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
            details=e.details,
            created_at=e.created_at,
        )
        for e in rows
    ]


class JobOut(BaseModel):
    job: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    items: int
    error: str | None


@router.get("/jobs", response_model=list[JobOut])
def jobs(member: Admin, db: DbSession) -> list[JobOut]:
    rows = db.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(20))
    return [
        JobOut(
            job=r.job,
            status=r.status,
            started_at=r.started_at,
            finished_at=r.finished_at,
            items=r.items,
            error="failed (see server logs)" if r.error else None,
        )
        for r in rows
    ]
