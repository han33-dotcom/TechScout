"""Per-arm tables for the #289 blind grading (#308): holdout-20 and eval-20 separately, Wilson 95%.

Reads the `grades.json` that eval/grade_blind.py writes and prints (or writes) a Markdown summary and a
JSON copy. eval-20 is marked contaminated: it was used in #272 and during development. Answers that
were never captured (One Souq Ask AI H19 and H20 hit the site's daily limit) are listed as not
captured, never counted as failures. An answer that was captured but not graded (a stopped run)
is reported as ungraded.

    python eval/tables_289.py results/2-first-engine-test/data/grades/grades.json --out results/2-first-engine-test/data/grades
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

ARMS = [  # (label, match on the sealed key)
    ('TechScout A (Sol 6.2, tool loop)', dict(system='techscout', design='A')),
    ('TechScout C (Sol 6.2, team)', dict(system='techscout', design='C')),
    ('Claude web search', dict(system='claude-web-search')),
    ('ChatGPT search', dict(system='chatgpt-search')),
    ('One Souq search', dict(system='onesouq-search')),
    ('One Souq Ask AI', dict(system='onesouq-ask-ai')),
    ('Rules-only baseline', dict(system='rules-baseline')),
]
SETS = [('holdout-20', 'H', 'fresh; the headline'), ('eval-20', 'E', 'CONTAMINATED: used in #272 and development')]
REQUESTS = {s: [f'{p}{i:02d}' for i in range(1, 21)] for s, p, _ in SETS}
Z = 1.96


def wilson(k: int, n: int) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    centre = p + Z * Z / (2 * n)
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n))
    d = 1 + Z * Z / n
    return max(0.0, round((centre - half) / d, 3)), min(1.0, round((centre + half) / d, 3))


def arm_of(key: dict) -> str | None:
    for label, match in ARMS:
        if all(key.get(k) == v for k, v in match.items()):
            return label
    return None


def fmt(k: int, n: int) -> str:
    w = wilson(k, n)
    return f'{k} ({w[0]:.2f}-{w[1]:.2f})' if w else f'{k}'


def tables(data: dict) -> tuple[dict, str]:
    rows = data['rows']
    by = defaultdict(dict)  # (arm, set) -> request_id -> row
    for r in rows:
        arm = arm_of(r['answer'])
        if arm is None:
            raise ValueError(f'unknown arm {r["answer"]}')
        rid = r['answer']['request_id']
        s = 'holdout-20' if rid.startswith('H') else 'eval-20'
        by[(arm, s)][rid] = r
    out = {}
    md = ['# #289 blind grading: per-arm results', '',
          f'{len(rows)} answers graded blind in one pool on {data["meta"]["graded_at"]} with rubric v2 '
          '(`eval/grade_blind.py`). Counts with Wilson 95% intervals over the answers graded. '
          'Misleading answers are also FAILs. Useful answers and correct refusals are separate measures '
          'and are never added to PASS.', '']
    for s, _, note in SETS:
        md += [f'## {s} ({note})', '',
               '| Arm | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal | Not captured | Ungraded |',
               '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for arm, _ in ARMS:
            got = by.get((arm, s), {})
            graded = [r for r in got.values() if r['final']]
            n = len(graded)
            f = [r['final'] for r in graded]
            c = dict(PASS=sum(x['verdict'] == 'PASS' for x in f), PARTIAL=sum(x['verdict'] == 'PARTIAL' for x in f),
                     FAIL=sum(x['verdict'] == 'FAIL' for x in f), misleading=sum(bool(x['misleading']) for x in f),
                     useful=sum(bool(x['useful_answer']) for x in f),
                     refusal=sum(bool(x['correct_refusal']) for x in f))
            missing = [rid for rid in REQUESTS[s] if rid not in got]
            ungraded = sorted(rid for rid, r in got.items() if not r['final'])
            out[f'{arm} | {s}'] = dict(graded=n, **c, wilson={k: wilson(v, n) for k, v in c.items()},
                                        not_captured=missing, ungraded=ungraded)
            md.append(f'| {arm} | {n} | {fmt(c["PASS"], n)} | {fmt(c["PARTIAL"], n)} | {fmt(c["FAIL"], n)} | '
                      f'{fmt(c["misleading"], n)} | {fmt(c["useful"], n)} | {fmt(c["refusal"], n)} | '
                      f'{", ".join(missing) or "-"} | {", ".join(ungraded) or "-"} |')
        md.append('')

    # Grader agreement, on the whole pool and on the TechScout answers per set.
    agree = data['agreement']
    md += ['## Grader agreement (g1 Gemini vs g2 Grok, before the tie-break)', '',
           f'Whole pool, {agree["n"]} answers graded by both:', '',
           '| Measure | Percent agreement | Cohen\'s kappa |', '|---|---:|---:|']
    for m in ('verdict', 'misleading', 'useful_answer', 'correct_refusal'):
        md.append(f'| {m} | {agree[m]["percent"]} | {agree[m]["kappa"]} |')
    md.append('')

    # A versus C against the measured margin.
    margin = {}
    for s, _, _ in SETS:
        a, c = by.get((ARMS[0][0], s), {}), by.get((ARMS[1][0], s), {})
        pa = sum(1 for r in a.values() if r['final'] and r['final']['verdict'] == 'PASS')
        pc = sum(1 for r in c.values() if r['final'] and r['final']['verdict'] == 'PASS')
        ma = sum(1 for r in a.values() if r['final'] and r['final']['misleading'])
        mc = sum(1 for r in c.values() if r['final'] and r['final']['misleading'])

        def split(rs):
            both = [r for r in rs.values() if r['graders']['g1'] and r['graders']['g2']]
            return sum(r['graders']['g1']['verdict'] != r['graders']['g2']['verdict'] for r in both), len(both)
        da, na = split(a)
        dc, nc = split(c)
        pool_rate = 1 - agree['verdict']['percent'] / 100 if agree['verdict']['percent'] is not None else None
        pool_margin = round(pool_rate * 20, 1) if pool_rate is not None else None
        local = max(da, dc)
        diff = abs(pa - pc)
        margin[s] = dict(pass_a=pa, pass_c=pc, difference=diff, misleading_a=ma, misleading_c=mc,
                         verdict_disagreements_a=f'{da}/{na}', verdict_disagreements_c=f'{dc}/{nc}',
                         pool_margin_answers=pool_margin, within_pool_margin=diff <= pool_margin,
                         within_design_margin=diff <= local)
    md += ['## A versus C and the grader-agreement margin', '',
           'The margin is the number of answers, out of 20, on which the two graders are expected to disagree '
           'about the verdict: (1 - pool verdict agreement) x 20. It is also checked against the actual '
           'number of A and C answers in that set on which g1 and g2 disagreed about the verdict (the larger '
           'of the two designs). A and C are "within the margin" when their PASS difference is not larger.', '',
           '| Set | A PASS | C PASS | Difference | A misleading | C misleading | Pool margin (of 20) | '
           'Within pool margin | g1/g2 verdict disagreements A, C | Within design margin |',
           '|---|---:|---:|---:|---:|---:|---:|---|---|---|']
    for s, m in margin.items():
        md.append(f'| {s} | {m["pass_a"]} | {m["pass_c"]} | {m["difference"]} | {m["misleading_a"]} | '
                  f'{m["misleading_c"]} | {m["pool_margin_answers"]} | {"yes" if m["within_pool_margin"] else "no"} | '
                  f'{m["verdict_disagreements_a"]}, {m["verdict_disagreements_c"]} | '
                  f'{"yes" if m["within_design_margin"] else "no"} |')
    md.append('')
    return dict(arms=out, margin=margin, agreement=agree), '\n'.join(md)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('grades')
    p.add_argument('--out')
    args = p.parse_args(argv)
    data = json.loads(Path(args.grades).read_text(encoding='utf-8'))
    result, md = tables(data)
    if args.out:
        out = Path(args.out)
        (out / 'tables.md').write_text(md, encoding='utf-8')
        (out / 'tables.json').write_text(json.dumps(result, indent=1) + '\n', encoding='utf-8')
    print(md)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
