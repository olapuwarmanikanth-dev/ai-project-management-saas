"""Projects, tasks (with subtasks), labels, comments, attachment metadata, activity, calendar."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Select, and_, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import (
    Admin,
    CurrentMember,
    DbSession,
    Member,
    PageParams,
    Writer,
    get_owned,
    not_found,
)
from app.core.config import get_settings
from app.db.base import utcnow
from app.db.models import (
    PRIORITIES,
    ActivityEvent,
    AttachmentMetadata,
    Comment,
    Label,
    Membership,
    Project,
    Task,
    TaskLabel,
    User,
)
from app.services import activity, audit
from app.services.notify import notify

router = APIRouter(prefix="/api/v1", tags=["work"])

Status = Literal["todo", "in_progress", "in_review", "done"]
Priority = Literal["low", "medium", "high", "urgent"]
Title = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(max_length=20_000)]


# --- schemas ------------------------------------------------------------------------------------


class ProjectIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    description: Text = ""


class ProjectPatch(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: Text | None = None
    archived: bool | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    archived: bool
    created_at: datetime
    task_counts: dict[str, int] = {}


class LabelIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=50)]
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = "#6b7280"


class LabelPatch(BaseModel):
    name: Annotated[str | None, Field(min_length=1, max_length=50)] = None
    color: Annotated[str | None, Field(pattern=r"^#[0-9a-fA-F]{6}$")] = None


class LabelOut(BaseModel):
    id: int
    name: str
    color: str


class TaskIn(BaseModel):
    project_id: int
    title: Title
    description: Text = ""
    status: Status = "todo"
    priority: Priority = "medium"
    due_date: date | None = None
    assignee_id: int | None = None
    parent_task_id: int | None = None
    label_ids: Annotated[list[int], Field(max_length=20)] = []


class TaskPatch(BaseModel):
    title: Title | None = None
    description: Text | None = None
    status: Status | None = None
    priority: Priority | None = None
    due_date: date | None = None
    assignee_id: int | None = None
    label_ids: Annotated[list[int] | None, Field(max_length=20)] = None
    position: float | None = None


class TaskOut(BaseModel):
    id: int
    project_id: int
    parent_task_id: int | None
    title: str
    description: str
    status: str
    priority: str
    due_date: date | None
    assignee_id: int | None
    assignee_name: str | None
    position: float
    labels: list[LabelOut]
    subtask_count: int
    subtasks_done: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    overdue: bool


class TaskPage(BaseModel):
    items: list[TaskOut]
    total: int
    limit: int
    offset: int


class CommentIn(BaseModel):
    body: Annotated[str, Field(min_length=1, max_length=10_000)]


class CommentOut(BaseModel):
    id: int
    task_id: int
    author_id: int | None
    author_name: str | None
    body: str
    created_at: datetime


ALLOWED_TYPES = re.compile(
    r"^(image/(png|jpeg|gif|webp)|application/(pdf|zip|json|"
    r"vnd\.openxmlformats-officedocument\.[a-z.]+|msword|vnd\.ms-excel)|text/(plain|csv|markdown))$"
)


class AttachmentIn(BaseModel):
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    content_type: Annotated[str, Field(max_length=100)]
    size_bytes: Annotated[int, Field(ge=1)]
    url: Annotated[str | None, Field(max_length=2000)] = None

    @field_validator("filename")
    @classmethod
    def _safe_name(cls, v: str) -> str:
        if any(c in v for c in "/\\\x00") or v.strip(". ") == "":
            raise ValueError("filename must be a plain file name")
        return v.strip()

    @field_validator("content_type")
    @classmethod
    def _allowed_type(cls, v: str) -> str:
        if not ALLOWED_TYPES.match(v.lower()):
            raise ValueError("content type is not allowed")
        return v.lower()

    @field_validator("url")
    @classmethod
    def _https_only(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("https://"):
            raise ValueError("url must be an https:// link to where the file is stored")
        return v


class AttachmentOut(BaseModel):
    id: int
    task_id: int
    filename: str
    content_type: str
    size_bytes: int
    url: str | None
    created_at: datetime


class ActivityOut(BaseModel):
    id: int
    task_id: int | None
    actor_id: int | None
    actor_name: str | None
    verb: str
    details: dict[str, Any]
    created_at: datetime


# --- helpers ------------------------------------------------------------------------------------


def _names(db: Session, ids: set[int | None]) -> dict[int, str]:
    clean = {i for i in ids if i is not None}
    if not clean:
        return {}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(clean)))}


def task_out(db: Session, tasks: list[Task]) -> list[TaskOut]:
    if not tasks:
        return []
    ids = [t.id for t in tasks]
    sub = {
        pid: (n, d)
        for pid, n, d in db.execute(
            select(Task.parent_task_id, func.count(), func.count().filter(Task.status == "done"))
            .where(Task.parent_task_id.in_(ids))
            .group_by(Task.parent_task_id)
        ).all()
    }
    names = _names(db, {t.assignee_id for t in tasks})
    today = date.today()
    return [
        TaskOut(
            id=t.id,
            project_id=t.project_id,
            parent_task_id=t.parent_task_id,
            title=t.title,
            description=t.description,
            status=t.status,
            priority=t.priority,
            due_date=t.due_date,
            assignee_id=t.assignee_id,
            assignee_name=names.get(t.assignee_id) if t.assignee_id else None,
            position=t.position,
            labels=[
                LabelOut(id=lb.id, name=lb.name, color=lb.color)
                for lb in sorted(t.labels, key=lambda x: x.name)
            ],
            subtask_count=sub.get(t.id, (0, 0))[0],
            subtasks_done=sub.get(t.id, (0, 0))[1],
            created_at=t.created_at,
            updated_at=t.updated_at,
            completed_at=t.completed_at,
            overdue=bool(t.due_date and t.due_date < today and t.status != "done"),
        )
        for t in tasks
    ]


def _check_assignee(db: Session, member: Member, user_id: int | None) -> None:
    if user_id is None:
        return
    ok = db.scalar(
        select(Membership.id).where(
            Membership.organization_id == member.org_id, Membership.user_id == user_id
        )
    )
    if ok is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "assignee must be a member of this organization"
        )


def _labels(db: Session, member: Member, ids: list[int]) -> list[Label]:
    if not ids:
        return []
    found = list(
        db.scalars(
            select(Label).where(Label.id.in_(set(ids)), Label.organization_id == member.org_id)
        )
    )
    if len(found) != len(set(ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown label")
    return found


def _project(db: Session, member: Member, project_id: int, *, writable: bool = False) -> Project:
    p = get_owned(db, Project, project_id, member, "Project")
    if writable and p.archived:
        raise HTTPException(status.HTTP_409_CONFLICT, "This project is archived")
    return p


def _set_status(task: Task, new: str) -> None:
    if new == task.status:
        return
    task.status = new
    task.completed_at = utcnow() if new == "done" else None


def _notify_assignee(db: Session, member: Member, task: Task) -> None:
    if task.assignee_id and task.assignee_id != member.user_id:
        notify(
            db,
            db.get(User, task.assignee_id),
            member.org_id,
            "assigned",
            f"{member.user.full_name} assigned you “{task.title}”",
            task.id,
        )


# --- projects -----------------------------------------------------------------------------------


def _project_out(db: Session, projects: list[Project]) -> list[ProjectOut]:
    counts: dict[int, dict[str, int]] = {}
    if projects:
        for pid, st, n in db.execute(
            select(Task.project_id, Task.status, func.count())
            .where(Task.project_id.in_([p.id for p in projects]), Task.parent_task_id.is_(None))
            .group_by(Task.project_id, Task.status)
        ).all():
            counts.setdefault(pid, {})[st] = n
    return [
        ProjectOut(
            id=p.id,
            name=p.name,
            description=p.description,
            archived=p.archived,
            created_at=p.created_at,
            task_counts=counts.get(p.id, {}),
        )
        for p in projects
    ]


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    member: CurrentMember, db: DbSession, include_archived: bool = False
) -> list[ProjectOut]:
    q = select(Project).where(Project.organization_id == member.org_id)
    if not include_archived:
        q = q.where(Project.archived.is_(False))
    return _project_out(db, list(db.scalars(q.order_by(Project.name))))


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, member: Writer, db: DbSession) -> ProjectOut:
    p = Project(
        organization_id=member.org_id,
        name=body.name.strip(),
        description=body.description,
        created_by_id=member.user_id,
    )
    db.add(p)
    db.flush()
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="project.create",
        entity_type="project",
        entity_id=p.id,
    )
    db.commit()
    return _project_out(db, [p])[0]


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, member: CurrentMember, db: DbSession) -> ProjectOut:
    return _project_out(db, [_project(db, member, project_id)])[0]


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int, body: ProjectPatch, member: Writer, db: DbSession
) -> ProjectOut:
    p = _project(db, member, project_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(p, k, v.strip() if k == "name" and isinstance(v, str) else v)
    if "archived" in changes:
        audit.record(
            db,
            org_id=member.org_id,
            actor_id=member.user_id,
            action="project.archive" if p.archived else "project.unarchive",
            entity_type="project",
            entity_id=p.id,
        )
    db.commit()
    return _project_out(db, [p])[0]


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, member: Admin, db: DbSession) -> Response:
    p = _project(db, member, project_id)
    n = db.scalar(select(func.count()).select_from(Task).where(Task.project_id == p.id)) or 0
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="project.delete",
        entity_type="project",
        entity_id=p.id,
        details={"name": p.name, "tasks": n},
    )
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# --- labels -------------------------------------------------------------------------------------


@router.get("/labels", response_model=list[LabelOut])
def list_labels(member: CurrentMember, db: DbSession) -> list[LabelOut]:
    rows = db.scalars(
        select(Label).where(Label.organization_id == member.org_id).order_by(Label.name)
    )
    return [LabelOut(id=lb.id, name=lb.name, color=lb.color) for lb in rows]


def _unique_label(db: Session, member: Member, name: str, exclude: int | None = None) -> None:
    q = select(Label.id).where(
        Label.organization_id == member.org_id, func.lower(Label.name) == name.lower()
    )
    if exclude:
        q = q.where(Label.id != exclude)
    if db.scalar(q) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A label with this name exists")


@router.post("/labels", response_model=LabelOut, status_code=201)
def create_label(body: LabelIn, member: Writer, db: DbSession) -> LabelOut:
    _unique_label(db, member, body.name.strip())
    lb = Label(organization_id=member.org_id, name=body.name.strip(), color=body.color)
    db.add(lb)
    db.commit()
    return LabelOut(id=lb.id, name=lb.name, color=lb.color)


@router.patch("/labels/{label_id}", response_model=LabelOut)
def update_label(label_id: int, body: LabelPatch, member: Writer, db: DbSession) -> LabelOut:
    lb = get_owned(db, Label, label_id, member, "Label")
    if body.name:
        _unique_label(db, member, body.name.strip(), exclude=lb.id)
        lb.name = body.name.strip()
    if body.color:
        lb.color = body.color
    db.commit()
    return LabelOut(id=lb.id, name=lb.name, color=lb.color)


@router.delete("/labels/{label_id}", status_code=204)
def delete_label(label_id: int, member: Writer, db: DbSession) -> Response:
    lb = get_owned(db, Label, label_id, member, "Label")
    db.delete(lb)
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="label.delete",
        entity_type="label",
        entity_id=label_id,
        details={"name": lb.name},
    )
    db.commit()
    return Response(status_code=204)


# --- tasks --------------------------------------------------------------------------------------

SORTS = {
    "created": Task.created_at,
    "updated": Task.updated_at,
    "due": Task.due_date,
    "priority": Task.priority,
    "title": Task.title,
    "status": Task.status,
    "position": Task.position,
}
PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}


def _escape_like(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def task_query(
    member: Member,
    *,
    project_id: int | None = None,
    status_: list[str] | None = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
    label_id: int | None = None,
    priority: list[str] | None = None,
    due_before: date | None = None,
    due_after: date | None = None,
    q: str | None = None,
    parent_id: int | None = None,
    top_level: bool = False,
    overdue: bool = False,
) -> Select[Task]:
    stmt = select(Task).where(Task.organization_id == member.org_id)
    stmt = (
        stmt.join(Project, Project.id == Task.project_id).where(Project.archived.is_(False))
        if project_id is None
        else stmt.where(Task.project_id == project_id)
    )
    if status_:
        stmt = stmt.where(Task.status.in_(status_))
    if assignee_id is not None:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if unassigned:
        stmt = stmt.where(Task.assignee_id.is_(None))
    if label_id is not None:
        stmt = stmt.where(
            Task.id.in_(select(TaskLabel.task_id).where(TaskLabel.label_id == label_id))
        )
    if priority:
        stmt = stmt.where(Task.priority.in_(priority))
    if due_before:
        stmt = stmt.where(Task.due_date <= due_before)
    if due_after:
        stmt = stmt.where(Task.due_date >= due_after)
    if q:
        pat = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(
            or_(Task.title.ilike(pat, escape="\\"), Task.description.ilike(pat, escape="\\"))
        )
    if parent_id is not None:
        stmt = stmt.where(Task.parent_task_id == parent_id)
    elif top_level:
        stmt = stmt.where(Task.parent_task_id.is_(None))
    if overdue:
        stmt = stmt.where(and_(Task.due_date < date.today(), Task.status != "done"))
    return stmt


@router.get("/tasks", response_model=TaskPage)
def list_tasks(
    member: CurrentMember,
    db: DbSession,
    page: PageParams,
    project_id: int | None = None,
    status_: Annotated[list[Status] | None, Query(alias="status")] = None,
    assignee_id: int | None = None,
    unassigned: bool = False,
    label_id: int | None = None,
    priority: Annotated[list[Priority] | None, Query()] = None,
    due_before: date | None = None,
    due_after: date | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    parent_id: int | None = None,
    top_level: bool = True,
    overdue: bool = False,
    sort: Literal[
        "created", "updated", "due", "priority", "title", "status", "position"
    ] = "position",
    order: Literal["asc", "desc"] = "asc",
) -> TaskPage:
    if project_id is not None:
        _project(db, member, project_id)
    stmt = task_query(
        member,
        project_id=project_id,
        status_=list(status_ or []),
        assignee_id=assignee_id,
        unassigned=unassigned,
        label_id=label_id,
        priority=list(priority or []),
        due_before=due_before,
        due_after=due_after,
        q=q,
        parent_id=parent_id,
        top_level=top_level,
        overdue=overdue,
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    direction = asc if order == "asc" else desc
    if sort == "priority":
        from sqlalchemy import case

        key: Any = case(PRIORITY_RANK, value=Task.priority)
    else:
        key = SORTS[sort]
    stmt = stmt.order_by(direction(key).nulls_last(), Task.id).limit(page.limit).offset(page.offset)
    return TaskPage(
        items=task_out(db, list(db.scalars(stmt))),
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/tasks/calendar", response_model=list[TaskOut])
def calendar(
    member: CurrentMember,
    db: DbSession,
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    project_id: int | None = None,
) -> list[TaskOut]:
    y, m = (int(x) for x in month.split("-"))
    start = date(y, m, 1)
    end = date(y + (m == 12), m % 12 + 1, 1)
    if project_id is not None:
        _project(db, member, project_id)
    stmt = (
        task_query(member, project_id=project_id)
        .where(Task.due_date >= start, Task.due_date < end)
        .order_by(Task.due_date, Task.id)
        .limit(1000)
    )
    return task_out(db, list(db.scalars(stmt)))


def create_task_obj(db: Session, member: Member, body: TaskIn, verb: str = "created") -> Task:
    project = _project(db, member, body.project_id, writable=True)
    if body.parent_task_id is not None:
        parent = get_owned(db, Task, body.parent_task_id, member, "Parent task")
        if parent.project_id != project.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "a subtask must be in the same project as its parent",
            )
        if parent.parent_task_id is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "subtasks cannot have subtasks"
            )
    _check_assignee(db, member, body.assignee_id)
    labels = _labels(db, member, body.label_ids)
    last = (
        db.scalar(
            select(func.max(Task.position)).where(
                Task.project_id == project.id, Task.status == body.status
            )
        )
        or 0.0
    )
    t = Task(
        organization_id=member.org_id,
        project_id=project.id,
        parent_task_id=body.parent_task_id,
        title=body.title.strip(),
        description=body.description,
        priority=body.priority,
        due_date=body.due_date,
        assignee_id=body.assignee_id,
        position=last + 1,
        created_by_id=member.user_id,
    )
    _set_status(t, body.status)
    t.labels = labels
    db.add(t)
    db.flush()
    activity.log(db, t, member.user_id, verb, title=t.title)
    _notify_assignee(db, member, t)
    return t


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(body: TaskIn, member: Writer, db: DbSession) -> TaskOut:
    t = create_task_obj(db, member, body)
    db.commit()
    return task_out(db, [t])[0]


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, member: CurrentMember, db: DbSession) -> TaskOut:
    return task_out(db, [get_owned(db, Task, task_id, member, "Task")])[0]


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskPatch, member: Writer, db: DbSession) -> TaskOut:
    t = get_owned(db, Task, task_id, member, "Task")
    _project(db, member, t.project_id, writable=True)
    changes = body.model_dump(exclude_unset=True)
    diff: dict[str, Any] = {}
    if "assignee_id" in changes:
        _check_assignee(db, member, body.assignee_id)
    if "label_ids" in changes:
        new_labels = _labels(db, member, body.label_ids or [])
        diff["labels"] = sorted(lb.name for lb in new_labels)
        t.labels = new_labels
    for field in ("title", "description", "priority", "due_date", "assignee_id", "position"):
        if field in changes and getattr(t, field) != changes[field]:
            if field not in ("description", "position"):
                diff[field] = {"from": _plain(getattr(t, field)), "to": _plain(changes[field])}
            setattr(t, field, changes[field])
    if "status" in changes and body.status and body.status != t.status:
        diff["status"] = {"from": t.status, "to": body.status}
        _set_status(t, body.status)
    t.updated_at = utcnow()
    if diff:
        activity.log(db, t, member.user_id, "updated", **diff)
    if "assignee_id" in diff:
        _notify_assignee(db, member, t)
    db.commit()
    return task_out(db, [t])[0]


def _plain(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date) else v


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, member: Writer, db: DbSession) -> Response:
    t = get_owned(db, Task, task_id, member, "Task")
    if not member.is_admin and t.created_by_id != member.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Members can delete only tasks they created")
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="task.delete",
        entity_type="task",
        entity_id=t.id,
        details={"title": t.title, "project_id": t.project_id},
    )
    db.delete(t)
    db.commit()
    return Response(status_code=204)


# --- comments, attachments, activity ------------------------------------------------------------


@router.get("/tasks/{task_id}/comments", response_model=list[CommentOut])
def list_comments(task_id: int, member: CurrentMember, db: DbSession) -> list[CommentOut]:
    t = get_owned(db, Task, task_id, member, "Task")
    rows = list(db.scalars(select(Comment).where(Comment.task_id == t.id).order_by(Comment.id)))
    names = _names(db, {c.author_id for c in rows})
    return [
        CommentOut(
            id=c.id,
            task_id=c.task_id,
            author_id=c.author_id,
            author_name=names.get(c.author_id) if c.author_id else None,
            body=c.body,
            created_at=c.created_at,
        )
        for c in rows
    ]


@router.post("/tasks/{task_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(task_id: int, body: CommentIn, member: Writer, db: DbSession) -> CommentOut:
    t = get_owned(db, Task, task_id, member, "Task")
    c = Comment(
        organization_id=member.org_id, task_id=t.id, author_id=member.user_id, body=body.body
    )
    db.add(c)
    db.flush()
    activity.log(db, t, member.user_id, "commented", comment_id=c.id)
    for uid in {t.assignee_id, t.created_by_id} - {None, member.user_id}:
        notify(
            db,
            db.get(User, uid),
            member.org_id,
            "comment",
            f"{member.user.full_name} commented on “{t.title}”",
            t.id,
        )
    db.commit()
    return CommentOut(
        id=c.id,
        task_id=t.id,
        author_id=member.user_id,
        author_name=member.user.full_name,
        body=c.body,
        created_at=c.created_at,
    )


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: int, member: Writer, db: DbSession) -> Response:
    c = get_owned(db, Comment, comment_id, member, "Comment")
    if c.author_id != member.user_id and not member.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can delete only your own comments")
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="comment.delete",
        entity_type="comment",
        entity_id=c.id,
        details={"task_id": c.task_id},
    )
    db.delete(c)
    db.commit()
    return Response(status_code=204)


@router.get("/tasks/{task_id}/attachments", response_model=list[AttachmentOut])
def list_attachments(task_id: int, member: CurrentMember, db: DbSession) -> list[AttachmentOut]:
    t = get_owned(db, Task, task_id, member, "Task")
    rows = db.scalars(
        select(AttachmentMetadata)
        .where(AttachmentMetadata.task_id == t.id)
        .order_by(AttachmentMetadata.id)
    )
    return [AttachmentOut.model_validate(a, from_attributes=True) for a in rows]


@router.post("/tasks/{task_id}/attachments", response_model=AttachmentOut, status_code=201)
def add_attachment(
    task_id: int, body: AttachmentIn, member: Writer, db: DbSession
) -> AttachmentOut:
    t = get_owned(db, Task, task_id, member, "Task")
    if body.size_bytes > get_settings().max_attachment_mb * 1024 * 1024:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"attachments are limited to {get_settings().max_attachment_mb} MB",
        )
    a = AttachmentMetadata(
        organization_id=member.org_id,
        task_id=t.id,
        filename=body.filename,
        content_type=body.content_type,
        size_bytes=body.size_bytes,
        url=body.url,
        uploaded_by_id=member.user_id,
    )
    db.add(a)
    db.flush()
    activity.log(db, t, member.user_id, "attached", filename=a.filename)
    db.commit()
    return AttachmentOut.model_validate(a, from_attributes=True)


@router.delete("/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: int, member: Writer, db: DbSession) -> Response:
    a = get_owned(db, AttachmentMetadata, attachment_id, member, "Attachment")
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="attachment.delete",
        entity_type="attachment",
        entity_id=a.id,
        details={"task_id": a.task_id},
    )
    db.delete(a)
    db.commit()
    return Response(status_code=204)


@router.get("/tasks/{task_id}/activity", response_model=list[ActivityOut])
def task_activity(task_id: int, member: CurrentMember, db: DbSession) -> list[ActivityOut]:
    t = get_owned(db, Task, task_id, member, "Task")
    rows = list(
        db.scalars(
            select(ActivityEvent)
            .where(ActivityEvent.task_id == t.id)
            .order_by(ActivityEvent.id.desc())
            .limit(200)
        )
    )
    names = _names(db, {e.actor_id for e in rows})
    return [
        ActivityOut(
            id=e.id,
            task_id=e.task_id,
            actor_id=e.actor_id,
            actor_name=names.get(e.actor_id) if e.actor_id else None,
            verb=e.verb,
            details=e.details,
            created_at=e.created_at,
        )
        for e in rows
    ]


def ensure_found(obj: object | None, what: str) -> None:
    if obj is None:
        raise not_found(what)
