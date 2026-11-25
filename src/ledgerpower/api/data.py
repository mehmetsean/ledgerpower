from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ledgerpower.aging import Bucket, build_buckets
from ledgerpower.pac import clean
from ledgerpower.synthmap import (
    SynthError,
    check_id,
    parse_cents,
    parse_date,
    read_rows,
)

STATUSES = ("open", "paid")
MAX_TERMS = 9999


@dataclass(frozen=True)
class Vendor:
    vendor_id: str
    vendor_name: str
    category: str
    terms_days: int


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    vendor_id: str
    invoice_number: str
    invoice_date: date
    due_date: date
    amount_cents: int
    paid_on: date | None

    @property
    def status(self) -> str:
        return "open" if self.paid_on is None else "paid"


@dataclass(frozen=True)
class Store:
    invoices: tuple[Invoice, ...]
    by_id: Mapping[str, Invoice]
    vendors: Mapping[str, Vendor]

    def find_invoices(
        self,
        status: str | None,
        min_amount_cents: int | None,
        vendor_id: str | None,
    ) -> list[Invoice]:
        return [
            item
            for item in self.invoices
            if (status is None or item.status == status)
            and (min_amount_cents is None or item.amount_cents >= min_amount_cents)
            and (vendor_id is None or item.vendor_id == vendor_id)
        ]

    def aging(self, as_of: date) -> list[Bucket]:
        rows = (
            (item.due_date, item.amount_cents)
            for item in self.invoices
            if item.invoice_date <= as_of
            and (item.paid_on is None or item.paid_on > as_of)
        )
        return build_buckets(rows, as_of)


def load_vendors(data: Path) -> dict[str, Vendor]:
    columns = ("vendor_id", "vendor_name", "category", "terms_days")
    vendors: dict[str, Vendor] = {}
    seen: set[str] = set()
    for number, row in enumerate(read_rows(data / "vendors.csv", columns), start=1):
        what = f"vendor row {number}:"
        vendor_id = check_id(row["vendor_id"], f"{what} vendor_id")
        if vendor_id.casefold() in seen:
            raise SynthError(f"vendor id {clean(vendor_id)} repeats")
        seen.add(vendor_id.casefold())
        terms = row["terms_days"]
        if not terms.isascii() or not terms.isdigit() or len(terms) > 4:
            raise SynthError(
                f"{what} terms_days is not a whole number from 0 to {MAX_TERMS}"
            )
        vendors[vendor_id] = Vendor(
            vendor_id, row["vendor_name"], row["category"], int(terms)
        )
    return vendors


def load_payments(data: Path) -> dict[str, date]:
    columns = ("invoice_id", "payment_date", "amount_cents")
    paid: dict[str, date] = {}
    rows = read_rows(data / "ap_payments.csv", columns)
    for number, row in enumerate(rows, start=1):
        what = f"payment row {number}:"
        invoice_id = check_id(row["invoice_id"], f"{what} invoice_id")
        day = parse_date(row["payment_date"], f"{what} payment_date")
        parse_cents(row["amount_cents"], f"{what} amount_cents")
        key = invoice_id.casefold()
        paid[key] = min(day, paid.get(key, day))
    return paid


def load_store(data: Path) -> Store:
    vendors = load_vendors(data)
    paid = load_payments(data)
    columns = (
        "invoice_id",
        "vendor_id",
        "invoice_number",
        "invoice_date",
        "due_date",
        "amount_cents",
    )
    invoices: dict[str, Invoice] = {}
    seen: set[str] = set()
    rows = read_rows(data / "ap_invoices.csv", columns)
    for number, row in enumerate(rows, start=1):
        what = f"invoice row {number}:"
        invoice_id = check_id(row["invoice_id"], f"{what} invoice_id")
        if invoice_id.casefold() in seen:
            raise SynthError(f"invoice id {clean(invoice_id)} repeats")
        seen.add(invoice_id.casefold())
        vendor_id = check_id(row["vendor_id"], f"{what} vendor_id")
        if vendor_id not in vendors:
            raise SynthError(f"{what} vendor_id {vendor_id} is not in vendors.csv")
        invoices[invoice_id] = Invoice(
            invoice_id,
            vendor_id,
            row["invoice_number"],
            parse_date(row["invoice_date"], f"{what} invoice_date"),
            parse_date(row["due_date"], f"{what} due_date"),
            parse_cents(row["amount_cents"], f"{what} amount_cents"),
            paid.get(invoice_id.casefold()),
        )
    ordered = tuple(invoices[key] for key in sorted(invoices))
    return Store(ordered, invoices, vendors)
