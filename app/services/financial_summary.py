"""Shared display-only conversion; missing rates never become zero or mixed sums."""
from decimal import Decimal
from math import isfinite
from app.services.converter import CurrencyConverter
from app.services.exchange_rates import load_latest_rates_from_db


def converted_total(values, currency):
    total = Decimal('0')
    rates, _ = load_latest_rates_from_db()
    rates = {code: rate for code, rate in rates.items() if isfinite(rate) and rate > 0}
    converter = CurrencyConverter(None, rate_loader=lambda: rates)
    for amount, code in values:
        if not amount:
            continue
        try:
            value = amount if code.upper() == currency.upper() else converter.convert(code, currency, float(amount))['result']
        except (ValueError, KeyError, ZeroDivisionError):
            return None
        total += Decimal(str(value))
    return float(total.quantize(Decimal('.01')))
