import pytest

from agent.sql_guard import UnsafeSQL, check_sql, limit_rows


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM h1b_filings WHERE fiscal_year = 2026;",
    "WITH t AS (SELECT company, count(*) AS n FROM h1b_filings GROUP BY 1) SELECT * FROM t ORDER BY n DESC LIMIT 5",
    "SELECT round(percentile_cont(0.5) WITHIN GROUP (ORDER BY wage_annual_from)::numeric, 0) FROM public.lca_cases",
    "SELECT company FROM h1b_filings UNION SELECT company FROM employer_year_stats",
    "SELECT to_char(decision_date, 'YYYY-MM') FROM h1b_filings -- a trailing comment",
])
def test_allows_normal_queries(sql):
    assert check_sql(sql)


@pytest.mark.parametrize("sql", [
    "",
    "hello there",
    "DROP TABLE lca_cases",
    "DELETE FROM lca_cases",
    "UPDATE lca_cases SET wage_from = 1",
    "SELECT 1; DROP TABLE lca_cases",
    "SET statement_timeout = 0",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT pg_sleep(100)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT * FROM pg_shadow",
    "SELECT * FROM information_schema.tables",
    "SELECT * INTO copy_table FROM lca_cases",
    "WITH d AS (DELETE FROM lca_cases RETURNING *) SELECT * FROM d",
    "SELECT * FROM lca_cases FOR UPDATE",
    "COPY lca_cases TO '/tmp/x'",
    "SELECT * FROM h1b_filings WHERE company IN (SELECT usename FROM pg_user)",
])
def test_blocks_everything_else(sql):
    with pytest.raises(UnsafeSQL):
        check_sql(sql)


def test_removes_trailing_semicolon_and_caps_rows():
    assert check_sql("SELECT 1 AS a FROM h1b_filings ; ") == "SELECT 1 AS a FROM h1b_filings"
    assert limit_rows("SELECT 1 -- note", 10) == "SELECT * FROM (\nSELECT 1 -- note\n) AS agent_query LIMIT 11"
