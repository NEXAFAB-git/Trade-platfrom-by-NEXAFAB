from decimal import Decimal

import pytest

from poc.saleor.money import currency_precision, format_money, format_unit_price


@pytest.mark.parametrize(
    ("currency", "amount", "expected"),
    [
        ("USD", Decimal("125.5"), "125.50"),
        ("EUR", Decimal("125.50"), "125.50"),
        ("PKR", Decimal("125.500000"), "125.50"),
        ("JPY", Decimal("125"), "125"),
        ("BHD", Decimal("125.5"), "125.500"),
        ("KWD", Decimal("0.001"), "0.001"),
    ],
)
def test_currency_precision_and_fixed_scale_formatting(currency, amount, expected):
    assert format_money(amount, currency) == expected


def test_currency_codes_are_case_insensitive():
    assert currency_precision("usd") == 2
    assert format_money(Decimal("2.1"), "usd") == "2.10"


@pytest.mark.parametrize("currency", ["US", "USDX", "ZZZ", "", "1SD"])
def test_invalid_currency_code_is_rejected(currency):
    with pytest.raises(ValueError, match="currency code"):
        format_money(Decimal("1.00"), currency)


@pytest.mark.parametrize(
    ("amount", "currency"),
    [
        (Decimal("1.001"), "USD"),
        (Decimal("1.1"), "JPY"),
        (Decimal("1.0001"), "BHD"),
    ],
)
def test_nonzero_excess_precision_is_rejected_not_rounded(amount, currency):
    with pytest.raises(ValueError, match="exceeds"):
        format_money(amount, currency)


def test_excess_trailing_zeroes_are_safe():
    assert format_money(Decimal("2.100000"), "USD") == "2.10"


@pytest.mark.parametrize("amount", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")])
def test_non_finite_amounts_are_rejected(amount):
    with pytest.raises(ValueError, match="finite"):
        format_money(amount, "USD")


def test_float_inputs_are_rejected():
    with pytest.raises(TypeError, match="Decimal"):
        format_money(2.10, "USD")


@pytest.mark.parametrize(
    ("currency", "amount", "expected"),
    [
        ("USD", Decimal("2.031"), "2.031"),
        ("USD", Decimal("2.100000"), "2.10"),
        ("JPY", Decimal("125.5"), "125.5"),
        ("KWD", Decimal("0.001"), "0.001"),
    ],
)
def test_unit_price_uses_currency_scale_as_minimum_not_hard_limit(currency, amount, expected):
    assert format_unit_price(amount, currency) == expected


def test_unit_price_rejects_precision_beyond_poc_storage_limit():
    with pytest.raises(ValueError, match="precision limit"):
        format_unit_price(Decimal("1.1234567"), "USD")
