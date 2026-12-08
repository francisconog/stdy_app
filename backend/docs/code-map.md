# Code map

What every Python file in `backend/` contains and does. Two independent parts:

- **The Django app** (`config/`, `accounts/`, `audit/`, `brands/`, `content/`, `study/`, `teaching/`): database, admin and the JSON API.
- **The ingest pipeline** (`ingest/`): turns exam PDFs into structured, labeled questions as JSON files.
  It doesn't use Django; the app only reads its outputs (`manage.py import_ingest`) and a few constants.

```
PDFs ──python -m ingest──> data/<exam>/{exams,labels,media}/ ──manage.py import_ingest──> Postgres ──> /api, /admin
                                                                                                        │
                                                         frontend/ (React SPA, typed from /api/openapi.json)
```

Tables and their columns are described in [data-layer.md](data-layer.md).

## Django project: `config/`

| file | contents |
|---|---|
| `settings.py` | All settings, read from the environment / repo-root `.env` (django-environ; `DJANGO_ENV_FILE` for another file). `APP_ENV` (development / staging / production, unset: production) sets the defaults and refuses unsafe combinations ([environments.md](environments.md)): `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS` (+ `DEV_LAN_IP`; development also lets `*.localhost` through, for brand hosts), `HTTPS` (secure cookies, SSL redirect except `/api/health`, proxy header, HSTS: `DJANGO_HSTS_SECONDS`, 30 days in production, 0 elsewhere), `TESTING_GRANTS`, `DATABASE_URL` (Postgres; SQLite when unset; connections kept open between requests: `CONN_MAX_AGE`, `DJANGO_CONN_MAX_AGE`), `AUTH_USER_MODEL = accounts.User`, session/CSRF cookie flags for the same-domain SPA, `MEDIA_ROOT` (figure files), `INGEST_DATA_DIR` (where `import_ingest` reads from), `MAILERS` (console in development, SMTP elsewhere), `DEFAULT_FROM_EMAIL` (`DJANGO_EMAIL_FROM`), `ADMINS` (`DJANGO_ALERT_EMAILS`: who gets alerts; empty: the log only), `LOGGING` (stdout; the `django` logger's errors through `audit/errors.py`); `TEACHING_MIN_STUDENTS` (5 in production, 1 elsewhere; `teaching/stats.py`); security-related: `LOGIN_THROTTLE_RATE`, `NINJA_NUM_PROXIES` (`DJANGO_NUM_PROXIES`: the login throttle's client address), `MEDIA_ACCEL_REDIRECT` (see [security.md](security.md)); languages: `LocaleMiddleware` (the request's Accept-Language, sent by the app), `LANGUAGES` (en, pt-br), `LOCALE_PATHS` (`locale/`) |
| `urls.py` | Routes: `/admin/` (Django admin), `/api/` (the Ninja API), `/media/…` (figures, behind the access check of `content/views.py`) |
| `api.py` | The `NinjaAPI` instance mounted at `/api`: requires a session on every endpoint by default (`auth=django_auth`, which also enforces CSRF on POST/PUT/DELETE), mounts the app routers (`brands/api.py`'s endpoints are public), and has `GET /api/health` (no login; returns `environment`, from `APP_ENV`). OpenAPI schema at `/api/openapi.json`, interactive docs at `/api/docs`, both for admins only (they list every endpoint) |
| `errors.py` | Every API error as `{"detail": "<one sentence>"}` in the request's language: 422 validation errors become "<field label>: <problem>" (our validators' own sentences unlabeled), 429 gets a translated message and a security event (one a minute per address and path; a refused login sends an alert) |
| `wsgi.py`, `asgi.py` | Server entry points (Django defaults) |
| `__init__.py` | Package marker |

## Users: `accounts/`

| file | contents |
|---|---|
| `models.py` | `User(AbstractUser)` with `role` (`Role`: admin / owner / student; `save()` derives `is_staff` / `is_superuser` from it; `is_owner`, `display_name`), e-mail unique ignoring case. All per-user data points here. Personal data: `Profile` (name, birth date, phone, address, goals, daily goal, time zone), `Education`, `TargetExam`; `BR_STATES` |
| `api.py` | Auth router (`/api/auth`): `GET csrf` (sets the `csrftoken` cookie), `POST login` (checks CSRF explicitly, since there's no session yet; 400 on bad credentials; `LoginThrottle`: 10 per minute per IP), `POST logout`, `GET me` (with the role and display name) |
| `me.py` | The user's own account (`/api/me`): `GET`/`PUT profile` (validates and normalizes: phone and CEP to digits, UF, plausible birth date), `PUT education` and `PUT target-exams` (replace the list; target exams link to an exam the user can see by title or slug), `PUT time-zone` (from the browser), `POST email` and `POST password` (need the current password; `PasswordCheckThrottle`: per user, at the login rate; password validators; the session stays). Only `request.user`'s rows, no ids |
| `admin.py` | `UserAdmin` (admins only): role and active are the controls; staff/superuser shown read-only; profile, education and target exams inline |
| `apps.py` | App config |
| `migrations/0001_initial.py` | Creates `accounts_user` and its group/permission link tables |
| `migrations/0002_role.py` | Adds `role`, derived from the existing staff/superuser flags |
| `migrations/0003_profile.py` | `accounts_profile`, `accounts_education`, `accounts_targetexam`, the unique e-mail constraint |

## Security events: `audit/`

What happened, who did it and from where, kept six months; alerts by e-mail (security #10). Read-only in the admin, for
admins.

| file | contents |
|---|---|
| `models.py` | `Event` (`at`, `kind`, `user_id`, `username`, `ip`, `detail`) and its kinds (`Kind`); `RETENTION_DAYS` (183) |
| `events.py` | `record(kind, request, **detail)`: a row and a log line (`stdy.audit`); `client_ip(request)`: the client's address by the login throttle's rule (`NINJA_NUM_PROXIES`), None when it isn't one |
| `signals.py` | Logins and logouts (the app's and the admin's), failed logins (then `check_login_failures`), role changes however they're made; a new admin sends an alert |
| `alerts.py` | `alert(key, subject, body, every=1 hour)`: `mail_admins` at most once per `every` per key (a new admin: every time; an `alert` event, plus this process's memory when the database is down), the log only without `ADMINS`; `check_login_failures`: 20 failures from one address or 10 on one username in 15 minutes |
| `errors.py` | `ErrorEmailHandler`, the `django` logger's handler for 500s and suspicious requests (settings.LOGGING): the method, path, account id and traceback through `alert`, in place of Django's error e-mails |
| `admin.py` | `EventAdmin`: admins only, nothing added, changed or deleted; filters by kind, `?ip=` and `?username=` (the alerts' links) |
| `apps.py` | App config; connects `signals.py` |
| `management/commands/prune_events.py` | Deletes events older than `RETENTION_DAYS`; run nightly by `deploy/backup.sh` as the database owner |
| `migrations/0001_initial.py` | Creates `audit_event` |
| `migrations/0002_brand_changed.py` | Adds the kind `brand_changed` |

## Brands: `brands/`

One platform, a look per teacher: the host name the app is opened on picks a brand (name, logo, palette) and which
decks the catalog lists. Not an access rule: grants and `visible_to` decide who sees a deck.

| file | contents |
|---|---|
| `models.py` | `Brand`: `host` (unique, lower case, no port), `name`, `logo` and `logo_dark` (its version for dark backgrounds, which needs the logo; PNG/JPEG/WebP up to 1 MB; no SVG), `icon` (square, at least `ICON_MIN_PX` = 192 px: the tab and the home screen), three colors (`accent`: light theme, `accent_dark`: dark theme, `topbar`), `owners` (teachers; a deck takes its owner's brand when they have exactly one: `only_one_of()`). `clean()` refuses a palette whose text would be hard to read (`colors.problems`); `palette()` is the CSS the frontend sets |
| `colors.py` | WCAG contrast and sRGB mixing: `palette()` derives every `--brand-*` property (hover, text on accent, labels, top bar text and highlight) from the three colors; `problems()` says which field breaks readability (links on the light and dark surfaces, menu text, labels in both themes) |
| `icons.py` | `letter_icon()`: a brand's icon when none is uploaded, its initial (`initial()`) drawn bold on its top bar's color, 512 px, full-bleed (so phones may crop it), cached |
| `hosts.py` | `current(request)`: the request's brand from its host (port dropped), looked up once per request; `brand_id(request)` for `Question.objects.in_brand`. A host that is no brand's is the platform's |
| `api.py` | `GET /api/brand` (no login: name, logo URLs, icon URL, palette; the platform's name and an empty palette on its own host), `GET /api/brand/logo` and `GET /api/brand/logo-dark` (no login; the file, cached, sandboxed; X-Accel-Redirect in production: `image_response`, also used by the teacher's area), `GET /api/brand/icon` (no login: the icon uploaded, or the drawn initial: `icon_response`; the platform's own on its host) and `GET /api/brand/manifest` (no login: the web app manifest, so "Add to Home Screen" installs the brand's app with its name, icon and top bar color, standalone) |
| `signals.py` | A teacher added to a brand brings their decks without a brand along (when it's their only brand) |
| `apps.py` | App config; connects `signals.py` |
| `admin.py` | `BrandAdmin`, for admins only (the host and the teachers are set here; owners edit the rest in the teacher's area) |
| `migrations/0001_initial.py` | Creates `brands_brand` and its owners table |
| `migrations/0002_brand_logo_dark.py` | Adds `logo_dark` |
| `migrations/0003_brand_icon.py` | Adds `icon` |

## Content: `content/`

| file | contents |
|---|---|
| `models.py` | The content schema. `License` (choices + the rules: `shareable()`, `for_paid_decks()`, `from_rights()` mapping ingest rights to a license, failing closed to `private`). Taxonomy: `TaxonomyNode` (abstract: id, names per language, position, `name(lang)`), `Field`, `Course`, `Subject` (`syllabus` per exam, `requires` graph). Exams: `ExamBoard`, `ItemType` (question / flashcard), `Exam`, `DeckStatus` (draft / published / archived; `visible()`; `open_to_students()`: also a draft once published), `ExamEdition` (owner, `brand` (filled from the owner's brand when a deck is created), status, license, rights, `published_at`: first published, `in_revision`: back to draft after that, `effective_board`), `AccessGrant` (`active()`; to one deck, flashcards only, or to a teacher's catalog (`teacher`) at a `level`: 1 flashcards, 2 adds materials, 3 adds schedules; a check constraint keeps exactly one, and testing grants per deck; source manual / testing: testing grants only from admins, never in production), `DeckVersion` (one upload of a deck's `.apkg`: a pending preview, or applied and numbered, with its package and what it changed). `Question` with `QuestionQuerySet` (`with_effective_license()` annotating `resolved_license`, `shareable()`, `for_paid_decks()`, `visible_to(user)`: a deck's grant or its owner's catalog, an archived deck through a catalog only for those who answered one of its cards; and `in_brand(brand_id)`: a brand host's catalog, not an access rule) and the `effective_license` property; `can_edit_explanation()` / `can_edit_content()` (the deck's owner or an admin); `Question.removed` (dropped by a deck's latest version: seen by nobody, history kept), `Question.answer_changed_at` (a new version changed its answer). `Figure` (stored file + `ref`, its path in the markdown, `digest` of its content; `url` carries `?v=<digest>` so browsers fetch a re-imported picture again) with `figure_path()` (storage layout `questions/<exam>/<edition>/<file>`). `Label` (subject, secondary subjects, confidence, `source` ingest/app, `is_stale`) |
| `api.py` | Content router. `GET /api/taxonomy` (tree with visible question counts per subject; `?type=` counts one kind only, `?exam=` / `?edition=` one exam or deck only), `GET /api/exams` (exams/editions with visible questions, with their `item_type`), `GET /api/questions` (paginated, 20 per page; filters via `content/queries.py`; each item carries the user's seen/correct state), `GET /api/questions/{uid}` (statement, alternatives, figures linked to `/media`, subject, the user's record, `has_explanation` / `has_my_explanation`, previous/next in the edition), `GET /api/questions/{uid}/explanation` (default + own, loaded only on demand; figure links in the default resolved like the stem's), `PUT /api/questions/{uid}/explanation` (default; 403 unless `Question.can_edit_explanation`), `GET` / `PUT /api/questions/{uid}/content` (the deck's owner or an admin, `Question.can_edit_content`; 403 otherwise: the question as stored, answer key included, figure paths unresolved with a ref → URL list; saving checks letters/labels stay the same and the answer fits the kind, `answer_problem()`, and sets `locked`). Everything goes through `visible_to(user)`; the lists (taxonomy, exams, questions) keep to the host's brand (`in_brand`); outside the `content` endpoints the correct answer is never included |
| `decks.py` | `upload_anki_deck()`: an uploaded `.apkg` → extract, parse, import (the CLI's steps, no LLM), as a new draft deck of the uploader or a new version of one straight away (the admin), which replaces it (importer `replace`: edits made in the app overwritten, dropped cards `removed`). The teacher's area applies a new version in one click or previews it first: `preview_version()` (extract and parse on a copy, `compare()` card by card: unchanged, updated, answer changed, new, removed, and app edits it overwrites), `apply_version()` (cards whose answer changed: `answer_changed_at`, `restart_cards`) (refused if another version came in between), `cancel_version()`. Every package is kept (in anki_cards/packages/ under `INGEST_DATA_DIR`, `package_path()`), a `DeckVersion` per upload; `check_package()` (size, zip, zip bombs) |
| `views.py` | `media()`: figures served only to users who may see a question using them (404 otherwise); X-Accel-Redirect in production |
| `templates/admin/content/examedition/` | The "Upload an Anki deck" button and form |
| `queries.py` | `filter_questions()`: the question filters (type, board (the edition's, else the exam's), exam, edition, field/course/subject, status unseen/seen (by `times_seen`, not record existence)/wrong/flagged/repeat, text), shared by the browse list and study sessions so both select the same questions |
| `admin.py` | Admin screens. Admins see everything; content owners only the `OwnerScoped` screens, limited to their decks: Decks (`ExamEditionAdmin`: rename, publish/archive, "Upload an Anki deck", its versions read-only), their cards (`QuestionAdmin`, read-only), access (`AccessGrantAdmin`: their catalog's grants and their decks'; add only: no deck chosen gives their catalog at a level, a deck is flashcards only; searched by username; revoking is for admins, who also search by e-mail; `revoked_by` is filled however it's revoked). Taxonomy lists with en/pt names; questions with label and figure inlines (editing question content sets `locked`; edited labels become `source=app`) |
| `management/commands/import_ingest.py` | `python manage.py import_ingest [--exam] [--edition] [--owner] [--dry-run] [--skip-taxonomy] [--data-dir]`. Loads `taxonomy.yaml` (validated with the ingest loader), then per exam/edition the exam JSON, figures and labels. Upserts by stable ids, deletes no editions or questions (missing ones are reported and kept, or `removed` when a deck's owner uploads a new version: `replace`; figures a question no longer references are removed), keeps app edits, sets an edition's license from its rights only when created, copies figures under fixed names (reusing identical files) and records their digest, fills the default explanation from a question's `explanation` unless one was saved in the app, reports what changed. `--dry-run` rolls everything back and writes no files. New editions get `--owner`, else the owner of the exam's other editions (exam questions only: never guessed for flashcard decks; a brand-new exam has none, so pass `--owner`), and their own board when the source names one (`board_for`) |
| `management/commands/grant_access.py` | `python manage.py grant_access --user X --catalog T [--level N]` (a teacher's catalog at a level) or `--user X [--exam] [--edition] [--testing]`: give access to many editions at once; `--testing` for test accounts (private content too; refused in production) |
| `apps.py` | App config |
| `migrations/0001_initial.py` | Creates the `content_*` tables and constraints |
| `migrations/0002`–`0011` | Default explanation, item type (filled from the sources), decks and access grants, exam boards and edition boards (filled from the sources), testing grants, figure digest, `published_at` (filled for published and archived decks) and `Question.removed`, `DeckVersion` (each existing deck's current state recorded as version 1, without its package), `Question.answer_changed_at` |
| `migrations/0012_examedition_brand.py` | `ExamEdition.brand` |
| `migrations/0013_examedition_verbose_name_deck.py` | `ExamEdition` is "Decks" in the admin |
| `migrations/0014_catalog_grants.py` | `AccessGrant.teacher` and `level`, `edition` optional, the constraints (one deck or one catalog; testing per deck), an index on (`user`, `teacher`) |

## Study: `study/`

Per-user study data with FSRS (library `fsrs`): per subject for exam questions, per card for flashcards. See [data-layer.md](data-layer.md#study-per-user).

| file | contents |
|---|---|
| `models.py` | `Mode` (practice / study / review / mock_exam). `FsrsProfile` (per-user FSRS settings; `scheduler()` builds a `Scheduler`: py-fsrs without fuzzing, with sub-day intervals rounded to the minute, at least 10 minutes (`MIN_INTERVAL`); learning steps for flashcards only; `FLASHCARD_DEFAULT_PARAMETERS`: FSRS defaults with Easy on a new card at 3 days). `StudySession`. `Attempt` (append-only answers; question PROTECT). `Attempt.counts_for_schedule`. `QuestionRecord` (per user × question counters, last seen, flag, `repeat_requested_at`, own `explanation`). `Card` (FSRS state per user × subject for exam questions, or × flashcard; `to_fsrs()` / `update_from()` convert to and from `fsrs.Card`). `ReviewLog` (append-only FSRS reviews) |
| `management/commands/reset_study_data.py` | `python manage.py reset_study_data --user X [--yes]`: erase a user's study history (answers, schedules, sessions, counters), keeping their own explanations |
| `services.py` | The only way to write study data; the rules are in its docstring. `grade()` (every question kind), `record_attempt()` (attempt + question record; as of a time given, for answers sent late), `record_once()` (once per `client_id`: a retry returns the first answer and rates it if it carries a rating), `counts_for_schedule()` (24 h rule for exam questions, except repeat-queue ones; flashcards always count), `restart_cards()` (flashcards whose answer a new deck version changed start over for every student, history kept), `rate_attempt()` / `rating_options()` / `preview()` (Again/Hard/Good/Easy for right or wrong answers, with the intervals they'd give; Again queues the question, the others unqueue it), `target_of()` (what an answer reviews: the flashcard or the question's subject), `review()` (one FSRS review, logged, row-locked), `set_repeat()` (repeat queue), `set_explanation()` (own explanation; empty removes it), `pick()` / `next_question()` (unseen first, then outside the 2-day hold-back), study sessions: `start_session()` (keeps the host's brand: `settings["brand"]`), `session_scope()`, `next_in_session()` (learning flashcards → repeat → due reviews with every 4th item new → new → least recent → learn ahead), `ahead_in_session()` (the next few, none twice), `skip()`, `summarize()`, `end_session()`; `decks()` (the flashcard decks the user can study, with what's waiting; on a brand's host, its decks); `mastery()` |
| `stats.py` | The home page's numbers (read-only): `home()` (today, activity per day in the user's time zone, `streaks()`, last 7 days vs. the 7 before with time capped at 5 min per answer, 7-day forecast, weak spots, flagged, next target exam) and `progress()` (per subject with exam questions, optionally one exam: questions, seen, answers, right, retrievability, next review); `user_tz()` |
| `api.py` | Study router: answering (`POST /api/questions/{uid}/attempts`, returns correctness, the correct answer, the rating options with their intervals, the card if already reviewed; an answer sent late from the device carries `client_id`, `answered_ms_ago` and its `rating`), rating (`POST /api/attempts/{id}/rating`), the repeat queue (`PUT /api/questions/{uid}/repeat`), the user's own explanation (`PUT /api/questions/{uid}/explanation/mine`, empty text removes it), study sessions (overview, start, detail, next, skip, end with summary), the decks (`GET /api/study/decks`), and the home page (`GET /api/study/home`, `GET /api/study/progress`) |
| `admin.py` | Read-mostly admin screens for profiles, sessions, attempts, records, cards and review logs |
| `apps.py` | App config |
| `migrations/0001_initial.py` | Creates the `study_*` tables, constraints and indexes |
| `migrations/0002`–`0005` | Repeat queue and schedule flag, own explanation, `Card` per subject or flashcard, then a data migration dropping flashcard reviews of subject cards (flashcards start fresh on their own cards) |

## Teaching: `teaching/`

The teacher's area ("Professor(a)" in the app). No tables of its own: it reads and writes `content` (decks, access grants) and reads `study` (answers).

| file | what |
|---|---|
| `api.py` | Router (`/api/teaching`): `GET decks` (the owner's flashcard decks; admins: all; 403 for students), `PATCH decks/{id}` (title, status), `POST decks` (a new deck: an `.apkg` through `content.decks.upload_anki_deck`, with the rights declaration), `GET`/`POST decks/{id}/versions` (the history; a new version, applied at once with `apply` or else a preview: `preview_version`), `POST decks/{id}/versions/{v}/apply`, `DELETE decks/{id}/versions/{v}` (a preview only), `GET decks/{id}/versions/{v}/package` (its `.apkg`), `GET`/`POST students` (who has the owner's catalog, one row per student at their highest level, admins: every teacher's; give the catalog by username or e-mail at a level, optional last day: owners only, a higher level is an upgrade given as a new grant; revoking stays with admins), `GET decks/{id}/stats`; the teacher's brand (`my_brands`: the brands listing them, admins every one): `GET brands`, `GET brands/{id}/logo`, `/logo-dark` and `/icon` (the brand's files, as the page shows them), `POST brands/palette` (what three colors give and what's unreadable, nothing saved: the page's preview), `POST brands/{id}` (multipart: name, the three colors, the logos and the icon or `remove_logo` / `remove_logo_dark` / `remove_icon`; checked as in the admin, every field's error at once; recorded as `brand_changed`). Another owner's deck or brand is a 404 |
| `stats.py` | `deck_stats()`: aggregates over the deck's students (`students_of`: active access to the deck or its owner's catalog, and at least one answer on it; owner excluded): active in 7 / 30 days, answers and right rate in 30 days, answers per day (30 days, the viewer's days), hardest cards (at least 3 graded answers), per subject. Empty below `TEACHING_MIN_STUDENTS` (setting: 5 in production, 1 elsewhere) |
| `apps.py` | App config |

## Ingest pipeline: `ingest/`

Run as `python -m ingest <command>`; full usage in [ingest/README.md](../ingest/README.md).

| file | contents |
|---|---|
| `__main__.py` | Entry point for `python -m ingest` |
| `cli.py` | The commands: `exams`, `validate-taxonomy`, `extract` (`--figures-only`: `ExamSource.replace_figures`), `parse`, `label`, `evaluate`, `review`, `set-label`, `export-batch`, `import-labels`; `--exam` / `--edition` (ranges, lists) / `--all` handling |
| `boards.py` | `BOARDS`: exam boards ("bancas": SBC, ETS, FGV, Cebraspe, ...) by slug, named by sources (`ExamSource.board`) and created by the importer |
| `paths.py` | Data layout (`Paths`: `data/<exam>/raw|exams|labels|media|...`, shared `data/taxonomy.yaml`), `exam.yaml` overrides, edition list parsing, JSON read/write |
| `model.py` | The exam JSON contract (documented in its docstring): question `KINDS`, key order (incl. the optional `explanation`), `question()` normalizer, `edition_year()` |
| `core/text.py` | Text repairs: LaTeX accent artifacts, ligatures, private-use bullets, Unicode super/subscripts, unreadable-text detection |
| `core/layout.py` | Row-based PDF reading (spans grouped by position, overlap dedupe), page furniture removal, question-header style detection, rendering to normalized markdown, inline-alternative splitting (ignores markers inside LaTeX), `normalize_transcription` (one `A) ...` line per choice in model transcriptions) |
| `core/markitdown.py` | MarkItDown backend for PDFs it reads well, plus super/subscript repair from the PDF spans |
| `core/figures.py` | Figures: base64 images, embedded raster images anchored in the text (after the nearest text lines above them, matched verbatim or, when the extractor cleaned the text up, by letters and digits only; never past the next question; `replace_pdf_figures` moves the links of existing markdown for `extract --figures-only`), crops from model-reported `[FIGURE: x0, y0, x1, y1]` boxes (optionally snapped to the page's embedded images); `pixmap()` renders every page and crop, drawing again the images MuPDF leaves blank (pictures under an empty clipping path) |
| `core/equations.py` | The `--fix-equations` vision pass: flags questions with broken math, rewrites only the math as LaTeX, rejects replies that drop headings/figures or change prose |
| `core/answer_keys.py` | Answer key PDFs → JSON: number/answer pairs read row by row, transposed grids, several keys per file, scanned pages via the vision model |
| `core/llm.py` | The single OpenRouter client (`chat`, `vision`), default extraction model, API key lookup; `LLMError` for no usable reply, with what the call cost (an empty reply is billed) |
| `core/clean.py` | Removes page furniture lines and section headings from markdown, detects repeated lines |
| `core/split.py` | Splits markdown into questions, finds lettered alternatives, normalizes text, copies figures to `media/` (a hand-fixed file of the same name in `fixed_figures/`, next to the markdown, wins) |
| `core/assemble.py` | Markdown + answer key → exam dict (`build_exam`): sections, answers, annulled, stats, groups, rights, warnings |
| `core/taxonomy.py` | Loads and validates `taxonomy.yaml` (unique ids, `requires` DAG, study order, names in every language); prompt listing; field resolution across languages |
| `core/label.py` | LLM labeling: prompt built from the exam's labeling context, reply validation and one retry, response cache, human labels protected, batch export/import for Claude Code sessions, `set-label` |
| `core/evaluate.py` | Compares labels with a gold set (field/course/subject agreement, targets) |
| `core/review.py` | Writes the review queue (`review/<edition>.md`) |
| `sources/base.py` | The `ExamSource` interface every exam family implements (`replace_figures` only where PDF figures are anchored in markdown), plus `LabelingContext`, `Rights` (copyright status) and `ExtractOptions` |
| `sources/__init__.py` | Registry of exam families (`SOURCES`, `get()`) |
| `sources/poscomp/config.py` | Everything POSCOMP-specific: header formats, page furniture, sections, legacy layout styles, transcription prompt, rights, labeling context |
| `sources/poscomp/__init__.py` | `PoscompSource`: picks the extractor per year, answer keys, parsing with `build_exam` |
| `sources/poscomp/modern.py` | 2016+ booklets: MarkItDown + optional equation pass, or the page transcriptions |
| `sources/poscomp/legacy.py` | 2002–2015 booklets: layout extraction, multi-booklet years, or the page transcriptions |
| `sources/poscomp/transcribe.py` | `extract --llm`: question pages transcribed with a vision model (prompt in `config.py`: LaTeX, Markdown tables, figure boxes), each reply checked against the page's text layer (same question numbers, most words in common both ways; retried once with the text layer as reference, else kept as `page_NN.rejected.md` and the booklet not assembled; a call with no reply, e.g. the output budget spent, is retried once, then the page is skipped and the run goes on), stored per page in `raw/<edition>/transcripts/<booklet>/page_NN.md`, assembled for free (headers and choices normalized; pictured choices put in their letters from the PDF's images and `a)` labels; figures cropped, snapped to embedded images, each once; embedded images without a box reported with the line to add) |
| `sources/gre_math/config.py` | GRE-specific: answer key rows with % correct, page selection, transcription prompt, shared-passage marker, rights, labeling context |
| `sources/gre_math/__init__.py` | `GreMathSource`: page-by-page vision transcription with stored transcripts, figure crops, shared passages (`group`), parsing |
| `sources/anki_cards/config.py` | Anki-specific: note field names (Matéria / Assertiva / Fundamentação), CERTO/ERRADO → A/B, sub-deck → taxonomy subject, rights, labeling context |
| `sources/anki_cards/apkg.py` | Reads `.apkg` packages (notes with fields by name, deck per note, media; legacy collection formats) and converts the fields' HTML to Markdown (lines, bold/italic, numbered and bulleted lists, links, `<sup>` ordinals and captions, images, tables: GFM with each cell's lines joined by U+2028, an empty header row when the table has none, 1-column boxes as quotes; colors, highlights and underlines as `<span class="c-…">`, `<mark class="hl-…">`, `<u>` from a fixed palette, `text_color()` / `highlight()`, `STYLE_TAGS`). `split_verdict` (in `__init__.py`) reads CERTO/ERRADO through those tags |
| `sources/anki_cards/__init__.py` | `AnkiCardsSource`: extract → `cards.json` + images + `deck_labels.json` (subjects from sub-decks, for `import-labels --as-human`); parse → single choice Certo/Errado questions with the justification as `explanation`. Card numbers follow their Anki note from version to version (`card_numbers()`, the `numbers` map in `cards.json`): a deleted card's number is never reused |

## API endpoints

| method | path | auth | what |
|---|---|---|---|
| GET | `/api/health` | none | liveness |
| GET | `/api/brand` | none | the host's brand: name, logo URL, palette (the platform's on its own host) |
| GET | `/api/brand/logo` | none | the host's brand logo (404 without one) |
| GET | `/api/brand/logo-dark` | none | its version for dark backgrounds (404 without one) |
| GET | `/api/brand/icon` | none | the host's icon: the one uploaded, or its initial drawn on its top bar's color |
| GET | `/api/brand/manifest` | none | the host's web app manifest: name, icon, colors, standalone |
| GET | `/api/auth/csrf` | none | sets the CSRF cookie |
| POST | `/api/auth/login` | none (CSRF checked) | session login |
| POST | `/api/auth/logout` | session | |
| GET | `/api/auth/me` | session | current user with role and display name (401 when logged out) |
| GET | `/api/me/profile` | session | the user's own profile, education and target exams |
| PUT | `/api/me/profile` | session | save personal information, address, goals, daily goal (the whole form) |
| PUT | `/api/me/education` | session | replace the education list |
| PUT | `/api/me/target-exams` | session | replace the target exams (linked to an app exam the user can see) |
| PUT | `/api/me/time-zone` | session | the browser's time zone (sent automatically) |
| POST | `/api/me/email` | session + password | change the e-mail (unique; throttled) |
| POST | `/api/me/password` | session + password | change the password (validators; throttled; stays logged in) |
| GET | `/api/taxonomy` | session | fields > courses > subjects, with question counts (`?type=question` for exam questions only; `?exam=&edition=` for one exam or deck) |
| GET | `/api/exams` | session | exams and editions (decks) the user can see, with their item type (question / flashcard); on a brand's host, its decks only (also `/api/taxonomy`, `/api/questions`, `/api/study/decks`, `/api/study/overview` and new sessions) |
| GET | `/api/questions` | session | paginated list with filters (`type`: question / flashcard, `board`, exam, edition, field, course, subject, status, q) |
| GET | `/api/questions/{uid}` | session | one question (no answer; `answer_changed_at` when a new deck version changed it) |
| POST | `/api/questions/{uid}/attempts` | session | answer it: graded and recorded; returns the rating options when it counts |
| POST | `/api/attempts/{id}/rating` | session | rate an answer (1 Again = repeat soon, 2 Hard, 3 Good, 4 Easy): reviews the flashcard's own card or the question's subject; for exam questions Again queues it, Hard/Good/Easy unqueue it |
| PUT | `/api/questions/{uid}/repeat` | session | put a question in / out of the repeat queue |
| GET | `/api/questions/{uid}/explanation` | session | the default explanation and the user's own (on demand) |
| PUT | `/api/questions/{uid}/explanation` | deck owner or admin | save the default explanation (403 otherwise) |
| PUT | `/api/questions/{uid}/explanation/mine` | session | save the user's own explanation; empty text removes it |
| GET / PUT | `/api/questions/{uid}/content` | deck owner or admin | the question as stored, answer key included; save an edit (sets `locked`) |
| GET | `/api/teaching/decks` | owner or admin | the decks they manage, with cards, students, status, whether students can see it |
| PATCH | `/api/teaching/decks/{id}` | the deck's owner or admin | title, status (draft / published / archived; back to draft after being published, its students keep it, marked as being revised: `in_revision`) |
| POST | `/api/teaching/decks` | owner or admin | upload an `.apkg` as a new deck, a draft (multipart: `file`, `rights`, optional `title`) |
| GET / POST | `/api/teaching/decks/{id}/versions` | the deck's owner or admin | the deck's versions, newest first; a new version (multipart: `file`, `rights`, `apply`): applied at once with `apply` (one click), else a preview of what it changes, card by card, nothing applied |
| POST | `/api/teaching/decks/{id}/versions/{version_id}/apply` | the deck's owner or admin | apply a preview: the deck becomes that version (422 if another version was applied since) |
| DELETE | `/api/teaching/decks/{id}/versions/{version_id}` | the deck's owner or admin | cancel a preview (an applied version stays: 422) |
| GET | `/api/teaching/decks/{id}/versions/{version_id}/package` | the deck's owner or admin | the version's `.apkg`, as uploaded |
| GET / POST | `/api/teaching/students` | owner (GET: admin too) | who has the catalog, at which level; give it (username or e-mail, level, optional last day) |
| GET | `/api/teaching/brands` | owner or admin | the brands they edit (owners: those listing them; admins: all): name, colors, logo URLs, palette |
| GET | `/api/teaching/brands/{id}/logo`, `/api/teaching/brands/{id}/logo-dark`, `/api/teaching/brands/{id}/icon` | the brand's owner or admin | its logos and the icon uploaded, for the brand page (404 without one) |
| POST | `/api/teaching/brands/palette` | owner or admin | the palette three colors give and which is unreadable; nothing saved |
| POST | `/api/teaching/brands/{id}` | the brand's owner or admin | save its name, colors and logos (multipart); 422 with each field's error |
| GET | `/api/teaching/decks/{id}/stats` | the deck's owner or admin | aggregate statistics, empty below the minimum number of students |
| GET | `/api/study/overview` | session | for given filters: questions, new, due subjects, due flashcards, repeat queue |
| GET | `/api/study/decks` | session | the flashcard decks the user can study: cards, new, due, learning, next review, in learning steps, learned, being revised (`in_revision`) |
| GET | `/api/study/home` | session | the home page: today, activity (calendar, streaks, last 7 days), 7-day forecast, decks, weak spots, flagged, next exam |
| GET | `/api/study/progress` | session | per subject with exam questions (`?exam=` for one exam): questions, seen, right, recall, next review |
| POST | `/api/study/sessions` | session | start a study session with filters |
| GET | `/api/study/sessions/{id}` | session | progress (answered, correct) |
| GET | `/api/study/sessions/{id}/next` | session | the next question and why (learning, repeat, due, new, review), with its answer key; `?ahead=N` (up to 5) adds the items after it |
| POST | `/api/study/sessions/{id}/skip` | session | leave a question out of the session |
| POST | `/api/study/sessions/{id}/end` | session | end it; returns the summary (per subject: right/answered, next review) |

## Frontend: `frontend/`

React + TypeScript + Vite, TanStack Query (server data), React Router, react-markdown + remark-math +
rehype-katex (question rendering). In development Vite proxies `/api` and `/media` to Django, so the app and
the API share one origin (session cookie + CSRF, as in production).

| file | contents |
|---|---|
| `openapi.json`, `src/api/schema.d.ts` | The API schema exported from Django and the TypeScript types generated from it (`npm run gen:api`). `tests/test_api.py` fails when `openapi.json` is out of date |
| `src/api/client.ts` | openapi-fetch client typed by `schema.d.ts`; middleware adding X-CSRFToken (fetching the cookie first if needed) and Accept-Language (the app's language); `unwrap()` turning error responses into `ApiError` (with each field's error when the response has `fields`) |
| `src/api/hooks.ts` | TanStack Query hooks and query keys: `useBrand` (the host's brand), `useEnvironment` (`APP_ENV`, from `/api/health`), `useMe`, `useLogin`, `useLogout`, `useTaxonomy`, `useDecks` (the flashcard decks to study), `useExams`, `useQuestions`, `useQuestion`, `useAnswer` (invalidates lists and the question after answering), `useRate` (both give up after 8 s: a lost connection), `useSetRepeat`, `useExplanation` (only fetched once enabled), `useSaveExplanation`, `useQuestionContent` / `useSaveQuestionContent` (a deck's owner or an admin editing a question), the teacher's area (`useTeachingDecks`, `useUpdateDeck`, `useUploadDeck` (a new deck: multipart), `useDeckVersions`, `useUploadVersion` (one click, or a preview), `useApplyVersion`, `useCancelVersion`, `versionPackageUrl`, `useTeachingStudents`, `useAddStudent` (the catalog at a level), `useDeckStats`, `useTeachingBrands`, `useCheckPalette` (the preview's palette), `useSaveBrand` (multipart; refreshes the app's own brand)), study sessions (`useOverview`, `useStartSession`, `useSession`, `useSessionNext` (sends the outbox first; items ahead when asked), `usePrefetchQuestions` (keeps the items ahead on the device), `useSkip`, `useEndSession`), `useOutboxSync` (sends the outbox: at login, back online, every 30 s), the account (`useProfile`, `useSaveProfile`, `useSaveEducation`, `useSaveTargetExams`, `useChangeEmail`, `useChangePassword`, `useSyncTimeZone`: saves the browser's time zone when it differs), the home page (`useHome`, `useProgress`); answering and rating refresh the home numbers |
| `index.html`, `public/boot.js` | The page shell, linking the host's icon (the tab, the iPhone's home screen) and manifest (`/api/brand/icon`, `/api/brand/manifest`) and the top bar's color for the phone's browser bar (`theme-color`); `boot.js` applies the saved theme and the host's last brand (its colors, `theme-color`) before the first paint (a file, not an inline script, so the content security policy needs no exception) |
| `src/main.tsx` | Query client (a 401 anywhere logs out), routes (`/login`; `/` = `HomePage`; `/account`; the two sections `/exams` and `/flashcards`; `/questions/:uid` for one question or card; `/study/:id`; `/teaching`, `/teaching/:deckId`, `/teaching/students`, `/teaching/brand`; old `/questions` links go to `/exams`; anything else: not found), providers |
| `src/components/Layout.tsx` | `RequireAuth` (redirects to /login and back), `EnvBadge` (marks development and staging, also in the tab's title; on the login page too) and the app shell (the brand's logo for dark backgrounds, or its name when it has no logo; Home and a nav link per section the user has content in, theme and EN/PT switches, the user's name linking to the account page, logout; syncs the time zone) |
| `src/components/QuestionList.tsx` | A page of questions or cards with their status, and the pager; used by both sections |
| `src/components/SubjectFilter.tsx` (+ `.test.ts`) | Field > course > subject selects with counts, used by both sections; offers only levels with items, skips a level with a single choice, fills in the levels above a subject given alone (links from Home) |
| `src/lib/brand.tsx` | The host's brand: `BrandSync` (sets its `--brand-*` properties on `<html>` and remembers them per host, so `public/boot.js` applies them before the first paint; points the icon links at its versioned icon and sets `theme-color`), `useBrandName` (top bar, tab title, login page), `BrandLogo` (the logo for a light or a dark background; without a version for dark backgrounds, the logo as a light silhouette), `previewStyle()` (a palette on the brand page's mock, in one theme; `brand.test.ts` keeps it in step with the tokens in `styles.css`) |
| `src/lib/sections.ts` | The two sections (Exams = questions, Flashcards = decks): which ones a user has (from `/api/exams`) |
| `src/lib/cep.ts` | CEP lookup with ViaCEP (browser → viacep.com.br, digits only, no cookies or referrer; the answer taken as plain strings), CEP and phone formats |
| `src/lib/stats.ts` (+ `.test.ts`, also covering `cep.ts`) | Home page helpers: the activity calendar's weeks and shade levels, `pct`, `delta`, `shortDate` |
| `src/components/QuestionSolver.tsx` | Answering, shared by browsing and study sessions (a flashcard's explanation, if it has one, opens by itself after answering, above the rating): alternatives (click or A–E, Enter), result, Repeat/Hard/Good/Easy with their intervals (under an hour as Anki shows learning steps: "<6 min") (keys 1–4; Enter = Good if right, Repeat if wrong), the 24 h note with a plain "Repeat soon" toggle when the answer can't be rated, continue. Without the connection (a session gives it the answer key): grades here, rates without intervals, and puts the answer with its rating in the outbox |
| `src/lib/outbox.ts` (+ `.test.ts`) | Answers waiting for the connection: localStorage, per user (`useMe` sets it), in order, retried until the server has them; a refusal drops one, a lost session keeps it. `newId()` (the answer's `client_id`), `isConnectionError()`, `useOutboxSize()` |
| `src/lib/time.ts` (+ `.test.ts`) | `interval()` ("<10 min", "5 h", "3 d", "2 mo") and `formatDue()` for review dates, in a given language; `useTimeFormat()` binds them to the current one |
| `src/components/QuestionEditor.tsx` (+ `.test.ts`) | `EditableQuestion`: the statement with an "Edit question" button for the deck's owner and admins (`can_edit`); the editor (statement, alternatives or items, correct answer per kind, annulled) with a live Markdown + KaTeX preview, figures resolved by `withFigures`. The solver stays mounted but hidden while editing (an answer given isn't lost) and its keys pause |
| `src/components/Explanation.tsx` | "Show explanation" (fetched only on click; `defaultOpen` for flashcards with an explanation after answering, in the solver; exam questions keep it below on the page): the user's own or the default (toggle between them), editors for both (own: anyone; default: the deck's owner or an admin, `can_edit_default`) with a live Markdown + KaTeX preview. The solver's keyboard shortcuts ignore it |
| `src/components/Markdown.tsx` (+ `.test.tsx`) | Question renderer: Markdown, GFM tables (line breaks inside cells, empty header rows hidden), KaTeX math, lazy images, colors and highlights from Anki (`rehypeInlineStyles`; the palette is in `styles.css`, both themes) |
| `src/lib/markdown.ts` (+ `.test.tsx`) | `prepareMarkdown`: keeps indented PDF lines (pseudocode) as lines instead of code blocks, escapes `R$` so it isn't read as math. `withCellBreaks` (U+2028 in a table cell → `<br>`, written by the Anki ingest) and `isBlank` (drops an all-empty table header). `rehypeInlineStyles`: the only raw HTML rendered, the Anki palette's exact `<span class="c-…">` / `<mark class="hl-…">` / `<u>` tags (`MarkdownStyles.test.tsx`); any other HTML stays text |
| `src/lib/theme.tsx` (+ `.test.ts`) | Light/dark/auto theme, remembered; the test keeps the two dark palettes in `styles.css` identical |
| `src/lib/lang.tsx` | The app's language (EN/PT): the browser's on the first visit, then the EN/PT switch (`LangToggle`, remembered in localStorage); `useT()` (the catalog), `useLocale()` / `useNumberFormat()` (Intl), `useName()` (taxonomy names), `<html lang>`, and `currentLang()` for the API client's Accept-Language |
| `src/i18n/en.ts`, `src/i18n/pt.ts` (+ `catalogs.test.ts`) | Every text of the app. `en.ts` sets the shape (`Messages`); `pt.ts` must match it (a missing or extra key is a TypeScript error); strings with numbers or names are functions (plurals inside). Question content and deck titles keep their own language |
| `src/lib/taxonomy.ts` | `useSubjectIndex`: subject id → names of subject, course, field |
| `src/pages/LoginPage.tsx` | Login form, headed by the brand's logo (for the theme's background), or its name when it has none |
| `src/pages/HomePage.tsx` | The landing page: Today (daily goal, next exam countdown, what's due, Study exams / Review flashcards, which opens the deck list to pick a deck), Activity (streak, last 7 days vs. the 7 before, half-year calendar with a table view), Next 7 days (stacked columns: subjects, flashcards), Progress: exams (field > course > subject: seen, right, recall; exam filter), Progress: flashcards (learned / learning / new per deck), Weak spots (and flagged questions) |
| `src/pages/AccountPage.tsx` | The account: login and security (e-mail, password; both need the current password), personal information and address (CEP fills the address), education, goals (target exams with dates, what for, daily goal) |
| `src/pages/ExamsPage.tsx` | The Exams section (exam questions only, `type=question`): filters (in the URL: board, exam, edition, field > course > subject with counts of the chosen exam, status, search), the study panel (what a session would draw from; **Start studying**), and the browse list (**Browse questions**) |
| `src/pages/FlashcardsPage.tsx` | The Flashcards section: the deck list (due / new / cards per deck, next review, a "being revised" tag (`InRevision`) when its teacher moved it back to draft; **Study all** of a deck, **Study all decks**) and one deck's cards (**Filter deck**: subject, status and search filters, in the URL; once narrowed, the panel counts the matching cards and **Study these cards** studies only those) |
| `src/pages/QuestionPage.tsx` | One question while browsing: navigation (all questions, previous/next), header (`QuestionHeader`, also used by sessions; tags: annulled, deck being revised, answer updated by a new version), statement and `QuestionSolver` inside `EditableQuestion`, `Explanation` |
| `src/pages/TeachingPage.tsx` | The teacher's area: `/teaching` (`TeachingPage`: the decks with status, counts and a warning when students can't see one; upload a new deck) and `/teaching/:deckId` (`TeachingDeckPage`: title and status, a link to browse and edit its cards, versions (a new version applied in one click, or checked first card by card, then applied or cancelled; the history with each version's changes and its `.apkg`), statistics: tiles, answers per day, hardest cards, per subject), and `/teaching/students` (`TeachingStudentsPage`: give a student the catalog at a level, optional last day; the students at their highest level; admins see every teacher's, and give access in the admin). Linked in the top bar for owners and admins |
| `src/pages/TeachingBrandPage.tsx` | `/teaching/brand` ("Your brand", linked from the teacher's area): a form per brand the teacher has (admins: every brand): name, the logo and its version for dark backgrounds, the icon (replace or remove), the three colors (a picker and the hex code), each with what it colors; a live preview in both themes, from the palette the server derives, and of the icon in a browser tab and on a home screen (without one, the initial the server draws) (an unreadable color says why, and saving waits until it's fixed). The host and the brand's teachers stay in the admin |
| `src/pages/StudyPage.tsx` | A study session (`/study/:id`): progress (and how many answers wait for the connection), Skip, End session, the served question with why it was picked (and its `Explanation`), and the summary. Asks for 3 items ahead when fewer than 2 are left, and serves them when the next can't be fetched |
| `src/styles.css` | Styles: palette (#f1f1f1, tan #c4a77d, burgundy #8c1b28, wine #4c1c24, charcoal #2e2e2e) as CSS variables, light and complementary dark theme; chart colors (`--series-*` for the two series, `--ord-*` for new < learning < learned), checked for color-blind separation and contrast in both themes. A brand recolors the accent, labels and top bar through `--brand-*` properties (fallback: the values here) |
| `vite.config.ts`, `tsconfig.json`, `package.json` | Build config (`VITE_USE_POLLING`: watch by polling, set in Docker because a Windows drive sends no file events); scripts `dev`, `build`, `test`, `typecheck`, `gen:api` |

## Deploying: `../deploy/`

Staging and production on the server ([deploying.md](deploying.md)): Caddy at the edge, then one stack per
environment (nginx, gunicorn, Postgres, volumes).

| file | contents |
|---|---|
| `edge/compose.yml`, `edge/Caddyfile`, `edge/env.example` | Caddy on 80/443 for the whole server: TLS for every host (certificates on its own), each host routed to its stack's nginx over the `edge` network |
| `compose.yml` | One stack: `db`, `app` (gunicorn), `web` (nginx); nothing published on the host; each container's log kept to 5 × 10 MB. Sets `DJANGO_MEDIA_ACCEL_REDIRECT`, the media and data volumes. The app connects as its own user; `manage` (migrations) and `backup` get the owner's password, run once each (profile `tools`) |
| `Dockerfile`, `Dockerfile.dockerignore` | The `app` image (the requirements, gunicorn, `collectstatic` at build, an unprivileged user), the `web` image (nginx with the built SPA and the static files) and the `backup` image (pg_dump, age, the AWS CLI). The ignore file is an allowlist: never `backend/data/` or `.env` files |
| `nginx/default.conf.template`, `proxy.inc.template`, `security-headers.inc.template` | The stack's nginx: SPA (assets cached, `index.html` not), `/static/`, `/protected-media/` (internal, after Django's check), upload limits (2 MB; about 201 MB on deck uploads and the admin), the content security policy, HSTS; proxy headers for two proxies |
| `gunicorn.conf.py` | Sync workers (`GUNICORN_WORKERS`), 120 s timeout (decks are parsed inside the request), worker recycling, no control socket |
| `healthcheck.py` | The app container's health check: `/api/health`, addressed to the first allowed host |
| `db/app-role.sql` | The app's database user: created if missing, rows only (no DDL, no files or programs), default privileges for the owner's future tables, and only add and read on `audit_event`; run by `lib.sh` after every deploy's migrations and every restore |
| `deploy.sh` | `deploy.sh <staging or production> <tag>`: refuses local changes, checks out the tag, build, database dump, stop, migrate as the owner, the app's database user, start, wait until healthy |
| `watch.sh` | `watch.sh <stack>` (every 5 minutes by cron, production): the site through Caddy over HTTPS (certificate checked), the db, app and web containers, the disk below `WATCH_DISK_PERCENT`; pings `WATCH_PING_URL` (healthchecks.io), `<url>/fail` with what's wrong |
| `backup.sh`, `backup/run.sh` | `backup.sh <stack>` (nightly by cron, production), then `prune_events` as the owner: the `backup` container dumps the database and tars both volumes, encrypts them with age to `BACKUP_AGE_RECIPIENTS` and streams them to S3 (`daily/` or, on the 1st, `monthly/`); pings `BACKUP_PING_URL` (healthchecks.io) at start, end and failure |
| `backup/iam-policy.json`, `backup/lifecycle.json` | The server's S3 key: add files only; the bucket keeps dailies 30 days and monthlies a year |
| `restore.sh` | `restore.sh <stack> <db.dump or .sql.gz> [files.tar]`: after a confirmation, recreates the database, the app's rights and, with the archive, both volumes |
| `lib.sh` | Sourced by `deploy.sh`, `backup.sh`, `restore.sh` and `watch.sh`: the two env files, `compose`, `step`, `db_roles` |
| `stack.env.example`, `owner.env.example` | A stack's variables on the server: `.env.<stack>` (what the app sees) and `.env.<stack>.owner` (the owner's password, the backup's keys, `watch.sh`'s ping URL and disk limit) |
| `../.gitattributes` | Shell and SQL scripts keep LF line endings on Windows checkouts |

## Other files

| file | contents |
|---|---|
| `manage.py` | Django's command-line entry point |
| `locale/pt_BR/LC_MESSAGES/django.po`, `.mo` | The server's messages in Portuguese (errors of the API). Both are in git; after changing a message: `makemessages`, translate, `compilemessages` (see [README](../README.md#translations)). Django's own messages (password rules, the admin) come translated with Django |
| `Dockerfile` | The backend's development image (Python 3.13, gettext for the translations, the requirements); staging and production use `../deploy/Dockerfile` |
| `scripts/pdf_to_md.py` | Ad-hoc conversion of any PDF to markdown with MarkItDown (not part of the pipeline) |
| `../.github/workflows/ci.yml` | CI on GitHub Actions, every push and pull request: backend tests against Postgres 17 (`APP_ENV=development`, no `.env`), the frontend's typecheck, tests and build, and a separate audit job (`pip-audit`, `npm audit --audit-level=high`) |
| `tests/test_api.py` | API: login with CSRF, sessions required, licensing in lists/details (admin vs. student with/without access), filters and pagination, taxonomy counts per exam / deck, answer hidden in details, figure links, answering and rating, the repeat queue, study sessions, studying through a lost connection (items ahead with their keys, an answer sent late counted once), explanations (owner-only default, private override, re-import keeps them, writing one isn't "seen"), CSRF on answering, rating outside a test transaction (real autocommit), frontend schema up to date |
| `tests/test_app.py` | Django side: custom user, `import_ingest` (counts, idempotence, app edits kept, figure files reused, a changed figure gets a new URL, dry run), licensing rules, API health/auth/schema |
| `tests/test_ingest.py` | POSCOMP 2026 parsing, labeling validation, labeler retry/cache, an empty LLM reply raised with its cost, rights |
| `tests/test_poscomp_transcribe.py` | POSCOMP `extract --llm` with a stub model: extract → parse, free re-assembly with hand fixes, invented pages retried or rejected, pages with no reply retried then skipped, pictured choices (2013 Q7), pictures boxed twice or missed (2013 p17), pictures MuPDF leaves blank (2013 p4, 2014 p10), `fixed_figures/`, only the parsed 2017 booklet, header normalization, figure boxes snapped to images |
| `tests/test_extract_legacy.py` | POSCOMP 2002–2015 layout extraction; figure anchors (cleaned-up text, 2013 Q10's graph), `--figures-only` keeping the text; a damaged question header pointed out by `parse` |
| `tests/test_gre_math.py` | GRE answer keys, page selection, transcription assembly, figure crops, shared passages |
| `tests/test_access.py` | Roles and access (see [security.md](security.md)): role → flags, who sees what (grants, catalog grants (decks published later, archived only for who studied them), drafts, archived, expired/revoked, private, deactivated), the grant constraints, `grant_access --catalog`, API and media IDOR, owners in the admin (only their decks; give access, their catalog at a level or one deck, but not revoke; grants searched by username only; no users), revoking in a grant's edit form, deck uploads (draft, new version, another owner's deck, bad files, zip bomb), login throttle, API docs for admins |
| `tests/test_audit.py` | Security events and alerts: logins and failures with the client's address through two proxies, a garbage `X-Forwarded-For`, failed-login and refused-login alerts once each, account changes without the values, a new admin alerting every time, access and uploads (teacher's area, admin, `grant_access`), events read-only and admins-only, a server error e-mailed once without the session or headers, pruning after six months |
| `tests/test_me.py` | The account endpoints: login required, normalization and validation, lists replaced, target exams linked only to visible exams, time zone, e-mail (password, unique ignoring case, database constraint), password (validators, stays logged in), throttle, each user sees only their own |
| `tests/test_i18n.py` | Messages follow Accept-Language (login, our validators, pydantic's errors as one sentence, Django's password rules); every `.po` entry translated and the `.mo` compiled from it |
| `tests/test_stats.py` | Home page: streaks, days in the user's time zone (an answer at 22:00 in Fortaleza counts that day), time cap, forecast, next exam, weak spots, progress per subject and per exam, endpoints |
| `tests/test_teaching.py` | The teacher's area: only one's own decks (another owner's is a 404), renaming and status, giving the catalog (unknown account, oneself, past end date, the same level twice, an upgrade, another teacher's list, admins and students; a deck's students are those who answered it), uploads through the API (rights required, translated errors), statistics hidden below the minimum and aggregate only; students never cut off (back to draft, archived, a demoted or deactivated teacher, deleting refused) and a new version replacing the deck (numbers kept, dropped cards hidden with their history, edits overwritten, a card whose answer changed restarted for its student); a new version previewed before it applies (counts and cards per kind of change, nothing changed yet, another owner's 404, cancel, a second preview replacing the first, the history, the download, a stale preview refused, one click) |
| `tests/test_environments.py` | `APP_ENV`: the settings each environment gets (loaded in a fresh interpreter without `.env`), unsafe production settings refused at startup, no testing access in production |
| `tests/test_anki_colors.py` | Anki colors: the palette mapping (`text_color`, `highlight`), HTML → tags (colors outside emphasis, across lines, empty and neighbouring ones), table cells, plain text and excerpts without them, a colored CERTO/ERRADO verdict |
| `tests/test_brands.py` | Brands: palettes refused when hard to read, derived text colors, `/api/brand` and both logos by host (public), only images as logos, the dark-background logo only with the logo, decks taking their owner's brand, the catalog and sessions keeping to the host's brand, a brand never granting or hiding access, the stylesheet reading every `--brand-*` property; owners editing their brand in the teacher's area (students refused, another's brand a 404, the preview's check, a logo saved and recorded, every field's error at once, admins too, the teachers kept); every host's icon (drawn in its top bar's color, or uploaded: square, at least 192 px) and manifest |
| `tests/test_query_counts.py` | Query budgets for the study loop: `next` (alone, and with 3 items ahead), the question, the answer and the rating each stay within a number of queries, and `next` doesn't grow during a session |
| `tests/conftest.py` | Clears the cache before each test (login throttle counts) |
| `tests/local_data.py` | Tests that read `backend/data/` (not in git): `needs_data` marks a test, `require_data` skips from a fixture or a helper, naming the missing path. They run where the data is and are skipped in CI |
| `tests/test_anki_cards.py` | Anki decks on a synthetic `.apkg`: package reading, HTML → Markdown (tables, sup, links, lists, escapes), media names, verdicts, extract/parse, deck labels imported as human, `import_ingest` explanation (figure links, app edits kept); the real decks (Criminologia, Legislação Penal Extravagante) when present |
| `tests/test_study.py` | Study layer: grading, the rating flow (waits for a rating, right or wrong; previews = applied intervals; rate once), the 24 h rule, history changing intervals, lapses, the repeat queue (Repeat queues, counts within 24 h, Hard/Good/Easy unqueue), distinct sub-day intervals after many same-day reviews, flashcards (own card, learning steps, no 24 h rule, no queue; session steps and learn-ahead; every 4th item new; separate from the subject's card), due subjects, question picking (unseen, cool-down, licensing), sessions (order, skip, summary, items ahead), answers sent late (once per id, as of when given, an older one after a newer), mastery, protected history |
| `tests/test_taxonomy.py` | Shared taxonomy: counts, POSCOMP v1 compatibility, names in both languages, GRE outline coverage, Anki sub-decks |
| `pytest.ini` | Points pytest at `config.settings` (pytest-django) and `tests/` |
