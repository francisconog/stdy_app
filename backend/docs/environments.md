# Environments

`APP_ENV` in `.env` says where the app runs, and most settings follow from it (`config/settings.py`):

- **development**: this machine, `docker compose up -d`.
- **staging**: a copy of production for trying things out before they reach students (test accounts allowed).
- **production**: the real app, Amanda's students.

Unset means **production**, so a forgotten setting fails closed: no debug pages, no default secret key, HTTPS
only, no testing access.

## What changes

| | development | staging | production |
|---|---|---|---|
| Debug pages (`DJANGO_DEBUG`) | on | off (can be turned on) | off, can't be turned on |
| `DJANGO_SECRET_KEY` | optional | required, 50+ characters | required, 50+ characters |
| `DJANGO_ALLOWED_HOSTS` | `localhost,.localhost,127.0.0.1` + `DEV_LAN_IP` | required, every brand's host included | required, every brand's host included |
| HTTPS (`DJANGO_HTTPS`): secure cookies, redirect to HTTPS, trusts `X-Forwarded-Proto` | off | on (can be turned off) | on, can't be turned off |
| HSTS (`DJANGO_HSTS_SECONDS`) | none | none | 30 days |
| Proxies in front (`DJANGO_NUM_PROXIES`): the login throttle keys on the client address from `X-Forwarded-For` | 0 | 2 (Caddy, then the stack's nginx) | 2 (Caddy, then the stack's nginx) |
| Figures sent by (`DJANGO_MEDIA_ACCEL_REDIRECT`) | Django (empty) | nginx: `/protected-media/`, set by `deploy/compose.yml` | nginx: `/protected-media/`, set by `deploy/compose.yml` |
| E-mail (set-password links, alerts) | printed to the console | SMTP (`DJANGO_EMAIL_*`) | SMTP (`DJANGO_EMAIL_*`) |
| Alerts (`DJANGO_ALERT_EMAILS`; failed-login bursts, server errors, a new admin) | the console, when set | e-mail, when set; else the log | e-mail, when set; else the log |
| Testing grants (test accounts see private content) | yes | yes | no: can't be given, and existing ones open nothing |
| Teacher statistics shown from (`DJANGO_TEACHING_MIN_STUDENTS`) | 1 student | 1 student | 5 students |
| Marked in the app | "Development" badge, tab title, admin title | "Staging" badge, tab title, admin title | nothing |

The app learns the environment from `GET /api/health` (`environment`), which needs no login.

**Brand hosts in development.** A brand is picked by host name (`brands_brand.host`). Browsers send any
`*.localhost` name to this machine, Vite accepts it and Django allows `.localhost` in development, so a brand with
host `amanda.localhost` opens at http://amanda.localhost:5173 (log in again there: sessions are per host). On
staging and production each brand's host goes in `DJANGO_ALLOWED_HOSTS`, with its TLS certificate at the web
server.

Settings that make production unsafe are refused at startup with a message saying what to fix: debug on, HTTPS
off, a missing or short secret key, missing allowed hosts, an unknown `APP_ENV`. Before a deployment, also run
`python manage.py check --deploy`; with production settings it should only warn about HSTS subdomains and
preloading, decisions that wait for the domain.

## Development: opening the app on another device

Set this machine's Wi-Fi address in `.env` and restart:

```bash
# .env
DEV_LAN_IP=192.168.5.52

docker compose up -d && docker compose restart backend   # the frontend gets the new port, Django the new allowed host
```

Then open `http://192.168.5.52:5173` on the other device. One variable does both halves: `docker-compose.yml`
publishes the frontend on that address too (Django, the admin on :8000, and Postgres stay on this machine: Vite
stops proxying `/admin` while it's set), and Django accepts requests addressed to it. A set-password link made in
the admin then points at :8000: use the app's port (5173) instead. Leave it empty to close the app to the network again.

- The address can change when the router restarts (DHCP): update `DEV_LAN_IP`, or reserve the address in the router.
- Debug pages are on in development, so anyone on the network who triggers an error sees code and settings
  (passwords masked). Share the development app only on a network you trust, and only while needed.
- If the other device can't connect, Windows' firewall may block it: Docker Desktop's rules usually allow it,
  otherwise mark the Wi-Fi as a private network or allow inbound TCP 5173.

## Staging settings on this machine

To try staging or production settings locally, point Django at another file: variables already set in the
environment win over the file.

```bash
docker compose exec -e DJANGO_ENV_FILE=/app/.env.staging backend python manage.py check --deploy
```

`.env.*` files are git-ignored (only `.env.example` is committed).

Staging and production run on their own stack (gunicorn behind nginx, which serves the built frontend and the
figures via `X-Accel-Redirect`), built in `deploy/` and not deployed yet: [deploying.md](deploying.md); next to
the development stack, with diagrams: [architecture.md](architecture.md).

## Accounts and data per environment

- **Development** has the developer's accounts (`francisconog`, `francisco`, `teste`) and every exam.
- **Staging** may have test accounts with testing grants, and a copy of production's content.
- **Production** starts from an empty database: an admin, then Amanda's account (created in the admin; she sets
  her password from the e-mailed link), and she uploads her latest decks in the teacher's area; the development
  decks aren't imported. Never restore a development dump there: it would bring the
  development accounts and copyrighted exams. Testing grants that arrive anyway open nothing.

## Code that depends on the environment

Read the setting that names the behavior, not `APP_ENV` itself, so a test can switch one behavior at a time:

| Setting | Used by |
|---|---|
| `TESTING_GRANTS` | `QuestionQuerySet.visible_to`, `AccessGrant.save`, the access grant admin form, `grant_access --testing` |
| `TEACHING_MIN_STUDENTS` | `teaching/stats.py` |
| `DEV_LAN_IP` | `ALLOWED_HOSTS` (settings), `docker-compose.yml` (publishes :5173 on it), `frontend/vite.config.ts` (stops proxying `/admin` and `/static`) |
| `APP_ENV` | `/api/health` (the badge), the admin's title (`config/urls.py`), the e-mail subject prefix (`EMAIL_SUBJECT_PREFIX`, settings) |

Tests: `tests/test_environments.py` loads the settings in a fresh interpreter for each environment, with no
`.env` (`DJANGO_ENV_FILE=/dev/null`). The test suite itself runs with your `.env`, so it needs
`APP_ENV=development`: under staging or production settings tests fail (HTTPS redirects, no testing grants).
