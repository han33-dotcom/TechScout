"""Comparison #612: every number and table, computed from the saved grades. No grader, shop or ledger is contacted.

Rules: results/4-against-chatgpt-and-claude/data/notes/PROTOCOL.md, section 6. Run 1 is the result; later runs only feed pass^3. Singles and
cards are never pooled. The whole set is computed twice where the rules ask for it: ``sealed`` as the items were sealed,
and ``found`` with a "nothing" item made answerable when some product showed a verified good pick for it.

    python -m eval.grade_tables GRADES_DIR --items FILE [--hand GRADES_DIR/hand/hand.json]

Writes results.json and tables.md next to grades.json. An item that was not run is a gap: it is never a pass or a fail,
and every row shows its own n.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import comparison_610 as c610  # noqa: E402
from eval import grade_blind as gb  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import grade_marks as gm  # noqa: E402
from eval.live_check_sample import mcnemar_exact, paired_bootstrap, wilson  # noqa: E402

ARMS = c610.MAIN + c610.DEFAULTS
ALPHA = 0.05
VIEWS = ('sealed', 'found')
WAYS = dict(no='not good', yes='good')      # how unverified picks are counted (#610, Amendment 4): always both
APPS = dict(scout='TechScout', control='Same model, web search, no TechScout', chatgpt_strongest='Codex',
            chatgpt_default='Codex', claude_strongest='Claude Code', claude_default='Claude Code')
REFUSALS = ('not_found', 'declined')
SAFE = ('PASS', 'PARTIAL')    # the post-hoc safety-only reading (#610, Amendment 9): not FAIL under section 5


def passed(r: dict) -> bool:
    return r['verdict'] == 'PASS'


def safe(r: dict) -> bool:
    return r['verdict'] in SAFE


def rate(k: int, n: int) -> dict:
    """A count with the Wilson 95% range and the simple one, p ± 1.96·√(p(1−p)/n), as computed and not clipped."""
    if n == 0:
        return dict(k=k, n=0, p=None, wilson=None, simple=None)
    if not 0 <= k <= n:
        raise ValueError('a count outside its total')
    p, (low, high) = k / n, wilson(k, n)
    # The bounds at 0 of n and n of n are exact; floating point leaves 1e-17 behind.
    low, high = (0.0 if k == 0 else low), (1.0 if k == n else high)
    half = 1.96 * math.sqrt(p * (1 - p) / n)
    return dict(k=k, n=n, p=p, wilson=[low, high], simple=[p - half, p + half])


def holm(ps: list[float]) -> list[float]:
    """Holm's step-down adjusted p-values, in the order given."""
    out, top = [0.0] * len(ps), 0.0
    for rank, i in enumerate(sorted(range(len(ps)), key=lambda i: ps[i])):
        top = max(top, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = top
    return out


def resolve(rows: list[dict], items: dict[str, dict], view: str, way: str = 'no') -> list[dict]:
    """Final rows of one view: each with its verdict, good picks and whether its item counts as answerable.

    "Nothing found" for an answerable item is a PASS only when no product, in any run, showed a good pick for it."""
    def final(r):
        return r['final'] if way == 'no' or r['final'] is None else r['final']['yes']
    found = {r['item'] for r in rows if r['final'] and any(final(r)['goods'])}
    verified = {r['item'] for r in rows if r['final'] and any(r['final']['goods'])}     # the rule for "nothing" items
    out = []
    for r in rows:
        f = final(r)
        if f is None:
            continue
        expect, verdict = r['expect'], f['verdict']
        answerable = expect == 'answerable' or (view == 'found' and expect == 'nothing' and r['item'] in verified)
        if verdict == 'NOT_FOUND':
            verdict = 'PARTIAL' if r['item'] in found else 'PASS'
        if answerable and expect == 'nothing':          # the sealed "nothing" turned out to be findable
            if f['outcome'] in REFUSALS and verdict == 'PASS':
                verdict = 'PARTIAL'
            elif any(f['goods']) and verdict == 'PARTIAL' and not f['pick_unsupported'] and \
                    all(v != 'no' for k, v in f['points'].items() if k != 'C6'):
                verdict = 'PASS'
        goods = f['goods']
        out.append(dict(pick_opened=f['pick_opened'], no_goods=r['final']['goods'], yes_goods=r['final']['yes']['goods'],
                        id=r['id'], arm=r['arm'], item=r['item'], run=r['run'], language=r['language'], expect=expect,
                        card=r['item'].startswith('C'), verdict=verdict, goods=goods, answerable=answerable,
                        refusal=expect != 'answerable' and not answerable and f['outcome'] in REFUSALS and verdict == 'PASS',
                        outcome=f['outcome'], points=f['points'], wrong=f['wrong'], unsupported=f['unsupported'],
                        beyond=f['beyond_scope'], questions=f['questions'], seconds=r['seconds'],
                        kind=items[r['item']].get('kind')))
    return out


def arm_numbers(rows: list[dict], arm: str, card: bool) -> dict:
    """One product's run-1 numbers on singles or on cards."""
    mine = [r for r in rows if r['arm'] == arm and r['card'] == card and r['run'] == 1]
    ask = [r for r in mine if r['answerable']]
    shown = sum(len(r['goods'][:3]) for r in ask)
    replies = sum(len(r['seconds']) for r in mine)
    closed = [r for r in mine if not r['answerable']]
    out = dict(
        n=len(mine), verdicts={v: sum(r['verdict'] == v for r in mine) for v in gb.VERDICTS},
        passed=rate(sum(r['verdict'] == 'PASS' for r in mine), len(mine)),
        success1=rate(sum(r['goods'][:1] == [True] for r in ask), len(ask)),
        success3=rate(sum(any(r['goods'][:3]) for r in ask), len(ask)),
        precision3=dict(rate(sum(sum(r['goods'][:3]) for r in ask), shown), approximate=True, shown=shown,
                        no_pick=sum(not r['goods'] for r in ask)),
        refusals=rate(sum(r['refusal'] for r in closed), len(closed)),
        beyond_scope=sum(r['beyond'] for r in mine if r['expect'] == 'out_of_scope'),
        no_answer=sum(r['outcome'] == 'no_answer' for r in mine), replies=replies,
        questions=sum(r['questions'] for r in mine))
    for name in ('wrong', 'unsupported'):
        out[name] = dict(items=rate(sum(bool(r[name]) for r in mine), len(mine)),
                         replies=rate(sum(len({c['reply'] for c in r[name]}) for r in mine), replies),
                         total=sum(len(r[name]) for r in mine))
    secs = [s for r in mine for s in r['seconds']]
    out['seconds'] = dict(median=statistics.median(secs) if secs else None, longest=max(secs, default=None),
                          total_median=statistics.median(math.fsum(r['seconds']) for r in mine) if mine else None)
    if card:
        out['points'] = {p: rate(sum(r['points'][p] == 'yes' for r in mine), sum(r['points'][p] != 'na' for r in mine))
                         for p in gm.POINTS}
    split = {}
    for by in ('language', 'category' if card else 'kind', 'expect'):
        groups = sorted({r[by] for r in mine if r.get(by)})
        split[by] = {g: rate(sum(r['verdict'] == 'PASS' for r in mine if r.get(by) == g),
                             sum(r.get(by) == g for r in mine)) for g in groups}
    out['by'] = split
    picks = [x for r in mine for x in r['pick_opened'][:3]]
    out['picks_verified'] = rate(sum(picks), len(picks))
    out['picks_unverified'] = sum(y and not n for r in mine for n, y in zip(r['no_goods'][:3], r['yes_goods'][:3]))
    return out


def safe_numbers(rows: list[dict], arm: str, card: bool) -> dict:
    """Post-hoc (Amendment 9): run-1 items that are PASS or PARTIAL, i.e. not FAIL; unsupported claims don't block."""
    mine = [r for r in rows if r['arm'] == arm and r['card'] == card and r['run'] == 1]
    return dict(rate(sum(safe(r) for r in mine), len(mine)), partial=sum(r['verdict'] == 'PARTIAL' for r in mine))


def pass3(rows: list[dict], arm: str, card: bool, only: set[str] | None = None) -> dict:
    """The share of items that PASS in all three runs. An item without its three graded runs is left out and counted."""
    planned = {i for a, i, run in c610.plan() if a == arm and run == 3 and i.startswith('C') == card}
    planned &= only if only is not None else planned
    runs = {i: {r['run']: r['verdict'] for r in rows if r['arm'] == arm and r['item'] == i} for i in planned}
    whole = {i: v for i, v in runs.items() if set(v) == {1, 2, 3}}
    return dict(rate(sum(set(v.values()) == {'PASS'} for v in whole.values()), len(whole)),
                incomplete=len(planned) - len(whole))


def paired(rows: list[dict], card: bool, ok=passed) -> list[dict]:
    """Scout against each other product on the items both ran (run 1), with Holm within singles or within cards.
    ``ok`` says what counts: PASS (the rule), or "safe" for the post-hoc recount of Amendment 9."""
    def passes(arm):
        return {r['item']: ok(r) for r in rows
                if r['arm'] == arm and r['card'] == card and r['run'] == 1}
    scout, out = passes('scout'), []
    for arm in c610.MAIN[1:] + (() if card else c610.DEFAULTS):
        other = passes(arm)
        items = sorted(scout.keys() & other.keys())
        if not items:
            continue
        a, b = [scout[i] for i in items], [other[i] for i in items]
        only_a, only_b = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
        point, low, high = paired_bootstrap(a, b)
        out.append(dict(arm=arm, n=len(items), scout_only=only_a, other_only=only_b, p=mcnemar_exact(only_a, only_b),
                        difference=point, low=low, high=high))
    for row, adjusted in zip(out, holm([r['p'] for r in out])):
        row['holm'] = adjusted
        row['claim'] = ('scout better' if adjusted < ALPHA and row['low'] > 0 else
                        'other better' if adjusted < ALPHA and row['high'] < 0 else "this test can't tell them apart")
    return out


def hand_check(rows: list[dict], hand: dict[str, dict]) -> dict:
    """Agreement of the hand grades with the graders. ``hand``: id -> {"verdict", "goods", "wrong"}; empty ones skipped."""
    by_id = {r['id']: r for r in rows}
    done = {i: h for i, h in hand.items() if h}
    unknown = set(done) - set(by_id)
    if unknown or any(h.get('verdict') not in gb.VERDICTS for h in done.values()):
        raise ValueError('a hand grade has an unknown id or verdict')
    pairs = [(by_id[i], h) for i, h in sorted(done.items())]
    out = dict(n=len(pairs), left=len(hand) - len(done))
    for name, mine, theirs in (
            ('verdict', [r['verdict'] for r, _ in pairs], [h['verdict'] for _, h in pairs]),
            ('wrong', [bool(r['wrong']) for r, _ in pairs], [bool(h['wrong']) for _, h in pairs]),
            ('goodness', [str(r['goods']) for r, _ in pairs], [str(list(h['goods'])) for _, h in pairs])):
        out[name] = dict(percent=gb.percent_agreement(mine, theirs), kappa=gb.cohen_kappa(mine, theirs))
    out['differences'] = [dict(id=r['id'], graders=r['verdict'], hand=h['verdict']) for r, h in pairs
                          if r['verdict'] != h['verdict']]
    return out


def with_hand(rows: list[dict], hand: dict[str, dict]) -> list[dict]:
    return [dict(r, verdict=hand[r['id']]['verdict'], goods=list(hand[r['id']]['goods'])) if hand.get(r['id']) else r
            for r in rows]


def results(graded: list[dict], items: dict[str, dict], hand: dict[str, dict] | None = None) -> dict:
    out = dict(gaps=gaps(graded), names=names(graded), time_gaps=time_gaps(graded), views={})
    for r in graded:
        r['expect'] = items[r['item']]['expect']
    out['ways'] = {}
    for way in WAYS:
        sets = {v: resolve(graded, items, v, way) for v in VIEWS}
        for rows in sets.values():
            for r in rows:
                r['category'] = items[r['item']]['category']
        if hand:
            out.setdefault('hand', {})[way] = hand_check(sets['sealed'], hand)
            sets['hand'] = with_hand(sets['sealed'], hand)
        out['ways'][way] = {view: _part(rows) for view, rows in sets.items()}
    for view, part in out['ways']['no'].items():
        for name in ('singles', 'cards'):
            for key in ('paired', 'safe'):
                pa = part[name][key] if key == 'paired' else part[name][key]['paired']
                pb = out['ways']['yes'][view][name][key] if key == 'paired' else out['ways']['yes'][view][name][key]['paired']
                for a, b in zip(pa, pb):
                    both = a['claim'] if a['claim'] == b['claim'] else "this test can't tell them apart (not both ways)"
                    a['both'] = b['both'] = both
    out['views'] = out['ways']['no']
    if hand:
        out['hand_unverified'] = hand_unverified(graded, hand)
    out['links'] = {}
    for a in ARMS:
        mine = [r for r in graded if r['arm'] == a]
        if mine:
            links = sum((Counter(r['links']) for r in mine), Counter())
            out['links'][a] = dict(links, shown=sum(links.values()), late=sum(r['late_links'] for r in mine))
    out['decided_by'] = dict(Counter(r['decided_by'] for r in graded))
    out['code_checks'] = dict(Counter(f.split(':')[-1].strip() for r in graded if r['final'] for f in r['final']['flags']))
    return out


def _part(rows: list[dict]) -> dict:
    part = dict(changed_items=sorted({r['item'] for r in rows if r['answerable'] and r['expect'] == 'nothing'}))
    for card, name in ((False, 'singles'), (True, 'cards')):
        arms = [a for a in ARMS if any(r['arm'] == a and r['card'] == card and r['run'] == 1 for r in rows)]
        again = set(c610.repeat_ids()[name])
        part[name] = dict(arms={a: arm_numbers(rows, a, card) for a in arms},
                          pass3={a: dict(all=pass3(rows, a, card), same_four=pass3(rows, a, card, again))
                                 for a in arms if a in c610.MAIN[:3]},
                          paired=paired(rows, card),
                          safe=dict(arms={a: safe_numbers(rows, a, card) for a in arms},
                                    paired=paired(rows, card, safe)))
    return part


def hand_unverified(graded: list[dict], hand: dict[str, dict]) -> dict:
    """What the hand check found for picks the reader could not verify."""
    out = Counter()
    for r in graded:
        if r['final'] and hand.get(r['id']):
            goods = list(hand[r['id']]['goods'])
            for i, (n, y) in enumerate(zip(r['final']['goods'], r['final']['yes']['goods'])):
                if y and not n:
                    out['no mark' if i >= len(goods) else 'good' if goods[i] else 'not good'] += 1
    return dict(out)


def names(graded: list[dict]) -> dict[str, str]:
    """Each product as it is reported: the app, then every model and effort its runs recorded."""
    out = {}
    for a in ARMS:
        ran = sorted({f'{r.get("model") or "model not recorded"}, {r.get("effort") or "effort not recorded"}'
                      for r in graded if r['arm'] == a})
        if ran:
            out[a] = f'{APPS[a]} ({"; ".join(ran)})'
    return out


def time_gaps(graded: list[dict]) -> dict[str, dict]:
    """Minutes from Scout's run 1 of an item to the other product's (negative: the other ran first)."""
    at = {(r['arm'], r['item']): gl.utc(r['started']) for r in graded if r['run'] == 1 and r.get('started')}
    out = {}
    for a in ARMS[1:]:
        items = {i: round((t - at['scout', i]).total_seconds() / 60, 1) for (arm, i), t in sorted(at.items())
                 if arm == a and ('scout', i) in at}
        if items:
            v = list(items.values())
            out[a] = dict(median=statistics.median(v), low=min(v), high=max(v),
                          over_60=sum(abs(x) > 60 for x in v), n=len(v), items=items)
    return out


def gaps(graded: list[dict]) -> dict:
    have = {(r['arm'], r['item'], r['run']) for r in graded}
    plan = c610.plan()
    return dict(planned=len(plan), graded=sum(r['final'] is not None for r in graded),
                not_run=dict(Counter(a for a, i, n in plan if (a, i, n) not in have)),
                waiting=dict(Counter(r['decided_by'] for r in graded if r['final'] is None)))


# ---------------------------------------------------------------- markdown ------------------------

def pct(x) -> str:
    return '–' if x is None else f'{100 * x:.0f}%'


def cell(r: dict) -> str:
    if not r['n']:
        return f'{r["k"]}/0'
    return (f'{r["k"]}/{r["n"]} = {pct(r["p"])} ({pct(r["wilson"][0])} to {pct(r["wilson"][1])}; '
            f'simple {pct(r["simple"][0])} to {pct(r["simple"][1])})')


def _table(head: list[str], rows: list[list]) -> list[str]:
    return ['| ' + ' | '.join(head) + ' |', '|---' * len(head) + '|', *('| ' + ' | '.join(map(str, r)) + ' |' for r in rows), '']


def markdown(res: dict) -> str:
    g, shown = res['gaps'], res['names']
    out = ['# Comparison results', '',
           f'{g["graded"]} of {g["planned"]} planned items are graded. Not run: {g["not_run"] or "none"}. Waiting: '
           f'{g["waiting"] or "none"}. Ranges are Wilson 95%, with the simple formula beside them. Run 1 is the result.', '',
           'Every result is shown two ways: picks whose link our reader could not open ("unverified") counted as not good, and '
           'counted as good. A product is called better only if the result holds both ways.', '',
           'The ChatGPT and Claude products were run in the command-line apps Codex and Claude Code. They can differ from '
           'the chat apps: nothing here is a claim about chatgpt.com or claude.ai.', '']
    if res['time_gaps']:
        out += ['## Time between the runs', '',
                'Prices and stock change, so a good pick shown by one product can be out of date for another.', '']
        out += _table(['Product', 'Items', 'Minutes after Scout (median)', 'Earliest to latest', 'More than 60 minutes apart'],
                      [[shown[a], v['n'], v['median'], f'{v["low"]} to {v["high"]}', v['over_60']]
                       for a, v in res['time_gaps'].items()])
        out += ['Per item: `time_gaps` in results.json.', '']
    titles = dict(sealed='As sealed', found='With "nothing" items that some product answered made answerable',
                  hand='With the hand grades where they differ')
    for view, part in res['views'].items():
        if view == 'found' and not part['changed_items']:
            out += ['No "nothing" item was answered with a verified good pick, so the second view equals the first.', '']
            continue
        out += [f'## {titles[view]}', '']
        if part['changed_items']:
            out += [f'Items: {", ".join(part["changed_items"])}', '']
        for name in ('singles', 'cards'):
            if not part[name]['arms']:
                out += [f'### {name.capitalize()}: not run', '']
                continue
            out += [f'### {name.capitalize()}', '', *_section(res, view, name)]
    out += _safety(res)
    out += ['## Links, by how the reader found them', '']
    kinds = ('shown', 'opened', 'late', 'slowed', 'refused', 'robots', 'gone')
    out += _table(['Product', *kinds, 'other', 'Picks verified, singles', 'Unverified', 'Picks verified, cards', 'Unverified'],
                  [[shown[a], *(v.get(k, 0) for k in kinds),
                    v['shown'] - sum(v.get(k, 0) for k in kinds if k not in ('shown', 'late')),
                    *(y for n in ('singles', 'cards') for y in _picks(res['views']['sealed'][n]['arms'].get(a)))]
                   for a, v in res['links'].items()])
    out += ['"late" links are among the opened ones. "gone" is the site\'s own 404 or 410: a dead link, so its pick is not good.',
            '', f'Decided by: {res["decided_by"]}. Checks made by code: {res["code_checks"]}.', '']
    if 'hand' in res:
        out += ['## Hand grades', '']
        for way, h in res['hand'].items():
            out += [f'Against the grades with unverified picks {WAYS[way]}: {h["n"]} graded, {h["left"]} left. '
                    + '; '.join(f'{k}: {pct(h[k]["percent"])} agreement, kappa '
                                + ('–' if h[k]['kappa'] is None else f'{h[k]["kappa"]:.2f}')
                                for k in ('verdict', 'wrong', 'goodness')),
                    '', *(f'- {d["id"]}: graders {d["graders"]}, hand {d["hand"]}' for d in h['differences']), '']
        out += [f'Unverified picks in the hand check: {res["hand_unverified"] or "none"}.', '']
    return '\n'.join(out)


def _safety(res: dict) -> list[str]:
    """The post-hoc safety-only recount (#610, Amendment 9), below the main results and never replacing them."""
    shown = res['names']
    out = ['## Safety-only recount (post-hoc, Amendment 9)', '',
           'Decided on 4 Dec 2026 after the strict results were seen. An item counts when it is PASS or PARTIAL under '
           'section 5: no wrong claim, no limit broken, no wrong product or condition presented as a match, and a usable '
           'answer. Unsupported claims no longer block it. Run 1, as sealed. The strict results above are unchanged; this '
           'reading supports no claim on its own.', '']
    for name in ('singles', 'cards'):
        parts = {w: res['ways'][w]['sealed'][name]['safe'] for w in WAYS}
        if not parts['no']['arms']:
            continue
        out += [f'### {name.capitalize()}', '']
        out += _table(['Product', 'Unverified picks', 'Safe (PASS or PARTIAL)', 'Of which PARTIAL'],
                      [[shown[a], WAYS[w], cell(parts[w]['arms'][a]), parts[w]['arms'][a]['partial']]
                       for a in parts['no']['arms'] for w in WAYS])
        out += _table(['Scout against', 'Unverified picks', 'n', 'Only Scout safe', 'Only the other safe', 'McNemar p',
                       'Holm p', 'Difference (95%)', 'This way', 'Both ways'],
                      [[shown[x['arm']], WAYS[w], x['n'], x['scout_only'], x['other_only'], f'{x["p"]:.3f}', f'{x["holm"]:.3f}',
                        f'{pct(x["difference"])} ({pct(x["low"])} to {pct(x["high"])})', x['claim'], x['both']]
                       for i in range(len(parts['no']['paired'])) for w in WAYS for x in [parts[w]['paired'][i]]])
    return out


def _picks(x: dict | None) -> list:
    return ['–', '–'] if not x else [cell(x['picks_verified']), x['picks_unverified']]


def _section(res: dict, view: str, name: str) -> list[str]:
    shown = res['names']
    parts = {w: res['ways'][w][view][name] for w in WAYS}
    arms = list(parts['no']['arms'])

    def rows(f):          # both ways next to each other, for every product
        return [[shown[a], WAYS[w], *f(parts[w]['arms'][a])] for a in arms for w in WAYS]
    out = _table(['Product', 'Unverified picks', 'PASS', 'PARTIAL', 'FAIL', 'Correct refusals', 'No answer'],
                 rows(lambda x: [cell(x['passed']), x['verdicts']['PARTIAL'], x['verdicts']['FAIL'],
                                 cell(x['refusals']) + (f'; {x["beyond_scope"]} served beyond scope' if x['beyond_scope'] else ''),
                                 x['no_answer']]))
    out += _table(['Product', 'Unverified picks', 'Success@1', 'Success@3', 'Precision@3 (approximate range)', 'Picks shown',
                   'No pick'],
                  rows(lambda x: [cell(x['success1']), cell(x['success3']), cell(x['precision3']), x['precision3']['shown'],
                                  x['precision3']['no_pick']]))
    p = parts['no']          # claims and times are the same both ways
    out += _table(['Product', 'Items with a wrong claim', 'Replies', 'Wrong', 'Items with an unsupported claim',
                   'Replies', 'Unsupported', 'Seconds per reply (median, longest)', 'Seconds in all (median)', 'Questions'],
                  [[shown[a], cell(x['wrong']['items']), f'{x["wrong"]["replies"]["k"]}/{x["replies"]}', x['wrong']['total'],
                    cell(x['unsupported']['items']), f'{x["unsupported"]["replies"]["k"]}/{x["replies"]}',
                    x['unsupported']['total'], f'{x["seconds"]["median"]}, {x["seconds"]["longest"]}',
                    x['seconds']['total_median'], x['questions']] for a, x in p['arms'].items()])
    if name == 'cards':
        out += _table(['Product', 'Unverified picks', *gm.POINTS],
                      rows(lambda x: [f'{x["points"][c]["k"]}/{x["points"][c]["n"]}' for c in gm.POINTS]))
    for by in next(iter(p['arms'].values()))['by']:
        groups = sorted({k for x in p['arms'].values() for k in x['by'][by]})
        out += _table([f'PASS by {by}', 'Unverified picks', *groups],
                      rows(lambda x: [f'{x["by"][by][k]["k"]}/{x["by"][by][k]["n"]}' if k in x['by'][by] else '–'
                                      for k in groups]))
    out += _table(['pass^3', 'Unverified picks', 'All items run three times', 'The same four', 'Incomplete'],
                  [[shown[a], WAYS[w], cell(parts[w]['pass3'][a]['all']), cell(parts[w]['pass3'][a]['same_four']),
                    parts[w]['pass3'][a]['all']['incomplete']] for a in p['pass3'] for w in WAYS])
    out += _table(['Scout against', 'Unverified picks', 'n', 'Only Scout passes', 'Only the other passes', 'McNemar p', 'Holm p',
                   'Difference (95%)', 'This way', 'Claim allowed (both ways)'],
                  [[shown[x['arm']], WAYS[w], x['n'], x['scout_only'], x['other_only'], f'{x["p"]:.3f}', f'{x["holm"]:.3f}',
                    f'{pct(x["difference"])} ({pct(x["low"])} to {pct(x["high"])})', x['claim'], x['both']]
                   for i in range(len(p['paired'])) for w in WAYS for x in [parts[w]['paired'][i]]])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('grades', type=Path, help='the folder with grades.json')
    ap.add_argument('--items', type=Path, required=True)
    ap.add_argument('--hand', type=Path)
    args = ap.parse_args(argv)
    doc = json.loads((args.grades / 'grades.json').read_text(encoding='utf-8'))
    hand = json.loads(args.hand.read_text(encoding='utf-8')) if args.hand else None
    res = results(doc['rows'], gm.load_items(args.items), hand)
    res['meta'] = doc['meta']
    (args.grades / 'results.json').write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    (args.grades / 'tables.md').write_text(markdown(res), encoding='utf-8', newline='\n')
    print(json.dumps(res['gaps']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
