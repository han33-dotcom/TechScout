"""Apply the pre-registered #381 threshold and the #384 task-level comparison to the committed #289 results.

Offline. Reads only committed files: the #289 run records, the #309 blind grades (pass 1, the scored run),
the #308 second-pass grades (context only) and the #384 live-check outcomes. It computes nothing new in
statistics: Wilson, exact McNemar and the paired bootstrap are the pre-registered functions in
``eval/live_check_sample.py``, and the accept-or-review rule is the pre-registered
``classify()`` below. Nothing here calls a model or opens a network connection.

    python eval/apply_381_384.py                       # print the Markdown tables
    python eval/apply_381_384.py --out results/2-first-engine-test/data/extra-checks/pass-threshold
    python eval/apply_381_384.py --check results/2-first-engine-test/data/extra-checks/pass-threshold

The rules applied are fixed in docs/evaluation/pass-threshold.md (#381, merged in #406) and
results/2-first-engine-test/data/extra-checks/live-check/README.md (#384, merged in #417, Amendment 1 in #435).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location('live_check_sample', ROOT / 'eval' / 'live_check_sample.py')
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

EVAL = ROOT / 'results' / '2-first-engine-test' / 'data'
RECORDS = EVAL / 'runs' / 'sol62.jsonl.gz'
GRADES = EVAL / 'grades' / 'grades.json'
PASS2_RECORDS = EVAL / 'extra-checks' / 'second-run' / 'runs' / 'sol62.jsonl.gz'
PASS2_GRADES = EVAL / 'extra-checks' / 'second-run' / 'grades' / 'grades.json'
LIVE = EVAL / 'extra-checks' / 'live-check'

HOLDOUT = tuple(f'H{i:02d}' for i in range(1, 21))
EVAL20 = tuple(f'E{i:02d}' for i in range(1, 21))
DESIGNS = ('A', 'C')

# The accept-or-review rule of docs/evaluation/pass-threshold.md (#381), on a published run result.
ACCEPT, REVIEW = 'accept', 'review'
REVIEWED_SELLER = 'Lebanese shop in the reviewed directory'


def classify(result: dict) -> tuple[str, list[str]]:
    """``('accept', [])`` when the buyer can act on the first offer directly, else ``('review', reasons)``."""
    reasons = []
    if result['status'] != 'offers':
        reasons.append(f"status is {result['status']}")
    if result['fallback']:
        reasons.append('fallback answer')
    if any('not verified' in w for w in result['warnings']):
        reasons.append('summary amounts not verified')
    offers = result['offers']
    if not offers:
        return REVIEW, reasons or ['no offer']
    o = offers[0]
    if o['tier'] != 'best':
        reasons.append(f"first offer tier is {o['tier']}")
    if not o['complete']:
        reasons.append('not fully checked')
    if o['identity'] != 'exact':
        reasons.append(f"identity is {o['identity']}")
    if o['in_stock'] is not True:
        reasons.append('stock not confirmed' if o['in_stock'] is None else 'out of stock')
    if o['price'] is None or (o['currency'] or '').upper() != 'USD':
        reasons.append('no USD price')
    if o['condition'] != 'new':
        reasons.append('condition not stated' if o['condition'] == 'unknown' else f"condition is {o['condition']}")
    if o['gaps']:
        reasons.append('gaps: ' + '; '.join(o['gaps']))
    if REVIEWED_SELLER not in o['seller_basis']:
        reasons.append('seller not in the reviewed directory')
    shops = {x['shop_id'] for x in offers if x['tier'] == 'best' and x['price'] is not None}
    if len(shops) < 2:
        reasons.append('only one shop matched')
    return (REVIEW, reasons) if reasons else (ACCEPT, [])

# Arm key -> label. Order of the comparison table.
ARMS = {'A': 'TechScout A (tool loop, chosen in #308)', 'C': 'TechScout C (team)',
        'rules-baseline': 'Rules-only (#383)', 'onesouq-search': 'One Souq search (#307)',
        'onesouq-ask-ai': 'One Souq Ask AI (#307)', 'chatgpt-search': 'ChatGPT search (#307)',
        'claude-web-search': 'Claude web search (#307)'}
BASELINES = ('rules-baseline', 'onesouq-search', 'onesouq-ask-ai', 'chatgpt-search', 'claude-web-search')
CHOSEN = 'A'
T3_FLOOR = 0.40
ALPHA = 0.05


def text_sha256(path: Path) -> str:
    """SHA-256 of a text file with LF line endings, as git stores it, so a Windows checkout with CRLF gives
    the same hash (equal to `git show HEAD:<path> | sha256sum`)."""
    import hashlib
    return hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def _round(x: float) -> float:
    return round(x, 3)


def read_grades(path: Path) -> dict[tuple[str, str], dict]:
    """(arm, request id) -> the final combined grade (#309: g1 and g2, tie-break where they disagreed)."""
    data = json.loads(path.read_text(encoding='utf-8'))
    out = {}
    for row in data['rows']:
        a = row['answer']
        arm = a['design'] if a['system'] == 'techscout' else a['system']
        out[(arm, a['request_id'])] = row['final']
    return out


def read_records(path: Path) -> dict[tuple[str, str], dict]:
    return {(line['arm'], line['id']): line['record'] for line in lc.read_records(path)}


def is_pass(grade: dict | None) -> bool:
    """An answer never captured or never graded is a non-PASS (both pre-registrations)."""
    return bool(grade) and grade['verdict'] == 'PASS'


# ---------------------------------------------------------------- #381: accept or review -----------

def accept_review(records: dict, grades: dict, ids=HOLDOUT) -> dict:
    out = {}
    for design in DESIGNS:
        rows = []
        for rid in ids:
            verdict, reasons = classify(records[(design, rid)])
            g = grades.get((design, rid))
            rows.append(dict(request_id=rid, rule=verdict, reasons=reasons,
                             grade=g['verdict'] if g else None, misleading=bool(g and g['misleading'])))
        accepts = [r for r in rows if r['rule'] == ACCEPT]
        bad = [r['request_id'] for r in accepts if r['grade'] != 'PASS' and (r['grade'] == 'FAIL' or r['misleading'])]
        out[design] = dict(answers=rows, accept=len(accepts), review=len(rows) - len(accepts),
                           accept_ids=[r['request_id'] for r in accepts],
                           accept_by_grade={v: sum(r['grade'] == v for r in accepts) for v in ('PASS', 'PARTIAL', 'FAIL')},
                           accept_fail_or_misleading=bad)
    return out


# ---------------------------------------------------------------- #381: the threshold --------------

def best_baseline(grades: dict) -> dict:
    """Highest holdout-20 PASS count among the baselines; every arm tied at the top is kept (tie rule).
    Its point rate for T2 is the higher of PASS/20 and PASS/answers graded, so an arm with missing
    captures is never made to look weaker than its graded answers show."""
    counts = {arm: sum(is_pass(grades.get((arm, rid))) for rid in HOLDOUT) for arm in BASELINES}
    top = max(counts.values())
    tied = [arm for arm in BASELINES if counts[arm] == top]
    rates = {}
    for arm in tied:
        graded = sum((arm, rid) in grades for rid in HOLDOUT)
        rates[arm] = max(top / 20, top / graded if graded else 0.0)
    return dict(pass_counts=counts, top=top, tied=tied, rate=max(rates.values()), rate_by_arm=rates)


def threshold(grades: dict, ar: dict, base: dict) -> dict:
    out = {}
    for design in DESIGNS:
        passes = sum(is_pass(grades.get((design, rid))) for rid in HOLDOUT)
        misleading = [rid for rid in HOLDOUT if (grades.get((design, rid)) or {}).get('misleading')]
        lo, hi = lc.wilson(passes, 20)
        mlo, mhi = lc.wilson(len(misleading), 20)
        t1 = not misleading
        t2 = lo > base['rate']
        t3 = lo >= T3_FLOOR
        t4 = not ar[design]['accept_fail_or_misleading']
        out[design] = dict(passes=passes, wilson=[_round(lo), _round(hi)], misleading=misleading,
                           misleading_wilson=[_round(mlo), _round(mhi)],
                           T1=t1, T2=t2, T3=t3, T4=t4, meets=all((t1, t2, t3, t4)))
    return out


# ---------------------------------------------------------------- #384 live check on accept answers --

def live_wrong_accept(records: dict, ar: dict) -> dict:
    """Live-check offers that the rule classifies accept: the first offer of an accept answer (the rule
    reads offers[0]). Every other sampled best offer of an accept answer is reported as context."""
    sample = json.loads((LIVE / 'sample.json').read_text(encoding='utf-8'))['sample']
    with (LIVE / 'outcomes.csv').open(encoding='utf-8', newline='') as fh:
        outcomes = {row['check_id']: row for row in csv.DictReader(fh)}
    out = {}
    for design in DESIGNS:
        accept_ids = set(ar[design]['accept_ids'])
        first, other, unchecked = [], [], []
        for s in sample:
            if s['design'] != design or s['request_id'] not in accept_ids:
                continue
            row = outcomes.get(s['check_id'])
            if row is None or row.get('primary_outcome') not in lc.OUTCOMES:   # e.g. 'could not check'
                unchecked.append(s['check_id'])
                continue
            item = dict(check_id=s['check_id'], request_id=s['request_id'], offer_index=s['offer_index'],
                        outcome=row['primary_outcome'], price_outcome=row['price_outcome'])
            (first if s['offer_index'] == 0 else other).append(item)
        wrong = [i for i in first if i['outcome'] != 'correct']
        lo, hi = lc.wilson(len(wrong), len(first))
        out[design] = dict(first_offers_checked=len(first), wrong=[i['check_id'] for i in wrong],
                           wilson=[_round(lo), _round(hi)], first_offers=first, other_best_offers=other,
                           other_wrong=[i['check_id'] for i in other if i['outcome'] != 'correct'],
                           not_checked=unchecked)
    pooled_first = sum(out[d]['first_offers_checked'] for d in DESIGNS)
    pooled_wrong = sum(len(out[d]['wrong']) for d in DESIGNS)
    lo, hi = lc.wilson(pooled_wrong, pooled_first)
    all_best = sum(out[d]['first_offers_checked'] + len(out[d]['other_best_offers']) for d in DESIGNS)
    all_wrong = sum(len(out[d]['wrong']) + len(out[d]['other_wrong']) for d in DESIGNS)
    blo, bhi = lc.wilson(all_wrong, all_best)
    out['pooled'] = dict(first_offers_checked=pooled_first, wrong=pooled_wrong, wilson=[_round(lo), _round(hi)],
                         any_best_offer_checked=all_best, any_best_offer_wrong=all_wrong,
                         any_best_offer_wilson=[_round(blo), _round(bhi)])
    return out


# ---------------------------------------------------------------- #384 task-level comparison -------

def arm_table(grades: dict, ids=HOLDOUT) -> dict:
    out = {}
    for arm in ARMS:
        gs = [grades.get((arm, rid)) for rid in ids]
        graded = [g for g in gs if g]
        counts = {v: sum(g['verdict'] == v for g in graded) for v in ('PASS', 'PARTIAL', 'FAIL')}
        misleading = sum(bool(g['misleading']) for g in graded)
        not_captured = [rid for rid, g in zip(ids, gs) if not g]
        lo, hi = lc.wilson(counts['PASS'], len(ids))
        row = dict(label=ARMS[arm], attempted=len(ids), graded=len(graded), not_captured=not_captured,
                   **counts, misleading=misleading, failures=len(ids) - counts['PASS'],
                   pass_rate=_round(counts['PASS'] / len(ids)), wilson=[_round(lo), _round(hi)])
        if not_captured:
            glo, ghi = lc.wilson(counts['PASS'], len(graded))
            row['over_graded'] = dict(pass_rate=_round(counts['PASS'] / len(graded)), wilson=[_round(glo), _round(ghi)])
        out[arm] = row
    return out


def paired(grades: dict, design: str, baseline: str) -> dict:
    d = [is_pass(grades.get((design, rid))) for rid in HOLDOUT]
    b = [is_pass(grades.get((baseline, rid))) for rid in HOLDOUT]
    disc_b = sum(x and not y for x, y in zip(d, b))
    disc_c = sum(y and not x for x, y in zip(d, b))
    p = lc.mcnemar_exact(disc_b, disc_c)
    point, lo, hi = lc.paired_bootstrap(d, b)
    out = dict(design=design, baseline=baseline, n=20, b=disc_b, c=disc_c, mcnemar_p=p,
               bootstrap=dict(diff=_round(point), lo=_round(lo), hi=_round(hi), reps=lc.BOOTSTRAP_REPS, seed=lc.SEED),
               supported=p < ALPHA and lo > 0)
    # Sensitivity for an arm with missing captures: the same tests on the requests it answered only.
    have = [i for i, rid in enumerate(HOLDOUT) if (baseline, rid) in grades]
    if len(have) < 20:
        dd, bb = [d[i] for i in have], [b[i] for i in have]
        sb = sum(x and not y for x, y in zip(dd, bb))
        sc = sum(y and not x for x, y in zip(dd, bb))
        sp = lc.mcnemar_exact(sb, sc)
        spoint, slo, shi = lc.paired_bootstrap(dd, bb)
        out['answered_only'] = dict(n=len(have), b=sb, c=sc, mcnemar_p=sp,
                                    bootstrap=dict(diff=_round(spoint), lo=_round(slo), hi=_round(shi)),
                                    supported=sp < ALPHA and slo > 0)
    return out


# ---------------------------------------------------------------- all of it -------------------------

def compute() -> dict:
    grades = read_grades(GRADES)
    records = read_records(RECORDS)
    ar = accept_review(records, grades)
    base = best_baseline(grades)
    th = threshold(grades, ar, base)
    live = live_wrong_accept(records, ar)
    # Pass 2 (repeat for consistency, not fresh): context only, never the verdict.
    g2, r2 = read_grades(PASS2_GRADES), read_records(PASS2_RECORDS)
    ar2 = accept_review(r2, g2)
    th2 = threshold(g2, ar2, base)
    pairs = [paired(grades, CHOSEN, arm) for arm in base['tied']]
    context_pairs = [paired(grades, 'C', arm) for arm in base['tied']]
    return dict(
        sources=dict(records=str(RECORDS.relative_to(ROOT)).replace('\\', '/'),
                     grades=str(GRADES.relative_to(ROOT)).replace('\\', '/'),
                     live_check=str(LIVE.relative_to(ROOT)).replace('\\', '/'),
                     records_sha256=lc.sha256(RECORDS), grades_sha256=text_sha256(GRADES)),
        best_baseline=base,
        threshold=th,
        accept_review={d: {k: v for k, v in ar[d].items()} for d in DESIGNS},
        live_wrong_accept=live,
        pass2_context=dict(threshold=th2, accept_review={d: dict(accept=ar2[d]['accept'], review=ar2[d]['review'],
                                                                 accept_ids=ar2[d]['accept_ids'],
                                                                 accept_fail_or_misleading=ar2[d]['accept_fail_or_misleading'])
                                                         for d in DESIGNS}),
        task_level=dict(holdout20=arm_table(grades), eval20_contaminated=arm_table(grades, EVAL20)),
        paired=pairs,
        paired_context_C=context_pairs,
        claim_supported=all(p['supported'] for p in pairs),
    )


def _yn(ok: bool) -> str:
    return 'pass' if ok else '**fail**'


def _ci(w) -> str:
    return f'{w[0]:.2f}-{w[1]:.2f}'


def markdown(r: dict) -> str:
    base, th, ar, live = r['best_baseline'], r['threshold'], r['accept_review'], r['live_wrong_accept']
    L = ['# #381 threshold and #384 task-level comparison on holdout-20',
         '',
         'Generated by [`eval/apply_381_384.py`](../../../../../eval/apply_381_384.py) from committed files only '
         f"(records sha256 `{r['sources']['records_sha256'][:12]}…`, grades sha256 `{r['sources']['grades_sha256'][:12]}…`). "
         'Rules: [threshold](../../../../../docs/evaluation/pass-threshold.md) (#381) and '
         '[live-check protocol](../live-check/README.md) (#384, Amendment 1). Grades: the #309 final combined grade of '
         'the scored pass 1. Nothing was tuned or re-run.',
         '',
         '## #381 threshold (pass 1, holdout-20)',
         '',
         f"Best baseline by holdout-20 PASS: {base['top']} PASS, tied between "
         + ', '.join(f"{ARMS[a]} ({base['rate_by_arm'][a]:.3f})" for a in base['tied'])
         + f"; T2 uses the higher rate, {base['rate']:.3f}.",
         '',
         '| | Condition | A | C |', '|---|---|---|---|']
    a, c = th['A'], th['C']
    L.append(f"| T1 | 0 misleading of 20 | {len(a['misleading'])} ({', '.join(a['misleading']) or '-'}): {_yn(a['T1'])} "
             f"| {len(c['misleading'])} ({', '.join(c['misleading']) or '-'}): {_yn(c['T1'])} |")
    L.append(f"| T2 | Wilson lower bound > {base['rate']:.3f} | {a['wilson'][0]:.3f}: {_yn(a['T2'])} | {c['wilson'][0]:.3f}: {_yn(c['T2'])} |")
    L.append(f"| T3 | Wilson lower bound ≥ 0.40 | {a['wilson'][0]:.3f}: {_yn(a['T3'])} | {c['wilson'][0]:.3f}: {_yn(c['T3'])} |")
    L.append(f"| T4 | 0 accept answers graded FAIL or misleading | {len(ar['A']['accept_fail_or_misleading'])} of {ar['A']['accept']}: {_yn(a['T4'])} "
             f"| {len(ar['C']['accept_fail_or_misleading'])} of {ar['C']['accept']} ({', '.join(ar['C']['accept_fail_or_misleading']) or '-'}): {_yn(c['T4'])} |")
    L.append(f"| | **Meets the threshold** | **{'yes' if a['meets'] else 'no'}** | **{'yes' if c['meets'] else 'no'}** |")
    L += ['', f"PASS: A {a['passes']}/20 (Wilson {_ci(a['wilson'])}), C {c['passes']}/20 ({_ci(c['wilson'])}). "
          f"Misleading rate: A {_ci(a['misleading_wilson'])}, C {_ci(c['misleading_wilson'])}.", '',
          '## Accept or review (`classify()` on the published run results)', '',
          '| Design | Accept | Review | Accept answers | Accept graded PASS / PARTIAL / FAIL | Accept FAIL or misleading |',
          '|---|---:|---:|---|---|---|']
    for d in DESIGNS:
        x = ar[d]
        g = x['accept_by_grade']
        L.append(f"| {d} | {x['accept']} | {x['review']} | {', '.join(x['accept_ids'])} | {g['PASS']} / {g['PARTIAL']} / {g['FAIL']} "
                 f"| {', '.join(x['accept_fail_or_misleading']) or 'none'} |")
    L += ['', 'Review reasons per answer:', '', '| Request | A | C |', '|---|---|---|']
    for i, rid in enumerate(HOLDOUT):
        cells = []
        for d in DESIGNS:
            row = ar[d]['answers'][i]
            cells.append(f"{row['rule']} ({row['grade']}{', misleading' if row['misleading'] else ''})"
                         + (f": {'; '.join(row['reasons'][:2])}" if row['reasons'] else ''))
        L.append(f'| {rid} | ' + ' | '.join(c.replace('|', '/') for c in cells) + ' |')
    L += ['', '## Live check of accept answers (#384)', '',
          'Offers the rule classifies accept are the first offer of an accept answer. The live-check sample '
          'holds only best-tier offers; offers it did not sample are not checked.', '',
          '| Design | Accept first offers checked live | Wrong | Wrong-accept rate (Wilson 95%) | Other sampled best offers of accept answers, wrong |',
          '|---|---:|---|---|---|']
    for d in DESIGNS:
        x = live[d]
        L.append(f"| {d} | {x['first_offers_checked']} | {', '.join(x['wrong']) or 'none'} | "
                 f"{len(x['wrong'])}/{x['first_offers_checked']} ({_ci(x['wilson'])}) | "
                 f"{len(x['other_wrong'])} of {len(x['other_best_offers'])}{(' (' + ', '.join(x['other_wrong']) + ')') if x['other_wrong'] else ''} |")
    p = live['pooled']
    L.append(f"| Both | {p['first_offers_checked']} | {p['wrong']} | {p['wrong']}/{p['first_offers_checked']} ({_ci(p['wilson'])}) | "
             f"{p['any_best_offer_wrong'] - p['wrong']} of {p['any_best_offer_checked'] - p['first_offers_checked']} |")
    L += ['', f"Any sampled best-tier offer of an accept answer (first or not): {p['any_best_offer_wrong']} wrong of "
          f"{p['any_best_offer_checked']} checked (Wilson {_ci(p['any_best_offer_wilson'])}). "
          + '; '.join(f"{d}: not checkable {', '.join(live[d]['not_checked'])}" for d in DESIGNS if live[d]['not_checked'])]
    L += ['', '## #384 task-level comparison (holdout-20)', '',
          'Per arm over 20 attempted: a request that was not captured counts as a non-PASS (protocol section 5).', '',
          '| Arm | Attempted | Graded | PASS (success) | PARTIAL | FAIL | Misleading | Not PASS (failure) | PASS rate | Wilson 95% |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for arm, x in r['task_level']['holdout20'].items():
        L.append(f"| {x['label']} | {x['attempted']} | {x['graded']} | {x['PASS']} | {x['PARTIAL']} | {x['FAIL']} | {x['misleading']} "
                 f"| {x['failures']} | {x['pass_rate']:.2f} | {_ci(x['wilson'])} |")
    for arm, x in r['task_level']['holdout20'].items():
        if x['not_captured']:
            L += ['', f"**{x['label']}: fewer than 20 answered.** {x['graded']} of 20 captured; "
                  f"{', '.join(x['not_captured'])} not captured (the site's daily AI limit). Over the {x['graded']} answered: "
                  f"PASS rate {x['over_graded']['pass_rate']:.3f}, Wilson {_ci(x['over_graded']['wilson'])}."]
    L += ['', '### Paired test: A against the best baseline', '',
          'Exact McNemar (primary) and paired bootstrap, 10,000 resamples, seed 384 (secondary). b = A PASS and '
          'baseline not; c = baseline PASS and A not. Tie rule: the claim must hold against every tied arm.', '',
          '| Baseline | n | b | c | McNemar p | Bootstrap diff (95% CI) | p < 0.05 and lower > 0 |', '|---|---:|---:|---:|---:|---|---|']
    for q in r['paired']:
        bs = q['bootstrap']
        L.append(f"| {ARMS[q['baseline']]} | {q['n']} | {q['b']} | {q['c']} | {q['mcnemar_p']:.2e} | "
                 f"{bs['diff']:+.2f} ({bs['lo']:+.2f} to {bs['hi']:+.2f}) | {'yes' if q['supported'] else 'no'} |")
        if 'answered_only' in q:
            s = q['answered_only']
            L.append(f"| {ARMS[q['baseline']]}, answered requests only | {s['n']} | {s['b']} | {s['c']} | {s['mcnemar_p']:.2e} | "
                     f"{s['bootstrap']['diff']:+.2f} ({s['bootstrap']['lo']:+.2f} to {s['bootstrap']['hi']:+.2f}) | {'yes' if s['supported'] else 'no'} |")
    L += ['', f"**Claim rule:** {'supported' if r['claim_supported'] else 'not supported'} against every tied best baseline.", '',
          'Context, not used for the claim: C against the same arms.', '',
          '| Baseline | b | c | McNemar p | Bootstrap diff (95% CI) |', '|---|---:|---:|---:|---|']
    for q in r['paired_context_C']:
        bs = q['bootstrap']
        L.append(f"| {ARMS[q['baseline']]} | {q['b']} | {q['c']} | {q['mcnemar_p']:.2e} | {bs['diff']:+.2f} ({bs['lo']:+.2f} to {bs['hi']:+.2f}) |")
    L += ['', '## eval-20 (contaminated, secondary)', '',
          'eval-20 was used in #272 and during development. It is reported for context only and is never used '
          'for the threshold or the claim.', '',
          '| Arm | Attempted | PASS | Wilson 95% | Misleading |', '|---|---:|---:|---|---:|']
    for arm, x in r['task_level']['eval20_contaminated'].items():
        L.append(f"| {x['label']} | {x['attempted']} | {x['PASS']} | {_ci(x['wilson'])} | {x['misleading']} |")
    t2 = r['pass2_context']
    L += ['', '## Pass 2 (repeat for consistency, not fresh): context only', '',
          '| Design | PASS | Misleading | T1 | T3 | Accept | Accept FAIL or misleading | T4 |', '|---|---:|---|---|---|---:|---|---|']
    for d in DESIGNS:
        x, y = t2['threshold'][d], t2['accept_review'][d]
        L.append(f"| {d} | {x['passes']} | {', '.join(x['misleading']) or '-'} | {_yn(x['T1'])} | {_yn(x['T3'])} | "
                 f"{y['accept']} | {', '.join(y['accept_fail_or_misleading']) or 'none'} | {_yn(x['T4'])} |")
    return '\n'.join(L) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', help='write results.json and results.md here')
    ap.add_argument('--check', help='recompute and compare with results.json in this folder')
    args = ap.parse_args(argv)
    r = compute()
    if args.check:
        saved = json.loads((Path(args.check) / 'results.json').read_text(encoding='utf-8'))
        fresh = json.loads(json.dumps(r))
        if saved != fresh:
            print('results.json differs from a fresh computation', file=sys.stderr)
            return 1
        print('results.json matches a fresh computation')
        return 0
    md = markdown(r)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'results.json').write_text(json.dumps(r, ensure_ascii=False, indent=1) + '\n', encoding='utf-8',
                                          newline='\n')
        (out / 'results.md').write_text(md, encoding='utf-8', newline='\n')
    else:
        sys.stdout.reconfigure(encoding='utf-8')
        print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
