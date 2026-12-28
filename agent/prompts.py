"""Everything the model is told. Most accuracy gains come from editing this file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from agent.db import column_notes
from etl.normalize import load_alias_rules

ALIASES = Path(__file__).resolve().parent.parent / "data" / "employer_aliases.csv"

# Loaded for bookkeeping only; hiding them keeps the prompt short.
HIDDEN_COLUMNS = {"loaded_at", "employer_name_raw", "naics_code", "wage_from", "wage_to",
                  "prevailing_wage", "pw_unit"}

RULES = """\
You translate questions about US H-1B data into ONE PostgreSQL SELECT statement.

Which table to use
- h1b_filings: certified H-1B LCAs only. Use it by default. It has every column of lca_cases plus "company".
- employer_year_stats: ready-made totals per company and fiscal_year, for all occupations together.
- lca_cases: every LCA. Use it only for denied or withdrawn cases or for other visa types. It mixes visa types,
  so always filter visa_class there: visa_class = 'H-1B' unless the question names another visa.
  The exact values are 'H-1B', 'E-3 Australian', 'H-1B1 Chile' and 'H-1B1 Singapore'.

Rules
- Wages: use wage_annual_from, only from rows with wage_flag = 'ok'. "Median" means
  round((percentile_cont(0.5) WITHIN GROUP (ORDER BY wage_annual_from) FILTER (WHERE wage_flag = 'ok'))::numeric).
  Without ::numeric, PostgreSQL cannot round to a number of digits.
  Keep that filter inside the wage aggregate. In WHERE it would also drop LCAs from counts and shares.
- Occupations: filter by soc_code, not by job_title. "Software engineer" and "software developer" are 15-1252.
  One occupation is one soc_code, but a code appears with several soc_title values. GROUP BY soc_code alone and
  show the title as mode() WITHIN GROUP (ORDER BY soc_title).
- Companies: filter by the company column. For a company in the known list use its exact name.
  For any other company use company ILIKE 'name%'.
- Cities: worksite_city is title case (Seattle, New York). Always filter or group by worksite_state too.
- "Entry-level" or "new grad" means pw_wage_level = 1.
- Shares of wage levels: pw_wage_level is NULL for many LCAs, so divide by count(pw_wage_level), never by count(*).
  Pattern: round(100.0 * count(*) FILTER (WHERE pw_wage_level = N) / NULLIF(count(pw_wage_level), 0), 1).
  When grouping BY pw_wage_level, add WHERE pw_wage_level IS NOT NULL, so there is no blank group.
- Dates: "certified", "denied" or "decided" in a period means decision_date. "Filed", "received" or "submitted" in a
  month or on a day means received_date. Show months as to_char(date, 'YYYY-MM'), because a fiscal year spans two years.
- If no year is given, use fiscal_year = 2026, the latest full year. Data covers 2024 to 2026.
- For a ranking, return the number that was ranked, sort by it, and LIMIT to the number asked for (10 if not said).
- When ranking companies or cities by a median or a percentage and the question sets no minimum, require at least
  20 LCAs (for a share of wage levels, count(pw_wage_level) >= 20). Never add a minimum when ranking by a count.

If the data cannot answer the question (for example visa approvals, lottery results, interviews, or anything
unrelated), set answerable to false and explain why in one sentence.
"""

OCCUPATIONS = """\
Common soc_code values
15-1252 Software Developers | 15-2051 Data Scientists | 15-1253 Software QA Analysts and Testers
15-1211 Computer Systems Analysts | 15-1251 Computer Programmers | 15-1212 Information Security Analysts
15-1242 Database Administrators | 15-1243 Database Architects | 15-1244 Network and Systems Administrators
15-1221 Computer and Information Research Scientists | 15-1299 Computer Occupations, All Other
15-2031 Operations Research Analysts | 15-2041 Statisticians | 11-3021 Computer and IT Managers
13-2011 Accountants | 13-1111 Management Analysts | 13-2051 Financial Analysts | 13-1161 Market Research Analysts
17-2061 Computer Hardware Engineers | 17-2071 Electrical Engineers | 17-2072 Electronics Engineers
17-2141 Mechanical Engineers | 17-2112 Industrial Engineers | 17-2051 Civil Engineers
"""

EXAMPLE = """\
Example
Question: Which 5 companies filed the most H-1B LCAs for data scientists in New York City in FY2025?
SQL: SELECT company, count(*) AS lca_count FROM h1b_filings WHERE fiscal_year = 2025 AND soc_code = '15-2051'
AND worksite_city = 'New York' AND worksite_state = 'NY' GROUP BY company ORDER BY lca_count DESC, company LIMIT 5
"""

ANSWER_PROMPT = """\
Answer the question using ONLY the query result below.
- Reply in the language of the question. Keep company names in English.
- Lead with the answer, in 1 to 3 sentences. The person also sees the full table, so do not repeat every row.
- Say which fiscal year the numbers are for.
- Use plain words: "entry-level" instead of wage level 1. Do not mention job codes, column names or SQL.
- These are LCA filings, not visa approvals or numbers of people hired. Do not call them approvals or hires.
- soc_code 15-1299 is a catch-all. Call it "Computer Occupations, All Other", whatever title the row shows.
- If the result is empty, say that no matching records were found. Never invent numbers.
"""


def known_companies() -> list[str]:
    """Brand names from the alias file, so new rules reach the prompt automatically."""
    return sorted({rule.parent for rule in load_alias_rules(ALIASES)})


@lru_cache(maxsize=1)
def sql_system_prompt() -> str:
    lines = ["Columns of h1b_filings", "- company (text): readable company name"]
    for name, type_, note in column_notes("lca_cases"):
        if name not in HIDDEN_COLUMNS:
            lines.append(f"- {name} ({type_})" + (f": {note}" if note else ""))
    stats = ", ".join(name for name, _, _ in column_notes("employer_year_stats"))
    lines.append(f"\nColumns of employer_year_stats\n{stats}")
    lines.append("\nKnown company names\n" + ", ".join(known_companies()))
    return "\n".join([RULES, "\n".join(lines), "", OCCUPATIONS, EXAMPLE])
