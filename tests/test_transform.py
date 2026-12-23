import re
from pathlib import Path

import pandas as pd
import pytest

from etl import normalize as N
from etl import transform as T

ROOT = Path(__file__).resolve().parent.parent


def _raw_rows():
    """A tiny fake disclosure file with the messy cases we care about."""
    base = {
        "CASE_STATUS": "Certified", "VISA_CLASS": "H-1B",
        "RECEIVED_DATE": "2024-11-01", "DECISION_DATE": "2024-11-08",
        "JOB_TITLE": "Software Engineer", "SOC_CODE": "15-1252.00", "SOC_TITLE": "Software Developers",
        "FULL_TIME_POSITION": "Y", "BEGIN_DATE": "2025-10-01", "END_DATE": "2028-09-30",
        "TOTAL_WORKER_POSITIONS": "1", "NEW_EMPLOYMENT": "1",
        "EMPLOYER_NAME": "Acme Widgets LLC", "EMPLOYER_CITY": "SEATTLE", "EMPLOYER_STATE": "WA",
        "WORKSITE_CITY": "SEATTLE", "WORKSITE_STATE": "WA", "WORKSITE_POSTAL_CODE": "98109",
        "WAGE_RATE_OF_PAY_FROM": "130000", "WAGE_UNIT_OF_PAY": "Year",
        "PREVAILING_WAGE": "120000", "PW_UNIT_OF_PAY": "Year", "PW_WAGE_LEVEL": "II",
        "H-1B_DEPENDENT": "N", "WILLFUL_VIOLATOR": "N",
    }
    rows = [
        {**base, "CASE_NUMBER": "I-200-0001"},
        {**base, "CASE_NUMBER": "I-200-0002", "EMPLOYER_NAME": "ACME WIDGETS, L.L.C.",
         "WAGE_RATE_OF_PAY_FROM": "62.5", "WAGE_UNIT_OF_PAY": "Hour", "PW_WAGE_LEVEL": "I"},
        {**base, "CASE_NUMBER": "I-200-0003", "WAGE_RATE_OF_PAY_FROM": "140000",
         "WAGE_UNIT_OF_PAY": "Hour"},                                     # unit mismatch
        {**base, "CASE_NUMBER": "I-200-0004", "CASE_STATUS": "Certified - Withdrawn",
         "WAGE_RATE_OF_PAY_FROM": "150000", "WAGE_RATE_OF_PAY_TO": "120000"},  # to < from
        {**base, "CASE_NUMBER": "I-200-0005", "EMPLOYER_NAME": ""},      # dropped
        {**base, "CASE_NUMBER": "I-200-0006", "CASE_STATUS": "Mystery"},  # dropped
        {**base, "CASE_NUMBER": "I-200-0001", "DECISION_DATE": "2024-12-01",
         "JOB_TITLE": "Senior Software Engineer"},                         # duplicate, newer
        {**base, "CASE_NUMBER": "I-200-0007", "EMPLOYER_NAME": "Amazon.com Services LLC",
         "PW_WAGE_LEVEL": "N/A", "WORKSITE_STATE": "Washington"},
    ]
    return pd.DataFrame(rows, dtype=str)


@pytest.fixture()
def raw_csv(tmp_path):
    path = tmp_path / "LCA_Disclosure_Data_FY2025_Q4.csv"
    _raw_rows().to_csv(path, index=False)
    return path


@pytest.fixture()
def clean(raw_csv):
    rules = N.load_alias_rules(ROOT / "data" / "employer_aliases.csv")
    raw = T.read_raw(raw_csv)
    df, report = T.transform(raw, T.infer_fiscal_year(raw_csv), rules)
    return df.set_index("case_number", drop=False), report


def test_infer_fiscal_year(raw_csv):
    assert T.infer_fiscal_year(raw_csv) == 2025
    assert T.infer_fiscal_year(Path("something.csv")) is None


def test_rows_dropped_and_deduplicated(clean):
    df, report = clean
    assert report["rows_read"] == 8
    assert report["dropped"] == {"unknown_status": 1, "no_employer_name": 1, "duplicate_case_number": 1}
    assert report["rows_written"] == 5
    assert df.loc["I-200-0001", "job_title"] == "Senior Software Engineer"  # newest decision kept


def test_cleaned_values(clean):
    df, _ = clean
    r1, r2 = df.loc["I-200-0001"], df.loc["I-200-0002"]
    assert r1["employer_key"] == r2["employer_key"] == "ACME WIDGETS"
    assert r1["soc_code"] == "15-1252"
    assert r1["worksite_city"] == "Seattle"
    assert r1["fiscal_year"] == 2025
    assert r2["wage_annual_from"] == pytest.approx(130000.0)
    assert r2["pw_wage_level"] == 1
    assert df.loc["I-200-0003", "wage_flag"] == "unit_mismatch"
    r4 = df.loc["I-200-0004"]
    assert r4["case_status"] == "certified_withdrawn"
    assert pd.isna(r4["wage_annual_to"])          # 'to' below 'from' is discarded
    r7 = df.loc["I-200-0007"]
    assert r7["parent_company"] == "Amazon"
    assert pd.isna(r7["pw_wage_level"])
    assert r7["worksite_state"] == "WA"


def test_vectorized_flags_match_scalar_rule(clean, raw_csv):
    df, _ = clean
    raw = T.read_raw(raw_csv).drop_duplicates("CASE_NUMBER", keep="last").set_index("CASE_NUMBER")
    for case, row in df.iterrows():
        expected = N.wage_flag(raw.loc[case, "WAGE_RATE_OF_PAY_FROM"], raw.loc[case, "WAGE_UNIT_OF_PAY"])
        assert row["wage_flag"] == expected, case


def test_csv_round_trip_uses_empty_for_null(clean, tmp_path):
    df, _ = clean
    out = tmp_path / "x.clean.csv"
    T.write_clean_csv(df.reset_index(drop=True), out)
    text = out.read_text()
    header = text.splitlines()[0].split(",")
    assert header == T.OUTPUT_COLUMNS
    assert "nan" not in text.lower() and "<NA>" not in text


def _copy_columns_in_load_sql():
    sql = (ROOT / "db" / "load.sql").read_text()
    match = re.search(r"\\copy lca_staging \(([^)]*)\)", sql)
    return [c.strip() for c in match.group(1).split(",")]


def _table_columns_in_schema():
    sql = (ROOT / "db" / "01_schema.sql").read_text()
    body = re.search(r"CREATE TABLE IF NOT EXISTS lca_cases \((.*?)\n\);", sql, re.S).group(1)
    names = []
    for line in body.splitlines():
        m = re.match(r"\s{4}([a-z_0-9]+)\s+(text|smallint|integer|date|boolean|numeric|char|timestamptz)", line)
        if m:
            names.append(m.group(1))
    return names


def test_output_columns_match_load_sql_and_schema():
    assert _copy_columns_in_load_sql() == T.OUTPUT_COLUMNS
    assert _table_columns_in_schema() == T.OUTPUT_COLUMNS + ["loaded_at"]


def test_xlsx_streaming_matches_csv(tmp_path):
    rules = N.load_alias_rules(ROOT / "data" / "employer_aliases.csv")
    df = _raw_rows()
    xlsx, csv_ = tmp_path / "LCA_FY2025.xlsx", tmp_path / "LCA_FY2025.csv"
    df.to_excel(xlsx, index=False)
    df.to_csv(csv_, index=False)
    from_xlsx, _ = T.transform(T.read_raw(xlsx), 2025, rules)
    from_csv, _ = T.transform(T.read_raw(csv_), 2025, rules)
    pd.testing.assert_frame_equal(from_xlsx, from_csv)


def test_main_writes_chunks_with_one_header(tmp_path, raw_csv, capsys):
    out_dir = tmp_path / "out"
    assert T.main([str(raw_csv), "--out-dir", str(out_dir), "--chunksize", "3"]) == 0
    text = (out_dir / f"{raw_csv.stem}.clean.csv").read_text()
    assert text.count("case_number,") == 1
    out = pd.read_csv(out_dir / f"{raw_csv.stem}.clean.csv", dtype=str)
    # 8 rows - 2 unusable = 6. The duplicate sits in another chunk, so it is kept
    # here and resolved by DISTINCT ON in db/load.sql.
    assert len(out) == 6
    assert "rows written: 6" in capsys.readouterr().out


def test_vectorized_flags_match_scalar_on_grid():
    amounts = [None, 0, 10, 55, 999, 1000, 5000, 16667, 96000, 105206, 110000, 130000, 999999, 1_380_000]
    units = [None, "hour", "week", "biweekly", "month", "year"]
    pairs = [(a, u) for a in amounts for u in units]
    amt = pd.Series([N.parse_money(a) for a, _ in pairs], dtype="Float64")
    unit = pd.Series([u for _, u in pairs], dtype=object)
    for (a, u), got in zip(pairs, T._wage_flags(amt, unit)):
        assert got == N.wage_flag(a, u), (a, u)
