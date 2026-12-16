#!/bin/sh
# Apply migrations, optionally seed fictional demo data, then serve HTTP.
set -eu

alembic upgrade head

if [ "${SEED_ON_START:-false}" = "true" ]; then
  # Skips (exit 0) when the database already has users.
  python -m app.cli seed
fi

# --proxy-headers lets the rate limiter see the real client IP behind a reverse proxy.
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
