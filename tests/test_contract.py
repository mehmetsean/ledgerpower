import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ledgerpower.aging import BUCKET_KEYS
from ledgerpower.api.app import (
    DEFAULT_PAGE_SIZE,
    ERROR_CODES,
    KEY_HEADER,
    MAX_PAGE,
    MAX_PAGE_SIZE,
    QUERY_PARAMS,
    ASGIApp,
    find_route,
)
from ledgerpower.api.data import MAX_TERMS, STATUSES
from ledgerpower.money import MAX_CENTS, cents_to_amount
from ledgerpower.synthmap import ID_PATTERN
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
    assert str(reply.status) in documented, (
        f"{operation}: status {reply.status} is not documented"
    )
    kind = reply.headers["content-type"]
    assert kind in SPEC["produces"], f"{operation}: content type {kind} is not listed"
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


DOCUMENTED = sorted(
    (operation, code)
    for operation, (_, item) in OPERATIONS.items()
    for code in item["responses"]
)


@pytest.mark.parametrize(("operation", "code"), DOCUMENTED)
def test_every_documented_status_happens_and_fits(
    hand: ASGIApp, monkeypatch: pytest.MonkeyPatch, operation: str, code: str
) -> None:
    path = OPERATIONS[operation][0]
    key = "nope" if code == "404" else "I-1" if operation == "getInvoice" else "V-1"
    filled = path.replace("{invoice_id}", key).replace("{vendor_id}", key)
    query = "as_of=2025-02-01" if operation == "getAging" else ""
    if code == "400":
        query = "unknown=1"
    if code == "500":

        def boom(*args: object) -> None:
            raise RuntimeError("x")

        monkeypatch.setattr("ledgerpower.api.app.parse_query", boom)
    reply = call(
        hand,
        filled,
        query,
        method="POST" if code == "405" else "GET",
        headers=[] if code == "401" else None,
    )
    assert reply.status == int(code)
    validate(operation, reply)
    if code != "200":
        assert reply.json()["error"]["code"] == STATUS_CODES[code]


STATUS_CODES = {
    "400": "bad_request",
    "401": "unauthorized",
    "404": "not_found",
    "405": "method_not_allowed",
    "500": "internal_error",
}


def test_every_error_status_in_the_definition_has_a_pinned_code() -> None:
    assert {code for _, code in DOCUMENTED} == {"200", *STATUS_CODES}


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


@pytest.mark.parametrize(
    ("schema", "message"),
    [
        (
            {"type": "string", "maxLength": 1},
            "unsupported keys ['maxLength'] for string",
        ),
        ({"type": "string", "minimum": 1}, "unsupported keys ['minimum'] for string"),
        (
            {"type": "integer", "pattern": "a"},
            "unsupported keys ['pattern'] for integer",
        ),
        (
            {"type": "array", "items": {"type": "string"}, "properties": {}},
            "unsupported keys ['properties'] for array",
        ),
        ({"type": "object", "items": {}}, "unsupported keys ['items'] for object"),
        ({"type": "string", "format": "uuid"}, "unsupported format uuid for string"),
        ({"type": "integer", "format": "date"}, "unsupported format date for integer"),
        (
            {"type": "object", "format": "date"},
            "unsupported keys ['format'] for object",
        ),
        ({"type": "number"}, "unsupported type number"),
        ({"description": "d"}, "unsupported type None"),
        ({"type": "array"}, "an array needs items"),
        (
            {"type": "object", "additionalProperties": {}},
            "additionalProperties must be true or false",
        ),
        (
            {"type": "object", "properties": {"a": {"type": "x"}}},
            "unsupported type x",
        ),
        (
            {"type": "array", "items": {"type": "string", "format": "x"}},
            "unsupported format x for string",
        ),
        (
            {"$ref": "#/definitions/Vendor", "type": "object"},
            "keys beside $ref ['type']",
        ),
        (
            {"$ref": "#/definitions/Nothing"},
            "unknown reference #/definitions/Nothing",
        ),
        ({"$ref": "Vendor"}, "unknown reference Vendor"),
    ],
)
def test_validator_refuses_a_schema_it_cannot_check(
    schema: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        errors(SPEC, schema, 0)


ERROR_REPLY = b'{"error": {"code": "not_found", "message": "m"}}'
JSON_TYPE = {"content-type": "application/json"}


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (
            Reply(404, JSON_TYPE, ERROR_REPLY),
            "getAging: status 404 is not documented",
        ),
        (
            Reply(400, {"content-type": "text/html"}, ERROR_REPLY),
            "getAging: content type text/html is not listed",
        ),
        (Reply(400, JSON_TYPE, b"{}"), "$: error is missing"),
    ],
)
def test_validate_refuses_a_wrong_reply(reply: Reply, message: str) -> None:
    with pytest.raises(AssertionError, match=re.escape(message)):
        validate("getAging", reply)


NOTES = ("description", "x-ms-summary", "x-ms-url-encoding")


def bare(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: bare(v) for k, v in node.items() if k not in NOTES}
    if isinstance(node, list):
        return [bare(v) for v in node]
    return node


def contract(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "basePath": spec["basePath"],
        "produces": spec["produces"],
        "operations": {
            item["operationId"]: {
                "route": f"{method} {path}",
                "parameters": bare(item["parameters"]),
                "responses": {
                    code: bare(reply["schema"])
                    for code, reply in item["responses"].items()
                },
            }
            for path, entry in spec["paths"].items()
            for method, item in entry.items()
        },
        "definitions": bare(spec["definitions"]),
    }


def text(**more: object) -> dict[str, object]:
    return {"type": "string", **more}


def whole(form: str, **more: object) -> dict[str, object]:
    return {"type": "integer", "format": form, **more}


def closed(**props: object) -> dict[str, object]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props),
        "properties": props,
    }


def ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/definitions/{name}"}


def listing(name: str, **more: object) -> dict[str, object]:
    return {"type": "array", "items": ref(name), **more}


def taken(name: str, place: str, needed: bool, schema: dict[str, object]) -> object:
    return {"name": name, "in": place, "required": needed, **schema}


def route(path: str, found: str, parameters: list[object], *codes: str) -> object:
    replies = {code: ref("Error") for code in codes}
    return {
        "route": f"get {path}",
        "parameters": parameters,
        "responses": {"200": ref(found), **replies},
    }


PLAIN_ID = text(pattern=f"^{ID_PATTERN.pattern}$")
DAY = text(format="date")
UNITS = len(str(MAX_CENTS // 100))
COUNT = whole("int32", minimum=0)
EXPECTED: dict[str, Any] = {
    "basePath": "/",
    "produces": ["application/json"],
    "operations": {
        "listInvoices": route(
            "/invoices",
            "InvoiceList",
            [
                taken("status", "query", False, text(enum=list(STATUSES))),
                taken(
                    "min_amount_cents",
                    "query",
                    False,
                    whole("int64", minimum=0, maximum=MAX_CENTS),
                ),
                taken("vendor_id", "query", False, PLAIN_ID),
                taken(
                    "page",
                    "query",
                    False,
                    whole("int32", minimum=1, maximum=MAX_PAGE, default=1),
                ),
                taken(
                    "page_size",
                    "query",
                    False,
                    whole(
                        "int32",
                        minimum=1,
                        maximum=MAX_PAGE_SIZE,
                        default=DEFAULT_PAGE_SIZE,
                    ),
                ),
            ],
            "400",
            "401",
            "405",
            "500",
        ),
        "getInvoice": route(
            "/invoices/{invoice_id}",
            "Invoice",
            [taken("invoice_id", "path", True, PLAIN_ID)],
            "400",
            "401",
            "404",
            "405",
            "500",
        ),
        "getVendor": route(
            "/vendors/{vendor_id}",
            "Vendor",
            [taken("vendor_id", "path", True, PLAIN_ID)],
            "400",
            "401",
            "404",
            "405",
            "500",
        ),
        "getAging": route(
            "/aging",
            "Aging",
            [taken("as_of", "query", True, DAY)],
            "400",
            "401",
            "405",
            "500",
        ),
    },
    "definitions": {
        "Invoice": closed(
            invoice_id=PLAIN_ID,
            vendor_id=PLAIN_ID,
            invoice_number=text(),
            invoice_date=DAY,
            due_date=DAY,
            amount_cents=whole("int64", minimum=0, maximum=MAX_CENTS),
            amount=text(pattern=f"^[0-9]{{1,{UNITS}}}[.][0-9]{{2}}$"),
            status=text(enum=list(STATUSES)),
        ),
        "InvoiceList": closed(
            items=listing("Invoice", maxItems=MAX_PAGE_SIZE),
            page=whole("int32", minimum=1),
            page_size=whole("int32", minimum=1, maximum=MAX_PAGE_SIZE),
            total=COUNT,
        ),
        "Vendor": closed(
            vendor_id=PLAIN_ID,
            vendor_name=text(),
            category=text(),
            terms_days=whole("int32", minimum=0, maximum=MAX_TERMS),
        ),
        "AgingBucket": closed(
            key=text(enum=list(BUCKET_KEYS)),
            label=text(),
            count=COUNT,
            total_cents=whole("int64", minimum=0),
        ),
        "Aging": closed(
            as_of=DAY,
            buckets=listing(
                "AgingBucket", minItems=len(BUCKET_KEYS), maxItems=len(BUCKET_KEYS)
            ),
            open_count=COUNT,
            open_total_cents=whole("int64", minimum=0),
        ),
        "Error": closed(
            error=closed(code=text(enum=list(ERROR_CODES.values())), message=text())
        ),
    },
}


def test_the_definition_is_the_contract_of_the_app() -> None:
    assert contract(SPEC) == EXPECTED


def test_the_longest_and_shortest_amounts_fit_the_pattern() -> None:
    schema = SPEC["definitions"]["Invoice"]["properties"]["amount"]
    for cents in (0, MAX_CENTS):
        assert errors(SPEC, bare(schema), str(cents_to_amount(cents))) == []


Edit = Callable[[Any], object]


def of(doc: Any, name: str) -> Any:
    return doc["definitions"][name]


def first(doc: Any, path: str, number: int = 0) -> Any:
    return doc["paths"][path]["get"]["parameters"][number]


EDITS: list[tuple[str, Edit]] = [
    ("Vendor without required", lambda d: of(d, "Vendor").pop("required")),
    ("Vendor open", lambda d: of(d, "Vendor").pop("additionalProperties")),
    ("Aging without required", lambda d: of(d, "Aging").pop("required")),
    ("Aging open", lambda d: of(d, "Aging").pop("additionalProperties")),
    ("Aging one key short", lambda d: of(d, "Aging")["required"].pop()),
    (
        "inner error open",
        lambda d: of(d, "Error")["properties"]["error"].pop("additionalProperties"),
    ),
    (
        "extra error code",
        lambda d: of(d, "Error")["properties"]["error"]["properties"]["code"][
            "enum"
        ].append("other"),
    ),
    (
        "extra bucket key",
        lambda d: of(d, "AgingBucket")["properties"]["key"]["enum"].append("x"),
    ),
    (
        "extra status",
        lambda d: first(d, "/invoices")["enum"].append("void"),
    ),
    (
        "wrong vendor_id path pattern",
        lambda d: first(d, "/vendors/{vendor_id}").update(pattern="^.*$"),
    ),
    (
        "wrong vendor_id filter pattern",
        lambda d: first(d, "/invoices", 2).update(pattern="^.*$"),
    ),
    (
        "wrong vendor_id response pattern",
        lambda d: of(d, "Vendor")["properties"]["vendor_id"].update(pattern="^.*$"),
    ),
    (
        "status type integer",
        lambda d: first(d, "/invoices").update(type="integer"),
    ),
    (
        "response status type integer",
        lambda d: of(d, "Invoice")["properties"]["status"].update(type="integer"),
    ),
    (
        "min_amount_cents type string",
        lambda d: first(d, "/invoices", 1).update(type="string"),
    ),
    ("as_of not required", lambda d: first(d, "/aging").update(required=False)),
    ("as_of without a format", lambda d: first(d, "/aging").pop("format")),
    ("as_of in the path", lambda d: first(d, "/aging").update({"in": "path"})),
    ("base path", lambda d: d.update(basePath="/v2")),
    (
        "terms limit",
        lambda d: of(d, "Vendor")["properties"]["terms_days"].update(maximum=99999),
    ),
    (
        "page limit",
        lambda d: of(d, "InvoiceList")["properties"]["items"].update(maxItems=101),
    ),
    (
        "undocumented 405",
        lambda d: d["paths"]["/aging"]["get"]["responses"].pop("405"),
    ),
]


@pytest.mark.parametrize("edit", [pytest.param(e, id=n) for n, e in EDITS])
def test_each_wrong_edit_breaks_the_contract(edit: Edit) -> None:
    changed = copy.deepcopy(SPEC)
    edit(changed)
    assert contract(changed) != EXPECTED


GOOD_VALUES = {
    "status": "open",
    "min_amount_cents": "1",
    "vendor_id": "V-1",
    "page": "1",
    "page_size": "1",
    "as_of": "2025-02-01",
    "invoice_id": "I-1",
}


def ask(app: ASGIApp, operation: str, values: dict[str, str]) -> Reply:
    path, item = OPERATIONS[operation]
    query = []
    for entry in item["parameters"]:
        name = entry["name"]
        if name not in values:
            continue
        if entry["in"] == "path":
            path = path.replace("{" + name + "}", values[name])
        else:
            query.append(f"{name}={values[name]}")
    return call(app, SPEC["basePath"].rstrip("/") + path, "&".join(query))


EVERY_PARAMETER = [
    (operation, entry["name"])
    for operation, (_, item) in OPERATIONS.items()
    for entry in item["parameters"]
]


@pytest.mark.parametrize(("operation", "name"), EVERY_PARAMETER)
def test_parameter_rules_are_the_app_rules(
    hand: ASGIApp, operation: str, name: str
) -> None:
    item = parameter(operation, name)
    values = {
        entry["name"]: GOOD_VALUES[entry["name"]]
        for entry in OPERATIONS[operation][1]["parameters"]
    }
    assert ask(hand, operation, values).status == 200
    if item["in"] == "query":
        without = {k: v for k, v in values.items() if k != name}
        status = ask(hand, operation, without).status
        assert status == (400 if item["required"] else 200)
    wrong = []
    if item["type"] == "integer":
        wrong = ["abc", "1.5"]
    elif "enum" in item:
        wrong = ["abc"]
    elif "pattern" in item:
        wrong = ["_a", "a" * 33]
    elif item.get("format") == "date":
        wrong = ["2025-02-30", "1"]
    assert wrong
    for value in wrong:
        assert ask(hand, operation, values | {name: value}).status == 400, value


@pytest.mark.parametrize(
    ("operation", "name"),
    [
        ("getInvoice", "Invoice"),
        ("getVendor", "Vendor"),
        ("getAging", "Aging"),
        ("listInvoices", "InvoiceList"),
    ],
)
def test_reply_keys_are_exactly_the_properties(
    hand: ASGIApp, operation: str, name: str
) -> None:
    values = {
        entry["name"]: GOOD_VALUES[entry["name"]]
        for entry in OPERATIONS[operation][1]["parameters"]
        if entry["required"]
    }
    body = ask(hand, operation, values).json()
    assert list(body) == list(SPEC["definitions"][name]["properties"])
