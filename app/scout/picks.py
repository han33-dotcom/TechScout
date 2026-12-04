"""The picks a needs answer recommends (#477), shared by design A (the tool loop) and design C (the team).

Buyer contract v2: for a needs request, show up to three suitable models, each with a reason. Code, not the
model, decides which checked offers are the picks:

- at most ``MAX_PICKS`` offers stay in the "best" tier; the rest stay visible as other options;
- a pick needs a reason tied to the buyer's stated use. The reason shown is built from the requirements the
  checker proved from the offer's own page (with their quotes); when none was proved, it is the assistant's
  own note on the match, labelled as such. An offer with neither is not a pick;
- a pick priced above an approximate budget ("around $1,000") is explained in the answer, by code.

Exact-model and link requests are not changed: their matches are the same product at different shops.
"""
from __future__ import annotations

import re
from decimal import Decimal

from app.scout.language import t
from app.scout.verify import BUYER_LISTING, TIER_ORDER, CheckedOffer, currency_amounts, hard_budget

MAX_PICKS = 3
NOT_A_PICK = 'not among the three picks for your needs: listed as another option'
NO_REASON = 'no reason tied to your stated use: listed as another option'
UNCONFIRMED_USE = 'not confirmed: how it suits your stated use'
# Words that make a budget approximate rather than a ceiling. "Under" and "up to" are hard ceilings
# (``hard_budget``); these are preferences.
APPROXIMATE = re.compile(
    r'(?:\b(?:around|about|approximately|approx\.?|roughly|circa|close to|near|somewhere around|7awali|ta2riban)\b'
    r'|~|(?<!\w)(?:حوالي|حوالى|تقريبا|تقريباً)(?!\w))\s*', re.IGNORECASE)
_PLACEHOLDER_REASON = re.compile(r'^\s*(?:|n/?a|none|-+|\.+|ok|match(?:es)?|exact( match)?)\s*$', re.IGNORECASE)


def needs_request(kind: str | None) -> bool:
    return kind == 'needs'


def pick_reason(offer: CheckedOffer) -> str:
    """Why this offer suits the buyer's stated use, in one line, or '' when nothing says so.

    Requirements the checker proved (each with a quote from the offer's own page) come first; the assistant's
    own note on the match is used only when none was proved, and is labelled as not a checked fact."""
    met = [r for r in offer.requirements
           if r.get('status') == 'met' and not r.get('covered_elsewhere') and r.get('requirement')]
    if met:
        parts = []
        for r in met[:3]:
            quote = (r.get('quote') or '').strip()
            parts.append(f'{r["requirement"]} ("{quote[:80]}")' if quote and not quote.startswith('implied:')
                         else r['requirement'])
        return 'meets ' + '; '.join(parts)
    note = (offer.identity_reason or '').strip()
    if _PLACEHOLDER_REASON.match(note) or note.lower().startswith('not reviewed by the assistant'):
        return ''
    return f"assistant's note, not a checked fact: {note[:160]}"


def limit_picks(offers: list[CheckedOffer], kind: str | None) -> list[CheckedOffer]:
    """For a needs request: keep at most three "best" offers, each with a reason; the others become
    alternatives with the reason named. The checker's order (complete first, then by price) decides which
    three stay. Other request kinds are returned unchanged."""
    if not needs_request(kind):
        return offers
    # When no checked offer has a reason (#610: answerable requests ended with no pick at all), the checker's first
    # "best" offer stays the pick, labelled: how it suits the stated use is not confirmed. It already passed every
    # hard limit, the condition rule and the identity check; only the reason is missing.
    unreasoned = None
    if not any(o.tier == 'best' and pick_reason(o) for o in offers):
        unreasoned = next((o for o in offers if o.tier == 'best' and not o.outside_directory), None)
        if unreasoned is not None and UNCONFIRMED_USE not in unreasoned.gaps:
            unreasoned.gaps.append(UNCONFIRMED_USE)
    kept = 0
    for o in offers:
        if o.tier != 'best':
            continue
        if o is unreasoned:
            kept += 1
            continue
        why = NO_REASON if not pick_reason(o) else NOT_A_PICK if kept >= MAX_PICKS else None
        if why is None:
            kept += 1
            continue
        o.tier = 'alternative'
        if why not in o.downgrades:
            o.downgrades.append(why)
    return sorted(offers, key=lambda o: (o.outside_directory, TIER_ORDER[o.tier]))


def picks(offers: list[CheckedOffer]) -> list[CheckedOffer]:
    return [o for o in offers if o.tier == 'best'][:MAX_PICKS]


def approximate_budget(text: str | None) -> Decimal | None:
    """The amount of an approximate USD budget ("around $1,000", "about 800 USD", "~$500"), or None.
    A stated ceiling wins: "under $900" is a hard maximum, never a preference."""
    if not text or hard_budget(text) is not None:
        return None
    for m in APPROXIMATE.finditer(text):
        for amount, cur, start, _ in currency_amounts(text[m.end():m.end() + 20]):
            if cur == 'USD' and start <= 2:
                return amount
    return None


def budget_overshoot_note(offers: list[CheckedOffer], request_text: str | None, lang: str = 'en') -> str:
    """One line per pick priced above the buyer's approximate budget, saying by how much. '' when none."""
    budget = approximate_budget(request_text)
    if budget is None:
        return ''
    lines = []
    for o in picks(offers):
        if o.price is None or (o.currency or 'USD').upper() != 'USD' or o.price <= budget:
            continue
        lines.append(t('around_overshoot', lang, shop=o.shop, title=o.title[:70], price=o.price,
                       over=(o.price - budget).quantize(Decimal('0.01')), budget=budget))
    return '\n'.join(lines)


def mentioned_offers(message: str, offers: list[CheckedOffer]) -> list[CheckedOffer]:
    """Recommendable offers the message names: its shop and one of its listed amounts both appear."""
    text = message or ''
    low = text.lower()
    amounts = {(a.normalize(), c) for a, c, _, _ in currency_amounts(text)}
    out = []
    for o in offers:
        if o.tier not in ('best', 'alternative') or o.price is None or o.tier == BUYER_LISTING:
            continue
        if (o.shop or '').lower() in low and ((o.price.normalize(), (o.currency or 'USD').upper()) in amounts
                                              or (o.total is not None and (o.total.normalize(), 'USD') in amounts)):
            out.append(o)
    return out


def too_many_picks(message: str, offers: list[CheckedOffer], kind: str | None) -> bool:
    """Whether a needs answer written by the model presents more than three offers (#477)."""
    return needs_request(kind) and len(mentioned_offers(message, offers)) > MAX_PICKS


def picks_lines(offers: list[CheckedOffer], lang: str = 'en') -> list[str]:
    """The picks for a needs answer, written by code: shop, product, listed price and the reason."""
    lines = []
    for o in picks(offers):
        variant = f' ({o.variant})' if o.variant and o.variant not in ('Default Title', o.title) else ''
        amount = f'{o.currency or ""} {o.price}'.strip() if o.price is not None else 'no price published'
        reason = pick_reason(o) or t('why_unconfirmed', lang)
        lines.append(f'- {o.shop}: {o.title[:90]}{variant} - {amount}. {t("why_pick", lang)}: {reason}')
    return lines
