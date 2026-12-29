#!/usr/bin/env bash
# Fresh local PostgreSQL cluster, dedicated Redis instance and repository Java worker.
# Use an isolated development environment without production .env files.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$PWD
export PYTHONPATH="$root/products/hardware/backend/src:$root/products/developer/backend/src:$root/products/customer_operations/backend/src:$root/products/operations/backend/src:$root/products/mail_operations/backend/src:$root/products/domains/backend/src:$root/products/hosting/backend/src:$root/products/business_documents/engine/src:$root/products/billing/backend/src:$root/products/security/backend/src:$root/products/identity/backend/src:$root/shared/backend/src:$root/products/imail/backend/src:$root/products/office/backend/src${PYTHONPATH:+:$PYTHONPATH}"
work=$(mktemp -d)
report="$work/backend.xml"
cleanup() {
  if [[ -n ${worker:-} ]]; then kill "$worker" 2>/dev/null || true; fi
  if [[ -n ${redis:-} ]]; then kill "$redis" 2>/dev/null || true; fi
  if [[ -f "$work/db/postmaster.pid" ]]; then pg_ctl -D "$work/db" -m fast stop; fi
  echo "Test logs and database retained for inspection in $work"
}
trap cleanup EXIT
for cmd in initdb pg_ctl javac java redis-server python alembic curl; do
  command -v "$cmd" >/dev/null
done
export ENVIRONMENT=test PLATFORM_MODE=bootstrap
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export DATABASE_URL=postgresql+psycopg://regression@127.0.0.1:55433/postgres
export REDIS_URL=redis://127.0.0.1:16379/0 RSPAMD_REDIS_URL=redis://127.0.0.1:16379/1
export DRAFT_TEST_REDIS_URL=redis://127.0.0.1:16379/2
export NAMESERVER_1=ns1.ithute.co.ls NAMESERVER_2=ns2.ithute.co.ls
export ITHUTE_JAVA_WORKER_URL=http://127.0.0.1:8080
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export IMAIL_IPAY_ENABLED=0 IMAIL_REMINDERS_START=""
initdb -D "$work/db" -U regression --auth=trust >/dev/null
pg_ctl -D "$work/db" -l "$work/postgres.log" -o "-h 127.0.0.1 -p 55433 -c unix_socket_directories=''" -w start
redis-server --bind 127.0.0.1 --port 16379 --save '' --appendonly no --dir "$work" >"$work/redis.log" 2>&1 &
redis=$!
find engines/java-worker/src -name '*.java' -print0 | xargs -0 javac --release 21 --add-modules jdk.httpserver -d "$work/classes"
java --add-modules jdk.httpserver -cp "$work/classes" com.ithute.engine.Main >"$work/java.log" 2>&1 &
worker=$!
cd apps/backend
alembic upgrade head
kill -0 "$worker"
kill -0 "$redis"
curl -fsS "$ITHUTE_JAVA_WORKER_URL/healthz" | grep -q '"engine":"java"'
python -c 'import os,redis; assert redis.Redis.from_url(os.environ["REDIS_URL"]).ping()'
status=0
python -m pytest -q --tb=short --junitxml="$report" || status=$?
python "$root/scripts/regression/compare.py" "$report"
python "$root/scripts/regression/accounting.py" "$report"
exit "$status"
