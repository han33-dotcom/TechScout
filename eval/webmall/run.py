"""Run TechScout designs A and C on WebMall's offline shops, and score the answers.

From the repository root, with WebMall's Docker shops running (see docs/benchmarks.md, "Runbook"):

    python -m eval.webmall.run plan  --tasks <task_sets.json>                    # free: the run order
    python -m eval.webmall.run probe                                             # free: local shop checks
    python -m eval.webmall.run run   --tasks <task_sets.json> --out var/webmall  # paid: ledger buyer jobs
    python -m eval.webmall.run score --tasks <task_sets.json> --out var/webmall  # after every run

``run`` makes paid model calls: each scout run is one buyer job in the shared ledger, exactly as in
``eval/run_scout.py``. It first runs the probe and refuses to start if a shop cannot be read. A run whose
report exists is never repeated, so re-running the command resumes. ``--local`` overrides the shop
origins (default ``http://localhost:8081`` .. ``8084``, WebMall's ``.env.example``).

The answers in the task file are read only by ``score``, which refuses while any in-scope report is
missing (``--allow-missing`` to look at a partial run, clearly labelled).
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
        folder = out / arm
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'{task_id}.json'
        if path.exists():
            continue   # a finished run is a result; it is never repeated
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
        path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        row = dict(arm=arm, id=task_id, status=result.status, seconds=result.seconds,
                   calls=len(result.model_calls), usd=result.spend.get('settled_usd'),
                   uncertain=result.spend.get('uncertain_usd'), shop_requests=result.retailer_requests,
                   offers=len([o for o in result.offers if o.tier in sc.RULES['shown']]))
        _append(out / 'rows.jsonl', row)
        log(json.dumps(row, ensure_ascii=False))
        if any(c.get('status') == 'insufficient_credits' for c in result.model_calls):
            log(json.dumps(dict(stopped='the model provider reports insufficient credits; no more runs')))
            return 2
        sleep(gap)
    return 0


def _append(path: Path, row: dict) -> None:
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


# ---- scoring (after the run) ----------------------------------------------------------------------
def score_reports(tasks, gold: dict, out: Path, *, arms=ARMS, rule='shown', allow_missing=False) -> dict:
    in_scope = [t for t in tasks if t.in_scope]
    missing = [f'{a}/{t.id}' for a in arms for t in in_scope if not (out / a / f'{t.id}.json').exists()]
    if missing and not allow_missing:
        raise SystemExit(f'refusing to score: {len(missing)} in-scope reports are missing (first: {missing[0]}); '
                         'the answers are read only after every run has finished')
    summary = dict(rule=rule, partial=bool(missing), missing=len(missing), designs={})
    for arm in arms:
        rows, ours = [], []
        for t in in_scope:
            path = out / arm / f'{t.id}.json'
            report = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            if not report and allow_missing:
                continue
            row = dict(group=t.group, category_name=t.category_name,
                       gold={sc.normalize(u) for u in gold.get(t.id, [])}, model=sc.submitted(report, rule))
            rows.append(row)
            if t.our_categories:
                ours.append(row)
        summary['designs'][arm] = dict(all=sc.aggregate(rows), our_categories=sc.aggregate(ours))
    return summary


def print_table(summary: dict, log=print) -> None:
    log(f"Rule: {summary['rule']}" + ('   PARTIAL RUN' if summary['partial'] else ''))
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
