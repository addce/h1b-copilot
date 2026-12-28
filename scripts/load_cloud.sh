#!/usr/bin/env bash
# Copy the local database to the hosted one:  make cloud-db
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/cloud_env.sh

PSQL_BIN=${PSQL_BIN:-docker compose exec -T db psql}
SQL_DIR=${SQL_DIR:-/db}
here()  { $PSQL_BIN -v ON_ERROR_STOP=1 -qAt -U "$POSTGRES_USER" -d "$POSTGRES_DB" "$@"; }
cloud() { $PSQL_BIN -v ON_ERROR_STOP=1 -qAt "$CLOUD_URL" "$@"; }

# The website gets its own random password for its read-only login, not the one used on this computer.
if [ -z "${NEON_RO_PASSWORD:-}" ]; then
    NEON_RO_PASSWORD=$(python3 -c "import secrets; print(secrets.token_hex(24))")
    sed -i '$a\' .env
    echo "NEON_RO_PASSWORD=$NEON_RO_PASSWORD" >> .env
fi

echo "1/4  Creating tables"
cloud -f "$SQL_DIR/cloud_before.sql" < /dev/null
columns=$(cloud -c "SELECT string_agg(attname, ', ' ORDER BY attnum) FROM pg_attribute
                    WHERE attrelid = 'lca_cases'::regclass AND attnum > 0 AND NOT attisdropped" < /dev/null)

echo "2/4  Copying rows (this is the slow part)"
for year in $(here -c "SELECT DISTINCT fiscal_year FROM lca_cases ORDER BY 1" < /dev/null); do
    started=$SECONDS
    here -c "COPY (SELECT $columns FROM lca_cases WHERE fiscal_year = $year ORDER BY soc_code, employer_key) TO STDOUT" < /dev/null \
        | cloud -c "COPY lca_cases ($columns) FROM STDIN"
    echo "     FY$year done in $((SECONDS - started))s"
done

echo "3/4  Building indexes and views"
cloud -f "$SQL_DIR/cloud_after.sql" < /dev/null
cloud -v ro_password="$NEON_RO_PASSWORD" -f "$SQL_DIR/03_readonly_role.sql" < /dev/null

echo "4/4  Comparing both copies"
check="SELECT fiscal_year, count(*), sum(wage_annual_from), count(parent_company), count(pw_wage_level)
       FROM lca_cases GROUP BY 1 ORDER BY 1"
if [ "$(here -c "$check" < /dev/null)" != "$(cloud -c "$check" < /dev/null)" ]; then
    echo "DIFFERENT: the copy is not complete. Run it again." >&2
    exit 1
fi
cloud -c "SELECT 'SAME: ' || to_char(count(*), 'FM9,999,999') || ' rows, ' ||
                 pg_size_pretty(pg_database_size(current_database())) || ' in the cloud' FROM lca_cases" < /dev/null
