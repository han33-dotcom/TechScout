"""The automatic catch-up job: first reads and unfinished catch-up passes, one shop at a time (#538).

The nightly run only refreshes. A sitemap shop whose first read is unfinished (no catalogue file yet, a
catch-up pass still open, or more than ``UNREAD_FIRST_READ`` pages never read; ``catalog_refresh.first_read_left``)
is skipped there and read here instead:

1. **Queue** (``plan_queue``): every enabled shop with an unfinished first read, trial shops included. Shops
   with an open pass come first (finish what was started), then the fewest unread pages first, so a shop is
   finished and published before the next one starts. ``CATCH_UP_SKIP`` (comma-separated shop ids) leaves
   shops alone, e.g. while someone reads them by hand.
2. **Reads** (``read_queue``): one shop at a time, in catch-up mode, at the normal per-shop limits (one
   request every 2 s, the shared ledger's 45 a minute and 2 at once), within the job's page budget. A new
   pass reads only the pages never read (``ShopRefresh(first_read=True)``), not the pages the nightly run
   already reads. A shop stops when its pass is complete; the next one starts with what is left of the budget. Every request is
   booked in the weekly ``catalogue:catch-up:<ISO week>`` scope (``catalog_budget.CATCH_UP_WEEKLY``).
3. **Publish** (``publish``): the shop files read in the job are published as one catalogue run (mode
   ``catch-up``, trigger ``catch-up``). A shop whose pass is complete is published fresh; a pass with pages
   left is published partial, not fresh, with its last complete read time, and is picked up by the next job.
4. **Alerts**: when the week's allowance runs out with shops still queued, a ``catch_up_budget`` alert goes
   to the catalogue-health issue (#318).

The selection and the reads run the same way on a GitHub runner (``run``) and on the AWS demo server
(``server``), where the scheduled job runs through the #532 server-read mechanism: the queue is planned on
GitHub, each shop is read by its own ``server_reads`` catalogue job (one at a time, the server's one-job rule),
and GitHub publishes. Shopify throttles GitHub's runners but serves its ``/products.json`` listing to the
server, so a Shopify shop's first read there takes a few requests. Server reads run only in the Beirut night,
clear of the nightly catalogue's window, in slots of ``SERVER_SLOT_MIN`` minutes. Nothing here bypasses robots rules or bot challenges: the reads are ``ShopRefresh``'s.

Commands::

    python -m app.scout.catalog_catchup plan                 the queue, from the latest published files
    python -m app.scout.catalog_catchup run [--minutes N] [--dry-run]   read and publish here (GitHub runner)
    python -m app.scout.catalog_catchup server [--minutes N] [--dry-run]   each shop read by a server job (#532)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Callable

from app.scout.catalog_budget import UNREAD_FIRST_READ
from app.scout.catalog_refresh import PAGE_INTERVAL_S, ShopRefresh, first_read_left, unread_pages, utc_iso

SKIP_ENV = 'CATCH_UP_SKIP'
DEFAULT_MINUTES = 28        # one job: about 800 pages, so it ends before the next server job's slot
MIN_PAGES = 30              # a shop is not started with fewer pages than this left in the job
SECONDS_PER_PAGE = PAGE_INTERVAL_S * 1.15   # pacing plus the ledger and the page itself
OVERHEAD_S = 120            # downloading files, the sitemap walk, publishing
STOP_STATUSES = {'budget', 'stopped'}       # the week's allowance is used up, or an evaluation lock started
COUNT_KEYS = ('shop_id', 'status', 'partial', 'read', 'planned', 'catch_up_left', 'rows', 'priced', 'requests',
              'ledger_booked', 'seconds')


@dataclass(frozen=True)
class Queued:
    shop_id: str
    why: str
    unread: int
    open_pass: bool


def skipped_ids(environ: dict | None = None) -> set[str]:
    raw = (environ if environ is not None else os.environ).get(SKIP_ENV, '')
    return {s.strip() for s in raw.split(',') if s.strip()}


def read_file(folder: Path, shop_id: str) -> dict | None:
    try:
        payload = json.loads((Path(folder) / f'{shop_id}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def plan_queue(directory: list, folder: Path, *, skip: set[str] = frozenset()) -> list[Queued]:
    """The shops with an unfinished first read, in the order they are read. ``folder`` holds each shop's
    latest catalogue file (``catalog_store fetch``)."""
    out = []
    for shop in directory:
        if not getattr(shop, 'enabled', True) or shop.shop_id in skip:
            continue
        payload = read_file(folder, shop.shop_id)
        why = first_read_left(shop, payload)
        if why is None:
            continue
        catch_up = (payload or {}).get('catch_up')
        open_pass = isinstance(catch_up, dict) and not catch_up.get('complete')
        out.append(Queued(shop.shop_id, why, unread_pages(payload or {}), open_pass))
    # Finish what was started; then the shop closest to complete; never-read shops (no file) last.
    return sorted(out, key=lambda q: (not q.open_pass, q.why == 'no catalogue file yet', q.unread, q.shop_id))


def page_budget(minutes: float) -> int:
    """How many page reads fit in a job of ``minutes`` at the normal per-shop pace."""
    return max(0, math.floor((minutes * 60 - OVERHEAD_S) / SECONDS_PER_PAGE))


def read_queue(web, shops: list, *, cache_dir: Path, pages: int, now=lambda: datetime.now(timezone.utc),
               sleep=time.sleep, emit: Callable[[dict], None] | None = None,
               clock: Callable[[], float] = time.monotonic, deadline: float | None = None) -> list[dict]:
    """Read the queued shops one at a time in catch-up mode, within ``pages`` page reads in all (and before
    ``deadline`` on ``clock``, when given). Stops at a shop the ledger stopped (the week's allowance is out,
    or an evaluation lock started): the shops after it stay queued. One report per shop that was started."""
    reports, left = [], pages
    for shop in shops:
        if left < MIN_PAGES or (deadline is not None and clock() >= deadline):
            break
        report = ShopRefresh(web, shop, cache_dir=cache_dir, mode='catch-up', now=now, sleep=sleep,
                             max_pages=left, first_read=True).run()
        report['catch_up_job'] = True
        left -= int(report.get('read') or 0)
        reports.append(report)
        if emit:
            emit(report)
        if report.get('status') in STOP_STATUSES:
            break
    return reports


def queue_left(queue: list[Queued], reports: list[dict]) -> list[str]:
    """Shops still waiting after the job: not started, or started and not complete."""
    done = {r['shop_id'] for r in reports if r.get('status') == 'ok' and not r.get('partial')}
    return [q.shop_id for q in queue if q.shop_id not in done]


def week_of(now: datetime) -> str:
    year, week, _ = now.astimezone(timezone.utc).date().isocalendar()
    return f'{year}-W{week:02d}'


def budget_alerts(queue: list[Queued], reports: list[dict], *, run_id: str | None, now: datetime) -> list:
    """A ``catch_up_budget`` alert when the week's allowance ran out with shops still queued."""
    from app.scout.catalog_health import catch_up_budget_alert
    out_of_budget = any(r.get('status') == 'budget' for r in reports)
    waiting = queue_left(queue, reports)
    return [catch_up_budget_alert(week_of(now), waiting, run_id)] if out_of_budget and waiting else []


def publish(store, run_id: str, folder: Path, reports: list[dict]) -> dict:
    """Publish the shop files this job read as its catalogue run. Files of shops it did not read are left out."""
    from app.scout.catalog_store import read_report
    read = {r['shop_id'] for r in reports}
    with tempfile.TemporaryDirectory() as tmp:
        sub = Path(tmp)
        for sid in read:
            src = Path(folder) / f'{sid}.json'
            if src.is_file():
                shutil.copyfile(src, sub / src.name)
        report_file = sub / '_report.jsonl'
        report_file.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in reports), encoding='utf-8')
        parsed, errors = read_report(report_file)
        report_file.unlink()
        return store.publish(sub, report=parsed, report_errors=errors, run_id=run_id)


def shop_lines(queue: list[Queued]) -> list[str]:
    return [f'{q.shop_id}: {q.why}' + (' (pass open)' if q.open_pass else '') for q in queue]


# ---- on the AWS demo server (#532) -------------------------------------------------------------------
SERVER_SLOT_MIN = 25        # one scheduled slot: ends before the shop trial's next hourly server job
SERVER_MIN_LEFT_S = 300     # a shop's server job is not started with less of the slot left


def read_report_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def run_server(*, runner, store, directory: list, entries: list[dict], work: Path, now: datetime,
               minutes: float = SERVER_SLOT_MIN, clock: Callable[[], float] = time.monotonic,
               say: Callable[[str], None] = print) -> tuple[int, list[Queued], list[dict], list]:
    """The scheduled catch-up on the demo server: the queue is planned here (GitHub), then each shop is read
    by its own server job (``server_reads`` catalogue job, catch-up mode, never-read pages only, Shopify's
    listing when Shopify serves it there), one shop at a time, within the slot and clear of the nightly run.
    Each shop read is published here as its own catch-up run. Returns (exit code, queue, reports, alerts)."""
    from datetime import timedelta
    from app.scout import server_reads as sr
    from app.scout.catalog_store import live_shop_ids
    latest = work / 'latest'
    store.fetch(latest, only=live_shop_ids(directory))
    queue = plan_queue(directory, latest, skip=skipped_ids())
    say(json.dumps(dict(queued=len(queue), where='aws-demo')))
    for line in shop_lines(queue):
        say('  ' + line)
    if not queue:
        return 0, queue, [], []
    window = min(sr.trial_window(now), timedelta(minutes=minutes))
    if window.total_seconds() < SERVER_MIN_LEFT_S * 2:
        say(f'not now: {int(window.total_seconds() // 60)} min of the server window left')
        return sr.NOT_NOW, queue, [], []
    give_up = clock() + window.total_seconds()
    pages = page_budget(window.total_seconds() / 60)
    reports: list[dict] = []
    for q in queue:
        left_s = give_up - clock()
        if pages < MIN_PAGES or left_s < SERVER_MIN_LEFT_S:
            break
        run_id = store.begin(mode='catch-up', trigger='catch-up')
        spec = sr.catalogue_spec(entries, [q.shop_id], run_id=run_id, mode='catch-up', max_pages=pages,
                                 first_read=True)
        out = work / q.shop_id
        try:
            code = runner.run_job(spec, seconds=int(left_s), out_dir=out)
        except sr.ServerError:
            store.abandon(run_id, 'the server catch-up read did not finish (#538)')
            raise
        report = next((r for r in read_report_lines(out / 'out' / 'report.jsonl') if r.get('shop_id') == q.shop_id),
                      None)
        if code != 0 or report is None:
            store.abandon(run_id, f'server catch-up job exit {code}, no report line (#538)')
            say(f'{q.shop_id}: the server job ended with exit {code} and no report line')
            return 1, queue, reports, []
        report.update(read_from='aws-demo', catch_up_job=True)
        say(json.dumps({k: report.get(k) for k in COUNT_KEYS}))
        say(json.dumps(publish(store, run_id, out / 'out' / 'catalog', [report])))
        reports.append(report)
        pages -= int(report.get('read') or 0)
        if report.get('status') in STOP_STATUSES:
            break
    alerts = budget_alerts(queue, reports, run_id=None, now=now)
    return 0, queue, reports, alerts


# ---- command line (GitHub runner) ------------------------------------------------------------------
def _minutes(args: list[str]) -> float:
    if '--minutes' in args:
        i = args.index('--minutes')
        value = float(args[i + 1])
        del args[i:i + 2]
        return value
    return DEFAULT_MINUTES


def main(argv: list[str]) -> int:
    from app.scout import shops as shop_dir
    from app.scout.catalog import CACHE_DIR, LOCKED_EXIT, active_eval_lock, open_ledger
    from app.scout.catalog_health import github_from_env, post
    from app.scout.catalog_refresh import LedgerBooking, catalogue_web
    from app.scout.catalog_store import CatalogStore, live_shop_ids, redact, ENV
    args = list(argv)
    cmd = args.pop(0) if args else ''
    if cmd not in ('plan', 'run', 'server'):
        print(__doc__.split('Commands::')[1], file=sys.stderr)
        return 2
    dry = '--dry-run' in args
    args = [a for a in args if a != '--dry-run']
    try:
        minutes = _minutes(args)
    except (IndexError, ValueError):
        print('--minutes needs a number', file=sys.stderr)
        return 2
    if args:
        print(__doc__.split('Commands::')[1], file=sys.stderr)
        return 2
    store = None
    try:
        directory = shop_dir.load()
        store = CatalogStore.from_env()
        work = Path(tempfile.mkdtemp(prefix='catch-up-'))
        if cmd == 'server':
            from app.scout import admission as adm
            from app.scout import server_reads as sr
            now = datetime.now(timezone.utc)
            reason = sr.current_guard(now)
            if reason:
                print(f'not now: {reason}')
                return sr.NOT_NOW
            code, _, _, alerts = run_server(runner=sr.ServerRunner(), store=store, directory=directory,
                                            entries=adm.load_registry(), work=work, now=now,
                                            minutes=minutes if '--minutes' in argv else SERVER_SLOT_MIN)
            for a in alerts:
                print(a.line())
            github = None if dry else github_from_env()
            if alerts and github is not None:
                print(json.dumps(post(alerts, github, since=now.replace(hour=0, minute=0))))
            return code
        store.fetch(work, only=live_shop_ids(directory))
        queue = plan_queue(directory, work, skip=skipped_ids())
        print(json.dumps(dict(queued=len(queue), unread_first_read=UNREAD_FIRST_READ, pages=page_budget(minutes))))
        for line in shop_lines(queue):
            print('  ' + line)
        if cmd == 'plan' or not queue:
            return 0
        lock = active_eval_lock()
        if lock:
            print(f"catch-up: evaluation lock #{lock['issue']} is active; nothing is read", file=sys.stderr)
            return LOCKED_EXIT
        by_id = {s.shop_id: s for s in directory}
        shops = [by_id[q.shop_id] for q in queue]
        run_id = store.begin(mode='catch-up', trigger='catch-up')
        booking = LedgerBooking(open_ledger(), run_id, shops, catch_up=True, lock_check=active_eval_lock)

        def emit(report):   # counts only in the log: reasons can quote pages
            report.update(booking.finish(report['shop_id']))
            print(json.dumps({k: report.get(k) for k in COUNT_KEYS}), flush=True)
        try:
            reports = read_queue(catalogue_web(booker=booking), shops, cache_dir=work, pages=page_budget(minutes),
                                 emit=emit, deadline=time.monotonic() + minutes * 60 - OVERHEAD_S / 2)
        finally:
            booking.close()
        print(json.dumps(publish(store, run_id, work, reports)))
        alerts = budget_alerts(queue, reports, run_id=run_id, now=datetime.now(timezone.utc))
        for a in alerts:
            print(a.line())
        github = None if dry else github_from_env()
        if alerts and github is not None:
            print(json.dumps(post(alerts, github, since=datetime.now(timezone.utc).replace(hour=0, minute=0))))
        left = queue_left(queue, reports)
        print(json.dumps(dict(run_id=run_id, read=[r['shop_id'] for r in reports], still_queued=left,
                              at=utc_iso())))
        return 0
    except Exception as exc:  # noqa: BLE001 - never print connection details
        url = getattr(store, 'url', None) or os.environ.get(ENV)
        print(f'catch-up: {type(exc).__name__}: {redact(exc, url)}'[:600], file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
