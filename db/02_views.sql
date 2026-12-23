-- Views the agent (and you) should query first. Safe to run more than once.

-- Certified H-1B LCAs only, with one readable company column.
CREATE OR REPLACE VIEW h1b_filings AS
SELECT
    COALESCE(parent_company, initcap(employer_key)) AS company,
    *
FROM lca_cases
WHERE visa_class = 'H-1B'
  AND case_status = 'certified';

COMMENT ON VIEW h1b_filings IS 'Certified H-1B LCAs. company = parent_company when known, else the cleaned employer name. Use this view for "which companies sponsor H-1B" questions.';

-- Pre-aggregated stats per company and fiscal year. Refresh after each load (db/refresh.sql).
CREATE MATERIALIZED VIEW IF NOT EXISTS employer_year_stats AS
SELECT
    company,
    fiscal_year,
    count(*)                                         AS lca_count,
    sum(total_worker_positions)                      AS worker_positions,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY wage_annual_from)
        FILTER (WHERE wage_flag = 'ok')              AS median_annual_wage,
    count(*) FILTER (WHERE pw_wage_level = 1)        AS level_1_count,
    count(*) FILTER (WHERE pw_wage_level = 2)        AS level_2_count,
    count(*) FILTER (WHERE pw_wage_level = 3)        AS level_3_count,
    count(*) FILTER (WHERE pw_wage_level = 4)        AS level_4_count
FROM h1b_filings
GROUP BY company, fiscal_year;

CREATE UNIQUE INDEX IF NOT EXISTS employer_year_stats_pk ON employer_year_stats (company, fiscal_year);

COMMENT ON MATERIALIZED VIEW employer_year_stats IS 'Per company and fiscal year: number of certified H-1B LCAs, workers requested, median yearly offered wage (wage_flag = ok only) and counts by prevailing wage level.';
