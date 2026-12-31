"""#388 (criterion 8): latency, usage and cost per successful task from the committed run records.

    python eval/constraint_388.py --out results/3-cost-and-speed/data/cost

Reads the full run reports (`*.jsonl.gz`) and the graded verdicts of three committed evaluations and writes,
per evaluation, request set, model and design:

- latency: median, p90 (nearest rank) and max seconds, and runs over 60, 90 and 120 s;
- usage: model calls (and failed ones), input and output tokens, retailer requests, page opens (the `open` and
  `read` tools) and the opens that the shop refused with RATE_LIMITED (other open errors are counted too);
- cost: settled and uncertain spend from each run's ledger job, kept apart, and **USD per PASS = all spend of
  every run in the group, including FAIL, PARTIAL, timed-out and fallback runs, divided by the PASS count**.
  The settled figure divides settled spend only; the upper figure adds the uncertain spend. With no PASS the
  value is null, never zero.

It also measures the run-to-run spread between the two passes on holdout-20 (#289 pass 1 and the #308 repeat)
for #394's reproduction tolerance, and the marginal cost of each extra PASS when one design is chosen over the
other. The analysis makes no network call and uses no model; money is Decimal throughout.

Sources (paths relative to the repository root):

- `289-pass1`: #289, Sol 6.2 designs A and C on eval-20 (contaminated, context only) and holdout-20, graded
  blind in #460.
- `308-pass2`: the #308 repeat of A and C on holdout-20 at the same lock, graded blind with the same settings.
- `272`: #272, designs A, B and C with Sol 6.2 and Sonnet 5.5 on eval-20 at an earlier commit, graded by a
  grader agent with an earlier rubric. Context for how the constraint looked before catalogue-first search.
"""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

E289 = 'results/2-first-engine-test/data'
E272 = 'results/1-choosing-a-design/data'
SOURCES = {
    '289-pass1': dict(records=[f'{E289}/runs/sol62.jsonl.gz'], grades=f'{E289}/grades/grades.json',
                      grade_format='blind', lock=f'{E289}/runs/run-lock.json',
                      note='#289 scored run, 30 Nov 2026, graded blind in #460'),
    '308-pass2': dict(records=[f'{E289}/extra-checks/second-run/runs/sol62.jsonl.gz'],
                      grades=f'{E289}/extra-checks/second-run/grades/grades.json', grade_format='blind',
                      lock=f'{E289}/runs/run-lock.json',
                      note='#308 repeat at the #289 lock, holdout-20 only, graded blind with the #460 settings'),
    '272': dict(records=[f'{E272}/runs/sol62.jsonl.gz', f'{E272}/runs/sonnet55.jsonl.gz'],
                grades=f'{E272}/first-grading/grades.json', grade_format='272', lock=f'{E272}/runs/run-lock.json',
                note='#272, 28-29 Nov 2026, earlier commit and rubric, eval-20 graded by a grader agent'),
}
PAGE_TOOLS = ('open', 'read')
EXPOSURE_S = (45, 50, 55, 60)
EXPOSURE_USD = ('0.05', '0.06', '0.08', '0.10', '0.15')
THRESHOLDS_S = (60, 90, 120)
Q = Decimal('0.0001')


# ---------------------------------------------------------------- per run

def request_set(request_id: str) -> str:
    if request_id.startswith('E'):
        return 'eval-20'
    if request_id.startswith('H'):
        return 'holdout-20'
    if request_id.startswith('D'):
        return 'development'
    return 'other'


def run_metrics(line: dict) -> dict:
    """One run's latency, usage and spend from its full report (the `record` of a records line)."""
    r = line['record']
    calls = r.get('model_calls') or []
    tokens_in = tokens_out = 0
    failed_calls = 0
    for m in calls:
        if m.get('status') != 'completed':
            failed_calls += 1
        t = ((m.get('usage') or {}).get('tokens') or {})
        tokens_in += int(t.get('input_tokens') or 0)
        tokens_out += int(t.get('output_tokens') or 0)
    # Page fetches: `open` (a product page) and `read` (a shop page for its terms or details).
    opens = [t for t in r.get('tool_calls') or [] if t.get('tool') in PAGE_TOOLS]
    open_errors = Counter(f"{t['tool']}:{t['error']}" for t in opens if t.get('error'))
    spend = r.get('spend') or {}
    settled = spend.get('settled_usd')
    uncertain = spend.get('uncertain_usd')
    return dict(
        model=line['model'], arm=line['arm'], id=line['id'], set=request_set(line['id']),
        run_id=r.get('run_id'), status=r.get('status'), fallback=bool(r.get('fallback')),
        seconds=float(r['seconds']) if r.get('seconds') is not None else None,
        model_calls=len(calls), failed_model_calls=failed_calls,
        input_tokens=tokens_in, output_tokens=tokens_out,
        retailer_requests=r.get('retailer_requests'),
        opens=len(opens), opens_ok=sum(1 for t in opens if t.get('ok')),
        opens_rate_limited=sum(1 for t in opens if t.get('error') == 'RATE_LIMITED'),
        open_errors=dict(sorted(open_errors.items())),
        # Unknown spend stays None (shown as unknown), never 0.
        settled_usd=str(Decimal(str(settled))) if settled is not None else None,
        uncertain_usd=str(Decimal(str(uncertain))) if uncertain is not None else None,
    )


def load_records(paths: list[Path]) -> list[dict]:
    out = []
    for p in paths:
        with gzip.open(p, 'rt', encoding='utf-8') as fh:
            out.extend(json.loads(line) for line in fh if line.strip())
    return out


def load_verdicts(path: Path, fmt: str) -> dict[tuple[str, str, str], str]:
    """(model, design, request id) -> PASS / PARTIAL / FAIL."""
    data = json.loads(path.read_text(encoding='utf-8'))
    out: dict[tuple[str, str, str], str] = {}

    def put(key, verdict):
        if key in out:
            raise ValueError(f'two grades for {key}')
        out[key] = verdict

    if fmt == 'blind':
        for row in data['rows']:
            a = row['answer']
            if a.get('system') == 'techscout' and row.get('final'):
                put((a['model'], a['design'], a['request_id']), row['final']['verdict'])
    elif fmt == '272':
        for row in data:
            if row.get('design') and row.get('verdict'):
                put((row['model'], row['design'], row['id']), row['verdict'])
    else:
        raise ValueError(f'unknown grade format {fmt}')
    return out


# ---------------------------------------------------------------- per group

def p_nearest(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile: the smallest value with at least q of the values at or below it."""
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def dsum(values) -> Decimal:
    return sum((Decimal(v) for v in values), Decimal(0))


def per_pass(total: Decimal, passes: int) -> str | None:
    return str((total / passes).quantize(Q)) if passes else None


def summarize(runs: list[dict]) -> dict:
    """Totals for one group of runs, each carrying its verdict (None when ungraded)."""
    n = len(runs)
    secs = [r['seconds'] for r in runs if r['seconds'] is not None]
    verdicts = Counter(r['verdict'] or 'ungraded' for r in runs)
    passes = verdicts.get('PASS', 0)
    settled_known = [r['settled_usd'] for r in runs if r['settled_usd'] is not None]
    uncertain_known = [r['uncertain_usd'] for r in runs if r['uncertain_usd'] is not None]
    settled = dsum(settled_known)
    uncertain = dsum(uncertain_known)
    spend_unknown = n - len(settled_known)
    opens = sum(r['opens'] for r in runs)
    rl = sum(r['opens_rate_limited'] for r in runs)
    open_errors: Counter = Counter()
    for r in runs:
        open_errors.update(r['open_errors'])
    rr = [r['retailer_requests'] for r in runs if r['retailer_requests'] is not None]
    return dict(
        runs=n,
        verdicts=dict(sorted(verdicts.items())), passes=passes,
        statuses=dict(sorted(Counter(r['status'] for r in runs).items())),
        fallback_runs=sum(r['fallback'] for r in runs),
        latency=dict(
            median_s=round(statistics.median(secs), 1) if secs else None,
            p90_s=round(p_nearest(secs, 0.9), 1) if secs else None,
            max_s=round(max(secs), 1) if secs else None,
            over={str(t): sum(1 for s in secs if s > t) for t in THRESHOLDS_S},
        ),
        model_calls=sum(r['model_calls'] for r in runs),
        failed_model_calls=sum(r['failed_model_calls'] for r in runs),
        model_calls_per_run=round(sum(r['model_calls'] for r in runs) / n, 2) if n else None,
        input_tokens=sum(r['input_tokens'] for r in runs),
        output_tokens=sum(r['output_tokens'] for r in runs),
        tokens_per_run=round(sum(r['input_tokens'] + r['output_tokens'] for r in runs) / n) if n else None,
        retailer_requests=sum(rr),
        retailer_requests_median=statistics.median(rr) if rr else None,
        opens=opens,
        opens_rate_limited=rl,
        opens_rate_limited_share=round(rl / opens, 3) if opens else None,
        runs_with_rate_limited_open=sum(1 for r in runs if r['opens_rate_limited']),
        open_errors=dict(sorted(open_errors.items())),
        spend=dict(
            settled_usd=str(settled), uncertain_usd=str(uncertain), runs_spend_unknown=spend_unknown,
            runs_with_uncertain=sum(1 for v in uncertain_known if Decimal(v) != 0),
            settled_per_run=str((settled / len(settled_known)).quantize(Q)) if settled_known else None,
            usd_per_pass_settled=per_pass(settled, passes) if not spend_unknown else None,
            usd_per_pass_upper=per_pass(settled + uncertain, passes) if not spend_unknown else None,
            spend_of_non_pass_runs=str(dsum(r['settled_usd'] for r in runs
                                            if r['verdict'] != 'PASS' and r['settled_usd'] is not None)),
        ),
    )


def attach_verdicts(metrics: list[dict], verdicts: dict) -> list[dict]:
    out = []
    for m in metrics:
        out.append(dict(m, verdict=verdicts.get((m['model'], m['arm'], m['id']))))
    return out


def groups(source: str, runs: list[dict]) -> dict[str, dict]:
    keys = sorted({(r['set'], r['model'], r['arm']) for r in runs})
    return {f'{source} | {s} | {m} | {a}': dict(source=source, set=s, model=m, arm=a,
                                                **summarize([r for r in runs if (r['set'], r['model'], r['arm']) == (s, m, a)]))
            for s, m, a in keys}


# ---------------------------------------------------------------- spread and choice

def spread(p1: list[dict], p2: list[dict], design: str, model: str = 'sol62', rset: str = 'holdout-20') -> dict:
    """Run-to-run spread for one design between two passes over the same requests."""
    a = {r['id']: r for r in p1 if (r['arm'], r['model'], r['set']) == (design, model, rset)}
    b = {r['id']: r for r in p2 if (r['arm'], r['model'], r['set']) == (design, model, rset)}
    ids = sorted(set(a) & set(b))
    s1 = summarize([a[i] for i in ids])
    s2 = summarize([b[i] for i in ids])
    dsec = [abs(a[i]['seconds'] - b[i]['seconds']) for i in ids
            if a[i]['seconds'] is not None and b[i]['seconds'] is not None]
    dusd = [abs(Decimal(a[i]['settled_usd']) - Decimal(b[i]['settled_usd'])) for i in ids
            if a[i]['settled_usd'] is not None and b[i]['settled_usd'] is not None]
    changed = {i: f'{a[i]["verdict"]} -> {b[i]["verdict"]}' for i in ids if a[i]['verdict'] != b[i]['verdict']}
    sp1, sp2 = Decimal(s1['spend']['settled_usd']), Decimal(s2['spend']['settled_usd'])
    return dict(
        design=design, model=model, set=rset, paired_requests=len(ids),
        passes=[s1['passes'], s2['passes']], pass_diff=abs(s1['passes'] - s2['passes']),
        settled_usd=[str(sp1), str(sp2)], settled_diff=str(abs(sp1 - sp2)),
        settled_diff_share=round(float(abs(sp1 - sp2) / min(sp1, sp2)), 3) if min(sp1, sp2) else None,
        median_s=[s1['latency']['median_s'], s2['latency']['median_s']],
        p90_s=[s1['latency']['p90_s'], s2['latency']['p90_s']],
        median_diff_s=round(abs(s1['latency']['median_s'] - s2['latency']['median_s']), 1)
        if s1['latency']['median_s'] is not None and s2['latency']['median_s'] is not None else None,
        per_request_abs_seconds=dict(median=round(statistics.median(dsec), 1) if dsec else None,
                                     max=round(max(dsec), 1) if dsec else None),
        per_request_abs_usd=dict(median=str(statistics.median(dusd).quantize(Q)) if dusd else None,
                                 max=str(max(dusd).quantize(Q)) if dusd else None),
        verdict_changed=len(changed), pass_flipped=sum(1 for i in ids if (a[i]['verdict'] == 'PASS') != (b[i]['verdict'] == 'PASS')),
        changes=changed,
    )


def marginal(first: dict, second: dict) -> dict:
    """Cost of choosing `first` over `second` per extra PASS (settled spend, same requests)."""
    ds = Decimal(first['spend']['settled_usd']) - Decimal(second['spend']['settled_usd'])
    dp = first['passes'] - second['passes']
    return dict(extra_usd=str(ds), extra_passes=dp,
                usd_per_extra_pass=str((ds / dp).quantize(Q)) if dp > 0 else None)


def exposure(runs: list[dict], seconds=EXPOSURE_S, caps=EXPOSURE_USD) -> dict:
    """How many runs, and how many PASSes, went past each latency limit and each per-run spend cap.

    Observed only: a run that met such a limit would have stopped earlier and its answer might differ.
    """
    def count(pred):
        hit = [r for r in runs if pred(r)]
        return dict(runs=len(hit), passes=sum(1 for r in hit if r['verdict'] == 'PASS'))
    return dict(
        runs=len(runs), passes=sum(1 for r in runs if r['verdict'] == 'PASS'),
        over_seconds={str(t): count(lambda r, t=t: r['seconds'] is not None and r['seconds'] > t) for t in seconds},
        over_usd={c: count(lambda r, c=c: r['settled_usd'] is not None and Decimal(r['settled_usd']) > Decimal(c))
                  for c in caps},
    )


# ---------------------------------------------------------------- build

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lock_meta(path: Path) -> dict:
    lock = json.loads(path.read_text(encoding='utf-8'))
    return dict(candidate_commit=lock.get('candidate_commit'), locked_at=lock.get('locked_at'),
                limits=lock.get('limits'), prompts=lock.get('prompts'),
                models={k: {f: v.get(f) for f in ('model', 'serving_provider', 'effort', 'rates', 'fallback')}
                        for k, v in (lock.get('models') or {}).items()})


def build(root: Path = ROOT) -> tuple[dict, list[dict]]:
    all_runs: list[dict] = []
    data: dict = dict(sources={}, groups={})
    by_source: dict[str, list[dict]] = {}
    for name, src in SOURCES.items():
        metrics = [run_metrics(line) for line in load_records([root / p for p in src['records']])]
        runs = attach_verdicts(metrics, load_verdicts(root / src['grades'], src['grade_format']))
        for r in runs:
            r['source'] = name
        by_source[name] = runs
        all_runs.extend(runs)
        data['sources'][name] = dict(
            note=src['note'],
            inputs={p: sha256(root / p) for p in src['records'] + [src['grades'], src['lock']]},
            lock=lock_meta(root / src['lock']),
            ungraded_runs=sum(1 for r in runs if r['verdict'] is None),
        )
        data['groups'].update(groups(name, runs))

    p1, p2 = by_source['289-pass1'], by_source['308-pass2']
    data['spread'] = {d: spread(p1, p2, d) for d in ('A', 'C')}
    both = {d: summarize([r for r in p1 + p2 if (r['arm'], r['set']) == (d, 'holdout-20')]) for d in ('A', 'C')}
    data['holdout_both_passes'] = both
    data['exposure'] = {d: exposure([r for r in p1 + p2 if (r['arm'], r['set']) == (d, 'holdout-20')])
                        for d in ('A', 'C')}
    data['choice'] = dict(
        a_over_c_holdout_both=marginal(both['A'], both['C']),
        a_over_c_holdout_pass1=marginal(data['groups']['289-pass1 | holdout-20 | sol62 | A'],
                                        data['groups']['289-pass1 | holdout-20 | sol62 | C']),
        a_over_c_holdout_pass2=marginal(data['groups']['308-pass2 | holdout-20 | sol62 | A'],
                                        data['groups']['308-pass2 | holdout-20 | sol62 | C']),
    )
    return data, all_runs


# ---------------------------------------------------------------- markdown

def usd(v: str | None, places: int = 3) -> str:
    return 'n/a (no PASS)' if v is None else f'{Decimal(v):.{places}f}'


def markdown(data: dict) -> str:
    g = data['groups']
    md = ['# #388 cost, latency and usage per successful task (committed records)', '',
          'Generated by [`eval/constraint_388.py`](../../../../eval/constraint_388.py) from the committed run '
          'reports and grades. No new runs. Every figure counts **all** runs of the group: FAIL, PARTIAL, '
          'timed-out and fallback runs are in the spend, the call counts and the latency.', '',
          '**USD per PASS** = settled spend of all runs / PASS count. The upper figure adds the uncertain spend '
          '(ledger reservations for calls whose cost was never confirmed). With no PASS it is n/a, never 0. '
          'Latency is the run\'s wall-clock `seconds`; p90 is nearest-rank. Opens are page fetches by the `open` and '
          '`read` tools; rate-limited opens are those the shop refused with `RATE_LIMITED`.', '']

    md += ['## Headline: the chosen design (A) against C on holdout-20', '',
           '| Design | Pass | Runs | PASS | Median s | p90 s | Max s | Model calls/run | Tokens/run | Retailer req. | '
           'Opens (rate-limited) | Settled USD | Uncertain USD | USD/run | **USD per PASS** |',
           '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for d in ('A', 'C'):
        for label, key in (('1 (#289)', f'289-pass1 | holdout-20 | sol62 | {d}'),
                           ('2 (#308)', f'308-pass2 | holdout-20 | sol62 | {d}')):
            md.append(row(d, label, g[key]))
        md.append(row(d, '**both**', data['holdout_both_passes'][d]))
    md.append('')
    c = data['choice']
    md += ['## Where cost changes the recommendation', '',
           'A buys its extra PASSes with more spend per run. The marginal price of each extra PASS when A is chosen '
           'over C (same requests, settled spend):', '',
           '| Holdout-20 | Extra USD for A | Extra PASS for A | USD per extra PASS |', '|---|---:|---:|---:|']
    for label, k in (('pass 1', 'a_over_c_holdout_pass1'), ('pass 2', 'a_over_c_holdout_pass2'),
                     ('both passes', 'a_over_c_holdout_both')):
        m = c[k]
        md.append(f'| {label} | {usd(m["extra_usd"])} | {m["extra_passes"]} | {usd(m["usd_per_extra_pass"])} |')
    md.append('')

    ex = data['exposure']
    md += ['Runs (and PASSes among them) that went past a latency limit or a per-run spend cap, holdout-20, both '
           'passes, 40 runs per design. **Observed, not counterfactual:** a run that met the limit would have '
           'stopped earlier, and its answer might have changed. The varied-condition runs measure that.', '',
           '| Limit | A runs over (PASS among them) | C runs over (PASS among them) |', '|---|---:|---:|']
    for t in ex['A']['over_seconds']:
        a, c_ = ex['A']['over_seconds'][t], ex['C']['over_seconds'][t]
        md.append(f'| > {t} s | {a["runs"]} ({a["passes"]}) | {c_["runs"]} ({c_["passes"]}) |')
    for cap in ex['A']['over_usd']:
        a, c_ = ex['A']['over_usd'][cap], ex['C']['over_usd'][cap]
        md.append(f'| > USD {cap} per run | {a["runs"]} ({a["passes"]}) | {c_["runs"]} ({c_["passes"]}) |')
    md.append('')

    md += ['## Run-to-run spread between the two passes (for #394)', '',
           'Same code, prompts, model route and catalogue snapshot; live pages read about 6.5 h apart; each answer '
           'graded once per grader, so scout variation and grader noise are mixed.', '',
           '| Design | PASS p1 / p2 | Verdicts changed | PASS flipped | Settled USD p1 / p2 (diff) | Median s p1 / p2 | '
           'p90 s p1 / p2 | Per-request abs. diff s (median / max) | Per-request abs. diff USD (median / max) |',
           '|---|---|---:|---:|---|---|---|---|---|']
    for d, s in data['spread'].items():
        md.append(f'| {d} | {s["passes"][0]} / {s["passes"][1]} | {s["verdict_changed"]} of {s["paired_requests"]} | '
                  f'{s["pass_flipped"]} | {usd(s["settled_usd"][0])} / {usd(s["settled_usd"][1])} '
                  f'({usd(s["settled_diff"])}, {s["settled_diff_share"]:.1%}) | {s["median_s"][0]} / {s["median_s"][1]} | '
                  f'{s["p90_s"][0]} / {s["p90_s"][1]} | {s["per_request_abs_seconds"]["median"]} / '
                  f'{s["per_request_abs_seconds"]["max"]} | {usd(s["per_request_abs_usd"]["median"], 4)} / '
                  f'{usd(s["per_request_abs_usd"]["max"], 4)} |')
    md.append('')

    md += ['## All groups', '',
           '| Source | Set | Model | Design | Runs | PASS | Median s | p90 s | Max s | >120 s | Model calls (failed) | '
           'Tokens in / out | Retailer req. | Opens | Rate-limited (share) | Settled USD | Uncertain USD | '
           'USD per PASS (settled / upper) |',
           '|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for k, s in g.items():
        sp, la = s['spend'], s['latency']
        share = f'{s["opens_rate_limited_share"]:.0%}' if s['opens_rate_limited_share'] is not None else '-'
        md.append(f'| {s["source"]} | {s["set"]} | {s["model"]} | {s["arm"]} | {s["runs"]} | {s["passes"]} | '
                  f'{la["median_s"]} | {la["p90_s"]} | {la["max_s"]} | {la["over"]["120"]} | '
                  f'{s["model_calls"]} ({s["failed_model_calls"]}) | {s["input_tokens"]:,} / {s["output_tokens"]:,} | '
                  f'{s["retailer_requests"]} | {s["opens"]} | {s["opens_rate_limited"]} ({share}) | '
                  f'{usd(sp["settled_usd"])} | {usd(sp["uncertain_usd"])} | '
                  f'{usd(sp["usd_per_pass_settled"])} / {usd(sp["usd_per_pass_upper"])} |')
    md.append('')
    md += ['## Sources and inference config', '']
    for name, s in data['sources'].items():
        lk = s['lock']
        md.append(f'- **{name}**: {s["note"]}. Commit `{(lk["candidate_commit"] or "")[:7]}`, locked '
                  f'{lk["locked_at"]}; limits {json.dumps(lk["limits"])}.')
        for m, cfg in lk['models'].items():
            md.append(f'  - {m}: `{cfg["model"]}` via {cfg["serving_provider"]}, effort {cfg["effort"]}, '
                      f'rates per M tokens {json.dumps(cfg["rates"])}, fallback {cfg["fallback"]}.')
        if s['ungraded_runs']:
            md.append(f'  - {s["ungraded_runs"]} runs have no grade.')
    md.append('')
    md.append('Input SHA-256s are in `records-analysis.json` under `sources`.')
    return '\n'.join(md) + '\n'


def row(design: str, label: str, s: dict) -> str:
    sp, la = s['spend'], s['latency']
    return (f'| {design} | {label} | {s["runs"]} | {s["passes"]} | {la["median_s"]} | {la["p90_s"]} | {la["max_s"]} | '
            f'{s["model_calls_per_run"]} | {s["tokens_per_run"]:,} | {s["retailer_requests"]} | '
            f'{s["opens"]} ({s["opens_rate_limited"]}) | {usd(sp["settled_usd"])} | {usd(sp["uncertain_usd"])} | '
            f'{usd(sp["settled_per_run"], 4)} | **{usd(sp["usd_per_pass_settled"])}** |')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', default='results/3-cost-and-speed/data/cost')
    args = ap.parse_args(argv)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    data, runs = build()
    (out / 'records-analysis.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'records-analysis.md').write_text(markdown(data), encoding='utf-8')
    with (out / 'records-runs.jsonl').open('w', encoding='utf-8', newline='\n') as fh:
        for r in runs:
            fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(json.dumps(dict(groups=len(data['groups']), runs=len(runs), out=args.out)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
