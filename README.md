# H-1B Job Copilot

[![test](https://github.com/addce/h1b-copilot/actions/workflows/test.yml/badge.svg)](https://github.com/addce/h1b-copilot/actions/workflows/test.yml)

Ask questions in plain English about who files H-1B paperwork, where, and at what pay.
An AI agent turns each question into SQL, runs it on 1.68 million US Department of Labor records, and shows the answer with its source query.

**[Try the live demo](https://h1b-copilot-o4nqc3sxca-uc.a.run.app)** (the first visit takes a few seconds to wake up)

![A question about entry-level software developer filings, answered with a ranked table](docs/screenshot.png)

## Results

| Test | Accuracy |
|---|---|
| 20 development questions, first prompt | 85% (51 of 60 runs) |
| Same questions, after error analysis | **100%** (60 of 60 runs) |
| 20 held-out questions the prompt was never tuned on | **95%** (57 of 60 runs) |

Every question is asked three times, because a language model does not always give the same answer.
A run counts only if the data from the agent's SQL matches the data from a hand-written query in the columns that answer the question.
Three of the held-out questions, such as lottery odds, have no answer in the data. There the agent must say so, and it did every time.

## How it works

```mermaid
flowchart LR
    DOL["12 Excel files<br/>Dept. of Labor"] --> ETL["Python ETL<br/>clean, normalize, flag"] --> PG[("PostgreSQL<br/>1.68M rows")]
    subgraph RUN["Google Cloud Run"]
        WEB["React page"] --> API["FastAPI<br/>limits, cache"] --> W["Write SQL<br/>Gemini"]
        W --> C["Check SQL<br/>sqlglot"] --> R["Run SQL<br/>read-only login"] --> A["Write answer<br/>Gemini"]
        C -. "error" .-> W
        R -. "error or no match" .-> W
    end
    PG --> R
```

The agent is a [LangGraph](agent/graph.py) loop. When a query is unsafe, fails, or matches nothing, the error goes back to the model, which gets up to three attempts.

**Stack:** Python, LangGraph, Gemini, FastAPI, PostgreSQL, React, TypeScript, Docker, Google Cloud Run, Neon

## What I learned from the errors

The first prompt got 85%. The nine failed runs came down to a few causes, and each became one general rule in [the prompt](agent/prompts.py):

| Mistake | Example | Fix |
|---|---|---|
| Wrong denominator | Apple's entry-level share came out as 3.5% instead of 8.6%, because filings without a wage level were counted | Divide by filings that have a level |
| Split occupations | One job code has several titles, so Amazon's 2,423 data scientist filings became 1,457 and 966 | Group by code only |
| Filter in the wrong place | Skipping rows with bad wages also removed them from the counts | Filter inside the wage calculation |
| Mixed visa types | Other visas were counted as H-1B in one run out of three | Always filter by visa type |

Two things surprised me:

- **Fixing three questions broke another one.** The second prompt dropped a line that an earlier question needed. Only the automatic score showed it.
- **The worst error looked like a normal answer.** On the held-out set, the agent searched for `E-3` when the data says `E-3 Australian`, and reported "0 filings". A `count(*)` with no matches returns one row containing 0, so my check for empty results missed it. The agent now treats that zero as a reason to look again.

The 95% is the score from before that fix. The failed question then moved to the development set, and a new one took its place.

## Keeping it safe

A language model writes the SQL, so nothing it writes is trusted:

1. **Checked before it runs.** [`sql_guard.py`](agent/sql_guard.py) parses the query and allows one `SELECT` on three tables, with no system functions.
2. **Read-only login.** Even a query that gets past the check cannot change data, and it is stopped after 5 seconds.
3. **Limits.** Each visitor can ask 20 questions per hour, and the site answers 300 per day.
4. **Secrets** live in Google Secret Manager. The website's service account can read those two secrets and nothing else.

## The data

The source is the [LCA disclosure data](https://www.dol.gov/agencies/eta/foreign-labor/performance) for fiscal years 2024 to 2026 (October 2023 to September 2026). The cleaning rules are in [`etl/normalize.py`](etl/normalize.py). The main problems:

- **Company names.** Amazon files under several legal entities. A reviewed [rule file](data/employer_aliases.csv) groups the largest sponsors by brand.
- **Wages.** Hourly, weekly and monthly pay is converted to yearly. About 4,000 rows have an impossible unit, such as $110,000 per month. They are flagged, not silently corrected.
- **Repeated cases.** About 30,000 cases appear in more than one file, usually certified first and withdrawn later. The latest decision wins.

## Run it yourself

You need Python 3.11+, Docker, Node.js 22+, make, and a [Gemini API key](https://aistudio.google.com/apikey). On Windows, use WSL.

1. Download the four quarterly `LCA_Disclosure_Data` files for each year from the page above into `data/raw/`.
2. Copy `.env.example` to `.env` and fill it in.
3. Run:

```bash
python3 -m venv .venv
make install
make load-data    # clean and load the files, about 15 minutes
make web          # build the page
make api          # open http://localhost:8000
```

| Command | What it does |
|---|---|
| `make test` | Unit tests. They need no API key and no database |
| `make score` | Grade the agent (`N=3` repeats, `SET=heldout`, `PROMPT=<commit>` tests an older prompt) |
| `make docker` | Run the production container locally |
| `make deploy` | Publish to Google Cloud Run |

## Limits

- An LCA is a step before an H-1B petition. It is not a visa approval or a hire, and one job can have several LCAs.
- Only the first worksite of each filing is loaded.
- Each question is answered on its own. The agent does not remember the previous one.
- Both question sets are small, so one question is worth 5 points, and both were written for this project.
