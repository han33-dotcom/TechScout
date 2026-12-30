"""Amounts of money written in a text, as Decimal."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

_NUM = r'(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)'
_USD_BEFORE = re.compile(r'(?:US\$|\$|\bUSD)\s?' + _NUM, re.IGNORECASE)
_USD_AFTER = re.compile(_NUM + r'\s?(?:\$|USD\b|US\s?dollars?\b|dollars?\b)', re.IGNORECASE)
_LBP_BEFORE = re.compile(r'(?:\bLBP|\bL\.L\.?|ل\.ل\.?)\s?' + _NUM, re.IGNORECASE)
_LBP_AFTER = re.compile(_NUM + r'\s?(?:LBP\b|L\.L\.?|ل\.ل\.?|lira\b|ليرة)', re.IGNORECASE)


def currency_amounts(text: str) -> list[tuple[Decimal, str, int, int]]:
    """Amounts written next to a currency marker: (amount, 'USD'|'LBP', start, end). Bare numbers never count."""
    found = []
    for rx, cur in ((_USD_BEFORE, 'USD'), (_USD_AFTER, 'USD'), (_LBP_BEFORE, 'LBP'), (_LBP_AFTER, 'LBP')):
        for m in rx.finditer(text or ''):
            amount = dec(m.group(1))
            if amount is not None and not any(a == amount and abs(st - m.start()) < 3 for a, _, st, _ in found):
                found.append((amount, cur, m.start(), m.end()))
    return sorted(found, key=lambda x: x[2])


def dec(value) -> Decimal | None:
    if value in (None, ''):
        return None
    try:
        d = Decimal(str(value).replace(',', '').replace('$', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d < 0 or d >= Decimal('1e15'):
        return None   # NaN, infinity or not a believable price (NaN is checked first: comparing it raises)
    return d.quantize(Decimal('0.01'))
