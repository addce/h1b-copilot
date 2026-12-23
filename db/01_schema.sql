-- Week 1 schema: one wide, denormalized table.
-- Wide tables are easier for an LLM to write correct SQL against than many joins.
-- Safe to run more than once.

CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- fuzzy matching on company names / job titles

CREATE TABLE IF NOT EXISTS lca_cases (
    case_number                 text PRIMARY KEY,
    fiscal_year                 smallint NOT NULL,
    case_status                 text NOT NULL
        CHECK (case_status IN ('certified', 'certified_withdrawn', 'denied', 'withdrawn')),
    visa_class                  text,
    received_date               date,
    decision_date               date,
    begin_date                  date,
    end_date                    date,
    job_title                   text,
    soc_code                    text,
    soc_title                   text,
    full_time                   boolean,
    total_worker_positions      integer,
    new_employment              integer,
    continued_employment        integer,
    change_previous_employment  integer,
    new_concurrent_employment   integer,
    change_employer             integer,
    amended_petition            integer,
    employer_name_raw           text NOT NULL,
    employer_key                text NOT NULL,
    parent_company              text,
    employer_city               text,
    employer_state              text,
    naics_code                  text,
    worksite_city               text,
    worksite_county             text,
    worksite_state              char(2),
    worksite_postal_code        text,
    wage_from                   numeric(14, 2),
    wage_to                     numeric(14, 2),
    wage_unit                   text CHECK (wage_unit IN ('hour', 'week', 'biweekly', 'month', 'year')),
    wage_annual_from            numeric(14, 2),
    wage_annual_to              numeric(14, 2),
    wage_flag                   text NOT NULL
        CHECK (wage_flag IN ('ok', 'missing', 'unit_mismatch', 'out_of_range')),
    prevailing_wage             numeric(14, 2),
    pw_unit                     text CHECK (pw_unit IN ('hour', 'week', 'biweekly', 'month', 'year')),
    pw_annual                   numeric(14, 2),
    pw_wage_level               smallint CHECK (pw_wage_level BETWEEN 1 AND 4),
    h1b_dependent               boolean,
    willful_violator            boolean,
    loaded_at                   timestamptz NOT NULL DEFAULT now()
);

-- Column comments double as schema documentation for the text-to-SQL prompt in week 2.
COMMENT ON TABLE  lca_cases IS 'One row per Labor Condition Application (LCA) from the DOL OFLC public disclosure files. An LCA is filed before an H-1B petition; it is not a visa approval.';
COMMENT ON COLUMN lca_cases.fiscal_year IS 'US federal fiscal year of the DOL decision (FY2025 = Oct 1 2024 - Sep 30 2025).';
COMMENT ON COLUMN lca_cases.case_status IS 'certified | certified_withdrawn | denied | withdrawn. Use certified for "filed and approved by DOL".';
COMMENT ON COLUMN lca_cases.visa_class IS 'H-1B, E-3 Australian, H-1B1 Chile or H-1B1 Singapore.';
COMMENT ON COLUMN lca_cases.soc_code IS 'Standard Occupational Classification, e.g. 15-1252 Software Developers, 15-2051 Data Scientists, 15-1211 Computer Systems Analysts.';
COMMENT ON COLUMN lca_cases.employer_name_raw IS 'Employer name exactly as filed (trimmed).';
COMMENT ON COLUMN lca_cases.employer_key IS 'Upper-case employer name with punctuation and legal suffixes (INC, LLC, CORP...) removed. Groups spelling variants of one legal entity.';
COMMENT ON COLUMN lca_cases.parent_company IS 'Brand name from data/employer_aliases.csv (e.g. Amazon covers AMAZON COM SERVICES and AMAZON WEB SERVICES). NULL when no alias rule matched.';
COMMENT ON COLUMN lca_cases.worksite_city IS 'City of the FIRST worksite only, title case (e.g. Seattle). Additional worksites are in a separate DOL file and are not loaded.';
COMMENT ON COLUMN lca_cases.worksite_state IS 'Two-letter state code of the first worksite, e.g. WA.';
COMMENT ON COLUMN lca_cases.wage_unit IS 'Unit of the offered wage: hour | week | biweekly | month | year.';
COMMENT ON COLUMN lca_cases.wage_annual_from IS 'Offered wage (lower bound) converted to a yearly amount in USD (hour x 2080, week x 52, biweekly x 26, month x 12).';
COMMENT ON COLUMN lca_cases.wage_annual_to IS 'Offered wage upper bound per year in USD; often NULL when a single wage was offered.';
COMMENT ON COLUMN lca_cases.wage_flag IS 'ok | missing | unit_mismatch | out_of_range. Filter wage_flag = ''ok'' before any wage statistics.';
COMMENT ON COLUMN lca_cases.pw_annual IS 'Prevailing wage converted to a yearly amount in USD.';
COMMENT ON COLUMN lca_cases.pw_wage_level IS 'DOL prevailing wage level 1-4 (I-IV). NULL when the employer used another wage source (survey, CBA...). Level drives H-1B lottery weight from FY2027.';
COMMENT ON COLUMN lca_cases.total_worker_positions IS 'Number of workers requested on this LCA.';
COMMENT ON COLUMN lca_cases.new_employment IS 'Workers requested for new employment (not extensions or transfers).';

CREATE INDEX IF NOT EXISTS lca_fy_visa_status_idx ON lca_cases (fiscal_year, visa_class, case_status);
CREATE INDEX IF NOT EXISTS lca_employer_key_idx   ON lca_cases (employer_key);
CREATE INDEX IF NOT EXISTS lca_parent_idx         ON lca_cases (parent_company);
CREATE INDEX IF NOT EXISTS lca_worksite_idx       ON lca_cases (worksite_state, worksite_city);
CREATE INDEX IF NOT EXISTS lca_soc_idx            ON lca_cases (soc_code);
CREATE INDEX IF NOT EXISTS lca_employer_trgm_idx  ON lca_cases USING gin (employer_key gin_trgm_ops);
CREATE INDEX IF NOT EXISTS lca_job_title_trgm_idx ON lca_cases USING gin (job_title gin_trgm_ops);
