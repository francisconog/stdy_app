# Security

What was checked, what protects the app today (and where in the code), and what is still to do, with a
risk rating for each item. Keep this file current: when something here changes, update its row and its test.

Last reviewed: 2026-10-07.

## What we protect, and from whom

| Asset | Why it matters |
|---|---|
| Copyrighted questions (GRE practice books: license `private`) | May only be seen by the platform admin |
| Paid decks (content owners' flashcards) | Their business: only students with access may see them |
| Students' data (answers, schedules, own explanations) | Private to each student |
| Accounts and the admin | An owner must never reach another owner's content, users, or the admin's account |
| Secrets (`.env`: Django secret key, database password, LLM API keys) | Never in the frontend or the repository |

**Roles** (`accounts.models.Role`, the only thing to set on a user; Django's `is_staff`/`is_superuser` follow
from it in `User.save`):

- **admin**: superuser; everything, including users and revoking access;
- **owner** (content owner): admin access limited to their own decks: upload, rename, publish/archive,
  view their cards, give students access (never revoke it);
- **student** (the default): studies the decks they've been given access to; no admin access.

## Risk scale

Likelihood × impact, each Low / Medium / High: **High** = fix before sharing the app beyond family and
friends; **Medium** = fix before going public / taking payments; **Low** = good practice, schedule it.

## Summary

| Area | Status | Residual risk |
|---|---|---|
| SQL injection | Checked: ORM only, no raw SQL | Low |
| IDOR / authorization in the API | Checked and tested | Low |
| IDOR in media files | **Was leaking, fixed** | Low |
| IDOR / privilege in the admin | Implemented with roles, tested | Low |
| Secrets in the frontend | Checked: nothing leaks | Low |
| Authentication: sessions, CSRF | In place | Low |
| Brute-force login | Throttled per IP | Medium (see to-do) |
| XSS (Markdown, figures) | In place | Low |
| File upload (decks) | Validated | Low-Medium |
| Network exposure (dev stack) | Fixed: localhost only | Low |
| API schema/docs exposure | Admins only | Low |
| Licensing (copyrighted content) | Fails closed | Low |
| Repository contents (`backend/data`) | **Not done** | High if the repo is ever pushed |
| Production settings (HTTPS, headers, media server) | **Not done** (no production yet) | High at deployment |

## Checks and measures

### SQL injection: Low

- **Checked**: every query goes through Django's ORM, which sends values as parameters, never as SQL text.
  A search for `.raw(`, `.extra(`, `RawSQL`, `cursor(` and `execute(` in `accounts/`, `content/`, `study/` and
  `config/` finds nothing (migrations excepted). Free text from users (the `q` search filter,
  `content/queries.py`) is used only in `icontains` lookups.
- **Rule**: don't add raw SQL. If it's ever unavoidable, use `params=[...]`, never string formatting.

### IDOR and authorization in the API: Low

An IDOR (insecure direct object reference) is reaching someone else's object by changing an id in a request.

- **One gate for content**: `QuestionQuerySet.visible_to(user)` (`content/models.py`) is the only way to choose
  which questions a user may see. It fails closed:
  - logged out or deactivated: nothing;
  - admin: everything;
  - owner: their own decks (any license, any status);
  - anyone else: decks they have an active `AccessGrant` for (not revoked, not expired), unless the deck is a
    draft, and only questions whose license may be shown to others. **A normal grant never unlocks `private`
    content**, so a mistaken grant on a GRE edition shows nothing.
  - the one exception, a **testing** grant (`AccessGrant.Source.TESTING`): it shows the deck whatever its
    license, for test accounts (`teste`). Only admins can give one: it isn't in the owners' form, and
    `AccessGrant.save` refuses one given by a non-admin; the command line (`grant_access --testing`) is admin
    access too. Accepted risk while the users are family and friends; see to-do #15.
- Every content endpoint uses it, and answers 404 (not 403) for anything outside it, so a URL doesn't reveal
  whether a question exists: `content/api.py` (list, detail, exams, taxonomy counts, explanations) and
  `study/api.py` (answering, repeat queue, own explanation, skip). Study sessions only pick from it
  (`study.services.session_scope`).
- **Per-user data** is always looked up together with the user: attempts (`pk=…, user=request.user`),
  sessions (`_own_session`), records and cards (`user=request.user`).
- **Writes**: editing a question's default explanation needs `Question.can_edit_explanation` (the deck's owner
  or an admin), else 403.
- **Tests**: `tests/test_access.py` (`test_visibility`, `test_testing_grants_show_private_content_and_only_admins_give_them`, `test_api_hides_other_decks`,
  `test_default_explanation_is_edited_by_the_decks_owner`), `tests/test_api.py` (licensing, other users'
  sessions, explanations).

### IDOR in media files: was leaking, fixed (Low)

- **Found**: figures were served as plain files at `/media/...`, with no login check: a private GRE figure
  downloaded without logging in, through both ports (5173 and 8000).
- **Fix**: `content/views.py:media` serves a file only if the user may see a question that uses it
  (`visible_to`), and 404 otherwise, logged out included. Only paths stored on a `Figure` row are served, so
  `../` tricks reach nothing. Responses are `Cache-Control: private` and carry a sandboxing
  `Content-Security-Policy`: an SVG opened directly can't run scripts. The URL pattern is in `config/urls.py`
  (the old `static()` media serving is gone).
- **Production**: set `DJANGO_MEDIA_ACCEL_REDIRECT` (e.g. `/protected-media/`) and configure the web server to
  serve `MEDIA_ROOT` only under that internal prefix (nginx `internal;`), so files are still checked by Django
  but sent by the server. Never expose `MEDIA_ROOT` directly.
- **Tests**: `test_media_needs_access_to_its_question`.

### Admin: roles, IDOR and privilege: Low

- Owners get **no Django model permissions**. Each admin screen they may use is an `OwnerScoped` admin
  (`content/admin.py`) that decides by role and filters every list and object page to their own decks:
  - Decks (`ExamEditionAdmin`): view, rename, publish/archive (owner and license are read-only), upload;
  - Cards (`QuestionAdmin`): view only;
  - Access (`AccessGrantAdmin`): view their decks' grants and **add** grants; no change, delete or the
    "Revoke access" action (admins only).
- Everything else (users, taxonomy, labels, study data, ...) uses Django's permissions, which owners don't
  have, so it's hidden and returns 403. **An owner can't see or change any account, yours included.**
- Another owner's deck, card or grant opened by URL is "not found" (object pages go through the filtered
  queryset). Form choices are limited server-side: the deck list in the grant and upload forms only offers
  the owner's decks, so posting another deck's id is rejected.
- List filters that would list every deck (by edition) are replaced for owners, so deck names of other owners
  don't leak through the sidebar.
- Owners pick students by **exact** username or e-mail (`OwnerGrantForm`); they can't browse the user list.
- A deck with students can't be moved back to draft (that would cut them off): archive instead.
- **Revoking someone's access to the app**: untick "active" on the user (admins only). Deactivated users are
  logged out on their next request (Django refuses inactive users) and see nothing (`visible_to`).
- **Tests**: `test_owner_admin_shows_only_their_decks`, `test_owner_can_give_access_but_not_revoke_it`,
  `test_students_have_no_admin`, `test_role_decides_admin_access`.

### Secrets and the frontend: Low

- **Checked**: Vite only puts variables named `VITE_*` into the browser bundle; there are none, and the code
  never reads `import.meta.env`. `BACKEND_URL` is read by `vite.config.ts` (the dev proxy), which runs in Node,
  not in the browser. The production build (`frontend/dist`) contains no secret (searched for the secret key,
  database password and API key names).
- **Dev server**: requests outside the app are refused: `/@fs/app/.env`, `/@fs/app/backend/...` and
  `/@fs/etc/passwd` answer 403; `/.env` returns the app's `index.html`, not the file. The dev server is for
  development only: production serves the built files.
- `.env` is git-ignored; Django refuses to start without `DJANGO_SECRET_KEY` when `DEBUG` is off
  (`config/settings.py`).

### Authentication, sessions and CSRF: Low

- Session cookie: `HttpOnly`, `SameSite=Lax`, `Secure` when not in debug. Login rotates the session.
- CSRF: every unsafe API call needs the `X-CSRFToken` header (Django Ninja `django_auth`); login checks it
  explicitly (`accounts/api.py`), which also prevents login CSRF. The admin uses Django's CSRF forms.
- Passwords: Django's validators (similarity, length, common passwords, numeric), PBKDF2 hashing.
- **Brute force: Medium**: `/api/auth/login` allows 10 attempts per minute per IP (`LoginThrottle`,
  `DJANGO_LOGIN_THROTTLE_RATE`); the 11th gets 429. Test: `test_login_is_throttled`. Limits: the count is per
  process (local memory cache) and per IP, so a distributed attack isn't stopped, and the admin login
  (`/admin/login/`) isn't throttled. See the to-do.

### XSS: Low

- Question text, explanations (including owners' and students' own) are Markdown rendered by `react-markdown`
  (`frontend/src/components/Markdown.tsx`) **without** raw HTML (no `rehype-raw`): HTML in the text is shown
  as text. Links go through react-markdown's URL filter (`javascript:` is dropped). KaTeX runs with `trust`
  off, so `\href`/`\url` can't produce script links.
- Anki HTML is converted to Markdown at import (`ingest/sources/anki_cards/apkg.py`), never stored as HTML.
- Figures: served with a sandboxing CSP (see media).

### File uploads (decks): Low-Medium

`content/decks.py`, through the admin's "Upload an Anki deck" (owners and admins only):

- `.apkg` only; at most 200 MB; it must be a zip; at most 50,000 files, 1 GB unpacked, and no file expanding
  more than 200× (zip bombs): checked **before** anything parses it (`check_package`).
- The file is stored as `raw/<edition>/deck.apkg`, a name we choose; the edition id comes from the title
  through `slugify`. Media names inside the deck are sanitized (`safe_name`), so they can't escape their
  folder.
- The collection inside is a SQLite database, opened from a temporary copy; a broken one is reported as an
  upload error. Residual risk: parsing runs in the web process; uploads come from trusted owners only.
- The uploader must confirm they hold the rights. New decks are drafts (invisible to students) until
  published.
- **Tests**: `test_owner_uploads_a_deck` (including another owner's deck as target and the rights box),
  `test_upload_rejects_bad_files`.

### Network exposure (development): Low

- **Found**: the database (password `stdy`), Django and Vite listened on every network interface, so other
  devices on the network could reach them, depending on the firewall.
- **Fix**: `docker-compose.yml` publishes all three on `127.0.0.1` only. Run `docker compose up -d` once to
  apply it to a running stack.

### API schema and docs: Low

`/api/docs` and `/api/openapi.json` list every endpoint: admins only (`config/api.py`, `admins_only`); others
are sent to the admin login. The frontend's types come from `manage.py export_openapi_schema`, not over HTTP.
Test: `test_api_docs_are_for_admins`.

### Licensing: Low

`License.from_rights` maps anything unknown to `private` (fails closed); `visible_to` never shows `private`
content to anyone but its owner and admins; anything sold must come from `for_paid_decks()` (never `private` or
`owned`). Tests: `tests/test_app.py` (licensing), `test_visibility`.

## To-do

Not done yet, most urgent first.

| # | Item | Risk | Notes |
|---|---|---|---|
| 1 | Keep `backend/data/` out of git (copyrighted GRE PDFs, paid `.apkg` decks, paid LLM outputs) | **High** if the repo is pushed | `.gitignore` doesn't exclude it today. Ignore everything but `taxonomy.yaml` and docs, or keep the repo private and back the data up elsewhere |
| 2 | Production settings: HTTPS only, HSTS, `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT`, a content security policy for the SPA; pass `manage.py check --deploy` | **High** at deployment | Nothing is deployed yet |
| 3 | Production media: X-Accel-Redirect (or X-Sendfile) with `MEDIA_ROOT` internal-only | **High** at deployment | The view is ready (`DJANGO_MEDIA_ACCEL_REDIRECT`) |
| 4 | Upload size limit at the web server (`client_max_body_size`) | Medium | Django checks the size, but only after receiving the file |
| 5 | Brute force: shared cache (Redis) for throttles, per-account lockout, throttle the admin login (`/admin/login/`) too | Medium | Before going public |
| 6 | Two-factor authentication for admins and owners | Medium | e.g. django-otp |
| 7 | Payments: verify webhook signatures (Mercado Pago / Pagar.me), idempotent grant creation, subscription expiry → `AccessGrant.expires_at`; give and revoke access in one place | Medium | With the payment system |
| 8 | Password reset and e-mail verification flows | Medium | Before self-registration |
| 9 | Dependency audits in CI: `pip-audit`, `npm audit` | Medium | |
| 10 | Logging and alerts: failed logins, grants given/revoked, uploads (admin's LogEntry covers admin edits only) | Low-Medium | |
| 11 | Session lifetime: shorter `SESSION_COOKIE_AGE`, logout everywhere on password change | Low | Django default is 2 weeks |
| 12 | Parse uploads in a background worker / separate process | Low | Owners are trusted today |
| 13 | Database user with least privilege for the app (no superuser) and encrypted backups | Low | At deployment |
| 14 | Owners can tell whether a username/e-mail exists (grant form) | Low | Owners are trusted; revisit with self-service owners |
| 15 | Testing grants open private content to their account | Low now, **High** in production | Revoke them (admin, filter source = testing) before the app is public, or drop testing grants and use a copy of the database for tests |
