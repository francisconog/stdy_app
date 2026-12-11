# Roadmap

What the app does today (with the commit that added it) and what is left before it can be released. Status as of 2026-12-08.

The release happens in three stages, each one building on the one before, timed to Amanda's next version of her
decks in March 2027 (see the decision below):

1. **Private beta, January–February 2027.** The app runs on a server; a small group of Amanda's students get
   accounts and access from her or an admin.
2. **Public launch.** Anyone can sign up. Ready with selling, by the end of February 2027.
3. **Selling, from March 2027.** Paid access to decks, e.g. Amanda's law decks, through subscriptions.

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
| Teacher's area ("Professor(a)") | Deck owners manage their decks in the app: upload a new deck or version, rename, publish or archive, give students access, and edit their own cards. Aggregate statistics: active students, answers per day, hardest cards, per subject; shown only from 5 students (1 outside production) | `488c3b4` |
| Study loop performance | Persistent database connections (`CONN_MAX_AGE`), new questions picked without `ORDER BY random()`, query budgets per study request (`tests/test_query_counts.py`) | `23bef55` |
| POSCOMP transcription and figures | Booklets transcribed page by page with a vision model (`extract --llm`), each page checked against the PDF's text layer so an invented page is rejected: fixes the tables, matrices, fractions and symbols the text layer loses. Better figure placement (`extract --figures-only`), figures fixed by hand (`fixed_figures/`), figure URLs that change with the picture (`?v=<digest>`) | `eefb254` |
| Environments | `APP_ENV` (development, staging, production; unset: production) sets debug pages, HTTPS, HSTS, allowed hosts, e-mail, testing access (none in production) and the statistics minimum, and refuses unsafe production settings at startup. `DEV_LAN_IP` opens the development app to the Wi-Fi. Development and staging are marked in the app. [backend/docs/environments.md](backend/docs/environments.md) | `38c499c` |
| Architecture docs | The parts, where state lives, development today and the planned staging/production stack, with diagrams: [backend/docs/architecture.md](backend/docs/architecture.md) | `38c499c` |
| Flashcard flow (first teacher's feedback) | Home's "Review flashcards" opens the deck list; deck boxes "Study all" / "Filter deck"; a card's explanation opens by itself after answering, above the rating; "Repeat" instead of "Repeat soon"; new cards: <1 min / <6 min / <10 min / 3 d, as in Anki | `40a57ae` |
| Anki colors | Text colors, highlights and underlines from the decks, mapped to a palette drawn in both themes; the only HTML the renderer accepts | `841846e` |
| Page runbook | Adding or changing a page step by step, from access checks to the browser check ([backend/docs/adding-a-page.md](backend/docs/adding-a-page.md), `/add-page` in Claude Code); rules for every change in [CLAUDE.md](CLAUDE.md) | `d15d708`, `1cb525a` |
| Docs audit | `/check-docs` in Claude Code: links, names, endpoints and commits checked by a script, then a reading pass of who can do what, numbers and behavior against the code | `39b2a6e` |
| Deck revisions | Students are never cut off: a published deck can go back to draft ("being revised"), be archived or get a new version, and every student with access keeps it. A new version replaces the deck like a streaming catalog: cards keep their numbers (by Anki note), app edits are overwritten, dropped cards are hidden with their history kept | `0404ca5` |
| Changelog | What changed and why, newest first: [CHANGELOG.md](CHANGELOG.md) | `0404ca5` |
| Login throttle behind a proxy | The throttle reads the client's address the proxy added (`NINJA_NUM_PROXIES`, `DJANGO_NUM_PROXIES`), so a forged `X-Forwarded-For` no longer gives a fresh limit | `0404ca5` |
| Deck versions | A teacher's new version of a deck is applied in one click, or checked first: how many cards are unchanged, updated, have a changed answer, are new or removed, card by card, and which edits made in the app it overwrites; then applied or cancelled. Each version is kept, with its `.apkg` to download | `70c820e` |
| Changed answers start over | When a new version of a deck changes a card's answer, every student's review of that card starts over (history kept), and the card says "answer updated" | `a584330` |
| Automated checks (CI) | GitHub Actions on every push and pull request: the backend tests against Postgres 17, the frontend's types, tests and build, `pip-audit` and `npm audit` (high and critical) in their own job (security #9). Tests that read `backend/data/` (not in git) are skipped there with the missing path, and run on the developer's machine (`tests/local_data.py`) | `6da48c1` |
| Brands | A brand per host name (`brands_brand`: host, name, logo, three colors checked for readable text in both themes, its teachers): the app wears its name, logo and palette, set before the first paint; the catalog, the deck list and study sessions keep to its decks (a deck takes its owner's brand); never an access rule. Admins create brands in the admin; in development a brand opens at `<name>.localhost` | `34da834` |
| Production stack | Built, not deployed (`deploy/`, [deploying.md](backend/docs/deploying.md)): Caddy at the edge (TLS for every host) in front of one stack per environment: nginx (the built SPA, figures and logos through X-Accel-Redirect, upload limits, the content security policy) and gunicorn, Postgres and volumes; `deploy.sh <stack> <tag>` builds, dumps the database, migrates and restarts (about 11 s down in a trial on this machine). The theme and brand script moved to `public/boot.js`, so the policy allows only this origin | `11999be` |
| Backups and the app's database user | Built, not running yet (security #13): the app connects as a user that reads and writes rows only, and never gets the database owner's password (`.env.<stack>.owner`); migrations run as the owner. Production's database and volumes are backed up nightly to an S3 bucket in São Paulo, encrypted with age keys kept off the server, through a key that can only add files; 30 days plus a monthly one for a year; healthchecks.io e-mails when a night fails. `deploy/restore.sh` puts a backup, or a deploy's dump, back. Tried on this machine with a local S3 ([deploying.md](backend/docs/deploying.md#backups)) | `0a0bcb5` |
| Logging and alerts | Built, not running yet (security #10): security events (logins and failures, refused attempts, password, e-mail and role changes, access given or revoked, uploads) in the database for six months, read-only in the admin, add-only for the app. Alert e-mails through Amazon SES for failed-login bursts, a refused login, a new admin and server errors (no headers, cookies or body), at most one an hour per kind; the site, the containers and the disk checked from the server every 5 minutes through healthchecks.io. Container logs rotated. Tried on this machine ([deploying.md](backend/docs/deploying.md#alerts)) | `3e92412` |
| Decision discussions and records | `/discuss` in Claude Code: a technical or business question (hosting costs, payment gateways, paying teachers) discussed from the repo's current and planned state and current outside facts, with options and a recommendation; read-only. `/decide` records a decision in this file (why, what was set aside, what would reopen it) with the work and prerequisites left; the work starts only when asked in the same request | `f2a44d5` |
| Subscriptions by catalog and level | A grant is to a teacher's catalog at a level (1 flashcards, 2 adds materials, 3 adds schedules) or to one deck (flashcards only: testing access, a gift), exactly one (a check constraint). A catalog opens every deck the teacher owns, decks published later included; through it an archived deck stays only for those who answered one of its cards. The teacher gives her catalog at a level on a new Students page in the teacher's area (an upgrade is a new grant; the highest counts), in the admin (also one deck) or with `grant_access --catalog`; a deck's statistics count students who answered it. Levels 2 and 3 open nothing more until materials and schedules exist | `6d18124` |
| Studying through a lost connection | The first step of offline studying (see the decision): a session fetches a few items ahead every few cards, with their answer keys, and keeps their questions on the device. When an answer or a rating can't be sent, the answer is graded on the device and rated without the next-review previews, and it waits in an outbox (localStorage, per user) with an id and the time it was given; the session goes on with the items ahead. The outbox is sent before the next item is fetched, when the browser is back online and every half minute; the server records each answer once (`client_id`) and as of when it was given (up to 7 days back), its rating with it. Automatic, no setting | `21948d8` |
| Owners edit their brand | "Your brand" in the teacher's area: the brand's teachers (and admins) change its name, the logo and its version for dark backgrounds, and the three colors, with a live preview in both themes from the palette the server derives; an unreadable color says why and can't be saved. The host and the brand's teachers stay with admins; each change is a security event | `87fb572` |
| Icon and manifest per brand | Every host has a favicon, a home-screen icon and a web app manifest: the icon a teacher uploads (square, at least 192 px, on the brand page or in the admin), or else the brand's initial drawn on its top bar's color (the platform's on its own host). "Add to Home Screen" installs the brand's app with its name, icon and colors, opening without the browser's bar; the phone's browser bar takes the top bar's color. No service worker yet (offline, below) | `45ce49a` |
| Set-password e-mail and session lifetime | Admins create accounts without a password: saving e-mails a link (in Portuguese, with the brand's name, on the address the admin is open on) where the student sets their own; an admin action sends it again. "Forgot your password?" on the login page sends the same link, answering the same whether or not the address has an account. A link works once, for 3 days; setting the password logs in and ends the account's other sessions. A login lasts 7 days without use (12 hours from the login for admins). In development the admin opens on the app's address (Vite proxies it), as in production (#8 password reset, #11) | `3123cb6` |
| Top bar: account menu and icons | The user's initial (their name beside it on wide screens) opens a menu with their name and e-mail, "My account", the theme, the language and logout; the nav links have icons. Icons are Lucide's (`lucide-react`), through one wrapper (`components/Icon.tsx`), in the text's color, so every brand's bar keeps its contrast (see the decision) | `a7fe973` |
| Data folder by kind | `backend/data/` holds one folder per kind of content: `exams/<source>/` (POSCOMP, GRE, custom exams), `flashcards/<source>/` (Anki decks and their uploaded packages), `materials/` and `schedules/` (samples for now); `taxonomy.yaml` stays shared. A source's folder follows its item type (`ExamSource.kind`) | `967d112` |
| Materials: the reader | The teacher uploads a Word document (`.docx`) in the teacher's area; our own converter (the standard library's XML parser, no external entities, limits before reading) makes each Heading 1 a chapter and keeps colors, highlights, tables and pictures. Students with her catalog at level 2 read it chapter by chapter; where they stopped is kept and the reader opens there; "Continue reading" on Home, progress in the list; a Materials link on the top bar for whoever has one listed. Below level 2 the titles show with a lock ("Peça acesso à professora"). A new version is a preview: which chapters it changes, readable before it's applied; reading positions follow the chapters by title. Admins set the license in the admin | `967d112` |
| Materials: the PDF | With each version the teacher can upload the PDF she exports from the same document (with the `.docx`, or added later to a preview or to the current version; replacing it is allowed). Students at level 2 download it from the materials list and the reader, with their full name and e-mail at the foot of every page (pypdf: a white box behind a gray line, readable on a photo); who downloaded it is a security event. The PDF is checked on upload (a readable PDF, no password, at most 50 MB and 2,000 pages); nginx lets material uploads carry 101 MB | not committed |

## Decisions that shape the release

- **Production is a separate environment** with a fresh database. It holds teachers' decks only (Amanda's first): POSCOMP
  stays local (its only student is its author) and GRE is copyrighted. Development accounts (`francisco`, `teste`)
  and their testing grants never reach it. Never restore a development dump there.
- **One server per environment, files on its disk.** Staging and production each run the same Docker Compose
  stack (nginx, gunicorn, Postgres, volumes for figures and deck uploads), with encrypted backups off the
  server. Staging can share a server with production while traffic is small. Object storage (S3 and the like)
  only if the app ever needs more than one server or a host without a persistent disk; the code already goes
  through Django's storage API. Study progress stays in Postgres with no cache in front of it; Redis comes with
  the public launch, for throttles. See [backend/docs/architecture.md](backend/docs/architecture.md).
- **Hosting: AWS Lightsail in São Paulo.** One 2 GB Linux bundle ($12 a month, with its disk, static IP and
  transfer) runs production with staging next to it; 4 GB ($24) at the public launch, when Redis and the worker
  join. Why: a flat price about half of EC2, GCP or Azure for the same machine, the same price in São Paulo as
  in the US (students are in Brazil, and every card costs four requests in a row), and exactly the
  one-server-with-a-disk shape above, for the expected load of a couple of hundred students in the first year.
  Set aside: EC2, GCP and Azure (about $28–33 a month in São Paulo for 2 GB, metered, more to set up); a US
  region (cheaper on those three, about 0.5 s slower per card). Reopens with: startup credits once the
  platform's CNPJ exists, the need for a managed database, or a load beyond one server (a Lightsail snapshot
  exports to EC2). Decided 2026-12-01.
- **Production stack: Caddy at the edge, an nginx inside each stack; deploys by hand with `deploy.sh`.** Caddy
  terminates TLS for every host on the server (each brand's domain, staging, production), getting and renewing
  the certificates on its own, and routes by host name to the production or the staging stack. Each stack is the
  same Docker Compose project: nginx (the built SPA, the CSP, figures and logos through X-Accel-Redirect, the
  upload size limit) in front of gunicorn, with Postgres and volumes. Two proxies in a row, so
  `DJANGO_NUM_PROXIES=2`. A deploy is `deploy.sh <stack> <tag>`, run over SSH on staging first, then on production with
  the same tag: it builds the images on the server from that tag, dumps the database, stops the app, runs
  `migrate` (`collectstatic` runs when the image is built), starts the new version and checks `/api/health`. Up to 30 s of downtime per
  deploy is accepted, so migrations never need to work with the code they replace. Why: teachers' domains keep
  arriving, and automatic certificates remove the step most likely to fail unnoticed (a renewal); each stack is
  self-contained, so staging rehearses production and deploying it never touches production; a script run by
  hand is the least to set up for the beta. Set aside: one shared nginx with certbot (renewals to run, both
  stacks in one config); Caddy alone (its X-Accel support is marked experimental); building in CI and pulling
  from a registry (credentials and tags to manage). Reopens with: frequent deploys or a failed build on the
  server (→ build in CI), downtime no longer acceptable (→ migrations that work with the running code), or
  Caddy's X-Accel support becoming stable (→ Caddy alone). Decided 2026-12-05.
- **One platform for every teacher, a brand per host name.** Teachers (Amanda first; later acquaintances with
  their own content, e.g. a tutoring course for ENEM or tax-auditor exams) share one deployment, one database
  and one codebase. Each has a brand: host name, name shown, logo and a limited palette (accent and top bar,
  the rest derived so both themes and the charts stay readable). Decks belong to a brand; the app picks the
  brand from the host it was opened on, and a brand's host shows that brand's decks. A teacher's domain is
  registered and run by the platform (Amanda's from the private beta on). Students have one account across the
  platform, logging in on each host separately; being a student of two brands is allowed but expected to be
  rare. Access stays with grants and `visible_to`: the brand filters the catalog, it isn't a security boundary.
  Why: the app already keeps owners apart (their own decks, another owner's is a 404, grants per deck), the
  theme is already CSS variables, one server instead of one per teacher, and splitting a brand out later is an
  export while merging separate copies later would mean colliding users and study histories. Set aside: a copy
  of the app per teacher (every deploy, migration and backup done once per teacher, copies drift into forks,
  hard to merge); a brand per URL path on one domain (teachers want their own domain). Reopens with: a teacher
  who wants to run the app themselves, or needs different features rather than a different look. Decided
  2026-12-01.
- **The platform sells from March 2027, after a private beta in January–February.** Amanda releases her next
  version of the decks (cards updated, new decks) in March 2027, and her students hear now that it comes through
  the platform. So the public launch's and selling's items are due by the end of February, and the private beta's
  by January, leaving January–February to test with a small group and fix what it finds. Working back: the ME
  opens in January (decision below); the accountant's and the lawyer's answers, and Mercado Pago's marketplace
  approval, by the end of January; Amanda's domain and the server by early January. Set aside: only a private
  beta in March, with Amanda selling the new version as she does today and granting access (fewer deadlines,
  but the release wouldn't sell through the platform). Reopens with: Amanda moving her release, or the company,
  the answers or the approval not ready by February; the fallback is then that private beta: she sells as today
  and grants access in the app. Decided 2026-12-05.
- **The company is an ME, opened about 1–2 months before the first sale.** A MEI can't run software activities
  (no software activity code is allowed for a MEI, according to accounting sources; confirm on the Portal do
  Empreendedor), so the platform's CNPJ is an ME (a single-owner LTDA) in the Simples Nacional. Not opened yet:
  the private beta sells nothing and nobody pays the developer before then (the developer's income is a share
  of the subscriptions once the platform sells), while an open ME costs about R$190–250 a month in accounting
  with no revenue. Until it opens, the AWS account, the domains and GitHub are in the developer's name (a
  `.com.br` can move from a CPF to a CNPJ later). An accountant comes first: their answers (in Selling, below)
  set the activity codes and how payments flow. Set aside: a MEI (not allowed); opening now (months of fees
  while the launch date is open). Reopens with: a firm launch date, anyone paying the developer before launch,
  a need for startup credits, or the MEI being opened to software (PLP 25/2026). Decided 2026-12-01. The first sale
  is now planned for March 2027 (decision above), so the ME opens in January 2027.
- **Code on GitHub, private, in the developer's personal account.** Why: the code existed only on this disk, so
  hosting it is also its backup; the CI planned for the private beta (#9) fits in the free Actions minutes; the
  repository stays private and nobody else works on it before the release. It moves into a free organization
  named after the product once the name is settled; new commits use GitHub's noreply address. Set aside: GitLab
  (fewer CI minutes); AWS CodeCommit (no CI built in); self-hosting (on the production server, one failure loses
  both); waiting for a company e-mail (it's added to the same account later). Reopens with: someone else on the
  code (GitHub Team adds protected branches), or a reason to keep the code off US providers. Decided 2026-12-01;
  done: the repository is on GitHub.
- **The company's name and the product's name are separate.** The ME's legal name can carry the developer's
  initials ("NF…"); what teachers and students see ("Powered by …" on teachers' sites, e-mails and receipts) is a
  distinctive product name, registered at INPI (classes 41, education, and 42, software) and used for the
  platform's domain. Why: "NF" reads as *nota fiscal* in Brazil, and initials plus a generic word ("tech",
  "soluções") are hard to register and to find free as a domain. The product name itself is open (Private beta,
  "Product name"). Decided 2026-12-01.
- **Payments: Mercado Pago, split 1:1, one payment per period; Asaas as the fallback until the contract is
  signed.** A student buys a period (monthly, quarterly or yearly) with Pix or a card in Mercado Pago's Checkout
  Pro. The teacher is the seller: she connects her own Mercado Pago account (OAuth) and is paid there, and the
  platform keeps its fee in the same payment (`marketplace_fee`). A verified webhook grants access once per
  payment: an `AccessGrant` to the teacher's catalog at the level bought, with a payment source and `expires_at`
  at the end of the period. A refund or a
  chargeback revokes that grant (kept as history): "students are never cut off" protects what was paid for, not
  what was paid back. Renewal is a new payment; automatic renewal (a card subscription or Pix Automático) is open.
  Payments are stored independently of the gateway (provider and the provider's payment id), so the fallback is
  one more webhook. Why: the platform never holds a teacher's money and invoices only its fee; the split is
  self-service; Pix at 0.99%, a card at 3.99% (paid out in 30 days) or 4.98% (at once), checked 2026-12-03; a
  checkout students know. The fallback: Asaas, with the platform receiving everything and paying the teacher her
  share (a card at 2.99% + R$0.49, Pix at R$1.99 flat, NFS-e issued by Asaas), about R$350 a year cheaper at 200
  students paying R$300 a year, but the platform holds the teacher's money (tax on the gross or on the fee only?
  regulated intermediation?). Known costs of the choice: in a 1:1 split a refund the teacher's balance can't
  cover is charged to the platform, and Mercado Pago can hold the teacher's balance. Prices: three levels × three
  periods per teacher (see the subscriptions decision below). Set aside: Pagar.me (split
  only on a negotiated plan, prices not published); Stripe (Brazilian fees not confirmed); Hotmart or Kiwify
  (about 9–10% + R$2.49 a sale, and the student pays on their checkout, not under the teacher's brand); each
  teacher selling on her own account and paying the platform a monthly fee (simplest legally, but a fee billed
  apart). Reopens, and the fallback replaces Mercado Pago, with: the accountant or the lawyer preferring the
  platform to receive everything, a teacher who can't or won't use Mercado Pago, or Mercado Pago refusing the
  marketplace or changing its split rules or fees, before the contract is signed. Decided 2026-12-03; final once
  the platform signs with Mercado Pago.
- **Subscriptions are to a teacher's catalog, in three levels; a grant is to a catalog or to one deck.** Level 1
  opens all of the teacher's flashcard decks (the "flashcards catalog"), like a streaming catalog: decks she
  publishes later reach subscribers with nothing to grant. Level 2 adds her materials (texts she writes, read in
  the app as a page that remembers where the student stopped, and downloadable as a PDF); level 3 adds her study
  schedules, one per exam, a student following one at a time (exams rarely overlap). `AccessGrant` names exactly
  one deck or one teacher's catalog (a database constraint): one deck, flashcards only, given by hand (testing
  access, a gift); or a catalog at a level, which payments create and teachers and admins give by hand. The
  subscription is to the teacher (the deck's owner), not to the brand: she is the seller in the payment, and the
  brand stays a catalog filter, not an access rule. An archived deck stays for subscribers who answered at least
  one of its cards; new subscribers don't see it. A downgrade takes effect at the end of the period; an upgrade
  pays the difference for the rest of the period, and the new level's grant ends when the old one would have.
  Amanda's sales of single decks (`.apkg` files sent to the student) end with the platform; students who bought
  decks or combos before it get nothing in the app (they keep their files for Anki). Why: the levels decide what
  payments sell, so they come before payments are built and before production holds real students' grants; one
  grant table keeps one gate (`visible_to`), one history, one way to revoke and one admin; materials and
  schedules cover several decks, so a level fits the teacher's catalog, not a deck. Set aside: a level on each
  deck grant (a schedule covers several decks; a catalog would be one grant per deck); courses grouping decks
  (not needed once level 1 is the whole catalog); a subscription table beside deck grants (two sources of access
  that can disagree); catalog grants only (testing access is per deck, on the platform's decks, which have no
  teacher). Reopens with: a brand with several teachers selling one subscription (the revenue split by use), a
  teacher who wants to sell single decks again, or prorated upgrades proving hard to invoice (then: a new full
  period from the day of the upgrade). Decided 2026-12-07.
- **Studying survives a lost connection; offline mode grows in steps, without a local copy of the database.**
  First (D): answers go through an outbox on the device and are retried until the server has them (each with an
  id, so a retry never counts twice, and the time it was given, so the server applies it as of then); the
  session keeps a few cards ahead, so a dropped connection on the bus doesn't stop a session. Then (A), for
  flashcards: the app becomes installable (a web app manifest per brand host and a service worker), and while
  online it downloads a study pack (the cards due over the next few days and some new ones) to IndexedDB;
  offline answers wait in the same outbox and the server replays them in the order given (`review()` already
  takes the time). It's automatic: no offline mode to switch on. The pack holds only decks the student has an
  active grant for and content `visible_to` already shows, stops opening after some days without a sync (a
  revoked grant reaches the device on the next sync), and logging out wipes it. Why: students on phones lose the
  connection for minutes far more often than for days; with the server as the only source of truth nothing has
  to be merged; a pack, unlike a full copy, puts only part of a teacher's paid deck on the device. Set aside,
  kept in mind: (B) a local SQLite copy of the student's data synced both ways (all of the study rules in the
  browser, schema changes on every device, conflicts to resolve, Safari's weaker support for SQLite storage);
  (C) a sync service such as PowerSync (a monthly fee and another processor of students' data). Reopens with:
  students offline for days rather than minutes, so that the pack keeps running out (B becomes the option); or
  exam questions needed offline (per-subject scheduling and the 24-hour rule in the browser). Decided 2026-12-04.
- **Statistics for teachers are aggregate only**, from 5 students in production. Per-student statistics may
  become a paid extra later (Amanda also sells mentorship), after updating the terms of service and privacy
  notice.
- **Exam analytics start with each student's own data** (decided 2026-12-02). Per subject, a student sees how much
  of an exam or deck it is and how they're doing on it: accuracy and FSRS retention, flashcards included, the
  heavy-and-weak subjects first. Why: "most tested" tables per board are already given away by exam-prep companies;
  what only this app has is each student's memory state, and this uses data that already exists, counted only over
  what the student can see. Set aside for now: comparing a student with others (privacy work, and empty until an
  exam has enough students), and statistics per board from past exams imported only for analytics (a parser per
  board, paid labeling, an open legal question). Reopens once the beta is live and a lawyer has answered the
  rights question: start with state police exams (Agente and Delegado), the editais' question counts per
  discipline first, then one board's past exams as a pilot.
- **The top bar: one account menu, icons from Lucide** (decided 2026-12-09). The bar keeps the brand, the nav
  and one round button with the user's initial (their first name beside it on wide screens); it opens a menu
  with their name and e-mail, "Minha conta", the theme, the language and "Sair". Nav links and menu entries get
  an icon beside their text, from Lucide (`lucide-react`), drawn in the text's color (`currentColor`) so every
  brand's bar keeps its contrast: icon plus text, one size and stroke across the app, decorative icons hidden
  from screen readers. Why: the account link was a bare name nobody could tell was a link, and on phones the
  bar wrapped into rows; theme and language are set once, so they move into the menu (the login page keeps its
  own switches). Set aside: color emojis (they differ per system and ignore the brand's colors); words and
  icons without a menu (the bar stays crowded on phones); React Icons (many sets with their own licenses, easy
  to mix styles); hand-drawn SVGs (fine for a few icons, not a convention for the app); for now, a bottom tab
  bar on phones (later, with the offline step) and icons on the other pages (they adopt the convention as they
  change). Reopens with: students switching language often, or many on shared computers needing a one-click
  logout on the bar.

## Pending

### 1. Private beta

Needed before anyone outside this machine can use the app.

| Item | Notes |
|---|---|
| Hosting and domains | Decided: Lightsail in São Paulo, 2 GB, staging on the same server (see the decision above; shape in [architecture.md](backend/docs/architecture.md#staging-and-production-planned)). Left: the AWS account, in the developer's name until the ME opens; Amanda's domain, registered by the developer under the CPF (a `.com.br` can move to the CNPJ later); the platform's domain once the product is named (staging on a subdomain). Amanda's domain: she's choosing it, with the developer; staging at `staging.<her domain>` until the platform has its own domain |
| Brands | Done: the brand table, host lookup, palette and logo, catalog per brand (see Implemented). The brand's teachers edit its name, logos and colors in the teacher's area; every host has an icon and a manifest (see Implemented). Set-password e-mails carry the brand's name and address. Left: sign-up's e-mails, with the brand (#8); per brand host at deploy: `DJANGO_ALLOWED_HOSTS`, CSRF trusted origins if needed, CSP and a TLS certificate; a mascot or avatar for Amanda's brand, later, from an illustrator once she says what she wants. Before deploying: Amanda's domain. The platform's own look is still Amanda's palette until the product is named |
| Product name | Open: brainstorm a distinctive name for "Powered by …", and before choosing, check it's free at INPI (classes 41 and 42), registro.br and the Junta Comercial. Then: the platform's domain, a company mailbox on it (free to start: Zoho Mail or forwarding; Google Workspace once a second person joins), and the GitHub organization. The INPI application (about R$880 for two classes with the ME discount) once revenue is in sight. Doesn't block the beta: Amanda's domain carries it |
| Production settings | Done through `APP_ENV=production` (HTTPS, HSTS, SMTP, no testing access). The content security policy is built at the stack's nginx (`script-src 'self'`, `connect-src` adds ViaCEP; Report-Only on staging, enforced on production; see Production stack). Left: HSTS subdomains/preload once the domain is settled (security #2) |
| Production stack | Built (see Implemented). Left: set up the server ([deploying.md](backend/docs/deploying.md#setting-up-the-server-once): Docker, a swap file, a clone and `.env.<stack>` per stack, the edge's hosts) and deploy staging, then production. First on staging: time and memory of parsing Amanda's largest deck, which sets gunicorn's timeout (120 s now) and whether the background worker (#12) comes before March. Before: the server and Amanda's domain |
| Database and files | Built (see Implemented). Left, with the server: the bucket, its add-only key, two age keys kept apart, the healthchecks.io check and the cron line, then a restore drill ([deploying.md](backend/docs/deploying.md#backups)). Check on the real bucket that the server's key can't list or read (a local S3 doesn't check IAM policies). Before: the AWS account |
| Back up `backend/data/` off this machine | Copyrighted PDFs, paid decks and paid LLM outputs exist only on this disk (#1) |
| Logging and alerts | Built (see Implemented). Left, with the server and a domain: SES (the domain and your address verified, SMTP credentials), the alert addresses, a second healthchecks.io check and the cron line ([deploying.md](backend/docs/deploying.md#alerts)). Whether login records with the address satisfy the Marco Civil's access records (art. 15) is a question for the lawyer, with the terms. Before: a domain |
| Set-password e-mail | Built (see Implemented). Left, with the server and a domain: sent through SES (the e-mails are printed to the console until then) |
| Production content | On the fresh database: create Amanda's account; she uploads her latest decks in the teacher's area (the development decks aren't imported) |

### 2. Public launch

Needed before anyone can sign up on their own.

| Item | Notes |
|---|---|
| Sign-up, e-mail verification | No self-registration yet: an admin creates every account (#8; set-password links and forgotten passwords are done). A changed e-mail is confirmed at the new address before it replaces the old one (#18). Sign-up must not reveal which accounts exist (#14) |
| Login protection | Throttles in a shared cache (Redis), per-account lockout, throttle the admin login too (#5) |
| Two-factor authentication for admins and owners | e.g. django-otp (#6) |
| Privacy (LGPD) | A privacy notice, download my data, delete my account (#16) |
| Terms | Terms of use for students, and terms between the platform and each teacher: the content rights the teacher declares, aggregate-only statistics, who is the LGPD controller, and what students keep if a teacher leaves (students are never cut off during a period they paid for). Drafted on the development side; whether a lawyer reviews them is still open |
| Content rights | Every edition is `private` today: POSCOMP's rights are unknown and GRE is copyrighted. Showing exam questions to the public needs a rights decision per exam (e.g. permission from SBC / Fundatec); until then, only access grants open them |
| Exam analytics | Per subject, for the logged-in student: its weight in the exam or deck (share of the questions or cards; over the years for exams) next to their accuracy and FSRS retention, heavy and weak first. Extends `/study/progress` to flashcards (exam questions only today); counts only what the student can see (`visible_to`). Home page or its own page: decided when built. Before: decks uploaded in the app get their subjects from their sub-decks (today only the command-line import labels them, through `config.SUBJECTS`); Amanda agrees the mapping of her sub-decks, Processo Penal's included (unmapped today) |

### 3. Selling

| Item | Notes |
|---|---|
| The platform's CNPJ | An ME in the Simples Nacional (see the decision above), opened about 1–2 months before the first sale, so the activity codes, the Simples option and the payment provider's approval are ready in time. Before: an accountant (questions below). Opens in January 2027, for the first sale in March. Then: move the AWS account, the domains and the GitHub organization to the CNPJ |
| Payments | Decided: Mercado Pago, split 1:1, one payment per period (see the decision above); Asaas is the fallback until the contract is signed. The work: the teacher connects her Mercado Pago account (OAuth, the token kept as a secret); Checkout Pro with Pix and card; a payment table independent of the gateway (provider, provider's payment id, amount, fee, status); verified webhooks granting access once per payment (`AccessGrant` with a payment source, `expires_at` at the end of the period); refunds and chargebacks revoke the grant; giving and revoking access in one place (#7). Upgrades: the difference for the rest of the period. Open: the prices (three levels × three periods per teacher), automatic renewal, instalments (interest paid by the student). Before: the platform's CNPJ and its Mercado Pago account approved as a marketplace; the accountant's and the lawyer's answers (who issues which NFS-e, who covers a refund the teacher's balance can't, whether the teacher needs a CNPJ); Amanda's Mercado Pago account |
| Checkout data | CPF (check digits validated) and billing address collected at checkout, only what the payment provider and invoices need (#17) |
| Upload processing | Parse uploaded decks in a background worker (#12); this matters once owners other than family upload |
| Study schedules (subscription level 3) | Built while the selling prerequisites wait, if time allows. The teacher uploads a spreadsheet from our template, with an id per item; the student sets hours per weekday and can change today's. Each day, the flashcard reviews due come first (estimated from the student's own median review time, `review_duration_ms`), then the teacher's items in her order, an item that doesn't fit split at the end of the day; the finishing date is projected next to the exam countdown. Open: a cap on reviews after a break, and the smallest piece of an item. |

#### Questions for the accountant

- **Company type and activity codes:** an ME in the Simples Nacional; which activity codes (SaaS sources point to
  6203-1/00, licensing of non-customizable software; an education code too?), and is a MEI really ruled out?
- **Tax rate:** Annex III or V, and the "fator R": which rate applies, and should the developer take money out as
  a salary (pro-labore) or as a profit distribution?
- **How payments flow:** a split through the platform (a marketplace: the platform keeps its share, the teacher's
  goes to the teacher's own payment account), or each teacher selling on their own account and paying the
  platform a fee. What is the platform's revenue in each, which invoices (NFS-e) does each side issue, and which
  is simpler? How are refunds and chargebacks taxed, given that students are never cut off from a deck?
- **Teachers:** does a teacher need a CNPJ to receive their share, or can they receive it as an individual (CPF)?
- **Upgrades:** a student moving to a higher level pays the difference for the rest of the period. How is that
  prorated payment invoiced, and how is the teacher's share split on it?
- **Timing:** how far ahead of the first sale should the ME open? The 2027 transition (CBS/IBS in the Simples
  Nacional): how does it affect a company opened in 2027, and by when must it opt into the Simples?
- **Costs before opening:** can the company take over expenses paid under the CPF (domain, AWS, trademark)? How
  should AWS invoices be handled (in BRL, with PIS/COFINS and ISS added)? Moving the accounts and the domains to
  the CNPJ.
- **Trademark:** apply as the ME (with the INPI discount), or earlier as an individual?

## Later improvements

Not needed for a release:

- Per-student statistics for teachers, as a paid extra (mentorship), once the terms of service allow it.
- Studying offline, the second step (see the decision above), for flashcards: a
  service worker (the manifest per brand host is done); a study-pack endpoint and IndexedDB storage; choosing the next card in the browser, and FSRS
  interval previews with `ts-fsrs` checked against the Python `fsrs` by tests (the same FSRS version); the pack
  expiring without a sync, and logout wiping it. Open: the pack's size and how many days it opens without a
  sync. Before: from Amanda's students how often they're offline and on
  which phones (iPhones install through Share → Add to Home Screen and have no background sync, so the outbox
  is sent while the app is open).
- POSCOMP fixes (done by hand, locally): questions without a subject or with parser warnings (10 and 18 as of
  2026-11-10, before the page-by-page transcription). Questions marked `locked` ignore re-imports: untick it in the admin
  for a fix made in the source files to reach the app.

- Answering other kinds of questions: the solver handles single choice only, while the data format also
  allows multiple select, true/false items, numeric and open answers (ANPEC, ENADE).
- New exams through `/add-exam` (the pipeline is built for more exam sources).
- Fitting FSRS parameters to each user's review history (`FsrsProfile.parameters`).
- Adding, removing or reordering alternatives in the question editor (the admin site does it today).

The `#n` numbers refer to the to-do list in [backend/docs/security.md](backend/docs/security.md#to-do).
