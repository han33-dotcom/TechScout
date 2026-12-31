"""Comparison #610: the sealed-file check, the planned item list and the repeat draw.

Holds no request or card text. Rules: results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md. Contacts no shop, model or
ledger. Usage: ``python -m eval.comparison_610 <sealed file> [--manifest <path>]``; prints IDs and counts only.
"""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import random
import re
import sys

SEED = 610
LANGS = ('en', 'ar', 'arabizi')
SINGLES = {'en': 12, 'ar': 4, 'arabizi': 4}
CARDS = {'en': 9, 'ar': 3, 'arabizi': 3}
REPEATS = {'en': 2, 'ar': 1, 'arabizi': 1}
CATEGORIES = {'phone', 'laptop', 'tablet', 'monitor', 'headphones'}
EXPECT = {'answerable', 'nothing', 'impossible', 'out_of_scope'}
KINDS = {'exact', 'needs', 'compare'}
CONDITIONS = {'new', 'any'}
WHEN = {'always', 'options>=1', 'options>=2'}
TURNS = 5
# Item sets in this format: #610 itself, and the smaller sets written later for experiments (by ``issue``).
SHAPES = {
    610: dict(singles=SINGLES, cards=CARDS, singles_need={'nothing', 'out_of_scope'},
              cards_need={'nothing', 'out_of_scope'}),
    'agentic-1': dict(singles={'en': 5, 'ar': 2, 'arabizi': 2}, cards={'en': 4, 'ar': 1, 'arabizi': 1},
                      singles_need={'nothing', 'out_of_scope'}, cards_need={'nothing'}),
    'agentic-2': dict(singles={'en': 10, 'ar': 4, 'arabizi': 4}, cards={'en': 8, 'ar': 2, 'arabizi': 2},
                      singles_need={'nothing', 'out_of_scope'}, cards_need={'nothing'}),
    # The agentic experiment's made-up development items, graded once for a check (never evaluation items).
    'agentic-dev': dict(ids=dict(singles=[('S01', 'en'), ('S02', 'ar'), ('S03', 'arabizi'), ('S04', 'en')],
                                 cards=[('C01', 'en'), ('C02', 'ar'), ('C03', 'arabizi')]),
                        categories=False, singles_need=set(), cards_need=set()),
}
MAIN = ('scout', 'chatgpt_strongest', 'claude_strongest', 'control')
DEFAULTS = ('chatgpt_default', 'claude_default')
SINGLE_KEYS = {'id', 'language', 'category', 'kind', 'expect', 'text', 'must', 'prefer', 'max_usd', 'condition',
               'pass_rule'}
CARD_KEYS = {'id', 'language', 'category', 'expect', 'goal', 'facts', 'limits', 'changes', 'turns', 'final_must',
             'final_max_usd', 'final_condition', 'pass_rule'}
ARABIC = re.compile('[؀-ۿ]')
PLACE = re.compile(r'leban(?:on|ese)|lebnen|لبنان', re.IGNORECASE)


def ids(prefix: str, sizes: dict[str, int]) -> dict[str, list[str]]:
    out, n = {}, 0
    for lang in LANGS:
        out[lang] = [f'{prefix}{i:02d}' for i in range(n + 1, n + sizes[lang] + 1)]
        n += sizes[lang]
    return out


def repeat_ids(seed: int = SEED) -> dict[str, list[str]]:
    """The four singles and four cards run three times, drawn by language before any run."""
    rng = random.Random(seed)
    return {name: sorted(x for lang in LANGS for x in rng.sample(ids(prefix, sizes)[lang], REPEATS[lang]))
            for name, prefix, sizes in (('singles', 'S', SINGLES), ('cards', 'C', CARDS))}


def plan(conversation: bool = True) -> list[tuple[str, str, int]]:
    """Every graded item as (arm, item, run): 260, or 176 on a conversation no-go."""
    singles = [x for v in ids('S', SINGLES).values() for x in v]
    cards = [x for v in ids('C', CARDS).values() for x in v]
    again, out = repeat_ids(), []
    for arm in MAIN + DEFAULTS:
        for item in singles:
            three = arm == 'scout' or (arm in ('chatgpt_strongest', 'claude_strongest') and item in again['singles'])
            out += [(arm, item, run) for run in range(1, 4 if three else 2)]
    for arm in MAIN if conversation else ():
        for item in cards:
            three = arm != 'control' and item in again['cards']
            out += [(arm, item, run) for run in range(1, 4 if three else 2)]
    return out


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _words(x) -> bool:
    return isinstance(x, str) and bool(x.strip())


def _list(x) -> bool:
    return isinstance(x, list) and all(_words(v) for v in x)


def _changes(x) -> bool:
    """Changes of mind: plain text (#610), or each with the turn it happens in (agentic-1's brief asked for that)."""
    return isinstance(x, list) and all(
        _words(v) or (isinstance(v, dict) and set(v) == {'turn', 'change'} and _words(v['change'])
                      and isinstance(v['turn'], int) and not isinstance(v['turn'], bool) and 1 <= v['turn'] <= TURNS)
        for v in x)


def _money(value) -> bool:
    """Decimal text or unknown; never a float, zero or negative."""
    if value is None:
        return True
    try:
        return isinstance(value, str) and Decimal(value).is_finite() and Decimal(value) > 0
    except InvalidOperation:
        return False


def _script(text: str, lang: str) -> bool:
    return bool(ARABIC.search(text)) == (lang == 'ar')


def _common(row: dict, where: str, keys: set[str], errors: list[str]) -> bool:
    if set(row) != keys:
        errors.append(f'{where}: keys')
        return False
    if row['language'] not in LANGS:
        errors.append(f'{where}: language')
    if row['expect'] not in EXPECT:
        errors.append(f'{where}: expect')
    # 'other' is exactly the out-of-scope category, so a refusal can't hide inside the five.
    if row['category'] not in CATEGORIES | {'other'} or (row['category'] == 'other') != (row['expect'] == 'out_of_scope'):
        errors.append(f'{where}: category')
    if not _words(row['pass_rule']):
        errors.append(f'{where}: pass rule')
    return True


def validate(doc: dict) -> list[str]:
    """Problems by ID. Never includes any item text."""
    if not isinstance(doc, dict) or set(doc) != {'format', 'issue', 'singles', 'cards'}:
        return ['file: keys']
    errors, openings = [], Counter()
    shape = SHAPES.get(doc['issue']) if isinstance(doc['issue'], (int, str)) else None
    if doc['format'] != 1 or shape is None:
        errors.append('file: format or issue')
        shape = SHAPES[610]
    for name, prefix in (('singles', 'S'), ('cards', 'C')):
        rows = doc[name]
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            return errors + [f'{name}: not a list of objects']
        want = (list(shape['ids'][name]) if 'ids' in shape
                else [(x, lang) for lang, v in ids(prefix, shape[name]).items() for x in v])
        if [(r.get('id'), r.get('language')) for r in rows] != want:
            errors.append(f'{name}: ids, order or languages')
        missing = CATEGORIES - {r.get('category') for r in rows}
        if missing and shape.get('categories', True):
            errors.append(f'{name}: categories missing')
        if not shape[f'{name}_need'] <= {r.get('expect') for r in rows}:
            errors.append(f'{name}: no "nothing found" or out-of-scope item')
    for r in doc['singles']:
        w = str(r.get('id'))
        if not _common(r, w, SINGLE_KEYS, errors):
            continue
        if r['kind'] not in KINDS:
            errors.append(f'{w}: kind')
        if not _words(r['text']) or not _script(r['text'], r['language']) or not PLACE.search(r['text']):
            errors.append(f'{w}: text, script or place')
        else:
            openings[' '.join(r['text'].casefold().split())] += 1
        if not _list(r['must']) or not r['must'] or not _list(r['prefer']):
            errors.append(f'{w}: must or prefer')
        if not _money(r['max_usd']):
            errors.append(f'{w}: max_usd')
        if r['condition'] not in CONDITIONS:
            errors.append(f'{w}: condition')
    for r in doc['cards']:
        w = str(r.get('id'))
        if not _common(r, w, CARD_KEYS, errors):
            continue
        if not _words(r['goal']) or not _list(r['limits']) or not r['limits'] or not _changes(r['changes']):
            errors.append(f'{w}: goal, limits or changes')
        if not isinstance(r['facts'], dict) or not r['facts'] or not all(
                _words(k) and _words(v) and _script(v, r['language']) for k, v in r['facts'].items()):
            errors.append(f'{w}: facts')
        if not isinstance(r['turns'], list) or len(r['turns']) != TURNS:
            errors.append(f'{w}: turns')
            continue
        for n, cases in enumerate(r['turns'], 1):
            ok = isinstance(cases, list) and cases and all(
                isinstance(c, dict) and set(c) == {'when', 'say'} and c['when'] in WHEN and _words(c['say'])
                and _script(c['say'], r['language']) for c in cases)
            # Exactly one fallback, last: every product gets a reply whatever it showed.
            if not ok or [c['when'] == 'always' for c in cases] != [False] * (len(cases) - 1) + [True]:
                errors.append(f'{w}: turn {n}')
            elif n == 1 and (len(cases) != 1 or not PLACE.search(cases[0]['say'])):
                errors.append(f'{w}: opening')
            elif n == 1:
                openings[' '.join(cases[0]['say'].casefold().split())] += 1
        if r['expect'] == 'answerable' and not r['final_must'] or not _list(r['final_must']):
            errors.append(f'{w}: final_must')
        if not _money(r['final_max_usd']) or r['final_condition'] not in CONDITIONS:
            errors.append(f'{w}: final limits')
    if any(n > 1 for n in openings.values()):
        errors.append('file: duplicate openings')
    return errors


def choose(cases: list[dict], options: int) -> str:
    """The scripted line for a turn: the first case whose condition holds."""
    for c in cases:
        if c['when'] == 'always' or options >= int(c['when'].rpartition('>=')[2]):
            return c['say']
    raise ValueError('no case applies')


def manifest(raw: bytes) -> dict:
    doc = json.loads(raw.decode('utf-8'))
    errors = validate(doc)
    if errors:
        raise ValueError('; '.join(errors))

    def counts(rows):
        return dict(total=len(rows), language=dict(sorted(Counter(r['language'] for r in rows).items())),
                    expect=dict(sorted(Counter(r['expect'] for r in rows).items())))

    return dict(issue=610, sha256=sha256(raw), bytes=len(raw), singles=counts(doc['singles']),
                cards=counts(doc['cards']), turns_per_card=TURNS, seed=SEED, repeats=repeat_ids(),
                graded_items=dict(go=len(plan()), no_go=len(plan(False))))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sealed', type=Path)
    ap.add_argument('--manifest', type=Path, help='compare with this manifest')
    ap.add_argument('--write', type=Path, help='write the manifest here')
    args = ap.parse_args(argv)
    try:
        m = manifest(args.sealed.read_bytes())
    except ValueError as e:                       # JSON errors carry no text in their message
        print(f'INVALID: {e}')
        return 1
    if args.write:
        args.write.write_bytes((json.dumps(m, indent=1) + '\n').encode())
    if args.manifest and json.loads(args.manifest.read_text('utf-8')) != m:
        print('DIFFERENT from the manifest: ' + m['sha256'])
        return 1
    print(json.dumps(m, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
