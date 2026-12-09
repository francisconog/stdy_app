# Adding or changing a page

Runbook for adding a page to the app, or changing an existing one substantially (new data on it, a new section, a
new action), written for an agent or developer who starts without context. Follow the steps in order; stop and
ask the user at every **Ask** below. A small fix (a label, a style, a bug in one component) needs only the
steps it touches.

Read first: [code-map.md](code-map.md) (the frontend table and the API endpoints), [data-layer.md](data-layer.md)
(roles and access, licensing and visibility) and [security.md](security.md) (IDOR and authorization in the API).

**The reference implementation** is the teacher's area. It has most of the patterns a page needs: a role-gated
nav link, a list page and a detail page, queries and mutations, uploads, aggregate statistics, both languages and
tests for every role:

- `frontend/src/pages/TeachingPage.tsx`;
- `backend/teaching/api.py`;
- `backend/tests/test_teaching.py`.

## Decide first

**Ask** the user whatever the request leaves open:

- **Who sees the page**: students, owners, admins (see the roles table in data-layer.md). Where is it linked: the
  top bar, Home, another page?
- **What data it shows or changes**, and whose: the user's own rows, a deck's owner's, an admin's view of
  everyone's.
- **The wording in Portuguese**, if the page is for Amanda's students and the request gives it in English only.

Prefer behavior that follows from the data over a setting or a mode the user has to pick. For example, the
solver opens a flashcard's explanation by itself, and exam questions keep theirs below. Reuse an endpoint the
app already has before adding one.

## What "done" means

- The page works for each role that should see it. Every other role gets a 404 (someone else's object) or a 403
  (a role without the area), from the API, not just a hidden link.
- Every text is in English and Portuguese, the page reads well in both themes and at phone width, and its
  keyboard use doesn't clash with the solver's shortcuts.
- Backend and frontend tests pass, the type check passes, and `frontend/openapi.json` matches the API.
- You looked at it in the browser as a test user, and deleted that user afterwards.
- The docs say what changed (step 9).

## 1. Backend: the endpoint

Skip if the page only uses endpoints that exist.

- **Where.** Put the endpoint in the router of the app that owns the data (`<app>/api.py`, mounted in
  `config/api.py`). It needs a session by default: never add `auth=None` to anything that returns user or
  content data.
- **Reach rows through their gate, never fetch then check:**
  - `Question.objects.visible_to(user)` for questions;
  - `my_decks(user)` (teaching) for a teacher's decks;
  - `request.user` for the user's own data (`accounts/me.py`).

  An id the user may not see answers 404 (`get_object_or_404` on the filtered queryset), so ids can't be probed.
  A role without the area answers 403 with an `Error`.
- **Unique schema names across the whole API.** Ninja merges same-named schemas silently: a `DeckOut` in two
  routers once collided. Prefix them with the area (`TeachingDeckOut`).
- **Only what the page shows.** No settings, secrets, internal paths or other users' personal data in a
  response. Behavior that depends on the environment reads a setting named after the behavior
  ([environments.md](environments.md#code-that-depends-on-the-environment)).
- **The ORM only, no raw SQL.** `select_related` / `prefetch_related` for what the response reads. A request on
  the study path gets a query budget in `tests/test_query_counts.py`.
- **Errors are one sentence wrapped in `_()`.** Add their Portuguese to `locale/` (the `makemessages` /
  `compilemessages` commands are in [backend/README.md](../README.md)).

## 2. The API types

After any change to an endpoint or schema:

```bash
docker compose exec backend python manage.py export_openapi_schema --api config.api.api --indent 2 --output ../frontend/openapi.json
docker compose exec frontend npx openapi-typescript openapi.json -o src/api/schema.d.ts
```

Both files are committed. `test_frontend_schema_is_up_to_date` fails if `openapi.json` is stale.

## 3. Hooks

In `frontend/src/api/hooks.ts`:

- one hook per endpoint;
- its query key in `keys`;
- each mutation invalidates every query that shows the data it changes. For example, answering refreshes the
  lists, the question, the overview, Home and progress.

Pages call hooks, never `api` directly.

## 4. The page

- **The page file.** Use `src/pages/<Name>Page.tsx`, or extend the page it belongs to. Its route goes in
  `src/main.tsx` under `Layout`.
- **The link.** Gate the nav link in `src/components/Layout.tsx` by `me?.role`, as the teacher's area is. Give it a
  Lucide icon beside its text (`<Icon icon={...} />`, `src/components/Icon.tsx`), as the other links have.
  Hiding a link is a convenience only; the API decides who sees what.
- **The URL.** State worth linking to or going back to (filters, a tab, a page number) lives in the URL, as on
  the Exams and Flashcards pages.
- **Loading, errors and empty lists** each get a message, from `common` where one fits.
- **Content goes through `<Markdown>`.** Questions, explanations and anything a user typed are rendered with it,
  never with `dangerouslySetInnerHTML`.
- **Keyboard.** `QuestionSolver` listens to keys on the whole window: A–E, 1–4 and Enter. It ignores inputs,
  textareas, anything inside `.explanation`, and pauses while `.question-editor` is open. A page that shows the
  solver next to its own buttons or editors needs the same treatment; a page with its own shortcuts must not
  reuse those keys.

## 5. Text

- **Both catalogs.** Every string goes in `src/i18n/en.ts` and `src/i18n/pt.ts`, in the same place.
  `catalogs.test.ts` checks that the keys match and that no string is empty.
- **Functions for numbers and names.** A string with numbers or names is a function, with plurals inside.
- **Return types.** A function in `en.ts` that returns a fixed string needs a `: string` return type, or `pt.ts`
  fails to compile against the literal type.
- **Formats.** Dates, numbers and intervals use `useLocale()`, `useNumberFormat()` and `useTimeFormat()`, not
  hand-written formats.

## 6. Styles

- **Colors.** Use the tokens in `src/styles.css` (`var(--…)`), never literal colors. A new token goes in all
  three theme blocks: `:root`, `:root[data-theme="dark"]` and the `prefers-color-scheme` block.
  `theme.test.ts` keeps the two dark blocks identical.
- **Phone width.** The page must work at phone width (the 640px breakpoint): no sideways scrolling, and tables
  and grids wrap or scroll inside their own box.
- **Charts** look like the ones on Home, and come with a table view.

## 7. Tests

- **Backend** (`tests/test_<app>.py`, using the `world` fixture and `client_for` from `tests/test_access.py`, as
  `test_teaching.py` does):
  - each role: anonymous 401, wrong role 403, another owner's or student's object 404;
  - the happy path;
  - each mutation's effect.
- **Frontend.** Logic worth testing goes in a pure helper in `src/lib/` with a `.test.ts` next to it, like
  `stats.ts` and `time.ts`.

```bash
docker compose exec backend python -m pytest
docker compose exec frontend npm test
docker compose exec frontend npm run typecheck
```

All must pass, apart from failures that were there before your change: say which ones.

## 8. Look at it in the browser

Use a temporary user with the role the page is for, never the developer's own accounts (`francisco`,
`francisconog`). `teste` (a student) is fine for a student's view.

```bash
docker compose exec backend python manage.py shell -c "from accounts.models import User; User.objects.create_user('_e2e', password='e2e-pass-123456', role='owner')"
```

Open `http://localhost:5173`, log in as `_e2e`, and check:

- light and dark themes;
- EN and PT;
- a phone-width window;
- the keyboard;
- what another role sees.

Then delete the user (its study data goes with it). If it gave its catalog on the Students page or uploaded a
deck, clear those first, or the delete fails (a grant's `teacher`, a deck's owner, and the questions of answers and
grants are `PROTECT`): `reset_study_data --user _e2e --yes` (and the same for any user who studied its deck), then
in the admin delete the grants it gave and the grants to its deck (Access grants), then the deck (Decks).

```bash
docker compose exec backend python manage.py shell -c "from accounts.models import User; User.objects.filter(username='_e2e').delete()"
```

## 9. Docs

- [code-map.md](code-map.md):
  - the page's row in the frontend table;
  - new hooks in the `hooks.ts` row;
  - new endpoints in "API endpoints";
  - new backend files.
- [data-layer.md](data-layer.md) when a model, a rule of access, or a number's definition changes.
- [security.md](security.md) when who can see or change something changes.
- [environments.md](environments.md) when behavior depends on `APP_ENV`.
- [ROADMAP.md](../../ROADMAP.md): a row under "Implemented" (its commit hash goes in afterwards), or an item
  moved out of "Pending".
- [CHANGELOG.md](../../CHANGELOG.md): what changed and why.

## 10. Commit

- **Formatting.** Never run prettier or another formatter on existing files: it rewrites lines you didn't touch.
- **Only your own changes.** Stage only the hunks you wrote: the user may have their own changes in the same
  files.
- **No attribution lines** in commit messages.
