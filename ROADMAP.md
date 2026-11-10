# Roadmap

What the app does today (with the commit that added it), what is in progress, and what is left before it can be
released. Status as of 2026-11-10.

The release happens in three stages, each one building on the one before:

1. **Private beta.** The app runs on a server; Amanda's students get accounts and access from her or an admin.
2. **Public launch.** Anyone can sign up.
3. **Selling.** Paid access to decks, e.g. Amanda's law decks, through subscriptions.

## Implemented

| Area | What | Commit |
|---|---|---|
| Ingest pipeline | PDFs and Anki decks become structured questions (`exams/<edition>.json`). Sources: POSCOMP 2002–2015 (layout extraction, several booklets per year), POSCOMP 2016+ (MarkItDown plus an equation fix), GRE Mathematics (vision transcription) and Anki `.apkg` decks. Copyright status recorded per edition. | `557d635` |
| Labeling | A shared taxonomy (field → course → subject, names in English and Portuguese), LLM labeling per question with a cache, `evaluate` against gold labels, `review` and `set-label` for human fixes | `557d635` |
| Content in Django | `import_ingest` (incremental; keeps edits made in the app), licensing that fails closed (copyrighted or unknown rights → `private`), protected figure files (only users who may see the question get them) | `557d635` |
| Roles and access | Admin, content owner, student; access grants per deck; owners upload Anki decks, rename, publish or archive them and give access in the admin (only admins revoke) | `557d635` |
| Studying | FSRS scheduling per subject for exam questions and per card for flashcards; Repeat soon / Hard / Good / Easy ratings with their intervals; repeat queue; the 24-hour rule; study sessions with a summary | `557d635` |
| Explanations | A default explanation per question (by its owner or an admin) and the student's own, Markdown + LaTeX with a live preview | `557d635` |
| Frontend | Exams and Flashcards sections with filters, question pages, keyboard shortcuts, light/dark theme | `557d635` |
| Security review | SQL injection, IDOR (API, media, admin), secrets in the frontend, CSRF, login throttling, XSS; findings and to-dos in [backend/docs/security.md](backend/docs/security.md) | `557d635` |
| Dev setup | Docker Compose (Postgres, backend, frontend, localhost only), devcontainer, the `/add-exam` skill for new exam sources | `557d635` |
| Maintenance | `reset_study_data`: clear one user's answers and schedules (for test accounts) | `04c11b9` |
| Exam boards | Who writes each exam (SBC, Fundatec, ETS…), shown on questions, filterable on the Exams page | `22c0fc1` |
| Boards and owners | Board per edition (POSCOMP: Fundatec from 2016); new editions inherit the exam's owner; testing grants (admins only) and the `grant_access` command | `36359aa` |
| Docs | Accounts and everyday commands, owners on import, root README | `a9fdea2` |
| Home page | Today's count and daily goal, next exam countdown, activity calendar and streaks, 7-day forecast, progress per subject and deck, weak spots | `c9f6b47` |
| Account page | Profile (address filled in from the CEP via ViaCEP), education, target exams, goals, e-mail and password changes behind the current password | `c9f6b47` |
| Deck filter | Filter a deck by subject when browsing it; studying then covers only the filtered cards | `eee2c7a` |
| Portuguese | The whole interface in English or Portuguese (browser language first, then the EN/PT switch); dates, numbers and server messages translated; readable validation errors | `fc90905` |
| Question editor | Admins fix a question's statement, alternatives, answer key and annulment in the app, with a live preview; re-imports keep the edit | `c2ca13f` |
| Teacher's area ("Professor(a)") | Deck owners manage their decks in the app: upload a new deck or version, rename, publish or archive, give students access, and edit their own cards. Aggregate statistics: active students, answers per day, hardest cards, per subject; shown only from 5 students (1 in development) | `488c3b4` |

## In progress (not committed yet)

Work in the working tree, as of 2026-11-10:

- **POSCOMP transcribed page by page** with a vision model (`extract --llm`). Each page is checked against the
  PDF's text layer, so a page the model invented is rejected. This fixes the tables, matrices, fractions and
  symbols that the text layer loses.
- **Figures:** better placement (`extract --figures-only`), hand-fixed figures (`fixed_figures/`), and a
  content digest in figure URLs, so browsers fetch a corrected figure instead of the cached one
  (migration `0008_figure_digest`).

## Decisions that shape the release

- **Production is a separate environment** with a fresh database. It holds Amanda's decks only: POSCOMP stays
  local (its only student is its author) and GRE is copyrighted. Development accounts (`francisco`, `teste`)
  and their testing grants never reach it. Never restore a development dump there.
- **Statistics for teachers are aggregate only**, from 5 students in production. Per-student statistics may
  become a paid extra later (Amanda also sells mentorship), after updating the terms of service and privacy
  notice.

## Pending

### 1. Private beta

Needed before anyone outside this machine can use the app.

| Item | Notes |
|---|---|
| Choose hosting and a domain | Nothing is deployed yet |
| Production settings | HTTPS only, HSTS, a content security policy allowing `connect-src https://viacep.com.br`; pass `manage.py check --deploy` (security #2) |
| Production stack | An app server (gunicorn) behind nginx serving the built frontend, figures served through X-Accel-Redirect with `MEDIA_ROOT` internal only (#3), an upload size limit (#4) |
| Database | A least-privilege database user for the app, encrypted backups (#13) |
| Back up `backend/data/` off this machine | Copyrighted PDFs, paid decks and paid LLM outputs exist only on this disk (#1) |
| Automated checks | No CI yet: run the tests on every push, plus `pip-audit` and `npm audit` (#9) |
| Logging and alerts | Failed logins, access given or revoked, uploads (#10) |
| Production content | On the fresh database: create Amanda's account, then `import_ingest --exam anki_cards --owner amanda` |
| Amanda's decks' license | They are `private`, so students with access can't see them yet (the teacher's area says so). An admin sets them to `sellable` once Amanda agrees; decks she uploads in the app are `sellable` from the start |

### 2. Public launch

Needed before anyone can sign up on their own.

| Item | Notes |
|---|---|
| Sign-up, password reset, e-mail verification | No self-registration yet: an admin creates every account (#8). A changed e-mail is confirmed at the new address before it replaces the old one (#18). Sign-up must not reveal which accounts exist (#14) |
| Login protection | Throttles in a shared cache (Redis), per-account lockout, throttle the admin login too (#5) |
| Two-factor authentication for admins and owners | e.g. django-otp (#6) |
| Session lifetime | Shorter than Django's two weeks; log out everywhere after a password change (#11) |
| Privacy (LGPD) | A privacy notice, download my data, delete my account (#16) |
| Content rights | Every edition is `private` today: POSCOMP's rights are unknown and GRE is copyrighted. Showing exam questions to the public needs a rights decision per exam (e.g. permission from SBC / Fundatec); until then, only access grants open them |

### 3. Selling

| Item | Notes |
|---|---|
| Payments | Mercado Pago or Pagar.me: verified webhooks, access granted once per payment, subscriptions ending through `AccessGrant.expires_at`, giving and revoking access in one place (#7) |
| Checkout data | CPF (check digits validated) and billing address collected at checkout, only what the payment provider and invoices need (#17) |
| Upload processing | Parse uploaded decks in a background worker (#12); this matters once owners other than family upload |

## Later improvements

Not needed for a release:

- Per-student statistics for teachers, as a paid extra (mentorship), once the terms of service allow it.
- POSCOMP fixes (done by hand, locally): 10 questions without a subject, 18 with parser warnings, and the
  page-by-page transcription in progress. Questions marked `locked` ignore re-imports: untick it in the admin
  for a fix made in the source files to reach the app.

- Answering other kinds of questions: the solver handles single choice only, while the data format also
  allows multiple select, true/false items, numeric and open answers (ANPEC, ENADE).
- New exams through `/add-exam` (the pipeline is built for more exam sources).
- Fitting FSRS parameters to each user's review history (`FsrsProfile.parameters`).
- Adding, removing or reordering alternatives in the question editor (the admin site does it today).

The `#n` numbers refer to the to-do list in [backend/docs/security.md](backend/docs/security.md#to-do).
