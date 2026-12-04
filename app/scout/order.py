"""The order the buyer asked for ("which one has the longest warranty?", "cheapest first"), applied by code (#512).

When the model's summary is replaced, code writes the answer from the checked offers. A buyer who asked for an
order still gets it: the offers are ranked by a value read from each offer's own title, variant or met
requirement quotes (page evidence from this run), and the line says which value it was. An offer whose page
states no value is listed last with "not stated"; nothing is guessed.

Storage, screen and battery are read by the same reader as the chat's answers (``conversation_answer.figure``), so
the order and an answer about the same card never disagree. Battery hours and mAh are not compared with each other:
the offers are ranked by the unit most of them state, and the rest are "not stated".
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Callable

from app.scout import conversation_answer as reader
from app.scout.verify import CheckedOffer


@dataclass(frozen=True)
class Order:
    key: str            # warranty | price | storage | screen | battery
    label: str          # the language.py key of the line shown above the ordered offers
    value: Callable[[CheckedOffer], Decimal | None]
    shown: Callable[[Decimal], str]
    descending: bool
    kind: Callable[[CheckedOffer], str | None] = lambda o: None   # the unit, when values of two units can't compare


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


def _figure(o: CheckedOffer, topic: str) -> tuple[str, Decimal] | None:
    """The offer's ``topic`` value by the shared reader: its title and variant, then its met requirement quotes as
    labelled lines, then a met quote that is a bare value under the requirement that names the spec (15.6" for
    "15.6-inch display"). None when nothing states exactly one value."""
    met = [r for r in o.requirements if r.get('status') == 'met' and r.get('quote')]
    page = dict(title=o.title, variant=o.variant, options=[], description='\n'.join(str(r['quote']) for r in met))
    fig = reader.figure(page, topic)
    if fig is None:
        named = [(str(r.get('requirement') or ''), str(r['quote'])) for r in met]
        values = {v for name, quote in named if reader._OPTION_NAME[topic].search(name)
                  for _, v in reader._option_figures(name, quote, topic)}
        return next(iter(values)) if len(values) == 1 else None
    return reader._value(topic, fig)


def _spec(topic: str, kind: str | None = None) -> Callable[[CheckedOffer], Decimal | None]:
    def value(o: CheckedOffer) -> Decimal | None:
        v = _figure(o, topic)
        return v[1] if v is not None and (kind is None or v[0] == kind) else None
    return value


def _battery_kind(o: CheckedOffer) -> str | None:
    v = _figure(o, 'battery')
    return v[0] if v is not None else None


def _storage_shown(v: Decimal) -> str:
    return f'storage {v:g} GB (as listed)' if v < 1024 else f'storage {v / 1024:g} TB (as listed)'


ORDERS = {
    'warranty': Order('warranty', 'order_warranty', warranty_months,
                      lambda v: f'warranty {_months(v)} (as listed)', True),
    'price': Order('price', 'order_price', _usd_price, lambda v: '', False),
    'storage': Order('storage', 'order_storage', _spec('storage'), _storage_shown, True),
    'screen': Order('screen', 'order_screen', _spec('screen'), lambda v: f'screen {v:g}" (as listed)', True),
    'battery': Order('battery', 'order_battery', _spec('battery'), lambda v: f'battery {v:g} (as listed)', True,
                     kind=_battery_kind),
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


def _common_kind(offers: list[CheckedOffer], order: Order) -> str | None:
    kinds = [k for k in (order.kind(o) for o in offers) if k is not None]
    return max(sorted(set(kinds)), key=kinds.count) if kinds else None


def _known(o: CheckedOffer, order: Order, kind: str | None) -> Decimal | None:
    v = order.value(o)
    return v if v is not None and (kind is None or order.kind(o) == kind) else None


def ordered(offers: list[CheckedOffer], order: Order) -> list[CheckedOffer]:
    """The offers by the requested value; offers without one keep their order, after the others."""
    kind = _common_kind(offers, order)
    known = [o for o in offers if _known(o, order, kind) is not None]
    unknown = [o for o in offers if _known(o, order, kind) is None]
    known.sort(key=lambda o: _known(o, order, kind), reverse=order.descending)   # stable: ties keep the checker's order
    return known + unknown


def order_note(o: CheckedOffer, order: Order, offers: list[CheckedOffer] | None = None) -> str:
    """The value the offer was ranked by, with its unit; ``offers`` (all ranked together) picks the battery unit."""
    kind = _common_kind(offers if offers is not None else [o], order)
    v = _known(o, order, kind)
    if v is None:
        return NOT_STATED[order.key]
    shown = order.shown(v)
    return shown.replace(' (as listed)', f' {_UNIT.get(kind, kind)} (as listed)') if kind else shown


_UNIT = {'hours': 'hours', 'mah': 'mAh', 'wh': 'Wh'}
