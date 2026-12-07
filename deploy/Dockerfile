# Staging and production images (deploy/compose.yml), built from the repository root by deploy/deploy.sh:
#   app: Django on gunicorn;
#   web: nginx with the built SPA and Django's static files, in front of app;
#   backup: the nightly encrypted backup (deploy/backup.sh).
# The development image is backend/Dockerfile (source mounted, runserver). What reaches the build context is
# listed in Dockerfile.dockerignore: never backend/data/ (copyrighted and paid content) or any .env file.

# --- the SPA ---------------------------------------------------------------------------------------------------
FROM node:22-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

# --- Django on gunicorn -------------------------------------------------------------------------------------------
FROM python:3.13-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
# the ingest requirements too: deck uploads parse packages with the pipeline's Anki loader, and importing the
# pipeline's sources loads PyMuPDF; Pillow checks brand logos
COPY backend/requirements.txt backend/requirements-ingest.txt ./
RUN pip install -r requirements.txt -r requirements-ingest.txt
COPY backend/ ./
COPY deploy/gunicorn.conf.py deploy/healthcheck.py /app/deploy/
# Django's own static files (the admin, the API docs), copied into the web image below. Collecting them needs no
# database or secrets, so development settings do.
RUN APP_ENV=development DJANGO_ENV_FILE=/dev/null python manage.py collectstatic --noinput
# a user without privileges, owning the volumes' mount points (new volumes take their owner from the image)
RUN useradd --uid 1000 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /srv/media /srv/data && chown app:app /srv/media /srv/data
USER app
EXPOSE 8000
CMD ["gunicorn", "--config", "/app/deploy/gunicorn.conf.py", "config.wsgi"]

# --- nginx: the SPA, static files, figures (X-Accel-Redirect), limits, the content security policy ----------------
FROM nginx:1.28-alpine AS web
COPY --from=frontend /app/frontend/dist /usr/share/nginx/html
COPY --from=app /app/backend/staticfiles /srv/static
# filled in at start from the stack's variables (CSP_HEADER, HSTS_SECONDS); nginx's own $variables are left alone
COPY deploy/nginx/ /etc/nginx/templates/

# --- the nightly backup (deploy/backup/run.sh): pg_dump, tar, age, the AWS CLI -----------------------------------
FROM alpine:3.22 AS backup
# pg_dump's major version matches the server's (postgres:17 in compose.yml)
RUN apk add --no-cache postgresql17-client age aws-cli curl tar
COPY deploy/backup/run.sh /usr/local/bin/backup
RUN chmod 755 /usr/local/bin/backup
CMD ["backup"]
