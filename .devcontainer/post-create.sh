#!/usr/bin/env bash
# Runs once after the container is created: Python and npm deps, database schema, content.
set -euo pipefail
cd /workspace/backend

pip install --user --no-warn-script-location -r requirements.txt -r requirements-ingest.txt
python manage.py migrate --noinput

# load the content on a fresh database (skipped when it already has questions)
if [ "$(python manage.py shell -c 'from content.models import Question; print(Question.objects.count())' 2>/dev/null | tail -1)" = "0" ]; then
  python manage.py import_ingest
fi

(cd /workspace/frontend && npm install --no-fund --no-audit)

cat <<'MSG'

Ready. Next:
  cd backend && python manage.py createsuperuser
  python manage.py runserver 0.0.0.0:8000      # http://localhost:8000/admin/  /api/docs
  python -m pytest
  cd ../frontend && npm run dev                  # http://localhost:5173 (proxies /api and /media to Django)
MSG
