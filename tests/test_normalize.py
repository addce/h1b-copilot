import datetime as dt
from pathlib import Path

import pytest

from etl import normalize as N

ALIASES = Path(__file__).resolve().parent.parent / "data" / "employer_aliases.csv"


@pytest.mark.parametrize("raw, expected", [
    (120000, 120000.0),
    ("120000.0", 120000.0),
    ("$120,000.00", 120000.0),
    (" 55.5 ", 55.5),
    ("0", None),
    ("-5", None),
    ("", None),
    ("N/A", None),
    (float("nan"), None),
    ("abc", None),
])
def test_parse_money(raw, expected):
    assert N.parse_money(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("Hour", "hour"), ("Bi-Weekly", "biweekly"), ("Bi-weekly", "biweekly"),
    ("YEAR", "year"), ("Month", "month"), ("Week", "week"),
    ("annual", "year"), ("fortnight", None), (None, None),
])
def test_normalize_unit(raw, expected):
    assert N.normalize_unit(raw) == expected


@pytest.mark.parametrize("amount, unit, expected", [
    (60, "Hour", 124800.0),
    (2500, "Week", 130000.0),
    (5000, "Bi-Weekly", 130000.0),
    (10000, "Month", 120000.0),
    (130000, "Year", 130000.0),
    (None, "Year", None),
    (100000, None, None),
])
def test_annualize(amount, unit, expected):
    assert N.annualize(amount, unit) == expected


@pytest.mark.parametrize("amount, unit, expected", [
    (130000, "Year", "ok"),
    (60, "Hour", "ok"),
    (130000, "Hour", "unit_mismatch"),   # yearly salary typed as hourly
    (55, "Year", "unit_mismatch"),       # hourly rate typed as yearly
    (110000, "Month", "unit_mismatch"),  # yearly salary typed as monthly (seen in FY2025 data)
    (105206, "Week", "unit_mismatch"),
    (96000, "Bi-Weekly", "unit_mismatch"),
    (16667, "Month", "ok"),              # a real monthly salary (200k/yr)
    (1_380_000, "Year", "out_of_range"), # real but above the cap: check by hand
    (5000, "Year", "out_of_range"),
    (2_000_000, "Year", "out_of_range"),
    (None, "Year", "missing"),
    (100000, "", "missing"),
])
def test_wage_flag(amount, unit, expected):
    assert N.wage_flag(amount, unit) == expected


@pytest.mark.parametrize("raw, expected", [
    ("I", 1), ("II", 2), ("III", 3), ("IV", 4), (" iv ", 4), ("Level II", 2),
    ("N/A", None), ("", None), ("V", None),
])
def test_parse_wage_level(raw, expected):
    assert N.parse_wage_level(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("Certified", "certified"),
    ("Certified - Withdrawn", "certified_withdrawn"),
    ("Certified-Withdrawn", "certified_withdrawn"),
    ("DENIED", "denied"),
    ("Withdrawn", "withdrawn"),
    ("Pending", None),
])
def test_normalize_status(raw, expected):
    assert N.normalize_status(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("15-1252.00", "15-1252"), ("15-1252", "15-1252"), ("151252", "15-1252"),
    ("15-12", None), (None, None),
])
def test_normalize_soc(raw, expected):
    assert N.normalize_soc(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("98109", "98109"), ("98109-1234", "98109"), (2134.0, "02134"), ("2134", "02134"),
    ("ABCDE", None),
])
def test_normalize_postal_code(raw, expected):
    assert N.normalize_postal_code(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("wa", "WA"), ("Washington", "WA"), (" new york ", "NY"), ("ZZ", None), ("", None),
])
def test_normalize_state(raw, expected):
    assert N.normalize_state(raw) == expected


def test_yes_no_and_city():
    assert N.parse_yes_no("Y") is True
    assert N.parse_yes_no("n") is False
    assert N.parse_yes_no("N/A") is None
    assert N.normalize_city("  SEATTLE ") == "Seattle"
    assert N.normalize_city("new  york") == "New York"


@pytest.mark.parametrize("variants, expected", [
    (["Google LLC", "GOOGLE, LLC", "Google L.L.C.", "google llc."], "GOOGLE"),
    (["Microsoft Corporation", "MICROSOFT CORP."], "MICROSOFT"),
    (["JPMorgan Chase & Co.", "JPMORGAN CHASE AND CO"], "JPMORGAN CHASE"),
    (["The Boeing Company"], "BOEING"),
    (["Amazon.com Services LLC"], "AMAZON COM SERVICES"),
    (["Tata Consultancy Services Limited"], "TATA CONSULTANCY SERVICES"),
    (["Acme Inc dba Rocket Labs", "ACME, INC. D/B/A ROCKET LABS"], "ACME"),
    (["Johnson & Johnson"], "JOHNSON AND JOHNSON"),
    (["INC"], "INC"),  # never strip a name down to nothing
])
def test_employer_key_groups_variants(variants, expected):
    assert {N.employer_key(v) for v in variants} == {expected}


def test_employer_key_keeps_distinct_entities_apart():
    assert N.employer_key("Amazon Web Services, Inc.") != N.employer_key("Amazon.com Services LLC")


def test_parent_company_rules():
    rules = N.load_alias_rules(ALIASES)
    assert rules, "alias file should load"
    assert N.parent_company("AMAZON COM SERVICES", rules) == "Amazon"
    assert N.parent_company("AMAZON WEB SERVICES", rules) == "Amazon"
    assert N.parent_company("GOOGLE", rules) == "Google"
    assert N.parent_company("META PLATFORMS", rules) == "Meta"
    assert N.parent_company("APPLE", rules) == "Apple"
    assert N.parent_company("APPLEBEES SERVICES", rules) is None   # '^APPLE$' must not over-match
    assert N.parent_company("INTELLIGENT SYSTEMS", rules) is None  # '^INTEL( |$)' must not over-match
    # cases found in the real FY2024-2026 files
    assert N.parent_company("WAL MART ASSOCIATES", rules) == "Walmart"
    assert N.parent_company("DELOITTE AND TOUCHE", rules) == "Deloitte"
    assert N.parent_company("ORACLE AMERICA", rules) == "Oracle"
    assert N.parent_company("ORACLE ROBOTICS", rules) is None          # a different company
    assert N.parent_company("ADOBE CARE AND WELLNESS ARIZONA", rules) is None
    assert N.parent_company("ADOBE", rules) == "Adobe"
    assert N.parent_company(None, rules) is None


def test_fiscal_year_from_date():
    assert N.fiscal_year_from_date(dt.date(2024, 9, 30)) == 2024
    assert N.fiscal_year_from_date(dt.date(2024, 10, 1)) == 2025
    assert N.fiscal_year_from_date(None) is None


def test_capgemini_alias():
    rules = N.load_alias_rules(ALIASES)
    assert N.parent_company("CAPGEMINI AMERICA", rules) == "Capgemini"
    

def test_citi_alias():
    rules = N.load_alias_rules(ALIASES)
    assert N.parent_company("CITIBANK", rules) == "Citi"
    assert N.parent_company("CITIUSTECH", rules) is None



def test_more_aliases():
    rules = N.load_alias_rules(ALIASES)
    assert N.parent_company("PWC US TAX", rules) == "PwC"
    assert N.parent_company("MORGAN STANLEY BANK", rules) == "Morgan Stanley"
    assert N.parent_company("MORGAN STATE UNIVERSITY", rules) is None
    assert N.parent_company("FORD MOTOR CREDIT", rules) == "Ford"
    assert N.parent_company("FORDHAM UNIVERSITY", rules) is None
    assert N.parent_company("VISA USA", rules) == "Visa"
    assert N.parent_company("VISAM TECHNOLOGIES", rules) is None