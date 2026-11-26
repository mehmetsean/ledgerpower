import hashlib
import hmac
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable, MutableMapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from ledgerpower.api.data import STATUSES, Invoice, Store, Vendor, load_store
from ledgerpower.money import MAX_CENTS, cents_to_amount
from ledgerpower.synthmap import ID_PATTERN, SynthError, parse_date

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

API_KEY_ENV = "LEDGERPOWER_API_KEY"
KEY_HEADER = b"x-api-key"
KEY_PATTERN = re.compile(r"[!-~]{16,128}")
PLACEHOLDER_KEY = "choose-your-own-long-key"
ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    404: "not_found",
    405: "method_not_allowed",
    500: "internal_error",
}
MAX_QUERY_BYTES = 1000
MAX_FIELDS = 10
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100
MAX_PAGE = 100_000
QUERY_PARAMS = {
    "listInvoices": (
        "status",
        "min_amount_cents",
        "vendor_id",
        "page",
        "page_size",
    ),
    "getInvoice": (),
    "getVendor": (),
    "getAging": ("as_of",),
}
LOG = logging.getLogger("ledgerpower.api")


class ConfigError(Exception):
    pass


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def bad_request(message: str) -> ApiError:
    return ApiError(400, message)


def not_found(message: str) -> ApiError:
    return ApiError(404, message)


def authorized(headers: Sequence[tuple[bytes, bytes]], digest: bytes) -> bool:
    values = [value for name, value in headers if name.lower() == KEY_HEADER]
    if len(values) != 1:
        return False
    return hmac.compare_digest(hashlib.sha256(values[0]).digest(), digest)


def parse_query(raw: bytes, allowed: Sequence[str]) -> dict[str, str]:
    broken = "the query string is not valid"
    if len(raw) > MAX_QUERY_BYTES:
        raise bad_request(broken)
    if not raw:
        return {}
    try:
        pairs = parse_qsl(
            raw.decode("ascii"),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=MAX_FIELDS,
        )
    except ValueError:
        raise bad_request(broken) from None
    result: dict[str, str] = {}
    for name, value in pairs:
        if name not in allowed:
            raise bad_request("unknown query parameter")
        if name in result:
            raise bad_request("a query parameter repeats")
        result[name] = value
    return result


def whole_number(text: str, name: str, low: int, high: int) -> int:
    if text.isascii() and text.isdigit() and len(text) <= len(str(high)):
        if low <= int(text) <= high:
            return int(text)
    raise bad_request(f"{name} must be a whole number from {low} to {high}")


def check_path_id(text: str, what: str) -> str:
    if ID_PATTERN.fullmatch(text) is None:
        raise bad_request(f"the {what} id is not a plain id")
    return text


def invoice_body(item: Invoice) -> dict[str, object]:
    return {
        "invoice_id": item.invoice_id,
        "vendor_id": item.vendor_id,
        "invoice_number": item.invoice_number,
        "invoice_date": item.invoice_date.isoformat(),
        "due_date": item.due_date.isoformat(),
        "amount_cents": item.amount_cents,
        "amount": str(cents_to_amount(item.amount_cents)),
        "status": item.status,
    }


def vendor_body(item: Vendor) -> dict[str, object]:
    return {
        "vendor_id": item.vendor_id,
        "vendor_name": item.vendor_name,
        "category": item.category,
        "terms_days": item.terms_days,
    }


def list_invoices(store: Store, query: dict[str, str]) -> dict[str, object]:
    status = query.get("status")
    if status is not None and status not in STATUSES:
        raise bad_request("status must be open or paid")
    low = None
    if "min_amount_cents" in query:
        low = whole_number(query["min_amount_cents"], "min_amount_cents", 0, MAX_CENTS)
    vendor_id = query.get("vendor_id")
    if vendor_id is not None and ID_PATTERN.fullmatch(vendor_id) is None:
        raise bad_request("vendor_id is not a plain id")
    page = whole_number(query.get("page", "1"), "page", 1, MAX_PAGE)
    size = whole_number(
        query.get("page_size", str(DEFAULT_PAGE_SIZE)),
        "page_size",
        1,
        MAX_PAGE_SIZE,
    )
    found = store.find_invoices(status, low, vendor_id)
    start = (page - 1) * size
    return {
        "items": [invoice_body(item) for item in found[start : start + size]],
        "page": page,
        "page_size": size,
        "total": len(found),
    }


def aging_report(store: Store, query: dict[str, str]) -> dict[str, object]:
    if "as_of" not in query:
        raise bad_request("as_of is required")
    try:
        as_of: date = parse_date(query["as_of"], "as_of")
    except SynthError:
        raise bad_request("as_of must be a date as YYYY-MM-DD") from None
    buckets = store.aging(as_of)
    return {
        "as_of": as_of.isoformat(),
        "buckets": [
            {
                "key": b.key,
                "label": b.label,
                "count": b.count,
                "total_cents": b.total_cents,
            }
            for b in buckets
        ],
        "open_count": sum(b.count for b in buckets),
        "open_total_cents": sum(b.total_cents for b in buckets),
    }


def find_route(path: str) -> tuple[str, str]:
    match path.split("/"):
        case ["", "invoices"]:
            return "listInvoices", ""
        case ["", "invoices", key] if key:
            return "getInvoice", key
        case ["", "vendors", key] if key:
            return "getVendor", key
        case ["", "aging"]:
            return "getAging", ""
    raise not_found("no such route")


def answer(store: Store, path: str, method: str, raw: bytes) -> dict[str, object]:
    operation, key = find_route(path)
    if method != "GET":
        raise ApiError(405, "only GET is allowed")
    query = parse_query(raw, QUERY_PARAMS[operation])
    if operation == "listInvoices":
        return list_invoices(store, query)
    if operation == "getAging":
        return aging_report(store, query)
    if operation == "getInvoice":
        invoice = store.by_id.get(check_path_id(key, "invoice"))
        if invoice is None:
            raise not_found("invoice not found")
        return invoice_body(invoice)
    vendor = store.vendors.get(check_path_id(key, "vendor"))
    if vendor is None:
        raise not_found("vendor not found")
    return vendor_body(vendor)


def error_body(status: int, message: str) -> dict[str, object]:
    return {"error": {"code": ERROR_CODES[status], "message": message}}


def handle(store: Store, digest: bytes, scope: Scope) -> tuple[int, dict[str, object]]:
    try:
        if not authorized(scope["headers"], digest):
            raise ApiError(401, "missing or wrong API key")
        body = answer(store, scope["path"], scope["method"], scope["query_string"])
        return 200, body
    except ApiError as error:
        return error.status, error_body(error.status, error.message)
    except Exception:
        LOG.exception("request failed")
        return 500, error_body(500, "internal error")


async def send_json(
    send: Send, status: int, body: dict[str, object], method: str
) -> None:
    data = b"" if method == "HEAD" else json.dumps(body, allow_nan=False).encode()
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(data)).encode()),
        (b"cache-control", b"no-store"),
        (b"x-content-type-options", b"nosniff"),
    ]
    if status == 405:
        headers.append((b"allow", b"GET"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": data})


async def lifespan(receive: Receive, send: Send) -> None:
    while True:
        message = await receive()
        if message["type"] == "lifespan.startup":
            await send({"type": "lifespan.startup.complete"})
        elif message["type"] == "lifespan.shutdown":
            await send({"type": "lifespan.shutdown.complete"})
            return


def create_app(data_dir: Path) -> ASGIApp:
    key = os.environ.get(API_KEY_ENV, "")
    if KEY_PATTERN.fullmatch(key) is None:
        raise ConfigError(
            f"{API_KEY_ENV} must be set to 16 to 128 visible ASCII characters"
        )
    if key == PLACEHOLDER_KEY:
        raise ConfigError(
            f"{API_KEY_ENV} is the placeholder from docs/setup.md, set your own key"
        )
    digest = hashlib.sha256(key.encode("ascii")).digest()
    store = load_store(data_dir)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            status, body = handle(store, digest, scope)
            await send_json(send, status, body, scope["method"])
        elif scope["type"] == "lifespan":
            await lifespan(receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            raise ValueError("unsupported ASGI scope type")

    return app
