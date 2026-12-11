---
name: add-exam
description: Extend the ingestion pipeline to a new exam or set of questions (new source under backend/ingest/sources, answer keys, rights, taxonomy, tests, docs), then hand the user the commands to run it. Use when the user has put exam PDFs in backend/data/exams/<exam>/ and wants the pipeline to support them, e.g. "add support for the ENADE exams" or "/add-exam anpec".
---

Follow the runbook in `backend/docs/adding-an-exam.md` step by step; it is the single source of truth for this
task. The exam id is the argument the user gave (or the new folder under `backend/data/exams/`).

Before starting, read `backend/docs/adding-an-exam.md`, then `backend/ingest/README.md` and
`backend/docs/code-map.md`.

Scope: extend the pipeline, don't run it. Never call paid models (`extract --llm`, `--fix-equations`,
`label`), never write pipeline outputs into `backend/data/` (develop on a scratch copy with `--data-dir`), and
never run `label`, `review` or `import_ingest`: the user runs those with the commands you hand off at the end.
The hand-off's `import_ingest` command includes `--owner <username>` (ask the user which account owns the exam):
a brand-new exam has no owner to inherit, and editions without one are seen only by admins. Also: don't change what existing exams (POSCOMP, GRE, Anki) produce, never rename or remove taxonomy ids, and keep
rights fail-closed.
