"""Run the scout over a request file and save every report.

    python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/dev [--ids D01 D03]
    python eval/run_scout.py <requests.json> --out <dir> --arm A B C D
    python eval/run_scout.py <requests.json> --out <dir> --search live      # live-first, for comparison (#305)
    python eval/run_scout.py <requests.json> --out <dir> --catalog-run <id> # an eval lock's pinned catalogue run

Arms (buyer-flow designs, all on the same tools and the same deterministic checker):
    A  the single agent loop (app.scout.agent)
    B  the pipeline: one planner agent, code fan-out, parallel verifier agents (app.scout.pipeline)
    C  the team: an orchestrator agent directing a search agent and verifier agents
    D  arm B, searching the local full catalog (var/scout-catalog-full) instead of live shop search
    E  arm B with one extra model call that picks which search leads to open

Search is catalogue-first (#305): shops with a fresh snapshot in var/scout-catalog are searched there and
the rest are asked live. Before the first run the local catalogue is brought up to date with
``catalog_store fetch`` (the latest when the local copy is missing or stale, or the ``--catalog-run`` given).
``--search live`` is the earlier live-first search. Every report records the catalogue run id and each
shop's snapshot age (``catalog``).

Runs are sequential (one buyer ledger job each). With several arms, each request runs on every arm
back to back, in a rotating order, and reports go to <out>/<arm>/<id>.json. Each report is the full
RunResult JSON: the request, every stage or turn, model-call usage, the checked offers with their
evidence, timings and spend. A summary table is printed at the end.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.scout.__main__ import data_allowance, ledger_budget, make_provider  # noqa: E402
from app.scout.agent import RunConfig, ScoutAgent  # noqa: E402
from app.scout.catalog import ShopSearch  # noqa: E402
from app.scout.pipeline import ScoutPipeline  # noqa: E402
from app.scout.web import SafeWeb  # noqa: E402

LOCAL_CATALOG = ROOT / 'var' / 'scout-catalog-full'
CONDITION_GAP = 'new condition is not stated by the shop'


def report_record(result, arm: str, price_scope: str, search: str) -> dict:
    """The saved report: the full result, with the run's arm, price scope and search mode. ``scope`` stays the
    scope gate's decision on the request (#515); the price scope has its own key, so it never overwrites it
    (#522). A run with appended messages names them itself (``messages``, #412)."""
    return dict(result.public(), arm=arm, price_scope=price_scope, search=search)


def load_requests(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(raw, dict) and 'requests' in raw:
        return raw['requests']
    if isinstance(raw, dict) and 'cases' in raw:  # frozen cohort format
        return [dict(id=c['id'], text=c['input']['prompt'], mode=c['input'].get('mode'),
                     destination=c['input'].get('destination'), category=c['input'].get('category'))
                for c in raw['cases']]
    if isinstance(raw, list):  # confirmation-inputs format
        return [dict(id=c['id'], text=c['prompt'], mode=c.get('mode'), destination=c.get('destination'),
                     category=c.get('category')) for c in raw]
    raise ValueError('unknown request file format')


def build(arm: str, providers: dict, scope: str, weights=None, *, catalog_first: bool = True, snapshot=None,
          messages: str = 'single'):
    web = SafeWeb()
    search = ShopSearch(web, local_dir=LOCAL_CATALOG if arm == 'D' else None, weights=weights,
                        catalog_first=catalog_first)
    search.snapshot_status = snapshot
    if arm == 'A':
        agent = ScoutAgent(providers['loop'], web=web, search=search, budget_factory=ledger_budget,
                           config=RunConfig(append_messages=messages == 'append'), scope=scope)
        agent.data_bytes = data_allowance(providers['loop'])
        return agent
    return ScoutPipeline(providers['planner'], providers['verifier'], orchestrator='llm' if arm == 'C' else 'code',
                         web=web, search=search, budget_factory=pipeline_budget,
                         picker='agent' if arm == 'E' else 'code')


def run_order(arms: list[str], messages: list[str], n: int) -> list[tuple[str, str]]:
    """The runs of the n-th request, in order, as (arm, messages). The arms rotate per request, as before. With
    both --messages values, arm A runs the request both ways and which goes first alternates per request, so both
    meet the same cache warmth and shop conditions (the method of #412's before and after runs). The other arms
    always send one message."""
    order = arms[n % len(arms):] + arms[:n % len(arms)]
    both = messages[n % len(messages):] + messages[:n % len(messages)]
    return [(arm, mode) for arm in order for mode in (both if arm == 'A' else ['single'])]


def pipeline_budget(run_id: str):
    """The buyer ledger job with 30 s reservations, so a call that waited for the ledger can still settle."""
    from app.accounting import Ledger
    from app.model_provider import JobBudget
    job = Ledger.configured().open_job(run_id, 'buyer')
    return JobBudget(job, seconds=30), job


def summary_row(arm: str, req: dict, result) -> dict:
    shown = [o for o in result.offers if o.tier in ('best', 'alternative')]
    best = [o for o in shown if o.tier == 'best']
    only_condition = [o for o in best if not o.complete and o.identity == 'exact' and o.in_stock is True
                      and o.price is not None and o.gaps == [CONDITION_GAP]]
    statuses = [c['status'] for c in result.model_calls]
    return dict(arm=arm, id=req['id'], status=result.status, seconds=result.seconds, calls=len(result.model_calls),
                failed_calls=len([s for s in statuses if s != 'completed']),
                usd=result.spend['settled_usd'], uncertain=result.spend['uncertain_usd'],
                shop_requests=result.retailer_requests, shops=len({o.shop_id for o in shown}), best=len(best),
                totals=len([o for o in shown if o.total is not None]),
                complete=len([o for o in best if o.complete]), only_condition_open=len(only_condition),
                fallback=result.fallback,
                top=(f'{shown[0].shop} {shown[0].currency} {shown[0].price}'
                     + (f' (total {shown[0].total})' if shown[0].total is not None else '')) if shown else '-')


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('requests')
    p.add_argument('--out', required=True)
    p.add_argument('--ids', nargs='*')
    p.add_argument('--gap', type=float, default=3.0, help='seconds between runs')
    p.add_argument('--arm', nargs='*', default=['A'], choices=['A', 'B', 'C', 'D', 'E'])
    p.add_argument('--scope', default='listed', choices=['listed', 'total'],
                   help='listed = buyer contract v2, the listed price before VAT and delivery (the default; arms B, '
                        'C and D always use it). total = the contract v1 rule, for reproducing earlier results')
    p.add_argument('--search', default='catalogue', choices=['catalogue', 'live'],
                   help='catalogue = the daily catalogue first, live only without a fresh snapshot (the default); '
                        'live = the earlier live-first search, for the comparison on #305')
    p.add_argument('--catalog-run', default=None,
                   help='put this catalogue run in var/scout-catalog before the first run (an evaluation lock)')
    p.add_argument('--messages', nargs='+', default=['single'], choices=['single', 'append'],
                   help='arm A only, how the run state is sent (#412): single = one user message rewritten on every '
                        'call (the default); append = one more message per call. Give both to run every request both '
                        'ways, back to back in a rotating order, into <out>/single and <out>/append')
    args = p.parse_args(argv)
    if len(set(args.messages)) != len(args.messages):
        p.error('--messages takes each value once')
    if args.messages != ['single'] and 'A' not in args.arm:
        p.error('--messages applies to arm A only')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    providers = dict(loop=make_provider())
    if set(args.arm) - {'A'}:
        # Small allowances keep each call's ledger reservation small; 26 s leaves room for the ledger steps.
        providers.update(planner=make_provider(20_000, 1_200, 22), verifier=make_provider(28_000, 1_800, 26))
    catalog_first = args.search == 'catalogue'
    warm = ShopSearch(SafeWeb(), local_dir=LOCAL_CATALOG if 'D' in args.arm else None, catalog_first=catalog_first)
    try:
        snapshot = warm.ensure_snapshot(args.catalog_run)
    except RuntimeError as exc:   # a pinned run that cannot be put in place: no run on another catalogue
        print(json.dumps(dict(stopped=str(exc))), flush=True)
        return 1
    print(json.dumps(dict(arms=args.arm, scope=args.scope, search=args.search, catalogue=snapshot,
                          indexes_loaded=warm.warm(), messages=args.messages)), flush=True)
    rows = []
    wanted = [r for r in load_requests(Path(args.requests)) if not args.ids or r['id'] in args.ids]
    for n, req in enumerate(wanted):
        for arm, mode in run_order(args.arm, args.messages, n):
            folder = out / arm if len(args.arm) > 1 else out
            if len(args.messages) > 1 and arm == 'A':
                folder = folder / mode
            folder.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime('%Y%m%dT%H%M%S', time.gmtime())
            runner = build(arm, providers, args.scope, warm.weights, catalog_first=catalog_first, snapshot=snapshot,
                           messages=mode)
            # The run id is also the ledger job: an appended run gets its own, so a request's two runs never share one.
            tag = arm.lower() + ('-append' if mode == 'append' else '')
            request = dict(req, run_id=f"scout-{req['id'].lower()}-{tag}-{stamp}")
            labels = dict(arm=arm, id=req['id'], **({'messages': mode} if mode != 'single' else {}))
            try:
                result = runner.run(request)
            except Exception as exc:  # noqa: BLE001 - one crashed run is recorded, the rest still run
                row = dict(labels, status='crashed', error=f'{type(exc).__name__}: {exc}'[:300])
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
                continue
            report = report_record(result, arm, 'listed' if arm != 'A' else args.scope, args.search)
            (folder / f"{req['id']}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str),
                                                      encoding='utf-8')
            row = dict(summary_row(arm, req, result), **({'messages': mode} if mode != 'single' else {}))
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if any(c['status'] == 'insufficient_credits' for c in result.model_calls):
                # Every further call would be refused and booked as uncertain spend in the shared ledger.
                print(json.dumps(dict(stopped='the model provider reports insufficient credits; no more runs')), flush=True)
                (out / 'summary.json').write_text(json.dumps(rows, indent=1), encoding='utf-8')
                return 2
            time.sleep(args.gap)
    (out / 'summary.json').write_text(json.dumps(rows, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
