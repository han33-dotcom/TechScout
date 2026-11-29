"""Run TechScout designs A and C on WebMall's offline shops, and score the answers.

From the repository root, with WebMall's Docker shops running (see docs/benchmarks.md, "Runbook"):

    python -m eval.webmall.run plan  --tasks <task_sets.json>                    # free: the run order
    python -m eval.webmall.run probe                                             # free: local shop checks
    python -m eval.webmall.run run   --tasks <task_sets.json> --out var/webmall  # paid: ledger buyer jobs
    python -m eval.webmall.run score --tasks <task_sets.json> --out var/webmall  # after every run

``run`` makes paid model calls: each scout run is one buyer job in the shared ledger, exactly as in
``eval/run_scout.py``. It first runs the probe and refuses to start if a shop cannot be read. A finished
run is never repeated, so re-running the command resumes. An interrupted attempt (see ``interrupted_by``)
is not an answer: it is kept as ``<design>/<task>.interrupted.json``, never scored, and run again on
resume. ``--local`` overrides the shop origins (default ``http://localhost:8081`` .. ``8084``, WebMall's
``.env.example``).

The answers in the task file are read only by ``score``, which refuses while any in-scope report is
missing or interrupted (``--allow-missing`` to look at a partial run, clearly labelled, with those
attempts left out and counted).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.scout.catalog import ShopSearch  # noqa: E402
from app.scout.storefronts import WooCommerce  # noqa: E402
from app.scout.web import FetchError  # noqa: E402
from eval.webmall import score as sc  # noqa: E402
from eval.webmall.bridge import BridgeTransport, make_web, routes  # noqa: E402
from eval.webmall.registry import BRIDGE_HOSTS, DEFAULT_LOCAL, webmall_shops  # noqa: E402
from eval.webmall.tasks import SEARCH_GROUPS, load_gold, load_requests  # noqa: E402

ARMS = ('A', 'C')
STORE_SEARCH_PROBE = '/wp-json/wc/store/v1/products?search=x'

# ---- which attempts are answers ------------------------------------------------------------------
# A report is scored as the buyer would have seen it whenever the scout handled the failure itself: model
# timeouts, rate limits, provider outages and malformed or refused replies are retried by the scout and
# then answered or covered by its fallback. Re-running those until they succeed would let luck pick the
# answer. Two kinds of model-call outcome mean the attempt measured the harness instead of the scout:
STOP_RUN = {   # the provider account or the shared ledger refuses every later call until a person acts
    'insufficient_credits': 'the model provider reports insufficient credits',
    'access_denied': 'the model provider refused the key',
    'budget_denied': 'the shared ledger refused a reservation',
}
CALL_ERROR = 'error:'   # a call failed before reaching the model (design C records the ledger or network
                        # exception; the same failure crashes a design A run, which writes no report)


def interrupted_by(report: dict) -> str | None:
    """The model-call status that makes this attempt an interruption instead of an answer, else None."""
    statuses = [str(c.get('status') or '') for c in report.get('model_calls') or []]
    return (next((s for s in statuses if s in STOP_RUN), None)
            or next((s for s in statuses if s.startswith(CALL_ERROR)), None))


def report_path(out: Path, arm: str, task_id: str, *, interrupted: bool = False) -> Path:
    return out / arm / (f'{task_id}.interrupted.json' if interrupted else f'{task_id}.json')


def _load(path: Path) -> dict | None:
    """A report, or None when it is missing or unreadable (cut off mid-write)."""
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return report if isinstance(report, dict) else None


# ---- building one run ------------------------------------------------------------------------
def build(arm: str, providers: dict, bridge: BridgeTransport, cache_dir: Path, *, budgets: dict):
    """Design A (tool loop) or C (team) wired to the WebMall shops only. Same settings as
    eval/run_scout.py: default SafeWeb allowances, listed-price scope."""
    from app.scout.agent import RunConfig, ScoutAgent
    from app.scout.pipeline import ScoutPipeline
    web = make_web(bridge)
    search = ShopSearch(web, webmall_shops(tuple(bridge.routes)), cache_dir=cache_dir)
    if arm == 'A':
        agent = ScoutAgent(providers['loop'], web=web, search=search, budget_factory=budgets.get('A'),
                           config=RunConfig(), scope='listed')
        if 'data_bytes' in providers:
            agent.data_bytes = providers['data_bytes']
        return agent
    if arm == 'C':
        return ScoutPipeline(providers['planner'], providers['verifier'], orchestrator='llm', web=web,
                             search=search, budget_factory=budgets.get('C'), picker='code')
    raise ValueError(f'unknown design {arm}')


def live_providers() -> dict:
    """The same providers and allowances as eval/run_scout.py (model route from var/inference.json or
    TECHSCOUT_INFERENCE_CONFIG)."""
    from app.scout.__main__ import data_allowance, make_provider
    loop = make_provider()
    return dict(loop=loop, data_bytes=data_allowance(loop), planner=make_provider(20_000, 1_200, 22),
                verifier=make_provider(28_000, 1_800, 26))


def ledger_budgets() -> dict:
    """Buyer jobs in the shared ledger: 25 s reservations for A, 30 s for C (as in eval/run_scout.py)."""
    from app.accounting import Ledger
    from app.model_provider import JobBudget

    def factory(seconds):
        def open_job(run_id: str):
            job = Ledger.configured().open_job(run_id, 'buyer')
            return JobBudget(job, seconds=seconds), job
        return open_job
    return {'A': factory(25), 'C': factory(30)}


# ---- probe (free, local) -----------------------------------------------------------------------
def probe(bridge: BridgeTransport) -> list[dict]:
    """Per shop: robots.txt allows the Store API, a listing answers, its currency, search finds a listed
    product by its own name, and the product read works. No model call, no ledger."""
    web = make_web(bridge, min_interval_s=0)
    out = []
    for shop in webmall_shops(tuple(bridge.routes)):
        row = dict(shop_id=shop.shop_id, origin=shop.origin, ok=False)
        try:
            robots = web.robots_for(shop.origin + '/')
            row['robots_allows_store_api'] = robots.allows(shop.origin + STORE_SEARCH_PROBE)
            woo = WooCommerce(web, shop)
            listing, _ = woo.catalog_page(1, per_page=1)
            row['listing'] = bool(listing)
            if listing:
                first = listing[0]
                row['currency'] = (first.get('prices') or {}).get('currency_code')
                row['permalink_rewritten'] = str(first.get('permalink', '')).startswith(shop.origin + '/')
                words = ' '.join(str(first.get('name', '')).split()[:3])
                hits = woo.search(words, limit=10)
                row['search_finds_listed_product'] = any(h.url == first.get('permalink') for h in hits)
                product = woo.product(first['permalink'])
                row['product_read'] = product.variants[0].price is not None if product.variants else False
            row['ok'] = all(row.get(k) for k in ('robots_allows_store_api', 'listing', 'permalink_rewritten',
                                                 'search_finds_listed_product', 'product_read'))
        except FetchError as exc:
            row['error'] = exc.code
        out.append(row)
    return out


# ---- the paid run --------------------------------------------------------------------------------
def plan(tasks, arms=ARMS) -> list[tuple[str, str]]:
    """(task id, design) in run order: every in-scope task on each design back to back, the design order
    alternating from task to task (as in eval/run_scout.py)."""
    order = []
    for n, task in enumerate(t for t in tasks if t.in_scope):
        turn = list(arms[n % len(arms):] + arms[:n % len(arms)])
        order += [(task.id, arm) for arm in turn]
    return order


def run_all(tasks, out: Path, bridge: BridgeTransport, providers: dict, budgets: dict, *, arms=ARMS,
            ids=None, gap: float = 10.0, sleep=time.sleep, stamp=lambda: time.strftime('%Y%m%dT%H%M%S', time.gmtime()),
            log=print) -> int:
    by_id = {t.id: t for t in tasks}
    cache_dir = out / 'empty-catalog'   # no local catalogue: WooCommerce shops are searched live anyway
    cache_dir.mkdir(parents=True, exist_ok=True)
    steps = [s for s in plan(tasks, arms) if not ids or s[0] in ids]
    for task_id, arm in steps:
        (out / arm).mkdir(parents=True, exist_ok=True)
        path, held = report_path(out, arm, task_id), report_path(out, arm, task_id, interrupted=True)
        if path.exists():
            earlier = _load(path)
            if earlier is not None and not interrupted_by(earlier):
                continue   # a finished run is a result; it is never repeated
            path.replace(held)   # cut off mid-write, or an interruption saved as a result: set aside, re-run
        task = by_id[task_id]
        request = dict(task.request(), run_id=f'webmall-{task_id.lower()}-{arm.lower()}-{stamp()}')
        runner = build(arm, providers, bridge, cache_dir, budgets=budgets)
        try:
            result = runner.run(request)
        except Exception as exc:  # noqa: BLE001 - one crashed run is recorded, the rest still run
            row = dict(arm=arm, id=task_id, status='crashed', error=f'{type(exc).__name__}: {exc}'[:300])
            _append(out / 'rows.jsonl', row)
            log(json.dumps(row, ensure_ascii=False))
            continue
        report = dict(result.public(), arm=arm, scope='listed',
                      webmall=dict(id=task.id, category=task.category, group=task.group,
                                   category_name=task.category_name, our_categories=task.our_categories))
        reason = interrupted_by(report)
        _write(held if reason else path, report)
        row = dict(arm=arm, id=task_id, status='interrupted' if reason else result.status,
                   seconds=result.seconds, calls=len(result.model_calls), usd=result.spend.get('settled_usd'),
                   uncertain=result.spend.get('uncertain_usd'), shop_requests=result.retailer_requests,
                   offers=len([o for o in result.offers if o.tier in sc.RULES['shown']]))
        if reason:
            row.update(reason=reason, scout_status=result.status)
        _append(out / 'rows.jsonl', row)
        log(json.dumps(row, ensure_ascii=False))
        if reason in STOP_RUN:
            log(json.dumps(dict(stopped=f'{STOP_RUN[reason]}; no more runs. Fix it, then run the same command '
                                        'again: the interrupted run is tried again')))
            return 2
        sleep(gap)
    return 0


def _write(path: Path, report: dict) -> None:
    """Write via a temporary file, so a report is never left half-written."""
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    tmp.replace(path)


def _append(path: Path, row: dict) -> None:
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


# ---- scoring (after the run) ----------------------------------------------------------------------
def score_reports(tasks, gold: dict, out: Path, *, arms=ARMS, rule='shown', allow_missing=False) -> dict:
    """Score the finished reports. Missing and interrupted attempts are never scored: without
    ``allow_missing`` any of them stops the scoring; with it they are left out and counted."""
    in_scope = [t for t in tasks if t.in_scope]
    reports, missing, interrupted, rerun = {}, [], [], []
    for a in arms:
        for t in in_scope:
            report = _load(report_path(out, a, t.id))
            held = report_path(out, a, t.id, interrupted=True).exists()
            if report is not None and interrupted_by(report):   # an interruption saved as a result
                report, held = None, True
            if report is None:
                missing.append(f'{a}/{t.id}')
                interrupted += [f'{a}/{t.id}'] if held else []
                continue
            reports[(a, t.id)] = report
            rerun += [f'{a}/{t.id}'] if held else []
    if missing and not allow_missing:
        raise SystemExit(f'refusing to score: {len(missing)} in-scope reports are missing, {len(interrupted)} of '
                         f'them interrupted (first: {missing[0]}); run the same command again to finish them; '
                         'the answers are read only after every run has finished')
    summary = dict(rule=rule, partial=bool(missing), missing=len(missing), interrupted_excluded=len(interrupted),
                   rerun_after_interruption=len(rerun), designs={})
    for arm in arms:
        rows, ours, degraded = [], [], 0
        for t in in_scope:
            report = reports.get((arm, t.id))
            if report is None:   # only with allow_missing
                continue
            row = dict(group=t.group, category_name=t.category_name,
                       gold={sc.normalize(u) for u in gold.get(t.id, [])}, model=sc.submitted(report, rule))
            rows.append(row)
            if t.our_categories:
                ours.append(row)
            degraded += any(c.get('status') != 'completed' for c in report.get('model_calls') or [])
        summary['designs'][arm] = dict(all=sc.aggregate(rows), our_categories=sc.aggregate(ours),
                                       scored=len(rows), runs_with_failed_model_calls=degraded)
    return summary


def print_table(summary: dict, log=print) -> None:
    log(f"Rule: {summary['rule']}" + (f"   PARTIAL RUN: {summary['missing']} reports left out, "
                                      f"{summary['interrupted_excluded']} of them interrupted"
                                      if summary['partial'] else ''))
    if summary['rerun_after_interruption']:
        log(f"{summary['rerun_after_interruption']} runs were run again after an interruption; "
            'only the finished attempt is scored.')
    log(f"{'Task group':26} " + ' '.join(f'{name[:24]:>24}' for name in
                                         [f'TechScout {a}' for a in summary['designs']] + list(sc.PUBLISHED)))
    for group in SEARCH_GROUPS:
        cells = []
        for arm, d in summary['designs'].items():
            g = d['all']['groups'].get(group)
            cells.append(f"{g['cr'] * 100:6.2f} / {g['f1'] * 100:6.2f}" if g else '-')
        cells += [f'{v[group][0]:6.2f} / {v[group][1]:6.2f}' for v in sc.PUBLISHED.values()]
        log(f'{group:26} ' + ' '.join(f'{c:>24}' for c in cells))
    log('Cells are completion rate / F1 in %. Published figures: arXiv 2508.13024v3 Table 3 (browser agents).')


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='python -m eval.webmall.run')
    p.add_argument('command', choices=('plan', 'probe', 'run', 'score'))
    p.add_argument('--tasks', help="WebMall's task_sets.json (downloaded for the run, never committed)")
    p.add_argument('--out', default=str(ROOT / 'var' / 'webmall'))
    p.add_argument('--local', nargs=4, default=list(DEFAULT_LOCAL), metavar='ORIGIN',
                   help='local origins of shops 1-4 (default: WebMall .env.example ports 8081-8084)')
    p.add_argument('--arm', nargs='*', default=list(ARMS), choices=ARMS)
    p.add_argument('--ids', nargs='*', help='only these task ids (smoke test)')
    p.add_argument('--gap', type=float, default=10.0, help='seconds between runs')
    p.add_argument('--rule', default='shown', choices=sorted(sc.RULES))
    p.add_argument('--allow-missing', action='store_true')
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf-8')
    bridge = BridgeTransport(routes(tuple(args.local), BRIDGE_HOSTS))
    out = Path(args.out)
    if args.command == 'probe':
        rows = probe(bridge)
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0 if all(r['ok'] for r in rows) else 1
    if not args.tasks:
        p.error('--tasks is required for plan, run and score')
    tasks = load_requests(args.tasks)
    arms = tuple(args.arm)
    if args.command == 'plan':
        steps = [s for s in plan(tasks, arms) if not args.ids or s[0] in args.ids]
        skipped = [t for t in tasks if not t.in_scope]
        print(json.dumps(dict(runs=len(steps), tasks_in_scope=len({s[0] for s in steps}),
                              not_attempted=len(skipped),
                              not_attempted_categories=sorted({t.category for t in skipped}))))
        for task_id, arm in steps:
            print(f'{arm} {task_id}')
        return 0
    if args.command == 'run':
        checks = probe(bridge)
        if not all(r['ok'] for r in checks):
            print(json.dumps(dict(refused='the probe failed; fix the local shops first', probe=checks)))
            return 1
        out.mkdir(parents=True, exist_ok=True)
        return run_all(tasks, out, bridge, live_providers(), ledger_budgets(), arms=arms, ids=args.ids,
                       gap=args.gap)
    summary = score_reports(tasks, load_gold(args.tasks), out, arms=arms, rule=args.rule,
                            allow_missing=args.allow_missing)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'score-{args.rule}.json').write_text(json.dumps(summary, indent=1), encoding='utf-8')
    print_table(summary)
    return 0


if __name__ == '__main__':
    sys.exit(main())
