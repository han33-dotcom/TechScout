"""#607/#608: design A on the development requests D01-D08, three runs each, as the scout page runs it.

    python eval/dev_runs_607.py run --out acceptance/scout/development-607 [--max-usd 3] [--catalog-run <id>]
    python eval/dev_runs_607.py facts acceptance/scout/development-607

The agent is built as the scout page builds design A (``server.build_runner``): ``ScoutAgent`` with the default
``RunConfig`` (7 turns, research until 62 s, final call by 92 s, 25-45 s per call), the listed-price scope, the
default loop provider (96 000 input / 5 000 output tokens) and the shared buyer ledger job per run. The model route
is whatever ``TECHSCOUT_INFERENCE_CONFIG`` (or var/inference.json) names; every report records the route it ran on.

Order: run 1 of D01-D08, then run 2, then run 3. Reports go to <out>/reports/<id>-r<run>.json and one row a run is
appended to <out>/rows.jsonl, so re-running the command resumes.

Safeguards (the same as eval/constraint_388_runs.py, plus the provider's own count):
- spend: before each run, the ledger's settled and uncertain USD of the reports so far (plus ``--prior-usd``, the
  spend of attempts without a report) is compared with ``--max-usd``; the runner stops if that plus a reserve for one
  run (USD 0.30) would pass it. The provider key's usage since the first start (OpenRouter /api/v1/key, read with
  the key, never printed) is recorded beside it, but the key is shared, so other work can show in that number;
- the catalogue run is pinned on the first start (``catalogue.json``) and every resume uses the same one;
- no run starts in the nightly catalogue window (00:50-02:30 UTC);
- insufficient provider credits stop the runner. Only development requests (D01-D08) are accepted.

``facts`` reads saved reports only (no shop, model or ledger): per run the status, seconds, cost, model-call
timeouts (and which were answer-writing calls), the recovery call, the fallback, failed shop reads and replaced
summaries.
"""
from __future__ import annotations

import argparse
from datetime import datetime, time as dtime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUESTS = ROOT / 'acceptance' / 'scout' / 'requests' / 'development.json'
RUNS = 3
RUN_RESERVE_USD = Decimal('0.30')
QUIET_UTC = (dtime(0, 50), dtime(2, 30))
KEY_URL = 'https://openrouter.ai/api/v1/key'
REPLACED = ('The model summary',)   # the warnings that mean the model's summary was replaced by code


def development_requests(ids: list[str] | None = None) -> list[dict]:
    reqs = json.loads(REQUESTS.read_text(encoding='utf-8'))['requests']
    if ids:
        reqs = [r for r in reqs if r['id'] in ids]
    if not reqs or any(not r['id'].startswith('D') for r in reqs):
        raise SystemExit('only development requests (D01-D08) may be run here')
    return reqs


def plan(ids: list[str], runs: int = RUNS) -> list[tuple[int, str]]:
    """(run, request id) in run order: every request once, then again."""
    return [(r, rid) for r in range(1, runs + 1) for rid in ids]


def report_path(out: Path, rid: str, run: int) -> Path:
    return out / 'reports' / f'{rid}-r{run}.json'


def ledger_spent(out: Path) -> tuple[Decimal, Decimal]:
    """Settled and uncertain USD of every saved report."""
    settled, uncertain = Decimal(0), Decimal(0)
    for p in sorted((out / 'reports').glob('*.json')) if (out / 'reports').exists() else []:
        s = json.loads(p.read_text(encoding='utf-8')).get('spend') or {}
        settled += Decimal(str(s.get('settled_usd') or 0))
        uncertain += Decimal(str(s.get('uncertain_usd') or 0))
    return settled, uncertain


def key_usage() -> Decimal | None:   # pragma: no cover - reads the provider
    """The provider key's total usage in USD, or None when it cannot be read. The key is never printed."""
    key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    if not key:
        return None
    req = urllib.request.Request(KEY_URL, headers={'Authorization': f'Bearer {key}'})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8')).get('data') or {}
        return Decimal(str(data['usage']))
    except Exception:  # noqa: BLE001 - the ledger count still applies
        return None


def in_quiet_window(now: datetime) -> bool:
    t = now.astimezone(timezone.utc).time()
    return QUIET_UTC[0] <= t < QUIET_UTC[1]


def facts(report: dict) -> dict:
    """What #607 records for one run, from its saved report alone."""
    calls = report.get('model_calls') or []
    timeouts = [c for c in calls if c.get('status') == 'timeout']
    failed_calls = [c for c in calls if c.get('status') not in ('completed', 'timeout')]
    tool_errors = [dict(tool=c.get('tool'), error=c.get('error'), ms=c.get('ms'))
                   for c in report.get('tool_calls') or [] if not c.get('ok', True)]
    failed_shops: dict[str, list[str]] = {}
    for s in report.get('searches') or []:
        for shop, why in (s.get('failed') or {}).items():
            failed_shops.setdefault(shop, []).append(str(why))
    warnings = report.get('warnings') or []
    spend = report.get('spend') or {}
    return dict(
        status=report.get('status'), seconds=report.get('seconds'), calls=len(calls),
        settled_usd=str(spend.get('settled_usd', '0')), uncertain_usd=str(spend.get('uncertain_usd', '0')),
        timeouts=len(timeouts), final_timeouts=sum(1 for c in timeouts if c.get('must_finish')),
        recovery=any(c.get('recovery') for c in calls),
        recovery_ok=any(c.get('recovery') and c.get('status') == 'completed' for c in calls),
        other_failed_calls=sorted({str(c.get('status')) for c in failed_calls}),
        fallback=bool(report.get('fallback')),
        failed_reads=len(tool_errors), read_errors=tool_errors,
        failed_search_shops=failed_shops,
        replaced_summary=any(w.startswith(REPLACED) for w in warnings),
        warnings=warnings, over_120s=(report.get('seconds') or 0) > 120)


def facts_table(out: Path) -> list[dict]:
    rows = []
    for p in sorted((out / 'reports').glob('*.json')):
        rid, run = p.stem.rsplit('-r', 1)
        rows.append(dict(id=rid, run=int(run), **facts(json.loads(p.read_text(encoding='utf-8')))))
    return rows


def markdown(rows: list[dict], grades: dict | None = None) -> str:
    """One table row a run: what #607 records, with the verdict when ``grades`` ({"D01-r1": "PASS", ...}) has one."""
    head = ['Run', 'Status', 'Verdict', 's', 'Calls', 'Timeouts (final)', 'Recovery', 'Fallback', 'Failed reads',
            'Shops failing search', 'Summary replaced', 'USD settled', 'USD uncertain']
    out = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for r in rows:
        key = f"{r['id']}-r{r['run']}"
        rec = 'answered' if r['recovery_ok'] else 'failed' if r['recovery'] else '-'
        out.append('| ' + ' | '.join(str(x) for x in (
            key, r['status'], (grades or {}).get(key, '-'), r['seconds'], r['calls'],
            f"{r['timeouts']} ({r['final_timeouts']})", rec, 'yes' if r['fallback'] else 'no', r['failed_reads'],
            len(r['failed_search_shops']), 'yes' if r['replaced_summary'] else 'no',
            r['settled_usd'], r['uncertain_usd'])) + ' |')
    return '\n'.join(out)


def route() -> dict:
    from app.inference import load_inference_config
    cfg = load_inference_config()
    return dict(model=cfg.route.model, provider=cfg.route.provider, effort=cfg.effort,
                data_collection=cfg.data_collection, pricing_checked_on=str(cfg.pricing_checked_on))


def run(args) -> int:  # pragma: no cover - live runs (model provider, shops, ledger)
    from eval.run_scout import summary_row
    from app.scout.__main__ import ledger_budget, make_provider
    from app.scout.catalog import ShopSearch
    from app.scout.server import build_runner
    from app.scout.web import SafeWeb

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pin = out / 'catalogue.json'
    catalog_run = args.catalog_run
    if pin.exists():
        pinned = json.loads(pin.read_text(encoding='utf-8'))['run_id']
        if catalog_run and catalog_run != pinned:
            raise SystemExit(f'this output folder is pinned to catalogue run {pinned}')
        catalog_run = pinned
    reqs = {r['id']: r for r in development_requests(args.ids)}
    providers = dict(loop=make_provider())
    warm = ShopSearch(SafeWeb(), catalog_first=True)
    snapshot = warm.ensure_snapshot(catalog_run)
    if not pin.exists():
        run_id = (snapshot or {}).get('run_id')
        if not run_id:
            raise SystemExit(f'no catalogue run to pin: {snapshot}')
        pin.write_text(json.dumps(dict(run_id=run_id, pinned_at=datetime.now(timezone.utc).isoformat(),
                                       snapshot=snapshot), indent=1, default=str), encoding='utf-8')
    start_file = out / 'spend-start.json'
    if not start_file.exists():
        start_file.write_text(json.dumps(dict(key_usage_usd=str(key_usage()), route=route(),
                                              at=datetime.now(timezone.utc).isoformat(timespec='seconds')),
                                         indent=1), encoding='utf-8')
    start = json.loads(start_file.read_text(encoding='utf-8'))
    first_usage = None if start['key_usage_usd'] == 'None' else Decimal(start['key_usage_usd'])
    print(json.dumps(dict(catalogue=snapshot, indexes_loaded=warm.warm(), route=route()), default=str), flush=True)
    max_usd = Decimal(str(args.max_usd))
    for repeat, rid in plan(list(reqs), args.runs):
        path = report_path(out, rid, repeat)
        if path.exists():
            continue
        if in_quiet_window(datetime.now(timezone.utc)):
            print(json.dumps(dict(stopped='nightly catalogue window (00:50-02:30 UTC); re-run after 02:30')), flush=True)
            return 3
        settled, uncertain = ledger_spent(out)
        now_usage = key_usage()
        provider_used = (now_usage - first_usage) if now_usage is not None and first_usage is not None else None
        used = settled + uncertain + Decimal(str(args.prior_usd))
        if used + RUN_RESERVE_USD > max_usd:
            print(json.dumps(dict(stopped='spend cap', ledger_settled_usd=str(settled), ledger_uncertain_usd=str(uncertain),
                                  provider_usd=str(provider_used), max_usd=str(max_usd))), flush=True)
            return 4
        web = SafeWeb()
        search = ShopSearch(web, weights=warm.weights, catalog_first=True)
        search.snapshot_status = snapshot
        agent = build_runner('A', providers, budget_factory=ledger_budget, web=web, search=search)
        stamp = time.strftime('%Y%m%dT%H%M%S', time.gmtime())
        request = dict(reqs[rid], run_id=f'{args.tag}-{rid.lower()}-r{repeat}-{stamp}')
        try:
            result = agent.run(request)
        except Exception as exc:  # noqa: BLE001 - a crash is recorded; the run may be repeated on resume
            row = dict(id=rid, run=repeat, status='crashed', error=f'{type(exc).__name__}: {exc}'[:300])
        else:
            report = dict(result.public(), arm='A', price_scope='listed', search='catalogue', run=repeat,
                          route=route())
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
            row = dict(summary_row('A', reqs[rid], result), run=repeat, run_id=request['run_id'],
                       **{k: v for k, v in facts(report).items() if k not in ('warnings', 'read_errors')})
            if any(c['status'] == 'insufficient_credits' for c in result.model_calls):
                print(json.dumps(dict(stopped='insufficient credits')), flush=True)
                return 2
        row['at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
        row['provider_usd_before'] = str(provider_used)
        with (out / 'rows.jsonl').open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
        print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
        time.sleep(args.gap)
    settled, uncertain = ledger_spent(out)
    now_usage = key_usage()
    end = dict(ledger_settled_usd=str(settled), ledger_uncertain_usd=str(uncertain),
               provider_usd=str(now_usage - first_usage) if now_usage is not None and first_usage is not None else None,
               at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    (out / 'spend-end.json').write_text(json.dumps(end, indent=1), encoding='utf-8')
    print(json.dumps(dict(done=True, **end)), flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--out', required=True)
    r.add_argument('--ids', nargs='*')
    r.add_argument('--runs', type=int, default=RUNS)
    r.add_argument('--tag', default='d607')
    r.add_argument('--catalog-run', default=None)
    r.add_argument('--max-usd', type=float, default=3.0, help='stop before the spend could pass this')
    r.add_argument('--gap', type=float, default=5.0)
    r.add_argument('--prior-usd', type=float, default=0.0,
                   help='USD already spent by attempts that left no report (counted against --max-usd)')
    f = sub.add_parser('facts')
    f.add_argument('out')
    f.add_argument('--table', action='store_true', help='a markdown table instead of JSON lines')
    f.add_argument('--grades', default=None, help='a JSON file of verdicts by run, e.g. {"D01-r1": "PASS"}')
    args = ap.parse_args(argv)
    if args.cmd == 'facts':
        rows = facts_table(Path(args.out))
        if args.table:
            grades = json.loads(Path(args.grades).read_text(encoding='utf-8')) if args.grades else None
            print(markdown(sorted(rows, key=lambda r: (r['id'], r['run'])), grades))
            return 0
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0
    return run(args)


if __name__ == '__main__':
    raise SystemExit(main())
