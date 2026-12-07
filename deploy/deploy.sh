#!/usr/bin/env bash
# Deploys a tagged version to one stack (backend/docs/deploying.md), run on the server from that stack's clone:
#
#   deploy/deploy.sh staging v2027.01.10
#   deploy/deploy.sh production v2027.01.10     # the same tag, once staging looks right
#
# Builds the images from the tag, dumps the database, stops the app, migrates, starts the new version and waits
# until it's healthy. The app is down from the stop to the health check, usually under 30 s (accepted: ROADMAP,
# "Production stack"), so migrations never need to work with the code they replace. nginx keeps serving the SPA
# meanwhile; the API answers 502 until the app is back.
#
# A failed migration stops here with the app stopped: fix forward with a new tag, or restore the dump printed
# below (backend/docs/deploying.md, "Rolling back").
set -euo pipefail

usage() { echo "usage: $0 staging|production <tag>" >&2; exit 2; }
[[ $# -eq 2 ]] || usage
STACK=$1 REF=$2
[[ $STACK == staging || $STACK == production ]] || usage
export STACK

cd "$(dirname "$0")/.."
ENV_FILE=.env.$STACK
[[ -f $ENV_FILE ]] || { echo "missing $PWD/$ENV_FILE (see deploy/stack.env.example)" >&2; exit 1; }
grep -q "^APP_ENV=$STACK$" "$ENV_FILE" || { echo "$ENV_FILE must say APP_ENV=$STACK" >&2; exit 1; }
[[ -z $(git status --porcelain --untracked-files=no) ]] || { echo "the clone has local changes" >&2; exit 1; }

compose() { docker compose -f deploy/compose.yml -p "stdy-$STACK" --env-file "$ENV_FILE" "$@"; }
step() { printf '\n== %s\n' "$*"; }

step "checking out $REF"
git fetch --quiet --tags origin
git -c advice.detachedHead=false checkout --quiet "refs/tags/$REF" 2>/dev/null || git checkout --quiet "$REF"
git log -1 --format='%h %s'

step "building the images (the app keeps running)"
compose build --pull

step "starting the database"
compose up -d --wait db

step "dumping the database"
mkdir -p backups
DUMP="backups/$STACK-$(date -u +%Y%m%dT%H%M%SZ)-before-$REF.sql.gz"
compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > "$DUMP"
echo "$DUMP ($(du -h "$DUMP" | cut -f1))"

step "stopping the app"
START=$(date +%s)
compose stop app

step "migrating"
compose run --rm --no-deps app python manage.py migrate --noinput

step "starting the new version"
compose up -d --wait --remove-orphans
echo "the app was down for $(( $(date +%s) - START )) s"

step "deployed $REF to $STACK"
compose ps --format 'table {{.Service}}\t{{.Status}}'
