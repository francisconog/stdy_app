# stdy backend

Django app (admin, JSON API at `/api`) on top of the content produced by the ingest pipeline
(`ingest/`, see [ingest/README.md](ingest/README.md)).

- [docs/data-layer.md](docs/data-layer.md): every table and column, licensing rules, roles and access.
- [docs/code-map.md](docs/code-map.md): what every Python file contains and does.
- [docs/security.md](docs/security.md): roles, access rules, security checks and measures (with their risk), and
  the security to-do list.
- [docs/adding-an-exam.md](docs/adding-an-exam.md): runbook for adding a new exam / set of questions (also a
  Claude Code skill: `/add-exam <exam>`).

## Setup

**Docker (simplest).** From the repo root:

```bash
cp .env.example .env                                   # once; set DJANGO_SECRET_KEY
docker compose up -d                                   # db + backend (:8000) + frontend (:5173)
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py import_ingest   # first time, or after new ingest outputs
```

Then open http://localhost:5173 (the app) or http://localhost:8000/admin/. Code is mounted from the repo, so
Django and Vite reload on save. Other commands: `docker compose exec backend python -m pytest`,
`docker compose logs -f backend`, `docker compose down` (data stays in the `pgdata` volume). Rebuild the
backend image after changing `requirements*.txt`: `docker compose up -d --build backend`.

**Devcontainer.** Open the repo in VS Code and run *Dev Containers: Reopen in Container*: a workspace with
Python 3.13 + Node 22 next to `db`, where you run Django and Vite yourself (`.devcontainer/post-create.sh`
installs everything and imports the content). Don't run them there while the `backend`/`frontend`
services are up: the ports would clash.

**Without containers (Postgres only in Docker):**

```bash
docker compose up -d db                    # from the repo root; or leave DATABASE_URL unset for SQLite
pip install -r backend/requirements.txt -r backend/requirements-ingest.txt
cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py import_ingest             # taxonomy, exams, questions, figures, labels from backend/data
python manage.py runserver                 # admin: /admin/  API docs: /api/docs  schema: /api/openapi.json
python -m pytest                           # pipeline + app tests

cd ../frontend && npm install && npm run dev   # the app: http://localhost:5173 (needs Node 20.19+)
```

After changing an API schema, run `npm run gen:api` in `frontend/` (regenerates the TypeScript types;
`tests/test_api.py` fails until you do).

## Apps

- `accounts`: the custom `User` model (all per-user data points to it).
- `content`: taxonomy (`Field` > `Course` > `Subject`, `requires` graph, names per language), `Exam` /
  `ExamEdition`, `Question` (+ `Figure`), `Label`.
- `config/api.py` + `<app>/api.py`: the API (auth, content, study routers); see [docs/code-map.md](docs/code-map.md#api-endpoints).
- `study`: per-user data with FSRS per subject (exam questions) or per card (flashcards): `Attempt`,
  `QuestionRecord`, `Card`, `ReviewLog`,
  `StudySession`, `FsrsProfile`. Write it only through `study/services.py`.
- `config/api.py`: the Django Ninja API. Session-cookie auth (`django_auth`) with CSRF on unsafe methods.

## Content rules

- **Licensing.** Every edition has a `license` (`private`, `public_domain`, `owned`, `sellable`) that a
  question can override. Ingest `rights` set it on first import: `redistributable` -> `public_domain`,
  anything else -> `private`. Use `Question.objects.shareable()` for anything other users see and
  `Question.objects.for_paid_decks()` (only `public_domain` and `sellable`) for anything sold.
- **Re-imports never undo app edits.** `import_ingest` upserts by id and deletes nothing. Questions edited
  in the admin become `locked`; labels edited in the admin become `source=app, labeled_by=human`; an
  edition's license is only set when it is first created. All are left alone by later imports.
- **Figures** are copied to `MEDIA_ROOT/questions/<exam>/<edition>/`. Question markdown keeps the ingest
  path (`media/<edition>/x.png`); `Figure.ref` maps it to the stored file, so the API can rewrite links.
