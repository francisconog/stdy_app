#!/bin/sh
# The nightly backup, inside the `backup` container (deploy/compose.yml), started by deploy/backup.sh: the database
# (pg_dump, custom format) and the media and data volumes (tar), each encrypted with age to BACKUP_AGE_RECIPIENTS
# and streamed to S3 as it's made, so nothing unencrypted touches a disk and the server can't read its own backups.
#
#   s3://<bucket>/daily/<stack>/<time>/db.dump.age, files.tar.age      kept 30 days
#   s3://<bucket>/monthly/<stack>/<time>/...                           the 1st of each month, kept a year
#
# The bucket's lifecycle rules (deploy/backup/lifecycle.json) remove old ones; this key can only add files
# (deploy/backup/iam-policy.json). Restoring: backend/docs/deploying.md, deploy/restore.sh.
set -eu
set -o pipefail

ping() { [ -z "${BACKUP_PING_URL:-}" ] || curl -fsS -m 10 --retry 3 -o /dev/null "$BACKUP_PING_URL$1" || true; }
ok=
trap '[ -n "$ok" ] || ping /fail' EXIT

for v in STACK BACKUP_BUCKET BACKUP_AGE_RECIPIENTS AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY PGPASSWORD; do
    eval "[ -n \"\${$v:-}\" ]" || { echo "$v is empty (.env.$STACK.owner, deploy/owner.env.example)" >&2; exit 1; }
done
ping /start

# age's arguments: -r <key> for each public key
set --
for key in $BACKUP_AGE_RECIPIENTS; do set -- "$@" -r "$key"; done

kind=daily
[ "$(date -u +%d)" = 01 ] && kind=monthly
dest="s3://$BACKUP_BUCKET/$kind/$STACK/$(date -u +%Y%m%dT%H%M%SZ)"

# stdin to S3, in parts as it comes (no temporary file)
put() { aws s3 cp --only-show-errors ${BACKUP_S3_ENDPOINT:+--endpoint-url "$BACKUP_S3_ENDPOINT"} - "$1"; }

started=$(date +%s)
echo "$dest/db.dump.age"
pg_dump --format=custom | age "$@" | put "$dest/db.dump.age"
echo "$dest/files.tar.age"
tar -C /srv -cf - media data | age "$@" | put "$dest/files.tar.age"

ok=1
ping ""
echo "backed up $STACK in $(( $(date +%s) - started )) s"
