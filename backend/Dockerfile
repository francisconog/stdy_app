# Development image for the Django backend (docker-compose.yml `backend` service). The source is mounted
# at /app, so code changes reload without rebuilding; rebuild only when requirements*.txt change.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend

# gettext: makemessages / compilemessages for the server's translations (backend/locale)
RUN apt-get update && apt-get install -y --no-install-recommends gettext && rm -rf /var/lib/apt/lists/*

# the app and the ingest pipeline (import_ingest uses ingest's loaders)
COPY requirements.txt requirements-ingest.txt ./
RUN pip install -r requirements.txt -r requirements-ingest.txt

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000"]
