"""Shared fixtures. DB tests run against TEST_DATABASE_URL, which is wiped. Never point it at
real data. Each test gets freshly truncated tables and the fictional demo seed."""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest

os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
os.environ["AI_PROVIDER"] = "mock"
os.environ["AI_ENABLED"] = "true"
os.environ["EMAIL_ENABLED"] = "false"
os.environ["REMINDER_INTERVAL_SECONDS"] = "0"
os.environ.pop("ANTHROPIC_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from alembic import command  # noqa: E402
from app.cli import alembic_config  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.ratelimit import limiter  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

PASSWORD = "test-password-123"
TODAY = date.today()


@pytest.fixture(scope="session")
def db_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or get_settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL not configured")
    assert "test" in url.rsplit("/", 1)[-1], "refusing to run against a non-test database"
    return url


@pytest.fixture(scope="session")
def engine(db_url: str) -> Iterator[Engine]:
    eng = create_engine(db_url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = alembic_config(db_url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


def truncate_all(eng: Engine) -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with eng.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@dataclass
class Api:
    client: TestClient
    maker: sessionmaker[Session]
    _tokens: dict[str, str] = field(default_factory=dict)

    def h(self, who: str) -> dict[str, str]:
        """Auth headers for a seeded user: owner, admin, member, viewer, other."""
        if who not in self._tokens:
            r = self.client.post(
                "/api/v1/auth/login", json={"email": f"{who}@example.com", "password": PASSWORD}
            )
            assert r.status_code == 200, r.text
            self._tokens[who] = r.json()["access_token"]
        return {"Authorization": f"Bearer {self._tokens[who]}"}

    def token(self, who: str, token: str) -> None:
        self._tokens[who] = token

    def get(self, who: str, url: str, **kw: Any) -> Any:
        return self.client.get(url, headers=self.h(who), **kw)

    def post(self, who: str, url: str, **kw: Any) -> Any:
        return self.client.post(url, headers=self.h(who), **kw)

    def patch(self, who: str, url: str, **kw: Any) -> Any:
        return self.client.patch(url, headers=self.h(who), **kw)

    def put(self, who: str, url: str, **kw: Any) -> Any:
        return self.client.put(url, headers=self.h(who), **kw)

    def delete(self, who: str, url: str, **kw: Any) -> Any:
        return self.client.delete(url, headers=self.h(who), **kw)

    def db(self) -> Session:
        return self.maker()


@pytest.fixture
def api(engine: Engine) -> Iterator[Api]:
    truncate_all(engine)
    limiter.reset()
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    with maker() as db:
        seed(db, PASSWORD, today=TODAY)

    def _db() -> Iterator[Session]:
        with maker() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    with TestClient(app) as client:
        yield Api(client, maker)
    app.dependency_overrides.clear()
