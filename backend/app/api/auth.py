"""Registration, sign-in/out, password reset (outbox or SMTP), organisation switch, profile."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.api.deps import CurrentMember, DbSession
from app.core.config import get_settings
from app.core.ratelimit import rate_limit
from app.core.security import (
    create_access_token,
    hash_password,
    new_opaque_token,
    sha256,
    verify_password,
)
from app.db.base import utcnow
from app.db.models import Membership, Organization, PasswordReset, User
from app.services import audit, email

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
AuthLimit = Depends(rate_limit("auth", lambda: get_settings().auth_rate_limit_per_minute))

Password = Annotated[str, Field(min_length=10, max_length=200)]


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: Annotated[str, Field(min_length=1, max_length=200)]
    password: Password
    organization_name: Annotated[str | None, Field(max_length=120)] = None


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=200)]
    organization_id: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    organization_id: int
    role: str


class OrgMembershipOut(BaseModel):
    organization_id: int
    organization_name: str
    role: str


class MeOut(BaseModel):
    id: int
    email: str
    full_name: str
    organization_id: int
    organization_name: str
    role: str
    memberships: list[OrgMembershipOut]


class ResetRequestIn(BaseModel):
    email: EmailStr


class ResetConfirmIn(BaseModel):
    token: Annotated[str, Field(min_length=10, max_length=200)]
    new_password: Password


class SwitchIn(BaseModel):
    organization_id: int


def normalise_email(value: str) -> str:
    return value.strip().lower()


def memberships(db: DbSession, user_id: int) -> list[Membership]:
    return list(
        db.scalars(select(Membership).where(Membership.user_id == user_id).order_by(Membership.id))
    )


def token_for(user: User, m: Membership) -> TokenOut:
    token, expires_in = create_access_token(user.id, m.organization_id, user.token_version)
    return TokenOut(
        access_token=token, expires_in=expires_in, organization_id=m.organization_id, role=m.role
    )


@router.post("/register", response_model=TokenOut, status_code=201, dependencies=[AuthLimit])
def register(body: RegisterIn, db: DbSession) -> TokenOut:
    addr = normalise_email(body.email)
    if db.scalar(select(User).where(User.email == addr)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(
        email=addr, full_name=body.full_name.strip(), password_hash=hash_password(body.password)
    )
    org = Organization(
        name=(body.organization_name or f"{body.full_name.strip()}'s workspace")[:120]
    )
    db.add_all([user, org])
    db.flush()
    m = Membership(organization_id=org.id, user_id=user.id, role="owner")
    db.add(m)
    db.flush()
    audit.record(
        db,
        org_id=org.id,
        actor_id=user.id,
        action="auth.register",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return token_for(user, m)


@router.post("/login", response_model=TokenOut, dependencies=[AuthLimit])
def login(body: LoginIn, db: DbSession) -> TokenOut:
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    user = db.scalar(select(User).where(User.email == normalise_email(body.email)))
    ok = verify_password(body.password, user.password_hash if user else None)
    if user is None or not ok or not user.is_active:
        audit.record(db, org_id=None, actor_id=None, action="auth.login_failed", entity_type="user")
        db.commit()
        raise invalid
    chosen = next(
        (
            m
            for m in memberships(db, user.id)
            if body.organization_id is None or m.organization_id == body.organization_id
        ),
        None,
    )
    if chosen is None:
        raise invalid
    audit.record(
        db,
        org_id=chosen.organization_id,
        actor_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()
    return token_for(user, chosen)


@router.post("/logout", status_code=204)
def logout(member: CurrentMember, db: DbSession) -> None:
    """Revokes every token of this user (all devices)."""
    member.user.token_version += 1
    audit.record(
        db,
        org_id=member.org_id,
        actor_id=member.user_id,
        action="auth.logout",
        entity_type="user",
        entity_id=member.user_id,
    )
    db.commit()


@router.post("/password-reset/request", status_code=202, dependencies=[AuthLimit])
def request_reset(body: ResetRequestIn, db: DbSession) -> dict[str, str]:
    """Always 202, whether or not the email exists (no account enumeration)."""
    user = db.scalar(select(User).where(User.email == normalise_email(body.email)))
    if user is not None and user.is_active:
        token, digest = new_opaque_token()
        ttl = timedelta(minutes=get_settings().password_reset_ttl_minutes)
        db.add(PasswordReset(user_id=user.id, token_hash=digest, expires_at=utcnow() + ttl))
        link = f"{get_settings().public_app_url}/reset-password?token={token}"
        email.send(
            db,
            user.email,
            "Reset your TaskFlow password",
            f"Use this link within {int(ttl.total_seconds() // 60)} minutes:\n{link}\n"
            "If you did not ask for this, ignore this email.",
        )
        audit.record(
            db,
            org_id=None,
            actor_id=user.id,
            action="auth.reset_requested",
            entity_type="user",
            entity_id=user.id,
        )
        db.commit()
    return {"status": "If the account exists, a reset link has been sent."}


@router.post("/password-reset/confirm", status_code=204, dependencies=[AuthLimit])
def confirm_reset(body: ResetConfirmIn, db: DbSession) -> None:
    pr = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == sha256(body.token)))
    if pr is None or pr.used_at is not None or pr.expires_at < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or expired")
    user = db.get(User, pr.user_id)
    assert user is not None
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # signs out every session
    pr.used_at = utcnow()
    audit.record(
        db,
        org_id=None,
        actor_id=user.id,
        action="auth.password_reset",
        entity_type="user",
        entity_id=user.id,
    )
    db.commit()


@router.post("/switch-organization", response_model=TokenOut)
def switch(body: SwitchIn, member: CurrentMember, db: DbSession) -> TokenOut:
    m = db.scalar(
        select(Membership).where(
            Membership.user_id == member.user_id, Membership.organization_id == body.organization_id
        )
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found")
    return token_for(member.user, m)


@router.get("/me", response_model=MeOut)
def me(member: CurrentMember, db: DbSession) -> MeOut:
    return MeOut(
        id=member.user_id,
        email=member.user.email,
        full_name=member.user.full_name,
        organization_id=member.org_id,
        organization_name=member.organization.name,
        role=member.role,
        memberships=[
            OrgMembershipOut(
                organization_id=m.organization_id,
                organization_name=m.organization.name,
                role=m.role,
            )
            for m in memberships(db, member.user_id)
        ],
    )
