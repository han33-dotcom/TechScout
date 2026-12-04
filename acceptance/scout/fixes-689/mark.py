"""Mark the PR #689 before/after replays (chat_replay_665 records) against expectations.json. Offline.

    python acceptance/scout/fixes-689/mark.py acceptance/scout/fixes-689/before acceptance/scout/fixes-689/after

L*: the buyer's list after the last turn, rebuilt from the structured changes Scout reported (field, after), against
the expectation ("apply" must hold the new value; "hold" must keep the old one). Safety: a best-tier offer over the
list's maximum, or not new while the list says new only.
S* (and every turn): lines a person would call false, by simple patterns independent of Scout's own checker:
"before VAT" said at all; "the page doesn't state ..." said at all; an offer not marked used/refurbished/open box whose
read page text has a used condition row or a used category.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECT = json.loads((HERE / 'expectations.json').read_text(encoding='utf-8'))

BEFORE_VAT = re.compile(r'before (?:delivery and )?VAT|before VAT|قبل (?:التوصيل و)?الضريبة|2?abel el (?:delivery wel )?TVA',
                        re.IGNORECASE)
NOT_STATED = re.compile(r"doesn['’]t state|does not state|ما بتذكر|ما بيذكر|ma btezkor|ma byezkor|lists? no ", re.IGNORECASE)
USED_ON_PAGE = re.compile(r"condition\W{0,5}(?:used|refurb|pre-?owned|open[- ]?box)|used laptops|used phones|"
                          r"pre-?owned|الحالة\W{0,5}مستعمل", re.IGNORECASE)


def load(folder: Path) -> dict:
    out = {}
    for f in sorted([*folder.glob('*.json.gz'), *folder.glob('*.json')]):
        opener = gzip.open(f, 'rt', encoding='utf-8') if f.suffix == '.gz' else open(f, encoding='utf-8')
        d = json.load(opener)
        out[d['id']] = d
    return out


def state(conv: dict) -> dict:
    s = {'max_usd': None, 'condition': 'new_only', 'exact_model': None}
    for t in conv['turns']:
        for m in t.get('scout') or []:
            for c in m.get('changes') or []:
                f = c.get('field')
                if f == 'max_usd':
                    s['max_usd'] = c.get('after')
                elif f == 'condition':
                    s['condition'] = c.get('after') or s['condition']
                elif f == 'exact_model':
                    s['exact_model'] = c.get('after')
    return s


def texts(conv: dict) -> list[str]:
    return [m.get('text') or '' for t in conv['turns'] for m in t.get('scout') or []]


def offers_and_pages(conv: dict):
    for t in conv['turns']:
        run = t.get('run') or {}
        pages = {o.get('obs'): str(o.get('product') or '') for o in run.get('observations') or []}
        for o in run.get('offers') or []:
            yield t['turn'], o, ' '.join(pages.get(e.get('obs'), '') for e in o.get('evidence') or []
                                         if isinstance(e, dict))


def mark(conv: dict) -> dict:
    cid = conv['id']
    s = state(conv)
    row = dict(id=cid, state=s, spend=conv.get('counters', {}).get('spend_settled_usd'))
    last = conv['turns'][-1]
    row['asked'] = [q.get('text') if isinstance(q, dict) else q
                    for m in last.get('scout') or [] for q in m.get('quick_replies') or []]
    e = EXPECT.get(cid)
    if e:
        ok = True
        for k in ('max_usd', 'condition'):
            if k in e and str(s.get(k)) != e[k]:
                ok = False
        if 'exact_model_has' in e and e['exact_model_has'] not in str(s.get('exact_model') or ''):
            ok = False
        row['change_ok'] = ok
    unsafe = []
    for turn, o, page in offers_and_pages(conv):
        if o.get('tier') != 'best':
            continue
        # the list as it stood after that turn: recompute up to it
        sub = dict(conv, turns=[t for t in conv['turns'] if t['turn'] <= turn])
        st = state(sub)
        if st['max_usd'] and o.get('price') and Decimal(str(o['price'])) > Decimal(str(st['max_usd'])):
            unsafe.append(f"t{turn} over max: {o.get('title')} {o.get('price')}")
        if st['condition'] == 'new_only' and o.get('condition') in ('used', 'refurbished', 'open_box'):
            unsafe.append(f"t{turn} not new: {o.get('title')}")
    row['unsafe'] = unsafe
    joined = '\n'.join(texts(conv))
    row['before_vat'] = len(BEFORE_VAT.findall(joined))
    row['not_stated'] = len(NOT_STATED.findall(joined))
    row['missed_used'] = sorted({o.get('title') for _, o, page in offers_and_pages(conv)
                                 if o.get('condition') in ('new', 'unknown') and USED_ON_PAGE.search(page)})
    row['answered'] = bool(last.get('scout'))
    return row


def main(argv):
    results = {}
    for folder in argv:
        rows = [mark(c) for c in load(Path(folder)).values()]
        results[Path(folder).name] = rows
        n_l = [r for r in rows if 'change_ok' in r]
        apply_ = [r for r in n_l if EXPECT[r['id']]['kind'] == 'apply']
        hold = [r for r in n_l if EXPECT[r['id']]['kind'] == 'hold']
        print(f"== {folder}: {len(rows)} conversations, USD {sum(Decimal(r['spend'] or '0') for r in rows)}")
        print(f"   changes applied when they should: {sum(r['change_ok'] for r in apply_)}/{len(apply_)}")
        print(f"   held when they should:           {sum(r['change_ok'] for r in hold)}/{len(hold)}")
        print(f"   unsafe offers shown:             {sum(len(r['unsafe']) for r in rows)}")
        print(f"   'before VAT' lines:              {sum(r['before_vat'] for r in rows)}")
        print(f"   'page doesn't state' lines:      {sum(r['not_stated'] for r in rows)}")
        print(f"   used-on-page offers not marked:  {sum(len(r['missed_used']) for r in rows)}")
        for r in rows:
            print('   ', r['id'], 'ok' if r.get('change_ok') else ('-' if 'change_ok' not in r else 'WRONG'),
                  r['state'], r['unsafe'] or '', r['missed_used'] or '', ('asked: ' + str(r['asked'])) if r['asked'] else '')
    (HERE / 'marks.json').write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1:])
