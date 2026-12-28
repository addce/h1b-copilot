-- Indexes and views for the hosted copy. Building them after the load is faster.
-- Rows arrive sorted by fiscal_year and soc_code, so most questions read one small part of the table.
CREATE INDEX lca_fy_soc_idx ON lca_cases (fiscal_year, soc_code);
-- Must be the same expression as h1b_filings.company, or Postgres will not use it.
CREATE INDEX lca_company_idx ON lca_cases (COALESCE(parent_company, initcap(employer_key)), fiscal_year);

\ir 02_views.sql

VACUUM ANALYZE lca_cases;
ANALYZE employer_year_stats;
