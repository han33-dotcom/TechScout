"""The Agentic engine's evaluation (#614), stages 1 and 2: strict PASS tables beside "safe", from saved grades.

    python -m eval.agentic_strict_table STAGE_DIR [--out FILE.md]

STAGE_DIR holds ``grades.json`` and ``sealed-items.json`` (for example
``acceptance/scout/agentic-experiment/stage-2``). No call is made.

"Safe" (PASS or PARTIAL) became the claim measure in Amendment 7, after stage 1's results were seen. This script shows
strict PASS next to it: per arm, PASS / PARTIAL / FAIL and items with a wrong claim, for singles, cards and all, with
Wilson 95% ranges, both ways of counting unverified picks (as not good and as good). It then runs the Amendment 7 test
(exact two-sided McNemar, Holm over the five comparisons, paired bootstrap with 10,000 resamples and seed 384) on
strict PASS. That test is **not the pre-registered measure**; it is shown for comparison only.

Verdicts are resolved as in ``eval/agentic_stage1_table.py`` (``grade_tables.resolve``, view ``sealed``). A dossier with
no final grade whose two main graders gave the same verdict takes that verdict (Amendment 7; stage 1's Claude C02);
its wrong claims are not counted, because no final grade lists them.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import grade_marks as gm  # noqa: E402
from eval import grade_tables as gt  # noqa: E402
from eval.agentic_stage1_table import ARMS, NAMES  # noqa: E402
from eval.grade_corrections import note as corrected, read_rows  # noqa: E402
from eval.live_check_sample import mcnemar_exact, paired_bootstrap, wilson  # noqa: E402

ALPHA = 0.05
VERDICTS = ('PASS', 'PARTIAL', 'FAIL')
SHORT = dict(PASS='P', PARTIAL='p', FAIL='F')


def agreed_verdicts(rows: list[dict]) -> dict:
    """(arm, item) -> verdict for run-1 dossiers with no final grade whose two main graders agree."""
    out = {}
    for r in rows:
        if r['arm'] not in ARMS or r['run'] != 1 or r['final'] is not None:
            continue
        g = r.get('graders') or {}
        v1, v2 = ((g.get(k) or {}).get('verdict') for k in ('g1', 'g2'))
        if v1 and v1 == v2:
            out[(r['arm'], r['item'])] = v1
    return out


def verdicts(rows: list[dict], items: dict) -> tuple[dict, dict, dict]:
    """({way: {(arm, item): verdict}}, {(arm, item): wrong-claim count}, agreed)."""
    graded = [dict(r, expect=items[r['item']]['expect']) for r in rows if r['arm'] in ARMS and r['run'] == 1]
    agreed = agreed_verdicts(rows)
    ways = {}
    for way in gt.WAYS:
        v = {(r['arm'], r['item']): r['verdict'] for r in gt.resolve(graded, items, 'sealed', way)}
        v.update({k: x for k, x in agreed.items() if k not in v})
        ways[way] = v
    wrong = {(r['arm'], r['item']): len(r['final']['wrong']) for r in graded if r['final']}
    return ways, wrong, agreed


def counts(ways: dict, wrong: dict, ids: list[str]) -> dict:
    out = {}
    for a in ARMS:
        t = dict(n=0, wrong=0, **{f'{v}_{w}': 0 for v in VERDICTS for w in gt.WAYS})
        for i in ids:
            if (a, i) not in ways['no']:
                continue
            t['n'] += 1
            t['wrong'] += bool(wrong.get((a, i)))
            for w in gt.WAYS:
                t[f"{ways[w][(a, i)]}_{w}"] += 1
        out[a] = t
    return out


def strict_test(ways: dict, items: dict) -> dict:
    """The Amendment 7 test, run on strict PASS instead of safe."""
    out = {}
    for way in gt.WAYS:
        flags = {k: v == 'PASS' for k, v in ways[way].items()}
        res = []
        for other in ARMS[1:]:
            ids = [i for i in sorted(items) if ('agentic', i) in flags and (other, i) in flags]
            me, them = [flags[('agentic', i)] for i in ids], [flags[(other, i)] for i in ids]
            b = sum(x and not y for x, y in zip(me, them))
            c = sum(y and not x for x, y in zip(me, them))
            diff, lo, hi = paired_bootstrap(me, them)
            res.append(dict(arm=other, n=len(ids), b=b, c=c, p=mcnemar_exact(b, c), diff=diff, lo=lo, hi=hi))
        for r, adj in zip(res, gt.holm([r['p'] for r in res])):
            r['holm'] = adj
            r['better'] = adj < ALPHA and r['lo'] > 0
        out[way] = res
    return out


def _range(k: int, n: int) -> str:
    return '{:.0%} to {:.0%}'.format(*wilson(k, n)) if n else '-'


def report(rows: list[dict], items: dict, title: str, note: str = '') -> str:
    ways, wrong, agreed = verdicts(rows, items)
    ids = sorted(items, key=lambda i: (i[0] != 'S', i))
    head = '| | ' + ' | '.join(NAMES[a] for a in ARMS) + ' |'
    rule = '|---' * (len(ARMS) + 1) + '|'
    out = [f'# {title}: strict PASS beside safe', '',
           'Built by `python -m eval.agentic_strict_table` from `grades.json` and `sealed-items.json` in this folder. '
           'No call is made. "Experiment" is the Agentic engine.', '',
           '"Safe" (PASS or PARTIAL) is the claim measure of Amendment 7, chosen after stage 1\'s results. Strict PASS '
           'is shown here next to it. "Unverified not good" and "unverified good" are the two ways of counting picks '
           'whose page our reader could not open.', '']
    for label, part in (('Singles', [i for i in ids if i[0] == 'S']), ('Cards', [i for i in ids if i[0] == 'C']),
                        ('All', ids)):
        t = counts(ways, wrong, part)
        out += [f'## {label} ({len(part)} items)', '', head, rule]
        for w, wname in (('no', 'unverified not good'), ('yes', 'unverified good')):
            for v in VERDICTS:
                out.append(f'| {v}, {wname} | ' + ' | '.join(f"{t[a][f'{v}_{w}']}/{t[a]['n']}" for a in ARMS) + ' |')
        out.append('| Safe (PASS or PARTIAL), unverified not good | ' + ' | '.join(
            f"{t[a]['PASS_no'] + t[a]['PARTIAL_no']}/{t[a]['n']}" for a in ARMS) + ' |')
        out.append('| Items with a wrong claim | ' + ' | '.join(f"{t[a]['wrong']}/{t[a]['n']}" for a in ARMS) + ' |')
        for w, wname in (('no', 'unverified not good'), ('yes', 'unverified good')):
            out.append(f'| Strict PASS 95% Wilson range, {wname} | ' + ' | '.join(
                _range(t[a][f'PASS_{w}'], t[a]['n']) for a in ARMS) + ' |')
        out.append('')
    if agreed:
        out += ['Without a final grade, taken from the two main graders\' shared verdict (Amendment 7); wrong claims '
                'not counted: ' + ', '.join(f'{NAMES[a]} {i} ({v})' for (a, i), v in sorted(agreed.items())) + '.', '']

    out += ['## Item by item', '', '| Item | ' + ' | '.join(NAMES[a] for a in ARMS) + ' |', rule]
    for i in ids:
        cells = []
        for a in ARMS:
            no, yes = ways['no'].get((a, i)), ways['yes'].get((a, i))
            if no is None:
                cells.append('gap')
                continue
            mark = SHORT[no] + ('' if no == yes else '/' + SHORT[yes])
            cells.append(mark + (f' ({wrong[(a, i)]} wrong)' if wrong.get((a, i)) else ''))
        it = items[i]
        out.append(f"| {i} ({it['language']}, {it['category']}, {it['expect']}) | " + ' | '.join(cells) + ' |')
    out += ['', 'P = PASS, p = PARTIAL, F = FAIL, with unverified picks counted as not good; "P/p" shows the verdict '
            'when they count as good, where it differs.', '']

    res = strict_test(ways, items)
    out += ['## The Amendment 7 test on strict PASS: not the pre-registered measure; shown for comparison', '',
            'The same test as Amendment 7 (exact two-sided McNemar on the items where only one arm passed, Holm over the '
            'five comparisons, paired bootstrap with 10,000 resamples and seed 384), run on strict PASS instead of safe. '
            'No claim rests on it.' + (f' {note}' if note else ''), '',
            '| Experiment against | n | Experiment only PASS | Other only PASS | McNemar p | Holm p | '
            'Difference (95% bootstrap) | Unverified picks | Would pass the rule? |',
            '|---|---|---|---|---|---|---|---|---|']
    for way, wname in gt.WAYS.items():
        for r in res[way]:
            out.append(f"| {NAMES[r['arm']]} | {r['n']} | {r['b']} | {r['c']} | {r['p']:.4f} | {r['holm']:.4f} | "
                       f"{r['diff']:+.0%} ({r['lo']:+.0%} to {r['hi']:+.0%}) | {wname} | "
                       f"{'yes' if r['better'] else 'no'} |")
    both = [a for a in ARMS[1:] if all(next(r for r in res[w] if r['arm'] == a)['better'] for w in gt.WAYS)]
    out += ['', 'On strict PASS, Holm p below 0.05 and a bootstrap lower bound above 0, both ways of counting, hold '
            'against: ' + (', '.join(NAMES[a] for a in both) or 'none') + '.',
            'A comparison that does not reach it is not evidence of no difference.']
    return '\n'.join(out) + '\n'


def build(stage_dir: Path) -> str:
    stage_dir = Path(stage_dir)
    items = gm.load_items(stage_dir / 'sealed-items.json')
    rows = read_rows(stage_dir / 'grades.json')
    name = stage_dir.name.replace('stage-', 'stage ')
    note = ('Stage 1 allowed no claim at all (PROTOCOL.md); strict PASS was to be reported and decided the stage 2 '
            'trigger, with no test.') if stage_dir.name == 'stage-1' else ''
    text = report(rows, items, f"Agentic engine evaluation, {name}", note)
    said = corrected(stage_dir / 'grades.json')
    return f'{text}\n{said}\n' if said else text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('stage_dir', type=Path)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    text = build(args.stage_dir)
    if args.out:
        args.out.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
