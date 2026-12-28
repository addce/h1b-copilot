import pytest

from eval.compare import same_table, same_value


@pytest.mark.parametrize("expected, got, percent, same", [
    (2822, 2822, False, True),
    (2822, 2823, False, False),          # counts must be exact
    (146307, 146307.4, False, True),     # rounding
    (26.2, 26.1536, True, True),
    (26.2, 0.261536, True, True),        # percent vs fraction
    (0.979, 97.9, True, True),
    (1, 0.6, True, False),
    (1, 100, True, True),
    ("Seattle", "SEATTLE ", False, True),
    ("2026-05", "2026-05-01", False, True),
    ("2026-05", "2026-06-01", False, False),
    (None, 0, False, False),
])
def test_same_value(expected, got, percent, same):
    assert same_value(expected, got, percent) is same


def table(columns, *rows):
    return {"columns": columns, "rows": [list(r) for r in rows]}


GOLD = table(["company", "n"], ("Amazon", 10), ("Meta", 5))


def test_ignores_names_order_and_extra_columns():
    assert same_table(GOLD, table(["cnt", "year", "employer"], (5, 2026, "Meta"), (10, 2026, "Amazon")))


def test_must_match_limits_what_is_checked():
    names_only = table(["company"], ("Amazon",), ("Meta",))
    assert not same_table(GOLD, names_only)
    assert same_table(GOLD, names_only, ["company"])


def test_catches_wrong_answers():
    assert not same_table(GOLD, table(["company", "n"], ("Amazon", 5), ("Meta", 10)))   # swapped values
    assert not same_table(GOLD, table(["company", "n"], ("Amazon", 10)))                # missing row
    assert not same_table(GOLD, table(["company", "n"], ("Amazon", 10), ("Apple", 5)))  # wrong company
    assert not same_table(GOLD, table(["company", "n"], ("Amazon", 10), ("Amazon", 10)))
