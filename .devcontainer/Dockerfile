# Dev image: Python 3.13 (backend, ingest pipeline) + Node 22 (frontend) + PostgreSQL 17 client.
FROM node:22-bookworm-slim AS node

FROM mcr.microsoft.com/devcontainers/python:1-3.13-bookworm

# Node 22 + npm from the official image (same Debian release), so no extra apt repositories are needed
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && node --version && npm --version

# PostgreSQL client matching the server in docker-compose.yml (postgres:17): Debian's own package is 15, and
# pg_dump refuses to dump a newer server. Keep PG_MAJOR in sync with the db image.
# The base image ships a Yarn apt repository with an expired signing key; Yarn isn't used, so drop it.
ARG PG_MAJOR=17
RUN rm -f /etc/apt/sources.list.d/yarn.list \
 && install -d /usr/share/postgresql-common/pgdg \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
 && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
    > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client-${PG_MAJOR} \
 && rm -rf /var/lib/apt/lists/* \
 && psql --version
