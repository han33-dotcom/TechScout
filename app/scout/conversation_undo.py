"""Undo on every change the buyer's list takes, and the "Got it" line (#587 task 4.1b, design revision row 9).

After each turn, code compares the list before and after it and records each applied change (a maximum set, lowered,
raised or removed; used items; a rejection or its undo; a like; a need, use or wish; the product, model or order) on the
turn's first Scout message, with an ``undo`` action the page can send (``{'type': 'undo', 'change': 'u4.1'}``).

Undoing a change restores exactly what that one change replaced, and only while the list still holds what the change
set: a change overwritten later is no longer undoable. Undoing is held to the same rule as any other change
(`conversation.py`, revision row 13): when the restored list would be **looser** than the current one (a higher or no
maximum, used items, an offer brought back, a hard need dropped, the exact model widened, the product dropped) Scout asks
with one tap ("Undo "Max $500"?"), and only a yes applies it; a stricter or neutral undo applies at once. Undoing the
buyer's own raise back to the lower maximum is stricter, so it applies at once.

Everything here is code over the stored list: no model, no shop. Change records live in Scout's own messages, written by
the server; a restored list is validated like any stored list.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import re

from app.scout.conversation import CHANGE_ID, Brief, BriefError, _norm, _reject_key, _widens
SCALARS = ('subject', 'exact_model', 'max_usd', 'target_usd', 'condition', 'order')
ITEMS = ('use', 'preferences', 'liked', 'rejected')
# Source keys of an item: typed changes and clicks name them differently.
SOURCE_PREFIXES = {'use': ('use',), 'preferences': ('preferences',), 'liked': ('liked', 'like'),
                   'rejected': ('rejected', 'reject')}
GOT_IT = {'en': 'Got it: {items}', 'ar': 'تمام: {items}', 'arabizi': 'Tamem: {items}'}
UNDONE = {'en': 'Undone. {got_it}', 'ar': 'رجّعتها. {got_it}', 'arabizi': 'Rajja3ta. {got_it}'}
NOT_UNDOABLE = {'en': "That change can't be undone any more: your list has changed since.",
                'ar': 'ما فيني رجّع هالتغيير: لائحتك تغيّرت من بعده.',
                'arabizi': "Ma fiye rajje3 hal taghyir: el list tghayyaret men ba3do."}


def _money(v: str) -> str:
    d = Decimal(v)
    return f'${d:,.0f}' if d == d.to_integral_value() else f'${d:,.2f}'


def _item_key(field: str, item) -> str:
    return _reject_key(item) if field == 'rejected' else str(item)


def _offer_name(offers: dict, oid: str) -> str:
    e = (offers or {}).get(oid) or {}
    title = str((e.get('offer') or {}).get('title') or '').strip()[:80]
    return f'{e.get("number")}. {title}' if title and e.get('number') else oid


def label(rec: dict, offers: dict | None = None) -> str:
    """The change in a few words, as the page shows it next to its Undo ("Max $960 (was $1,000)")."""
    f, op = rec['field'], rec['op']
    if f == 'max_usd':
        b, a = rec['before'], rec['after']
        if a is None:
            return f'Max removed (was {_money(b)})'
        return f'Max {_money(a)}' + (f' (was {_money(b)})' if b is not None else '')
    if f == 'target_usd':
        return 'Around removed' if rec['after'] is None else f'Around {_money(rec["after"])}'
    if f == 'condition':
        return 'Used OK' if rec['after'] == 'used_ok' else 'New only'
    if f == 'subject':
        return 'Product removed' if rec['after'] is None else f'Product: {rec["after"]}'
    if f == 'exact_model':
        return 'Exact model removed' if rec['after'] is None else f'Model: {rec["after"]}'
    if f == 'order':
        return 'Order removed' if rec['after'] is None else f'Sorted by {rec["after"]}'
    if f == 'requirements':
        hard = [r['text'] for r in rec['after']]
        return 'Needs: ' + ', '.join(hard) if hard else 'Needs cleared'
    item = rec['item']
    if f == 'rejected':
        name = _offer_name(offers, item['offer']) if 'offer' in item else item['words']
        return f'Not {name}' if op == 'add' else f'Brought back {name}'
    if f == 'liked':
        return f'Liked {_offer_name(offers, item)}' if op == 'add' else f'No longer liked {_offer_name(offers, item)}'
    word = {'use': 'Use', 'preferences': 'Wish'}[f]
    return f'{word}: {item}' if op == 'add' else f'{word} removed: {item}'


def changes(before: Brief, after: Brief, turn: int, offers: dict | None = None) -> list[dict]:
    """Each change the turn applied to the list, with its id, words and undo action. The choice of an offer, the
    language and the pending question are not list changes."""
    recs = []
    for f in SCALARS:
        b, a = getattr(before, f), getattr(after, f)
        if b != a:
            recs.append(dict(field=f, op='set', before=b, after=a, before_source=copy.deepcopy(before.sources.get(f))))
    if before.requirements != after.requirements:
        recs.append(dict(field='requirements', op='set', before=copy.deepcopy(before.requirements),
                         after=copy.deepcopy(after.requirements),
                         before_sources={k: v for k, v in before.sources.items() if k.startswith('requirements/')}))
    for f in ITEMS:
        b_items, a_items = getattr(before, f), getattr(after, f)
        b_keys, a_keys = [_item_key(f, x) for x in b_items], [_item_key(f, x) for x in a_items]
        for x, k in zip(a_items, a_keys):
            if k not in b_keys:
                recs.append(dict(field=f, op='add', item=copy.deepcopy(x), source=None))
        for x, k in zip(b_items, b_keys):
            if k not in a_keys:
                recs.append(dict(field=f, op='remove', item=copy.deepcopy(x), source=_source(before, f, x)))
    out = []
    for i, rec in enumerate(recs, start=1):
        rec['id'] = f'u{turn}.{i}'
        rec['text'] = label(rec, offers)
        rec['undo'] = dict(type='undo', change=rec['id'])
        out.append(rec)
    return out


def _source(brief: Brief, field: str, item):
    key = _item_key(field, item)
    for prefix in SOURCE_PREFIXES[field]:
        if f'{prefix}/{key}' in brief.sources:
            return copy.deepcopy(brief.sources[f'{prefix}/{key}'])
    return None


def find(conversation: dict, change_id) -> dict | None:
    """The change record ``change_id`` in Scout's messages, or None."""
    if not isinstance(change_id, str) or not CHANGE_ID.fullmatch(change_id):
        return None
    for m in reversed(conversation.get('messages') or []):
        if m.get('role') != 'scout':
            continue
        for rec in m.get('changes') or []:
            if isinstance(rec, dict) and rec.get('id') == change_id:
                return rec
    return None


def undo(brief: Brief, rec: dict, turn: int) -> Brief:
    """The list with ``rec`` undone. Raises BriefError when the list no longer holds what the change set (it was
    changed since), or the record is not one code wrote."""
    b = copy.deepcopy(brief)
    b.pending = None
    try:
        f, op = rec['field'], rec['op']
        if f in SCALARS and op == 'set':
            if getattr(b, f) != rec['after']:
                raise BriefError('changed since')
            setattr(b, f, rec['before'])
            if rec.get('before_source') is not None:
                b.sources[f] = copy.deepcopy(rec['before_source'])
            else:
                b.sources.pop(f, None)
        elif f == 'requirements' and op == 'set':
            if b.requirements != rec['after']:
                raise BriefError('changed since')
            b.requirements = copy.deepcopy(rec['before'])
            b.sources = {k: v for k, v in b.sources.items() if not k.startswith('requirements/')}
            b.sources.update(copy.deepcopy(rec.get('before_sources') or {}))
        elif f in ITEMS and op in ('add', 'remove'):
            items = getattr(b, f)
            key = _item_key(f, rec['item'])
            keys = [_item_key(f, x) for x in items]
            if op == 'add':
                if key not in keys:
                    raise BriefError('changed since')
                del items[keys.index(key)]
                for prefix in SOURCE_PREFIXES[f]:
                    b.sources.pop(f'{prefix}/{key}', None)
            else:
                if key in keys:
                    raise BriefError('changed since')
                if f == 'liked' and any(r.get('offer') == rec['item'] for r in b.rejected):
                    raise BriefError('the offer is rejected now')
                items.append(copy.deepcopy(rec['item']))
                b.sources[f'{f}/{key}'] = copy.deepcopy(rec.get('source')) or dict(turn=turn, quote='[undo]')
                if f == 'rejected' and 'offer' in rec['item']:
                    b.liked = [o for o in b.liked if o != rec['item']['offer']]
                    if b.chosen == rec['item']['offer']:
                        b.chosen = None
        else:
            raise BriefError('not a change code wrote')
        return Brief.from_dict(b.to_dict())   # validated like any stored list
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, BriefError):
            raise
        raise BriefError('not a change code wrote') from None


def loosens(current: Brief, restored: Brief) -> bool:
    """True when ``restored`` lets through anything ``current`` keeps out: the confirm-with-one-tap rule."""
    if current.max_usd is not None and (restored.max_usd is None
                                        or Decimal(restored.max_usd) > Decimal(current.max_usd)):
        return True
    if current.condition == 'new_only' and restored.condition == 'used_ok':
        return True
    if {_reject_key(r) for r in current.rejected} - {_reject_key(r) for r in restored.rejected}:
        return True
    hard_now = {_norm(r['text']) for r in current.requirements if r['hard']}
    hard_then = {_norm(r['text']) for r in restored.requirements if r['hard']}
    if hard_now - hard_then:
        return True
    if current.exact_model and (restored.exact_model is None or _widens(current.exact_model, restored.exact_model)):
        return True
    if current.subject and restored.subject is None:
        return True
    return False


def got_it(brief: Brief) -> str:
    """What the list now holds, in code's words from its chips ("Got it: Laptop · Max $600 · New only · Not o2")."""
    lang = brief.language if brief.language in GOT_IT else 'en'
    return GOT_IT[lang].format(items=' · '.join(c['text'] for c in brief.chips()))
