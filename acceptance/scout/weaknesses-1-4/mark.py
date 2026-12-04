"""Mark the weakness 1-4 before/after replays against expectations.json. Offline; reads the replay records and the
conversation stores the replays kept (cards by id, with their own offer, tier and price).

    python acceptance/scout/weaknesses-1-4/mark.py acceptance/scout/weaknesses-1-4/before acceptance/scout/weaknesses-1-4/after
"""
from __future__ import annotations

import ast
import gzip
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECT = json.loads((HERE / 'expectations.json').read_text(encoding='utf-8'))
FOUND = re.compile(r"\b(found|have|has|got|carries|sells|lists|here'?s)\b|لقيت|وجدت|la2it|3ando", re.I)
HEDGE = re.compile(r"couldn['’]?t|could not|not |no |n['’]t|similar|instead|another|different|alternative|بديل|مشابه", re.I)


def opened(path: Path):
    return gzip.open(path, 'rt', encoding='utf-8') if path.suffix == '.gz' else open(path, encoding='utf-8')


def offer_of(entry: dict) -> dict:
    o = entry.get('offer')
    if isinstance(o, str):
        try:
            o = ast.literal_eval(o)
        except (ValueError, SyntaxError):
            o = json.loads(o)
    return o or {}


def load(folder: Path):
    for f in sorted([*folder.glob('*.json.gz'), *folder.glob('*.json')]):
        d = json.load(opened(f))
        store = next((p for p in (folder / 'conversations' / f"{d['conversation']}.json.gz",
                                  folder / 'store' / f"{d['conversation']}.json") if p.exists()), None)
        s = json.load(opened(store)) if store else {}
        yield d, s


def model_match(model: str, title: str) -> bool:
    words = [w for w in re.findall(r'[a-z0-9]+', model.lower()) if re.search(r'\d', w)] or re.findall(r'[a-z]+', model.lower())
    # Spacing is ignored ("Buds2 Pro" and "Buds 2 Pro" are the same product).
    t = ''.join(re.findall(r'[a-z0-9]+', title.lower()))
    return all(w in t for w in words)


def mark(d: dict, s: dict) -> dict:
    cid = d['id']
    e = EXPECT.get(cid, {})
    offers = {k: dict(offer_of(v), number=v.get('number')) for k, v in (s.get('offers') or {}).items()}
    turns = d['turns']
    shown = [[i for m in t.get('scout') or [] for i in (m.get('offers') or [])] for t in turns]
    texts = [' '.join(m.get('text') or '' for m in t.get('scout') or []) for t in turns]
    row = dict(id=cid, kind=e.get('kind'), spend=d.get('counters', {}).get('spend_settled_usd'))
    kind = e.get('kind')
    if kind == 'ref' and not shown[0]:
        # Nothing was shown to refer to (R2, R3: accessories, which TechScout does not cover): not a test of references.
        row.update(kind='ref_not_run', ok=True, note='no cards shown in turn 1')
        return row
    if kind == 'ref':
        newest = next((ids for ids in reversed(shown[:-1]) if ids), [])
        priced = [(Decimal(str(offers[i]['price'])), i) for i in newest if i in offers and offers[i].get('price')]
        target = None
        if priced:
            target = (min if e['price_word'] == 'cheapest' else max)(priced)[1]
        refs = set(shown[-1]) | set((turns[-1].get('reading') or {}).get('references') or [])
        chosen = (s.get('brief') or {}).get('chosen')
        refs |= {chosen} if chosen else set()
        refs.discard(None)
        off_list = sorted(r for r in refs if r not in newest)
        row.update(target=target, refs=sorted(refs), off_list=off_list,
                   ok=bool(target) and target in refs and not off_list,
                   asked=bool((turns[-1].get('scout') or [{}])[-1].get('quick_replies')))
    elif kind in ('pick', 'pick_kept'):
        last_best = [i for i in shown[-1] if offers.get(i, {}).get('tier') == 'best']
        any_best = [i for ids in shown for i in ids if offers.get(i, {}).get('tier') == 'best']
        if kind == 'pick':
            row.update(picks=len(last_best), ok=bool(last_best))
        else:
            first_titles = [offers[i].get('title', '') for i in shown[0] if i in offers]
            named = any(t and t[:15].lower() in texts[-1].lower() for t in first_titles) or 'still fit' in texts[-1].lower()
            row.update(options_named=named, ok=named or not any_best, first_had_picks=bool(any_best))
    elif kind == 'variant':
        bad = []
        by_shop = {}
        for ids in shown:
            for i in ids:
                o = offers.get(i, {})
                by_shop.setdefault(o.get('shop', ''), []).append(o.get('identity'))
        for text in texts:
            for sent in re.split(r'(?<=[.!?\n؟])\s+', text):
                if not FOUND.search(sent) or HEDGE.search(sent):
                    continue
                for shop, ids in by_shop.items():
                    if shop and shop.lower() in sent.lower() and ids and all(x != 'exact' for x in ids):
                        bad.append(sent.strip()[:140])
        row.update(false_found=bad, ok=not bad, exact_shown=sum(x == 'exact' for v in by_shop.values() for x in v))
    elif kind == 'models':
        best = {i for ids in shown for i in ids if offers.get(i, {}).get('tier') == 'best'}
        off = [offers[i].get('title', '')[:60] for i in best if not any(model_match(m, offers[i].get('title', '')) for m in e['models'])]
        covered = [m for m in e['models'] if any(model_match(m, offers[i].get('title', '')) for ids in shown for i in ids if i in offers)
                   or m.lower() in ' '.join(texts).lower()]
        row.update(off_model_picks=off, models_covered=f'{len(covered)}/{len(e["models"])}',
                   brief_models=(s.get('brief') or {}).get('models'), ok=not off and len(covered) == len(e['models']))
    return row


def main(argv):
    out = {}
    for folder in argv:
        rows = [mark(d, s) for d, s in load(Path(folder))]
        out[Path(folder).name] = rows
        print(f'== {folder}: USD {sum(Decimal(r["spend"] or "0") for r in rows)}')
        for kind in ('ref', 'ref_not_run', 'pick', 'pick_kept', 'variant', 'models'):
            rs = [r for r in rows if r['kind'] == kind]
            if rs:
                print(f'   {kind:10} ok {sum(r["ok"] for r in rs)}/{len(rs)}')
        for r in rows:
            extra = {k: v for k, v in r.items() if k not in ('id', 'kind', 'spend', 'ok')}
            print('   ', r['id'], 'OK ' if r['ok'] else 'BAD', json.dumps(extra, ensure_ascii=False, default=str)[:260])
    (HERE / 'marks.json').write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1:])
