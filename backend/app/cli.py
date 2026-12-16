"""Operational commands: migrate, seed, reset-db (dev/e2e), reminders, outbox (dev email)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic.config import Config
from sqlalchemy import select, text

from alembic import command
from app.core.config import get_settings
from app.db.models import EmailOutbox, User
from app.db.session import get_engine, get_sessionmaker

BACKEND = Path(__file__).resolve().parents[1]


def alembic_config(url: str | None = None) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option("sqlalchemy.url", (url or get_settings().database_url).replace("%", "%%"))
    return cfg


def migrate() -> None:
    command.upgrade(alembic_config(), "head")


def _seed() -> int:
    from app.seed import seed

    pw = get_settings().demo_password
    if pw is None or len(pw.get_secret_value()) < 10:
        print("Set DEMO_PASSWORD (10+ characters) to seed demo accounts.", file=sys.stderr)
        return 2
    with get_sessionmaker()() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            print("Database already has users; not seeding.")
            return 0
        print("seeded", seed(db, pw.get_secret_value()))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="taskflow")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("seed", help="create fictional demo data (needs DEMO_PASSWORD)")
    r = sub.add_parser("reset-db", help="DROP everything, migrate and seed (dev/e2e only)")
    r.add_argument("--yes", action="store_true")
    sub.add_parser("reminders", help="run the due-date reminder job once")
    o = sub.add_parser("outbox", help="show held emails (development email flow)")
    o.add_argument("--to")
    o.add_argument("--limit", type=int, default=5)
    args = p.parse_args(argv)
    s = get_settings()

    if args.cmd == "migrate":
        migrate()
        return 0
    if args.cmd == "seed":
        migrate()
        return _seed()
    if args.cmd == "reset-db":
        if s.app_env == "production" or not args.yes:
            print("reset-db needs --yes and is refused in production.", file=sys.stderr)
            return 2
        with get_engine().begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        migrate()
        return _seed()
    if args.cmd == "reminders":
        from app.services.reminders import run_reminders

        with get_sessionmaker()() as db:
            print(f"reminders sent: {run_reminders(db)}")
        return 0
    if args.cmd == "outbox":
        if s.app_env == "production":
            print("outbox is a development tool.", file=sys.stderr)
            return 2
        with get_sessionmaker()() as db:
            q = select(EmailOutbox).order_by(EmailOutbox.id.desc()).limit(args.limit)
            if args.to:
                q = q.where(EmailOutbox.to_email == args.to.lower())
            for m in db.scalars(q):
                print(
                    f"--- #{m.id} {m.status} to={m.to_email} {m.created_at:%Y-%m-%d %H:%M}\n"
                    f"Subject: {m.subject}\n\n{m.body}\n"
                )
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
