-- Tables for the hosted copy. Starts over every time, so it can be run again after new data arrives.
-- It leaves out what the agent never reads, because the free hosted database holds only 1 GB.
SET client_min_messages = warning;
DROP MATERIALIZED VIEW IF EXISTS employer_year_stats;
DROP VIEW IF EXISTS h1b_filings;
DROP TABLE IF EXISTS lca_cases;

\ir 01_schema.sql

-- The same columns that agent/prompts.py hides from the model (HIDDEN_COLUMNS).
ALTER TABLE lca_cases
    DROP CONSTRAINT lca_cases_pkey,
    DROP COLUMN loaded_at,
    DROP COLUMN employer_name_raw,
    DROP COLUMN naics_code,
    DROP COLUMN wage_from,
    DROP COLUMN wage_to,
    DROP COLUMN prevailing_wage,
    DROP COLUMN pw_unit;

DROP INDEX lca_fy_visa_status_idx, lca_employer_key_idx, lca_parent_idx, lca_worksite_idx, lca_soc_idx,
           lca_employer_trgm_idx, lca_job_title_trgm_idx;
