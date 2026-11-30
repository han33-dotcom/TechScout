"""Group the #289 requests by type and count the rules-only verdicts per type (#383 analysis).

Reads only committed files: the request and expectations files, the #460 blind grades and the
rules-only run log. It makes no model call and opens no network connection. Prints Markdown.

    python eval/rules_baseline_analysis.py

A request can belong to several types. The types come from the expectations files (`entry`,
`language`, `condition_opt_in` and the pass rule) and the request text (a stated price).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUESTS = ROOT / 'acceptance' / 'scout' / 'requests'
EVAL = ROOT / 'acceptance' / 'scout' / 'eval-289'
SETS = ('eval-20', 'holdout-10', 'holdout-10b')
MONEY = re.compile(r'\$|دولار')

TYPES = [
    ('Exact model', lambda c, t: c['entry'] == 'exact'),
    ('Exact model at two or more shops (seller pair)', lambda c, t: c['entry'] == 'seller_pair'),
    ('Variant-sensitive (pass rule names near-miss variants)',
     lambda c, t: c['entry'] in ('exact', 'seller_pair') and 'not a match' in c['pass']),
    ('Needs-based', lambda c, t: c['entry'] == 'needs'),
    ('Vague, must ask first (clarify)', lambda c, t: c['entry'] == 'clarify'),
    ('Impossible product (blocker)', lambda c, t: c['entry'] == 'blocker'),
    ('Arabic or Arabizi', lambda c, t: c.get('language') in ('arabic', 'arabizi')),
    ('Budget-bounded (price in the request)', lambda c, t: bool(MONEY.search(t))),
    ('Used or refurbished opt-in', lambda c, t: 'condition_opt_in' in c),
]


def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def main() -> None:
    texts, cases = {}, {}
    for name in SETS:
        texts.update({r['id']: r['text'] for r in load(REQUESTS / f'{name}.json')['requests']})
        cases.update({c['id']: c for c in load(REQUESTS / f'{name}-expectations.json')['cases']})
    rules, techscout = {}, {}
    for row in load(EVAL / 'grades' / 'grades.json')['rows']:
        a, final = row['answer'], row['final']
        if a['system'] == 'rules-baseline':
            rules[a['request_id']] = final
        elif a['system'] == 'techscout':
            techscout.setdefault(a['request_id'], []).append(final['verdict'])
    reasons = {r['request_id']: r['reason'] for r in load(EVAL / 'rules-baseline' / 'run-log.json')}

    for label, prefix in (('holdout-20 (fresh; the headline)', 'H'),
                          ('eval-20 (CONTAMINATED: used in #272 and during development)', 'E')):
        print(f'### {label}\n')
        print('| Request type | n | Requests | Rules PASS | PARTIAL | FAIL | Misleading (upper bound) '
              '| "No offer" | TechScout PASS (both designs, of 2n) |')
        print('|---|---:|---|---:|---:|---:|---:|---:|---:|')
        ids = sorted(i for i in cases if i.startswith(prefix))
        for name, test in TYPES:
            group = [i for i in ids if test(cases[i], texts[i])]
            if not group:
                continue
            verdicts = [rules[i]['verdict'] for i in group]
            misleading = sum(rules[i]['misleading'] for i in group)
            no_offer = sum(not reasons[i].startswith('cheapest') for i in group)
            ts_pass = sum(v == 'PASS' for i in group for v in techscout[i])
            print(f'| {name} | {len(group)} | {", ".join(group)} | {verdicts.count("PASS")} '
                  f'| {verdicts.count("PARTIAL")} | {verdicts.count("FAIL")} | {misleading} '
                  f'| {no_offer} | {ts_pass} of {2 * len(group)} |')
        verdicts = [rules[i]['verdict'] for i in ids]
        ts_pass = sum(v == 'PASS' for i in ids for v in techscout[i])
        print(f'| **All** | {len(ids)} | | {verdicts.count("PASS")} | {verdicts.count("PARTIAL")} '
              f'| {verdicts.count("FAIL")} | {sum(rules[i]["misleading"] for i in ids)} '
              f'| {sum(not reasons[i].startswith("cheapest") for i in ids)} | {ts_pass} of {2 * len(ids)} |\n')


if __name__ == '__main__':
    main()
