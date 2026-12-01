"""#388 part 2: design A on the development requests at three run time limits, three repeats each.

    python eval/constraint_388_runs.py plan
    python eval/constraint_388_runs.py run --out var/scout-eval/388 [--catalog-run <id>] [--max-usd 6.5]

The varied condition is the agent's run time limit T (60, 90 and 120 s). The research and final-call cut-offs
scale with it in the shipped proportions (120 s: research until 62 s, final call by 92 s), so
T = 60 gives 31 s and 46 s and T = 90 gives 46.5 s and 69 s. Turns (7) and the 25 s call limit are unchanged,
and the buyer ledger job keeps its 120 s window and USD 1 cap. Nothing else differs between levels: same code,
prompts, model route and pinned catalogue run.

Order: repeat 1 of every request, then repeat 2, then repeat 3. Within a repeat each request runs its three
levels back to back, with the level order rotated per request and repeat, so time-of-day and shop load fall
evenly on the levels. Reports go to <out>/reports/T<level>/<id>-r<repeat>.json and one row a run is appended
to <out>/rows.jsonl.

Safeguards:
- a run whose report exists is never repeated, so re-running the command resumes;
- spend: before each run the runner adds the settled and uncertain USD of every report so far; it stops if
  that plus a reserve for one run (USD 0.30, above A's largest run of 0.22) would pass ``--max-usd``;
- the nightly catalogue run: no run starts between 00:50 and 02:30 UTC (the job runs 01:00-02:30);
- the catalogue run is pinned on the first start (``catalogue.json``) and every resume uses the same one;
- insufficient provider credits stop the runner.
Only development requests (D01-D08) are accepted.
"""
from __future__ import annotations

import argparse
from datetime import datetime, time as dtime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUESTS = ROOT / 'acceptance' / 'scout' / 'requests' / 'development.json'
LEVELS = (60, 90, 120)
REPEATS = 3
BASE = dict(seconds=120.0, research_until_s=62.0, final_by_s=92.0)
RUN_RESERVE_USD = Decimal('0.30')
QUIET_UTC = (dtime(0, 50), dtime(2, 30))


def limits(level: int) -> dict:
    """Run limits at a time limit of `level` seconds, scaled from the shipped 120 s schedule."""
    f = level / BASE['seconds']
    return dict(level=level, research_until_s=round(BASE['research_until_s'] * f, 1),
                final_by_s=round(BASE['final_by_s'] * f, 1))


def plan(ids: list[str], levels=LEVELS, repeats=REPEATS) -> list[tuple[int, str, int]]:
    """(repeat, request id, level) in run order, with the level order rotated per request and repeat."""
    out = []
    for r in range(1, repeats + 1):
        for n, rid in enumerate(ids):
            k = (n + r - 1) % len(levels)
            for level in levels[k:] + levels[:k]:
                out.append((r, rid, level))
    return out


def report_path(out: Path, rid: str, level: int, repeat: int) -> Path:
    return out / 'reports' / f'T{level}' / f'{rid}-r{repeat}.json'


def spent(out: Path) -> Decimal:
    total = Decimal(0)
    for p in (out / 'reports').rglob('*.json') if (out / 'reports').exists() else []:
        s = json.loads(p.read_text(encoding='utf-8')).get('spend') or {}
        total += Decimal(str(s.get('settled_usd') or 0)) + Decimal(str(s.get('uncertain_usd') or 0))
    return total


def in_quiet_window(now: datetime) -> bool:
    t = now.astimezone(timezone.utc).time()
    return QUIET_UTC[0] <= t < QUIET_UTC[1]


def development_requests(ids: list[str] | None = None) -> list[dict]:
    reqs = json.loads(REQUESTS.read_text(encoding='utf-8'))['requests']
    if ids:
        reqs = [r for r in reqs if r['id'] in ids]
    if not reqs or any(not r['id'].startswith('D') for r in reqs):
        raise SystemExit('only development requests (D01-D08) may be run for #388')
    return reqs


def run(args) -> int:  # pragma: no cover - live runs (model provider, shops, ledger)
    from eval.run_scout import summary_row
    from app.scout.__main__ import data_allowance, ledger_budget, make_provider
    from app.scout.agent import RunConfig, ScoutAgent
    from app.scout.catalog import ShopSearch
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
    provider = make_provider()
    warm = ShopSearch(SafeWeb(), catalog_first=True)
    snapshot = warm.ensure_snapshot(catalog_run)
    if not pin.exists():
        run_id = (snapshot or {}).get('run_id')
        if not run_id:
            raise SystemExit(f'no catalogue run to pin: {snapshot}')
        pin.write_text(json.dumps(dict(run_id=run_id, pinned_at=datetime.now(timezone.utc).isoformat(),
                                       snapshot=snapshot), indent=1, default=str), encoding='utf-8')
    print(json.dumps(dict(catalogue=snapshot, indexes_loaded=warm.warm()), default=str), flush=True)
    max_usd = Decimal(str(args.max_usd))
    for repeat, rid, level in plan(list(reqs)):
        path = report_path(out, rid, level, repeat)
        if path.exists():
            continue
        if in_quiet_window(datetime.now(timezone.utc)):
            print(json.dumps(dict(stopped='nightly catalogue window (00:50-02:30 UTC); re-run after 02:30')), flush=True)
            return 3
        used = spent(out)
        if used + RUN_RESERVE_USD > max_usd:
            print(json.dumps(dict(stopped='spend cap', spent_usd=str(used), max_usd=str(max_usd))), flush=True)
            return 4
        lim = limits(level)
        web = SafeWeb()
        search = ShopSearch(web, weights=warm.weights, catalog_first=True)
        search.snapshot_status = snapshot
        agent = ScoutAgent(provider, web=web, search=search, budget_factory=ledger_budget, scope='listed',
                           config=RunConfig(research_until_s=lim['research_until_s'], final_by_s=lim['final_by_s']))
        agent.data_bytes = data_allowance(provider)
        stamp = time.strftime('%Y%m%dT%H%M%S', time.gmtime())
        request = dict(reqs[rid], run_id=f'c388-{rid.lower()}-t{level}-r{repeat}-{stamp}')
        try:
            result = agent.run(request)
        except Exception as exc:  # noqa: BLE001 - a crash is recorded; the run may be repeated on resume
            row = dict(id=rid, level=level, repeat=repeat, status='crashed', error=f'{type(exc).__name__}: {exc}'[:300])
        else:
            report = dict(result.public(), arm='A', price_scope='listed', search='catalogue', limits=lim, repeat=repeat)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
            row = dict(summary_row('A', reqs[rid], result), level=level, repeat=repeat, run_id=request['run_id'])
            if any(c['status'] == 'insufficient_credits' for c in result.model_calls):
                print(json.dumps(dict(stopped='insufficient credits')), flush=True)
                return 2
        row['at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
        with (out / 'rows.jsonl').open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
        print(json.dumps(row, ensure_ascii=False, default=str), flush=True)
        time.sleep(args.gap)
    print(json.dumps(dict(done=True, spent_usd=str(spent(out)))), flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('plan')
    r = sub.add_parser('run')
    r.add_argument('--out', required=True)
    r.add_argument('--ids', nargs='*')
    r.add_argument('--catalog-run', default=None)
    r.add_argument('--max-usd', type=float, default=6.5, help='stop before the run spend could pass this')
    r.add_argument('--gap', type=float, default=8.0)
    args = ap.parse_args(argv)
    if args.cmd == 'plan':
        ids = [x['id'] for x in development_requests()]
        for repeat, rid, level in plan(ids):
            print(json.dumps(dict(repeat=repeat, id=rid, **limits(level))))
        return 0
    return run(args)


if __name__ == '__main__':
    raise SystemExit(main())
