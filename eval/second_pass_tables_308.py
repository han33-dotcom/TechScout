"""Tables for #308's second pass: TechScout A and C on holdout-20, pass 1 (#289, graded in #460) against pass 2.

    python eval/second_pass_tables_308.py --out results/2-first-engine-test/data/extra-checks/second-run

Reads the two passes' blind grades (`grades.json` from eval/grade_blind.py) and run rows (`rows.jsonl`) and
writes `tables.md` and `tables.json`: verdict counts per design and pass, the combined 40 runs per design with
Wilson 95% intervals, per-request verdict agreement between the passes, a paired comparison of A against C
over the 40 request-runs (exact McNemar test on PASS), and cost and latency per pass. Only TechScout holdout
answers are counted; anything else in a grading pool (the decoys mixed into pass 2) is ignored here.
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.tables_289 import wilson  # noqa: E402
BASE = 'results/2-first-engine-test/data'
PASS1 = dict(grades=f'{BASE}/grades/grades.json', rows=f'{BASE}/runs/rows.jsonl')
PASS2 = dict(grades=f'{BASE}/extra-checks/second-run/grades/grades.json', rows=f'{BASE}/extra-checks/second-run/runs/rows.jsonl')
DESIGNS = ('A', 'C')
IDS = [f'H{i:02d}' for i in range(1, 21)]
VERDICTS = ('PASS', 'PARTIAL', 'FAIL')


def holdout_grades(data: dict) -> dict[tuple[str, str], dict | None]:
    """(design, request id) -> final grade for TechScout holdout answers."""
    out = {}
    for r in data['rows']:
        key = r['answer']
        if key.get('system') == 'techscout' and key.get('design') in DESIGNS and key['request_id'] in IDS:
            if (key['design'], key['request_id']) in out:
                raise ValueError(f'two grades for {key["design"]} {key["request_id"]}')
            out[(key['design'], key['request_id'])] = r['final']
    return out


def holdout_rows(lines: list[dict]) -> dict[tuple[str, str], dict]:
    """(design, request id) -> the last run row (a re-run after a crash replaces the crash row)."""
    return {(r['arm'], r['id']): r for r in lines if r.get('id') in IDS and r.get('arm') in DESIGNS}


def counts(finals: list[dict | None]) -> dict:
    graded = [f for f in finals if f]
    c = {v: sum(f['verdict'] == v for f in graded) for v in VERDICTS}
    c.update(graded=len(graded), ungraded=len(finals) - len(graded),
             misleading=sum(bool(f['misleading']) for f in graded),
             useful_answer=sum(bool(f['useful_answer']) for f in graded),
             correct_refusal=sum(bool(f['correct_refusal']) for f in graded))
    return c


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: discordant pairs b and c under Binomial(b + c, 1/2)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def cost_latency(rows: dict[tuple[str, str], dict], design: str) -> dict:
    rs = [rows[(design, i)] for i in IDS if (design, i) in rows]
    secs = [float(r['seconds']) for r in rs if r.get('seconds') is not None]
    usd = sum((Decimal(str(r['usd'])) for r in rs if r.get('usd') is not None), Decimal(0))
    statuses = {}
    for r in rs:
        statuses[r['status']] = statuses.get(r['status'], 0) + 1
    return dict(runs=len(rs), usd=str(usd), usd_per_run=str((usd / len(rs)).quantize(Decimal('0.0001'))) if rs else None,
                seconds_mean=round(statistics.mean(secs), 1) if secs else None,
                seconds_median=round(statistics.median(secs), 1) if secs else None,
                seconds_max=round(max(secs), 1) if secs else None, statuses=statuses)


def fmt(k: int, n: int) -> str:
    w = wilson(k, n)
    return f'{k} ({w[0]:.2f}-{w[1]:.2f})' if w else str(k)


def build(p1: dict, p2: dict, rows1: dict, rows2: dict) -> tuple[dict, str]:
    passes = {1: p1, 2: p2}
    data = dict(per_pass={}, combined={}, agreement={}, paired={}, cost_latency={})
    for d in DESIGNS:
        for n, g in passes.items():
            data['per_pass'][f'{d}{n}'] = counts([g.get((d, i)) for i in IDS])
        data['combined'][d] = counts([g.get((d, i)) for g in passes.values() for i in IDS])
        same = [i for i in IDS if p1.get((d, i)) and p2.get((d, i)) and p1[(d, i)]['verdict'] == p2[(d, i)]['verdict']]
        same_pass = [i for i in IDS if p1.get((d, i)) and p2.get((d, i))
                     and (p1[(d, i)]['verdict'] == 'PASS') == (p2[(d, i)]['verdict'] == 'PASS')]
        changed = {i: f'{p1[(d, i)]["verdict"]} -> {p2[(d, i)]["verdict"]}' for i in IDS
                   if p1.get((d, i)) and p2.get((d, i)) and i not in same}
        data['agreement'][d] = dict(both_graded=sum(1 for i in IDS if p1.get((d, i)) and p2.get((d, i))),
                                    same_verdict=len(same), same_pass_or_not=len(same_pass), changed=changed)
    pairs = []
    for n, g in passes.items():
        for i in IDS:
            a, c = g.get(('A', i)), g.get(('C', i))
            if a and c:
                pairs.append((n, i, a['verdict'] == 'PASS', c['verdict'] == 'PASS'))
    for label, sel in (('pass 1', {1}), ('pass 2', {2}), ('both passes', {1, 2})):
        ps = [p for p in pairs if p[0] in sel]
        b = sum(1 for p in ps if p[2] and not p[3])
        c = sum(1 for p in ps if p[3] and not p[2])
        data['paired'][label] = dict(pairs=len(ps), both_pass=sum(1 for p in ps if p[2] and p[3]),
                                     neither=sum(1 for p in ps if not p[2] and not p[3]),
                                     a_only=b, c_only=c, a_minus_c=b - c, mcnemar_exact_p=round(mcnemar_exact(b, c), 4),
                                     a_only_ids=[f'{p[1]} (pass {p[0]})' for p in ps if p[2] and not p[3]],
                                     c_only_ids=[f'{p[1]} (pass {p[0]})' for p in ps if p[3] and not p[2]])
    for n, rows in ((1, rows1), (2, rows2)):
        for d in DESIGNS:
            data['cost_latency'][f'{d}{n}'] = cost_latency(rows, d)
    diff1 = data['per_pass']['A1']['PASS'] - data['per_pass']['C1']['PASS']
    diff2 = data['per_pass']['A2']['PASS'] - data['per_pass']['C2']['PASS']
    data['lead'] = dict(pass1=diff1, pass2=diff2,
                        pass2_direction='holds' if diff2 > 0 else 'vanishes' if diff2 == 0 else 'reverses',
                        combined=data['combined']['A']['PASS'] - data['combined']['C']['PASS'])
    return data, markdown(data)


def markdown(data: dict) -> str:
    pp, co = data['per_pass'], data['combined']
    md = ['# #308 second pass: TechScout A and C on holdout-20, pass 1 against pass 2', '',
          'Pass 1 is the scored #289 run (graded in #460). Pass 2 is a **repeat run on the same locked code, '
          'model and catalogue snapshot some hours later, with live shop pages read again**: it '
          'measures consistency, not a fresh blind test. Counts with Wilson 95% intervals. Misleading answers '
          'are also FAILs. Useful answers and correct refusals are separate measures.', '',
          '## Verdicts per design and pass', '',
          '| Design | Pass | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal |',
          '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for d in DESIGNS:
        for label, c in ((f'1 (#289)', pp[f'{d}1']), ('2 (repeat)', pp[f'{d}2']), ('**both (40 runs)**', co[d])):
            n = c['graded']
            md.append(f'| {d} | {label} | {n} | ' + ' | '.join(fmt(c[k], n) for k in (
                'PASS', 'PARTIAL', 'FAIL', 'misleading', 'useful_answer', 'correct_refusal')) + ' |')
    md += ['', '## Per-request agreement between the passes', '',
           '| Design | Requests graded in both | Same verdict | Same PASS / not PASS | Changed |', '|---|---:|---:|---:|---|']
    for d in DESIGNS:
        a = data['agreement'][d]
        changed = ', '.join(f'{k} {v}' for k, v in a['changed'].items()) or '-'
        md.append(f'| {d} | {a["both_graded"]} | {a["same_verdict"]} | {a["same_pass_or_not"]} | {changed} |')
    md += ['', '## Paired A against C (PASS or not, same request and pass)', '',
           '| Pairs | Count | Both PASS | Neither | A only | C only | A - C | Exact McNemar p (two-sided) |',
           '|---|---:|---:|---:|---:|---:|---:|---:|']
    for label, p in data['paired'].items():
        md.append(f'| {label} | {p["pairs"]} | {p["both_pass"]} | {p["neither"]} | {p["a_only"]} | {p["c_only"]} | '
                  f'{p["a_minus_c"]:+d} | {p["mcnemar_exact_p"]} |')
    both = data['paired']['both passes']
    md += ['', f'A only: {", ".join(both["a_only_ids"]) or "-"}. C only: {", ".join(both["c_only_ids"]) or "-"}.', '',
           '## Cost and latency per pass (scout runs; settled in the shared ledger)', '',
           '| Design | Pass | Runs | USD | USD per run | Mean s | Median s | Max s | Statuses |',
           '|---|---|---:|---:|---:|---:|---:|---:|---|']
    for d in DESIGNS:
        for n in (1, 2):
            c = data['cost_latency'][f'{d}{n}']
            st = ', '.join(f'{k} {v}' for k, v in sorted(c['statuses'].items()))
            md.append(f'| {d} | {n} | {c["runs"]} | {Decimal(c["usd"]):.2f} | {c["usd_per_run"]} | {c["seconds_mean"]} | '
                      f'{c["seconds_median"]} | {c["seconds_max"]} | {st} |')
    lead = data['lead']
    md += ['', '## A\'s lead', '',
           f'PASS difference A - C: pass 1 {lead["pass1"]:+d}, pass 2 {lead["pass2"]:+d}, both passes '
           f'{lead["combined"]:+d} of 40. In pass 2 the lead **{lead["pass2_direction"]}**.', '']
    return '\n'.join(md)


def load_rows(path: Path) -> dict:
    return holdout_rows([json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x.strip()])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--out', required=True)
    args = p.parse_args(argv)
    g1 = holdout_grades(json.loads((ROOT / PASS1['grades']).read_text(encoding='utf-8')))
    g2 = holdout_grades(json.loads((ROOT / PASS2['grades']).read_text(encoding='utf-8')))
    data, md = build(g1, g2, load_rows(ROOT / PASS1['rows']), load_rows(ROOT / PASS2['rows']))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'tables.json').write_text(json.dumps(data, indent=1) + '\n', encoding='utf-8')
    (out / 'tables.md').write_text(md, encoding='utf-8')
    print(md)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
