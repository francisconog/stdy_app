# Changelog

What changed and why, newest first. [ROADMAP.md](ROADMAP.md) says what is done and what is left; this file keeps
the reasons, so a later change doesn't undo a decision by accident.

Every change a student, a teacher or a developer would notice gets an entry: what changed, then why, with its
commit hash in the heading ("not committed" until then).

## 2026-12-11

### Materials: the PDF, with the student's name on every page (not committed)

- With each version of a material the teacher can upload the PDF she exports from the same Word document: in the
  same form as the `.docx`, or later, on a preview or on the current version, which shows whether students can
  download it. The history lists each version's PDF.
- Students at level 2 get "Baixar PDF" on the materials list and in the reader. Their copy has their full name
  (else what the app calls them) and e-mail at the foot of every page, gray on a small white box so it reads on the
  cover's photo too, and in the PDF's Subject; each download is recorded as a security event. Below level 2 the
  download answers 403, like the text.
- The PDF is checked when uploaded: a readable PDF without a password, at most 50 MB and 2,000 pages; with a bad
  PDF, the `.docx` sent with it isn't kept either.
- nginx lets material uploads carry 101 MB (a `.docx` and its PDF, 50 MB each). It allowed only 2 MB there, so
  Amanda's 3.4 MB document would have been refused in staging and production.
- **Why:** Amanda asked for it: her students read in PDF readers and print, and many would complain about a text
  they can only read in the app. Her own export keeps her layout exactly (fonts, page numbers, the cover), which a
  conversion on the server (LibreOffice, about 500 MB in the image) wouldn't promise. The name and e-mail make a
  shared copy traceable rather than impossible: a deterrent, since anything printable can be copied. pypdf is
  BSD-licensed; PyMuPDF, which the ingest pipeline uses, is AGPL, which a web app serving files to users can't
  take on. Tested with the sample `.docx` exported to PDF by Word; her own export gets one last check when it
  arrives.

## 2026-12-10

### Materials: Amanda's texts, read in the app (`967d112`)

- A teacher uploads a Word document in the teacher's area ("Materiais"). Each Heading 1 becomes a chapter, Heading 2
  its sections; the cover and Word's table of contents are left out, and what else was (pictures in formats
  browsers don't show) is listed. Colors and highlights map to the app's palette, as Anki's do; tables keep their
  header row and merged cells; pictures open full size. A new material is a draft until she publishes it.
- Students with her catalog at level 2 read it chapter by chapter (`/materials`). The app keeps where they
  stopped, a chapter and how far into it, and opens there; Home offers "Continue reading", the list shows how far
  they are. A Materials link appears on the top bar for anyone with a material listed. At level 1 the titles show
  with a lock and "Peça acesso à professora".
- A new version is a preview first: which chapters it changes, adds and removes, and she can read it before
  applying it. Students keep the current version until then; where they stopped follows the chapters by title.
  Each version's `.docx` is kept and downloadable from the history.
- Admins set a material's license in the admin (students read only shareable ones; an upload is `sellable`, the
  teacher declaring she holds the rights).
- **Why:** level 2 of the subscriptions decision ("adds materials") had nothing behind it. Amanda writes her
  materials in Word, so the app reads the `.docx` she already has rather than asking for another format. The
  converter is our own (the standard library's XML, with Anki's `html_to_markdown` for colors and tables) instead
  of pandoc or mammoth: no new dependency, and Word's colors land on the palette both themes can read. Versions
  are previewed, like decks', so a mistaken upload never reaches students. The PDF with the student's name waits
  for Amanda's exported PDF (ROADMAP, "Materials: the PDF").

### `backend/data/` by kind of content (`967d112`)

- The data folder has one folder per kind of content: `exams/` (POSCOMP, GRE and, later, custom exams),
  `flashcards/` (the Anki decks, with the packages teachers upload under `flashcards/anki_cards/packages/`),
  `materials/` and `schedules/` (samples of Amanda's texts and schedules, for designing those features).
  `taxonomy.yaml` stays at the top, shared by every source. A source's folder follows its item type
  (`ExamSource.kind`), so a new source lands in the right one; `python -m ingest`, `import_ingest` and the deck
  uploads all go through it.
- **Why:** materials, schedules, more sources and custom exams were about to sit side by side with the exam
  sources in one flat folder. Done now, before staging and production keep files and stored paths in it: no
  deck version has a kept package yet, so no stored path needed rewriting.

## 2026-12-09

### Top bar: an account menu and icons (`a7fe973`)

- The user's name and "Log out" on the top bar become one button: the user's initial on the bar's highlight
  color, with their name beside it on wide screens. It opens a menu with their name and e-mail, "My account"
  ("Minha conta"), the theme, the language and "Log out". Escape, a click outside or opening a page closes it.
- The nav links (Home, Exams, Flashcards, Teaching) and the menu's entries have icons; the theme switch shows a sun
  and a moon. They come from Lucide (`lucide-react`), the app's one icon set, through `components/Icon.tsx`: beside
  a text, one size and stroke, in the text's color.
- **Why** (ROADMAP, "The top bar"): the account link was a bare name nobody could tell was a link, and on phones
  the bar wrapped into rows; theme and language are chosen once, so they moved off the bar. Icons in the text's
  color keep every brand's contrast, which color emojis wouldn't; one set keeps one style and one license.
  On a phone the bar is now two rows (an owner's four links may take a third).

### The brand page's save fits through nginx; docs audit (`106ff50`)

- nginx in staging and production lets the brand page's save carry 4 MB (`deploy/nginx/default.conf.template`),
  up from the API's 2 MB. **Why:** the form carries the logo, its dark version and the icon, up to 1 MB each, so a
  save Django accepts could get a 413 from nginx. The rest of the API stays at 2 MB.
- The docs were checked against the code (`/check-docs`) and corrected: production content comes from Amanda's
  uploads, not `import_ingest` (as the ROADMAP decided), what Vite proxies while `DEV_LAN_IP` is set, the
  security events recorded, the CSRF checks and where a set-password token is logged, the ER diagram, and the
  `_e2e` cleanup in the page runbook. `check_docs.py` reads `backend/data` from the main checkout in a worktree.

## 2026-12-08

### Set-password e-mail and session lifetime (`3123cb6`)

Accounts get their first password from their owners, through a link:

- an admin creates an account in the admin with its e-mail and no password (now the default; without a password
  an e-mail is required). Saving e-mails a link to set the password: in Portuguese, with the brand's name, on the
  address the admin is open on. The action "Send the set-password e-mail" sends it again;
- "Forgot your password?" on the login page asks for the same link by e-mail, in the page's language. The answer
  is the same whether or not an account uses the address, and an account gets at most one e-mail a minute;
- the link (`/set-password/…`) is checked before a password is typed; a used or expired one says so and offers a
  new one. It works once, for 3 days. Setting the password goes through Django's rules, ends the account's other
  sessions and logs in. Each link sent is a security event (`password_link_sent`).

A login now lasts 7 days without using the app (Django's default was two weeks from the login), pushed back at
most once a day so it costs no write per request; an admin's ends 12 hours after logging in. In development Vite
also proxies the admin, so it opens on the app's address (http://localhost:5173/admin/), as in production, and its
links point at the app; not while `DEV_LAN_IP` opens the app to the network. Migration `audit 0003`.

Why: the beta's accounts are created by an admin, and a password typed by the admin and passed on by message is
both known to someone else and likely never changed. The link goes to the address the account is used on, so a
teacher's students land on the teacher's brand. Sessions were long for a shared or lost phone; a week without use
keeps daily students logged in while ending forgotten sessions, and admins, who can change anything, log in again
each day. E-mails go through SES once the domain exists; until then they're printed in the backend's log.

### An icon and a manifest per brand (`45ce49a`)

Every host now has an icon in the browser tab and on the phone's home screen, and a web app manifest:

- a teacher uploads the icon on the brand page (or an admin, in the admin): square, at least 192 px, PNG, JPEG or
  WebP up to 1 MB. The page previews it in a browser tab and on a home screen;
- without one, the server draws the brand's initial on its top bar's color (`brands/icons.py`), and the
  platform's own host gets its initial the same way;
- "Add to Home Screen" installs the brand's app with its name, icon and colors, opening without the browser's
  bar (`GET /api/brand/manifest`); the phone's browser bar takes the top bar's color (`theme-color`).

`index.html` links `/api/brand/icon` and `/api/brand/manifest`, which answer by host; once the brand is known,
the icon links take its versioned URL, so a new icon shows at once. Migration `brands 0003`.

Why: no host had a favicon at all, and a student who saves a teacher's site on the phone should find the
teacher's icon there, not a blank one. Drawing the initial keeps it automatic: every brand has an icon from the
day it's created, without asking the teacher for an image. The manifest came now rather than with the offline
study pack because it's cheap and per host; the service worker still waits for that step, so offline is still
the answers' outbox.

### Owners edit their brand (`87fb572`)

A teacher now edits their own brand in the teacher's area ("Your brand" / "Sua marca", `/teaching/brand`): the
name, the logo and its version for dark backgrounds (replace or remove), and the three colors. Two small mocks of
the app, one per theme, show the colors as they're picked; the server derives the palette for them
(`POST /teaching/brands/palette`, nothing saved), so the preview is exactly what saving gives, and a color whose
text would be hard to read says why and keeps Save disabled. Saving checks everything as the admin does and shows
every field's error at once. Admins see every brand there too. The host and the brand's teachers stay in the
admin. Each save is a security event (`brand_changed`, with the fields that changed). Migration `audit 0002`.

Why: a teacher's look was set by an admin, so every logo or color change went through us. The host stays
with admins because it must match the domain, the allowed hosts and a certificate at deploy, and the teachers
because adding one moves their decks into the brand. The preview asks the server rather than copying the color
rules into the frontend: one set of rules, the one that decides whether it saves.

### Studying through a lost connection (`21948d8`)

A study session now goes on when the connection drops:

- every few cards, the session fetches the next three items too, with their answer keys, and keeps their
  questions (and a flashcard's explanation) on the device;
- when an answer can't be sent, it's graded on the device: right or wrong, the correct answer, and the ratings
  without the next-review previews, which only the server computes. The next item comes from those fetched ahead,
  without waiting on the network again, and the study bar says how many answers wait;
- the waiting answers, with their ratings, are sent before the next item is fetched, when the browser is back
  online, and every half minute. A rating that couldn't be sent waits the same way. They wait per user, so
  another user on the same device never sends them, and a logged-out user's answers go after their next login.

On the server, each answer can carry the id the device gave it (`client_id`, unique per user), how long ago it
was given (`answered_ms_ago`, up to 7 days), and a rating. An id sent again returns the answer recorded the first
time, and rates it if it wasn't yet. The answer is recorded as of when it was given, so the 24-hour rule and the
review use that time. An older answer arriving after a newer one doesn't overwrite the question's last result,
and its review happens no earlier than the card's last one. `GET /study/sessions/{id}/next` takes `?ahead=N`
(up to 5) and returns the answer key of each item. Migration `study 0006`.

**Why.** Students on phones lose the connection for minutes far more often than for days (the decision of
2026-12-04). The server stays the only source of truth: the device holds only answers on their way, so nothing
has to be merged.

- **The device measures the time.** It sends how long ago, not when, so a phone with a wrong clock still records
  the right time.
- **The answer keys come ahead of time.** Without them, an answer given offline couldn't be graded, and the
  flashcard would get no feedback and no rating. A student who reads the key early in the browser's tools only
  cheats themselves; they already see each key after answering.
- **Items ahead every few cards, not on every one.** Picking each item ahead costs as many queries as picking
  the next one, so asking for three on every card would make the busiest request about three times heavier.

## 2026-12-07

### Subscriptions by catalog and level (`6d18124`)

A grant now gives either a teacher's catalog at a level or one deck, never both (a check constraint):

- **the catalog**, like a streaming one: every deck the teacher owns, including decks she publishes later.
  Level 1 is the flashcards; level 2 adds her materials and level 3 her study schedules, which don't exist yet,
  so for now every level opens the same decks;
- **one deck**, flashcards only: testing access and gifts. Testing access stays per deck.

Through a catalog, an archived deck stays only for subscribers who answered one of its cards: nobody who studied
it loses it, and new subscribers don't get a deck its teacher retired. A deck's own grant keeps the old rule.

In the teacher's area, a new Students page replaces the Students section of each deck:

- the teacher gives her catalog by username or e-mail, at a level, with an optional last day;
- a higher level is an upgrade, given as a new grant, and the list shows each student at their highest level;
- admins see every teacher's students, and give access in the admin.

Elsewhere:

- in the admin, an owner gives her catalog by leaving the deck empty, and a deck stays flashcards only;
- `grant_access --catalog <teacher> --level N` does the same from the command line;
- a deck's statistics count its students as those with access who answered it.

Migration `0014`.

**Why.** Students will subscribe to a teacher's whole catalog in three levels (decided today). The thing sold has
to have its final shape before payments are built, and before the private beta puts real students' grants on
production: changing it afterwards would mean converting every grant. A subscriber has access to every deck in
the catalog, so counting access would let a deck reach the statistics minimum with students who never opened it,
and the totals would describe the few who did.

### Grants and decks in the admin (`2e2a42c`)

Three fixes the docs audit found:

- an owner searches their grants by username only: searching by e-mail would have confirmed a student's address,
  which owners don't see;
- revoking a grant in its edit form now records who did it, as the "Revoke access" action already did, and
  clearing the date clears it;
- exam editions and flashcard decks are "Decks" in the admin, the name the docs and the rest of the app use
  (migration `0013`, labels only).

**Why.** Owners should see a student's username and display name, nothing else. A revocation without its
author is a gap in the access history. And the docs told people to look for an admin menu that didn't exist.

### Docs audit (`ac8105d`)

A `/check-docs` audit after the production stack, backups and alerts. Fixes:

- the deploy guide's commands, which failed as written: compose needs `STACK` and both env files;
- the edge's host list: Caddy refuses hosts separated by a bare comma, so they're separated by ", ";
- alert limits: per address, account or error, and every time for a new admin;
- the login throttle: it counts per gunicorn worker, so about 3× the rate gets through in production;
- security #1: `backend/data/` isn't backed up yet;
- grants: an admin can still delete them;
- new sections in security.md for the content security policy, security events and the database user and
  backups;
- stale counts, dates and file names across the code map, data layer, environments, ROADMAP and runbooks.

`check_docs.py` now reads files as UTF-8, ignores links inside inline code, and knows the routes left out of the
API schema.

**Why.** The deploy commands and the throttle claim would have misled the first deploy and the security review.

### Security events and alerts (`3e92412`)

Logins and failed logins (the app's and the admin's), logins refused for too many attempts, password and e-mail
changes, role changes, access given or revoked and deck uploads are now recorded with who, when and from which
address, and shown read-only to admins in the admin (Security events). The app can add events but never change or
delete them; they're pruned after six months. Alerts go by e-mail: 20 failed logins from one address or 10 on one
account in 15 minutes, a refused login, an account made admin, and server errors, each kind at most once an hour.
Error e-mails carry the method, path, account id and traceback, not Django's full report. `deploy/watch.sh` checks
the site through Caddy, the containers and the disk every 5 minutes and reports to healthchecks.io; container logs
are rotated. A trial on this machine showed the app's user refused changing or deleting events, the client's
address read through both proxies with a forged `X-Forwarded-For` ignored, and `watch.sh` reporting a stopped app
and a full disk. Also fixed: gunicorn's control socket, which logged an error at every start (no home folder for
the app's user); `deploy/edge/env.example` now says `ACME_EMAIL` is required, since Caddy doesn't start without it.
**Why:** the beta brings real accounts in January, and nothing recorded a failed login or a grant until now.
Events in the database rather than only in rotated logs: they can be searched in the admin without SSH, last the
six months Brazil's Marco Civil asks of a company for access records, and no longer (LGPD). Add-only, so code run
in the app can't hide what it did. E-mail through SES because password reset and sign-up (#8) need the same
setup; Telegram was set aside as a second channel to keep. Errors by our own e-mail rather than Sentry: no new
service, and no error data sent abroad. The server's own health goes through healthchecks.io, since an app can't
report that it's down.

### Backups off the server, and an app that can only touch rows (`0a0bcb5`)

The app now connects to Postgres as its own user, which reads and writes rows and nothing else: it can't create,
alter, drop or truncate tables, read the server's files or run programs. The owner's password moved to
`.env.<stack>.owner`, which only the database, migrations and the backup get. Production's database and both
volumes (figures and logos, uploaded decks) are backed up every night to an S3 bucket in São Paulo, encrypted on
the server with age public keys whose private keys stay off it, through an S3 key that can only add files; the
bucket keeps 30 days plus the 1st of each month for a year, and healthchecks.io sends an e-mail when a night
fails or is missed. `deploy/restore.sh` puts a nightly backup, or the dump a deploy made, back. A trial on this
machine, with SeaweedFS standing in for S3, backed up, restored the database and files after deleting them, and
showed the app's user refused DDL, `COPY ... TO PROGRAM` and `pg_read_file`. `deploy.sh` now reads all of itself
before checking out the tag, so a tag that changes it can't change the run halfway. **Why:** the beta brings real
students' answers in January. As a superuser, an SQL injection or code run in the app could take the whole
database server; with rows only it can't. A backup the server could read or delete would be lost with the server
it protects, so the server only encrypts and adds. S3 in São Paulo keeps the data in Brazil and in the account
already chosen; a Lightsail bucket was set aside because its keys can always delete, and another provider for a
second account and bill. healthchecks.io now, because logging and alerts (#10) come later and a backup that fails
silently is the usual way to have none.

## 2026-12-05

### The production stack, ready to deploy (`11999be`)

Staging and production can now run on one server from `deploy/`: Caddy at the edge gets and renews a TLS
certificate for every host and routes each to its stack; each stack is nginx (the built SPA, figures and brand
logos sent after Django's check, upload limits, a content security policy) in front of Django on gunicorn, with
Postgres and its volumes. `deploy/deploy.sh <stack> <tag>` builds the images, dumps the database, migrates and
restarts; a trial of both deploys on this machine kept the app down 11 s. Django now counts two proxies outside
development, so the login throttle still keys on the client's address. The script that applies the theme and the
brand before the first paint moved from `index.html` to `public/boot.js`. The runbook is
[deploying.md](backend/docs/deploying.md). **Why:** the private beta starts in January and selling in March; the
server only waits for Amanda's domain. Caddy because teachers' domains keep arriving and its certificates renew on
their own; a stack per environment so staging rehearses production; a script run by hand as the least to set up,
with up to 30 s of downtime accepted so migrations never need to work with the code they replace. The script
moved so the policy allows scripts only from this origin. The trial also found that nginx drops Django's
sandbox header on files it sends (X-Accel-Redirect), so nginx sets it again on figures and logos.

## 2026-12-04

### On the login page, the logo stands in for the name (`0fc1e95`)

A brand with a logo heads the login page with the logo alone, the development or staging badge below it; the
name is the logo's alt text. A brand without a logo, and the platform, still show the name. **Why:** the name
under a logo that already spells it looked doubled.

### A logo for dark backgrounds, no plate (`776eb81`)

A brand can have a second logo, in light colors, for dark backgrounds: the top bar (always dark: a light one
fails the palette's label check) and the login page in the dark theme. Without it, the logo is drawn there as a
light silhouette (a CSS filter to the menu's #f1f1f1), so the light plate behind the logo is gone. **Why:** the
plate showed a box the logo doesn't have; a one-color logo like Amanda's reads well as a silhouette, and a
teacher with an inverted version of the logo can upload it.

### The brand's logo in the top bar (`5f70e00`)

A brand with a logo shows it in the top bar in place of its name, on a light plate, since logos are drawn for
light backgrounds and the top bar is dark in both of Amanda's themes. **Why:** the logo appeared only on the
login page; inside the app the brand was only a name.

### A brand per teacher, picked by the host name (`34da834`)

The app opened on a teacher's host wears that teacher's brand: its name in the top bar, the tab title and the
login page (with the logo), and its palette in both themes, applied before the first paint. A brand has three
colors (the accent for the light theme, the accent for the dark theme, the top bar); the rest is derived, and a
palette whose text would be hard to read is refused, naming the color to change. On a brand's host the exams,
questions, subjects, deck list and new study sessions keep to that brand's decks; a deck takes its owner's brand.
The platform's own host lists everything the user may see. Admins create brands in the admin; development opens
them at `<name>.localhost`.

**Why.** The decision of 2026-12-01: one platform with a brand per host name, so each teacher's students see the
teacher, not the platform. The brand only filters what a host lists: access stays with grants and `visible_to`,
so a mistake in a brand can hide a deck but never open one. Three colors instead of a whole palette keep a
teacher's choice from breaking contrast or the charts, and the check runs on the server so the teacher's area
can reuse it. Logos are images only (no SVG, which can carry scripts), and the brand endpoint is public because
the login page needs it.

## 2026-12-02

### An empty LLM reply no longer stops `extract --llm` (`6da48c1`)

When the model sends back an empty reply (e.g. it ran out of output tokens), the call fails with what it cost and
the page is retried once, then skipped with a warning, as intended. Before, the error had no cost: the retry
loops in the GRE and POSCOMP transcription crashed on it, and the two tests for this case failed.

**Why.** A run transcribes page after page with a paid model; a crash midway loses the run while the pages
before it were already paid for. An empty reply is still billed, so its cost is counted in the run's total.

### CI on every push (`6da48c1`)

GitHub Actions run on every push and pull request (`.github/workflows/ci.yml`): the backend tests against
Postgres 17, the frontend's typecheck, tests and build, and a separate job with `pip-audit` and `npm audit` (high
and critical advisories). 85 tests read `backend/data/`: the app tests import POSCOMP 2026 as their content,
and the pipeline tests open the exam PDFs. They're now skipped when those files are missing, naming the path
(`tests/local_data.py`), and run as before where the data is. The first audit found two high advisories in
Vite's dev server; `npm audit fix` moved Vite from 8.3.2 to 8.4.1 in the lockfile.

**Why.** The code is on GitHub now, and every change should be checked the same way before it reaches
production, starting with the private beta (security #9). `backend/data/` can't go to CI: it holds copyrighted
exams, exams whose rights are unknown and paid LLM outputs. Without the files, those tests either failed or,
worse, passed against an empty database, so a visible skip with its reason is the honest result. The audits run
apart from the tests so that a new advisory doesn't hide whether the code works.

## 2026-11-30

### `/discuss` and `/decide` skills (`f2a44d5`)

A technical or business question (what hosting would cost, which card gateways fit, when to pay a teacher) is
discussed from what the repo says the app is, was and is planned to be, plus current prices, fees and rules from
the web: the options, a recommendation, the case against it and the facts still missing. `/decide` records a
decision the user made in the ROADMAP: the decision under "Decisions that shape the release" (why, what was set
aside, what would reopen it), and the work and its prerequisites under Pending.

**Why.** Business and architecture decisions need the same context every time: the release stages, the planned
stack and the rules already decided (students are never cut off, licensing fails closed). `/discuss` is
read-only and records nothing unless asked, because most discussions inform a decision without starting work.
A decision is often made long before it can be built (a gateway chosen before the company exists), so
`/decide` records it with what must happen first, and runs only when the user types it. It starts the work
only when the request asks for it ("Start implementation"): recording a decision shouldn't commit anyone to
building it now.

### A card whose answer changed starts over (`a584330`)

When a new version of a deck changes a card's answer (or annuls it), every student's review of that card starts
over: back to its first learning step, due at once. Their answers and review logs stay as history, and the card
shows "answer updated", with the date, to students. Any other change (a reworded statement, a new explanation)
keeps their progress.

**Why.** A student who learned the old answer learned something wrong, so their schedule for it no longer means
anything; a fix to the wording doesn't change what they know. Only a changed answer counts, decided from the
data: no similarity score between versions, to keep the rule simple and predictable.

### A new version of a deck in one click, or checked first; every version is kept (`70c820e`)

In the teacher's area, a new version of a deck is applied in one click ("Upload and apply"). "Check first" shows
what it would change before anything does: how many cards are unchanged, updated (statement, explanation or
picture), have a changed answer, are new or are removed, with the cards listed, and how many edits made in the
app it would overwrite; then the teacher applies it or cancels. The deck page lists its versions (date, who, what
changed), and each one's `.apkg` can be downloaded. Decks from before keep their current state as version 1,
without its file.

**Why.** An `.apkg` is a binary export: the teacher can't see what a new one changes, and a mistake reaches every
student at once. One click is the everyday path, with no card-by-card review forced on the teacher; the optional
check catches a wrong file or an unintended change, and the kept packages are a way back (upload an old one
again). Cards are matched by their Anki note, not by comparing text: Amanda edits her cards in Anki, which keeps
the note, and text matching could move progress to the wrong card when two statements differ by one word.

## 2026-11-28

### Students are never cut off from a deck (`0404ca5`)

A published deck can go back to draft: its students keep it, marked "being revised" on the deck list, the deck
page and each card. Archiving a deck, or a change of its teacher's role, doesn't remove anyone's access either,
and a deck with students can't be deleted. A deck that was never published stays hidden from everyone but its
owner (`ExamEdition.published_at`, `open_to_students`).

**Why.** Students pay for a quarter or a year. Losing a deck they paid for, because the teacher is revising it
or stopped selling, would be a reputational and legal problem. The rule: what students see may change; how
much they can reach may not. Every student with active access keeps the deck, not only those who had started
it: a student who paid but hadn't opened it yet is owed it too.

A role check on who may upload decks was considered and not added: teachers are people the platform knows, not
an open marketplace.

### A new version of a deck replaces it (`0404ca5`)

When a teacher uploads a new `.apkg` for a deck, it replaces the deck, like a streaming catalog: edits made in
the app are overwritten, and cards the new version doesn't have are hidden (`Question.removed`), their study
history kept, back if a later version has them again. Cards keep their numbers from one version to the next,
matched by their Anki note (`card_numbers`), so students' progress stays on the right card.

**Why.** The teacher maintains the deck in Anki: a fix made there must reach the students, and an older edit in
the app shouldn't hide it. Dropped cards are hidden rather than deleted so nobody's history is lost, and the
numbers follow the note so a card added or removed doesn't shift every other card's progress.

### Login throttle behind a proxy (`0404ca5`)

The login throttle now reads the client's address that the proxy added (`NINJA_NUM_PROXIES`, set by
`DJANGO_NUM_PROXIES`: 0 in development, 1 behind the web server).

**Why.** It keyed on the whole `X-Forwarded-For` header, which the client writes: a new made-up value each
time got a fresh limit, so password guessing was unlimited.

### `.env.*` files kept out of git (`0404ca5`)

**Why.** `DJANGO_ENV_FILE` points Django at other env files (staging, production settings), which hold secrets.
Only `.env.example` is committed.

### Docs audit (`0404ca5`)

The first `/check-docs` audit: fixes across the code map, data layer, security, environments,
architecture, the READMEs and runbooks (renamed or missing names, access rules, numbers, broken links).

**Why.** Agents and developers act on the docs; a wrong access rule or command in them turns into a wrong
change.

### `/check-docs` skill (`39b2a6e`)

A script checks links, file and code names, the endpoint table and commit hashes; a reading pass checks who can
do what, numbers and behavior against the code.

**Why.** The docs had drifted after a batch of features, and a check that runs in minutes gets run.

## 2026-11-27

### Rules for every change in `CLAUDE.md` (`1cb525a`)

Security, data and money, code and git rules, read at the start of every Claude Code session.

**Why.** The same rules (no paid models without asking, licensing fails closed, test accounts, both catalogs)
were repeated in every request; written once, they apply every time.

### Page runbook and `/add-page` (`d15d708`)

[backend/docs/adding-a-page.md](backend/docs/adding-a-page.md): a page from the access checks to the look in
the browser, with the teacher's area as the reference.

**Why.** Each page had to get the same things right (rows through their gate, 404 for others' objects, both
languages, both themes, phones); a runbook makes them a checklist instead of a memory.

## 2026-11-25

### Anki colors (`841846e`)

Text colors, highlights and underlines from the decks are kept, mapped to a palette drawn in both themes.

**Why.** The teacher's cards use colors to mark what matters; losing them lost part of the explanation. A fixed
palette (not the raw colors) keeps them readable in the dark theme, and only these tags are rendered, so
content can't bring in other HTML.

### Flashcards, from the first teacher's feedback (`40a57ae`)

Home opens the deck list; a card's explanation opens by itself after answering, above the rating; "Repeat"; new
cards get Anki's first intervals (Easy: 3 days).

**Why.** Amanda's feedback: students rate a card after reading why it's right or wrong, and they expect Anki's
intervals. The explanation isn't offered before answering because it gives the answer away.

### Environments (`38c499c`)

`APP_ENV` (development, staging, production; unset means production) sets the defaults; production refuses
unsafe settings at startup; testing grants exist outside production only.

**Why.** Production must fail closed: a forgotten setting should stop the app, not open it. Testing grants show
private content, so they can't exist where real students are.

### POSCOMP transcription and figures (`eefb254`)

Booklets transcribed page by page with a vision model, each page checked against the PDF's text; figures placed
better and fixable by hand; figure URLs change with the picture.

**Why.** The PDF's text layer loses tables, matrices and symbols. The check rejects invented pages, and only
failed pages are paid for again.

### Study loop performance (`23bef55`)

Persistent database connections, random picks without `ORDER BY random()`, query budgets per request.

**Why.** Each answer should feel instant; the budgets keep a later change from slowing the study loop unnoticed.

## 2026-11-10

### Teacher's area, "Professor(a)" (`488c3b4`)

Deck owners manage their decks in the app: upload, rename, publish or archive, give access, edit their cards,
and see aggregate statistics from 5 students.

**Why.** Teachers shouldn't need the admin. Statistics are aggregate and need a minimum of students, so they
can't reveal one student's answers.

## 2026-11-06

### Question editor (`c2ca13f`)

Admins fix a question's statement, alternatives, answer key and annulment in the app; re-imports keep the edit.

**Why.** Parsed PDFs have mistakes, and fixing them in the app is faster than in the pipeline. (For decks, a new
version from the teacher now overrides these edits: see 2026-11-28.)

### Portuguese (`fc90905`)

The whole interface in English or Portuguese, including dates, numbers and server messages.

**Why.** Amanda's students study for Brazilian public exams.

### Deck filter (`eee2c7a`)

Filter a deck by subject; studying then covers only the filtered cards.

**Why.** Students prepare one subject at a time.

## 2026-11-05

### Home page and account page (`c9f6b47`)

Today's count, goal, exam countdown, streaks, forecast and weak spots; profile, education, target exams.

**Why.** Students need to see their progress to keep going; personal data is collected only where it's used
(LGPD).

### Owners on import, docs (`a9fdea2`)

**Why.** A brand-new exam has no editions to inherit an owner from, and without one only admins see it.

## 2026-11-04

### Boards, owners and testing access (`22c0fc1`, `36359aa`)

Who writes each exam (SBC, Fundatec, ETS…); new editions inherit their exam's owner; testing grants for test
accounts.

**Why.** Students preparing for one board's exam filter by it; inheriting owners means a new POSCOMP year needs
no setup.

### `reset_study_data` (`04c11b9`)

**Why.** To clear a test account's answers and schedules without deleting the account.

### First version (`557d635`)

The ingest pipeline (PDFs and Anki decks to questions, with labels), the Django content and study apps (FSRS
per subject for questions, per card for flashcards), roles and access grants, protected figures, and the Exams
and Flashcards sections.

**Why.** Licensing fails closed from the start: copyrighted or unknown content is `private`, seen only by its
owner. Exam content stays out of git because it is copyrighted or was paid for.
