---
name: decide
description: Record a technical or business decision the user has made in ROADMAP.md (the decision, why, what was set aside, what would reopen it, and the work and prerequisites left), for later implementation by default, or starting the work when the user asks for it in the same request. Only when the user types /decide, e.g. "/decide Mercado Pago instead of Pagar.me", "/decide" after a /discuss, or "/decide Mercado Pago. Start implementation".
disable-model-invocation: true
argument-hint: <the decision>
---

Record a decision the user made. Typing `/decide` is the user's authorization to record it. By default the work
is left for later: write no code and start no work.

**Starting the work** needs the user to ask for it in the request, e.g. "/decide ABC. Start implementation" or
"and build it". A decision that sounds urgent, or a later "sounds good", is not that request. See step 4.

The decision is the argument, or, with no argument, the one the conversation just reached (e.g. in a
`/discuss`). If it's unclear what was decided, ask.

## 1. Gather what the record needs

- **The decision:** what was chosen, stated so that someone who wasn't in the conversation can act on it.
- **Why:** the reasons that decided it, from the conversation or from the user.
- **Set aside:** the options considered and why each lost, in a clause each.
- **What would reopen it:** e.g. a fee change, a missing feature, a law, a number of students.
- **What's left and its prerequisites:** the work, and what must happen before it can start (e.g. create the
  account, open a CNPJ, sign the contract, have Amanda agree). Say who does each when it isn't code.

Ask for what's missing and matters. Don't invent reasons the user didn't give.

## 2. Check it against what's already decided

Read ROADMAP.md (its "Decisions that shape the release" section and the Pending tables), the CHANGELOG's
"Why" paragraphs, the rules in CLAUDE.md and the user's memory. When the new decision contradicts an earlier
one (e.g. "students are never cut off from a deck" against a payout that revokes access), stop and ask whether
it replaces the earlier one, and how the conflict is resolved. Don't record two decisions that disagree.

## 3. Draft, show, then write

Draft the changes to ROADMAP.md and show them to the user. Write them only once the user says yes.

- **"Decisions that shape the release":** one bullet in the section's style, starting with the decision in
  bold, then why, what was set aside, what would reopen it, and the date it was decided (e.g. "decided
  2026-11-30"). A decision that replaces an earlier one replaces its bullet, saying what it replaced.
- **The work:** update the matching Pending row if there is one (e.g. "Payments" once a gateway is chosen),
  or add a row to the right stage (private beta, public launch, selling) or to "Later improvements". The row
  names what's left and its prerequisites ("Before: …").
- Keep exact contract terms, prices agreed with a person, personal data and secrets out of the repo unless the
  user includes them. Write the decision and the reasoning, not the contract.
- Minimal edits in the file's own style: no reflowing untouched text, no formatter.

Without a request to start the work, nothing else is written: no CHANGELOG entry (it records what shipped,
when the work is done), no other docs, no code, no commit unless the user asks. If the user also wants it kept
in memory, they'll say so.

## 4. Starting the work, when asked

Only when the request asked for it:

- Record the decision first (steps 1 to 3). A prerequisite only the user can meet (an account, a CNPJ, a
  signed contract) doesn't block the code that doesn't need it; say which parts wait for it.
- Follow the matching runbook: `/add-page` for a page, `/add-exam` for an exam source. Otherwise, follow the
  rules in CLAUDE.md. Ask what the request leaves open before writing code.
- When the work is done, the ROADMAP row moves from Pending to Implemented, the CHANGELOG gets its entry (what
  and why, the "Why" taken from the decision), and the docs change with the code, as for any change.
- Commit only if the user asks.
