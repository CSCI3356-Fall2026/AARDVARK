# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm AS dependencies
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN python -m venv /opt/venv && /opt/venv/bin/pip install -r requirements.txt

FROM python:3.12-slim-bookworm AS application
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=bcsocial.settings_production
COPY --from=dependencies /opt/venv /opt/venv
RUN groupadd --system bcsocial && useradd --system --gid bcsocial --home-dir /app bcsocial
WORKDIR /app
COPY . .
# Collect assets with no database, OAuth credentials, or production secrets.
RUN DJANGO_SETTINGS_MODULE=bcsocial.settings_build python manage.py collectstatic --noinput
USER bcsocial
EXPOSE 10000
CMD ["bash", "start.sh"]
