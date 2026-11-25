import json
from datetime import date
from pathlib import Path

CASES = json.loads((Path(__file__).parent / "aging-cases.json").read_text("utf-8"))
EDGES = [(0, "current"), (30, "d1_30"), (60, "d31_60"), (90, "d61_90")]


def bucket_for(days: int) -> str:
    for upper, key in EDGES:
        if days <= upper:
            return key
    return "d91_plus"


def test_case_file_has_cases() -> None:
    assert len(CASES["cases"]) >= 10


def test_days_match_the_python_calendar() -> None:
    for case in CASES["cases"]:
        due = date.fromisoformat(case["dueDate"])
        as_of = date.fromisoformat(case["asOf"])
        assert (as_of - due).days == case["daysPastDue"], case["name"]


def test_buckets_match_the_edges() -> None:
    for case in CASES["cases"]:
        assert bucket_for(case["daysPastDue"]) == case["bucket"], case["name"]
