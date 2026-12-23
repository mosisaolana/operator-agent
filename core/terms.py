"""Commercial terms written in free text. Structured fields alone are not enough: a draft can carry a
current price field and an old amount in its wording, and the customer only ever reads the wording."""
import re

_SYMBOL = r"US\$|\$|USD|EUR|€|GBP|£|ETB"
_NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k|m)?"
_BEFORE = re.compile(rf"({_SYMBOL})\s*{_NUMBER}\b", re.I)
_AFTER = re.compile(rf"{_NUMBER}\s*(US dollars|dollars|USD|euros?|EUR|pounds|GBP|birr|ETB)\b", re.I)
_DISCOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:\w+\s+){0,2}(?:discount|off)\b"
                       r"|discount\s+of\s+(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
_USD = {"us$", "$", "usd", "us dollars", "dollars"}


def _value(number: str, scale: str | None) -> float:
    return float(number.replace(",", "")) * {"k": 1e3, "m": 1e6}.get((scale or "").lower(), 1)


def amounts(text: str) -> set[tuple[float, bool]]:
    """Every amount written in digits, as (value, is_usd). Amounts spelled out in words are not detected."""
    found = {(_value(n, k), cur.lower() in _USD) for cur, n, k in _BEFORE.findall(text or "")}
    # In "USD 450 USD 2000" the middle currency belongs to the next number, and the value is the same either way.
    return found | {(_value(n, k), cur.lower() in _USD) for n, k, cur in _AFTER.findall(text or "")}


def discounts(text: str) -> set[float]:
    return {float(a or b) for a, b in _DISCOUNT.findall(text or "")}
