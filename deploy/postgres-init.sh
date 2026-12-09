#!/bin/sh
set -eu

# The official image runs this once for a new database volume.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set ON_ERROR_STOP=1 --set app_password="$CONVERTHUB_DB_PASSWORD" <<'SQL'
CREATE ROLE converthub LOGIN PASSWORD :'app_password';
REVOKE ALL ON DATABASE converthub FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE converthub TO converthub;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO converthub;
SQL
