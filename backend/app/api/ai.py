"""AI endpoints: drafts only. Saving happens in /confirm, with the user's edited task list."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.ai import AIError, Breakdown, DraftTask, Summary, make_provider, summarize, task_breakdown
from app.api.deps import CurrentMember, DbSession, Member, Writer, get_owned
from app.api.work import TaskIn, TaskOut, _project, create_task_obj, task_out
from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.db.base import utcnow
from app.db.models import ActivityEvent, AIGeneration, Task, User
from app.services import audit

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


def _enabled(member: CurrentMember) -> Member:
    s = get_settings()
    if not s.ai_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "AI features are disabled")
    if not limiter.check(f"ai:{member.user_id}", s.ai_per_minute, 60):
        raise HTTPException(
            429, "Too many AI requests, try again in a minute.", {"Retry-After": "60"}
        )
    return member


AIMember = Annotated[Member, Depends(_enabled)]


class BreakdownIn(BaseModel):
    project_id: int
    brief: Annotated[str, Field(min_length=10)]


class GenerationMeta(BaseModel):
    generation_id: int
    provider: str
    model: str
    label: str = "AI-generated draft: review and edit before saving"


class BreakdownOut(GenerationMeta):
    draft: Breakdown


class ConfirmIn(BaseModel):
    tasks: Annotated[list[DraftTask], Field(min_length=1, max_length=30)]


class SummarizeIn(BaseModel):
    project_id: int


class SummaryOut(GenerationMeta):
    label: str = "AI-generated summary of data you can view"
    result: Summary


def _record(
    db: DbSession,
    member: Member,
    project_id: int,
    kind: str,
    reply: Any,
    output: dict[str, Any],
    chars: int,
    status_: str = "draft",
) -> AIGeneration:
    g = AIGeneration(
        organization_id=member.org_id,
        project_id=project_id,
        user_id=member.user_id,
        kind=kind,
        status=status_,
        provider=get_settings().ai_provider,
        model=reply.model,
        input_chars=chars,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        output=output,
    )
    db.add(g)
    db.flush()
    return g


@router.post("/task-breakdown", response_model=BreakdownOut)
def breakdown(body: BreakdownIn, member: AIMember, db: DbSession) -> BreakdownOut:
    if not member.can_write:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Viewers cannot create tasks")
    if len(body.brief) > get_settings().ai_max_brief_chars:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"brief is limited to {get_settings().ai_max_brief_chars} characters",
        )
    project = _project(db, member, body.project_id, writable=True)
    try:
        draft, reply = task_breakdown(make_provider(get_settings()), body.brief, project.name)
    except AIError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    g = _record(
        db, member, project.id, "task_breakdown", reply, draft.model_dump(), len(body.brief)
    )
    db.commit()
    return BreakdownOut(
        generation_id=g.id, provider=get_settings().ai_provider, model=g.model, draft=draft
    )


def _draft(db: DbSession, member: Member, gen_id: int) -> AIGeneration:
    g = get_owned(db, AIGeneration, gen_id, member, "Draft")
    if g.kind != "task_breakdown" or g.user_id != member.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Draft not found")
    if g.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This draft was already {g.status}")
    return g


@router.post("/generations/{gen_id}/confirm", response_model=list[TaskOut], status_code=201)
def confirm(gen_id: int, body: ConfirmIn, member: Writer, db: DbSession) -> list[TaskOut]:
    """Saves the user's reviewed (possibly edited) tasks; the model output is not trusted here."""
    g = _draft(db, member, gen_id)
    assert g.project_id is not None
    created: list[Task] = []
    today = date.today()
    for d in body.tasks:
        due = today + timedelta(days=d.due_in_days) if d.due_in_days is not None else None
        t = create_task_obj(
            db,
            member,
            TaskIn(
                project_id=g.project_id,
                title=d.title,
                description=d.description,
                priority=d.priority,
                due_date=due,
            ),
            verb="created_from_ai_draft",
        )
        created.append(t)
        for s in d.subtasks:
            create_task_obj(
                db,
                member,
                TaskIn(project_id=g.project_id, title=s, parent_task_id=t.id),
                verb="created_from_ai_draft",
            )
    g.status, g.decided_at = "confirmed", utcnow()
    g.output = {**g.output, "confirmed_tasks": [d.model_dump() for d in body.tasks]}
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="ai.confirm",
        entity_type="ai_generation",
        entity_id=str(g.id),
        details={"tasks": len(created), "subtasks": sum(len(d.subtasks) for d in body.tasks)},
    )
    db.commit()
    return task_out(db, created)


@router.post("/generations/{gen_id}/discard", status_code=204)
def discard(gen_id: int, member: CurrentMember, db: DbSession) -> None:
    g = _draft(db, member, gen_id)
    g.status, g.decided_at = "discarded", utcnow()
    db.commit()


@router.post("/summarize", response_model=SummaryOut)
def summarize_project(body: SummarizeIn, member: AIMember, db: DbSession) -> SummaryOut:
    project = _project(db, member, body.project_id)
    data = project_snapshot(db, member, project.id, project.name)
    try:
        result, reply = summarize(make_provider(get_settings()), data)
    except AIError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    g = _record(
        db,
        member,
        project.id,
        "summary",
        reply,
        result.model_dump(),
        len(str(data)),
        status_="confirmed",
    )
    db.commit()
    return SummaryOut(
        generation_id=g.id, provider=get_settings().ai_provider, model=g.model, result=result
    )


def project_snapshot(db: DbSession, member: Member, project_id: int, name: str) -> dict[str, Any]:
    """Only rows of the caller's organisation and this project (all members may view it)."""
    tasks = list(
        db.scalars(
            select(Task)
            .where(Task.organization_id == member.org_id, Task.project_id == project_id)
            .order_by(Task.updated_at.desc())
            .limit(200)
        )
    )
    today = date.today()
    counts = dict(
        db.execute(
            select(Task.status, func.count())
            .where(Task.organization_id == member.org_id, Task.project_id == project_id)
            .group_by(Task.status)
        ).all()
    )
    by_id = {t.id: t for t in tasks}
    events = list(
        db.scalars(
            select(ActivityEvent)
            .where(
                ActivityEvent.organization_id == member.org_id,
                ActivityEvent.project_id == project_id,
                ActivityEvent.created_at >= datetime.now().astimezone() - timedelta(days=14),
            )
            .order_by(ActivityEvent.id.desc())
            .limit(50)
        )
    )
    names = {
        u.id: u.full_name
        for u in db.scalars(
            select(User).where(
                User.id.in_(
                    {e.actor_id for e in events if e.actor_id}
                    | {t.assignee_id for t in tasks if t.assignee_id}
                )
            )
        )
    }
    return {
        "project": name,
        "counts": counts,
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status,
                "priority": t.priority,
                "due_date": t.due_date,
                "assignee": names.get(t.assignee_id or 0),
            }
            for t in tasks
        ],
        "overdue": [
            {"id": t.id, "title": t.title, "due_date": t.due_date}
            for t in tasks
            if t.due_date and t.due_date < today and t.status != "done"
        ],
        "activity": [
            {
                "actor": names.get(e.actor_id or 0, "someone"),
                "verb": e.verb,
                "task": by_id[e.task_id].title if e.task_id in by_id else "",
                "at": e.created_at,
            }
            for e in events
        ],
    }
