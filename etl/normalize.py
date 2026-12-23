"""Pure functions that clean single values from the DOL LCA disclosure files.

Nothing in this module does I/O, so every rule here is easy to unit-test.
transform.py applies these functions column by column.
"""
from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# Missing values
# ---------------------------------------------------------------------------

_MISSING_STRINGS = {"", "N/A", "NA", "NAN", "NONE", "NULL", "-"}


def is_missing(value) -> bool:
    """True for None, NaN and the placeholder strings DOL uses for 'no value'."""
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip().upper() in _MISSING_STRINGS:
        return True
    return False


def clean_text(value) -> str | None:
    """Trim and collapse whitespace; return None for missing values."""
    if is_missing(value):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


# ---------------------------------------------------------------------------
# Wages
# ---------------------------------------------------------------------------

# Multipliers that turn one unit of pay into a yearly amount.
# 2080 = 40 hours x 52 weeks, the usual convention for full-time work.
ANNUAL_MULTIPLIER = {
    "hour": 2080,
    "week": 52,
    "biweekly": 26,
    "month": 12,
    "year": 1,
}

_UNIT_ALIASES = {
    "hr": "hour",
    "hourly": "hour",
    "weekly": "week",
    "monthly": "month",
    "yr": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
}

# Annual wages outside this range are almost always data-entry errors.
WAGE_MIN_ANNUAL = 15_000
WAGE_MAX_ANNUAL = 1_000_000


def normalize_unit(value) -> str | None:
    """'Hour' -> 'hour', 'Bi-Weekly' -> 'biweekly'. Unknown units -> None."""
    if is_missing(value):
        return None
    key = re.sub(r"[^a-z]", "", str(value).lower())
    key = _UNIT_ALIASES.get(key, key)
    return key if key in ANNUAL_MULTIPLIER else None


def parse_money(value) -> float | None:
    """'$120,000.00' -> 120000.0. Zero, negative or unparseable -> None."""
    if is_missing(value):
        return None
    if isinstance(value, (int, float)):
        amount = float(value)
    else:
        text = re.sub(r"[$,\s]", "", str(value))
        try:
            amount = float(text)
        except ValueError:
            return None
    if math.isnan(amount) or amount <= 0:
        return None
    return round(amount, 2)


def annualize(amount, unit) -> float | None:
    """Convert a wage in any unit of pay to a yearly amount."""
    money = parse_money(amount)
    unit_key = normalize_unit(unit)
    if money is None or unit_key is None:
        return None
    return round(money * ANNUAL_MULTIPLIER[unit_key], 2)


WAGE_FLAGS = ("ok", "missing", "unit_mismatch", "out_of_range")


def wage_flag(amount, unit) -> str:
    """Classify a wage so analysts can filter with wage_flag = 'ok'.

    unit_mismatch = the amount looks like it was entered with the wrong unit:
      - a yearly salary typed as hourly (120000 / Hour)
      - an hourly rate typed as yearly (55 / Year)
      - a yearly salary typed as weekly/biweekly/monthly (110000 / Month)
    out_of_range = any other yearly figure outside [WAGE_MIN_ANNUAL, WAGE_MAX_ANNUAL].
    """
    money = parse_money(amount)
    unit_key = normalize_unit(unit)
    if money is None or unit_key is None:
        return "missing"
    annual = money * ANNUAL_MULTIPLIER[unit_key]
    if unit_key == "hour" and money >= 1_000:
        return "unit_mismatch"
    if unit_key == "year" and money < 1_000:
        return "unit_mismatch"
    if (unit_key in {"week", "biweekly", "month"}
            and annual > WAGE_MAX_ANNUAL
            and WAGE_MIN_ANNUAL <= money <= WAGE_MAX_ANNUAL):
        return "unit_mismatch"
    if not (WAGE_MIN_ANNUAL <= annual <= WAGE_MAX_ANNUAL):
        return "out_of_range"
    return "ok"


_WAGE_LEVELS = {"I": 1, "II": 2, "III": 3, "IV": 4}


def parse_wage_level(value) -> int | None:
    """'I'..'IV' (also 'Level II') -> 1..4. 'N/A' or blank -> None."""
    if is_missing(value):
        return None
    key = re.sub(r"^LEVEL\s*", "", str(value).strip().upper())
    return _WAGE_LEVELS.get(key)


# ---------------------------------------------------------------------------
# Categorical fields
# ---------------------------------------------------------------------------

_STATUS = {
    "certified": "certified",
    "certifiedwithdrawn": "certified_withdrawn",
    "denied": "denied",
    "withdrawn": "withdrawn",
}


def normalize_status(value) -> str | None:
    """'Certified - Withdrawn' / 'Certified-Withdrawn' -> 'certified_withdrawn'."""
    if is_missing(value):
        return None
    return _STATUS.get(re.sub(r"[^a-z]", "", str(value).lower()))


def parse_yes_no(value) -> bool | None:
    if is_missing(value):
        return None
    key = str(value).strip().upper()
    if key in {"Y", "YES", "TRUE", "T", "1"}:
        return True
    if key in {"N", "NO", "FALSE", "F", "0"}:
        return False
    return None


def normalize_soc(value) -> str | None:
    """'15-1252.00' / '151252' -> '15-1252' (the 6-digit SOC code)."""
    if is_missing(value):
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) < 6:
        return None
    return f"{digits[:2]}-{digits[2:6]}"


def normalize_postal_code(value) -> str | None:
    """Keep the 5-digit ZIP; restores leading zeros lost when Excel stored it as a number."""
    if is_missing(value):
        return None
    text = str(value).strip()
    if re.fullmatch(r"\d+(\.0+)?", text):  # 2134.0 -> '02134'
        text = text.split(".")[0].zfill(5)
    match = re.match(r"\d{5}", text)
    return match.group(0) if match else None


US_STATES = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
    "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
    "DISTRICT OF COLUMBIA": "DC", "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI",
    "IDAHO": "ID", "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
    "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
    "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN", "MISSISSIPPI": "MS",
    "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK",
    "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI",
    "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX",
    "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
    "PUERTO RICO": "PR", "GUAM": "GU", "VIRGIN ISLANDS": "VI",
    "NORTHERN MARIANA ISLANDS": "MP", "AMERICAN SAMOA": "AS",
}
_STATE_CODES = set(US_STATES.values())


def normalize_state(value) -> str | None:
    """'wa' / 'Washington' -> 'WA'. Anything else -> None."""
    text = clean_text(value)
    if text is None:
        return None
    upper = text.upper()
    if upper in _STATE_CODES:
        return upper
    return US_STATES.get(upper)


def normalize_city(value) -> str | None:
    """'  SEATTLE ' -> 'Seattle' so GROUP BY city doesn't split on case."""
    text = clean_text(value)
    return text.title() if text else None


# ---------------------------------------------------------------------------
# Employer names
# ---------------------------------------------------------------------------

# Legal-form words stripped from the END of a name. Single letters are merged
# first, so 'L.L.C.' and 'L L C' both become 'LLC'.
LEGAL_SUFFIXES = {
    "INC", "INCORPORATED", "LLC", "LLP", "LP", "PLLC", "LTD", "LIMITED",
    "CORP", "CORPORATION", "CO", "COMPANY", "PC", "PLC", "GMBH", "NA", "SA",
    "AG", "BV", "PVT", "PTE",
}


def employer_key(value) -> str | None:
    """Group spelling variants of the same legal employer.

    'Google LLC', 'GOOGLE, L.L.C.' and 'google llc.' -> 'GOOGLE'
    'JPMorgan Chase & Co.'                          -> 'JPMORGAN CHASE'
    'The Boeing Company'                            -> 'BOEING'

    It does NOT merge different legal entities of one brand
    ('AMAZON COM SERVICES' vs 'AMAZON WEB SERVICES'); see parent_company.
    """
    text = clean_text(value)
    if text is None:
        return None
    name = text.upper()
    name = re.split(r"\s+D/?B/?A\s+", name)[0]  # drop 'doing business as' part
    name = name.replace("&", " AND ")
    name = re.sub(r"[^A-Z0-9]+", " ", name)

    tokens = name.split()
    merged: list[str] = []
    run = ""
    for tok in tokens:  # 'L L C' -> 'LLC', 'J P MORGAN' -> 'JP MORGAN'
        if len(tok) == 1 and tok.isalpha():
            run += tok
            continue
        if run:
            merged.append(run)
            run = ""
        merged.append(tok)
    if run:
        merged.append(run)
    tokens = merged

    if len(tokens) > 1 and tokens[0] == "THE":
        tokens = tokens[1:]
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES | {"AND"}:
        tokens = tokens[:-1]
    return " ".join(tokens) or None


@dataclass(frozen=True)
class AliasRule:
    pattern: re.Pattern
    parent: str


def load_alias_rules(path: str | Path) -> list[AliasRule]:
    """Read data/employer_aliases.csv (columns: pattern,parent_company)."""
    rules = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pattern = (row.get("pattern") or "").strip()
            parent = (row.get("parent_company") or "").strip()
            if pattern and not pattern.startswith("#") and parent:
                rules.append(AliasRule(re.compile(pattern), parent))
    return rules


def parent_company(key: str | None, rules: list[AliasRule]) -> str | None:
    """Map an employer_key to a brand ('AMAZON COM SERVICES' -> 'Amazon'). First match wins."""
    if not key:
        return None
    for rule in rules:
        if rule.pattern.search(key):
            return rule.parent
    return None


def fiscal_year_from_date(d) -> int | None:
    """US federal fiscal year: Oct 1, 2024 - Sep 30, 2025 is FY2025."""
    if d is None:
        return None
    return d.year + 1 if d.month >= 10 else d.year
