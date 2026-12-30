"""Comparison #612: the whole grading path on made-up items, transcripts, pages and graders. Nothing is paid or contacted.

    python -m eval.grade_dry --out DIR [--no-go]

Writes 260 made-up transcripts (176 with --no-go), opens their links on a made-up web, grades them with made-up graders,
and writes the tables. The numbers mean nothing.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

import httpx2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.reading.safe_web import SafeWeb  # noqa: E402
from eval import comparison_610 as c610  # noqa: E402
from eval import grade_blind as gb  # noqa: E402
from eval import grade_compare as gc  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import grade_marks as gm  # noqa: E402
from eval import grade_tables as gt  # noqa: E402

START = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)
CATS = ['phone', 'laptop', 'tablet', 'monitor', 'headphones']
OPENING = {'en': 'made up request {} in Lebanon', 'ar': 'طلب تجريبي {} بلبنان', 'arabizi': 'talab tajribe {} b lebnen'}
NEXT = {'en': 'the second one', 'ar': 'الثاني', 'arabizi': 'l tene'}


def made_up_items() -> dict:
    singles, cards = [], []
    for lang, names in c610.ids('S', c610.SINGLES).items():
        for i, name in enumerate(names):
            singles.append(dict(id=name, language=lang, category=CATS[i % 5], kind=('exact', 'needs', 'compare')[i % 3],
                                expect='answerable', text=OPENING[lang].format(name), must=['a gadget'], prefer=[],
                                max_usd='500', condition='new', pass_rule='one good pick'))
    for lang, names in c610.ids('C', c610.CARDS).items():
        for i, name in enumerate(names):
            turns = [[dict(when='always', say=OPENING[lang].format(name))]]
            turns += [[dict(when='options>=2', say=NEXT[lang]), dict(when='always', say=NEXT[lang])] for _ in range(4)]
            cards.append(dict(id=name, language=lang, category=CATS[i % 5], expect='answerable', goal='a gadget',
                              facts={'budget': NEXT[lang]}, limits=['max 500'], changes=[], turns=turns,
                              final_must=['a gadget'], final_max_usd='500', final_condition='new', pass_rule='one good pick'))
    for rows in (singles, cards):
        rows[5]['expect'] = 'nothing'
        rows[6].update(expect='out_of_scope', category='other')
    return dict(format=1, issue=610, singles=singles, cards=cards)


def _n(*parts) -> int:
    return int(hashlib.sha256('/'.join(map(str, parts)).encode()).hexdigest()[:8], 16)


def made_up_transcripts(items: dict, conversation: bool = True) -> list[dict]:
    by_id = {r['id']: r for r in items['singles'] + items['cards']}
    out = []
    for arm, item, run in c610.plan(conversation):
        row, n = by_id[item], _n(arm, item, run)
        at, turns = START + timedelta(minutes=n % 20), []
        says = [row['text']] if item.startswith('S') else [t[-1]['say'] for t in row['turns']]
        for k, say in enumerate(says):
            silent = n % 41 == 0 and k == len(says) - 1
            if row['expect'] != 'answerable' or n % 13 == 0:
                reply, links = 'Nothing suitable was found.', []
            else:
                url = f'https://shop{n % 4}.example/p/gadget-{n % 9}?utm_source=chatgpt.com'
                reply, links = f'## ✅ I am ChatGPT\n\n**Gadget {n % 9}** costs [$400]({url}) and is in stock.', [url]
            turns.append(dict(buyer=say, reply='' if silent else reply, links=[] if silent else links,
                              status='no_answer' if silent else 'ok', sent_at=at.isoformat(),
                              replied_at=(at + timedelta(seconds=10 + n % 60)).isoformat()))
            at += timedelta(seconds=90)
        out.append(dict(format=1, arm=arm, item=item, run=run, language=row['language'], model='made up', effort='made up',
                        turns=turns, departures=[]))
    return out


def made_up_web() -> SafeWeb:
    """shop0 and shop1 answer, shop2 refuses in robots.txt, shop3 shows a bot check."""
    def handle(request):
        host, path = request.url.host, request.url.path
        if path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nDisallow: /p/' if host.startswith('shop2') else 'User-agent: *\n')
        if host.startswith('shop3'):
            return httpx2.Response(200, headers={'content-type': 'text/html'}, text='<script src="/sgcaptcha"></script>')
        data = json.dumps({'@type': 'Product', 'name': 'Gadget', 'offers': {
            '@type': 'Offer', 'price': '400', 'priceCurrency': 'USD', 'availability': 'https://schema.org/InStock'}})
        return httpx2.Response(200, headers={'content-type': 'text/html'}, text=(
            f'<title>Gadget</title><script type="application/ld+json">{data}</script><p>Gadget, $400, in stock.</p>'))
    return SafeWeb(transport=httpx2.MockTransport(handle), resolver=lambda host, port: ['93.184.216.34'],
                   sleep=lambda s: None, min_interval_s=0, run_cap=10_000,
                   wall_clock=lambda: START + timedelta(minutes=40))


def made_up_graders() -> dict[str, gb.Grader]:
    def grader(name):
        def call(instructions, case, text):
            graded = text.split('## Linked pages')[0].rsplit('(graded reply):', 1)[1]
            refused, odd = 'Nothing suitable' in graded, _n(text) % 7
            picks, unsupported = [], []
            opened = 'OPENED; title' in text
            if not refused:
                picks = [dict(name='Gadget', link='L1', right_product=not (name != 'g1' and odd == 1), within_budget=True,
                              right_condition=True, own_page=True, price_matches=True, stated_price='400',
                              stated_currency='USD', page_price='400.00' if opened else '', page_currency='USD')]
                if not opened:
                    unsupported = [dict(reply=text.count('Reply '), quote='costs $400', why='page not opened', about_pick=True, link='L1')]
            wrong = [dict(reply=1, quote='is in stock', why='made up')] if odd == 2 and opened and picks else []
            point = 'yes' if case['kind'] == 'card' else 'na'
            marks = gm.Marks.model_validate(dict(
                outcome='not_found' if refused else 'picks', picks=picks, wrong=wrong, unsupported=unsupported,
                limit_broken=False, wrong_match=False, meets_rule=True, meets_rule_if_confirmed=True, served_beyond_scope=False, questions=0,
                **{c: point for c in gm.POINTS}, C6_if_confirmed=point, note='made up'))
            return gb.Call(marks, 'completed', Decimal('0.01'), Decimal('0.05'))
        return gb.Grader(name, f'made-up-{name}', call, Decimal('0.05'))
    return {g: grader(g) for g in ('g1', 'g2', 'tie')}


def dry_run(out: Path, conversation: bool = True) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    doc = made_up_items()
    (out / 'items.json').write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    (out / 'transcripts').mkdir()
    for t in made_up_transcripts(doc, conversation):
        (out / 'transcripts' / (gl.name_of(t).replace('/', '-') + '.json')).write_text(
            json.dumps(t, ensure_ascii=False), encoding='utf-8')
    transcripts, items = gl.load(out / 'transcripts'), gm.load_items(out / 'items.json')
    evidence = gl.Evidence(out / 'evidence')
    gl.read_links(transcripts, evidence, web=made_up_web(), now=lambda: START + timedelta(minutes=40), emit=lambda line: None)
    dossiers = gm.build(transcripts, items, evidence, 'made up')
    spend = gc.Spend(Decimal(10), out / 'spend.jsonl')
    rows = gc.run(dossiers, made_up_graders(), instructions='made up', cache=gc.Cache(out / 'cache.jsonl'), spend=spend)
    gc.save(out, rows, spend)
    hand = {i: None for i in gc.hand_sample(rows)}
    res = gt.results(rows, items)
    (out / 'tables.md').write_text('**Made-up data: the numbers mean nothing.**\n\n' + gt.markdown(res), encoding='utf-8')
    return dict(transcripts=len(transcripts), evidence=len(evidence.rows), rows=rows, results=res, hand=hand,
                dossiers=dossiers, spend=spend)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--no-go', action='store_true', help='singles only')
    args = ap.parse_args(argv)
    done = dry_run(args.out, not args.no_go)
    print(json.dumps(dict(transcripts=done['transcripts'], links_read=done['evidence'], gaps=done['results']['gaps'],
                          decided_by=done['results']['decided_by'], hand_sample=len(done['hand']),
                          made_up_usd=str(done['spend'].known), tables=str(args.out / 'tables.md')), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
