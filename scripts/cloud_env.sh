# Sourced by the other scripts. Reads NEON_URL and NEON_RO_PASSWORD, which make passes on from .env.
if [ -z "${NEON_URL:-}" ]; then
    echo "NEON_URL is not set. Add it to .env." >&2
    exit 1
fi
CLOUD_URL=${NEON_URL/-pooler./.}          # loading needs the direct address, not the connection pooler
CLOUD_HOST=$(sed -E 's#.*@([^/:?]+).*#\1#' <<< "$NEON_URL")
CLOUD_DB=$(sed -E 's#.*@[^/]+/([^?]+).*#\1#' <<< "$NEON_URL")
