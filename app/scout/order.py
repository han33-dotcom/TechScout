"""The order the buyer asked for ("which one has the longest warranty?", "cheapest first"), applied by code (#512).

When the model's summary is replaced, code writes the answer from the checked offers. A buyer who asked for an
order still gets it: the offers are ranked by a value read from each offer's own title, variant or met
requirement quotes (page evidence from this run), and the line says which value it was. An offer whose page
states no value is listed last with "not stated"; nothing is guessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Callable

from app.scout.verify import CheckedOffer, storage_values


@dataclass(frozen=True)
class Order:
    key: str            # warranty | price | storage | screen | battery
    label: str          # the language.py key of the line shown above the ordered offers
    value: Callable[[CheckedOffer], Decimal | None]
    shown: Callable[[Decimal], str]
    descending: bool


WARRANTY = re.compile(r'(\d{1,2})\s*[- ]?\s*(years?|yrs?|months?|mos?)\b[^|,;()]{0,25}?\b(?:warrant\w*|guarantee)'
                      r'|\b(?:warrant\w*|guarantee)\s*[:\-]?\s*(?:of\s+)?(\d{1,2})\s*[- ]?\s*(years?|yrs?|months?|mos?)\b',
                      re.IGNORECASE)
INCH = re.compile(r'(?<![\d.])(\d{1,2}(?:\.\d)?)\s?(?:-?\s?inch(?:es)?\b|"|”)', re.IGNORECASE)
MAH = re.compile(r'(\d{3,5})\s?mah\b', re.IGNORECASE)

ASKS = [
    ('warranty', re.compile(r'(\b(?:longest|longer|most|best|biggest|maximum|max)\s+(?:\w+\s+){0,2}?warrant\w*'
                            r'|\bwarrant\w*\s+(?:is\s+)?(?:the\s+)?(?:longest|longer)'
                            r'|(?:أطول|اطول)\s+(?:كفالة|ضمان)|\ba[t]?wal\s+(?:kafal|daman|warranty)\w*)', re.IGNORECASE)),
    ('price', re.compile(r'(\bcheapest\b|\blowest[- ]price[ds]?\b|\bleast expensive\b|\bmost affordable\b|'
                         r'\b(?:sort|order|rank)(?:ed)?\s+by\s+price\b|(?:ال)?[أا]رخص|\bar5as\b|\barkha[s9]\b)',
                         re.IGNORECASE)),
    ('storage', re.compile(r'\b(?:most|largest|biggest|max(?:imum)?)\s+(?:\w+\s+)?storage\b', re.IGNORECASE)),
    ('screen', re.compile(r'\b(?:largest|biggest)\s+(?:\w+\s+)?(?:screen|display)\b', re.IGNORECASE)),
    ('battery', re.compile(r'\b(?:biggest|largest|longest|best)\s+(?:\w+\s+)?battery\b', re.IGNORECASE)),
]


def _own(o: CheckedOffer) -> str:
    quotes = ' | '.join(r.get('quote') or '' for r in o.requirements if r.get('status') == 'met')
    return f'{o.title} | {o.variant} | {quotes}'


def warranty_months(o: CheckedOffer) -> Decimal | None:
    best = None
    for m in WARRANTY.finditer(_own(o)):
        n, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        months = int(n) * (12 if unit.lower().startswith('y') else 1)
        best = months if best is None else max(best, months)
    return None if best is None else Decimal(best)


def _months(v: Decimal) -> str:
    n = int(v)
    if n % 12 == 0:
        return f'{n // 12} year' + ('s' if n // 12 != 1 else '')
    return f'{n} month' + ('s' if n != 1 else '')


def _usd_price(o: CheckedOffer) -> Decimal | None:
    return o.price if o.price is not None and (o.currency or '').upper() == 'USD' else None


def _storage(o: CheckedOffer) -> Decimal | None:
    values = [g for g in storage_values(_own(o)) if g >= 64]
    return Decimal(max(values)) if values else None


def _screen(o: CheckedOffer) -> Decimal | None:
    values = [Decimal(x) for x in INCH.findall(_own(o))]
    return max(values) if values else None


def _battery(o: CheckedOffer) -> Decimal | None:
    values = [Decimal(x) for x in MAH.findall(_own(o))]
    return max(values) if values else None


ORDERS = {
    'warranty': Order('warranty', 'order_warranty', warranty_months,
                      lambda v: f'warranty {_months(v)} (as listed)', True),
    'price': Order('price', 'order_price', _usd_price, lambda v: '', False),
    'storage': Order('storage', 'order_storage', _storage,
                     lambda v: f'storage {v} GB (as listed)' if v < 1024 else f'storage {v / 1024:g} TB (as listed)',
                     True),
    'screen': Order('screen', 'order_screen', _screen,
                    lambda v: f'screen {v}" (as listed)', True),
    'battery': Order('battery', 'order_battery', _battery,
                     lambda v: f'battery {v} mAh (as listed)', True),
}
NOT_STATED = {'warranty': 'warranty not confirmed on the listing', 'storage': 'storage not confirmed on the listing',
              'screen': 'screen size not confirmed on the listing', 'battery': 'battery not confirmed on the listing',
              'price': ''}


def requested_order(text: str | None) -> Order | None:
    """The order the buyer's request asks for, or None. The first match in ``ASKS`` order wins."""
    for key, rx in ASKS:
        if rx.search(text or ''):
            return ORDERS[key]
    return None


def ordered(offers: list[CheckedOffer], order: Order) -> list[CheckedOffer]:
    """The offers by the requested value; offers without one keep their order, after the others."""
    known = [o for o in offers if order.value(o) is not None]
    unknown = [o for o in offers if order.value(o) is None]
    known.sort(key=lambda o: order.value(o), reverse=order.descending)   # stable: ties keep the checker's order
    return known + unknown


def order_note(o: CheckedOffer, order: Order) -> str:
    v = order.value(o)
    return order.shown(v) if v is not None else NOT_STATED[order.key]
