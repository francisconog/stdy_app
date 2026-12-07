-- The app's database user (security #13): it reads and writes rows, nothing else. It owns nothing, can't create or
-- alter tables, can't read files on the server or run programs (a superuser can, through COPY), so an SQL
-- injection, or someone running code in the app, can't reach past the rows. Migrations, dumps and restores run as
-- the database owner (POSTGRES_USER), whose password only the db container, `manage` and `backup` get
-- (deploy/compose.yml).
--
-- Run by deploy/lib.sh (db_roles) inside the db container, as the owner, on every deploy (after the migrations, so
-- new tables are covered) and restore: creating the user, setting its password from .env.<stack> and granting what
-- it needs are all safe to repeat.

\set ON_ERROR_STOP on
\getenv app_user POSTGRES_APP_USER
\getenv app_password POSTGRES_APP_PASSWORD
\getenv owner POSTGRES_USER
\getenv dbname POSTGRES_DB

SELECT format('CREATE ROLE %I', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user') \gexec

ALTER ROLE :"app_user" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'app_password';

-- only the owner and the app connect; nobody creates tables in public but the owner (Postgres 15+ already
-- revokes it from everyone; kept here so it holds whatever the defaults)
REVOKE ALL ON DATABASE :"dbname" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"dbname" TO :"app_user";
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"app_user";

-- the tables there now, and every table the owner's migrations create later
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";

-- Security events (backend/audit/, security #10): the app adds and reads them, never changes or deletes them, so
-- code run in the app can't hide its tracks. prune_events deletes old ones as the owner (deploy/backup.sh).
SELECT format('REVOKE UPDATE, DELETE, TRUNCATE ON audit_event FROM %I', :'app_user')
WHERE to_regclass('public.audit_event') IS NOT NULL \gexec
