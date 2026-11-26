import csv
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledgerpower.api.app import API_KEY_ENV, ASGIApp, ConfigError, create_app
from ledgerpower.api.data import Store
from tests.api_support import (
    KEY,
    Reply,
    call,
    hand_data,
    make_app,
    run_app,
    write_data,
)

DENIED = {"error": {"code": "unauthorized", "message": "missing or wrong API key"}}
PATHS = ["/invoices", "/invoices/I-1", "/vendors/V-1", "/aging", "/nothing"]
SLOW = [HealthCheck.function_scoped_fixture]


def plain_rows(folder: Path, name: str) -> list[dict[str, str]]:
    with open(folder / name, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def hand(tmp_path_factory: pytest.TempPathFactory) -> ASGIApp:
    return make_app(hand_data(tmp_path_factory.mktemp("hand")))


@pytest.fixture(scope="module")
def real(synth_dir_many: Path) -> ASGIApp:
    return make_app(synth_dir_many)


def ids(reply: Reply) -> list[str]:
    assert reply.status == 200, reply.body
    return [item["invoice_id"] for item in reply.json()["items"]]


def all_items(app: ASGIApp, query: str, size: int) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    page = 1
    while True:
        paging = f"page={page}&page_size={size}"
        reply = call(app, "/invoices", f"{query}&{paging}" if query else paging)
        assert reply.status == 200, reply.body
        body = reply.json()
        if not body["items"]:
            assert len(result) == body["total"]
            return result
        assert len(body["items"]) <= size
        result += body["items"]
        page += 1


def test_one_invoice_by_hand(hand: ASGIApp) -> None:
    reply = call(hand, "/invoices/I-1")
    assert reply.status == 200
    assert reply.json() == {
        "invoice_id": "I-1",
        "vendor_id": "V-1",
        "invoice_number": "n1",
        "invoice_date": "2025-01-01",
        "due_date": "2025-01-31",
        "amount_cents": 100,
        "amount": "1.00",
        "status": "paid",
    }
    assert call(hand, "/invoices/I-2").json()["status"] == "open"


def test_one_vendor_by_hand(hand: ASGIApp) -> None:
    assert call(hand, "/vendors/V-2").json() == {
        "vendor_id": "V-2",
        "vendor_name": "Beta Co",
        "category": "Freight",
        "terms_days": 45,
    }


@pytest.mark.parametrize(
    ("query", "want"),
    [
        ("", ["I-1", "I-2", "I-3", "I-4"]),
        ("status=paid", ["I-1"]),
        ("status=open", ["I-2", "I-3", "I-4"]),
        ("min_amount_cents=0", ["I-1", "I-2", "I-3", "I-4"]),
        ("min_amount_cents=200", ["I-2", "I-3", "I-4"]),
        ("min_amount_cents=201", ["I-3", "I-4"]),
        ("min_amount_cents=2147483647", []),
        ("vendor_id=V-1", ["I-1", "I-2"]),
        ("vendor_id=V-9", []),
        ("vendor_id=V-1&status=open", ["I-2"]),
        ("page_size=3&page=2", ["I-4"]),
        ("page_size=3&page=3", []),
        ("page=100000&page_size=100", []),
        ("vendor_id=V%2D1", ["I-1", "I-2"]),
    ],
)
def test_filters_by_hand(hand: ASGIApp, query: str, want: list[str]) -> None:
    assert ids(call(hand, "/invoices", query)) == want


def test_list_reports_page_and_total(hand: ASGIApp) -> None:
    body = call(hand, "/invoices", "page=2&page_size=3").json()
    assert (body["page"], body["page_size"], body["total"]) == (2, 3, 4)
    body = call(hand, "/invoices").json()
    assert (body["page"], body["page_size"], body["total"]) == (1, 50, 4)


@pytest.mark.parametrize(
    ("day", "counts", "totals"),
    [
        ("2024-12-31", [0, 0, 0, 0, 0], [0, 0, 0, 0, 0]),
        ("2025-01-01", [1, 0, 0, 0, 0], [100, 0, 0, 0, 0]),
        ("2025-02-01", [2, 1, 0, 0, 0], [600, 100, 0, 0, 0]),
        ("2025-02-10", [0, 2, 0, 0, 0], [0, 600, 0, 0, 0]),
        ("2025-04-01", [0, 1, 2, 0, 0], [0, 800, 600, 0, 0]),
        ("9999-12-31", [0, 0, 0, 0, 3], [0, 0, 0, 0, 1400]),
        ("0001-01-01", [0, 0, 0, 0, 0], [0, 0, 0, 0, 0]),
    ],
)
def test_aging_by_hand(
    hand: ASGIApp, day: str, counts: list[int], totals: list[int]
) -> None:
    reply = call(hand, "/aging", f"as_of={day}")
    assert reply.status == 200
    body = reply.json()
    assert body["as_of"] == day
    assert [b["key"] for b in body["buckets"]] == [
        "current",
        "d1_30",
        "d31_60",
        "d61_90",
        "d91_plus",
    ]
    assert [b["count"] for b in body["buckets"]] == counts
    assert [b["total_cents"] for b in body["buckets"]] == totals
    assert body["open_count"] == sum(counts)
    assert body["open_total_cents"] == sum(totals)


def test_every_route_on_real_data(real: ASGIApp, synth_dir_many: Path) -> None:
    invoices = plain_rows(synth_dir_many, "ap_invoices.csv")
    vendors = plain_rows(synth_dir_many, "vendors.csv")
    assert len(invoices) > 100
    assert len(vendors) > 0
    assert call(real, "/invoices").json()["total"] == len(invoices)
    for row in invoices:
        body = call(real, f"/invoices/{row['invoice_id']}").json()
        assert body["amount_cents"] == int(row["amount_cents"])
        assert body["vendor_id"] == row["vendor_id"]
        assert body["due_date"] == row["due_date"]
    for row in vendors:
        body = call(real, f"/vendors/{row['vendor_id']}").json()
        assert body["vendor_name"] == row["vendor_name"]
        assert body["terms_days"] == int(row["terms_days"])


@pytest.mark.parametrize("size", [1, 7, 100])
def test_paging_covers_every_row_once(
    real: ASGIApp, synth_dir_many: Path, size: int
) -> None:
    rows = plain_rows(synth_dir_many, "ap_invoices.csv")
    got = [item["invoice_id"] for item in all_items(real, "", size)]
    assert len(got) == len(rows) > 0
    assert got == sorted(r["invoice_id"] for r in rows)


def test_both_statuses_exist_in_real_data_and_split_it(real: ASGIApp) -> None:
    opened = all_items(real, "status=open", 100)
    paid = all_items(real, "status=paid", 100)
    assert len(opened) > 0
    assert len(paid) > 0
    assert len(opened) + len(paid) == call(real, "/invoices").json()["total"]


@settings(max_examples=40, deadline=None, suppress_health_check=SLOW)
@given(
    status=st.sampled_from([None, "open", "paid"]),
    low=st.one_of(st.none(), st.integers(0, 3_000_000)),
    vendor=st.sampled_from([None, *[f"V-{n:04d}" for n in range(0, 11)]]),
)
def test_any_filters_equal_a_plain_filter(
    real: ASGIApp,
    synth_dir_many: Path,
    status: str | None,
    low: int | None,
    vendor: str | None,
) -> None:
    invoices = plain_rows(synth_dir_many, "ap_invoices.csv")
    paid = {p["invoice_id"] for p in plain_rows(synth_dir_many, "ap_payments.csv")}
    parts = [("status", status), ("min_amount_cents", low), ("vendor_id", vendor)]
    query = "&".join(f"{k}={v}" for k, v in parts if v is not None)
    got = [item["invoice_id"] for item in all_items(real, query, 100)]
    want = sorted(
        r["invoice_id"]
        for r in invoices
        if (status is None or (r["invoice_id"] in paid) == (status == "paid"))
        and (low is None or int(r["amount_cents"]) >= low)
        and (vendor is None or r["vendor_id"] == vendor)
    )
    assert got == want
    assert set(got) <= {r["invoice_id"] for r in invoices}


@settings(max_examples=60, deadline=None, suppress_health_check=SLOW)
@given(st.dates(date(2024, 12, 1), date(2026, 6, 30)))
def test_aging_totals_equal_the_open_invoices_that_day(
    real: ASGIApp, synth_dir_many: Path, day: date
) -> None:
    payments = plain_rows(synth_dir_many, "ap_payments.csv")
    paid = {
        p["invoice_id"]
        for p in payments
        if date.fromisoformat(p["payment_date"]) <= day
    }
    open_now = [
        r
        for r in plain_rows(synth_dir_many, "ap_invoices.csv")
        if date.fromisoformat(r["invoice_date"]) <= day and r["invoice_id"] not in paid
    ]
    body = call(real, "/aging", f"as_of={day.isoformat()}").json()
    assert body["open_count"] == len(open_now)
    assert body["open_total_cents"] == sum(int(r["amount_cents"]) for r in open_now)
    late = [
        r for r in open_now if date.fromisoformat(r["due_date"]) < day - timedelta(90)
    ]
    assert body["buckets"][4]["count"] == len(late)


def test_real_data_has_open_invoices_on_a_middle_day(real: ASGIApp) -> None:
    assert call(real, "/aging", "as_of=2025-06-30").json()["open_count"] > 0


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize(
    "headers",
    [
        [],
        [(b"x-api-key", b"")],
        [(b"x-api-key", b"wrong-key-0123456789")],
        [(b"x-api-key", KEY[:-1].encode())],
        [(b"x-api-key", (KEY + "x").encode())],
        [(b"x-api-key", KEY.upper().encode())],
        [(b"x-api-key", b"\xff" * 20)],
        [(b"x-api-key", KEY.encode()), (b"x-api-key", KEY.encode())],
        [(b"authorization", KEY.encode())],
    ],
)
def test_missing_or_wrong_key_is_401(
    hand: ASGIApp, path: str, headers: list[tuple[bytes, bytes]]
) -> None:
    reply = call(hand, path, headers=headers)
    assert reply.status == 401
    assert reply.json() == DENIED


@pytest.mark.parametrize("method", ["HEAD", "OPTIONS", "POST", "DELETE"])
def test_other_methods_without_a_key_are_401(hand: ASGIApp, method: str) -> None:
    assert call(hand, "/invoices", method=method, headers=[]).status == 401


def test_header_name_case_does_not_matter(hand: ASGIApp) -> None:
    headers = [(b"X-API-Key", KEY.encode())]
    assert call(hand, "/vendors/V-1", headers=headers).status == 200


def test_key_is_compared_in_constant_time(
    hand: ASGIApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[int, int]] = []

    def spy(a: bytes, b: bytes) -> bool:
        seen.append((len(a), len(b)))
        return False

    monkeypatch.setattr("ledgerpower.api.app.hmac.compare_digest", spy)
    assert call(hand, "/invoices", headers=[(b"x-api-key", b"short")]).status == 401
    assert seen == [(32, 32)]


@pytest.mark.parametrize(
    "method", ["HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]
)
def test_only_get_is_allowed(hand: ASGIApp, method: str) -> None:
    reply = call(hand, "/invoices", method=method)
    assert reply.status == 405
    assert reply.headers["allow"] == "GET"
    if method == "HEAD":
        assert reply.body == b""
    else:
        assert reply.json() == {
            "error": {"code": "method_not_allowed", "message": "only GET is allowed"}
        }


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/invoices/I-9", "invoice not found"),
        ("/vendors/V-9", "vendor not found"),
        ("/", "no such route"),
        ("/invoices/", "no such route"),
        ("/invoices/I-1/x", "no such route"),
        ("/vendors", "no such route"),
        ("/aging/", "no such route"),
        ("invoices", "no such route"),
        ("//invoices", "no such route"),
    ],
)
def test_not_found(hand: ASGIApp, path: str, message: str) -> None:
    reply = call(hand, path)
    assert reply.status == 404
    assert reply.json() == {"error": {"code": "not_found", "message": message}}


WHOLE = "min_amount_cents must be a whole number from 0 to 2147483647"
PAGE = "page must be a whole number from 1 to 100000"
SIZE = "page_size must be a whole number from 1 to 100"
DAY = "as_of must be a date as YYYY-MM-DD"
BROKEN = "the query string is not valid"


@pytest.mark.parametrize(
    ("path", "query", "message"),
    [
        ("/invoices", "status=Open", "status must be open or paid"),
        ("/invoices", "status=", "status must be open or paid"),
        ("/invoices", "min_amount_cents=-1", WHOLE),
        ("/invoices", "min_amount_cents=1.5", WHOLE),
        ("/invoices", "min_amount_cents=2147483648", WHOLE),
        ("/invoices", "min_amount_cents=" + "1" * 11, WHOLE),
        ("/invoices", "min_amount_cents=%EF%BC%91", WHOLE),
        ("/invoices", "min_amount_cents=+1", WHOLE),
        ("/invoices", "vendor_id=%3D1", "vendor_id is not a plain id"),
        ("/invoices", "vendor_id=", "vendor_id is not a plain id"),
        ("/invoices", "vendor_id=" + "a" * 33, "vendor_id is not a plain id"),
        ("/invoices", "page=0", PAGE),
        ("/invoices", "page=100001", PAGE),
        ("/invoices", "page=x", PAGE),
        ("/invoices", "page_size=0", SIZE),
        ("/invoices", "page_size=101", SIZE),
        ("/invoices", "limit=5", "unknown query parameter"),
        ("/invoices", "page=1&page=2", "a query parameter repeats"),
        ("/invoices", "page", BROKEN),
        ("/invoices", "page=1&&", BROKEN),
        ("/invoices", "&".join(f"a{n}=1" for n in range(11)), BROKEN),
        (
            "/invoices",
            "&".join(f"a{n}=1" for n in range(10)),
            "unknown query parameter",
        ),
        ("/invoices", "vendor_id=" + "a" * 1000, BROKEN),
        ("/invoices/I-1", "x=1", "unknown query parameter"),
        ("/vendors/V-1", "page=1", "unknown query parameter"),
        ("/invoices/%3D", "", "the invoice id is not a plain id"),
        ("/vendors/=cmd", "", "the vendor id is not a plain id"),
        ("/vendors/" + "a" * 33, "", "the vendor id is not a plain id"),
        ("/aging", "", "as_of is required"),
        ("/aging", "as_of=", DAY),
        ("/aging", "as_of=2025-02-30", DAY),
        ("/aging", "as_of=20250101", DAY),
        ("/aging", "as_of=0000-01-01", DAY),
        ("/aging", "as_of=2025-01-01%0A", DAY),
        ("/aging", "as_of=2025-01-01&page=1", "unknown query parameter"),
    ],
)
def test_bad_requests(hand: ASGIApp, path: str, query: str, message: str) -> None:
    reply = call(hand, path, query)
    assert reply.status == 400, reply.body
    assert reply.json() == {"error": {"code": "bad_request", "message": message}}


def test_non_ascii_query_bytes_are_400(hand: ASGIApp) -> None:
    reply = call(hand, "/invoices", b"vendor_id=\xff")
    assert reply.json()["error"]["message"] == BROKEN


def test_query_length_edge(hand: ASGIApp) -> None:
    fits = "vendor_id=" + "a" * 990
    assert len(fits) == 1000
    reply = call(hand, "/invoices", fits)
    assert reply.json()["error"]["message"] == "vendor_id is not a plain id"
    assert call(hand, "/invoices", fits + "a").json()["error"]["message"] == BROKEN


def test_response_headers(hand: ASGIApp) -> None:
    reply = call(hand, "/vendors/V-1")
    assert reply.headers == {
        "content-type": "application/json",
        "content-length": str(len(reply.body)),
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
    }


def test_failure_inside_gives_a_plain_500(
    hand: ASGIApp, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def boom(*args: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(Store, "find_invoices", boom)
    reply = call(hand, "/invoices")
    assert reply.status == 500
    assert reply.json() == {
        "error": {"code": "internal_error", "message": "internal error"}
    }
    assert b"secret" not in reply.body
    assert b"Traceback" not in reply.body
    assert "secret detail" in caplog.text


@settings(max_examples=300, deadline=None, suppress_health_check=SLOW)
@given(
    path=st.one_of(
        st.sampled_from(["/invoices", "/aging", "/invoices/I-1", "/vendors/V-1"]),
        st.text(max_size=40),
        st.text(max_size=40).map(lambda t: "/invoices/" + t),
    ),
    query=st.one_of(
        st.binary(max_size=60),
        st.lists(
            st.tuples(
                st.sampled_from(
                    [
                        "status",
                        "min_amount_cents",
                        "vendor_id",
                        "page",
                        "page_size",
                        "as_of",
                    ]
                ),
                st.text(max_size=12),
            ),
            max_size=4,
        ).map(lambda rows: "&".join(f"{k}={v}" for k, v in rows).encode("utf-8")),
    ),
    method=st.sampled_from(["GET", "HEAD", "POST"]),
    keyed=st.booleans(),
    other=st.binary(max_size=30),
)
def test_random_requests_never_fail_inside(
    hand: ASGIApp, path: str, query: bytes, method: str, keyed: bool, other: bytes
) -> None:
    headers = [(b"x-api-key", KEY.encode() if keyed else other)]
    reply = call(hand, path, query, method, headers)
    if not keyed and other != KEY.encode():
        assert reply.status == 401
    else:
        assert reply.status in (200, 400, 404, 405)
    if method != "HEAD":
        json.loads(reply.body)


@pytest.mark.parametrize(
    "key", ["", "a" * 15, "a" * 129, "has a space in the key", "\u00e9" * 20]
)
def test_weak_key_refuses_to_start(tmp_path: Path, key: str) -> None:
    message = "LEDGERPOWER_API_KEY must be set to 16 to 128 visible ASCII characters"
    with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
        make_app(hand_data(tmp_path), key)


def test_unset_key_refuses_to_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    message = "LEDGERPOWER_API_KEY must be set to 16 to 128 visible ASCII characters"
    with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
        create_app(hand_data(tmp_path))


@pytest.mark.parametrize("key", ["a" * 16, "~" * 128])
def test_key_length_edges_are_accepted(tmp_path: Path, key: str) -> None:
    app = make_app(hand_data(tmp_path), key)
    reply = call(app, "/vendors/V-1", headers=[(b"x-api-key", key.encode())])
    assert reply.status == 200


def test_files_are_read_once_at_start(tmp_path: Path) -> None:
    data = hand_data(tmp_path)
    app = make_app(data)
    paths = ["/invoices", "/invoices/I-2", "/vendors/V-1"]
    before = [call(app, path).body for path in paths]
    aging = call(app, "/aging", "as_of=2025-02-01").body
    write_data(data, "V-1,Changed,Other,1\n", "", "I-2,2025-01-05,200\n")
    assert call(make_app(data), "/invoices").json()["total"] == 0
    assert [call(app, path).body for path in paths] == before
    assert call(app, "/aging", "as_of=2025-02-01").body == aging
    for name in ("vendors.csv", "ap_invoices.csv", "ap_payments.csv"):
        (data / name).unlink()
    assert [call(app, path).body for path in paths] == before


def test_the_readme_placeholder_key_is_refused(tmp_path: Path) -> None:
    message = (
        "LEDGERPOWER_API_KEY is the placeholder from docs/setup.md, set your own key"
    )
    with pytest.raises(ConfigError, match=f"^{re.escape(message)}$"):
        make_app(hand_data(tmp_path), "choose-your-own-long-key")


def test_lifespan_messages(hand: ASGIApp) -> None:
    import asyncio

    inbox = [
        {"type": "lifespan.startup"},
        {"type": "lifespan.other"},
        {"type": "lifespan.shutdown"},
    ]
    sent: list[str] = []

    async def receive() -> dict[str, Any]:
        return inbox.pop(0)

    async def send(message: Any) -> None:
        sent.append(message["type"])

    async def go() -> None:
        await hand({"type": "lifespan"}, receive, send)

    asyncio.run(go())
    assert sent == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


def test_websocket_is_closed(hand: ASGIApp) -> None:
    assert run_app(hand, {"type": "websocket"}) == [
        {"type": "websocket.close", "code": 1008}
    ]


def test_unknown_scope_is_an_error(hand: ASGIApp) -> None:
    message = "unsupported ASGI scope type"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        run_app(hand, {"type": "other"})
