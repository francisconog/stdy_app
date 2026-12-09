# stdy backend

Django app (admin, JSON API at `/api`) on top of the content produced by the ingest pipeline
(`ingest/`, see [ingest/README.md](ingest/README.md)).

- [docs/architecture.md](docs/architecture.md): the parts and how they connect, where state lives, development
  today and the planned staging/production stack, with diagrams.
- [docs/environments.md](docs/environments.md): what `APP_ENV` (development, staging, production) changes.
- [docs/data-layer.md](docs/data-layer.md): every table and column, licensing rules, roles and access.
- [docs/code-map.md](docs/code-map.md): what every Python file contains and does.
- [docs/security.md](docs/security.md): roles, access rules, security checks and measures (with their risk), and
  the security to-do list.
- [docs/adding-an-exam.md](docs/adding-an-exam.md): runbook for adding a new exam / set of questions (also a
  Claude Code skill: `/add-exam <exam>`).
- [docs/adding-a-page.md](docs/adding-a-page.md): runbook for adding a page to the app or changing one (also a
  Claude Code skill: `/add-page`).

## Setup

**Docker (simplest).** From the repo root:

```bash
cp .env.example .env                                   # once: APP_ENV=development (DJANGO_SECRET_KEY only matters outside development)
docker compose up -d                                   # db + backend (:8000) + frontend (:5173)
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py import_ingest   # first time, or after new ingest outputs
```

A brand-new exam needs an owner on its first import (`import_ingest --exam <exam> --owner <username>`), or only
admins see it; see [Accounts and everyday commands](#accounts-and-everyday-commands).

Then open http://localhost:5173 (the app) or http://localhost:5173/admin/ (the admin, on the app's address; at http://localhost:8000/admin/ while `DEV_LAN_IP` is set). Code is mounted from the repo, so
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

## Accounts and everyday commands

A user's role is the one thing to set (admin, content owner, student; see
[docs/data-layer.md](docs/data-layer.md#roles-and-access)). The local setup has three accounts:

| account | role | for |
|---|---|---|
| `francisconog` | admin | managing the platform (sees everything, the Anki decks too); not for studying |
| `francisco` | owner | studying: owns every POSCOMP and GRE edition, so it sees them whatever their license |
| `teste` | student | trying the app: *testing* grants on every edition (private content too) |

**A new account** (a student, a teacher): in the admin, Users → Add, with its e-mail and "Password-based
authentication" left Disabled. Saving e-mails it a link to set its own password (in Portuguese, valid 3 days, on
the address the admin is open on: open the admin on the teacher's address for their students). The action "Send
the set-password e-mail" sends it again. In development the e-mail is printed in the backend's log
(`docker compose logs backend`). A forgotten password: "Forgot your password?" on the login page.

Commands (prefix with `docker compose exec backend` when using Docker):

```bash
python manage.py changepassword <username>
python manage.py import_ingest --exam <exam> [--edition <e>] [--dry-run]
python manage.py import_ingest --exam <exam> --owner francisco      # first import of a brand-new exam
python manage.py grant_access --user teste --testing                # after importing: test account sees new editions
python manage.py grant_access --user <student> --exam <exam> --edition <e>   # a normal grant (shareable content)
python manage.py grant_access --user <student> --catalog <teacher> --level 2  # a teacher's whole catalog, at a level
python manage.py reset_study_data --user teste                      # wipe an account's answers and schedules
```

- **Owners on import.** A new edition of an exam already in the app gets the owner of its other editions (and its
  board), so POSCOMP 2025 or a new GRE form goes to `francisco` with nothing to set. A **brand-new exam** has no
  editions to inherit from: pass `--owner` on its first import; without it its editions have no owner and only
  admins see them (fix: set the owner per edition in the admin, Decks). Flashcard decks never get a guessed owner:
  they belong to whoever uploads them.
- **Testing grants** show private content and only admins can give them. They exist in development and staging
  only: production refuses them, and any that arrive there open nothing ([docs/environments.md](docs/environments.md)).
- **Development, staging, production:** `APP_ENV` in `.env` decides debug pages, HTTPS, allowed hosts, testing
  access and more; `DEV_LAN_IP` opens the development app to other devices on the Wi-Fi. See
  [docs/environments.md](docs/environments.md).
- `reset_study_data` can't be undone. Back up first if the stats matter (from the repo root; `backups/` is
  git-ignored): `docker compose exec -T db pg_dump -U stdy stdy > backups/stdy_$(date +%Y%m%d_%H%M).sql`.

## Translations

The app sends its language (EN/PT) in Accept-Language, and API errors come back in it (`config/errors.py`). Our
messages are marked with `gettext` (`_("...")`) and translated in `locale/pt_BR/LC_MESSAGES/django.po`; Django's
own (password rules, the admin) come with Django. After adding or changing a message:

```bash
docker compose exec backend python manage.py makemessages -l pt_BR --no-location \
    --ignore 'data/*' --ignore 'ingest/*' --ignore 'media/*' --ignore 'tests/*' --ignore 'staticfiles/*' --ignore 'backups/*'
# translate the new msgstr "" entries in django.po, then:
docker compose exec backend python manage.py compilemessages --ignore 'data/*' --ignore 'media/*'
```

`tests/test_i18n.py` fails while an entry is untranslated or the `.mo` is stale. The admin follows the browser's
language too.

## Apps

- `accounts`: the custom `User` model (all per-user data points to it), and the user's personal data (`Profile`,
  `Education`, `TargetExam`) behind `/api/me` (`accounts/me.py`).
- `brands`: one platform, a look per teacher: the host name picks a `Brand` (name, logo, a palette checked for
  readable text) and which decks the catalog lists; never an access rule.
- `content`: taxonomy (`Field` > `Course` > `Subject`, `requires` graph, names per language), `Exam` /
  `ExamEdition`, `Question` (+ `Figure`), `Label`.
- `config/api.py` + `<app>/api.py`: the API (auth, me, brand, content, study, teaching routers); see [docs/code-map.md](docs/code-map.md#api-endpoints).
- `study`: per-user data with FSRS per subject (exam questions) or per card (flashcards): `Attempt`,
  `QuestionRecord`, `Card`, `ReviewLog`,
  `StudySession`, `FsrsProfile`. Write it only through `study/services.py`; the home page's numbers come from
  `study/stats.py`.
- `teaching`: the teacher's area API (`teaching/api.py`: an owner's decks, students, uploads) and its aggregate
  statistics (`teaching/stats.py`).
- `audit`: security events (`Event`: logins and failures, access, uploads, role changes), kept six months, and
  alert e-mails (`audit/alerts.py`).
- `config/api.py`: the Django Ninja API. Session-cookie auth (`django_auth`) with CSRF on unsafe methods.

## Content rules

- **Licensing.** Every edition has a `license` (`private`, `public_domain`, `owned`, `sellable`) that a
  question can override. Ingest `rights` set it on first import: `redistributable` -> `public_domain`,
  anything else -> `private`. Use `Question.objects.shareable()` for anything other users see and
  `Question.objects.for_paid_decks()` (only `public_domain` and `sellable`) for anything sold.
- **Re-imports never undo app edits.** `import_ingest` upserts by id and deletes nothing. Questions edited
  in the admin or with "Edit question" in the app (the deck's owner or an admin) become `locked`; labels edited in the admin become `source=app, labeled_by=human`; an
  edition's license is only set when it is first created. All are left alone by later imports, except a new
  version of a deck uploaded by its owner: it replaces the deck, edits included, and the cards it dropped are
  marked `removed` (hidden, history kept).
- **Figures** are copied to `MEDIA_ROOT/questions/<exam>/<edition>/`. Question markdown keeps the ingest
  path (`media/<edition>/x.png`); `Figure.ref` maps it to the stored file, so the API can rewrite links.
