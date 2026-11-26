import json
import re
from datetime import date
from pathlib import Path
from typing import cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.aging import (
    BUCKET_KEYS,
    LABELS,
    bucket_for,
    build_buckets,
    days_past_due,
)
from ledgerpower.api.app import aging_report
from ledgerpower.api.data import Invoice, Store
from ledgerpower.synthmap import SynthError, parse_date

HERE = Path(__file__).parent
CASES = json.loads((HERE / "aging-cases.json").read_text("utf-8"))
TS = (HERE.parent / "component" / "AgingBuckets" / "aging.ts").read_text("utf-8")
DAYS = st.integers(min_value=-400, max_value=400)
DATES = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31))


def test_case_file_has_cases() -> None:
    assert len(CASES["cases"]) >= 10


def test_days_match_the_case_file() -> None:
    for case in CASES["cases"]:
        due = date.fromisoformat(case["dueDate"])
        as_of = date.fromisoformat(case["asOf"])
        assert days_past_due(due, as_of) == case["daysPastDue"], case["name"]


def test_refused_dates_of_the_case_file_are_refused() -> None:
    assert len(CASES["refusedDates"]) >= 5
    for text in CASES["refusedDates"]:
        with pytest.raises(SynthError, match=re.escape("as_of is not a date")):
            parse_date(text, "as_of")


def test_case_file_dates_are_read_by_the_data_reader() -> None:
    found = [c[key] for c in CASES["cases"] for key in ("dueDate", "asOf")]
    assert "0001-01-01" in found and "9999-12-31" in found
    for text in found:
        assert parse_date(text, "day").isoformat() == text


def test_buckets_match_the_case_file() -> None:
    for case in CASES["cases"]:
        assert bucket_for(case["daysPastDue"]) == case["bucket"], case["name"]


def test_case_file_reaches_every_bucket() -> None:
    assert {c["bucket"] for c in CASES["cases"]} == set(BUCKET_KEYS)


def test_labels_match_the_component() -> None:
    block = TS.split("const LABELS")[1].split("};")[0]
    found = dict(re.findall(r'(\w+): "([^"]+)"', block))
    assert found == LABELS
    assert len(found) == 5


def test_labels_match_the_case_file() -> None:
    assert LABELS == CASES["labels"]


def test_the_api_matches_the_case_file() -> None:
    for case in CASES["cases"]:
        due = date.fromisoformat(case["dueDate"])
        item = Invoice("I1", "V1", "N1", date.min, due, 700, None)
        store = Store((item,), {}, {})
        report = aging_report(store, {"as_of": case["asOf"]})
        buckets = cast(list[dict[str, object]], report["buckets"])
        got = [(b["key"], b["label"], b["count"], b["total_cents"]) for b in buckets]
        want = [
            (key, label, 1, 700) if key == case["bucket"] else (key, label, 0, 0)
            for key, label in CASES["labels"].items()
        ]
        assert got == want, case["name"]


def test_five_invoices_by_hand() -> None:
    as_of = date(2026, 3, 31)
    rows = [
        (date(2026, 4, 15), 1_000),
        (date(2026, 3, 31), 2_000),
        (date(2026, 3, 1), 4_000),
        (date(2026, 1, 29), 8_000),
        (date(2025, 12, 30), 16_000),
    ]
    got = [(b.key, b.count, b.total_cents) for b in build_buckets(rows, as_of)]
    assert got == [
        ("current", 2, 3_000),
        ("d1_30", 1, 4_000),
        ("d31_60", 0, 0),
        ("d61_90", 1, 8_000),
        ("d91_plus", 1, 16_000),
    ]


def test_empty_input_gives_five_empty_buckets() -> None:
    buckets = build_buckets([], date(2026, 1, 1))
    assert [b.key for b in buckets] == list(BUCKET_KEYS)
    assert all(b.count == 0 and b.total_cents == 0 for b in buckets)


ROWS = st.lists(
    st.tuples(DATES, st.integers(min_value=0, max_value=10**9)), max_size=30
)


@given(ROWS, DATES)
def test_totals_and_counts_equal_the_input(
    rows: list[tuple[date, int]], as_of: date
) -> None:
    buckets = build_buckets(rows, as_of)
    assert sum(b.count for b in buckets) == len(rows)
    assert sum(b.total_cents for b in buckets) == sum(c for _, c in rows)


@given(ROWS, DATES)
def test_order_of_rows_does_not_matter(
    rows: list[tuple[date, int]], as_of: date
) -> None:
    assert build_buckets(rows, as_of) == build_buckets(rows[::-1], as_of)


@given(DAYS)
def test_a_later_as_of_never_moves_an_invoice_to_a_younger_bucket(days: int) -> None:
    assert BUCKET_KEYS.index(bucket_for(days + 1)) >= BUCKET_KEYS.index(
        bucket_for(days)
    )
