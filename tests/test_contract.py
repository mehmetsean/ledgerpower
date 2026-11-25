import json
import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledgerpower.api.app import (
    DEFAULT_PAGE_SIZE,
    KEY_HEADER,
    QUERY_PARAMS,
    ASGIApp,
    find_route,
)
from ledgerpower.api.data import STATUSES
from tests.api_support import Reply, call, hand_data, make_app
from tests.contract import errors

ROOT = Path(__file__).resolve().parent.parent
SPEC: dict[str, Any] = json.loads(
    (ROOT / "connector" / "apiDefinition.swagger.json").read_text(encoding="utf-8")
)
OPERATIONS = {
    item["get"]["operationId"]: (path, item["get"])
    for path, item in SPEC["paths"].items()
}


def parameter(operation: str, name: str) -> dict[str, Any]:
    found = [p for p in OPERATIONS[operation][1]["parameters"] if p["name"] == name]
    assert len(found) == 1
    result: dict[str, Any] = found[0]
    return result


def validate(operation: str, reply: Reply) -> None:
    documented = OPERATIONS[operation][1]["responses"]
    assert str(reply.status) in documented, (operation, reply.status)
    assert reply.headers["content-type"] in SPEC["produces"]
    schema = documented[str(reply.status)]["schema"]
    assert errors(SPEC, schema, reply.json()) == []


@pytest.fixture(scope="module")
def real(synth_dir_many: Path) -> ASGIApp:
    return make_app(synth_dir_many)


@pytest.fixture(scope="module")
def hand(tmp_path_factory: pytest.TempPathFactory) -> ASGIApp:
    return make_app(hand_data(tmp_path_factory.mktemp("contract")))


def test_every_operation_has_a_route_and_nothing_else() -> None:
    assert set(OPERATIONS) == set(QUERY_PARAMS)
    for operation, (path, _) in OPERATIONS.items():
        filled = path.replace("{invoice_id}", "x").replace("{vendor_id}", "x")
        assert find_route(filled)[0] == operation


def test_query_parameters_are_the_ones_the_app_accepts() -> None:
    for operation, (path, item) in OPERATIONS.items():
        query = [p["name"] for p in item["parameters"] if p["in"] == "query"]
        assert tuple(query) == QUERY_PARAMS[operation]
        in_path = [p["name"] for p in item["parameters"] if p["in"] == "path"]
        assert in_path == re.findall(r"\{([a-z_]+)\}", path)


def test_key_header_name_matches() -> None:
    name = SPEC["securityDefinitions"]["api_key"]["name"]
    assert name.lower().encode() == KEY_HEADER


def test_documented_choices_and_defaults_match_the_app(hand: ASGIApp) -> None:
    assert tuple(parameter("listInvoices", "status")["enum"]) == STATUSES
    assert parameter("listInvoices", "page_size")["default"] == DEFAULT_PAGE_SIZE
    assert (
        call(hand, "/invoices").json()["page"]
        == parameter("listInvoices", "page")["default"]
    )


@pytest.mark.parametrize("name", ["min_amount_cents", "page", "page_size"])
def test_documented_limits_are_the_limits(hand: ASGIApp, name: str) -> None:
    item = parameter("listInvoices", name)
    for value, status in (
        (item["minimum"], 200),
        (item["maximum"], 200),
        (item["minimum"] - 1, 400),
        (item["maximum"] + 1, 400),
    ):
        reply = call(hand, "/invoices", f"{name}={value}")
        assert reply.status == status, (name, value)
        validate("listInvoices", reply)


def test_documented_id_pattern_is_the_path_rule(hand: ASGIApp) -> None:
    pattern = parameter("getInvoice", "invoice_id")["pattern"]
    for text in ["I-1", "a" * 32, "a" * 33, "_a", "-a", "a b", "a_b-C9"]:
        fits = re.fullmatch(pattern.strip("^$"), text) is not None
        for operation, path in (("getInvoice", "invoices"), ("getVendor", "vendors")):
            reply = call(hand, f"/{path}/{text}")
            assert (reply.status != 400) == fits, text
            validate(operation, reply)


def test_every_response_on_real_data_fits(real: ASGIApp, synth_dir_many: Path) -> None:
    first = call(real, "/invoices", "page_size=100")
    validate("listInvoices", first)
    total = first.json()["total"]
    assert total > 100
    seen = 0
    for page in range(1, total // 100 + 2):
        reply = call(real, "/invoices", f"page={page}&page_size=100")
        validate("listInvoices", reply)
        for item in reply.json()["items"]:
            single = call(real, f"/invoices/{item['invoice_id']}")
            validate("getInvoice", single)
            vendor = call(real, f"/vendors/{item['vendor_id']}")
            assert vendor.status == 200
            validate("getVendor", vendor)
            seen += 1
    assert seen == total
    for day in ("2024-01-01", "2025-03-31", "2025-12-31", "9999-12-31"):
        validate("getAging", call(real, "/aging", f"as_of={day}"))


@pytest.mark.parametrize(
    ("operation", "path", "query", "status"),
    [
        ("listInvoices", "/invoices", "page=0", 400),
        ("getInvoice", "/invoices/nope", "", 404),
        ("getVendor", "/vendors/nope", "", 404),
        ("getAging", "/aging", "", 400),
    ],
)
def test_error_responses_fit(
    hand: ASGIApp, operation: str, path: str, query: str, status: int
) -> None:
    reply = call(hand, path, query)
    assert reply.status == status
    validate(operation, reply)
    no_key = call(hand, path, query, headers=[])
    assert no_key.status == 401
    validate(operation, no_key)
    wrong = call(hand, path, query, method="POST")
    assert wrong.status == 405
    validate(operation, wrong)


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_server_failure_fits(
    hand: ASGIApp, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    def boom(*args: object) -> None:
        raise RuntimeError("x")

    monkeypatch.setattr("ledgerpower.api.app.parse_query", boom)
    path = OPERATIONS[operation][0]
    filled = path.replace("{invoice_id}", "I-1").replace("{vendor_id}", "V-1")
    reply = call(hand, filled)
    assert reply.status == 500
    validate(operation, reply)


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    operation=st.sampled_from(sorted(OPERATIONS)),
    key=st.sampled_from(["API-000011", "V-0001", "nope", "=x"]),
    values=st.dictionaries(
        st.sampled_from(
            ["status", "min_amount_cents", "vendor_id", "page", "page_size", "as_of"]
        ),
        st.sampled_from(["open", "paid", "1", "100", "0", "V-0001", "2025-06-30", ""]),
        max_size=3,
    ),
)
def test_any_response_fits_the_definition(
    real: ASGIApp, operation: str, key: str, values: dict[str, str]
) -> None:
    path = OPERATIONS[operation][0]
    filled = path.replace("{invoice_id}", key).replace("{vendor_id}", key)
    query = "&".join(f"{k}={v}" for k, v in values.items())
    validate(operation, call(real, filled, query))


GOOD = {
    "invoice_id": "I-1",
    "vendor_id": "V-1",
    "invoice_number": "n",
    "invoice_date": "2025-01-01",
    "due_date": "2025-01-31",
    "amount_cents": 100,
    "amount": "1.00",
    "status": "open",
}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"invoice_id": 1}, "$.invoice_id: not string"),
        ({"invoice_id": "I-1\n"}, "$.invoice_id: pattern"),
        ({"amount_cents": True}, "$.amount_cents: not integer"),
        ({"amount_cents": 1.0}, "$.amount_cents: not integer"),
        ({"amount_cents": -1}, "$.amount_cents: below the minimum"),
        ({"amount_cents": 2147483648}, "$.amount_cents: above the maximum"),
        ({"due_date": "2025-02-30"}, "$.due_date: not a date"),
        ({"status": "closed"}, "$.status: not in the list"),
        ({"extra": 1}, "$: extra is not allowed"),
    ],
)
def test_validator_finds_a_wrong_value(change: dict[str, object], message: str) -> None:
    schema = {"$ref": "#/definitions/Invoice"}
    assert errors(SPEC, schema, GOOD) == []
    assert errors(SPEC, schema, GOOD | change) == [message]


def test_validator_finds_missing_keys_and_list_sizes() -> None:
    schema = {"$ref": "#/definitions/Invoice"}
    short = {k: v for k, v in GOOD.items() if k != "status"}
    assert errors(SPEC, schema, short) == ["$: status is missing"]
    listing = {"type": "array", "minItems": 1, "maxItems": 1, "items": schema}
    assert errors(SPEC, listing, []) == ["$: too few items"]
    assert errors(SPEC, listing, [GOOD, GOOD]) == ["$: too many items"]
    whole = {"type": "integer", "format": "int32"}
    assert errors(SPEC, whole, 2**31) == ["$: outside the format"]


def test_validator_refuses_a_schema_key_it_does_not_know() -> None:
    message = "unsupported schema keys ['maxLength']"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        errors(SPEC, {"type": "string", "maxLength": 1}, "ab")
