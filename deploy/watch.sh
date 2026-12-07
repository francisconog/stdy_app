#!/usr/bin/env bash
# Checks a stack from the server every few minutes and reports to healthchecks.io (security #10;
# backend/docs/deploying.md, "Alerts"). By cron, for production:
#
#   */5 * * * * <user> cd /srv/stdy/production && deploy/watch.sh production >> /srv/stdy/watch.log 2>&1
#
# Pings WATCH_PING_URL (.env.<stack>.owner) when all is well, and <url>/fail with what's wrong otherwise:
# - the site through Caddy, over HTTPS with its certificate checked (an expired certificate counts), at the first
#   host in DJANGO_ALLOWED_HOSTS;
# - the stack's containers running, and the app's health check passing;
# - the server's disk below WATCH_DISK_PERCENT (85 by default): Postgres stops writing on a full disk.
# If the server itself is down, no ping arrives and healthchecks.io e-mails anyway. The app's own alerts (failed
# logins, errors) are e-mails from the app (backend/audit/alerts.py).
set -uo pipefail

[[ $# -eq 1 ]] || { echo "usage: $0 staging|production" >&2; exit 2; }
STACK=$1
cd "$(dirname "$0")/.."
source deploy/lib.sh

value() { grep -E "^$1=" "$2" | tail -1 | cut -d= -f2-; }
PING=$(value WATCH_PING_URL "$OWNER_FILE")
LIMIT=$(value WATCH_DISK_PERCENT "$OWNER_FILE"); LIMIT=${LIMIT:-85}
HOST=$(value DJANGO_ALLOWED_HOSTS "$ENV_FILE" | cut -d, -f1); HOST=${HOST#.}
[[ -n $PING ]] || { echo "WATCH_PING_URL is empty in $OWNER_FILE" >&2; exit 1; }
SCHEME=https PORT=443
[[ $(value DJANGO_HTTPS "$ENV_FILE") == false ]] && SCHEME=http PORT=${WATCH_HTTP_PORT:-80}  # trying it locally

problems=()

# the site from outside the stack, as a browser reaches it (Caddy, TLS, nginx, the app, the database)
if ! err=$(curl -fsS -m 10 -o /dev/null --resolve "$HOST:$PORT:127.0.0.1" "$SCHEME://$HOST:$PORT/api/health" 2>&1); then
    problems+=("the site: $err")
fi

# each service running, and healthy where it has a health check (db, app)
for service in db app web; do
    state=$(compose ps --format '{{.State}} {{.Health}}' "$service" 2>/dev/null)
    [[ $state == running* && $state != *unhealthy ]] || problems+=("$service: ${state:-not running}")
done

used=$(df --output=pcent / | tail -1 | tr -dc '0-9')
(( used < LIMIT )) || problems+=("disk ${used}% full (limit ${LIMIT}%)")

if (( ${#problems[@]} )); then
    report=$(printf '%s\n' "${problems[@]}" | sort -u)
    echo "$(date -u '+%F %T') $STACK: $report"
    curl -fsS -m 10 --retry 3 -o /dev/null --data-raw "$report" "$PING/fail"
    exit 1
fi
curl -fsS -m 10 --retry 3 -o /dev/null "$PING"
