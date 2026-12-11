# Security

What was checked, what protects the app today (and where in the code), and what is still to do, with a
risk rating for each item. Keep this file current: when something here changes, update its row and its test.

Last reviewed: 2026-12-07.

## What we protect, and from whom

| Asset | Why it matters |
|---|---|
| Copyrighted questions (GRE practice books: license `private`) | Seen only by their owner and admins (outside production, also test accounts with a testing grant) |
| Paid decks (content owners' flashcards) | Their business: only students with access may see them |
| Students' data (answers, schedules, own explanations) | Private to each student |
| Accounts and the admin | An owner must never reach another owner's content, users, or the admin's account |
| Secrets (`.env`: Django secret key, database password, LLM API keys) | Never in the frontend or the repository |

**Roles** (`accounts.models.Role`, the only thing to set on a user; Django's `is_staff`/`is_superuser` follow
from it in `User.save`):

- **admin**: superuser; everything, including users and revoking access;
- **owner** (content owner): admin access limited to their own decks: upload, rename, publish/archive,
  view their cards, give students their catalog at a level or one deck (never revoke it);
- **student** (the default): studies the decks they've been given access to (a teacher's catalog, or one deck); no admin access.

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
| File upload (materials, `.docx` and its PDF) | Validated, no external entities, limits before parsing | Low-Medium |
| Network exposure (dev stack) | Fixed: localhost only (the app on the local network with `DEV_LAN_IP`) | Low |
| API schema/docs exposure | Admins only | Low |
| Licensing (copyrighted content) | Fails closed | Low |
| Personal data (profile, address, education) | Own rows only, admins in the admin; minimal collection | Low |
| Repository contents (`backend/data`) | Git-ignored (but the data needs its own backup) | Low |
| Production settings (HTTPS, content security policy and headers, media server) | Built (`deploy/`), not deployed; HSTS subdomains and preload left | High until deployed |
| Security events and alerts | Built (`audit/`, `deploy/watch.sh`); alert e-mails once SES is set up | Low |
| Database user and backups | Built (`deploy/db/app-role.sql`, `deploy/backup.sh`), not deployed | Low |

## Checks and measures

### SQL injection: Low

- **Checked**: every query goes through Django's ORM, which sends values as parameters, never as SQL text.
  A search for `.raw(`, `.extra(`, `RawSQL`, `cursor(` and `execute(` in `accounts/`, `audit/`, `brands/`,
  `content/`, `study/`, `teaching/` and `config/` finds nothing (migrations excepted). Free text from users (the `q` search filter,
  `content/queries.py`) is used only in `icontains` lookups.
- **Rule**: don't add raw SQL. If it's ever unavoidable, use `params=[...]`, never string formatting.

### IDOR and authorization in the API: Low

An IDOR (insecure direct object reference) is reaching someone else's object by changing an id in a request.

- **One gate for content**: `QuestionQuerySet.visible_to(user)` (`content/models.py`) is the only way to choose
  which questions a user may see. It fails closed:
  - logged out or deactivated: nothing;
  - admin: everything;
  - owner: their own decks (any license, any status);
  - anyone else: decks an active `AccessGrant` (not revoked, not expired) opens, to the deck itself or to its
    owner's catalog (every deck the teacher owns, at any level; through a catalog an archived deck stays only
    for those who answered one of its cards), unless the deck is a draft that was never published, and only questions whose license may be shown to others. **A normal grant never unlocks `private`
    content**, so a mistaken grant on a GRE edition shows nothing. A grant names exactly one deck or one
    catalog (a check constraint, `grant_deck_or_catalog`); a deck's grant is flashcards only (level 1), and the
    owners' forms only offer their own catalog and decks.
  - the one exception, a **testing** grant (`AccessGrant.Source.TESTING`): it shows the deck whatever its
    license, for test accounts (`teste`), and only per deck (a check constraint, `testing_grant_per_deck`).
    Only admins can give one: it isn't in the owners' form, and
    `AccessGrant.save` refuses one given by a non-admin; the command line (`grant_access --testing`) is admin
    access too. **Testing grants don't exist in production** (`settings.TESTING_GRANTS`, from `APP_ENV`): they
    can't be given there, and any that arrive with copied data open nothing ([environments.md](environments.md)).
- Every content endpoint uses it, and answers 404 (not 403) for anything outside it, so a URL doesn't reveal
  whether a question exists: `content/api.py` (list, detail, exams, taxonomy counts, explanations) and
  `study/api.py` (answering, repeat queue, own explanation, skip). Study sessions only pick from it
  (`study.services.session_scope`).
- **Brands filter, never grant.** On a brand's host the lists keep to that brand's decks
  (`Question.objects.in_brand`, applied *after* `visible_to`), so a brand can hide a deck from a list but never
  show one: a question of another brand still opens by URL if the user may see it, and a brand's own deck still
  needs a grant (`tests/test_brands.py`, `test_a_brand_is_not_an_access_rule`). The host comes from the request
  (`Host`, checked by `ALLOWED_HOSTS`); forging it only changes which of the user's own decks are listed.
  `GET /api/brand`, its logos, icon and manifest are public (the login page and the browser tab wear the brand): a
  name, colors and images, nothing about users or content.
- **Per-user data** is always looked up together with the user: attempts (`pk=…, user=request.user`),
  sessions (`_own_session`), records and cards (`user=request.user`).
- **Writes**: editing a question's default explanation needs `Question.can_edit_explanation` (the deck's owner
  or an admin), else 403. Editing a question itself (`GET` / `PUT .../content`, which carry the answer key)
  needs `Question.can_edit_content` (the deck's owner or an admin, like the explanation), else 403
  (`test_only_the_decks_owner_and_admins_edit_questions`).
- **Answer keys ahead of time**: a study session's `next` returns the answer key of the item it serves and of
  the items ahead (`?ahead=`, up to 5), so an answer can be graded on the device when the connection drops. They
  are keys of items the user may already answer and see (the session's own, through `visible_to`); reading one
  early only spoils the user's own study. Question details and lists never carry the key.
- **Answers sent late** carry the device's id (`client_id`, unique per user: a retry returns the first answer,
  never another user's) and how long ago they were given, at most 7 days (`ANSWER_MAX_AGE`); the device's outbox
  is kept per user in localStorage and holds only answers on their way, no content.
- **The teacher's area** (`teaching/api.py`): every deck endpoint looks the deck up among the user's own
  (`my_decks`: admins see all), so another owner's deck is a 404, never a 403 that confirms it exists. Owners
  give their catalog at a level (`/api/teaching/students`: owners only, to their own catalog; the list is
  their own students, admins see everyone's), never revoke it. The per-deck endpoints don't check the role
  again: an owner demoted to student
  keeps managing the decks they still own. Accepted: teachers are few and known personally, and a demotion
  must never take a deck away from its students. Statistics are aggregates over the deck's students and are empty below
  `TEACHING_MIN_STUDENTS` (5 in production): with fewer, totals would describe identifiable people. A deck's
  students are those with access who answered its cards (`students_of`): every subscriber of a catalog has
  access to every deck in it, so counting access would let the minimum be met by people the totals say
  nothing about. No endpoint
  gives an owner one student's answers (`tests/test_teaching.py`). A deck's versions are looked up among
  that deck's (`_version`), so another owner's version, its preview or its package is a 404 too
  (`test_a_new_version_is_previewed_then_applied_and_kept`).
- **Tests**: `tests/test_access.py` (`test_visibility`, `test_a_catalog_grant_opens_every_deck_of_its_teacher`,
  `test_a_grant_is_to_one_deck_or_one_catalog`, `test_testing_grants_show_private_content_and_only_admins_give_them`, `test_api_hides_other_decks`,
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
- **Staging and production**: `deploy/compose.yml` sets `DJANGO_MEDIA_ACCEL_REDIRECT=/protected-media/`, and the
  stack's nginx serves `MEDIA_ROOT` only under that internal prefix (`internal;`, `deploy/nginx/default.conf.template`),
  so files are still checked by Django but sent by nginx; a browser asking for `/protected-media/` gets a 404.
  Never expose `MEDIA_ROOT` directly.
- **Materials' pictures** (`materials/…` under `MEDIA_ROOT`) take the same route: served only when the path is
  stored on a `MaterialImage` of a material the user may read (`Material.objects.readable_by`: level 2 of the
  teacher's catalog, the owner or an admin), else 404. A level-1 student, who sees the title locked, gets no
  picture.
- **Tests**: `test_media_needs_access_to_its_question`, `test_reading_a_chapter_and_keeping_the_position`.

### Admin: roles, IDOR and privilege: Low

- Owners get **no Django model permissions**. Each admin screen they may use is an `OwnerScoped` admin
  (`content/admin.py`) that decides by role and filters every list and object page to their own decks:
  - Decks (`ExamEditionAdmin`): view, rename, publish/archive, set the board (exam, edition and license are
    read-only; the owner isn't shown), upload;
  - Cards (`QuestionAdmin`): view only;
  - Access (`AccessGrantAdmin`): view the grants to their catalog and their decks and **add** grants (no deck
    chosen: their catalog at a level; a deck: flashcards only); no change, delete or the
    "Revoke access" action (admins only). They search their grants by username only, never by e-mail, which
    would confirm a student's address.
- Everything else (users, taxonomy, labels, study data, ...) uses Django's permissions, which owners don't
  have, so it's hidden and returns 403. **An owner can't see or change any account, yours included.**
- Another owner's deck, card or grant opened by URL is "not found" (object pages go through the filtered
  queryset). Form choices are limited server-side: the deck list in the grant and upload forms only offers
  the owner's decks, so posting another deck's id is rejected.
- List filters that would list every deck (by edition) are replaced for owners, so deck names of other owners
  don't leak through the sidebar.
- Owners pick students by **exact** username or e-mail (`OwnerGrantForm`, and `add_student` in
  `teaching/api.py`); they can't browse the user list. `tests/test_teaching.py`
  (`test_giving_access_to_the_catalog`) covers the catalog: another teacher's list, admins, students.
- **Students are never cut off** by what happens to a deck or its teacher: a deck moved back to draft after
  being published stays open to its students, marked as being revised (`ExamEdition.published_at`); archived,
  it takes nobody new; a demoted or deactivated teacher's decks stay open; a deck with access grants can't be
  deleted (`AccessGrant.edition` is `PROTECT`). A new version uploaded by the owner replaces the cards: cards
  it dropped are hidden from everyone (`Question.removed`), their history kept. Tests:
  `test_a_deck_with_students_goes_back_to_draft_and_they_keep_it`,
  `test_students_keep_a_deck_whatever_happens_to_its_teacher`, `test_a_new_version_replaces_the_deck`.
- **Revoking someone's access to the app**: untick "active" on the user (admins only). Deactivated users are
  logged out on their next request (Django refuses inactive users) and see nothing (`visible_to`).
- **Tests**: `test_owner_admin_shows_only_their_decks`, `test_owner_can_give_access_but_not_revoke_it` (also the search), `test_revoking_in_the_edit_form_says_who_did_it`,
  `test_students_have_no_admin`, `test_role_decides_admin_access`.

### Secrets and the frontend: Low

- **Checked**: Vite only puts variables named `VITE_*` into the browser bundle; the only one is
  `VITE_USE_POLLING` (a dev flag, not a secret), and the code never reads `import.meta.env`.
  `BACKEND_URL` is read by `vite.config.ts` (the dev proxy), which runs in Node,
  not in the browser. The production build (`frontend/dist`) contains no secret (searched for the secret key,
  database password and API key names).
- **Dev server**: requests outside the app are refused: `/@fs/app/.env`, `/@fs/app/backend/...` and
  `/@fs/etc/passwd` answer 403; `/.env` returns the app's `index.html`, not the file. The dev server is for
  development only: production serves the built files.
- `.env` is git-ignored. Outside development Django refuses to start without a secret key of 50+ characters or
  without `DJANGO_ALLOWED_HOSTS`, and production refuses debug pages and plain HTTP (`config/settings.py`,
  [environments.md](environments.md)). `APP_ENV` unset means production, so a forgotten setting fails closed.

### Authentication, sessions and CSRF: Low

- Session cookie: `HttpOnly`, `SameSite=Lax`, `Secure` whenever HTTPS is on (`DJANGO_HTTPS`: on outside
  development, always on in production). Login rotates the session.
- **Session lifetime** (#11): 7 days without using the app (`SESSION_COOKIE_AGE`; the expiry pushed back at most
  once a day, `SESSION_REFRESH_SECONDS`), an admin's 12 hours after logging in, used or not
  (`ADMIN_SESSION_SECONDS`; `accounts/sessions.py`). Test: `test_a_login_lasts_a_week_of_use_and_an_admin_12_hours`.
- **Set-password links** (#8, `accounts/passwords.py`): an admin creates an account without a password and its
  owner sets the first one through a link e-mailed to its address (no password is ever sent by hand); anyone asks
  for a link on the login page. The token is Django's (`default_token_generator`): signed with the secret key,
  3 days (`PASSWORD_RESET_TIMEOUT`), dead once the password changes or the account logs in, so it works once;
  inactive accounts get none. Asking answers 204 whatever the address (unknown, inactive, or an account's), at the
  login's throttle per IP and one e-mail a minute per account. Sending takes a moment longer when an account
  exists (the e-mail is sent in the request): with 10 tries a minute per IP, it leaks little. Setting the password
  goes through Django's validators, ends the account's other sessions and logs in; each link sent and each
  password set is a security event. The link holds the token in its path: the page loads nothing from other
  origins and sends `Referrer-Policy: same-origin`. It does reach the stack's access logs (nginx's, and gunicorn's
  request line), kept with the container logs (5 × 10 MB), where it works until it is used or expires: only someone
  with access to the server reads them. Tests: `tests/test_passwords.py`.
- CSRF: every unsafe API call needs the `X-CSRFToken` header (Django Ninja `django_auth`); the POSTs that run
  without a session (login, asking for a set-password link, setting the password) check it explicitly
  (`accounts/api.py`, `_csrf_failed`), which also prevents login CSRF. The admin uses Django's CSRF forms.
- Passwords: Django's validators (similarity, length, common passwords, numeric), PBKDF2 hashing.
- **Brute force: Medium**: `/api/auth/login` allows 10 attempts per minute per IP (`LoginThrottle`,
  `DJANGO_LOGIN_THROTTLE_RATE`); the 11th gets 429. **The IP is the one the proxy saw** (`NINJA_NUM_PROXIES`,
  `DJANGO_NUM_PROXIES`: 0 in development, `REMOTE_ADDR`; 2 on staging and production, behind Caddy and the
  stack's nginx: Caddy writes the client's address to `X-Forwarded-For`, ignoring the client's own value, and nginx
  appends Caddy's). It was bypassable until 2026-11-28: with the setting unset, Ninja keyed on the whole
  `X-Forwarded-For` header, which a client can change on every attempt. Tests: `test_login_is_throttled`,
  `test_login_throttle_ignores_a_forged_forwarded_for`. Limits: the count is per process (local memory cache),
  so production's 3 gunicorn workers count apart and up to about 30 attempts a minute get through; it's per IP,
  so a distributed attack isn't stopped, and the admin login (`/admin/login/`) isn't throttled.
  See the to-do.

### XSS: Low

- Question text, explanations (including owners' and students' own) are Markdown rendered by `react-markdown`
  (`frontend/src/components/Markdown.tsx`) **without** raw HTML (no `rehype-raw`): HTML in the text is shown
  as text, except three exact tags with no other attributes (`<span class="c-<color>">`, `<mark class="hl-<color>">`,
  `<u>`) from a fixed palette, which `rehypeInlineStyles` (`frontend/src/lib/markdown.ts`) makes into elements
  (`MarkdownStyles.test.tsx`).
  Links go through react-markdown's URL filter (`javascript:` is dropped). KaTeX runs with `trust`
  off, so `\href`/`\url` can't produce script links.
- Anki HTML is converted to Markdown at import (`ingest/sources/anki_cards/apkg.py`), keeping only those three
  tags (colors, highlights, underlines).
- Figures: served with a sandboxing CSP (see media).
- Materials: the `.docx` is turned into the same Markdown (`materials/convert.py` through Anki's
  `html_to_markdown`): only those three tags come out, links only when external `http(s)` ones, pictures only as
  files we name. The reader renders it with the same `<Markdown>`.

### File uploads (decks): Low-Medium

`content/decks.py`, through the admin's "Upload an Anki deck" or the teacher's area (`/api/teaching/decks`,
`.../versions`), owners and admins only:

- `.apkg` only; at most 200 MB; it must be a zip; at most 50,000 files, 1 GB unpacked, and no file expanding
  more than 200× (zip bombs): checked **before** anything parses it (`check_package`).
- The file is stored as `raw/<edition>/deck.apkg`, a name we choose; the edition id comes from the title
  through `slugify`. Every upload is also kept as `flashcards/anki_cards/packages/<random>.apkg` under `INGEST_DATA_DIR`
  (a deck's history): outside `MEDIA_ROOT`, so never served as a media file, only through the version download
  for the deck's owner and admins. A preview parses the package in a temporary folder. Media names inside the deck are sanitized (`safe_name`), so they can't escape their
  folder.
- The collection inside is a SQLite database, opened from a temporary copy; a broken one is reported as an
  upload error. Residual risk: parsing runs in the web process; uploads come from trusted owners only.
- The uploader must confirm they hold the rights. New decks are drafts (invisible to students) until
  first published.
- **Tests**: `test_owner_uploads_a_deck` (including another owner's deck as target and the rights box),
  `test_upload_rejects_bad_files`, `test_uploading_through_the_api`,
  `test_a_new_version_is_previewed_then_applied_and_kept`.

### File uploads (materials): Low-Medium

`materials/services.py`, through the teacher's area (`/api/teaching/materials`, `.../versions`,
`.../versions/{id}/pdf`), owners and admins only:

- `.docx` only; at most 50 MB; it must be a zip; at most 5,000 files, 300 MB unpacked, and no file expanding more
  than 200×: checked **before** anything is read (`convert.check`).
- Its XML is parsed by the standard library with a DOCTYPE or entity declaration refused (no billion laughs, no
  external entities).
- Pictures are opened with Pillow (`verify`) and kept only as PNG, JPEG, GIF or WebP, under names we choose; the
  others (EMF, WMF, …) are left out with a warning. They are stored under `MEDIA_ROOT/materials/<material>/<version>/`
  and served as above.
- The upload is kept as `materials/uploads/<random>.docx` under `INGEST_DATA_DIR`: outside `MEDIA_ROOT`, never
  served as a media file, only through the version download for the owner and admins.
- The PDF exported from the document (`materials/pdf.py`, pypdf): `.pdf` only, at most 50 MB, a `%PDF-` header,
  no password, readable, 1 to 2,000 pages; checked before anything is kept (with a `.docx` in the same form, a bad
  PDF keeps neither). Kept as `materials/uploads/<random>.pdf` under `INGEST_DATA_DIR`, like the `.docx`.
- A reader's copy (`GET /api/materials/{id}/pdf`, through `readable_by`: 403 below level 2, 404 when not listed)
  carries their full name and e-mail at the foot of every page and in its Subject, so a shared copy shows whose it
  was; the response is `private, no-store`, and each download is a security event (`material_downloaded`). The
  stamp is a deterrent, not a lock: it can be cropped or covered. Stamping parses the teacher's PDF in the web
  process, per download (about 1.5 s for 78 pages).
- The uploader must confirm they hold the rights. A new material is a draft (its owner only) until published;
  a new version is a preview, read only by its owner and admins (`?version=`), until applied. Residual risk:
  parsing runs in the web process; uploads come from trusted owners only.
- **Tests**: `test_what_is_refused`, `test_a_bomb_is_refused_before_reading`,
  `test_teachers_upload_and_manage_their_own`, `test_a_new_version_is_previewed_then_applied`,
  `test_what_pdf_is_refused`, `test_students_download_the_pdf_with_their_name`,
  `test_the_pdf_can_come_with_the_document`.

### Brand logos and icons: Low

The logo, its version for dark backgrounds and the icon (square, at least 192 px) are uploaded in the admin (admins) or on the brand page of
the teacher's area (the brand's teachers, `my_brands`; another brand is a 404): PNG, JPEG or WebP up to 1 MB,
checked as an image by Pillow (`ImageField` in the admin; `Image.verify` and the model's validators in the
teacher's area), so no SVG (it can carry scripts). Teachers change the name, logos, icon and colors only, never the
host or the teachers (admins, in the admin), and each change is recorded (`brand_changed`, the fields changed; an admin's changes are in the admin's history, `LogEntry`). Like the decks, saving a brand doesn't check the role again: a demoted teacher still listed on the brand keeps editing it until an admin removes them from its teachers. Stored
under `MEDIA_ROOT/brands/` with Django's storage naming; `media()` doesn't serve them (not a `Figure`): only
`GET /api/brand/logo`, `/logo-dark` and `/icon` do, for the request's brand, and the teacher's area's
`/api/teaching/brands/{id}/logo` (`/logo-dark`, `/icon`) for the brand page, with
`Content-Security-Policy: default-src 'none'; sandbox` (`image_response`). Without an uploaded icon the server
draws one from the brand's name and top bar color (`brands/icons.py`, Pillow's own font: no file read from the
request). The manifest is JSON built from the brand's name and colors. Tests:
`test_owners_edit_their_brand_in_the_teachers_area`, `test_every_host_has_an_icon_and_a_manifest`.

### Network exposure (development): Low

- **Found**: the database (password `stdy`), Django and Vite listened on every network interface, so other
  devices on the network could reach them, depending on the firewall.
- **Fix**: `docker-compose.yml` publishes all three on `127.0.0.1` only, except that `DEV_LAN_IP` (development
  only) opens the app on purpose to the local network, and with it the API through Vite's proxy. The admin is
  proxied by Vite too (on the app's address, as in production), but not while `DEV_LAN_IP` is set
  (`frontend/vite.config.ts`): it stays on this machine.
  Run `docker compose up -d` once to
  apply it to a running stack.

### API schema and docs: Low

`/api/docs` and `/api/openapi.json` list every endpoint: admins only (`config/api.py`, `admins_only`); others
are sent to the admin login. The frontend's types come from `manage.py export_openapi_schema`, not over HTTP.
Test: `test_api_docs_are_for_admins`.

### Licensing: Low

`License.from_rights` maps anything unknown to `private` (fails closed); `visible_to` never shows `private`
content to anyone but its owner and admins (and, outside production only, test accounts with a testing grant);
anything sold must come from `for_paid_decks()` (never `private` or
`owned`). Tests: `tests/test_app.py` (licensing), `test_visibility`.

### Personal data: Low

Users' personal information (name, birth date, phone, address, education, goals) is personal data under the LGPD.

- **No IDOR by construction**: `/api/me/*` (`accounts/me.py`) reads and writes `request.user`'s rows only and takes
  no ids; education and target exams are replaced as whole lists, so they need no ids either. Test:
  `test_each_user_sees_only_their_own`.
- **Kept apart**: the data lives in `accounts_profile`, `accounts_education` and `accounts_targetexam`, not on the
  login table. In the admin it's only on the user screen, which owners can't open (they have no user
  permissions); owners see a student's username and display name (preferred or first name), nothing else.
- **Minimal collection**: everything is optional. The CPF isn't collected, and the address isn't required, until
  payments need them (at checkout).
- **Account takeover**: changing the e-mail or the password needs the current password, throttled per user at
  the login rate (`PasswordCheckThrottle`, per process like the login's); new passwords go through Django's validators; a password change
  keeps the current session and ends the others (`update_session_auth_hash`). Tests: `test_change_email_*`,
  `test_change_password`, `test_password_checks_are_throttled`.
- **Input**: validated server-side (lengths, CEP and phone as digits, UF list, plausible dates, IANA time zones);
  React escapes everything shown.
- **ViaCEP**: the address lookup runs in the browser and sends only the 8 CEP digits, without cookies or referrer
  (`frontend/src/lib/cep.ts`); its answer is used as plain strings in form fields. The content security policy
  allows it (`connect-src https://viacep.com.br`, below).
- **Target exams** link to an app exam only when the user can see it, so they don't reveal which exams exist.
- **E-mail uniqueness** (database constraint, ignoring case) means changing to an address in use says so: an
  existence check, limited to logged-in users and throttled (to-do #14).

### Content security policy and headers (staging and production): Low once deployed

The stack's nginx sets them on the SPA's pages (`deploy/nginx/security-headers.inc.template`); Django sets its own
on the API and the admin (nosniff, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, COOP, HSTS), but no
content security policy: the admin's pages have none.

- Scripts and styles only from the app's own origin, images and fonts from it or `data:` URLs, and no inline script (the theme and brand
  script is `frontend/public/boot.js`); `connect-src` adds ViaCEP; `object-src 'none'`, `frame-ancestors 'none'`.
- Enforced on production; Report-Only on staging during the beta (`CSP_HEADER` in `.env.<stack>`), so a violation
  shows in the browser's console without breaking anything.
- Also `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and HSTS as long as Django's
  (`DJANGO_HSTS_SECONDS`: 30 days on production, 0 on staging).
- No automated test: the headers come from nginx, outside the test suite.

### Security events and alerts: Low

- **Recorded** (`audit/`, table `audit_event`): logins, failed logins and logouts, refused attempts, wrong
  passwords and e-mail or password changes (without the values), set-password links sent, role changes, access given or revoked, deck,
  material, version and PDF uploads and rejected uploads, who downloaded a material's PDF, brand changes in the teacher's area; each with the account, the username and the client's address
  (`audit/events.py`, `client_ip`: the address the first proxy saw, as for the throttles).
- **Read-only**: admins see them in the admin (Security events); nobody adds, changes or deletes them there. The
  app's database user can add and read events but not change or delete them (`deploy/db/app-role.sql`), so code
  run in the app can't hide what it did. `prune_events` removes them after six months (Marco Civil art. 15), as the
  database owner, after the nightly backup.
- **Alerts** (`audit/alerts.py`), e-mailed to `DJANGO_ALERT_EMAILS`: 20 failed logins from one address or 10 on
  one username within 15 minutes, a login refused for too many attempts, and server errors (`audit/errors.py`: the
  method, path, account id and traceback, never the request's headers, cookies or body, unlike Django's own error
  e-mails), each at most once an hour per address, account or error; an account made admin, every time.
- **From the server** (`deploy/watch.sh`, every 5 minutes): the site through Caddy over HTTPS, the containers and
  the disk, reported to healthchecks.io, which also e-mails when the reports stop.
- **Tests**: `tests/test_audit.py` (`test_logins_are_recorded_with_the_clients_address`,
  `test_client_address_is_never_garbage`, `test_many_failed_logins_on_one_account_alert_once`,
  `test_a_new_admin_sets_off_an_alert_every_time`, `test_events_are_for_admins_and_read_only`,
  `test_server_errors_are_emailed_once_an_hour_without_the_request`, `test_old_events_are_pruned`).

### Database user and backups (staging and production): Low

- **The app's database user** reads and writes rows, nothing else: not a superuser, it can't create or alter
  tables, read the server's files or run programs (`deploy/db/app-role.sql`, set up on every deploy after the
  migrations and on every restore). Migrations, dumps and restores run as the database owner, whose password is in
  `.env.<stack>.owner`, given only to the db container, `manage` and `backup`, never to the app.
- **Backups** (`deploy/backup.sh`, nightly on production): the database and the files (`MEDIA_ROOT`,
  `INGEST_DATA_DIR`), encrypted to two age public keys whose private keys aren't on the server, sent to an S3
  bucket in São Paulo that the server's key can only add to (`deploy/backup/iam-policy.json`: no list, read or
  delete); daily ones kept 30 days, monthly ones a year (`lifecycle.json`). A missed or failed night e-mails
  through healthchecks.io. Restoring: `deploy/restore.sh` ([deploying.md](deploying.md#restoring-a-backup)).
- **No automated test**: tried by hand on a local stack with an S3 stand-in (the app's user refused DDL,
  `COPY TO PROGRAM` and file reads; the backup key couldn't list or read; restores from a backup and from a
  deploy's dump).

## To-do

Open items, and those built but not yet in force; done ones say so.

| # | Item | Risk | Notes |
|---|---|---|---|
| 1 | Back up `backend/data/` (copyrighted GRE PDFs, paid `.apkg` decks, paid LLM outputs) outside git | Medium | Half done: git ignores it except `taxonomy.yaml` and `LABELING_PIPELINE.md`, but it exists only on this disk, with no backup off it yet (ROADMAP, "Back up `backend/data/`") |
| 2 | Production settings: a content security policy for the SPA (`connect-src 'self' https://viacep.com.br`), set by the web server; HSTS subdomains and preloading once the domain is settled | **High** at deployment | HTTPS only, HSTS (30 days), `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT` and SMTP mail are done (`APP_ENV=production`); `check --deploy` warns only about HSTS subdomains and preloading. Built: the policy on the SPA's pages (`deploy/nginx/security-headers.inc.template`, the theme and brand script moved to `public/boot.js`), enforced on production, Report-Only on staging during the beta; Caddy sets `X-Forwarded-Proto` |
| 3 | Production media: X-Accel-Redirect (or X-Sendfile) with `MEDIA_ROOT` internal-only | **High** at deployment | Built: `deploy/` (nginx `internal;` location, the setting in `compose.yml`); done once the stacks are deployed |
| 4 | Upload size limit at the web server (`client_max_body_size`) | Medium | Built: 2 MB, 4 MB on the brand page's save (up to three 1 MB images), about 101 MB on the material upload paths (a `.docx` and its PDF), about 201 MB on the deck upload paths and the admin (`deploy/nginx/default.conf.template`); done once the stacks are deployed |
| 5 | Brute force: shared cache (Redis) for throttles, per-account lockout, throttle the admin login (`/admin/login/`) too | Medium | Before going public |
| 6 | Two-factor authentication for admins and owners | Medium | e.g. django-otp |
| 7 | Payments: verify webhook signatures (Mercado Pago), idempotent grant creation, subscription expiry → `AccessGrant.expires_at`; give and revoke access in one place | Medium | With the payment system |
| 8 | Password reset and e-mail verification flows | Medium | Password reset done (set-password links, for invitations and forgotten passwords); e-mail verification before self-registration |
| 9 | Dependency audits in CI: `pip-audit`, `npm audit` | Medium | Done: `.github/workflows/ci.yml` runs both on every push and pull request (`npm audit` fails on high and critical advisories), in a job apart from the tests |
| 10 | Logging and alerts: failed logins, grants given/revoked, uploads (admin's LogEntry covers admin edits only) | Low-Medium | Built: security events in `audit_event` (logins and failures, refused attempts, password and e-mail changes, set-password links sent, role changes, access given and revoked, uploads, material PDF downloads, brand changes in the teacher's area), read-only in the admin for admins, add-only for the app's database user, kept six months (`audit/`); alert e-mails for failed-login bursts, a refused login, a new admin and server errors (without the request's headers, cookies or body), at most one an hour per address, account or error (a new admin every time); the site, containers and disk watched from the server (`deploy/watch.sh`). Done once SES and the alert addresses are set up on the server ([deploying.md](deploying.md#alerts)) |
| 11 | Session lifetime: shorter `SESSION_COOKIE_AGE` | Low | Done: 7 days without use, admins 12 hours from the login |
| 12 | Parse uploads in a background worker / separate process | Low | Owners are trusted today |
| 13 | Database user with least privilege for the app (no superuser) and encrypted backups | Low | Built: the app's user reads and writes rows only (`deploy/db/app-role.sql`), the owner's password never reaches the app; nightly backups encrypted to age keys kept off the server, to an S3 bucket the server can only add to (`deploy/backup.sh`, `restore.sh`; [deploying.md](deploying.md#backups)). Done once production runs them. Backups cover the database and the figure and deck-upload volumes (`MEDIA_ROOT`, `INGEST_DATA_DIR`: the app writes uploaded decks there), stored off the server ([architecture.md](architecture.md#staging-and-production-planned)) |
| 14 | Account existence can be learned: owners' grant form and the teacher's area (username/e-mail), and changing one's e-mail to an address in use; and, by timing, the forgotten-password request (the e-mail is sent in the request) | Low | Owners are trusted; the e-mail change needs the password and is throttled; the forgotten-password request is at the login's throttle (10 a minute per IP), and could send its e-mail outside the request. Revisit with sign-up (answer the same way whether or not the address exists, and confirm by e-mail) |
| 15 | Testing grants open private content to their account | Low | Done for production: they can't be given there and open nothing (`TESTING_GRANTS`). They remain in development and staging, where only test data should live |
| 16 | Personal data rights (LGPD): download my data, delete my account; a privacy notice saying what is collected and why | Medium | Before the app is public |
| 17 | CPF and billing address at checkout: validate the CPF check digits, store only what the payment provider and invoices need | Medium | With payments (#7) |
| 18 | Verify a changed e-mail before it replaces the old one (link sent to the new address, notice to the old) | Medium | With sign-up (#8); set-password links already go to the account's current address |
