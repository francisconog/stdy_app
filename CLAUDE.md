# stdy

A study app for exam questions and flashcards: Django + Ninja API (`backend/`) and a React SPA (`frontend/`), with
an ingest pipeline that turns PDFs and Anki decks into questions. Start with [README.md](README.md). Then see:

- what each file does: [backend/docs/code-map.md](backend/docs/code-map.md);
- tables and access rules: [backend/docs/data-layer.md](backend/docs/data-layer.md);
- what's done and left: [ROADMAP.md](ROADMAP.md); what changed and why: [CHANGELOG.md](CHANGELOG.md).

## Running things

The stack runs in Docker Compose on WSL (`docker compose up -d`; app on http://localhost:5173):

```bash
docker compose exec backend python -m pytest
docker compose exec frontend npm test
docker compose exec frontend npm run typecheck
```

API types after an API change are covered in step 2 of
[backend/docs/adding-a-page.md](backend/docs/adding-a-page.md#2-the-api-types).

Skills:

- `/add-page`: a new page, or a substantial change to one;
- `/add-exam`: a new exam source for the ingest pipeline;
- `/check-docs`: audit the docs against the code (all, one doc, or `since <commit>`);
- `/discuss`: think a technical or business decision through (hosting, payments, architecture), read-only;
- `/decide`: record a decision in the ROADMAP for later implementation, or start it when asked
  ("Start implementation").

## Rules for every change

### Security

- **Rows through their gate.** Reach rows through `visible_to`, `my_decks` or `request.user`; another user's
  object answers 404.
- **No raw SQL.**
- **Nothing private in responses or the frontend bundle**: no settings, secrets or environment values.
- **Licensing fails closed.** Copyrighted content (GRE) is seen only by its owner, admins and (outside
  production) testing grants. Don't change a deck's license (Amanda's decks are `private`) unless asked.

### Data and money

- **No paid models without asking.** Never call a paid LLM (`extract --llm`, `--fix-equations`, `label`)
  without asking first.
- **`backend/data/` stays out of git**, and its outputs are never overwritten: some were paid for, some were
  fixed by hand. Work on a scratch copy.
- **No deletions unless asked.** Never delete the superuser, accounts or data.
- **Test users.** Test as `teste` or a temporary `_e2e` user, deleted afterwards; never as `francisco` or
  `francisconog`.

### Code

- **Both catalogs.** Every UI string goes in both `frontend/src/i18n/en.ts` and `pt.ts`.
- **Automatic behavior, no settings.** Prefer behavior that follows from the data (item type, role) over a
  setting or a mode the user picks.
- **Environment-dependent code** reads the setting named after the behavior, not `APP_ENV`
  ([environments.md](backend/docs/environments.md)).
- **No formatters on existing files.** Never run prettier, or another formatter, on existing files.
- **Docs change with the code.** Update code-map, data-layer, security, the ROADMAP rows and the CHANGELOG (what
  and why) as the change requires.

### Git

- **Commit only when asked**, without attribution lines.
- **Stage only your own hunks.** The user may have uncommitted work in the same files.
- **Keep the project on `/mnt/c`.**
