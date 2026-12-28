"""Decide whether the agent's result table contains the right answer.

Execution accuracy: compare the DATA, not the SQL text. Column names, column order, row order
and extra columns do not matter. Values do.
"""
from __future__ import annotations

import re
from itertools import permutations

_DATE = re.compile(r"\d{4}-\d{2}")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def same_value(expected, got, percent: bool = False) -> bool:
    if expected is None or got is None:
        return expected is got
    if _is_number(expected) and _is_number(got):
        if isinstance(expected, int) and isinstance(got, int):
            close = expected == got                       # counts must be exact
        else:                                             # allow different rounding
            size = abs(expected)
            close = abs(expected - got) <= (0.51 if size >= 1000 else 0.051 if size > 1 else 0.0051)
        if close or not percent:
            return close
        return abs(expected - got * 100) <= 0.051 or abs(expected * 100 - got) <= 0.51  # 0.262 vs 26.2
    a, b = str(expected).strip().lower(), str(got).strip().lower()
    if _DATE.match(a) and _DATE.match(b):                 # '2026-05' vs '2026-05-01'
        n = max(7, min(len(a), len(b), 10))
        return a[:n] == b[:n]
    return a == b


def same_table(expected: dict, got: dict, must_match: list[str] | None = None) -> bool:
    """True if some choice of columns in `got` reproduces the must_match columns of `expected`."""
    names = must_match or expected["columns"]
    index = [expected["columns"].index(n) for n in names]
    percent = [("pct" in n or "share" in n) for n in names]
    want = [[row[i] for i in index] for row in expected["rows"]]
    rows = got["rows"]
    if len(rows) != len(want) or len(got["columns"]) < len(names):
        return False

    # Which columns of `got` could play the role of each wanted column? (cheap filter first)
    def could_be(w: int, g: int) -> bool:
        left = [r[g] for r in rows]
        for value in (r[w] for r in want):
            hit = next((i for i, v in enumerate(left) if same_value(value, v, percent[w])), None)
            if hit is None:
                return False
            left.pop(hit)
        return True

    options = [[g for g in range(len(got["columns"])) if could_be(w, g)] for w in range(len(names))]
    if not all(options):
        return False
    for combo in permutations(range(len(got["columns"])), len(names)):
        if all(g in options[w] for w, g in enumerate(combo)) and _rows_match(want, rows, combo, percent):
            return True
    return False


def _rows_match(want, rows, combo, percent) -> bool:
    left = list(rows)
    for w_row in want:
        hit = next((i for i, r in enumerate(left)
                    if all(same_value(w, r[g], p) for w, g, p in zip(w_row, combo, percent))), None)
        if hit is None:
            return False
        left.pop(hit)
    return True
