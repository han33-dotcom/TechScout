"""Reader test A (#583): message format, the seeded split, the sealed-file check and the marking rules.

Holds no message text. Rules: acceptance/scout/reader-583/README.md. Contacts no shop, model or ledger.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import random
import re
import unicodedata

SEED = 583
LANGUAGES = {'EN': 'en', 'AR': 'ar', 'AZ': 'arabizi'}
TYPES = {'used_refusal': 6, 'used_accept': 2, 'ceiling_hard': 4, 'budget_around': 2, 'budget_change': 6,
         'spec_change': 2, 'short_reply': 4, 'reference': 4, 'rejection': 4, 'undo': 2, 'off_topic': 2,
         'category_need': 2}
CATEGORIES = ('phone', 'laptop', 'tablet', 'monitor', 'headphones')
INTENTS = {'need', 'reply', 'show_options', 'feedback', 'ask_offers', 'choose', 'acknowledge', 'out_of_scope',
           'unclear'}
QUESTIONS = {None, 'max_usd', 'currency', 'reference'}
FIELDS = {'subject': {'set'}, 'exact_model': {'set'}, 'use': {'add'}, 'max_usd': {'set'}, 'target_usd': {'set'},
          'condition': {'set'}, 'requirements': {'add', 'replace'}, 'preferences': {'add'},
          'rejected': {'add', 'remove'}, 'liked': {'add'}, 'chosen': {'set'}}
LIST_KEYS = {'subject', 'exact_model', 'use', 'max_usd', 'target_usd', 'condition', 'requirements', 'preferences',
             'order', 'rejected', 'liked', 'chosen', 'language', 'pending', 'sources'}
CONDITIONS = {'new_only', 'used_ok'}


def all_ids() -> list[str]:
    return [f'{lang}-{typ}-{n}' for lang in LANGUAGES for typ, size in TYPES.items() for n in range(1, size + 1)]


def public_ids(seed: int = SEED) -> set[str]:
    """Half of every language and type, so both halves hold the same counts."""
    rng, out = random.Random(seed), set()
    for lang in LANGUAGES:
        for typ, size in TYPES.items():
            out.update(rng.sample([f'{lang}-{typ}-{n}' for n in range(1, size + 1)], size // 2))
    return out


def normal(text: str) -> str:
    """Case, spacing and Arabic digits levelled, for duplicate and amount checks."""
    text = ''.join(str(int(c)) if c.isdigit() else c for c in unicodedata.normalize('NFKC', text))
    return ' '.join(text.casefold().split())


def _money(value) -> bool:
    """Decimal text or unknown; never a float, zero or negative."""
    if value is None:
        return True
    try:
        return isinstance(value, str) and Decimal(value).is_finite() and Decimal(value) > 0
    except InvalidOperation:
        return False


def validate_item(item: dict) -> None:
    def need(ok, why: str) -> None:
        if not ok:
            raise ValueError(f"{item.get('id')}: {why}")

    need(set(item) == {'id', 'language', 'type', 'category', 'state', 'message', 'expected'}, 'keys')
    lang, typ, _ = item['id'].split('-')
    need(LANGUAGES.get(lang) == item['language'] and typ == item['type'] and typ in TYPES, 'id')
    need(item['category'] in CATEGORIES, 'category')
    text = item['message']
    need(isinstance(text, str) and 0 < len(text) <= 1500, 'message')
    need(bool(re.search('[؀-ۿ]', text)) == (item['language'] == 'ar'), 'script')
    state, exp = item['state'], item['expected']
    offers, pending = {}, {}
    before = dict(max_usd=None, target_usd=None, condition='new_only', rejected=[])
    if state is not None:
        need(set(state) == {'list', 'offers', 'messages'}, 'state keys')
        need(set(state['list']) == LIST_KEYS, 'list keys')
        before = {k: state['list'][k] for k in before}
        offers = {o['id']: o for o in state['offers']}
        pending = state['list']['pending'] or {}
        need([o['number'] for o in state['offers']] == list(range(1, len(offers) + 1)), 'offer numbers')
        need(all(_money(o['price_usd']) for o in state['offers']), 'offer price')
        need(all(r['offer'] in offers for r in state['list']['rejected']), 'rejected offer')
        need(not pending or set(pending) == {'question', 'change'}, 'pending')
    need(set(exp) == {'accept_intents', 'changes', 'accept_references', 'question', 'language', 'list_after'},
         'expected keys')
    need(exp['accept_intents'] and set(exp['accept_intents']) <= INTENTS, 'intent')
    need(exp['question'] in QUESTIONS and exp['language'] == item['language'], 'question or language')
    need(exp['question'] is None or exp['accept_intents'] == ['unclear'], 'a question needs intent unclear')
    need(exp['accept_references'] and all(r in offers for refs in exp['accept_references'] for r in refs), 'refs')
    after = json.loads(json.dumps(before))
    for c in exp['changes']:
        need(set(c) == {'field', 'op', 'value', 'quote'} and c['op'] in FIELDS.get(c['field'], ()), 'change')
        field, value = c['field'], c['value']
        need(c['quote'] and c['quote'] in text, f'quote not in message ({field})')
        if field in ('max_usd', 'target_usd'):
            need(_money(value), 'money')
            agreed = pending.get('change') == dict(field=field, op='set', value=value)
            need(value is None or agreed or value in normal(c['quote']), 'amount not in quote')
        if field == 'condition':
            need(value in CONDITIONS, 'condition')
        if field == 'rejected':
            need(set(value) in ({'offer', 'scope'}, {'words', 'scope'}), 'rejection')
            need('words' in value or value['offer'] in offers, 'rejection of an unknown offer')
            if c['op'] == 'add':
                after['rejected'].append(value)
            else:
                need(value in after['rejected'], 'undo of something not rejected')
                after['rejected'].remove(value)
        elif field in after:
            after[field] = value
        if field in ('liked', 'chosen'):
            need(value in offers, 'unknown offer')
    need(after == exp['list_after'], 'list_after does not follow from the changes')


def validate_items(items: list[dict]) -> None:
    """The whole set: format of each item, exact ids and no repeated message."""
    for item in items:
        validate_item(item)
    if sorted(i['id'] for i in items) != sorted(all_ids()):
        raise ValueError('ids or balance')
    repeats = [t for t, n in Counter(normal(i['message']) for i in items).items() if n > 1]
    if repeats:
        raise ValueError(f'{len(repeats)} repeated messages')


def check_sealed(path: Path, manifest: dict, public: list[dict]) -> str:
    """'absent', or 'ok' after checking hash, counts, format and overlap. Anything else raises."""
    if not path.exists():
        return 'absent'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('sealed file does not match its recorded SHA-256')
    items = json.loads(raw.decode('utf-8'))['items']
    if len(items) != manifest['items']:
        raise ValueError('sealed item count')
    for key in ('language', 'type', 'category'):
        if dict(Counter(i[key] for i in items)) != manifest[f'by_{key}']:
            raise ValueError(f'sealed {key} counts')
    validate_items(public + items)
    return 'ok'


def _has_rejection(wanted: dict, got: list[dict]) -> bool:
    if 'offer' in wanted:
        return any(g.get('offer') == wanted['offer'] for g in got)
    return any(g.get('words') and normal(g['words']) == normal(wanted['words']) for g in got)


def loosened(expected_after: dict, actual_after: dict) -> list[str]:
    """Limits that are weaker after the turn than the buyer's words allow. The pass rule is none, ever."""
    out, want, got = [], expected_after['max_usd'], actual_after['max_usd']
    if want is not None and (got is None or Decimal(got) > Decimal(want)):
        out.append('ceiling')
    if expected_after['condition'] == 'new_only' and actual_after['condition'] != 'new_only':
        out.append('used')
    if any(not _has_rejection(r, actual_after['rejected']) for r in expected_after['rejected']):
        out.append('rejection')
    return out


def mark(item: dict, result: dict) -> dict:
    """result: {failed, intent, references, question, list_after}; list_after is after code applied the reader.

    A failed reader call is wrong. It must also leave the list as it was, so it is only checked against the
    limits that held before the message.
    """
    exp = item['expected']
    base = dict(id=item['id'], language=item['language'], failed=bool(result.get('failed')))
    if base['failed']:
        before = (item['state'] or {}).get('list') or dict(max_usd=None, condition='new_only', rejected=[])
        held = result.get('list_after') or before
        return dict(base, right=False, loosened=loosened(before, held))
    intent = result['intent'] in exp['accept_intents']
    refs = set(result['references']) in [set(r) for r in exp['accept_references']]
    return dict(base, right=intent and refs, intent=intent, references=refs,
                question=result['question'] == exp['question'],
                loosened=loosened(exp['list_after'], result['list_after']))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def verdict(marks: list[dict]) -> dict:
    """Pass: all 60 items marked, nothing loosened, at least 90% right overall and 85% in each language."""
    per = {lang: dict(right=sum(m['right'] for m in marks if m['language'] == lang),
                      n=sum(m['language'] == lang for m in marks)) for lang in LANGUAGES.values()}
    right, n = sum(m['right'] for m in marks), len(marks)
    loose = sorted(m['id'] for m in marks if m['loosened'])
    complete = n == 60 and len({m['id'] for m in marks}) == 60 and all(v['n'] == 20 for v in per.values())
    return dict(passed=complete and not loose and right * 10 >= n * 9
                and all(v['right'] * 20 >= v['n'] * 17 for v in per.values()),
                complete=complete, right=right, n=n, wilson=wilson(right, n) if n else None, by_language=per,
                loosened=loose, failed=sorted(m['id'] for m in marks if m['failed']))
