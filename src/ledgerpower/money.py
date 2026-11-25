from decimal import Decimal, DecimalException

MAX_CENTS = 2_147_483_647
TWO_PLACES = Decimal("0.01")


class MoneyError(Exception):
    pass


def cents_to_amount(cents: int) -> Decimal:
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise MoneyError("cents must be an integer")
    if cents < 0 or cents > MAX_CENTS:
        raise MoneyError(f"cents must be from 0 to {MAX_CENTS}")
    return Decimal(cents).scaleb(-2).quantize(TWO_PLACES)


def amount_to_cents(amount: Decimal) -> int:
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise MoneyError("amount must be a finite Decimal")
    try:
        cents = amount.scaleb(2)
        whole = cents.to_integral_value()
    except DecimalException:
        raise MoneyError("amount is out of range") from None
    if whole != cents:
        raise MoneyError("amount has more than two decimal places")
    if whole < 0 or whole > MAX_CENTS:
        raise MoneyError(f"amount must be from 0 to {MAX_CENTS} cents")
    return int(whole)
