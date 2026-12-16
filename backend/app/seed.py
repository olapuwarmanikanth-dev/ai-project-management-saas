"""Fictional demo data. Every person, company and task here is invented."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    ActivityEvent,
    Comment,
    Label,
    Membership,
    Organization,
    Project,
    Task,
    User,
)

DEMO_USERS = [
    ("owner@example.com", "Olivia Owner", "owner"),
    ("admin@example.com", "Arjun Admin", "admin"),
    ("member@example.com", "Maya Member", "member"),
    ("viewer@example.com", "Victor Viewer", "viewer"),
]
LABELS = [
    ("frontend", "#2563eb"),
    ("backend", "#16a34a"),
    ("bug", "#dc2626"),
    ("design", "#9333ea"),
    ("research", "#ca8a04"),
]

# (project, title, status, priority, due offset days or None, assignee index, labels, done days ago)
TASKS: list[tuple[int, str, str, str, int | None, int | None, list[str], int | None]] = [
    (0, "Draft landing page copy", "done", "medium", -6, 2, ["design"], 9),
    (0, "Design hero illustration", "done", "low", -4, 2, ["design"], 6),
    (0, "Build signup form", "in_review", "high", 2, 2, ["frontend"], None),
    (0, "Set up analytics events", "in_progress", "medium", 5, 1, ["frontend", "backend"], None),
    (0, "Fix broken pricing link", "todo", "urgent", -2, 2, ["bug", "frontend"], None),
    (0, "Accessibility audit", "todo", "high", 9, 1, ["frontend"], None),
    (0, "Write launch email", "todo", "medium", 12, None, [], None),
    (0, "Collect beta testimonials", "done", "low", -10, 0, ["research"], 12),
    (1, "Interview five customers", "done", "high", -8, 0, ["research"], 8),
    (1, "Summarise interview notes", "done", "medium", -5, 1, ["research"], 4),
    (1, "Define onboarding metrics", "in_progress", "medium", 1, 1, ["backend"], None),
    (1, "Prototype checklist widget", "in_progress", "high", 0, 2, ["frontend", "design"], None),
    (1, "API for checklist progress", "todo", "high", 6, 1, ["backend"], None),
    (1, "Empty state illustrations", "todo", "low", 15, None, ["design"], None),
    (1, "Investigate slow dashboard query", "todo", "urgent", -1, 1, ["bug", "backend"], None),
    (2, "Choose ticketing tool", "done", "medium", -12, 0, [], 13),
    (2, "Migrate macros", "done", "medium", -3, 2, [], 2),
    (2, "Train support team", "in_progress", "high", 3, 0, [], None),
    (2, "Update help-centre articles", "todo", "medium", 20, 2, [], None),
    (2, "Retire old inbox", "todo", "low", 25, None, [], None),
]
SUBTASKS = {
    2: ["Email validation", "Password strength meter", "Success state"],
    11: ["Wireframe", "Clickable prototype"],
}
PROJECTS = [
    ("Website relaunch", "New marketing site for the spring launch."),
    ("Customer onboarding", "Shorten time-to-value for new accounts."),
    ("Support tooling", "Move support to the new ticketing tool."),
]


def seed(db: Session, password: str, today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    users = [
        User(email=e, full_name=n, password_hash=hash_password(password)) for e, n, _ in DEMO_USERS
    ]
    outsider = User(
        email="other@example.com", full_name="Oscar Other", password_hash=hash_password(password)
    )
    org = Organization(name="Acme Demo Studio")
    other_org = Organization(name="Other Company (isolation demo)")
    db.add_all([*users, outsider, org, other_org])
    db.flush()
    for u, (_, _, role) in zip(users, DEMO_USERS, strict=True):
        db.add(Membership(organization_id=org.id, user_id=u.id, role=role))
    db.add(Membership(organization_id=other_org.id, user_id=outsider.id, role="owner"))
    labels = {n: Label(organization_id=org.id, name=n, color=c) for n, c in LABELS}
    projects = [
        Project(organization_id=org.id, name=n, description=d, created_by_id=users[0].id)
        for n, d in PROJECTS
    ]
    secret = Project(
        organization_id=other_org.id, name="Confidential roadmap", created_by_id=outsider.id
    )
    db.add_all([*labels.values(), *projects, secret])
    db.flush()
    db.add(
        Task(
            organization_id=other_org.id,
            project_id=secret.id,
            title="Other company task",
            created_by_id=outsider.id,
        )
    )

    def at(days_ago: int, hour: int = 10) -> datetime:
        return datetime.combine(today - timedelta(days=days_ago), time(hour), tzinfo=UTC)

    tasks: list[Task] = []
    for i, (pi, title, st, pr, due, ai, lbls, done_ago) in enumerate(TASKS):
        created = at(14 - (i % 7))
        t = Task(
            organization_id=org.id,
            project_id=projects[pi].id,
            title=title,
            status=st,
            priority=pr,
            due_date=today + timedelta(days=due) if due is not None else None,
            assignee_id=users[ai].id if ai is not None else None,
            position=float(i),
            created_by_id=users[0].id,
            created_at=created,
            updated_at=created,
            completed_at=at(done_ago, 16) if done_ago is not None else None,
        )
        t.labels = [labels[x] for x in lbls]
        db.add(t)
        tasks.append(t)
    db.flush()
    for i, t in enumerate(tasks):
        db.add(
            ActivityEvent(
                organization_id=org.id,
                project_id=t.project_id,
                task_id=t.id,
                actor_id=users[0].id,
                verb="created",
                details={"title": t.title},
                created_at=t.created_at,
            )
        )
        if t.completed_at:
            db.add(
                ActivityEvent(
                    organization_id=org.id,
                    project_id=t.project_id,
                    task_id=t.id,
                    actor_id=t.assignee_id,
                    verb="updated",
                    details={"status": {"from": "in_progress", "to": "done"}},
                    created_at=t.completed_at,
                )
            )
        for n, title in enumerate(SUBTASKS.get(i, [])):
            db.add(
                Task(
                    organization_id=org.id,
                    project_id=t.project_id,
                    parent_task_id=t.id,
                    title=title,
                    status="done" if n == 0 else "todo",
                    position=float(n),
                    created_by_id=users[0].id,
                    assignee_id=t.assignee_id,
                    completed_at=at(1) if n == 0 else None,
                )
            )
    db.add_all(
        [
            Comment(
                organization_id=org.id,
                task_id=tasks[2].id,
                author_id=users[1].id,
                body="Can we show the password rules before the user types?",
            ),
            Comment(
                organization_id=org.id,
                task_id=tasks[2].id,
                author_id=users[2].id,
                body="Yes, added under the field. Ready for review.",
            ),
            Comment(
                organization_id=org.id,
                task_id=tasks[14].id,
                author_id=users[1].id,
                body="The workload query does a full scan; adding an index next.",
            ),
        ]
    )
    db.commit()
    return {"users": len(users) + 1, "projects": len(projects), "tasks": len(tasks)}
