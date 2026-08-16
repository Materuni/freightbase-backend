"""Trip FX rate normalization — ported from Thosmamis trip_serializers.normalize_fx_rates."""
from decimal import Decimal, InvalidOperation

from rest_framework.exceptions import ValidationError

SUPPORTED_TRIP_CURRENCIES = frozenset({"TZS", "USD", "ZMW"})


def normalize_fx_rates(raw_rates, base_currency):
    """Normalize FX rates dict ensuring positive numeric values and base currency."""
    if not base_currency:
        raise ValidationError({"currency": "Quotation currency is required when supplying FX rates."})
    base_currency = base_currency.upper()
    if base_currency not in SUPPORTED_TRIP_CURRENCIES:
        raise ValidationError({"currency": f"Unsupported quotation currency: {base_currency}."})

    if raw_rates in (None, ""):
        raw_rates = {}
    if not isinstance(raw_rates, dict):
        raise ValidationError({"fx_rates": "Exchange rates must be provided as an object keyed by currency code."})

    normalized = {}
    for currency, value in raw_rates.items():
        if currency is None:
            continue
        currency_code = str(currency).upper()
        if value in (None, "", []):
            continue
        try:
            numeric = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError({"fx_rates": {currency_code: "Rate must be a valid number."}})
        if numeric <= 0:
            raise ValidationError({"fx_rates": {currency_code: "Rate must be greater than zero."}})
        normalized[currency_code] = float(numeric)

    normalized[base_currency] = 1.0

    # Canonical storage: amount_in_other_ccy * rate = amount_in_base_ccy.
    if base_currency == "USD" and "TZS" in normalized:
        tzs_val = Decimal(str(normalized["TZS"]))
        if tzs_val > 1:
            normalized["TZS"] = float(Decimal("1") / tzs_val)

    required_currencies = set()
    if base_currency != "USD":
        required_currencies.add("USD")
    if base_currency in ("USD", "ZMW"):
        required_currencies.add("TZS")

    missing = [code for code in required_currencies if code not in normalized or normalized[code] <= 0]
    if missing:
        missing_display = ", ".join(sorted(missing))
        raise ValidationError({"fx_rates": f"Provide exchange rates for: {missing_display}."})

    return normalized
