import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ledgerpower.api.data import load_store
from ledgerpower.synthmap import SynthError
from tests.api_support import INVOICES, PAYMENTS, VENDORS, hand_data, write_data

VENDOR = "V-1,Alpha Co,Materials,30\n"
INVOICE = "I-1,V-1,n1,2025-01-01,2025-01-31,100\n"


def test_hand_data_loads_sorted_by_id(tmp_path: Path) -> None:
    store = load_store(hand_data(tmp_path))
    assert [i.invoice_id for i in store.invoices] == ["I-1", "I-2", "I-3", "I-4"]
    assert sorted(store.vendors) == ["V-1", "V-2"]


def test_payment_matches_an_invoice_id_in_another_case(tmp_path: Path) -> None:
    rows = "i-1,2025-02-01,1\n"
    store = load_store(write_data(tmp_path, VENDOR, INVOICE, rows))
    assert store.invoices[0].status == "paid"


def test_payment_for_an_unknown_invoice_changes_nothing(tmp_path: Path) -> None:
    store = load_store(write_data(tmp_path, VENDOR, INVOICE, "I-9,2025-02-01,1\n"))
    assert [(i.invoice_id, i.status) for i in store.invoices] == [("I-1", "open")]


def test_largest_terms_are_accepted(tmp_path: Path) -> None:
    vendors = "V-1,A,B,9999\n"
    store = load_store(write_data(tmp_path, vendors, INVOICE, ""))
    assert store.vendors["V-1"].terms_days == 9999


def test_earliest_payment_date_is_kept(tmp_path: Path) -> None:
    rows = "I-1,2025-03-01,1\nI-1,2025-02-01,1\nI-1,2025-04-01,1\n"
    store = load_store(write_data(tmp_path, VENDOR, INVOICE, rows))
    paid = store.invoices[0].paid_on
    assert paid is not None
    assert paid.isoformat() == "2025-02-01"


@pytest.mark.parametrize(
    ("vendors", "invoices", "payments", "message"),
    [
        (VENDOR + VENDOR, INVOICE, "", "vendor id V-1 repeats"),
        (
            VENDOR + "v-1,Other,Freight,1\n",
            INVOICE,
            "",
            "vendor id v-1 repeats",
        ),
        ("=1,A,B,3\n", INVOICE, "", "vendor row 1: vendor_id =1 is not a plain id"),
        (
            "V-1,A,B,-3\n",
            INVOICE,
            "",
            "vendor row 1: terms_days is not a whole number from 0 to 9999",
        ),
        (
            "V-1,A,B,10000\n",
            INVOICE,
            "",
            "vendor row 1: terms_days is not a whole number from 0 to 9999",
        ),
        (
            VENDOR,
            "I-1,V-9,n,2025-01-01,2025-01-31,1\n",
            "",
            "invoice row 1: vendor_id V-9 is not in vendors.csv",
        ),
        (
            VENDOR,
            "I-1,v-1,n,2025-01-01,2025-01-31,1\n",
            "",
            "invoice row 1: vendor_id v-1 is not in vendors.csv",
        ),
        (VENDOR, INVOICE + INVOICE, "", "invoice id I-1 repeats"),
        (VENDOR, INVOICE + "i" + INVOICE[1:], "", "invoice id i-1 repeats"),
        (
            VENDOR,
            ",V-1,n,2025-01-01,2025-01-31,1\n",
            "",
            "invoice row 1: invoice_id  is not a plain id",
        ),
        (
            VENDOR,
            "I-1,,n,2025-01-01,2025-01-31,1\n",
            "",
            "invoice row 1: vendor_id  is not a plain id",
        ),
        (
            VENDOR,
            "I-1,V-1,n,x,2025-01-31,1\n",
            "",
            "invoice row 1: invoice_date is not a date",
        ),
        (
            VENDOR,
            "I-1,V-1,n,2025-01-01,x,1\n",
            "",
            "invoice row 1: due_date is not a date",
        ),
        (
            VENDOR,
            "I-1,V-1,n,2025-01-01,2025-01-31,-1\n",
            "",
            "invoice row 1: amount_cents is not a whole number of cents",
        ),
        (
            VENDOR,
            INVOICE,
            ",2025-01-02,1\n",
            "payment row 1: invoice_id  is not a plain id",
        ),
        (
            VENDOR,
            INVOICE,
            "I-1,x,1\n",
            "payment row 1: payment_date is not a date",
        ),
        (
            VENDOR,
            INVOICE,
            "I-1,2025-01-02,-1\n",
            "payment row 1: amount_cents is not a whole number of cents",
        ),
    ],
)
def test_bad_data_is_refused(
    tmp_path: Path, vendors: str, invoices: str, payments: str, message: str
) -> None:
    data = write_data(tmp_path, vendors, invoices, payments)
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        load_store(data)


@pytest.mark.parametrize("name", ["vendors.csv", "ap_invoices.csv", "ap_payments.csv"])
def test_missing_file_is_a_clean_error(tmp_path: Path, name: str) -> None:
    data = hand_data(tmp_path)
    (data / name).unlink()
    message = f"{name}: cannot open the file"
    with pytest.raises(SynthError, match=f"^{re.escape(message)}$"):
        load_store(data)


@settings(max_examples=100, deadline=None)
@given(
    st.sampled_from(["vendors.csv", "ap_invoices.csv", "ap_payments.csv"]),
    st.binary(max_size=200),
    st.booleans(),
)
def test_random_file_content_gives_a_store_or_a_clean_error(
    name: str, data: bytes, keep_header: bool
) -> None:
    headers = {
        "vendors.csv": VENDORS,
        "ap_invoices.csv": INVOICES,
        "ap_payments.csv": PAYMENTS,
    }
    with tempfile.TemporaryDirectory() as folder:
        root = hand_data(Path(folder))
        head = headers[name].encode() if keep_header else b""
        (root / name).write_bytes(head + data)
        try:
            store = load_store(root)
        except SynthError as error:
            assert str(error)
        else:
            assert len({i.invoice_id for i in store.invoices}) == len(store.invoices)
