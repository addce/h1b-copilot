-- Run once after all files are loaded.
REFRESH MATERIALIZED VIEW employer_year_stats;
ANALYZE lca_cases;

-- Coverage check: a full fiscal year runs from Oct 1 to Sep 30.
-- If first/last decision dates span only ~3 months, you are missing quarterly files.
SELECT fiscal_year,
       count(*)           AS rows,
       min(decision_date) AS first_decision,
       max(decision_date) AS last_decision
FROM lca_cases
GROUP BY fiscal_year
ORDER BY fiscal_year;
