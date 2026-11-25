import re
from decimal import Decimal
from typing import Any, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ledgerpower.money import MAX_CENTS, MoneyError, amount_to_cents, cents_to_amount
from tests.solution_support import INVOICE
from tests.test_gen_entities import attributes


def exact(message: str) -> str:
    return f"^{re.escape(message)}$"


def test_hand_derived_values() -> None:
    assert str(cents_to_amount(1)) == "0.01"
    assert str(cents_to_amount(0)) == "0.00"
    assert str(cents_to_amount(123_456)) == "1234.56"
    assert str(cents_to_amount(100)) == "1.00"
    assert amount_to_cents(Decimal("1234.56")) == 123_456
    assert amount_to_cents(Decimal("7")) == 700
    assert amount_to_cents(Decimal("7.10")) == 710


def test_the_maximum_is_the_column_maximum_and_is_reached() -> None:
    column = attributes(INVOICE)["tzk_amountcents"]
    assert column.findtext("MaxValue") == str(MAX_CENTS)
    assert str(cents_to_amount(MAX_CENTS)) == "21474836.47"
    assert amount_to_cents(Decimal("21474836.47")) == MAX_CENTS
    with pytest.raises(
        MoneyError, match=exact("amount must be from 0 to 2147483647 cents")
    ):
        amount_to_cents(Decimal("21474836.48"))
    with pytest.raises(MoneyError, match=exact("cents must be from 0 to 2147483647")):
        cents_to_amount(MAX_CENTS + 1)


def test_amount_and_cents_columns_have_the_same_limits() -> None:
    columns = attributes(INVOICE)
    amount = columns["tzk_amount"]
    cents = columns["tzk_amountcents"]
    assert amount.findtext("MaxValue") == "21474836.47"
    assert cents.findtext("MaxValue") == "2147483647"
    assert amount.findtext("MinValue") == cents.findtext("MinValue") == "0"
    top = Decimal(amount.findtext("MaxValue") or "")
    assert amount_to_cents(top) == int(cents.findtext("MaxValue") or "")


@given(st.integers(min_value=0, max_value=MAX_CENTS))
def test_cents_survive_a_round_trip(cents: int) -> None:
    amount = cents_to_amount(cents)
    assert amount.as_tuple().exponent == -2
    assert amount_to_cents(amount) == cents


@pytest.mark.parametrize(
    ("amount", "message"),
    [
        (Decimal("0.001"), "amount has more than two decimal places"),
        (Decimal("-0.01"), "amount must be from 0 to 2147483647 cents"),
        (Decimal("NaN"), "amount must be a finite Decimal"),
        (Decimal("Infinity"), "amount must be a finite Decimal"),
        (Decimal("1E+999999999"), "amount is out of range"),
    ],
)
def test_bad_amounts(amount: Decimal, message: str) -> None:
    with pytest.raises(MoneyError, match=exact(message)):
        amount_to_cents(amount)


def test_wrong_types_are_refused() -> None:
    with pytest.raises(MoneyError, match=exact("cents must be an integer")):
        cents_to_amount(True)
    with pytest.raises(MoneyError, match=exact("cents must be an integer")):
        cents_to_amount(cast(Any, 1.5))
    with pytest.raises(MoneyError, match=exact("amount must be a finite Decimal")):
        amount_to_cents(cast(Any, 1.5))
    with pytest.raises(MoneyError, match=exact("cents must be from 0 to 2147483647")):
        cents_to_amount(-1)


@pytest.mark.parametrize(
    ("cents", "text"),
    [
        (0, "0.00"),
        (1, "0.01"),
        (99, "0.99"),
        (100, "1.00"),
        (12_345, "123.45"),
        (2_147_483_647, "21474836.47"),
    ],
)
def test_literal_pairs_both_ways(cents: int, text: str) -> None:
    assert str(cents_to_amount(cents)) == text
    assert amount_to_cents(Decimal(text)) == cents


def test_digits_beyond_the_decimal_context_are_not_lost() -> None:
    long_tail = Decimal("0.010000000000000000000000000000001")
    assert len(long_tail.as_tuple().digits) > 28
    with pytest.raises(
        MoneyError, match=exact("amount has more than two decimal places")
    ):
        amount_to_cents(long_tail)
    padded = Decimal("0." + "01" + "0" * 40)
    assert amount_to_cents(padded) == 1
    assert amount_to_cents(Decimal("21474836.47" + "0" * 40)) == MAX_CENTS
    assert amount_to_cents(Decimal("-0.00")) == 0
    assert amount_to_cents(Decimal("0E-999")) == 0


def test_too_many_digits_are_out_of_range() -> None:
    with pytest.raises(MoneyError, match=exact("amount is out of range")):
        amount_to_cents(Decimal("1" * 1001))
