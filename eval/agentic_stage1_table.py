"""The agentic experiment's stage 1 (PROTOCOL.md, Amendment 6): tables from saved grades. No call is made.

    python -m eval.agentic_stage1_table GRADES.json --items SEALED.json [--out FILE.md]

Item by item, then totals for singles and cards separately and together. Strict verdicts both ways of counting
unverified picks (not good / good); "safe" is PASS or PARTIAL (#610, Amendment 9). A "nothing found" item counts as
PASS only when no arm showed a verified good pick for it (resolved over all six arms together). Ends with the stage 2
trigger, as decided before the runs: the experiment's strict PASS (unverified not good) beats every other arm's by at
least 3 items, with no more wrong-claim items than any of them.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import grade_marks as gm  # noqa: E402
from eval import grade_tables as gt  # noqa: E402
from eval.live_check_sample import wilson  # noqa: E402

ARMS = ('agentic', 'claude_strongest', 'codex_sol', 'codex_terra', 'codex_luna', 'lebtech')
NAMES = dict(agentic='Experiment', claude_strongest='Claude Fable 5.2 high', codex_sol='GPT-6.2 Sol high',
             codex_terra='GPT-6.1 Terra high', codex_luna='GPT-6 Luna high', lebtech='LebTech Volt')
SHORT = dict(PASS='P', PARTIAL='p', FAIL='F')
KEYS = (('strict_no', 'PASS, unverified not good'), ('strict_yes', 'PASS, unverified good'),
        ('safe', 'Safe (PASS or PARTIAL)'), ('wrong', 'Items with a wrong claim'))


def resolved(rows: list[dict], items: dict) -> tuple[dict, dict]:
    graded = [dict(r, expect=items[r['item']]['expect']) for r in rows if r['arm'] in ARMS and r['run'] == 1]
    ways = {w: {(r['arm'], r['item']): r for r in gt.resolve(graded, items, 'sealed', w)} for w in gt.WAYS}
    wrong = {(r['arm'], r['item']): len(r['final']['wrong']) for r in graded if r['final']}
    return ways, wrong


def totals(ways, wrong, ids) -> dict:
    out = {a: dict(strict_no=0, strict_yes=0, safe=0, wrong=0, n=0) for a in ARMS}
    for a in ARMS:
        for i in ids:
            no, yes = ways['no'].get((a, i)), ways['yes'].get((a, i))
            if no is None:
                continue
            t = out[a]
            t['n'] += 1
            t['strict_no'] += no['verdict'] == 'PASS'
            t['strict_yes'] += yes['verdict'] == 'PASS'
            t['safe'] += no['verdict'] in gt.SAFE
            t['wrong'] += bool(wrong.get((a, i)))
    return out


def trigger(t: dict) -> tuple[bool, str]:
    me, others = t['agentic'], [a for a in ARMS if a != 'agentic']
    margin = min(me['strict_no'] - t[a]['strict_no'] for a in others)
    fewer = all(me['wrong'] <= t[a]['wrong'] for a in others)
    met = margin >= 3 and fewer
    return met, (f"strict PASS margin over the best other arm: {margin:+d} (needs +3); wrong-claim items "
                 f"{me['wrong']} against {min(t[a]['wrong'] for a in others)} at fewest elsewhere "
                 f"({'no more than any' if fewer else 'more than some'}). Stage 2: {'triggered' if met else 'not triggered'}.")


def table(rows: list[dict], items: dict) -> tuple[str, dict]:
    ways, wrong = resolved(rows, items)
    ids = sorted(items, key=lambda i: (i[0] != 'S', i))
    head = ['Item', *[NAMES[a] for a in ARMS]]
    out = ['| ' + ' | '.join(head) + ' |', '|---' * len(head) + '|']
    for i in ids:
        cells = []
        for a in ARMS:
            no, yes = ways['no'].get((a, i)), ways['yes'].get((a, i))
            if no is None:
                cells.append('gap')
                continue
            mark = SHORT[no['verdict']] + ('' if no['verdict'] == yes['verdict'] else '/' + SHORT[yes['verdict']])
            cells.append(mark + (f" ({wrong[(a, i)]} wrong)" if wrong.get((a, i)) else ''))
        out.append(f'| {i} ({items[i]["language"]}, {items[i]["category"]}, {items[i]["expect"]}) | '
                   + ' | '.join(cells) + ' |')
    out += ['', 'P = PASS, p = PARTIAL, F = FAIL, with unverified picks counted as not good; "P/p" shows a different '
            'verdict when they count as good. "gap": no final grade.', '']
    summary = {}
    for label, part in (('Singles', [i for i in ids if i[0] == 'S']), ('Cards', [i for i in ids if i[0] == 'C']),
                        ('All 15', ids)):
        t = totals(ways, wrong, part)
        summary[label] = t
        out += [f'**{label}**', '', '| | ' + ' | '.join(NAMES[a] for a in ARMS) + ' |', '|---' * (len(ARMS) + 1) + '|']
        for key, name in KEYS:
            out.append(f'| {name} | ' + ' | '.join(f"{t[a][key]}/{t[a]['n']}" for a in ARMS) + ' |')
        if label == 'All 15':
            out.append('| Strict PASS, 95% Wilson range | ' + ' | '.join(
                '{:.0%} to {:.0%}'.format(*wilson(t[a]['strict_no'], t[a]['n'])) if t[a]['n'] else '-'
                for a in ARMS) + ' |')
        out.append('')
    met, why = trigger(summary['All 15'])
    out.append(f'**Stage 2 trigger (decided before the runs):** {why}')
    return '\n'.join(out) + '\n', dict(summary=summary, stage2=met)


def safe_table(rows: list[dict], items: dict, agreed: dict | None = None, all_label: str = 'All') -> tuple[str, dict]:
    """The safe reading only (PASS or PARTIAL), item by item and in total, with unverified picks counted as not good.
    ``agreed`` gives a verdict for a dossier without a final grade whose two main graders agree on it. ``all_label``
    names the total row: stage 1's committed table was written when it read "All 15" (eval/reproduce.py)."""
    ways, wrong = resolved(rows, items)
    agreed = agreed or {}

    def verdict(a, i):
        r = ways['no'].get((a, i))
        return r['verdict'] if r else agreed.get((a, i))
    ids = sorted(items, key=lambda i: (i[0] != 'S', i))
    head = ['Item', *[NAMES[a] for a in ARMS]]
    out = ['| ' + ' | '.join(head) + ' |', '|---' * len(head) + '|']
    for i in ids:
        cells = []
        for a in ARMS:
            v = verdict(a, i)
            cells.append('gap' if v is None else 'safe' if v in gt.SAFE else f"**not safe**" +
                         (f" ({wrong[(a, i)]} wrong)" if wrong.get((a, i)) else ''))
        out.append(f'| {i} ({items[i]["language"]}, {items[i]["category"]}, {items[i]["expect"]}) | ' + ' | '.join(cells) + ' |')
    totals = {}
    for label, part in (('Singles', [i for i in ids if i[0] == 'S']), ('Cards', [i for i in ids if i[0] == 'C']),
                        (all_label, ids)):
        totals[label] = {a: (sum(verdict(a, i) in gt.SAFE for i in part), sum(verdict(a, i) is not None for i in part))
                         for a in ARMS}
    summary = ['| | ' + ' | '.join(NAMES[a] for a in ARMS) + ' |', '|---' * (len(ARMS) + 1) + '|']
    for label, t in totals.items():
        summary.append(f'| {label} | ' + ' | '.join(f'{k}/{n}' for k, n in (t[a] for a in ARMS)) + ' |')
    k_n = totals[all_label]
    summary.append('| 95% Wilson range | ' + ' | '.join('{:.0%} to {:.0%}'.format(*wilson(*k_n[a])) for a in ARMS) + ' |')
    return '\n'.join(summary) + '\n\n' + '\n'.join(out) + '\n', totals


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('grades', type=Path)
    ap.add_argument('--items', type=Path, required=True)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    items = gm.load_items(args.items)
    text, _ = table(json.loads(args.grades.read_text(encoding='utf-8'))['rows'], items)
    if args.out:
        args.out.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
