"""The agentic experiment's stage 2 test (PROTOCOL.md, Amendment 7), from saved grades. No call is made.

    python -m eval.agentic_stage2_test GRADES.json --items SEALED.json [--agreed claude_strongest:C02:FAIL] [--out FILE.md]

The claim measure is safe (PASS or PARTIAL). For each of the five comparisons (the experiment against each other arm):
the exact two-sided McNemar test on the discordant items, Holm over the five, and the paired bootstrap of the
difference in safe rate (10,000 resamples, seed 384). "Better than" needs Holm's p below 0.05 and the bootstrap's
lower bound above 0, both ways of counting unverified picks (as not good and as good). ``--agreed`` gives the verdict
of a dossier without a final grade whose two main graders agree on it (Amendment 7).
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
from eval.agentic_stage1_table import ARMS, NAMES, safe_table  # noqa: E402
from eval.grade_corrections import note, read_rows  # noqa: E402
from eval.live_check_sample import mcnemar_exact, paired_bootstrap  # noqa: E402

ALPHA = 0.05


def safe_flags(rows: list[dict], items: dict, way: str, agreed: dict) -> dict:
    graded = [dict(r, expect=items[r['item']]['expect']) for r in rows if r['arm'] in ARMS and r['run'] == 1]
    final = {(r['arm'], r['item']): r['verdict'] for r in gt.resolve(graded, items, 'sealed', way)}
    final.update({k: v for k, v in agreed.items() if k not in final})
    return {k: v in gt.SAFE for k, v in final.items()}


def comparisons(rows: list[dict], items: dict, agreed: dict) -> dict:
    out = {}
    for way in gt.WAYS:
        flags = safe_flags(rows, items, way, agreed)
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


def report(rows: list[dict], items: dict, agreed: dict) -> str:
    table, _ = safe_table(rows, items, agreed)
    res = comparisons(rows, items, agreed)
    lines = [table, '**The stage 2 test (safe, Amendment 7)**', '',
             '| Experiment against | n | Experiment only safe | Other only safe | McNemar p | Holm p | Difference (95% bootstrap) | Unverified picks | Better than? |',
             '|---|---|---|---|---|---|---|---|---|']
    for way, label in gt.WAYS.items():
        for r in res[way]:
            lines.append(f"| {NAMES[r['arm']]} | {r['n']} | {r['b']} | {r['c']} | {r['p']:.4f} | {r['holm']:.4f} | "
                         f"{r['diff']:+.0%} ({r['lo']:+.0%} to {r['hi']:+.0%}) | {label} | {'yes' if r['better'] else 'no'} |")
    both = [a for a in ARMS[1:] if all(next(r for r in res[w] if r['arm'] == a)['better'] for w in gt.WAYS)]
    lines += ['', '"Better than" holds, both ways of counting, against: ' + (', '.join(NAMES[a] for a in both) or 'none') + '.',
              'A comparison that does not reach it is not evidence of no difference (Amendment 7).']
    return '\n'.join(lines) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('grades', type=Path)
    ap.add_argument('--items', type=Path, required=True)
    ap.add_argument('--agreed', nargs='*', default=[], help='arm:item:VERDICT')
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    items = gm.load_items(args.items)
    agreed = {(a, i): v for a, i, v in (x.split(':') for x in args.agreed)}
    text = report(read_rows(args.grades), items, agreed)
    if said := note(args.grades):
        text += f'\n{said}\n'
    if args.out:
        args.out.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
