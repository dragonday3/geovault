#!/bin/sh
# Runtime database role for the API (risk R-15). Idempotent: runs automatically on a new data
# volume (docker-entrypoint-initdb.d) and can be re-run on an existing one:
#   MSYS_NO_PATHCONV=1 docker compose exec -T db sh /docker-entrypoint-initdb.d/25_api_role.sh
#
# geovault_app OWNS the schema and runs migrations (one-shot `migrate` service). An owner can
# always re-grant itself rights, so the API must not connect as it. The API connects as
# geovault_api instead: data access only (migration 0014 sets the grants). It cannot change the
# schema, and on audit_log it may only add and read rows, so a compromised API cannot erase
# its own tracks.
set -eu

: "${GEOVAULT_API_DB_PASSWORD:?GEOVAULT_API_DB_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v api_pw="$GEOVAULT_API_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE geovault_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'geovault_api')\gexec
ALTER ROLE geovault_api PASSWORD :'api_pw';
GRANT CONNECT ON DATABASE :"DBNAME" TO geovault_api;
GRANT USAGE ON SCHEMA public TO geovault_api;
SQL
