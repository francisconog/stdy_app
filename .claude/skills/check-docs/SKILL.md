---
name: check-docs
description: Audit the project's docs against the code and report where they're wrong, stale or contradict each other (links, file and function names, endpoints, commits, then who can do what, numbers, behavior), fixing them only once the user approves. Use before a release, after a batch of features, or when the user asks whether the docs are up to date, e.g. "/check-docs", "/check-docs security.md" or "/check-docs since 7a32d1f".
---

Audit the docs against the code. **The code is the truth**: a mismatch is fixed in the doc. A mismatch that
looks like a bug in the code is reported as such and left alone.

**Scope**, from the argument:

- nothing: every doc (`README.md`, `CLAUDE.md`, `ROADMAP.md`, `CHANGELOG.md`, `backend/README.md`,
  `frontend/README.md`, `backend/ingest/README.md`, `backend/docs/*.md`, `.claude/skills/*/SKILL.md`);
- a doc or a folder: those docs only;
- `since <commit>`: the docs that describe what `git diff <commit>` changed, checked against the change. Also
  look for docs the diff should have touched but didn't.

## 1. Mechanical checks

```bash
python3 .claude/skills/check-docs/check_docs.py [doc.md ...]
```

It reports:

- broken links and anchors;
- backticked paths and code names found nowhere in the repo;
- the code map's endpoint table against `frontend/openapi.json`;
- unknown commit hashes.

Findings are leads: triage each one. Examples and placeholders are fine (`enade_cc` as a sample exam id). A name
that was renamed or removed is a finding.

## 2. Reading pass

Read each doc and the code it describes, and check the claims a script can't:

- **Who can do what**: roles, 403 vs 404, which queryset gates a request, what a response includes;
- **Numbers**: thresholds, defaults, intervals, limits, counts (e.g. "from 5 students", "20 per page");
- **Behavior**: what a page or command does, in which order, what it refuses;
- **Settings and commands**: the names, defaults and environment rules in `config/settings.py`; commands and
  flags as their parsers define them;
- **Contradictions between docs**: the same fact stated in two places (code map vs. data layer vs. security vs.
  READMEs) must agree;
- **ROADMAP**: "Implemented" rows match their commits; nothing under "Pending" is already done;
- **Plans** (`architecture.md`'s staging/production, Pending items): checked only for contradictions with
  today's code, not for being built.

For a full audit, split the docs across parallel subagents, one per large doc or group:

1. `code-map.md`;
2. `data-layer.md`;
3. `security.md`;
4. `architecture.md` + `environments.md` + `deploying.md`;
5. the READMEs, `ROADMAP.md`, `CLAUDE.md`, the runbooks and skills.

Give each agent its docs and the checklist above, and tell it to only read: no edits and no commands that run
the app, the tests or the pipeline (reading git history is fine). Ask for findings as: `doc:line`, the claim
quoted, the code's evidence as `file:line`, a proposed fix. Ask for nothing else. **Verify every finding yourself** (open the cited
code) before reporting it: agents' findings come back sounding just as sure when they're wrong.

## 3. Report, then fix

Report a table: `doc:line`, what it says, what the code does (`file:line`), the proposed fix, and the kind:
wrong, stale, missing, contradiction, or bug in the code. Put the ones that would mislead someone first: access
rules, security claims, commands that would fail. Leads you dismissed get one line, so the user can disagree.

Fix only what the user approves:

- minimal edits in each doc's own style;
- no reflowing or reformatting of untouched text, and no prettier;
- never touch the code or `backend/data/`;
- don't commit unless asked.

When a mechanical check proves too noisy or misses a kind of drift, improve `check_docs.py` instead of adding
exceptions to the report.
