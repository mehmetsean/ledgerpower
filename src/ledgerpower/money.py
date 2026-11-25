from decimal import Decimal

MAX_CENTS = 2_147_483_647
TWO_PLACES = Decimal("0.01")
MAX_DIGITS = 1000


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
    sign, digits, exponent = amount.as_tuple()
    assert isinstance(exponent, int)
    if len(digits) > MAX_DIGITS:
        raise MoneyError("amount is out of range")
    whole = int("".join(map(str, digits)))
    if whole == 0:
        return 0
    if exponent < -2:
        shift = -2 - exponent
        if shift > len(digits) or whole % 10**shift != 0:
            raise MoneyError("amount has more than two decimal places")
        whole //= 10**shift
    elif exponent + 2 > len(str(MAX_CENTS)):
        raise MoneyError("amount is out of range")
    else:
        whole *= 10 ** (exponent + 2)
    if sign == 1 or whole > MAX_CENTS:
        raise MoneyError(f"amount must be from 0 to {MAX_CENTS} cents")
    return int(whole)
