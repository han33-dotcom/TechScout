"""Side check #680: TechScout against LebTech's AI mode on 10 questions, with the tools of #610/#612.

The #610 tools expect its sealed file and plan; this wrapper gives them the check's own 10 items and two arms, and
removes LebTech's name from what graders see. Nothing else about reading links or grading changes.

    python -m eval.lebtech_check check
    python -m eval.lebtech_check read     [--live]                     # our one reader opens every link
    python -m eval.lebtech_check estimate
    python -m eval.lebtech_check grade    --max-usd 1.5 --already-usd X [--live]
    python -m eval.lebtech_check tables                                # the comparison, from grades.json

Transcripts are ``lebtech/Qnn.json`` and ``scout/Qnn.json`` (#612's transcript format, item ``Snn``).
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import comparison_610 as c610  # noqa: E402
from eval import grade_compare as gc  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import grade_marks as gm  # noqa: E402
from eval.live_check_sample import mcnemar_exact, wilson  # noqa: E402

HERE = ROOT / 'acceptance' / 'scout' / 'lebtech-check'
ITEMS = HERE / 'items.json'
ARMS = ('scout', 'lebtech')
IDS = [f'S{i:02d}' for i in range(1, 11)]
EVIDENCE = HERE / 'evidence'
GRADES = HERE / 'grades'
LEBTECH_NAMES = [re.compile(p, re.I) for p in (r'leb[\s_-]?tech(?:[\s_-]?lb)?(?:\.com)?', r'لب\s?تك')]


def plan(conversation: bool = True) -> list[tuple[str, str, int]]:
    return [(arm, item, 1) for arm in ARMS for item in IDS]


def load_items(path: Path = ITEMS) -> dict[str, dict]:
    """The 10 items as #610 rows. The price-comparison sentence is added to every pass rule the graders see."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    rows, errors = doc['singles'], []
    if [r.get('id') for r in rows] != IDS:
        errors.append('ids')
    for r in rows:
        c610._common(r, r['id'], c610.SINGLE_KEYS, errors)
        if not c610._script(r['text'], r['language']) or not c610.PLACE.search(r['text']):
            errors.append(f'{r["id"]}: text, script or place')
        if not c610._money(r['max_usd']) or r['condition'] not in c610.CONDITIONS or r['kind'] not in c610.KINDS:
            errors.append(f'{r["id"]}: limits or kind')
    if errors:
        raise ValueError('; '.join(errors))
    return {r['id']: dict(r, pass_rule=f'{r["pass_rule"]} {doc["aggregator_rule"]}') for r in rows}


def load(folder: Path = HERE) -> list[dict]:
    """Both arms' transcripts; each file must be in its arm's folder."""
    out = []
    for arm in ARMS:
        sub = Path(folder) / arm
        if sub.is_dir():
            for t in _orig_load(sub):
                if t['arm'] != arm:
                    raise ValueError(f'{gl.name_of(t)} is in the {arm} folder')
                out.append(t)
    return out


_orig_load = gl.load


def install() -> None:
    """Point the #610/#612 tools at this check."""
    c610.plan = plan
    gl.load = load
    gm.load_items = load_items
    gc.gl.load = load
    gc.gm.load_items = load_items
    if not any(p.pattern == LEBTECH_NAMES[0].pattern for p in gm.NAMES):
        gm.NAMES.extend(LEBTECH_NAMES)


# ---------------------------------------------------------------- tables ---------------------------

def _rate(k: int, n: int) -> str:
    if not n:
        return '0 of 0'
    lo, hi = wilson(k, n)
    return f'{k} of {n} ({k / n:.0%}; Wilson {lo:.0%} to {hi:.0%})'


def resolve(rows: list[dict], way: str) -> dict[tuple[str, str], str]:
    """Final verdict per (arm, item): an honest "not found" on an answerable item is PASS only if no arm showed a good
    pick (#610 section 5, Amendment 2)."""
    def grade(r):
        return r['final'] if way == 'no' else r['final']['yes']
    good = {r['item'] for r in rows if r['final'] and any(grade(r)['goods'])}
    out = {}
    for r in rows:
        v = grade(r)['verdict'] if r['final'] else 'UNGRADED'
        if v == 'NOT_FOUND':
            v = 'PARTIAL' if r['item'] in good else 'PASS'
        out[(r['arm'], r['item'])] = v
    return out


def tables(rows: list[dict], items: dict[str, dict]) -> str:
    out = []
    answerable = {i for i, x in items.items() if x['expect'] == 'answerable'}
    for way, label in (('no', 'unverified picks counted as not good'), ('yes', 'unverified picks counted as good')):
        v = resolve(rows, way)
        g = {(r['arm'], r['item']): (r['final'] if way == 'no' else r['final']['yes']) if r['final'] else None
             for r in rows}
        # An item expected "nothing" becomes answerable when any arm shows a good pick for it.
        ans = answerable | {i for i in items if any(g.get((a, i)) and any(g[(a, i)]['goods']) for a in ARMS)}
        out += [f'### {label.capitalize()}', '', '| Arm | PASS | Success@1 | Success@3 |', '|---|---|---|---|']
        for arm in ARMS:
            k = sum(v.get((arm, i)) == 'PASS' for i in IDS)
            s1 = sum(bool(g.get((arm, i)) and g[(arm, i)]['goods'][:1] == [True]) for i in ans)
            s3 = sum(bool(g.get((arm, i)) and any(g[(arm, i)]['goods'][:3])) for i in ans)
            out.append(f'| {arm} | {_rate(k, len(IDS))} | {_rate(s1, len(ans))} | {_rate(s3, len(ans))} |')
        b = sum(v.get(('scout', i)) == 'PASS' and v.get(('lebtech', i)) != 'PASS' for i in IDS)
        c = sum(v.get(('lebtech', i)) == 'PASS' and v.get(('scout', i)) != 'PASS' for i in IDS)
        out += ['', f'Answerable items: {len(ans)}. Exact two-sided McNemar on PASS over the 10 pairs: Scout only {b}, '
                    f'LebTech only {c}, p = {mcnemar_exact(b, c):.3g}.', '']
    out += ['### Each question', '', '| Q | Scout (not good / good) | LebTech (not good / good) |', '|---|---|---|']
    no, yes = resolve(rows, 'no'), resolve(rows, 'yes')
    for i in IDS:
        out.append(f'| Q{i[1:]} | ' + ' | '.join(f'{no.get((a, i), "-")} / {yes.get((a, i), "-")}' for a in ARMS) + ' |')
    out += ['', '### Links and claims', '',
            '| Arm | Links shown | Opened | Not opened (reason) | Picks | Picks verified | Replies with a wrong claim | '
            'Replies with an unsupported claim | Decided by |', '|---|---|---|---|---|---|---|---|---|']
    for arm in ARMS:
        rs = [r for r in rows if r['arm'] == arm]
        links = Counter()
        for r in rs:
            links.update(r['links'])
        picks = [p for r in rs if r['final'] for p in r['final']['pick_opened']]
        wrong = sum(bool(r['final'] and r['final']['wrong']) for r in rs)
        unsup = sum(bool(r['final'] and r['final']['unsupported']) for r in rs)
        closed = ', '.join(f'{k} {n}' for k, n in sorted(links.items()) if k != 'opened') or 'none'
        how = ', '.join(f'{k} {n}' for k, n in sorted(Counter(r['decided_by'] for r in rs).items()))
        out.append(f'| {arm} | {sum(links.values())} | {links["opened"]} | {closed} | {len(picks)} | {sum(picks)} | '
                   f'{wrong} | {unsup} | {how} |')
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    install()
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('command', choices=('check', 'read', 'estimate', 'grade', 'tables'))
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--max-usd')
    ap.add_argument('--already-usd')
    args = ap.parse_args(argv)
    if args.command == 'check':
        items = load_items()
        ts = load()
        for p in gm.check_items(ts, items):
            print(f'DEPARTURE {p}')
        print(f'{len(ts)} transcripts: {dict(Counter(t["arm"] for t in ts))}; '
              f'missing {sorted(set(plan()) - {(t["arm"], t["item"], t["run"]) for t in ts})}')
        return 0
    if args.command == 'read':
        return gl.main(['read', str(HERE), '--out', str(EVIDENCE)] + (['--live'] if args.live else []))
    common = [str(HERE), '--evidence', str(EVIDENCE), '--items', str(ITEMS)]
    if args.command == 'estimate':
        return gc.main(['estimate'] + common)
    if args.command == 'grade':
        return gc.main(['grade'] + common + ['--out', str(GRADES), '--max-usd', args.max_usd,
                                             '--already-usd', args.already_usd] + (['--live'] if args.live else []))
    rows = json.loads((GRADES / 'grades.json').read_text(encoding='utf-8'))['rows']
    text = tables(rows, load_items())
    (GRADES / 'tables.md').write_text(text, encoding='utf-8', newline='\n')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
