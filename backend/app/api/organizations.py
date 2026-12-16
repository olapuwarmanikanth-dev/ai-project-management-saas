"""Organisations, members, role changes and the invitation flow."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from app.api.auth import TokenOut, normalise_email, token_for
from app.api.deps import Admin, CurrentMember, CurrentUser, DbSession, Member, not_found
from app.core.config import get_settings
from app.core.security import new_opaque_token, sha256
from app.db.base import utcnow
from app.db.models import Invitation, Membership, Organization, Task, User
from app.services import audit, email

router = APIRouter(prefix="/api/v1", tags=["organizations"])

Role = Literal["owner", "admin", "member", "viewer"]
Name = Annotated[str, Field(min_length=1, max_length=120)]


class OrgIn(BaseModel):
    name: Name


class OrgOut(BaseModel):
    id: int
    name: str


class MemberOut(BaseModel):
    user_id: int
    email: str
    full_name: str
    role: str
    joined_at: datetime


class RoleIn(BaseModel):
    role: Role


class InviteIn(BaseModel):
    email: EmailStr
    role: Literal["admin", "member", "viewer"] = "member"


class InviteOut(BaseModel):
    id: int
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


class InviteCreatedOut(InviteOut):
    # Returned once so an admin can share the link when email is not configured.
    invite_url: str


class AcceptIn(BaseModel):
    token: Annotated[str, Field(min_length=10, max_length=200)]


@router.post("/organizations", response_model=TokenOut, status_code=201)
def create_org(body: OrgIn, current: CurrentUser, db: DbSession) -> TokenOut:
    user, _ = current
    org = Organization(name=body.name.strip())
    db.add(org)
    db.flush()
    m = Membership(organization_id=org.id, user_id=user.id, role="owner")
    db.add(m)
    db.flush()
    audit.record(
        db,
        org_id=org.id,
        actor_id=user.id,
        action="org.create",
        entity_type="organization",
        entity_id=org.id,
    )
    db.commit()
    return token_for(user, m)


@router.patch("/organizations/current", response_model=OrgOut)
def rename_org(body: OrgIn, member: Admin, db: DbSession) -> OrgOut:
    org = member.organization
    old = org.name
    org.name = body.name.strip()
    db.add(org)
    audit.record(
        db,
        org_id=org.id,
        actor_id=member.user_id,
        action="org.rename",
        entity_type="organization",
        entity_id=org.id,
        details={"from": old},
    )
    db.commit()
    return OrgOut(id=org.id, name=org.name)


@router.get("/organizations/current/members", response_model=list[MemberOut])
def list_members(member: CurrentMember, db: DbSession) -> list[MemberOut]:
    rows = db.scalars(
        select(Membership)
        .where(Membership.organization_id == member.org_id)
        .order_by(Membership.id)
    )
    return [
        MemberOut(
            user_id=m.user_id,
            email=m.user.email,
            full_name=m.user.full_name,
            role=m.role,
            joined_at=m.created_at,
        )
        for m in rows
    ]


def _membership(db: DbSession, member: Member, user_id: int) -> Membership:
    m = db.scalar(
        select(Membership).where(
            Membership.organization_id == member.org_id, Membership.user_id == user_id
        )
    )
    if m is None:
        raise not_found("Member")
    return m


def _owners(db: DbSession, org_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.organization_id == org_id, Membership.role == "owner")
        )
        or 0
    )


def _check_can_manage(member: Member, target: Membership, new_role: str | None = None) -> None:
    if member.role == "admin" and (target.role == "owner" or new_role == "owner"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can manage owners")


@router.patch("/members/{user_id}", response_model=MemberOut)
def change_role(user_id: int, body: RoleIn, member: Admin, db: DbSession) -> MemberOut:
    target = _membership(db, member, user_id)
    _check_can_manage(member, target, body.role)
    if target.role == "owner" and body.role != "owner" and _owners(db, member.org_id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner")
    old = target.role
    target.role = body.role
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="member.role_change",
        entity_type="user",
        entity_id=user_id,
        details={"from": old, "to": body.role},
    )
    db.commit()
    return MemberOut(
        user_id=target.user_id,
        email=target.user.email,
        full_name=target.user.full_name,
        role=target.role,
        joined_at=target.created_at,
    )


@router.delete("/members/{user_id}", status_code=204)
def remove_member(user_id: int, member: Admin, db: DbSession) -> Response:
    target = _membership(db, member, user_id)
    _check_can_manage(member, target)
    if target.role == "owner" and _owners(db, member.org_id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "An organization needs at least one owner")
    # Unassign their tasks in this organisation; their history stays.
    for t in db.scalars(
        select(Task).where(Task.organization_id == member.org_id, Task.assignee_id == user_id)
    ):
        t.assignee_id = None
    db.delete(target)
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="member.remove",
        entity_type="user",
        entity_id=user_id,
        details={"role": target.role},
    )
    db.commit()
    return Response(status_code=204)


def _invite_out(i: Invitation) -> InviteOut:
    return InviteOut(
        id=i.id,
        email=i.email,
        role=i.role,
        expires_at=i.expires_at,
        accepted_at=i.accepted_at,
        revoked_at=i.revoked_at,
    )


@router.post("/invitations", response_model=InviteCreatedOut, status_code=201)
def invite(body: InviteIn, member: Admin, db: DbSession) -> InviteCreatedOut:
    addr = normalise_email(body.email)
    existing_user = db.scalar(select(User).where(User.email == addr))
    if existing_user and db.scalar(
        select(Membership).where(
            Membership.organization_id == member.org_id, Membership.user_id == existing_user.id
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "This person is already a member")
    # One open invitation per address: revoke older ones.
    for old in db.scalars(
        select(Invitation).where(
            Invitation.organization_id == member.org_id,
            Invitation.email == addr,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ):
        old.revoked_at = utcnow()
    token, digest = new_opaque_token()
    inv = Invitation(
        organization_id=member.org_id,
        email=addr,
        role=body.role,
        token_hash=digest,
        invited_by_id=member.user_id,
        expires_at=utcnow() + timedelta(hours=get_settings().invitation_ttl_hours),
    )
    db.add(inv)
    db.flush()
    url = f"{get_settings().public_app_url}/invite?token={token}"
    email.send(
        db,
        addr,
        f"You are invited to {member.organization.name} on TaskFlow",
        f"{member.user.full_name} invited you as {body.role}.\nAccept: {url}\n"
        "The link works once and only for this email address.",
    )
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="invitation.create",
        entity_type="invitation",
        entity_id=inv.id,
        details={"role": body.role},
    )
    db.commit()
    return InviteCreatedOut(**_invite_out(inv).model_dump(), invite_url=url)


@router.get("/invitations", response_model=list[InviteOut])
def list_invites(member: Admin, db: DbSession) -> list[InviteOut]:
    rows = db.scalars(
        select(Invitation)
        .where(Invitation.organization_id == member.org_id)
        .order_by(Invitation.id.desc())
        .limit(200)
    )
    return [_invite_out(i) for i in rows]


@router.delete("/invitations/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, member: Admin, db: DbSession) -> Response:
    inv = db.get(Invitation, invite_id)
    if inv is None or inv.organization_id != member.org_id:
        raise not_found("Invitation")
    if inv.accepted_at is None and inv.revoked_at is None:
        inv.revoked_at = utcnow()
        audit.record(
            db,
            org_id=member.org_id,
            actor_id=member.user_id,
            action="invitation.revoke",
            entity_type="invitation",
            entity_id=inv.id,
        )
        db.commit()
    return Response(status_code=204)


@router.post("/invitations/accept", response_model=TokenOut)
def accept_invite(body: AcceptIn, current: CurrentUser, db: DbSession) -> TokenOut:
    """The signed-in user's email must match the invited address."""
    user, _ = current
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == sha256(body.token)))
    bad = HTTPException(status.HTTP_400_BAD_REQUEST, "This invitation is invalid or expired")
    if inv is None or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
        raise bad
    if inv.email != user.email:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This invitation was sent to a different email address"
        )
    m = db.scalar(
        select(Membership).where(
            Membership.organization_id == inv.organization_id, Membership.user_id == user.id
        )
    )
    if m is None:
        m = Membership(organization_id=inv.organization_id, user_id=user.id, role=inv.role)
        db.add(m)
    inv.accepted_at = utcnow()
    db.flush()
    audit.record(
        db,
        org_id=inv.organization_id,
        actor_id=user.id,
        action="invitation.accept",
        entity_type="invitation",
        entity_id=inv.id,
        details={"role": inv.role},
    )
    db.commit()
    return token_for(user, m)
