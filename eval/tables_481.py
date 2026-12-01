"""Table for the #481 after-fixes check: design A on the sealed new request set (N01-N16), Wilson 95%.

Reads the `grades.json` that eval/grade_blind.py writes and writes `tables.md` and `tables.json`. These
results are after the #365 Group 1 fixes, on a different request set from holdout-20, so they are not
directly comparable with the #289 scores.

    python eval/tables_481.py acceptance/scout/after-fixes-481/grades/grades.json --out acceptance/scout/after-fixes-481/grades
    python eval/tables_481.py <grades.json> --out <dir> --stage fix-forward   # the #391 rerun after #513/#514/#516
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.tables_289 import fmt, wilson  # noqa: E402

REQUESTS = [f'N{i:02d}' for i in range(1, 17)]
MEASURES = (('PASS', 'PASS'), ('PARTIAL', 'PARTIAL'), ('FAIL', 'FAIL'), ('misleading', 'Misleading'),
            ('useful', 'Useful answer'), ('refusal', 'Correct refusal'))


STAGES = {
    'fixes': dict(title='#481 after fixes: design A on the new request set', row='TechScout A, after fixes',
                  note='**After fixes, on a different set from holdout-20: not directly comparable with the #289 '
                       'scores.**'),
    'fix-forward': dict(title='#481 after fix-forward, not blind: design A on the new request set',
                        row='TechScout A, after fix-forward (not blind)',
                        note='**After fix-forward, not blind: the expectations of the set were read when the #488 '
                             'failures were analysed, and #513, #514 and #516 were written in response. This is not '
                             'an unseen-set score.**'),
}


def tables(data: dict, stage: str = 'fixes') -> tuple[dict, str]:
    st = STAGES[stage]
    rows = {r['answer']['request_id']: r for r in data['rows']}
    graded = [rows[i] for i in REQUESTS if i in rows and rows[i]['final']]
    f = [r['final'] for r in graded]
    n = len(f)
    c = dict(PASS=sum(x['verdict'] == 'PASS' for x in f), PARTIAL=sum(x['verdict'] == 'PARTIAL' for x in f),
             FAIL=sum(x['verdict'] == 'FAIL' for x in f), misleading=sum(bool(x['misleading']) for x in f),
             useful=sum(bool(x['useful_answer']) for x in f), refusal=sum(bool(x['correct_refusal']) for x in f))
    missing = [i for i in REQUESTS if i not in rows]
    ungraded = [i for i in REQUESTS if i in rows and not rows[i]['final']]
    per = []
    for i in REQUESTS:
        r = rows.get(i)
        if not r or not r['final']:
            continue
        g1, g2 = r['graders'].get('g1'), r['graders'].get('g2')
        per.append(dict(id=i, verdict=r['final']['verdict'], misleading=bool(r['final']['misleading']),
                        useful=bool(r['final']['useful_answer']), refusal=bool(r['final']['correct_refusal']),
                        decided_by=r.get('decided_by'),
                        g1=g1 and g1['verdict'], g2=g2 and g2['verdict']))
    agree = data['agreement']
    md = [f'# {st["title"]}', '',
          f'{n} answers graded blind on {data["meta"]["graded_at"]} with rubric v2 (`eval/grade_blind.py`). '
          'Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct '
          'refusals are separate measures and are never added to PASS. ' + st['note'], '',
          '| Design | Graded | ' + ' | '.join(label for _, label in MEASURES) + ' | Not run | Ungraded |',
          '|---|---:|' + '---:|' * len(MEASURES) + '---|---|',
          f'| {st["row"]} | {n} | ' + ' | '.join(fmt(c[k], n) for k, _ in MEASURES)
          + f' | {", ".join(missing) or "-"} | {", ".join(ungraded) or "-"} |', '',
          '## Per request', '', '| Request | Verdict | Misleading | Useful | Correct refusal | g1 | g2 | Decided by |',
          '|---|---|---|---|---|---|---|---|']
    for p in per:
        md.append(f'| {p["id"]} | {p["verdict"]} | {"yes" if p["misleading"] else "-"} | '
                  f'{"yes" if p["useful"] else "-"} | {"yes" if p["refusal"] else "-"} | {p["g1"] or "-"} | '
                  f'{p["g2"] or "-"} | {p["decided_by"] or "-"} |')
    md += ['', '## Grader agreement (g1 Gemini vs g2 Grok, before the tie-break)', '',
           f'{agree["n"]} answers graded by both. With so few answers, these are indicative only.', '',
           '| Measure | Percent agreement | Cohen\'s kappa |', '|---|---:|---:|']
    for m in ('verdict', 'misleading', 'useful_answer', 'correct_refusal'):
        md.append(f'| {m} | {agree[m]["percent"]} | {agree[m]["kappa"]} |')
    md.append('')
    out = dict(graded=n, **c, wilson={k: wilson(v, n) for k, v in c.items()}, not_run=missing,
               ungraded=ungraded, per_request=per, agreement=agree)
    return out, '\n'.join(md)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('grades')
    p.add_argument('--out')
    p.add_argument('--stage', choices=sorted(STAGES), default='fixes')
    args = p.parse_args(argv)
    data, md = tables(json.loads(Path(args.grades).read_text(encoding='utf-8')), args.stage)
    if args.out:
        out = Path(args.out)
        (out / 'tables.md').write_text(md + '\n', encoding='utf-8')
        (out / 'tables.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
