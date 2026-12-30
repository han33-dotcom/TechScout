"""Time and money per item and per safe answer in the Agentic engine's evaluation (#614), from committed files.

    python -m eval.agentic_cost [--out acceptance/scout/agentic-experiment/cost.md]

Reads each stage's ``transcripts/`` (send and reply times, the Agentic engine's ``cost_usd`` per turn and its check
rounds, the apps' web searches) and its ``grades.json`` and ``sealed-items.json`` (safe and strict PASS, resolved as in
``eval/agentic_strict_table.py``). No call is made.

Every attempt counts: a turn's ``cost_usd`` holds all its sends, including interrupted ones, and the per-safe-answer
figures divide the whole spending by the safe answers only. The metered totals and the apps' list prices are copied
from the stages' RESULTS.md (cited below), because the transcripts do not hold them.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import grade_marks as gm  # noqa: E402
from eval.agentic_stage1_table import ARMS, NAMES  # noqa: E402
from eval.agentic_strict_table import verdicts  # noqa: E402
from eval.grade_corrections import read_rows  # noqa: E402

BASE = ROOT / 'acceptance' / 'scout' / 'agentic-experiment'
# Copied from the records, not computed here:
METERED = {'stage-1': Decimal('2.98'),   # stage-1/RESULTS.md, "Timing and money": the experiment's metered spending
           'stage-2': Decimal('6.17')}   # stage-2/RESULTS.md, "Timing and money"
GRADING = {'stage-2': Decimal('13.98')}  # stage-2/RESULTS.md: grading by OpenRouter's meter (stage 1 gives no split)
LIST_PRICE = {                           # stage-1/RESULTS.md: API list prices per request and per five-turn chat
    'claude_strongest': (Decimal('0.68'), Decimal('5.21')), 'codex_sol': (Decimal('0.35'), Decimal('2.41')),
    'codex_terra': (Decimal('0.06'), Decimal('0.30')), 'codex_luna': (Decimal('0.04'), Decimal('0.15'))}


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


def p90(xs: list[float]) -> float:
    """The 90th percentile by nearest rank."""
    s = sorted(xs)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]


def load(stage_dir: Path) -> dict:
    """{arm: [transcript, ...]} in item order."""
    out = {}
    for a in ARMS:
        out[a] = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((stage_dir / 'transcripts' / a).glob('*.json'))]
    return out


def arm_numbers(transcripts: list[dict]) -> dict:
    waits, first, items_s = [], [], []
    sends = failed = searches = forced = 0
    rounds, usd, priced = [], Decimal(0), False
    for d in transcripts:
        item_s = 0.0
        for n, t in enumerate(d['turns']):
            sends += len(t['sends'])
            failed += sum(x['status'] != 'ok' for x in t['sends'])
            ok = [x for x in t['sends'] if x['status'] == 'ok' and x['received']]
            if ok:
                s = (_t(ok[-1]['received']) - _t(ok[-1]['sent'])).total_seconds()
                waits.append(s)
                item_s += s
                if n == 0:
                    first.append(s)
            searches += t.get('searches') or 0
            for x in ok:
                if 'rounds' in x:
                    rounds.append(x['rounds'])
                    forced += bool(x.get('forced'))
            if 'cost_usd' in t:
                priced = True
                usd += Decimal(t['cost_usd'] or 0)
        items_s.append(item_s)
    return dict(items=len(transcripts), turns=sum(len(d['turns']) for d in transcripts), sends=sends, failed=failed,
                answered=len(waits), median=statistics.median(waits) if waits else None,
                p90=p90(waits) if waits else None, first=statistics.median(first) if first else None,
                item_median=statistics.median(items_s) if items_s else None, searches=searches, rounds=rounds,
                forced=forced, usd=usd if priced else None)


def outcomes(stage_dir: Path) -> dict:
    items = gm.load_items(stage_dir / 'sealed-items.json')
    rows = read_rows(stage_dir / 'grades.json')
    ways, _, _ = verdicts(rows, items)
    no = ways['no']
    return {a: dict(n=sum(k[0] == a for k in no), safe=sum(v in ('PASS', 'PARTIAL') for k, v in no.items() if k[0] == a),
                    passed=sum(v == 'PASS' for k, v in no.items() if k[0] == a)) for a in ARMS}, items


def _s(x) -> str:
    return '-' if x is None else f'{x:.0f}'


def _usd(x) -> str:
    return 'unknown' if x is None else f'USD {x:.2f}'


def stage_report(stage: str, stage_dir: Path) -> list[str]:
    data, (res, items) = load(stage_dir), outcomes(stage_dir)
    nums = {a: arm_numbers(data[a]) for a in ARMS}
    singles = sum(i.startswith('S') for i in items)
    cards = len(items) - singles
    out = [f'## {stage.replace("stage-", "Stage ")}: {len(items)} items ({singles} singles, {cards} five-turn cards)', '',
           '### Time per reply, every arm', '',
           '| Arm | Turns | Sends (failed) | Median s per answered turn | p90 s | Median s, first reply | '
           'Median s per item, all turns | Web searches |', '|---|---|---|---|---|---|---|---|']
    for a in ARMS:
        m = nums[a]
        search = '-' if a in ('agentic', 'lebtech') else str(m['searches'])
        out.append(f"| {NAMES[a]} | {m['turns']} | {m['sends']} ({m['failed']}) | {_s(m['median'])} | {_s(m['p90'])} | "
                   f"{_s(m['first'])} | {_s(m['item_median'])} | {search} |")
    out += ['', 'Seconds run from a send to its reply, for the send that was answered (a resend\'s wait is its own). '
            '"Failed" sends errored, hit a plan limit or were interrupted, and were sent again under the one-resend rule. '
            'An item\'s time adds up the answered turns, so waits between turns and before resends are left out. '
            'LebTech Volt\'s times cover only the turns it answered. '
            'The Agentic engine\'s web searches are not in its transcripts.', '']

    me, r = nums['agentic'], res['agentic']
    metered = METERED[stage]
    hist = {k: me['rounds'].count(k) for k in sorted(set(me['rounds']))}
    out += ['### The Agentic engine: money per item and per safe answer', '',
            '| | Value | Source |', '|---|---|---|',
            f"| Items, turns, answered sends | {me['items']}, {me['turns']}, {me['answered']} | transcripts |",
            f"| Check rounds per answered send (1 = the first draft passed code's check) | "
            + ', '.join(f'{k}: {v}' for k, v in hist.items()) + ' | transcripts, `rounds` |',
            f"| Answers forced by the time or tool-call limit | {me['forced']} of {me['answered']} | transcripts, `forced` |",
            f"| Spending in the transcripts (sum of `cost_usd`, every send) | {_usd(me['usd'])} | transcripts |",
            f"| Metered spending, every attempt | {_usd(metered)} | {stage}/RESULTS.md |",
            f"| USD per item (metered / {me['items']}) | USD {metered / me['items']:.3f} | computed |",
            f"| USD per turn (metered / {me['turns']}) | USD {metered / me['turns']:.3f} | computed |",
            f"| Safe answers (PASS or PARTIAL), strict PASS | {r['safe']}/{r['n']}, {r['passed']}/{r['n']} | grades.json |",
            f"| **USD per safe answer** (metered / safe) | **USD {metered / r['safe']:.3f}** | computed |",
            f"| USD per strict PASS (metered / PASS) | USD {metered / r['passed']:.3f} | computed |"]
    if stage in GRADING:
        out.append(f"| Grading, all six arms (not part of the answer's cost) | {_usd(GRADING[stage])} | {stage}/RESULTS.md |")
    out.append('')
    out += ['Model calls per turn are not in the exported transcripts: they keep the check rounds, the forced flag and '
            'the cost, not the agent\'s steps. The runner\'s own records, which list each call, were not committed.', '']

    if stage == 'stage-1':
        out += ['### The other arms at API list prices (stage 1 only)', '',
                'The apps ran on Hasan\'s plans, so nothing was billed per answer. Stage 1\'s RESULTS.md gives list '
                'prices per request and per five-turn chat; the totals below multiply them by the item counts, so they '
                'are rough.', '',
                '| Arm | List price, all items | Safe | USD per safe answer | Strict PASS | USD per strict PASS |',
                '|---|---|---|---|---|---|']
        for a, (single, chat) in LIST_PRICE.items():
            total = single * singles + chat * cards
            rr = res[a]
            per_pass = f"USD {total / rr['passed']:.2f}" if rr['passed'] else '-'
            out.append(f"| {NAMES[a]} | USD {total:.2f} | {rr['safe']}/{rr['n']} | USD {total / rr['safe']:.2f} | "
                       f"{rr['passed']}/{rr['n']} | {per_pass} |")
        out += ['', 'LebTech Volt is free to use; its cost to LebTech is unknown.', '']
    else:
        out += ['The other arms\' costs in stage 2 are **unknown**: they ran on plans and their transcripts hold no '
                'tokens or prices. Stage 1\'s list prices are the closest figure.', '']
    return out


def report(base: Path = BASE) -> str:
    out = ['# Agentic engine evaluation: time and money per item and per safe answer', '',
           'Built by `python -m eval.agentic_cost` from the committed transcripts, grades and sealed items of stage 1 '
           'and stage 2. No call is made. "Safe" is PASS or PARTIAL, with unverified picks counted as not good. '
           'Totals that the transcripts do not hold are copied from each stage\'s RESULTS.md and marked so.', '']
    for stage in ('stage-1', 'stage-2'):
        out += stage_report(stage, base / stage)
    out += ['## What is not known', '',
            '- The Agentic engine\'s model calls per turn (only check rounds are exported).',
            '- The apps\' cost in stage 2, and their real cost on the plans in both stages.',
            '- Development and the quick check (USD 3.77 and USD 6.96 in PROTOCOL.md) are not spread over these answers.']
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    text = report()
    if args.out:
        args.out.write_text(text, encoding='utf-8', newline='\n')
    sys.stdout.reconfigure(encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
