"""Centralized ISO-4217 monetary precision and serialization for IMPEX."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from functools import lru_cache

import pycountry
from babel.numbers import get_currency_precision


@lru_cache(maxsize=256)
def currency_precision(currency: str) -> int:
    """Return the ISO 4217 minor-unit precision for a currency code."""
    code = currency.upper() if isinstance(currency, str) else ""
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError(f"Invalid ISO 4217 currency code: {currency!r}")
    if pycountry.currencies.get(alpha_3=code) is None:
        raise ValueError(f"Unknown ISO 4217 currency code: {code}")
    return get_currency_precision(code)


def format_money(value: Decimal, currency: str) -> str:
    """Validate and serialize a monetary amount without silently rounding it.

    Trailing zeroes beyond the currency's minor-unit precision are accepted
    (e.g. Decimal('2.100000') for USD); non-zero excess precision is rejected.
    """
    if not isinstance(value, Decimal):
        raise TypeError("Monetary values must be Decimal instances")
    if not value.is_finite():
        raise ValueError("Monetary values must be finite")

    precision = currency_precision(currency)
    quantum = Decimal(1).scaleb(-precision)
    try:
        quantized = value.quantize(quantum)
    except InvalidOperation as exc:
        raise ValueError(f"Amount cannot be represented in {currency.upper()}") from exc
    if quantized != value:
        raise ValueError(
            f"{value} exceeds the {precision}-decimal precision of {currency.upper()}"
        )
    return format(quantized, f".{precision}f")
