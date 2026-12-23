"""Turn raw DOL LCA disclosure files (.xlsx or .csv) into clean CSVs ready for COPY.

Usage:
    python -m etl.transform data/raw/LCA_Disclosure_Data_FY2025_Q4.xlsx --out-dir data/clean

The output column order must match db/load.sql; tests/test_transform.py checks that.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from etl import normalize as N

DEFAULT_ALIASES = Path(__file__).resolve().parent.parent / "data" / "employer_aliases.csv"

# Raw DOL column -> how we read it. Header names are normalized first
# (upper case, non-alphanumerics -> '_'), so 'H-1B_DEPENDENT' becomes 'H_1B_DEPENDENT'.
RAW_COLUMNS = [
    "CASE_NUMBER", "CASE_STATUS", "RECEIVED_DATE", "DECISION_DATE", "VISA_CLASS",
    "JOB_TITLE", "SOC_CODE", "SOC_TITLE", "FULL_TIME_POSITION", "BEGIN_DATE", "END_DATE",
    "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT",
    "CHANGE_PREVIOUS_EMPLOYMENT", "NEW_CONCURRENT_EMPLOYMENT", "CHANGE_EMPLOYER",
    "AMENDED_PETITION", "EMPLOYER_NAME", "EMPLOYER_CITY", "EMPLOYER_STATE", "NAICS_CODE",
    "WORKSITE_CITY", "WORKSITE_COUNTY", "WORKSITE_STATE", "WORKSITE_POSTAL_CODE",
    "WAGE_RATE_OF_PAY_FROM", "WAGE_RATE_OF_PAY_TO", "WAGE_UNIT_OF_PAY",
    "PREVAILING_WAGE", "PW_UNIT_OF_PAY", "PW_WAGE_LEVEL",
    "H_1B_DEPENDENT", "WILLFUL_VIOLATOR",
]
REQUIRED_COLUMNS = {"CASE_NUMBER", "CASE_STATUS", "EMPLOYER_NAME"}

# Must match the \copy column list in db/load.sql and the lca_cases table.
OUTPUT_COLUMNS = [
    "case_number", "fiscal_year", "case_status", "visa_class",
    "received_date", "decision_date", "begin_date", "end_date",
    "job_title", "soc_code", "soc_title", "full_time",
    "total_worker_positions", "new_employment", "continued_employment",
    "change_previous_employment", "new_concurrent_employment", "change_employer",
    "amended_petition",
    "employer_name_raw", "employer_key", "parent_company", "employer_city", "employer_state",
    "naics_code",
    "worksite_city", "worksite_county", "worksite_state", "worksite_postal_code",
    "wage_from", "wage_to", "wage_unit", "wage_annual_from", "wage_annual_to", "wage_flag",
    "prevailing_wage", "pw_unit", "pw_annual", "pw_wage_level",
    "h1b_dependent", "willful_violator",
]


def normalize_header(name) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", str(name).strip().upper()).strip("_")


def map_unique(series: pd.Series, func) -> pd.Series:
    """Apply a scalar function once per distinct value (fast on 700k rows)."""
    uniques = series.dropna().unique()
    lookup = {value: func(value) for value in uniques}
    return series.map(lookup)


def _finish_chunk(df: pd.DataFrame, source: str) -> pd.DataFrame:
    df.columns = [normalize_header(c) for c in df.columns]
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"{source} is missing required columns: {sorted(missing)}")
    for col in RAW_COLUMNS:  # older layouts may lack a few optional columns
        if col not in df.columns:
            df[col] = pd.NA
    return df


def _iter_xlsx(path: Path, chunksize: int):
    """Stream an .xlsx row by row. A full-year file has ~700k rows x ~98 columns;
    loading it whole takes several GB of RAM, streaming stays around 100 MB."""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        ws.reset_dimensions()  # some exported files report wrong sheet dimensions
        rows = ws.iter_rows(values_only=True)
        header = [normalize_header(h) for h in next(rows)]
        keep = [i for i, name in enumerate(header) if name in RAW_COLUMNS]
        names = [header[i] for i in keep]
        buffer: list[list] = []
        for row in rows:
            if row is None or all(v is None for v in row):
                continue
            buffer.append([None if i >= len(row) or row[i] is None else str(row[i]) for i in keep])
            if len(buffer) >= chunksize:
                yield _finish_chunk(pd.DataFrame(buffer, columns=names, dtype=object), path.name)
                buffer = []
        if buffer:
            yield _finish_chunk(pd.DataFrame(buffer, columns=names, dtype=object), path.name)
    finally:
        wb.close()


def iter_raw_chunks(path: Path, chunksize: int = 100_000):
    """Yield DataFrames of raw text values, only the columns in RAW_COLUMNS."""
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        yield from _iter_xlsx(path, chunksize)
    elif suffix == ".csv":
        reader = pd.read_csv(path, dtype=str, chunksize=chunksize, keep_default_na=False,
                             usecols=lambda c: normalize_header(c) in RAW_COLUMNS)
        for chunk in reader:
            yield _finish_chunk(chunk, path.name)
    else:
        raise ValueError(f"Unsupported file type: {path} (use .xlsx or .csv)")


def read_raw(path: Path) -> pd.DataFrame:
    """Whole file in memory: fine for tests and small files."""
    return pd.concat(list(iter_raw_chunks(path)), ignore_index=True)


def infer_fiscal_year(path: Path) -> int | None:
    match = re.search(r"FY\s?(\d{4})", path.name, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _dates(series: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce")
    return parsed.dt.date.astype(object).where(parsed.notna(), None)


def _ints(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").round().astype("Int64")


def transform(raw: pd.DataFrame, fiscal_year: int | None, alias_rules) -> tuple[pd.DataFrame, dict]:
    """Clean one raw file. Returns (clean dataframe, report dict)."""
    report: dict = {"rows_read": len(raw), "dropped": {}}
    out = pd.DataFrame(index=raw.index)

    out["case_number"] = map_unique(raw["CASE_NUMBER"], N.clean_text)
    out["case_status"] = map_unique(raw["CASE_STATUS"], N.normalize_status)
    out["visa_class"] = map_unique(raw["VISA_CLASS"], N.clean_text)

    for col in ("RECEIVED_DATE", "DECISION_DATE", "BEGIN_DATE", "END_DATE"):
        out[col.lower()] = _dates(raw[col])

    if fiscal_year is not None:
        out["fiscal_year"] = fiscal_year
    else:
        out["fiscal_year"] = out["decision_date"].map(N.fiscal_year_from_date)
    out["fiscal_year"] = out["fiscal_year"].astype("Int64")

    out["job_title"] = map_unique(raw["JOB_TITLE"], N.clean_text)
    out["soc_code"] = map_unique(raw["SOC_CODE"], N.normalize_soc)
    out["soc_title"] = map_unique(raw["SOC_TITLE"], N.clean_text)
    out["full_time"] = map_unique(raw["FULL_TIME_POSITION"], N.parse_yes_no).astype("boolean")

    for col in ("TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT",
                "CHANGE_PREVIOUS_EMPLOYMENT", "NEW_CONCURRENT_EMPLOYMENT",
                "CHANGE_EMPLOYER", "AMENDED_PETITION"):
        out[col.lower()] = _ints(raw[col])

    out["employer_name_raw"] = map_unique(raw["EMPLOYER_NAME"], N.clean_text)
    out["employer_key"] = map_unique(out["employer_name_raw"], N.employer_key)
    out["parent_company"] = map_unique(out["employer_key"], lambda k: N.parent_company(k, alias_rules))
    out["employer_city"] = map_unique(raw["EMPLOYER_CITY"], N.normalize_city)
    out["employer_state"] = map_unique(raw["EMPLOYER_STATE"], N.normalize_state)
    out["naics_code"] = map_unique(raw["NAICS_CODE"], lambda v: (N.clean_text(v) or "").split(".")[0] or None)

    out["worksite_city"] = map_unique(raw["WORKSITE_CITY"], N.normalize_city)
    out["worksite_county"] = map_unique(raw["WORKSITE_COUNTY"], N.normalize_city)
    out["worksite_state"] = map_unique(raw["WORKSITE_STATE"], N.normalize_state)
    out["worksite_postal_code"] = map_unique(raw["WORKSITE_POSTAL_CODE"], N.normalize_postal_code)

    # Wages: keep the raw amount + unit, and add a yearly figure and a quality flag.
    out["wage_from"] = map_unique(raw["WAGE_RATE_OF_PAY_FROM"], N.parse_money).astype("Float64")
    out["wage_to"] = map_unique(raw["WAGE_RATE_OF_PAY_TO"], N.parse_money).astype("Float64")
    out["wage_unit"] = map_unique(raw["WAGE_UNIT_OF_PAY"], N.normalize_unit)
    multiplier = out["wage_unit"].map(N.ANNUAL_MULTIPLIER).astype("Float64")
    out["wage_annual_from"] = (out["wage_from"] * multiplier).round(2)
    out["wage_annual_to"] = (out["wage_to"] * multiplier).round(2)
    # A 'to' value below 'from' is an entry error; drop it rather than guess.
    bad_range = out["wage_annual_to"] < out["wage_annual_from"]
    out.loc[bad_range.fillna(False), ["wage_to", "wage_annual_to"]] = pd.NA
    out["wage_flag"] = _wage_flags(out["wage_from"], out["wage_unit"])

    out["prevailing_wage"] = map_unique(raw["PREVAILING_WAGE"], N.parse_money).astype("Float64")
    out["pw_unit"] = map_unique(raw["PW_UNIT_OF_PAY"], N.normalize_unit)
    pw_multiplier = out["pw_unit"].map(N.ANNUAL_MULTIPLIER).astype("Float64")
    out["pw_annual"] = (out["prevailing_wage"] * pw_multiplier).round(2)
    out["pw_wage_level"] = map_unique(raw["PW_WAGE_LEVEL"], N.parse_wage_level).astype("Int64")

    out["h1b_dependent"] = map_unique(raw["H_1B_DEPENDENT"], N.parse_yes_no).astype("boolean")
    out["willful_violator"] = map_unique(raw["WILLFUL_VIOLATOR"], N.parse_yes_no).astype("boolean")

    # Drop rows we can't use, and record why.
    for col, reason in (("case_number", "no_case_number"),
                        ("case_status", "unknown_status"),
                        ("employer_key", "no_employer_name"),
                        ("fiscal_year", "no_fiscal_year")):
        missing = out[col].isna()
        if missing.any():
            report["dropped"][reason] = int(missing.sum())
            out = out[~missing]

    # Keep the latest decision per case. This only sees one chunk; duplicates
    # across chunks or files are resolved by DISTINCT ON + upsert in db/load.sql.
    before = len(out)
    out = (out.sort_values("decision_date", na_position="first", key=_date_sort_key)
              .drop_duplicates("case_number", keep="last"))
    if before - len(out):
        report["dropped"]["duplicate_case_number"] = before - len(out)

    out = out[OUTPUT_COLUMNS].reset_index(drop=True)
    report["rows_written"] = len(out)
    report["wage_flag"] = out["wage_flag"].value_counts().to_dict()
    report["visa_class"] = out["visa_class"].value_counts().to_dict()
    report["no_parent_company"] = int(out["parent_company"].isna().sum())
    h1b = out[(out["visa_class"] == "H-1B") & (out["case_status"] == "certified")]
    report["top_employers"] = h1b["parent_company"].fillna(h1b["employer_key"]).value_counts().to_dict()
    return out, report


def _date_sort_key(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce")


def _wage_flags(amount: pd.Series, unit: pd.Series) -> pd.Series:
    """Vectorized twin of normalize.wage_flag (tests check they agree)."""
    annual = amount * unit.map(N.ANNUAL_MULTIPLIER).astype("Float64")
    missing = (amount.isna() | unit.isna()).to_numpy(dtype=bool)
    is_hour = (unit == "hour").fillna(False).to_numpy(dtype=bool)
    is_year = (unit == "year").fillna(False).to_numpy(dtype=bool)
    is_short = unit.isin(["week", "biweekly", "month"]).fillna(False).to_numpy(dtype=bool)
    amt = amount.fillna(0).to_numpy(dtype=float)
    ann = annual.fillna(0).to_numpy(dtype=float)
    looks_annual = (amt >= N.WAGE_MIN_ANNUAL) & (amt <= N.WAGE_MAX_ANNUAL)
    flags = np.select(
        [
            missing,
            is_hour & (amt >= 1_000),
            is_year & (amt < 1_000),
            is_short & (ann > N.WAGE_MAX_ANNUAL) & looks_annual,
            (ann < N.WAGE_MIN_ANNUAL) | (ann > N.WAGE_MAX_ANNUAL),
        ],
        ["missing", "unit_mismatch", "unit_mismatch", "unit_mismatch", "out_of_range"],
        default="ok",
    )
    return pd.Series(flags, index=amount.index)


def write_clean_csv(df: pd.DataFrame, path: Path, append: bool = False) -> None:
    """Empty fields become NULL under COPY ... (FORMAT csv)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, na_rep="", float_format="%.2f",
              mode="a" if append else "w", header=not append)


def merge_reports(total: dict, part: dict) -> dict:
    """Add one chunk's report into the running total."""
    for key in ("rows_read", "rows_written", "no_parent_company"):
        total[key] = total.get(key, 0) + part[key]
    for key in ("dropped", "wage_flag", "visa_class", "top_employers"):
        bucket = total.setdefault(key, Counter())
        bucket.update(part[key])
    return total


def print_report(name: str, report: dict) -> None:
    written = report.get("rows_written", 0)
    print(f"\n== {name} ==")
    print(f"rows read:    {report.get('rows_read', 0):,}")
    print(f"rows written: {written:,}")
    for reason, n in report.get("dropped", {}).items():
        print(f"  dropped {reason}: {n:,}")
    print(f"wage_flag:    {dict(report.get('wage_flag', {}))}")
    print(f"visa_class:   {dict(report.get('visa_class', Counter()).most_common(5))}")
    if written:
        print(f"rows without parent_company: {report['no_parent_company'] / written:.1%}")
    top = report.get("top_employers", Counter()).most_common(10)
    if top:
        print("top employers (certified H-1B LCAs):")
        for company, n in top:
            print(f"  {n:>7,}  {company}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path, help="raw .xlsx/.csv files from DOL")
    parser.add_argument("--out-dir", type=Path, default=Path("data/clean"))
    parser.add_argument("--fiscal-year", type=int, help="override the FY parsed from the file name")
    parser.add_argument("--aliases", type=Path, default=DEFAULT_ALIASES)
    parser.add_argument("--chunksize", type=int, default=100_000)
    args = parser.parse_args(argv)

    rules = N.load_alias_rules(args.aliases) if args.aliases.exists() else []
    if not rules:
        print(f"warning: no alias rules loaded from {args.aliases}", file=sys.stderr)

    for path in args.files:
        fy = args.fiscal_year or infer_fiscal_year(path)
        out_path = args.out_dir / f"{path.stem}.clean.csv"
        print(f"reading {path} (fiscal year: {fy or 'from DECISION_DATE'}) ...", flush=True)
        started = time.monotonic()
        total: dict = {}
        for i, raw in enumerate(iter_raw_chunks(path, args.chunksize)):
            clean, report = transform(raw, fy, rules)
            write_clean_csv(clean, out_path, append=i > 0)
            merge_reports(total, report)
            print(f"  {total['rows_read']:,} rows processed ({time.monotonic() - started:.0f}s)", flush=True)
        if not total:
            print(f"  {path.name} has no data rows", file=sys.stderr)
            continue
        print_report(path.name, total)
        print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
