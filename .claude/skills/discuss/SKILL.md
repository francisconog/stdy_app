---
name: discuss
description: Discuss a technical or business question about the app to help the user decide (hosting costs, payment gateways, paying teachers, pricing, architecture choices, legal constraints), grounded in what the repo says the app is, was and is planned to be, plus current outside facts. Read-only: no code, no files, nothing recorded unless the user asks. Use when the user wants to think a decision through rather than build something, e.g. "/discuss how much would hosting cost on the main cloud providers?", "which credit card gateways could we use?" or "should student payments be held until the end of the month before paying the teacher?".
---

Help the user decide. The question is what they asked (or the argument they gave). The output is a discussion
in the chat. This skill doesn't implement anything, and it doesn't record anything either.

## Nothing is written without asking

- No code, no files, no ROADMAP, CHANGELOG, docs or memory edits, no commits. Read-only commands only.
- Reaching a conclusion is not a request to build or record it. If the discussion ends in a decision, say in
  one line that `/decide` records it in the ROADMAP for later.
- No paid model calls, and nothing from the ingest pipeline is run.

## 1. Read what the question needs

Read only what bears on the question:

- **What the app is, was and is planned to be:** [README.md](../../../README.md),
  [ROADMAP.md](../../../ROADMAP.md) (its release stages, the decisions already made and the work pending),
  [CHANGELOG.md](../../../CHANGELOG.md) (the reasons behind past choices).
- **Architecture, hosting and environments:**
  [architecture.md](../../../backend/docs/architecture.md) (development today, staging and production planned,
  storage, growth per release), [environments.md](../../../backend/docs/environments.md),
  [deploying.md](../../../backend/docs/deploying.md) (the staging and production stack, backups, alerts),
  `docker-compose.yml`, `deploy/`, `backend/config/settings.py`.
- **Data, access and licensing:** [data-layer.md](../../../backend/docs/data-layer.md),
  [security.md](../../../backend/docs/security.md).
- **Rules and standing decisions:** [CLAUDE.md](../../../CLAUDE.md) and the user's memory.
- The code itself, when the question depends on how something works today (e.g. what a grant or a deck's
  owner is, before discussing payments or payouts).

## 2. Separate what the repo knows from what it can't

- **The repo knows** the architecture, the data model, the rules and the past decisions.
- **Only the user knows** the business facts: number of students and teachers, prices, budget, deadlines,
  their company and tax situation, what a teacher agreed to. Ask for the ones that change the answer. When they
  aren't available, state the assumption and show how the answer moves with it (e.g. 50, 500 and 5,000 active
  students).
- **The outside world** has the prices, fees, products and laws: cloud pricing, gateway fees and payout rules,
  LGPD, PCI DSS, Brazilian rules for marketplaces and split payments, taxes. These change, so search the web
  rather than answering from memory. Cite each source and the date it was checked.

Searches stay generic. Never put the user's name, Amanda's name, the project's name or any private detail in a
search or a request to another service.

## 3. Answer

Lead with a short answer. Then cover what the question needs:

- **The context that matters:** the current and planned architecture or data model, and the earlier decisions
  that bind the question. Name a conflict plainly. For example, "students are never cut off from a deck" bears
  on refunds, chargebacks and what happens to a teacher's payout.
- **Options (2 to 4),** compared on what matters for this question: money (one-off and monthly, with the math
  and assumptions shown), effort to build and run, risk (legal, security, a single provider), how easy it is to
  undo, and the effect on students and teachers. Use a table when the options are compared on the same points.
- **A recommendation,** and what would change it.
- **The other side.** Argue against the option the user seems to favor, or against your own recommendation.
  Agreeing with the user is not the job.
- **Open questions:** the facts still missing, and who can answer them. When a question needs an accountant or
  a lawyer (taxes, holding other people's money, contracts), say so rather than guessing.

It's a conversation: follow-up questions continue it. Don't end with a task list or an offer to start coding.
