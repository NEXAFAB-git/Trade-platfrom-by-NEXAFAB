from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class FXRateUnavailable(RuntimeError):
    pass


class InvalidCurrency(ValueError):
    pass


def fetch_fx_rate(base_currency: str, quote_currency: str) -> dict:
    """Fetch a reference FX rate from Frankfurter v2; never treat it as a customs rate."""
    base = base_currency.upper()
    quote = quote_currency.upper()
    retrieved_at = datetime.now(timezone.utc)
    if base == quote:
        return {
            "base": base, "quote": quote, "rate": Decimal("1"),
            "effective_date": date.today(), "source": "same_currency",
            "retrieved_at": retrieved_at,
        }
    url = f"https://api.frankfurter.dev/v2/rate/{base.lower()}/{quote.lower()}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "IMPEX/1.0"})
    try:
        with urlopen(request, timeout=6) as response:
            payload = json.loads(response.read(65536).decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (400, 404, 422):
            raise InvalidCurrency(f"No reference FX rate is available for {base}/{quote}.") from exc
        raise FXRateUnavailable("FX reference provider returned an error.") from exc
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FXRateUnavailable("FX reference provider is temporarily unavailable.") from exc
    try:
        if payload.get("base", "").upper() != base or payload.get("quote", "").upper() != quote:
            raise ValueError
        rate = Decimal(str(payload["rate"]))
        effective_date = date.fromisoformat(payload["date"])
        if not rate.is_finite() or rate <= 0:
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise FXRateUnavailable("FX provider returned an invalid rate payload.") from exc
    return {
        "base": base, "quote": quote, "rate": rate,
        "effective_date": effective_date, "source": "Frankfurter v2 blended reference rate",
        "retrieved_at": retrieved_at,
    }
