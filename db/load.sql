-- Load ONE clean CSV (piped on stdin) into lca_cases.
--   psql -v ON_ERROR_STOP=1 -f db/load.sql < data/clean/xxx.clean.csv
-- Bulk COPY into a temp table, then upsert, all in one transaction:
-- a bad file leaves the table untouched, and re-loading a file is harmless.
-- A case number can appear in several files (e.g. certified in FY2024 Q4, withdrawn in
-- FY2025 Q1); the row with the latest decision_date wins.

\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE lca_staging (LIKE lca_cases INCLUDING DEFAULTS) ON COMMIT DROP;

\copy lca_staging (case_number, fiscal_year, case_status, visa_class, received_date, decision_date, begin_date, end_date, job_title, soc_code, soc_title, full_time, total_worker_positions, new_employment, continued_employment, change_previous_employment, new_concurrent_employment, change_employer, amended_petition, employer_name_raw, employer_key, parent_company, employer_city, employer_state, naics_code, worksite_city, worksite_county, worksite_state, worksite_postal_code, wage_from, wage_to, wage_unit, wage_annual_from, wage_annual_to, wage_flag, prevailing_wage, pw_unit, pw_annual, pw_wage_level, h1b_dependent, willful_violator) FROM pstdin WITH (FORMAT csv, HEADER true)

INSERT INTO lca_cases
SELECT DISTINCT ON (case_number) *
FROM lca_staging
ORDER BY case_number, decision_date DESC NULLS LAST
ON CONFLICT (case_number) DO UPDATE SET
    fiscal_year                = EXCLUDED.fiscal_year,
    case_status                = EXCLUDED.case_status,
    visa_class                 = EXCLUDED.visa_class,
    received_date              = EXCLUDED.received_date,
    decision_date              = EXCLUDED.decision_date,
    begin_date                 = EXCLUDED.begin_date,
    end_date                   = EXCLUDED.end_date,
    job_title                  = EXCLUDED.job_title,
    soc_code                   = EXCLUDED.soc_code,
    soc_title                  = EXCLUDED.soc_title,
    full_time                  = EXCLUDED.full_time,
    total_worker_positions     = EXCLUDED.total_worker_positions,
    new_employment             = EXCLUDED.new_employment,
    continued_employment       = EXCLUDED.continued_employment,
    change_previous_employment = EXCLUDED.change_previous_employment,
    new_concurrent_employment  = EXCLUDED.new_concurrent_employment,
    change_employer            = EXCLUDED.change_employer,
    amended_petition           = EXCLUDED.amended_petition,
    employer_name_raw          = EXCLUDED.employer_name_raw,
    employer_key               = EXCLUDED.employer_key,
    parent_company             = EXCLUDED.parent_company,
    employer_city              = EXCLUDED.employer_city,
    employer_state             = EXCLUDED.employer_state,
    naics_code                 = EXCLUDED.naics_code,
    worksite_city              = EXCLUDED.worksite_city,
    worksite_county            = EXCLUDED.worksite_county,
    worksite_state             = EXCLUDED.worksite_state,
    worksite_postal_code       = EXCLUDED.worksite_postal_code,
    wage_from                  = EXCLUDED.wage_from,
    wage_to                    = EXCLUDED.wage_to,
    wage_unit                  = EXCLUDED.wage_unit,
    wage_annual_from           = EXCLUDED.wage_annual_from,
    wage_annual_to             = EXCLUDED.wage_annual_to,
    wage_flag                  = EXCLUDED.wage_flag,
    prevailing_wage            = EXCLUDED.prevailing_wage,
    pw_unit                    = EXCLUDED.pw_unit,
    pw_annual                  = EXCLUDED.pw_annual,
    pw_wage_level              = EXCLUDED.pw_wage_level,
    h1b_dependent              = EXCLUDED.h1b_dependent,
    willful_violator           = EXCLUDED.willful_violator,
    loaded_at                  = now()
-- Files can be loaded in any order: never let an older decision overwrite a newer one.
WHERE lca_cases.decision_date IS NULL
   OR EXCLUDED.decision_date >= lca_cases.decision_date;

COMMIT;
