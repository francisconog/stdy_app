# stdy

A study app for exam questions and flashcards, scheduled with spaced repetition (FSRS).

- **Exams:** POSCOMP (2002–2026, Portuguese) and GRE Mathematics (English). Questions are labeled by subject
  and scheduled per subject.
- **Flashcards:** Anki decks (`.apkg`), scheduled card by card like Anki.
- **Materials:** texts teachers write in Word (`.docx`), read in the app chapter by chapter, where the student
  stopped kept; the PDF exported from the same document downloads with the student's name and e-mail on every page.

The project has three parts:

| part | what | docs |
|---|---|---|
| `backend/ingest/` | Pipeline: exam PDFs / Anki decks → structured questions (`exams/<edition>.json`) → subject labels | [backend/ingest/README.md](backend/ingest/README.md) |
| `backend/` | Django + Django Ninja API + Postgres: content, roles and access, study data, admin | [backend/README.md](backend/README.md) |
| `frontend/` | React + Vite + TanStack Query: the home page (stats), the Exams and Flashcards sections, question pages, study sessions, the materials reader, the account page, the teacher's area (Professor(a)) | [frontend/README.md](frontend/README.md) |

## Quick start

```bash
cp .env.example .env                                    # once: APP_ENV=development
docker compose up -d                                    # db + backend (:8000) + frontend (:5173), this machine only
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py import_ingest
```

Then open http://localhost:5173 (the app) or http://localhost:5173/admin/ (the admin, on the app's address;
with `DEV_LAN_IP` set, it stays at http://localhost:8000/admin/). To open the app from another device on your
Wi-Fi, set `DEV_LAN_IP` in `.env` to this machine's address.

## Where to look

- **What's done and what's left before release:** [ROADMAP.md](ROADMAP.md); what changed and why:
  [CHANGELOG.md](CHANGELOG.md).
- **Architecture:** the parts, where data and files live, development today and the planned staging and
  production stack, with diagrams: [backend/docs/architecture.md](backend/docs/architecture.md).
- **Development, staging and production** (`APP_ENV`): what each changes, opening the app on the local network:
  [backend/docs/environments.md](backend/docs/environments.md).
- **Deploying** staging and production (`deploy/`: Caddy, nginx, gunicorn, `deploy.sh`), setting up the server,
  nightly encrypted backups, restoring, rolling back: [backend/docs/deploying.md](backend/docs/deploying.md).
- **Accounts, roles and common commands** (importing with an owner, test access, resetting stats):
  [backend/README.md](backend/README.md#accounts-and-everyday-commands).
- **Adding a new exam:** [backend/docs/adding-an-exam.md](backend/docs/adding-an-exam.md), also available as
  `/add-exam <exam>` in Claude Code. The first import of a brand-new exam needs `--owner`.
- **Adding or changing a page:** [backend/docs/adding-a-page.md](backend/docs/adding-a-page.md), also available
  as `/add-page` in Claude Code.
- **Discussing a decision** (hosting costs, payment gateways, paying teachers, architecture): `/discuss <question>`
  in Claude Code reads the repo and current outside facts, then compares the options; it writes nothing.
  `/decide <decision>` records a decision in the ROADMAP for later implementation, or starts the work when asked.
- **Rules for every change** (security, data, test accounts, git), which Claude Code reads in every session:
  [CLAUDE.md](CLAUDE.md).
- **Every table and column**, licensing and access rules: [backend/docs/data-layer.md](backend/docs/data-layer.md).
- **What each file does:** [backend/docs/code-map.md](backend/docs/code-map.md).
- **Security:** checks, measures and the to-do list: [backend/docs/security.md](backend/docs/security.md).

## Content and git

`backend/data/` (exam PDFs, pipeline outputs, Anki decks, teaching materials; one folder per kind: `exams/`,
`flashcards/`, `materials/`, `schedules/`) is not in git: it holds copyrighted and paid
material. Only `taxonomy.yaml` and `LABELING_PIPELINE.md` are tracked. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml),
on every push) runs without it: tests that read it are skipped there, naming the missing path, and run on the
machine that has the data. Copyrighted or rights-unknown content
stays `private`: only its owner, admins and (outside production) testing grants see it.
