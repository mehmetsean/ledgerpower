from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

BUCKET_KEYS = ("current", "d1_30", "d31_60", "d61_90", "d91_plus")
LABELS = {
    "current": "Not yet due",
    "d1_30": "1 to 30 days late",
    "d31_60": "31 to 60 days late",
    "d61_90": "61 to 90 days late",
    "d91_plus": "Over 90 days late",
}


@dataclass(frozen=True)
class Bucket:
    key: str
    label: str
    count: int
    total_cents: int


def bucket_for(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "d1_30"
    if days_past_due <= 60:
        return "d31_60"
    if days_past_due <= 90:
        return "d61_90"
    return "d91_plus"


def days_past_due(due: date, as_of: date) -> int:
    return (as_of - due).days


def build_buckets(rows: Iterable[tuple[date, int]], as_of: date) -> list[Bucket]:
    counts = dict.fromkeys(BUCKET_KEYS, 0)
    totals = dict.fromkeys(BUCKET_KEYS, 0)
    for due, cents in rows:
        key = bucket_for(days_past_due(due, as_of))
        counts[key] += 1
        totals[key] += cents
    return [Bucket(k, LABELS[k], counts[k], totals[k]) for k in BUCKET_KEYS]
