"""Projects, tasks, subtasks, filters, calendar, comments, attachments, activity, labels."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from conftest import TODAY, Api
from sqlalchemy import select

from app.db.models import AuditEvent, Notification, Project


def _project(api: Api, name: str = "Website relaunch") -> int:
    with api.db() as db:
        pid = db.scalar(select(Project.id).where(Project.name == name))
    assert pid
    return pid


def _task(api: Api, who: str = "owner", **kw: Any) -> dict[str, Any]:
    body = {"project_id": _project(api), "title": "New task"} | kw
    r = api.post(who, "/api/v1/tasks", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_task_lifecycle_records_activity_and_completion(api: Api) -> None:
    t = _task(api, title="Ship it", priority="high", due_date=str(TODAY), label_ids=[1, 2])
    assert [lb["name"] for lb in t["labels"]] == ["backend", "frontend"]
    for st in ("in_progress", "in_review", "done"):
        r = api.patch("member", f"/api/v1/tasks/{t['id']}", json={"status": st})
        assert r.status_code == 200
    assert r.json()["completed_at"] is not None and r.json()["overdue"] is False
    reopened = api.patch("member", f"/api/v1/tasks/{t['id']}", json={"status": "todo"}).json()
    assert reopened["completed_at"] is None
    verbs = [
        (e["verb"], e["details"].get("status"))
        for e in api.get("viewer", f"/api/v1/tasks/{t['id']}/activity").json()
    ]
    assert verbs[0] == ("updated", {"from": "done", "to": "todo"})
    assert verbs[-1][0] == "created"
    assert (
        api.patch("member", f"/api/v1/tasks/{t['id']}", json={"status": "blocked"}).status_code
        == 422
    )


def test_subtasks_stay_one_level_and_in_the_same_project(api: Api) -> None:
    parent = _task(api, title="Parent")
    child = _task(api, title="Child", parent_task_id=parent["id"])
    assert _task(api, title="Child 2", parent_task_id=parent["id"], status="done")
    got = api.get("owner", f"/api/v1/tasks/{parent['id']}").json()
    assert (got["subtask_count"], got["subtasks_done"]) == (2, 1)
    assert (
        api.post(
            "owner",
            "/api/v1/tasks",
            json={"project_id": _project(api), "title": "x", "parent_task_id": child["id"]},
        ).status_code
        == 422
    )
    assert (
        api.post(
            "owner",
            "/api/v1/tasks",
            json={
                "project_id": _project(api, "Support tooling"),
                "title": "x",
                "parent_task_id": parent["id"],
            },
        ).status_code
        == 422
    )
    subs = api.get("owner", "/api/v1/tasks", params={"parent_id": parent["id"]}).json()
    assert {s["title"] for s in subs["items"]} == {"Child", "Child 2"}
    top = api.get("owner", "/api/v1/tasks", params={"project_id": _project(api)}).json()
    assert "Child" not in {s["title"] for s in top["items"]}


def test_filters_search_sort_and_pagination(api: Api) -> None:
    pid = _project(api)
    all_ = api.get("owner", "/api/v1/tasks", params={"project_id": pid, "limit": 200}).json()
    assert all_["total"] == 8
    urgent = api.get("owner", "/api/v1/tasks", params={"priority": "urgent"}).json()
    assert {t["title"] for t in urgent["items"]} == {
        "Fix broken pricing link",
        "Investigate slow dashboard query",
    }
    two = api.get(
        "owner", "/api/v1/tasks", params={"status": ["todo", "in_review"], "project_id": pid}
    ).json()
    assert {t["status"] for t in two["items"]} == {"todo", "in_review"}
    assert api.get("owner", "/api/v1/tasks", params={"q": "PRICING"}).json()["total"] == 1
    assert api.get("owner", "/api/v1/tasks", params={"q": "100%_"}).json()["total"] == 0
    assert api.get("owner", "/api/v1/tasks", params={"q": "' OR 1=1 --"}).json()["total"] == 0
    overdue = api.get("owner", "/api/v1/tasks", params={"overdue": True}).json()
    assert overdue["total"] == 2 and all(t["overdue"] for t in overdue["items"])
    by_label = api.get("owner", "/api/v1/tasks", params={"label_id": 3}).json()  # bug
    assert by_label["total"] == 2
    mine = api.get("owner", "/api/v1/tasks", params={"assignee_id": 3, "limit": 200}).json()
    assert all(t["assignee_id"] == 3 for t in mine["items"]) and mine["total"] >= 5
    unassigned = api.get("owner", "/api/v1/tasks", params={"unassigned": True}).json()
    assert all(t["assignee_id"] is None for t in unassigned["items"])
    due = api.get(
        "owner", "/api/v1/tasks", params={"sort": "due", "order": "asc", "project_id": pid}
    ).json()["items"]
    dates = [t["due_date"] for t in due if t["due_date"]]
    assert dates == sorted(dates) and due[-1]["due_date"] is not None
    prio = api.get(
        "owner", "/api/v1/tasks", params={"sort": "priority", "order": "desc", "project_id": pid}
    ).json()["items"]
    assert prio[0]["priority"] == "urgent"
    page1 = api.get("owner", "/api/v1/tasks", params={"project_id": pid, "limit": 3}).json()
    page3 = api.get(
        "owner", "/api/v1/tasks", params={"project_id": pid, "limit": 3, "offset": 6}
    ).json()
    assert len(page1["items"]) == 3 and len(page3["items"]) == 2
    assert api.get("owner", "/api/v1/tasks", params={"sort": "id; drop"}).status_code == 422
    assert api.get("owner", "/api/v1/tasks", params={"limit": 1000}).status_code == 422


def test_calendar_month(api: Api) -> None:
    month = TODAY.strftime("%Y-%m")
    items = api.get("viewer", "/api/v1/tasks/calendar", params={"month": month}).json()
    assert items and all(t["due_date"].startswith(month) for t in items)
    assert (
        api.get("viewer", "/api/v1/tasks/calendar", params={"month": "2026-13"}).status_code == 422
    )


def test_comments_notify_assignee_and_creator_with_preferences(api: Api) -> None:
    t = _task(api, "admin", title="Review copy", assignee_id=3)
    api.put("owner", "/api/v1/notifications/preferences", json={"comment": False})
    c = api.post("member", f"/api/v1/tasks/{t['id']}/comments", json={"body": "Looks good"})
    assert c.status_code == 201
    api.post("owner", f"/api/v1/tasks/{t['id']}/comments", json={"body": "Thanks"})
    with api.db() as db:
        rows = {(n.user_id, n.kind) for n in db.scalars(select(Notification))}
    assert (3, "assigned") in rows  # member was assigned by admin
    assert (2, "comment") in rows  # admin created it
    assert (3, "comment") in rows  # owner commented on member's task
    assert (1, "comment") not in rows  # owner never commented on by others / prefs
    listed = api.get("viewer", f"/api/v1/tasks/{t['id']}/comments").json()
    assert [x["body"] for x in listed] == ["Looks good", "Thanks"]
    n = api.get("member", "/api/v1/notifications").json()
    assert n["unread"] == 2
    api.post("member", "/api/v1/notifications/read-all")
    assert api.get("member", "/api/v1/notifications").json()["unread"] == 0
    assert (
        api.put("member", "/api/v1/notifications/preferences", json={"spam": True}).status_code
        == 422
    )


def test_attachment_metadata_is_validated_and_never_served(api: Api) -> None:
    t = _task(api)
    ok = api.post(
        "member",
        f"/api/v1/tasks/{t['id']}/attachments",
        json={
            "filename": "spec.pdf",
            "content_type": "application/pdf",
            "size_bytes": 2048,
            "url": "https://files.example.com/spec.pdf",
        },
    )
    assert ok.status_code == 201 and "url" in ok.json()
    for bad in (
        {"filename": "../../etc/passwd", "content_type": "text/plain", "size_bytes": 1},
        {"filename": "x.exe", "content_type": "application/x-msdownload", "size_bytes": 1},
        {"filename": "big.zip", "content_type": "application/zip", "size_bytes": 10**12},
        {
            "filename": "a.png",
            "content_type": "image/png",
            "size_bytes": 1,
            "url": "javascript:alert(1)",
        },
        {"filename": "a.png", "content_type": "image/png", "size_bytes": 0},
    ):
        r = api.post("member", f"/api/v1/tasks/{t['id']}/attachments", json=bad)
        assert r.status_code == 422, bad
    aid = ok.json()["id"]
    assert api.delete("member", f"/api/v1/attachments/{aid}").status_code == 204
    with api.db() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "attachment.delete"))


def test_archived_projects_are_read_only_and_hidden_from_lists(api: Api) -> None:
    pid = _project(api)
    assert api.patch("owner", f"/api/v1/projects/{pid}", json={"archived": True}).status_code == 200
    assert pid not in [p["id"] for p in api.get("owner", "/api/v1/projects").json()]
    assert pid in [
        p["id"]
        for p in api.get("owner", "/api/v1/projects", params={"include_archived": True}).json()
    ]
    assert (
        api.post("owner", "/api/v1/tasks", json={"project_id": pid, "title": "x"}).status_code
        == 409
    )
    assert api.get("owner", f"/api/v1/tasks?project_id={pid}").json()["total"] == 8


def test_project_delete_is_admin_only_and_audited(api: Api) -> None:
    pid = _project(api, "Support tooling")
    projects = {p["name"]: p for p in api.get("owner", "/api/v1/projects").json()}
    assert projects["Support tooling"]["task_counts"] == {"done": 2, "in_progress": 1, "todo": 2}
    assert api.delete("admin", f"/api/v1/projects/{pid}").status_code == 204
    with api.db() as db:
        ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "project.delete"))
        assert ev is not None and ev.details["tasks"] == 5


def test_labels_are_unique_per_organisation(api: Api) -> None:
    assert api.post("member", "/api/v1/labels", json={"name": "Frontend"}).status_code == 409
    r = api.post("member", "/api/v1/labels", json={"name": "ops", "color": "#123abc"})
    assert r.status_code == 201
    assert (
        api.post("member", "/api/v1/labels", json={"name": "x", "color": "red"}).status_code == 422
    )
    assert api.post("other", "/api/v1/labels", json={"name": "frontend"}).status_code == 201


def test_overdue_flag_and_due_dates(api: Api) -> None:
    t = _task(api, due_date=str(TODAY - timedelta(days=1)))
    assert t["overdue"] is True
    done = api.patch("owner", f"/api/v1/tasks/{t['id']}", json={"status": "done"}).json()
    assert done["overdue"] is False
