#!/usr/bin/env bash
# Local-only cluster. Never use inherited server coordinates or application URLs.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'if [ -f "$work/db/postmaster.pid" ]; then pg_ctl -D "$work/db" -m fast -w stop; fi; rm -rf -- "$work"' EXIT
unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS PGDATABASE PGPASSFILE
export PGHOST=127.0.0.1 PGUSER=regression PGPORT=55457
PGPASSWORD=$(python -c "import secrets; print(secrets.token_hex(32))")
export PGPASSWORD
printf "%s\n" "$PGPASSWORD" >"$work/pw"
initdb -D "$work/db" -U regression --auth=scram-sha-256 --pwfile="$work/pw" --locale=C -E UTF8 >/dev/null
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -p $PGPORT -c unix_socket_directories=''" -l "$work/log" -w start || { cat "$work/log"; exit 1; }
psql -X -v ON_ERROR_STOP=1 -d postgres <<'SQL'
\getenv pw PGPASSWORD
CREATE ROLE books_owner LOGIN PASSWORD :'pw';
CREATE ROLE books_api LOGIN PASSWORD :'pw';
SQL
createdb -O books_owner books_tmp
createdb -O books_owner rollback_tmp
createdb -O books_owner other_tmp
psql -X -v ON_ERROR_STOP=1 -d other_tmp -c 'CREATE TABLE unrelated (id integer)'
export ACCOUNTING_TEST_CLUSTER="$work"
python -m unittest discover -s tests -v
