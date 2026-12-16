# Production image for the API (migrations run on start; reminders run in-process when
# REMINDER_INTERVAL_SECONDS > 0). Build from the repository root:
#   docker build -f backend/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/backend

COPY backend/pyproject.toml backend/requirements.lock ./
COPY backend/app ./app
RUN pip install -c requirements.lock ".[ai]"

COPY backend/alembic ./alembic
COPY backend/alembic.ini backend/docker-entrypoint.sh ./

ARG GIT_SHA=""
RUN chmod 0755 docker-entrypoint.sh && useradd --create-home --uid 10001 appuser

USER appuser
ENV APP_ENV=production \
    PORT=8000 \
    GIT_SHA=${GIT_SHA}
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'))"

ENTRYPOINT ["./docker-entrypoint.sh"]
