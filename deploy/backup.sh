#!/usr/bin/env bash
# Backs up one stack, encrypted, to S3 (deploy/backup/run.sh; backend/docs/deploying.md), then prunes old
# security events. Run nightly for production by cron on the server, from that stack's clone:
#
#   30 6 * * * <user> cd /srv/stdy/production && deploy/backup.sh production >> /srv/stdy/backup.log 2>&1
#
# The app keeps running: pg_dump reads a consistent snapshot.
set -euo pipefail

[[ $# -eq 1 ]] || { echo "usage: $0 staging|production" >&2; exit 2; }
STACK=$1
cd "$(dirname "$0")/.."
source deploy/lib.sh

echo "$(date -u '+%F %T') backing up $STACK"
compose run --rm --no-deps -T backup
# security events older than six months go (backend/audit/), as the owner: the app's user can't delete them
compose run --rm --no-deps -T manage python manage.py prune_events
echo "$(date -u '+%F %T') done"
