import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from ledgerpower.api.app import API_KEY_ENV, ASGIApp, create_app

KEY = "k" * 20
INVOICES = "invoice_id,vendor_id,invoice_number,invoice_date,due_date,amount_cents\n"
PAYMENTS = "invoice_id,payment_date,amount_cents\n"
VENDORS = "vendor_id,vendor_name,category,terms_days\n"


@dataclass(frozen=True)
class Reply:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


def make_app(data: Path, key: str = KEY) -> ASGIApp:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(API_KEY_ENV, key)
        return create_app(data)


def run_app(app: ASGIApp, scope: dict[str, Any]) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Any) -> None:
        sent.append(dict(message))

    async def go() -> None:
        await app(scope, receive, send)

    asyncio.run(go())
    return sent


def call(
    app: ASGIApp,
    path: str,
    query: str | bytes = b"",
    method: str = "GET",
    headers: Sequence[tuple[bytes, bytes]] | None = None,
) -> Reply:
    if headers is None:
        headers = [(b"x-api-key", KEY.encode())]
    raw = query.encode() if isinstance(query, str) else query
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": raw,
        "headers": list(headers),
    }
    sent = run_app(app, scope)
    assert [m["type"] for m in sent] == [
        "http.response.start",
        "http.response.body",
    ]
    names = {k.decode(): v.decode() for k, v in sent[0]["headers"]}
    return Reply(sent[0]["status"], names, sent[1]["body"])


def write_data(folder: Path, vendors: str, invoices: str, payments: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "vendors.csv").write_text(VENDORS + vendors, encoding="utf-8")
    (folder / "ap_invoices.csv").write_text(INVOICES + invoices, encoding="utf-8")
    (folder / "ap_payments.csv").write_text(PAYMENTS + payments, encoding="utf-8")
    return folder


def hand_data(folder: Path) -> Path:
    return write_data(
        folder,
        "V-1,Alpha Co,Materials,30\nV-2,Beta Co,Freight,45\n",
        "I-3,V-2,n3,2025-01-03,2025-02-02,400\n"
        "I-1,V-1,n1,2025-01-01,2025-01-31,100\n"
        "I-2,V-1,n2,2025-01-02,2025-02-01,200\n"
        "I-4,V-2,n4,2025-03-01,2025-03-31,800\n",
        "I-1,2025-02-10,100\n",
    )
