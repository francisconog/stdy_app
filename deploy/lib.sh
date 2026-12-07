# Shared by deploy.sh, backup.sh, restore.sh and watch.sh (backend/docs/deploying.md): sourced with STACK set, from the root
# of that stack's clone. Not run on its own.

[[ $STACK == staging || $STACK == production ]] || { echo "the stack is staging or production" >&2; exit 2; }
export STACK

# .env.<stack>: what the app sees (Django's settings, the app's database password).
# .env.<stack>.owner: what it doesn't: the database owner's password and the backup's keys, given only to the db
# container, `manage` and `backup` (deploy/compose.yml).
ENV_FILE=.env.$STACK
OWNER_FILE=.env.$STACK.owner
for f in "$ENV_FILE" "$OWNER_FILE"; do
    [[ -f $f ]] || { echo "missing $PWD/$f (see deploy/stack.env.example, deploy/owner.env.example)" >&2; exit 1; }
done
grep -q "^APP_ENV=$STACK$" "$ENV_FILE" || { echo "$ENV_FILE must say APP_ENV=$STACK" >&2; exit 1; }

compose() {
    docker compose -f deploy/compose.yml -p "stdy-$STACK" --env-file "$ENV_FILE" --env-file "$OWNER_FILE" "$@"
}
step() { printf '\n== %s\n' "$*"; }

# The app's database user and its rights (deploy/db/app-role.sql); the database must be up.
db_roles() {
    compose exec -T db sh -c 'psql -q -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < deploy/db/app-role.sql
}
