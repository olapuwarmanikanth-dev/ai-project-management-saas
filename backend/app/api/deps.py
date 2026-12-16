"""Shared API dependencies: DB session, member context, role checks, tenant-scoped lookups.

Every authenticated request resolves to a ``Member``: the user, the active organisation (from the
token) and the role (re-read from the membership, never trusted from the token). Objects of other
organisations are reported as 404 so their existence is not disclosed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.core.security import decode_access_token
from app.db.models import Membership, Organization, User
from app.db.session import get_db

DbSession = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)

WRITE_ROLES = ("owner", "admin", "member")
ADMIN_ROLES = ("owner", "admin")


@dataclass(frozen=True)
class Member:
    user: User
    organization: Organization
    role: str

    @property
    def org_id(self) -> int:
        return self.organization.id

    @property
    def user_id(self) -> int:
        return self.user.id

    @property
    def can_write(self) -> bool:
        return self.role in WRITE_ROLES

    @property
    def is_admin(self) -> bool:
        return self.role in ADMIN_ROLES


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current(
    request: Request,
    db: DbSession,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> tuple[User, int]:
    if creds is None:
        raise _unauthorized()
    try:
        payload = decode_access_token(creds.credentials)
        user_id, org_id, tv = int(payload["sub"]), int(payload["org"]), int(payload["tv"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        raise _unauthorized() from None
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != tv:
        raise _unauthorized()  # signed out, password reset or deactivated: token revoked
    if not limiter.check(f"api:{user_id}", get_settings().api_rate_limit_per_minute, 60):
        raise HTTPException(429, "Too many requests, try again later.", {"Retry-After": "60"})
    return user, org_id


CurrentUser = Annotated[tuple[User, int], Depends(get_current)]


def get_member(db: DbSession, current: CurrentUser) -> Member:
    user, org_id = current
    m = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.organization_id == org_id
        )
    )
    if m is None:  # removed from the organisation after the token was issued
        raise _unauthorized()
    return Member(user=user, organization=m.organization, role=m.role)


CurrentMember = Annotated[Member, Depends(get_member)]


def require_roles(*roles: str) -> Callable[[Member], Member]:
    def _check(member: CurrentMember) -> Member:
        if member.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action needs one of the roles: {', '.join(roles)}",
            )
        return member

    return _check


Writer = Annotated[Member, Depends(require_roles(*WRITE_ROLES))]
Admin = Annotated[Member, Depends(require_roles(*ADMIN_ROLES))]


def not_found(what: str = "Resource") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def get_owned[T](db: Session, model: type[T], obj_id: int, member: Member, what: str) -> T:
    """Fetch an object only if it belongs to the caller's organisation, else 404."""
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "organization_id", None) != member.org_id:
        raise not_found(what)
    return obj


@dataclass(frozen=True)
class Page:
    limit: int
    offset: int


def pagination(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    return Page(limit=limit, offset=offset)


PageParams = Annotated[Page, Depends(pagination)]
