# Deploying

How staging and production run on the server, and how a version reaches them. The shape and its reasons are in
[architecture.md](architecture.md#staging-and-production-planned) and the ROADMAP's "Production stack" decision;
the settings each environment turns on are in [environments.md](environments.md).

Not deployed yet: the server and Amanda's domain come first (ROADMAP, "Hosting and domains").

## The pieces (`deploy/`)

| File | What |
|---|---|
| `edge/compose.yml`, `edge/Caddyfile` | Caddy on ports 80 and 443, one for the whole server: TLS for every host, routed by host name to a stack's nginx. Hosts in `edge/.env` ([`edge/env.example`](../../deploy/edge/env.example)) |
| `compose.yml` | One stack (production or staging): `db` (Postgres), `app` (Django on gunicorn), `web` (nginx). Nothing published on the host; `web` joins the `edge` network as `<stack>-web`. Two one-off containers: `manage` (Django as the database owner: migrations) and `backup` |
| `Dockerfile` (+ `Dockerfile.dockerignore`) | The `app`, `web` and `backup` images, built from the repository root. Never sees `backend/data/` or `.env` files |
| `nginx/*.template` | The stack's nginx: the SPA, `/static/`, figures and logos through `/protected-media/` (internal), upload limits, the content security policy |
| `gunicorn.conf.py` | Workers (`GUNICORN_WORKERS`), the 120 s timeout |
| `healthcheck.py` | The app container's health check (`/api/health`, addressed to the first allowed host) |
| `db/app-role.sql` | The app's database user: rows only (no tables, no files, no programs); set up on every deploy and restore |
| `deploy.sh` | Deploys a tag to a stack |
| `backup.sh`, `backup/run.sh` | The nightly encrypted backup to S3; then old security events are pruned |
| `watch.sh` | Every 5 minutes: the site, the containers, the disk, reported to healthchecks.io |
| `backup/iam-policy.json`, `backup/lifecycle.json` | The S3 key that can only add files; how long backups are kept |
| `restore.sh` | Replaces a stack's database, and its files, with a backup or `deploy.sh`'s dump |
| `lib.sh` | What `deploy.sh`, `backup.sh`, `restore.sh` and `watch.sh` share: the env files, `compose`, the database user |
| `stack.env.example` | What the app sees, copied to `.env.<stack>` |
| `owner.env.example` | What the app doesn't: the database owner's password, the backup's keys, `watch.sh`'s ping URL; copied to `.env.<stack>.owner` |

## Setting up the server (once)

1. A Lightsail instance (Ubuntu LTS, 2 GB, São Paulo) with a static IP; its firewall open on TCP 22, 80 and 443, and UDP 443 (HTTP/3).
2. Docker Engine with the Compose plugin; a 2 GB swap file (a deck upload or an image build can briefly need
   more memory than the stacks leave free on the 2 GB server).
3. A clone of the repository per stack, with a read-only deploy key: `/srv/stdy/production` and
   `/srv/stdy/staging`. In each, two files, `chmod 600`:
   - `.env.<stack>` from [`deploy/stack.env.example`](../../deploy/stack.env.example), what the app sees:
     production enforces the content security policy and keeps HSTS; staging has `APP_ENV=staging`,
     `DJANGO_HSTS_SECONDS=0`, `CSP_HEADER=Content-Security-Policy-Report-Only` and one worker;
   - `.env.<stack>.owner` from [`deploy/owner.env.example`](../../deploy/owner.env.example), what it doesn't: the
     database owner's password, `watch.sh`'s settings and, on production, the backup's keys (below).

   The app connects as its own user, which reads and writes rows and nothing else (`deploy/db/app-role.sql`,
   security #13); migrations run as the owner.
4. DNS: each host (Amanda's domain, `staging.<her domain>`) pointing at the static IP.
5. The edge, from the production clone: `deploy/edge/.env` from `env.example`, then
   `docker compose -f deploy/edge/compose.yml up -d`. Caddy gets each host's certificate when it starts (the DNS of step 4 must already point at the server).
6. The first deploy of each stack (below), then an admin account, from the stack's clone:
   `STACK=production docker compose -f deploy/compose.yml -p stdy-production --env-file .env.production --env-file .env.production.owner exec app python manage.py createsuperuser`.
   Compose needs `STACK` and both env files, as `deploy/lib.sh` gives them; `...` below stands for all of it before
   `exec`. Before inviting anyone: `... exec app python manage.py check --deploy`.
7. Backups for production, then alerts (next sections).

## Backups

Every night production's database and both volumes (figures and logos; uploaded decks) go to an S3 bucket in São
Paulo, encrypted on the server with [age](https://age-encryption.org) public keys. The private keys are never on
the server, so it can't read its own backups, and its S3 key can only add files: someone who takes the server can
neither read old backups nor delete them. Kept 30 days, plus the 1st of each month for a year
(`deploy/backup/lifecycle.json`). Staging isn't backed up: it holds test accounts and a copy of production's
content.

Once, on your machine:

1. **Two age key pairs**, kept apart (say, the password manager and a printed copy): `age-keygen -o backup-1.key`
   (on Windows, `winget install FiloSottile.age`). Either one opens the backups; losing both loses them.
2. **The bucket**, with the AWS CLI as an administrator of the account (the bucket's name is global; public access
   is blocked and objects are encrypted at rest by default):

   ```bash
   B=<bucket name>
   aws s3api create-bucket --bucket $B --region sa-east-1 --create-bucket-configuration LocationConstraint=sa-east-1
   aws s3api put-bucket-versioning --bucket $B --versioning-configuration Status=Enabled
   aws s3api put-bucket-lifecycle-configuration --bucket $B --lifecycle-configuration file://deploy/backup/lifecycle.json
   ```

   Versioning keeps a file the server's key overwrote for another 30 days.
3. **The server's key**: an IAM user that can only add files to that bucket.

   ```bash
   aws iam create-user --user-name stdy-backup
   sed "s/BUCKET/$B/" deploy/backup/iam-policy.json > policy.json
   aws iam put-user-policy --user-name stdy-backup --policy-name add-backups --policy-document file://policy.json
   aws iam create-access-key --user-name stdy-backup
   ```

4. **A check on [healthchecks.io](https://healthchecks.io)** (free): period 1 day, grace 2 hours, e-mail alerts.
   The script pings it when a backup starts, ends or fails; a night without a ping sends the e-mail too.

On the server:

5. In production's `.env.production.owner`: `BACKUP_BUCKET`, the access key, both public keys
   (`BACKUP_AGE_RECIPIENTS`, separated by a space) and `BACKUP_PING_URL`.
6. A first backup by hand, and a check that the key can't read the bucket:

   ```bash
   cd /srv/stdy/production && deploy/backup.sh production
   ```

   Then, with the server's key, `aws s3 ls s3://<bucket>/` must answer AccessDenied.
7. The nightly run, `/etc/cron.d/stdy-backup` (03:30 in São Paulo; the server runs on UTC):

   ```
   30 6 * * * <deploying user> cd /srv/stdy/production && deploy/backup.sh production >> /srv/stdy/backup.log 2>&1
   ```

Then a restore drill: a real backup restored into a stack on this machine ("Trying the stacks on this machine"),
removed afterwards, so the first restore isn't during an emergency. Again every few months.

## Alerts

Two kinds, both ending in an e-mail to you:

- **From the app** (`backend/audit/alerts.py`), through Amazon SES: 20 failed logins from one address or 10 on one
  account within 15 minutes, a login refused for too many attempts, an account made admin, and server errors and suspicious
  requests (`django.security`, e.g. a disallowed host; the method, path, account id and traceback; no headers, cookies or body). Each at most once an hour per address,
  account or error; an account made admin every time.
- **From the server** (`deploy/watch.sh` every 5 minutes, and the nightly backup), through healthchecks.io: the site
  through Caddy over HTTPS (an expired certificate counts), the containers, the disk. If the server is down, the
  pings stop and healthchecks.io e-mails anyway.

Every security event (logins and failures, refused attempts, access given or revoked, uploads and versions, set-password
links, password, e-mail, role and brand changes, alerts sent) is in
the admin, Security events, for six months; the alerts link there. Container logs: `... logs app` (the command
of "Setting up the server", step 6; 5 × 10 MB kept per container).

Once, when a domain exists (Amanda's or the platform's):

1. **SES in São Paulo (sa-east-1)**: verify the domain (the DKIM records it gives, in the domain's DNS) and your own
   address. A new SES account sends only to verified addresses (its sandbox), which is enough for alerts; set-password
   links to students (sent today) and sign-up (#8) need production access, requested in the SES console, before
   inviting anyone.
2. **SMTP credentials** in SES (an IAM user of their own, separate from the backup's key), then in
   `.env.production`: `DJANGO_EMAIL_USER`, `DJANGO_EMAIL_PASSWORD`, `DJANGO_EMAIL_FROM` (an address on the verified
   domain) and `DJANGO_ALERT_EMAILS`; restart the app (`deploy.sh` with the running tag). Try it:
   `... exec app python manage.py sendtestemail --admins`.
3. **A second healthchecks.io check** for the server: period 5 minutes, grace 10 minutes; its URL as
   `WATCH_PING_URL` in `.env.production.owner`. Then `/etc/cron.d/stdy-watch`:

   ```
   */5 * * * * <deploying user> cd /srv/stdy/production && deploy/watch.sh production >> /srv/stdy/watch.log 2>&1
   ```

## Restoring a backup

1. On your machine, with your own AWS credentials (the server's can't read): download a backup (`monthly/`
   instead of `daily/` for one taken on the 1st of a month) and decrypt it.

   ```bash
   aws s3 cp --recursive s3://<bucket>/daily/production/<time>/ .
   age -d -i backup-1.key -o db.dump db.dump.age
   age -d -i backup-1.key -o files.tar files.tar.age
   ```

2. Copy `db.dump` and `files.tar` to the server (`scp`), then:

   ```bash
   cd /srv/stdy/production && deploy/restore.sh production ~/db.dump ~/files.tar
   ```

   It asks for the stack's name, stops the app, recreates the database, gives the app's user its rights again,
   replaces both volumes and starts the app. Without `files.tar` only the database is replaced.
3. Delete the decrypted files, here and on the server: they hold personal data.

## Deploying a version

1. Tag the commit on `main` and push the tag (`git tag v2027.01.10`, `git push origin v2027.01.10`).
2. On the server, staging first:

   ```bash
   cd /srv/stdy/staging && deploy/deploy.sh staging v2027.01.10
   ```

   Then try it on `staging.<Amanda's domain>`: the browser's console shows what the content security policy
   would block (Report-Only on staging).
3. The same tag on production, at a quiet hour:

   ```bash
   cd /srv/stdy/production && deploy/deploy.sh production v2027.01.10
   ```

`deploy.sh` builds the images (app, web, backup) from the tag while the old version keeps running, dumps the database to
`backups/` in the clone, stops the app, migrates, starts the new version and waits for its health check. The
app is down from the stop to the health check, usually under 30 s; nginx keeps serving the SPA meanwhile, and
the API answers 502. Migrations therefore never need to work with the code they replace.

The dumps in `backups/` hold personal data and stay on the server; the nightly backups cover the same data off
it, so old dumps can go.

## A new brand's domain

1. DNS for the domain, pointing at the server.
2. The domain in the stack's `DJANGO_ALLOWED_HOSTS` (`.env.<stack>`, comma-separated) and in `deploy/edge/.env`
   (separated by ", ": Caddy refuses a comma without a space).
3. `docker compose -f deploy/edge/compose.yml up -d --force-recreate` (Caddy takes the new hosts and gets the
   certificate), and the stack's app restarted with its new variables (`deploy.sh` with the running tag).
4. The brand in the admin, with that host.

## Rolling back

- **The new version misbehaves, no migration or only additive ones:** `deploy.sh` with the previous tag.
- **A migration the old code can't run with:** restore the dump `deploy.sh` printed, then deploy the previous
  tag (the new version runs against the old database for the minute in between):

  ```bash
  deploy/restore.sh production backups/<dump>.sql.gz
  deploy/deploy.sh production <previous tag>
  ```

  Answers given between the deploy and the restore are lost: prefer fixing forward with a new tag.

## Trying the stacks on this machine

The same files run locally over plain HTTP, without certificates:

- a clean clone with a tag (`deploy.sh` refuses local changes), and `.env.staging` with `APP_ENV=staging`,
  `DJANGO_HTTPS=false`, `DJANGO_ALLOWED_HOSTS=staging.localhost,amanda.localhost`, `DJANGO_HSTS_SECONDS=0`, plus
  `.env.staging.owner`;
- `deploy/edge/.env` with `http://` hosts and other ports (the commented lines in `env.example`: both
  `.localhost` hosts under `STAGING_HOSTS`), so Caddy serves http://amanda.localhost:8088;
- `deploy/deploy.sh staging <tag>`.

`*.localhost` reaches this machine in every browser, so brands work as in development.

Backups and restores locally: any S3-compatible server on the stack's network as `BACKUP_S3_ENDPOINT` (e.g.
SeaweedFS, `weed server -s3`, connected to `stdy-staging_default`), age keys made for the trial, then
`deploy/backup.sh staging` and `deploy/restore.sh staging ...`. A local S3 doesn't check IAM policies: the
server's key is checked against the real bucket (Backups, step 6).

## Not covered yet

Copying `backend/data/` off the development machine (#1) is separate: it never reaches the server. Before March: how long parsing Amanda's largest deck takes on staging, which sets gunicorn's timeout and
whether the background worker (#12) comes first.
