#!/usr/bin/env bash
# Build and run the same container that make deploy publishes, against the hosted database:  make docker
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/cloud_env.sh
docker build --quiet --tag h1b-copilot . > /dev/null
echo "Open http://localhost:8080   (Ctrl+C stops it)"
# "-e NAME" without a value passes the variable on without showing it in the process list.
export GOOGLE_API_KEY=${WEB_GOOGLE_API_KEY:-$GOOGLE_API_KEY} AGENT_RO_PASSWORD=${NEON_RO_PASSWORD:?Run make cloud-db first.}
export DB_HOST=$CLOUD_HOST POSTGRES_DB=$CLOUD_DB
exec docker run --rm --init -it -p 127.0.0.1:8080:8080 --memory 512m \
    -e GOOGLE_API_KEY -e AGENT_RO_PASSWORD -e DB_HOST -e POSTGRES_DB h1b-copilot
