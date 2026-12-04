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


# The fixed words of change labels and the "Got it" line, in the buyer's language (review of #587, finding 6). Values the
# buyer gave (a use, a wish, a model, rejected words) stay as written.
WORDS = {
    'en': dict(max='Max {amount}', was=' (was {amount})', max_removed='Max removed (was {amount})',
               around='Around {amount}', around_removed='Around removed', new_only='New only', used_ok='Used OK',
               models='Models: {x}', models_cleared='Models cleared', product='Product: {x}', product_removed='Product removed', model='Model: {x}',
               model_removed='Exact model removed', order='Sorted by {x}', order_removed='Order removed',
               needs='Needs: {x}', needs_cleared='Needs cleared', not_='Not {x}', back='Brought back {x}',
               liked='Liked {x}', unliked='No longer liked {x}', use='Use: {x}', use_removed='Use removed: {x}',
               wish='Wish: {x}', wish_removed='Wish removed: {x}', option='option {n}'),
    'ar': dict(max='الحد الأقصى {amount}', was=' (كان {amount})', max_removed='شلنا الحد الأقصى (كان {amount})',
               around='حوالي {amount}', around_removed='شلنا "حوالي"', new_only='جديد بس', used_ok='المستعمل مقبول',
               models='الموديلات: {x}', models_cleared='شلنا الموديلات', product='المنتج: {x}', product_removed='شلنا المنتج', model='الموديل: {x}',
               model_removed='شلنا الموديل بالضبط', order='الترتيب حسب {x}', order_removed='شلنا الترتيب',
               needs='الشروط: {x}', needs_cleared='شلنا الشروط', not_='مش {x}', back='رجّعنا {x}',
               liked='عجبك {x}', unliked='ما عاد عاجبك {x}', use='الاستعمال: {x}', use_removed='شلنا الاستعمال: {x}',
               wish='أمنية: {x}', wish_removed='شلنا الأمنية: {x}', option='الخيار {n}'),
    'arabizi': dict(max='Max {amount}', was=' (ken {amount})', max_removed='Shilna el max (ken {amount})',
                    around='7awale {amount}', around_removed='Shilna "7awale"', new_only='Jdid bas',
                    used_ok='El mosta3mal ma2boul', models='El models: {x}',
                    models_cleared='Shilna el models', product='El mantoj: {x}', product_removed='Shilna el mantoj',
                    model='El model: {x}', model_removed='Shilna el model bel zabet', order='Mratab 7asab {x}',
                    order_removed='Shilna el tartib', needs='El shurut: {x}', needs_cleared='Shilna el shurut',
                    not_='Mesh {x}', back='Rajja3na {x}', liked='3ajabak {x}', unliked='Ma 3ad 3ajbak {x}',
                    use='El este3mel: {x}', use_removed='Shilna el este3mel: {x}', wish='Amniye: {x}',
                    wish_removed='Shilna el amniye: {x}', option='option {n}'),
}
SUBJECTS = {'en': {'phone': 'Phone', 'laptop': 'Laptop', 'tablet': 'Tablet', 'monitor': 'Monitor',
                   'headphones': 'Headphones', 'earbuds': 'Earbuds'},
            'ar': {'phone': 'تلفون', 'laptop': 'لابتوب', 'tablet': 'تابلت', 'monitor': 'شاشة', 'headphones': 'سماعات',
                   'earbuds': 'سماعات أذن'},
            'arabizi': {'phone': 'Telefon', 'laptop': 'Laptop', 'tablet': 'Tablet', 'monitor': 'Shashe',
                        'headphones': 'Headphones', 'earbuds': 'Earbuds'}}
ORDERS = {'en': {'price': 'price', 'warranty': 'warranty', 'storage': 'storage', 'screen': 'screen',
                 'battery': 'battery'},
          'ar': {'price': 'السعر', 'warranty': 'الكفالة', 'storage': 'التخزين', 'screen': 'الشاشة',
                 'battery': 'البطارية'},
          'arabizi': {'price': 'el se3er', 'warranty': 'el kafele', 'storage': 'el storage', 'screen': 'el shashe',
                      'battery': 'el battery'}}


def _lang(lang) -> str:
    return lang if lang in WORDS else 'en'


def _money(v: str, lang: str = 'en') -> str:
    d = Decimal(v)
    n = f'{d:,.0f}' if d == d.to_integral_value() else f'{d:,.2f}'
    return f'${n}' if lang == 'en' else f'{n}$'


def _item_key(field: str, item) -> str:
    return _reject_key(item) if field == 'rejected' else str(item)


def _offer_name(offers: dict, oid: str, lang: str = 'en') -> str:
    """A card as the buyer sees it: its number and title ("2. JBL Tune 770NC"), never the internal id."""
    e = (offers or {}).get(oid) or {}
    title = str((e.get('offer') or {}).get('title') or '').strip()[:80]
    number = e.get('number') or (oid[1:] if isinstance(oid, str) and oid[1:].isdigit() else None)
    if title and number:
        return f'{number}. {title}'
    return WORDS[_lang(lang)]['option'].format(n=number) if number else ''


def _subject(value: str, lang: str) -> str:
    return SUBJECTS[lang].get(value, value)


def label(rec: dict, offers: dict | None = None, lang: str = 'en') -> str:
    """The change in a few words in the buyer's language, as the page shows it next to its Undo ("Max $960 (was
    $1,000)", "Not 2. JBL Tune 770NC")."""
    w = WORDS[_lang(lang)]
    lang = _lang(lang)
    f, op = rec['field'], rec['op']
    if f == 'max_usd':
        b, a = rec['before'], rec['after']
        if a is None:
            return w['max_removed'].format(amount=_money(b, lang))
        return w['max'].format(amount=_money(a, lang)) + (w['was'].format(amount=_money(b, lang)) if b is not None
                                                          else '')
    if f == 'target_usd':
        return w['around_removed'] if rec['after'] is None else w['around'].format(amount=_money(rec['after'], lang))
    if f == 'condition':
        return w['used_ok'] if rec['after'] == 'used_ok' else w['new_only']
    if f == 'subject':
        return w['product_removed'] if rec['after'] is None else w['product'].format(x=_subject(rec['after'], lang))
    if f == 'exact_model':
        return w['model_removed'] if rec['after'] is None else w['model'].format(x=rec['after'])
    if f == 'order':
        return w['order_removed'] if rec['after'] is None else w['order'].format(
            x=ORDERS[lang].get(rec['after'], rec['after']))
    if f == 'models':
        if rec['after']:
            return w['models'].format(x=' / '.join(rec['after']))
        return w['model'].format(x=rec['after_exact']) if rec.get('after_exact') else w['models_cleared']
    if f == 'requirements':
        texts = [r['text'] for r in rec['after']]
        return w['needs'].format(x=', '.join(texts)) if texts else w['needs_cleared']
    item = rec['item']
    if f == 'rejected':
        name = _offer_name(offers, item['offer'], lang) if 'offer' in item else item['words']
        return (w['not_'] if op == 'add' else w['back']).format(x=name)
    if f == 'liked':
        return (w['liked'] if op == 'add' else w['unliked']).format(x=_offer_name(offers, item, lang))
    key = {'use': 'use', 'preferences': 'wish'}[f]
    return w[key if op == 'add' else f'{key}_removed'].format(x=item)


def changes(before: Brief, after: Brief, turn: int, offers: dict | None = None) -> list[dict]:
    """Each change the turn applied to the list, with its id, words and undo action. The choice of an offer, the
    language and the pending question are not list changes."""
    recs = []
    for f in SCALARS:
        if f == 'exact_model' and before.models != after.models:
            continue   # one record with the alternatives below, so one undo puts both back
        b, a = getattr(before, f), getattr(after, f)
        if b != a:
            recs.append(dict(field=f, op='set', before=b, after=a, before_source=copy.deepcopy(before.sources.get(f))))
    if before.models != after.models:
        recs.append(dict(field='models', op='set', before=list(before.models), after=list(after.models),
                         before_exact=before.exact_model, after_exact=after.exact_model,
                         before_sources={k: v for k, v in before.sources.items()
                                         if k.startswith('models/') or k == 'exact_model'}))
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
        rec['text'] = label(rec, offers, after.language)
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
        elif f == 'models' and op == 'set':
            if b.models != rec['after'] or b.exact_model != rec.get('after_exact'):
                raise BriefError('changed since')
            b.models, b.exact_model = list(rec['before']), rec.get('before_exact')
            b.sources = {k: v for k, v in b.sources.items() if not (k.startswith('models/') or k == 'exact_model')}
            b.sources.update(copy.deepcopy(rec.get('before_sources') or {}))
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
    if current.models and ({_norm(m) for m in restored.models} - {_norm(m) for m in current.models}
                           or (not restored.models and restored.exact_model is None)):
        return True   # an alternative the list does not hold now, or no model at all
    if current.subject and restored.subject is None:
        return True
    return False


def got_it(brief: Brief, offers: dict | None = None) -> str:
    """What the list now holds, in the buyer's language, with cards named by their number and title ("Got it:
    Laptop · Max $600 · New only · Not 2. JBL Tune 770NC")."""
    lang = _lang(brief.language)
    w = WORDS[lang]
    items = []
    if brief.exact_model:
        items.append(brief.exact_model)
    elif brief.models:
        items.append(' / '.join(brief.models))
    elif brief.subject:
        items.append(_subject(brief.subject, lang))
    if brief.max_usd is not None:
        items.append(w['max'].format(amount=_money(brief.max_usd, lang)))
    if brief.target_usd is not None:
        items.append(w['around'].format(amount=_money(brief.target_usd, lang)))
    items.append(w['used_ok'] if brief.condition == 'used_ok' else w['new_only'])
    items += list(brief.use)
    items += [r['text'] for r in brief.requirements]
    items += list(brief.preferences)
    items += [w['not_'].format(x=_offer_name(offers, r['offer'], lang) if 'offer' in r else r['words'])
              for r in brief.rejected]
    return GOT_IT[lang].format(items=' · '.join(i for i in items if i))
