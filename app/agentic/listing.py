"""The buyer's list: what the agent changed, each change tied to the buyer's own words.

The agent changes the list with ``update_list``. Code accepts a change only when its quote is in the buyer's current
message and every number in the value is in the quote. A looser change (a higher budget, used items) applies at once,
like any other: it is shown to the buyer as a line they can undo, instead of a question that stops the turn. Each change
keeps the value it replaced, so an undo restores it without the buyer repeating the amount.
Money is Decimal text; an amount in Lebanese pounds is never converted.
"""
from __future__ import annotations

import copy
from decimal import Decimal, InvalidOperation
import re
import unicodedata

FIELDS = ('subject', 'exact_model', 'use', 'max_usd', 'target_usd', 'condition', 'needs', 'rejected')
CONDITIONS = ('new_only', 'used_ok')
LBP = re.compile(r'(l\.?\s?b\.?\s?p|ل\.?ل|ليرة|lira|لبنانية)', re.I)
DIGITS = re.compile(r'\d+(?:[.,]\d+)*')
ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def fresh() -> dict:
    return dict(subject=None, exact_model=None, use=None, max_usd=None, target_usd=None, condition='new_only', needs=[],
                rejected=[], sources={}, changes=[])


def norm(text: str) -> str:
    """For finding a quote: case, width, Arabic digits, quotes, dashes and spacing don't matter."""
    text = unicodedata.normalize('NFKC', text or '').translate(ARABIC_DIGITS).casefold()
    text = re.sub(r'[‘’‛`´]', "'", text)
    text = re.sub(r'[“”„«»]', '"', text)
    text = re.sub(r'[‐-―−]', '-', text)
    return ' '.join(text.split())


def quoted(quote: str, text: str) -> bool:
    q = norm(quote)
    return bool(q) and q in norm(text)


def amount(value) -> Decimal | None:
    try:
        d = Decimal(str(value).replace(',', '').strip())
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or d <= 0 or d > 100_000 or d.as_tuple().exponent < -2:
        return None
    return d


def _numbers(text: str) -> set[Decimal]:
    out = set()
    for raw in DIGITS.findall(norm(text)):
        d = amount(raw.replace(',', ''))
        if d is not None:
            out.add(d)
    return out


def update(lst: dict, change: dict, message: str, turn: int) -> tuple[bool, str]:
    """Apply one ``update_list`` call. Returns (applied, reason)."""
    field, op, value, quote = change.get('field'), change.get('op') or 'set', change.get('value'), change.get('quote')
    if field not in FIELDS:
        return False, f'unknown field {field!r}; use one of {", ".join(FIELDS)}'
    if not isinstance(quote, str) or not quoted(quote, message):
        return False, "the quote is not in the buyer's current message, word for word"
    if op == 'undo':
        return undo(lst, field, quote, turn)
    before = copy.deepcopy(lst[field])
    if field in ('max_usd', 'target_usd'):
        if value is None and op in ('remove', 'set'):
            lst[field] = None
        else:
            if LBP.search(quote) and not re.search(r'\$|usd|dollar|دولار|dolar', norm(quote)):
                return False, 'the buyer gave Lebanese pounds; ask for the amount in dollars, never convert'
            d = amount(value)
            if d is None:
                return False, 'the amount is not a positive number with at most two decimals'
            if d not in _numbers(quote):
                return False, 'the amount is not written in the quote; to take back an earlier change use op "undo"'
            lst[field] = format(d, 'f')
    elif field == 'condition':
        if value not in CONDITIONS:
            return False, f'condition must be one of {CONDITIONS}'
        lst['condition'] = value
    elif field in ('needs', 'rejected'):
        if not isinstance(value, str) or not value.strip() or len(value) > 120:
            return False, 'the value must be a short text'
        items = lst[field]
        if op == 'remove':
            keep = [x for x in items if norm(x) != norm(value)]
            if len(keep) == len(items):
                return False, f'{value!r} is not in {field}'
            lst[field] = keep
        elif all(norm(x) != norm(value) for x in items):
            items.append(value.strip())
    else:   # subject, exact_model, use
        if value is not None and (not isinstance(value, str) or len(value) > 120):
            return False, 'the value must be a short text or null'
        lst[field] = value.strip() if isinstance(value, str) and value.strip() else None
    lst['sources'][field] = dict(turn=turn, quote=quote.strip()[:200])
    lst['changes'].append(dict(turn=turn, field=field, op=op, value=value, quote=quote.strip()[:200], before=before))
    return True, 'applied'


def undo(lst: dict, field: str, quote: str, turn: int) -> tuple[bool, str]:
    """Put ``field`` back to what it was before the last turn that changed it. A second undo goes one step further back."""
    open_ = [c for c in lst['changes'] if c['field'] == field and 'before' in c and not c.get('undone')]
    if not open_:
        return False, f'no change of {field} to undo'
    last = [c for c in open_ if c['turn'] == open_[-1]['turn']]
    lst[field] = copy.deepcopy(last[0]['before'])
    for c in last:
        c['undone'] = True
    lst['sources'][field] = dict(turn=turn, quote=quote.strip()[:200])
    lst['changes'].append(dict(turn=turn, field=field, op='undo', value=lst[field], quote=quote.strip()[:200]))
    return True, 'applied'


NAMES = {      # the fields as the buyer reads them when one has just changed
    'en': dict(subject='product', exact_model='model', use='use', max_usd='maximum price', target_usd='target price',
               condition='condition', needs='needs', rejected='ruled out'),
    'ar': dict(subject='المنتج', exact_model='الموديل', use='الاستعمال', max_usd='الحد الأقصى', target_usd='السعر التقريبي',
               condition='الحالة', needs='الشروط', rejected='المستبعد'),
    'arabizi': dict(subject='el mantouj', exact_model='el model', use='el esti3mel', max_usd='el max',
                    target_usd='el se3er el ta2ribe', condition='el 7ale', needs='el shorout', rejected='li ma baddak ye'),
}
LABELS = {
    'en': dict(list='Your list', use='for', max='max', target='around', new='new only', used='used or refurbished OK',
               needs='needs', rejected='not', model='model', changed='changed now', undo='say "undo" to take a change back'),
    'ar': dict(list='طلبك', use='لـ', max='حد أقصى', target='حوالي', new='جديد فقط', used='مستعمل أو مجدّد مقبول',
               needs='الشروط', rejected='مش', model='الموديل', changed='تغيّر هلّق', undo='قول «رجّع» لتلغي التغيير'),
    'arabizi': dict(list='Talabak', use='la', max='max', target='7awale', new='jdid bass', used='msta3mal aw mjadad ok',
                    needs='shorout', rejected='mesh', model='model', changed='t8ayyar halla2', undo='2oul "undo" la telghe'),
}


def line(lst: dict, lang: str, turn: int) -> str:
    """The list as the buyer sees it, with this turn's changes marked."""
    t = LABELS.get(lang, LABELS['en'])
    parts = []
    if lst.get('exact_model'):
        parts.append(f"{t['model']}: {lst['exact_model']}")
    elif lst.get('subject'):
        parts.append(lst['subject'])
    if lst.get('use'):
        parts.append(f"{t['use']}: {lst['use']}")
    if lst.get('max_usd'):
        parts.append(f"{t['max']} ${lst['max_usd']}")
    if lst.get('target_usd'):
        parts.append(f"{t['target']} ${lst['target_usd']}")
    parts.append(t['new'] if lst.get('condition') != 'used_ok' else t['used'])
    if lst.get('needs'):
        parts.append(f"{t['needs']}: " + ', '.join(lst['needs']))
    if lst.get('rejected'):
        parts.append(f"{t['rejected']}: " + ', '.join(lst['rejected']))
    names = NAMES.get(lang, NAMES['en'])
    now = [names[c['field']] for c in lst.get('changes', []) if c['turn'] == turn and c['field'] in names]
    out = f"{t['list']}: " + ' · '.join(parts)
    if now:
        out += f" ({t['changed']}: {', '.join(dict.fromkeys(now))}; {t['undo']})"
    return out
