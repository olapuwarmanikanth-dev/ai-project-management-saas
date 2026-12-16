"""Authentication, roles, invitations and tenant isolation (IDOR / cross-tenant access)."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

import pytest
from conftest import PASSWORD, Api
from sqlalchemy import select, update

from app.db.base import utcnow
from app.db.models import AuditEvent, EmailOutbox, Invitation, PasswordReset, Project, Task


def _ids(api: Api) -> dict[str, Any]:
    with api.db() as db:
        mine = db.scalar(select(Project).where(Project.organization_id == 1).order_by(Project.id))
        theirs = db.scalar(select(Project).where(Project.organization_id == 2))
        their_task = db.scalar(select(Task).where(Task.organization_id == 2))
        my_task = db.scalar(
            select(Task)
            .where(Task.organization_id == 1, Task.parent_task_id.is_(None))
            .order_by(Task.id)
        )
    assert mine and theirs and their_task and my_task
    return {
        "project": mine.id,
        "their_project": theirs.id,
        "their_task": their_task.id,
        "task": my_task.id,
    }


# --- authentication -----------------------------------------------------------------------------


def test_register_creates_an_owned_workspace_and_rejects_duplicates(api: Api) -> None:
    r = api.client.post(
        "/api/v1/auth/register",
        json={
            "email": "New.Person@Example.com",
            "full_name": "New Person",
            "password": "long-enough-1",
        },
    )
    assert r.status_code == 201 and r.json()["role"] == "owner"
    me = api.client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}
    ).json()
    assert me["email"] == "new.person@example.com"
    assert me["organization_name"] == "New Person's workspace"
    dup = api.client.post(
        "/api/v1/auth/register",
        json={"email": "new.person@example.com", "full_name": "X", "password": "long-enough-1"},
    )
    assert dup.status_code == 409
    short = api.client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "full_name": "A", "password": "short"},
    )
    assert short.status_code == 422


def test_login_errors_do_not_reveal_which_part_was_wrong(api: Api) -> None:
    a = api.client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "x"})
    b = api.client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_logout_revokes_every_token(api: Api) -> None:
    h = api.h("member")
    assert api.client.get("/api/v1/auth/me", headers=h).status_code == 200
    assert api.client.post("/api/v1/auth/logout", headers=h).status_code == 204
    assert api.client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_password_reset_flow_through_the_outbox(api: Api) -> None:
    h_before = api.h("member")
    r = api.client.post("/api/v1/auth/password-reset/request", json={"email": "member@example.com"})
    unknown = api.client.post(
        "/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"}
    )
    assert r.status_code == unknown.status_code == 202 and r.json() == unknown.json()
    with api.db() as db:
        mail = db.scalar(select(EmailOutbox).where(EmailOutbox.to_email == "member@example.com"))
        assert mail is not None and mail.status == "held"  # email not configured
        token_hash = db.scalar(select(PasswordReset.token_hash))
        assert token_hash and token_hash not in mail.body  # only the hash is stored
    token = re.search(r"token=([\w-]+)", mail.body).group(1)  # type: ignore[union-attr]
    ok = api.client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "a-brand-new-password"},
    )
    assert ok.status_code == 204
    again = api.client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "another-password-2"},
    )
    assert again.status_code == 400  # single use
    assert api.client.get("/api/v1/auth/me", headers=h_before).status_code == 401
    assert (
        api.client.post(
            "/api/v1/auth/login", json={"email": "member@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        api.client.post(
            "/api/v1/auth/login",
            json={"email": "member@example.com", "password": "a-brand-new-password"},
        ).status_code
        == 200
    )


def test_expired_reset_token_is_refused(api: Api) -> None:
    api.client.post("/api/v1/auth/password-reset/request", json={"email": "viewer@example.com"})
    with api.db() as db:
        body = db.scalar(select(EmailOutbox.body))
        db.execute(update(PasswordReset).values(expires_at=utcnow() - timedelta(minutes=1)))
        db.commit()
    token = re.search(r"token=([\w-]+)", body or "").group(1)  # type: ignore[union-attr]
    r = api.client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "a-brand-new-password"},
    )
    assert r.status_code == 400


def test_login_is_rate_limited(api: Api) -> None:
    codes = [
        api.client.post(
            "/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong"}
        ).status_code
        for _ in range(12)
    ]
    assert codes[-1] == 429 and codes[0] == 401


def test_tampered_or_foreign_org_token_is_rejected(api: Api) -> None:
    import jwt

    from app.core.config import get_settings

    forged = jwt.encode(
        {"sub": "5", "org": 1, "tv": 0, "exp": 9999999999},
        get_settings().jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    # user 5 (other@example.com) is not a member of org 1
    assert (
        api.client.get(
            "/api/v1/projects", headers={"Authorization": f"Bearer {forged}"}
        ).status_code
        == 401
    )
    bad = jwt.encode(
        {"sub": "1", "org": 1, "tv": 0, "exp": 9999999999}, "wrong-secret", algorithm="HS256"
    )
    assert (
        api.client.get("/api/v1/projects", headers={"Authorization": f"Bearer {bad}"}).status_code
        == 401
    )


# --- tenant isolation ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "method,url",
    [
        ("get", "/api/v1/projects/{their_project}"),
        ("patch", "/api/v1/projects/{their_project}"),
        ("delete", "/api/v1/projects/{their_project}"),
        ("get", "/api/v1/tasks/{their_task}"),
        ("patch", "/api/v1/tasks/{their_task}"),
        ("delete", "/api/v1/tasks/{their_task}"),
        ("get", "/api/v1/tasks/{their_task}/comments"),
        ("post", "/api/v1/tasks/{their_task}/comments"),
        ("get", "/api/v1/tasks/{their_task}/attachments"),
        ("get", "/api/v1/tasks/{their_task}/activity"),
        ("get", "/api/v1/projects/{their_project}/export.csv"),
        ("get", "/api/v1/tasks?project_id={their_project}"),
        ("get", "/api/v1/dashboard?project_id={their_project}"),
    ],
)
def test_other_organisations_objects_are_404(api: Api, method: str, url: str) -> None:
    ids = _ids(api)
    body = {"name": "x", "title": "x", "body": "x"} if method in ("post", "patch") else None
    r = getattr(api, method)("owner", url.format(**ids), **({"json": body} if body else {}))
    assert r.status_code == 404, (url, r.status_code, r.text)
    with api.db() as db:  # and nothing changed
        assert db.get(Task, ids["their_task"]).title == "Other company task"  # type: ignore[union-attr]
        assert db.get(Project, ids["their_project"]) is not None


def test_lists_and_search_never_include_other_organisations(api: Api) -> None:
    tasks = api.get("owner", "/api/v1/tasks", params={"q": "task", "limit": 200}).json()
    assert all(t["title"] != "Other company task" for t in tasks["items"])
    assert "Confidential roadmap" not in str(api.get("owner", "/api/v1/projects").json())
    other = api.get("other", "/api/v1/tasks", params={"limit": 200}).json()
    assert [t["title"] for t in other["items"]] == ["Other company task"]


def test_cross_tenant_references_in_writes_are_refused(api: Api) -> None:
    ids = _ids(api)
    other_user_id = 5
    base = {"project_id": ids["project"], "title": "Injected"}
    assert (
        api.post(
            "owner", "/api/v1/tasks", json={**base, "project_id": ids["their_project"]}
        ).status_code
        == 404
    )
    assert (
        api.post("owner", "/api/v1/tasks", json={**base, "assignee_id": other_user_id}).status_code
        == 422
    )
    assert (
        api.post(
            "owner", "/api/v1/tasks", json={**base, "parent_task_id": ids["their_task"]}
        ).status_code
        == 404
    )
    with api.db() as db:
        from app.db.models import Label

        other_label = Label(organization_id=2, name="theirs")
        db.add(other_label)
        db.commit()
        lid = other_label.id
    assert api.post("owner", "/api/v1/tasks", json={**base, "label_ids": [lid]}).status_code == 422
    assert (
        api.patch(
            "owner", f"/api/v1/tasks/{ids['task']}", json={"assignee_id": other_user_id}
        ).status_code
        == 422
    )


def test_notifications_of_other_users_are_not_reachable(api: Api) -> None:
    ids = _ids(api)
    api.post(
        "owner",
        "/api/v1/tasks",
        json={"project_id": ids["project"], "title": "For Maya", "assignee_id": 3},
    )
    nid = api.get("member", "/api/v1/notifications").json()["items"][0]["id"]
    assert api.post("admin", f"/api/v1/notifications/{nid}/read").status_code == 404
    assert api.post("other", f"/api/v1/notifications/{nid}/read").status_code == 404


# --- roles --------------------------------------------------------------------------------------


def test_viewer_is_read_only(api: Api) -> None:
    ids = _ids(api)
    assert api.get("viewer", f"/api/v1/tasks/{ids['task']}").status_code == 200
    for r in (
        api.post("viewer", "/api/v1/tasks", json={"project_id": ids["project"], "title": "x"}),
        api.patch("viewer", f"/api/v1/tasks/{ids['task']}", json={"status": "done"}),
        api.post("viewer", f"/api/v1/tasks/{ids['task']}/comments", json={"body": "hi"}),
        api.post("viewer", "/api/v1/projects", json={"name": "x"}),
        api.post("viewer", "/api/v1/labels", json={"name": "x"}),
        api.post(
            "viewer",
            "/api/v1/ai/task-breakdown",
            json={"project_id": ids["project"], "brief": "Build a thing please"},
        ),
        api.post("viewer", "/api/v1/invitations", json={"email": "z@example.com"}),
    ):
        assert r.status_code == 403, r.text


def test_members_delete_only_their_own_tasks_and_comments(api: Api) -> None:
    ids = _ids(api)
    assert api.delete("member", f"/api/v1/tasks/{ids['task']}").status_code == 403
    own = api.post(
        "member", "/api/v1/tasks", json={"project_id": ids["project"], "title": "Mine"}
    ).json()
    assert api.delete("member", f"/api/v1/tasks/{own['id']}").status_code == 204
    c = api.post("admin", f"/api/v1/tasks/{ids['task']}/comments", json={"body": "a"}).json()
    assert api.delete("member", f"/api/v1/comments/{c['id']}").status_code == 403
    assert api.delete("owner", f"/api/v1/comments/{c['id']}").status_code == 204
    assert api.delete("member", f"/api/v1/projects/{ids['project']}").status_code == 403


def test_role_changes_respect_owner_rules_and_are_audited(api: Api) -> None:
    assert api.patch("admin", "/api/v1/members/1", json={"role": "member"}).status_code == 403
    assert api.patch("admin", "/api/v1/members/3", json={"role": "owner"}).status_code == 403
    assert api.patch("admin", "/api/v1/members/3", json={"role": "viewer"}).status_code == 200
    assert api.patch("owner", "/api/v1/members/1", json={"role": "admin"}).status_code == 409
    assert api.delete("owner", "/api/v1/members/1").status_code == 409  # last owner
    assert api.patch("member", "/api/v1/members/4", json={"role": "admin"}).status_code == 403
    assert api.patch("owner", "/api/v1/members/5", json={"role": "admin"}).status_code == 404
    with api.db() as db:
        ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "member.role_change"))
        assert ev is not None and ev.details == {"from": "member", "to": "viewer"}


def test_removed_member_loses_access_immediately(api: Api) -> None:
    h = api.h("member")
    assert api.delete("admin", "/api/v1/members/3").status_code == 204
    assert api.client.get("/api/v1/projects", headers=h).status_code == 401


# --- invitations --------------------------------------------------------------------------------


def _invite(api: Api, email: str, role: str = "member") -> str:
    r = api.post("admin", "/api/v1/invitations", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    return r.json()["invite_url"].split("token=")[1]  # type: ignore[no-any-return]


def _register(api: Api, email: str) -> dict[str, str]:
    r = api.client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Invitee", "password": "long-enough-1"},
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_invitation_accept_is_single_use_and_bound_to_the_email(api: Api) -> None:
    token = _invite(api, "invitee@example.com", "viewer")
    with api.db() as db:
        assert db.scalar(select(Invitation.token_hash)) != token  # stored hashed
    stranger = _register(api, "stranger@example.com")
    r = api.client.post("/api/v1/invitations/accept", json={"token": token}, headers=stranger)
    assert r.status_code == 403
    invitee = _register(api, "invitee@example.com")
    r = api.client.post("/api/v1/invitations/accept", json={"token": token}, headers=invitee)
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    assert r.json()["organization_id"] == 1
    again = api.client.post("/api/v1/invitations/accept", json={"token": token}, headers=invitee)
    assert again.status_code == 400
    assert (
        api.post("admin", "/api/v1/invitations", json={"email": "invitee@example.com"}).status_code
        == 409
    )


def test_revoked_and_expired_invitations_fail(api: Api) -> None:
    t1 = _invite(api, "a@example.com")
    inv_id = api.get("admin", "/api/v1/invitations").json()[0]["id"]
    assert api.delete("admin", f"/api/v1/invitations/{inv_id}").status_code == 204
    t2 = _invite(api, "b@example.com")
    with api.db() as db:
        db.execute(
            update(Invitation)
            .where(Invitation.email == "b@example.com")
            .values(expires_at=utcnow() - timedelta(hours=1))
        )
        db.commit()
    for email, token in (("a@example.com", t1), ("b@example.com", t2)):
        h = _register(api, email)
        assert (
            api.client.post(
                "/api/v1/invitations/accept", json={"token": token}, headers=h
            ).status_code
            == 400
        )
    assert api.get("other", "/api/v1/invitations").json() == []
    assert api.delete("other", f"/api/v1/invitations/{inv_id}").status_code == 404


def test_switching_organisation_requires_membership(api: Api) -> None:
    r = api.post("owner", "/api/v1/organizations", json={"name": "Second org"})
    assert r.status_code == 201
    second = r.json()["organization_id"]
    assert (
        api.post(
            "owner", "/api/v1/auth/switch-organization", json={"organization_id": second}
        ).status_code
        == 200
    )
    assert (
        api.post(
            "owner", "/api/v1/auth/switch-organization", json={"organization_id": 2}
        ).status_code
        == 404
    )
    me = api.get("owner", "/api/v1/auth/me").json()
    assert {m["organization_id"] for m in me["memberships"]} == {1, second}
