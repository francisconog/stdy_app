# Architecture

How the app is put together, and how it runs in each environment: **development** (running today on this
machine), **staging** and **production** (planned, not deployed yet; see the
[ROADMAP](../../ROADMAP.md#1-private-beta)). For the settings each environment turns on (debug pages, HTTPS,
testing access…), see [environments.md](environments.md). For what each file does, see
[code-map.md](code-map.md).

The diagrams are Mermaid: GitHub and VS Code (with a Mermaid extension) draw them.

## The parts

| Part | What | Where it runs |
|---|---|---|
| **Frontend** | React single-page app (Vite, TanStack Query): home page, Exams and Flashcards, question pages, study sessions, account page, teacher's area | The browser. Development: served by Vite. Staging/production: static files (`frontend/dist`) served by nginx |
| **API and admin** | Django 6 + Django Ninja: JSON API at `/api`, Django admin at `/admin`, protected figures at `/media` | Development: `runserver`. Staging/production: gunicorn behind nginx |
| **Database** | PostgreSQL 17: content, users and access, every answer and FSRS schedule ([data-layer.md](data-layer.md)) | A container next to the app, on a private network |
| **Figure files** | Question images, read through Django's storage API (`MEDIA_ROOT`) | A folder (volume) next to the app |
| **Ingest pipeline** | Offline: exam PDFs and Anki decks → `exams/<edition>.json` → subject labels ([ingest/README.md](../ingest/README.md)) | The developer's machine only. It works on `backend/data/` (`INGEST_DATA_DIR`) and calls OpenRouter for transcription and labeling |
| **Importer** | `import_ingest`: pipeline outputs → database rows + figure files | Wherever the database is: run by hand |

Outside services: **SMTP** (e-mail, staging and production: Amazon SES), **ViaCEP** (the browser looks up an
address from a CEP on the account page), **OpenRouter** (the pipeline only, never the running app); from the
server, **Amazon S3** (encrypted backups) and **healthchecks.io** (the backup's and `watch.sh`'s checks).

```mermaid
flowchart LR
    subgraph Browser
        SPA["React SPA"]
    end
    subgraph Server["App server"]
        API["Django + Ninja<br/>/api, /admin, /media"]
        DB[("PostgreSQL")]
        MEDIA[["Figure files<br/>MEDIA_ROOT"]]
        DATA[["Deck uploads<br/>INGEST_DATA_DIR"]]
    end
    subgraph DevMachine["Developer's machine"]
        PIPE["Ingest pipeline"]
        SRC[["backend/data<br/>PDFs, .apkg, JSON outputs"]]
    end
    SPA -- "JSON (HTTPS outside development)<br/>session cookie + CSRF" --> API
    SPA -. "address lookup" .-> VIACEP["ViaCEP"]
    API --> DB
    API --> MEDIA
    API -- "teacher uploads a deck" --> DATA
    API -. "e-mail" .-> SMTP["SMTP"]
    PIPE --> SRC
    PIPE -. "transcription, labels" .-> OR["OpenRouter"]
    SRC -- "import_ingest" --> DB
    SRC -- "import_ingest" --> MEDIA
```

### One origin

The SPA and the API are always served from the same origin (`/` for the app, `/api` for the API). So login is a
plain Django session cookie with CSRF protection, with no tokens in the browser and no CORS. Development keeps
this too: Vite proxies `/api`, `/media` and (unless `DEV_LAN_IP` is set) `/admin` and `/static` to Django.

### Where state lives

| State | Stored in | Notes |
|---|---|---|
| Content (exams, editions, questions, labels, explanations; materials: chapters as Markdown, reading positions) | PostgreSQL | Loaded by `import_ingest`; edits made in the app are kept on re-import |
| Users, roles, access grants | PostgreSQL | `Question.objects.visible_to(user)` is the single access check: API, figures and study sessions all go through it ([security.md](security.md)) |
| Study progress (answers, question records, FSRS cards, review log) | PostgreSQL | Read and written directly on every card; see [Performance](#performance) |
| Sessions (login) | PostgreSQL | Django's database sessions |
| Login throttle counts | Django's cache: in memory, per process | Production's 3 gunicorn workers count apart, so about 3× `DJANGO_LOGIN_THROTTLE_RATE` gets through. Must move to a shared cache (Redis) before going public (security #5) |
| Figure files, materials' pictures | `MEDIA_ROOT` (folder) | Served only after the access check (a material's: `Material.objects.readable_by`) |
| Decks and materials uploaded in the teacher's area | `INGEST_DATA_DIR` (folder) | The running app writes there too: the `.apkg` and its parsed JSON, then imports it (`content/decks.py`); a material's `.docx` and its PDF, kept as uploaded (`materials/uploads/`, `materials/services.py`; a student's copy of the PDF is stamped per download, not stored) |
| Source PDFs, paid decks, LLM outputs | `backend/data/` on the developer's machine | Not in git, not on the servers (except decks meant for production). Backed up separately (security #1) |

### Studying a card

Every card a student studies costs four requests. Each one runs about 10 to 25 small queries (about 40 for
`next` when it fetches items ahead), all filtered by
the user and covered by indexes. `tests/test_query_counts.py` keeps each request within a budget and checks the
count doesn't grow during a session.

```mermaid
sequenceDiagram
    participant B as Browser
    participant D as Django
    participant P as PostgreSQL
    B->>D: GET /api/study/sessions/{id}/next
    D->>P: due flashcards, repeat queue, due subjects, a new item
    D-->>B: uid and reason
    B->>D: GET /api/questions/{uid}
    D->>P: question (if visible to the user) and the user's record
    D-->>B: statement, alternatives, figures (no answer key)
    B->>D: POST /api/questions/{uid}/attempts
    D->>P: lock the record, insert the attempt, update the record
    D-->>B: right or wrong, answer key, rating options
    B->>D: POST /api/attempts/{id}/rating
    D->>P: lock the FSRS card, update it, insert a review log
    D-->>B: the next review date
```

### Protected figures

A figure URL is served only if the user may see a question that uses it, otherwise it's a 404 (also when logged
out). In development Django sends the file itself. In staging and production Django only checks access, and
nginx sends the file from an internal-only location (`X-Accel-Redirect`), so a figure can't be fetched without
going through the check (security #3).

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as nginx
    participant D as Django
    participant F as Figure files
    B->>N: GET /media/questions/...png
    N->>D: proxy the request
    D->>D: is it a figure of a question visible to this user?
    alt not allowed
        D-->>B: 404
    else allowed
        D-->>N: X-Accel-Redirect: /protected-media/questions/...png
        N->>F: read the file (internal location)
        N-->>B: the image, Cache-Control: private
    end
```

## Development (today)

`docker compose up -d` on the developer's machine ([docker-compose.yml](../../docker-compose.yml)):

```mermaid
flowchart LR
    DEV["Browser on this machine"]
    LAN["Phone or laptop on the Wi-Fi<br/>(only with DEV_LAN_IP)"]
    subgraph Compose["docker compose, project stdy_app"]
        VITE["frontend<br/>Vite dev server :5173"]
        DJ["backend<br/>Django runserver :8000"]
        PG[("db<br/>Postgres 17 :5432")]
    end
    REPO[["Repository folder, mounted at /app<br/>code, .env, backend/media, backend/data"]]
    VOL[("pgdata volume")]
    DEV -- "localhost:5173" --> VITE
    LAN -- "DEV_LAN_IP:5173" --> VITE
    VITE -- "proxy /api, /media; /admin, /static unless DEV_LAN_IP" --> DJ
    DJ --> PG
    PG --- VOL
    VITE --- REPO
    DJ --- REPO
```

- **Three containers.** `db` (Postgres 17), `backend` (Django `runserver`, migrates on start), `frontend`
  (Vite). Code is mounted from the repository, so edits reload live.
- **Localhost only.** Every port is published on `127.0.0.1`. `DEV_LAN_IP` opens only the app (Vite, :5173)
  to the local network; Django and Postgres stay on this machine, and Vite stops proxying the admin (it's then at
  localhost:8000 only) ([environments.md](environments.md)).
- **Files on the repository folder.** Figures in `backend/media/`, the pipeline's inputs and outputs in
  `backend/data/` (both ignored by git). The database lives in the `pgdata` Docker volume.
- **The pipeline runs here,** on the host or in the `backend` container, with `OPENROUTER_API_KEY` for the
  LLM steps. Its outputs reach the database through `import_ingest`.
- The devcontainer ([.devcontainer/](../../.devcontainer/)) is an alternative workspace sharing the same `db`.

## Staging and production (planned)

Built (`deploy/`), not deployed yet: the server and the domains come first ([deploying.md](deploying.md),
[ROADMAP](../../ROADMAP.md#1-private-beta)). Each environment is a **stack** in Docker Compose: nginx, gunicorn,
Postgres and volumes. Staging is the same stack as production, with its own database, files, secrets and
subdomain; it shares the server with production while traffic is small, each stack on its own internal network
and volumes. **Caddy** at the server's edge terminates TLS for every host (each brand's domain, staging,
production), getting and renewing certificates on its own, and routes each host to its stack's nginx.

```mermaid
flowchart LR
    USER["Students and teachers<br/>browser"]
    CADDY["Caddy :443<br/>TLS for every host,<br/>shared with staging"]
    subgraph Server["Server: production stack, Docker Compose"]
        NGINX["nginx<br/>SPA files, CSP,<br/>upload size limit"]
        GUNI["Django on gunicorn<br/>APP_ENV=production"]
        PG[("PostgreSQL<br/>app user without superuser")]
        MEDIA[["media volume<br/>figure files"]]
        DATA[["data volume<br/>deck uploads"]]
        DIST[["built SPA<br/>(in the nginx image)"]]
        STATIC[["admin assets<br/>(collectstatic, in the nginx image)"]]
    end
    BACKUP[("Encrypted backups<br/>off the server")]
    SMTP["SMTP provider"]
    VIACEP["ViaCEP"]
    USER -- "HTTPS" --> CADDY
    CADDY -- "HTTP, by host name" --> NGINX
    USER -. "address lookup" .-> VIACEP
    NGINX -- "/ (static)" --> DIST
    NGINX -- "/static/ (STATIC_ROOT)" --> STATIC
    NGINX -- "/api, /admin, /media<br/>X-Forwarded-Proto, X-Forwarded-For" --> GUNI
    NGINX -- "/protected-media/ (internal only)" --> MEDIA
    GUNI --> PG
    GUNI --> MEDIA
    GUNI --> DATA
    GUNI -. "e-mail" .-> SMTP
    PG -. "nightly dump" .-> BACKUP
    MEDIA -. "copy" .-> BACKUP
    DATA -. "copy" .-> BACKUP
```

### What runs

| Piece | Development | Staging and production (planned) |
|---|---|---|
| Entry point | Vite on :5173 (proxy) | Caddy on :443 with TLS, :80 redirecting to HTTPS (`deploy/edge/`); it routes each host to its stack's nginx, which publishes nothing on the host: Caddy reaches it over the shared `edge` network (as `<stack>-web`) |
| Proxy headers | none (`DJANGO_NUM_PROXIES=0`) | Caddy sets `X-Forwarded-For` to the client's address (ignoring what the client sent) and `X-Forwarded-Proto`; nginx appends Caddy's address (`proxy_add_x_forwarded_for`) and passes the rest on: two proxies, matching `DJANGO_NUM_PROXIES=2`, so the login throttle sees the client's address |
| Frontend | Vite dev server, hot reload | `npm run build` output, built into the nginx image and served by it (hashed assets cached for good, `index.html` never) |
| Django's static files (admin, API docs) | `runserver` serves them (debug on) | `collectstatic` when the image is built, served by nginx at `/static/` |
| Django | `runserver`, debug on | gunicorn (`deploy/gunicorn.conf.py`): sync workers (3 in production, fewer on staging), a 120 s timeout since decks are parsed inside the request; `APP_ENV=staging` or `production` ([environments.md](environments.md)) |
| Figures | Django sends the file | Django checks access, nginx sends the file from `/protected-media/`, which browsers can't ask for (`DJANGO_MEDIA_ACCEL_REDIRECT`, set by `deploy/compose.yml`; brand logos too; security #3) |
| Uploads | Django checks the size | nginx `client_max_body_size` too: about 201 MB on the deck upload paths and the admin, about 101 MB on the material upload paths (a `.docx` and its PDF), 4 MB on the brand page's save (up to three 1 MB images), 2 MB elsewhere, so an oversized file is refused before Django reads it (security #4). nginx receives the whole upload before passing it on, so a slow client never holds a worker |
| Content security policy | none | Set by nginx on the SPA's pages (`deploy/nginx/security-headers.inc.template`): only this origin (and `data:` images and fonts), plus `connect-src https://viacep.com.br`; the theme and brand script is a file (`public/boot.js`), not inline. Report-Only while it's tried on staging (security #2) |
| Database | Postgres, superuser from `.env` | Postgres on the stack's internal network only. The app connects as its own user, which reads and writes rows and nothing else (`deploy/db/app-role.sql`, security #13); the owner's password is in `.env.<stack>.owner`, which the app never gets |
| Database connections | Kept open between requests (`CONN_MAX_AGE`, 60 s) | Same |
| E-mail | Printed to the console | SMTP (`DJANGO_EMAIL_*`) |
| Files | Repository folder | Docker volumes on the server's disk |
| Logs | the console | Each container's log (`docker compose logs`), 5 × 10 MB per container. Security events (logins, failures, access, uploads, role changes) also in `audit_event`, six months, read in the admin (security #10) |
| Alerts | Printed to the console (the log line; the e-mail too when `DJANGO_ALERT_EMAILS` is set) | E-mail through Amazon SES to `DJANGO_ALERT_EMAILS`: failed-login bursts, a refused login, a new admin, server errors and suspicious requests (`django.security`, e.g. a disallowed host), at most one an hour per address, account or error, a new admin every time (`audit/alerts.py`). From the server, through healthchecks.io: the site through Caddy, the containers, the disk (`deploy/watch.sh`, every 5 minutes) and the nightly backup; silence (the server down) alerts too |
| Backups | none | Production, nightly (`deploy/backup.sh`, by cron): the database dump and the media and data volumes, encrypted on the server with age public keys whose private keys aren't there, streamed to an S3 bucket in São Paulo with a key that can only add files; 30 days, plus a monthly one kept a year. `deploy/restore.sh` puts one back (security #13) |
| Migrations | On container start | `deploy/deploy.sh`: dumps the database, stops the app, migrates as the database owner, starts the new version (usually under 30 s down) |
| Data | Every exam, developer accounts | Staging: test accounts and a copy of production's content. Production: a fresh database with Amanda's decks only ([environments.md](environments.md#accounts-and-data-per-environment)) |

### How content reaches production

The pipeline never runs on the servers, and its outputs aren't imported there. Content arrives one way:

```mermaid
flowchart LR
    subgraph Prod["Production server"]
        DB[("PostgreSQL")]
        FILES[["media volume"]]
        APP["Teacher's area<br/>deck upload"]
        DATA[["data volume"]]
    end
    TEACHER["Teacher in the app"]
    TEACHER -- ".apkg upload" --> APP
    APP -- "parse and keep the deck" --> DATA
    APP -- "import" --> DB
    APP -- "import" --> FILES
```

1. **At launch:** on the fresh database, Amanda uploads her latest decks in the teacher's area; the
   development decks aren't imported. POSCOMP and GRE never go there: POSCOMP's rights are unknown and GRE is
   copyrighted.
2. **From then on:** teachers upload new decks and new versions in the teacher's area. The app parses them on
   the server, keeps the `.apkg` and its JSON in the data volume, and imports them.

Never restore a development dump into production: it would bring development accounts and copyrighted exams.

### Storage decision

Files stay on the **server's disk** (Docker volumes), backed up off the server. The code reads and writes
figures through Django's storage API, so moving them to object storage (S3, Cloudflare R2, Backblaze B2, with
`django-storages`) later is mostly a settings change. Object storage is needed only if the app ever runs on
**more than one server, or on a host without a persistent disk**. In that case:

- figures move to a bucket, and the figure view redirects to a short-lived signed URL after the access check,
  instead of `X-Accel-Redirect`;
- deck uploads stop writing to `INGEST_DATA_DIR` on the local disk (to the bucket, or parsed in a worker,
  security #12).

The pipeline's folder (`backend/data/`) stays a folder on the developer's machine either way: it's a working
directory for PDF tools, not something the app serves. It needs a backup, not a bucket.

## How the architecture grows with each release

| Stage | Added to the architecture |
|---|---|
| **1. Private beta** | The production stack above: Caddy, nginx, gunicorn, Postgres, volumes, backups; staging next to it. CI running the tests and dependency audits on every push (security #9). Logging and alerts for failed logins, grants and uploads (#10) |
| **2. Public launch** | **Redis** as Django's shared cache: login throttles and per-account lockout must count across all gunicorn workers (#5). Self-registration and e-mail verification over SMTP (#8; password reset is done). Two-factor authentication for admins and owners (#6) |
| **3. Selling** | A payment provider (Mercado Pago or Pagar.me) calling a verified webhook that gives access (#7). A **background worker** (e.g. Celery or RQ, on the same Redis) for parsing uploaded decks outside the request (#12) |

## Performance

Study progress is read and written directly in PostgreSQL, with no cache in front of it. That's deliberate:
every answer must be stored durably and in order (each FSRS review depends on the card's previous state, and
the card row is locked while it's updated), and a per-user cache would be invalidated by every answer anyway.
The load is small: a student answers a card every few seconds at most, and each card costs a few dozen indexed
queries.

What keeps it fast:

- Persistent database connections (`CONN_MAX_AGE`, `DJANGO_CONN_MAX_AGE`), so a request doesn't open a new
  Postgres connection.
- No `ORDER BY random()`: new questions are picked from their ids in Python (`study.services.random_one`).
- Query budgets per request in `tests/test_query_counts.py`.

Redis is planned for throttles (stage 2) and the worker queue (stage 3), and could later cache content that is
the same for everyone (taxonomy, exam lists). It is not planned for study progress.
