#!/usr/bin/env bash
# Run all golden questions against the hosted database, with the website's login:  make cloud-golden
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/cloud_env.sh
export DB_HOST=$CLOUD_HOST DB_PORT=5432 POSTGRES_DB=$CLOUD_DB AGENT_RO_PASSWORD=${NEON_RO_PASSWORD:?Run make cloud-db first.}
export DB_HOST=${TEST_DB_HOST:-$DB_HOST} DB_PORT=${TEST_DB_PORT:-$DB_PORT}
for set in seed heldout; do
    started=$SECONDS
    "$PY" -m eval.run_golden --set $set | tail -1
    echo "$set questions took $((SECONDS - started))s"
done
