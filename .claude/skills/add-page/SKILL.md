---
name: add-page
description: Add a page to the app or change an existing one substantially (backend endpoint with access checks, API types, hooks, route and nav link, EN/PT text, styles for both themes and phones, tests, a look in the browser, docs). Use when the user wants a new page, section, tab or screen, or new data or actions on an existing one, e.g. "add a page for the teacher's students", "show the streak on the account page" or "/add-page ranking".
---

Follow the runbook in `backend/docs/adding-a-page.md` step by step; it is the single source of truth for this
task. The page is what the user described (or the argument they gave).

Before starting, read `backend/docs/adding-a-page.md`, then the frontend table and the API endpoints in
`backend/docs/code-map.md`, and the roles table in `backend/docs/data-layer.md`. Ask the user what the request
leaves open (who sees the page, where it is linked, its Portuguese wording) before writing code.

Scope: access is decided by the API, never by the frontend. Another user's object answers 404, and a request
reaches rows through their gate (`visible_to`, `my_decks`, `request.user`). Responses carry nothing the page doesn't
show: no settings, secrets or other users' personal data. Every string goes in both `en.ts` and `pt.ts`. Check the
page in the browser as a temporary `_e2e` user (or `teste`), never `francisco` or `francisconog`, and delete
`_e2e` afterwards. Never run prettier on existing files. Don't commit unless the user asks.
