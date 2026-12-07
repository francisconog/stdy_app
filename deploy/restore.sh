#!/usr/bin/env bash
# Replaces a stack's database, and optionally its files, with a backup (backend/docs/deploying.md, "Restoring"),
# run on the server from that stack's clone:
#
#   deploy/restore.sh production db.dump files.tar      # a nightly backup, decrypted on your machine and copied here
#   deploy/restore.sh production backups/production-20270110T120000Z-before-v2027.01.10.sql.gz   # deploy.sh's dump
#
# Stops the app, recreates the database from the dump (as the owner), gives the app's user its rights again,
# replaces the media and data volumes with the archive's when one is given, then starts the app. What changed
# since the backup is lost, so it asks first.
set -euo pipefail

usage() { echo "usage: $0 staging|production <db.dump or .sql.gz> [files.tar]" >&2; exit 2; }
[[ $# -eq 2 || $# -eq 3 ]] || usage
STACK=$1 DB=$2 FILES=${3:-}
for f in "$DB" ${FILES:+"$FILES"}; do [[ -f $f ]] || { echo "no file $f" >&2; exit 1; }; done
DB=$(realpath "$DB")
[[ -z $FILES ]] || FILES=$(realpath "$FILES")
cd "$(dirname "$0")/.."
source deploy/lib.sh

echo "This replaces $STACK's database${FILES:+ and its files (figures, logos, uploaded decks)} with the backup's."
echo "Whatever changed since the backup was made is lost."
read -r -p "Type $STACK to go on: " answer
[[ $answer == "$STACK" ]] || { echo "nothing changed"; exit 1; }

step "stopping the app"
compose up -d --wait db
compose stop app

step "recreating the database"
compose exec -T db sh -c 'dropdb --force -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
case $DB in
    *.sql.gz)  # deploy.sh's plain SQL dump
        gunzip -c "$DB" | compose exec -T db sh -c 'psql -q -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null ;;
    *)  # a nightly backup's db.dump (custom format)
        compose exec -T db sh -c 'pg_restore --no-owner --no-acl --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$DB" ;;
esac

step "the app's database user"
db_roles

if [[ -n $FILES ]]; then
    step "replacing the files"
    compose run --rm --no-deps -T --user root --entrypoint sh manage \
        -c 'find /srv/media /srv/data -mindepth 1 -delete && tar -C /srv -xf -' < "$FILES"
fi

step "starting the app"
compose up -d --wait
compose ps --format 'table {{.Service}}\t{{.Status}}'
