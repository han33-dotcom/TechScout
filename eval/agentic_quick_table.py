"""The quick direction check (PROTOCOL.md, Amendment 3): one table, item by item, from saved grades. No call is made.

    python -m eval.agentic_quick_table --new GRADES.json --old results/4-against-chatgpt-and-claude/data/grades/grades.json \
        --items SEALED.json [--out FILE.md]

New arms (this check) and old arms (#614, run 1) are resolved together, so a "nothing found" counts as PASS only
when no arm, old or new, showed a verified good pick for the item. Strict verdicts are shown both ways of counting
unverified picks (not good / good); "safe" is PASS or PARTIAL (#610, Amendment 9).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import grade_marks as gm  # noqa: E402
from eval import grade_tables as gt  # noqa: E402

ITEMS = ('S07', 'S08', 'S15', 'S19', 'C06', 'C09', 'C10', 'C14')
NEW = ('agentic', 'scout_b1801f2', 'scout_restructure')
OLD = ('scout', 'control', 'chatgpt_strongest', 'claude_strongest')
NAMES = dict(agentic='Experiment (agentic)', scout_b1801f2='Scout b1801f2 (#689)',
             scout_restructure='Scout restructure 1a898c0', scout='Scout 437c4ba (#614)', control='Control (#614)',
             chatgpt_strongest='ChatGPT strongest (#614)', claude_strongest='Claude strongest (#614)')
SHORT = dict(PASS='P', PARTIAL='p', FAIL='F')


def rows_of(path: Path, arms) -> list[dict]:
    rows = json.loads(path.read_text(encoding='utf-8'))['rows']
    return [r for r in rows if r['arm'] in arms and r['item'] in ITEMS and r['run'] == 1]


def table(new: list[dict], old: list[dict], items: dict) -> tuple[str, dict]:
    graded = [dict(r) for r in new + old]
    for r in graded:
        r['expect'] = items[r['item']]['expect']
    ways = {w: {(r['arm'], r['item']): r for r in gt.resolve(graded, items, 'sealed', w)} for w in gt.WAYS}
    wrong = {(r['arm'], r['item']): len(r['final']['wrong']) for r in graded if r['final']}
    arms = [a for a in NEW + OLD if any(r['arm'] == a for r in graded)]
    head = ['Item', *[NAMES[a] for a in arms]]
    out = ['| ' + ' | '.join(head) + ' |', '|---' * len(head) + '|']
    totals = {a: dict(strict_no=0, strict_yes=0, safe=0, wrong=0, n=0) for a in arms}
    for i in ITEMS:
        cells = []
        for a in arms:
            no, yes = ways['no'].get((a, i)), ways['yes'].get((a, i))
            if no is None:
                cells.append('gap')
                continue
            t = totals[a]
            t['n'] += 1
            t['strict_no'] += no['verdict'] == 'PASS'
            t['strict_yes'] += yes['verdict'] == 'PASS'
            t['safe'] += no['verdict'] in gt.SAFE
            t['wrong'] += bool(wrong.get((a, i)))
            mark = SHORT[no['verdict']] + ('' if no['verdict'] == yes['verdict'] else '/' + SHORT[yes['verdict']])
            cells.append(mark + (f" ({wrong[(a, i)]} wrong)" if wrong.get((a, i)) else ''))
        out.append(f'| {i} ({items[i]["language"]}, {items[i]["expect"]}) | ' + ' | '.join(cells) + ' |')
    for key, label in (('strict_no', 'PASS, unverified not good'), ('strict_yes', 'PASS, unverified good'),
                       ('safe', 'Safe (PASS or PARTIAL)'), ('wrong', 'Items with a wrong claim')):
        out.append(f'| **{label}** | ' + ' | '.join(f"{totals[a][key]}/{totals[a]['n']}" for a in arms) + ' |')
    legend = ('P = PASS, p = PARTIAL, F = FAIL, with unverified picks counted as not good; "P/p" shows a different '
              'verdict when they count as good. "gap": no final grade.')
    return '\n'.join(out) + '\n\n' + legend + '\n', totals


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--new', type=Path, required=True)
    ap.add_argument('--old', type=Path, required=True)
    ap.add_argument('--items', type=Path, required=True)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    items = gm.load_items(args.items)
    text, totals = table(rows_of(args.new, NEW), rows_of(args.old, OLD), items)
    if args.out:
        args.out.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
