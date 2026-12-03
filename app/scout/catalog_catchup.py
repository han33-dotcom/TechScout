"""The reading queue: first reads and unfinished passes of every shop, trial or live, one at a time (#538, #575).

The nightly run only refreshes. A sitemap shop whose first read is unfinished (no catalogue file yet, a
catch-up pass still open, or more than ``UNREAD_FIRST_READ`` pages never read; ``catalog_refresh.first_read_left``)
is skipped there and read here instead, and so is a trial shop of any platform with no accepted first full read:

1. **Trial shops first decided** (``shop_trials.Trials.settle``): one whose complete read is already published
   goes live, or to a ``shop-review`` issue, with no second read.
2. **Queue** (``plan_queue``): every shop with unfinished reading, except trial shops the team is looking at.
   Order: shops that failed last time go after every other shop, the longest-ago failure first; backlogs
   larger than one slot come after the rest; then open passes, then the fewest unread pages.
   ``CATCH_UP_SKIP`` (comma-separated ids) leaves shops alone.
3. **Reads** (``run_queue``): one shop at a time, in catch-up mode, at the normal per-shop limits, until the slot,
   its page budget or the weekly ``catalogue:catch-up:<ISO week>`` allowance runs out. A job is given the pages
   that fit in the time left and stops itself before that time is up. (On 2 Dec zaytoun was given 600 pages for
   20 minutes and was killed at the limit: exit 137, no report.)
4. **Publish and decide.** Each shop read is published as its own catalogue run (mode and trigger ``catch-up``):
   fresh when complete, else partial and not fresh. A trial shop's complete read is checked straight away.
   A server that is busy or low on memory is waited for within the slot; no shop is blamed.
5. **Failures don't block.** A shop whose job fails is recorded in its run and skipped; the rest are still read.
   ``STUCK_AFTER`` failures in a row with no progress post a ``catch_up_stuck`` alert on #318.
6. **Budget.** When the week's allowance runs out with shops queued, a ``catch_up_budget`` alert is posted.

Where the reads run: in the Beirut night on the AWS demo server (``server``, #532, one job per shop, clear of
the nightly catalogue's window); by day on a GitHub runner (``run``), which leaves out the shops that refuse
GitHub: ``github_blocked`` ones and Shopify shops (#354). The Cloudflare timer starts both; GitHub's schedule
is the backup, and with ``--unless-recent`` it skips when the queue just ran. Nothing here bypasses robots rules
or bot challenges: the reads are ``ShopRefresh``'s.

Commands::

    python -m app.scout.catalog_catchup plan                 the queue and the trial shops' steps; reads nothing
    python -m app.scout.catalog_catchup run [--minutes N] [--unless-recent]      read on this GitHub runner
    python -m app.scout.catalog_catchup server [--minutes N] [--unless-recent]   read on the demo server (#532)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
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
from app.scout.catalog_refresh import OUT_OF_TIME, PAGE_INTERVAL_S, ShopRefresh, first_read_left, unread_pages

SKIP_ENV = 'CATCH_UP_SKIP'
DEFAULT_MINUTES = 28        # `run` without --minutes
BACKLOG = 600               # more unread pages than about half a slot holds: read after every smaller shop
STUCK_AFTER = 3             # failed reads in a row with no progress: reported on #318
RECENT = timedelta(minutes=45)   # --unless-recent: the queue ran this recently, so a backup start skips
HISTORY = timedelta(days=7)      # runs read for each shop's failures (runs are kept 7 days)
SKIPPED = 10                # exit code: nothing to do now, not a failure (server_reads.NOT_NOW)
BUSY_WAIT_S = 60            # another job holds the server, or its memory is low: ask again after this long
READABLE = ('shopify', 'woocommerce', 'html', 'merchant_feed')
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
    failures: int = 0           # failed reads in a row, with no progress
    failed_at: str = ''         # when the latest of them ended


def skipped_ids(environ: dict | None = None) -> set[str]:
    raw = (environ if environ is not None else os.environ).get(SKIP_ENV, '')
    return {s.strip() for s in raw.split(',') if s.strip()}


def read_file(folder: Path, shop_id: str) -> dict | None:
    try:
        payload = json.loads((Path(folder) / f'{shop_id}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


@dataclass
class Failing:
    count: int = 0              # failed reads in a row since the last progress
    last_at: str = ''           # when the latest of them ended
    reason: str = ''


def made_progress(entry: dict) -> bool | None:
    """Whether a queue read got anywhere; None when the ledger, a lock or our own time limit stopped it."""
    status = str(entry.get('status') or '').lower()
    if entry.get('read') or (status == 'ok' and not entry.get('partial')):
        return True
    if status in STOP_STATUSES or status == OUT_OF_TIME or (status == 'ok' and 'read' not in entry):
        return None             # the last: a row written before #575
    return False


def failing_shops(store, now: datetime) -> dict[str, Failing]:
    """Each shop's failed queue reads in a row, from the catch-up runs of the last week."""
    out: dict[str, Failing] = {}
    settled: set[str] = set()
    for run in store.runs(since=now - HISTORY):   # newest first
        if run['mode'] != 'catch-up' or run['trigger'] != 'catch-up':
            continue
        for sid, entry in run['shops'].items():
            verdict = made_progress(entry)
            if sid in settled or verdict is None:
                continue
            if verdict:
                settled.add(sid)
                continue
            f = out.setdefault(sid, Failing())
            f.count += 1
            if f.count == 1:
                f.last_at = (run['finished_at'] or run['started_at']).isoformat()
                f.reason = str(entry.get('reason') or entry.get('status') or '')
    return out


def recent_run(store, now: datetime) -> str | None:
    """A queue run started or finished within ``RECENT``: a backup start has nothing to add."""
    for run in store.runs(since=now - timedelta(hours=4)):
        if run['mode'] == 'catch-up' and run['trigger'] == 'catch-up' \
                and max(run['started_at'], run['finished_at'] or run['started_at']) >= now - RECENT:
            return run['run_id']
    return None


def plan_queue(directory: list, folder: Path, *, skip: set[str] = frozenset(), trials: set[str] = frozenset(),
               failing: dict[str, Failing] | None = None, where: str = 'aws-demo') -> list[Queued]:
    """The shops with unfinished reading, in the order they are read. ``folder`` holds each shop's latest
    catalogue file (``catalog_store fetch``); ``trials`` are the trial shops with no accepted first read."""
    failing, out = failing or {}, []
    for shop in directory:
        if not getattr(shop, 'enabled', True) or shop.shop_id in skip or shop.platform not in READABLE:
            continue
        if where == 'github' and (getattr(shop, 'github_blocked', False) or shop.platform == 'shopify'):
            continue
        payload = read_file(folder, shop.shop_id)
        why = first_read_left(shop, payload)
        if why is None and shop.shop_id in trials:
            why = 'on trial, no accepted first full read'
        if why is None:
            continue
        catch_up = (payload or {}).get('catch_up')
        open_pass = isinstance(catch_up, dict) and not catch_up.get('complete')
        f = failing.get(shop.shop_id) or Failing()
        out.append(Queued(shop.shop_id, why, unread_pages(payload or {}), open_pass, f.count, f.last_at))
    return sorted(out, key=lambda q: (q.failures > 0, q.failed_at, q.unread > BACKLOG, not q.open_pass,
                                      q.why == 'no catalogue file yet', q.unread, q.shop_id))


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
                             max_pages=left, first_read=True, deadline=deadline, clock=clock).run()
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
    done = {r['shop_id'] for r in reports if r.get('status') == 'ok'
            and (not r.get('partial') or r.get('pass_complete'))}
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
    return [f'{q.shop_id}: {q.why}' + (' (pass open)' if q.open_pass else '')
            + (f' (failed {q.failures} in a row)' if q.failures else '') for q in queue]


# ---- where a shop is read ------------------------------------------------------------------------------
SERVER_SLOT_MIN = 50        # one scheduled slot: the next hourly start finds it finished
SERVER_MIN_LEFT_S = 300     # a shop's job is not started with less of the slot left (the server refuses it too)


def read_report_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


class ServerReader:
    """Reads one shop in its own job on the AWS demo server (#532)."""
    where = 'aws-demo'

    def __init__(self, runner, entries: list[dict]):
        self.runner, self.entries = runner, entries

    def read(self, shop_id: str, *, run_id: str, pages: int, seconds: int, out: Path) -> tuple[int, dict | None, Path]:
        from app.scout import server_reads as sr
        spec = sr.catalogue_spec(self.entries, [shop_id], run_id=run_id, mode='catch-up', max_pages=pages,
                                 first_read=True)
        code = self.runner.run_job(spec, seconds=seconds, out_dir=out)
        report = next((r for r in read_report_lines(out / 'out' / 'report.jsonl') if r.get('shop_id') == shop_id), None)
        return code, report, out / 'out' / 'catalog'


class LocalReader:
    """Reads one shop on this GitHub runner, from its last published file."""
    where = 'github'

    def __init__(self, directory: list, latest: Path, ledger):
        self.shops, self.latest, self.ledger = {s.shop_id: s for s in directory}, latest, ledger

    def read(self, shop_id: str, *, run_id: str, pages: int, seconds: int, out: Path) -> tuple[int, dict | None, Path]:
        from app.scout.catalog import active_eval_lock
        from app.scout.catalog_refresh import LedgerBooking, catalogue_web
        out.mkdir(parents=True, exist_ok=True)
        if (self.latest / f'{shop_id}.json').is_file():
            shutil.copyfile(self.latest / f'{shop_id}.json', out / f'{shop_id}.json')
        shop = self.shops[shop_id]
        booking = LedgerBooking(self.ledger, run_id, [shop], catch_up=True, lock_check=active_eval_lock)
        try:
            reports = read_queue(catalogue_web(booker=booking), [shop], cache_dir=out, pages=pages,
                                 deadline=time.monotonic() + seconds)
            for report in reports:
                report.update(booking.finish(shop_id))
        finally:
            booking.close()
        return 0, (reports[0] if reports else None), out


class JobFailed(Exception):
    """A shop's read ended without a usable report."""


def run_queue(*, reader, store, directory: list, trials, work: Path, now: datetime, window: timedelta,
              clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
              say: Callable[[str], None] = print) -> tuple[int, list[Queued], list[dict], list]:
    """One run of the queue. Returns (exit code, queue, reports, alerts). A shop's failure never stops it; the
    slot, the weekly allowance, an evaluation lock or a server that does not answer does."""
    from app.scout import server_reads as sr
    from app.scout.catalog_health import stuck_alert
    from app.scout.catalog_store import EvalLocked, LOCKED_EXIT, live_shop_ids, redact
    from app.scout.shop_trials import rows_of
    give_up = clock() + window.total_seconds()
    trials.settle()
    latest = work / 'latest'
    store.fetch(latest, only=live_shop_ids(directory))
    failing = failing_shops(store, now)
    queue = plan_queue(directory, latest, skip=skipped_ids() | set(trials.busy), trials=trials.pending(),
                       failing=failing, where=reader.where)
    say(json.dumps(dict(queued=len(queue), where=reader.where)))
    for line in shop_lines(queue):
        say('  ' + line)
    if not queue:
        return 0, queue, [], []
    if window.total_seconds() < SERVER_MIN_LEFT_S * 2:
        say(f'not now: {int(window.total_seconds() // 60)} min of the reading window left')
        return SKIPPED, queue, [], []
    reports, failed, code, server_errors = [], {}, 0, 0

    for q in queue:
        sid, run_id, waited, low_memory = q.shop_id, None, '', False
        try:
            while True:
                left_s = give_up - clock()
                pages = page_budget(left_s / 60)
                if pages < MIN_PAGES or left_s < SERVER_MIN_LEFT_S:
                    if run_id:
                        store.abandon(run_id, f'the server could not start a read: {waited[:150]} (#575)')
                    if low_memory:   # visible, and no shop's fault
                        say(f'::error::the demo server had too little free memory until the slot ended: {waited[:200]}')
                        code = 1
                    say('the slot is used up; the rest waits for the next run')
                    break
                run_id = run_id or store.begin(mode='catch-up', trigger='catch-up')
                try:
                    exit_code, report, folder = reader.read(sid, run_id=run_id, pages=pages, seconds=int(left_s),
                                                            out=work / sid)
                except sr.ServerBusy as exc:   # another job, or too little free memory: wait within the slot
                    low_memory = isinstance(exc, sr.ServerLowMemory)
                    if not waited:
                        say(f'{sid}: waiting for the server: {str(exc)[-200:]}')
                    waited = str(exc)
                    sleep(BUSY_WAIT_S)
                    continue
                if exit_code != 0 or report is None:
                    raise JobFailed(f'the job ended with exit {exit_code}' + ('' if report else ' and no report line'))
                report.update(read_from=reader.where, catch_up_job=True)
                say(json.dumps({k: report.get(k) for k in COUNT_KEYS}))
                say(json.dumps(publish(store, run_id, folder, [report])))
                break
        except EvalLocked as exc:
            store.abandon(run_id, str(exc)[:200])
            say('an evaluation lock started; nothing more is read or published')
            return LOCKED_EXIT, queue, reports, []
        except sr.ServerRefused as exc:   # the server, not the shop: nothing was read
            store.abandon(run_id, 'the demo server did not start the read (#575)')
            say(f'::error::the demo server did not start a read: {str(exc)[:200]}')
            code = 1
            break
        except Exception as exc:  # noqa: BLE001 - one shop never stops the queue
            text = redact(str(exc), getattr(store, 'url', None))[:200]
            reason = text if isinstance(exc, JobFailed) else f'{type(exc).__name__}: {text}'
            failed[sid] = reason
            say(f'::warning::{sid}: {reason}; the next shop is tried')
            if run_id:
                try:
                    store.abandon(run_id, f'queue read failed: {reason} (#575)',
                                  shops={sid: dict(status='failed', reason=reason, read=0)})
                except Exception as again:  # noqa: BLE001 - e.g. the run was already published
                    say(f'::warning::{sid}: the failure could not be recorded ({type(again).__name__})')
            if isinstance(exc, JobFailed):
                trials.after_read(sid, dict(shop_id=sid, status='failed', reason=reason), [], run_id=run_id,
                                  where=reader.where)
            server_errors = server_errors + 1 if isinstance(exc, sr.ServerError) else 0
            if server_errors >= 2:
                say('::error::the demo server failed twice in a row; the queue stops')
                code = 1
                break
            continue
        if left_s < SERVER_MIN_LEFT_S or pages < MIN_PAGES:
            break
        server_errors = 0
        reports.append(report)
        if made_progress(report) is False:
            failed[sid] = str(report.get('reason') or report.get('status'))
        if report.get('status') in STOP_STATUSES:
            break
        trials.after_read(sid, report, rows_of(folder, sid), run_id=run_id, where=reader.where)

    read_well = {r['shop_id'] for r in reports if r['shop_id'] not in failed}
    stuck = {q.shop_id: failed.get(q.shop_id) or failing[q.shop_id].reason for q in queue
             if q.shop_id not in read_well and q.failures + (q.shop_id in failed) >= STUCK_AFTER}
    alerts = budget_alerts(queue, reports, run_id=None, now=now)
    if stuck:
        alerts.append(stuck_alert(stuck))
    return code, queue, reports, alerts


# ---- command line --------------------------------------------------------------------------------------
def _minutes(args: list[str], default: float) -> float:
    if '--minutes' in args:
        i = args.index('--minutes')
        value = float(args[i + 1])
        del args[i:i + 2]
        return value
    return default


def main(argv: list[str]) -> int:
    from app.scout import shops as shop_dir
    from app.scout.catalog import LOCKED_EXIT, active_eval_lock, open_ledger
    from app.scout.catalog_health import github_from_env, post
    from app.scout.catalog_store import CatalogStore, live_shop_ids, redact, ENV
    args = list(argv)
    cmd = args.pop(0) if args else ''
    if cmd not in ('plan', 'run', 'server'):
        print(__doc__.split('Commands::')[1], file=sys.stderr)
        return 2
    unless_recent = '--unless-recent' in args
    args = [a for a in args if a != '--unless-recent']
    try:
        minutes = _minutes(args, SERVER_SLOT_MIN if cmd == 'server' else DEFAULT_MINUTES)
    except (IndexError, ValueError):
        print('--minutes needs a number', file=sys.stderr)
        return 2
    if args:
        print(__doc__.split('Commands::')[1], file=sys.stderr)
        return 2
    store = trials = None
    try:
        from app.scout import admission as adm
        from app.scout import server_reads as sr
        from app.scout.shop_trials import Trials
        directory = shop_dir.load()
        entries = adm.load_registry()
        store = CatalogStore.from_env()
        work = Path(tempfile.mkdtemp(prefix='catch-up-'))
        now = datetime.now(timezone.utc)
        if cmd == 'plan':
            trials = Trials(entries, store=store, skip=skipped_ids())
            store.fetch(work, only=live_shop_ids(directory))
            queue = plan_queue(directory, work, skip=skipped_ids() | set(trials.busy), trials=trials.pending(),
                               failing=failing_shops(store, now))
            print(json.dumps(dict(queued=len(queue), unread_first_read=UNREAD_FIRST_READ)))
            for line in shop_lines(queue):
                print('  ' + line)
            for sid in sorted(trials.entries):
                print(f'  trial {sid}: {trials.busy.get(sid) or sr.shop_step(sid, trials.trial(sid)).reason}')
            return 0
        if cmd == 'server':
            reason = sr.current_guard(now)
            if reason:
                print(f'not now: {reason}')
                return SKIPPED
            window = min(sr.read_window(now), timedelta(minutes=minutes))
        else:
            lock = active_eval_lock()
            if lock:
                print(f"catch-up: evaluation lock #{lock['issue']} is active; nothing is read", file=sys.stderr)
                return LOCKED_EXIT
            window = timedelta(minutes=minutes)
        if unless_recent:
            run = recent_run(store, now)
            if run:
                print(f'skipped: the reading queue ran within {int(RECENT.total_seconds() // 60)} min (run {run})')
                return SKIPPED
        reader = (ServerReader(sr.ServerRunner(), entries) if cmd == 'server' else
                  LocalReader(directory, work / 'latest', open_ledger()))
        trials = Trials(entries, store=store, skip=skipped_ids(),
                        github=sr.TrialGitHub(os.environ.get('GITHUB_REPOSITORY')))
        code, queue, reports, alerts = run_queue(reader=reader, store=store, directory=directory, trials=trials,
                                                 work=work, now=now, window=window)
        for a in alerts:
            print(a.line())
        github = github_from_env()
        if alerts and github is not None:
            print(json.dumps(post(alerts, github, since=now.replace(hour=0, minute=0))))
        print(json.dumps(dict(read=[r['shop_id'] for r in reports], still_queued=queue_left(queue, reports))))
        return code
    except Exception as exc:  # noqa: BLE001 - never print connection details
        url = getattr(store, 'url', None) or os.environ.get(ENV)
        print(f'catch-up: {type(exc).__name__}: {redact(exc, url)}'[:600], file=sys.stderr)
        return 1
    finally:
        if trials is not None:
            trials.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
