"""Health checks on the daily seller catalogue, posted as comments on the ``catalogue-health`` issue.

Checks (``check`` in the alert):

=================  ==================================================================  ================
check              alert when                                                          value
=================  ==================================================================  ================
``read_status``    a shop ended the run failed, rate-limited or in another non-ok      the status
                   state (``skipped`` is not an alert), or a live shop wrote no        (``not in
                   report line: the refresh was killed or cut short before it          report``)
                   finished that shop (#408)
``row_count``      a shop's priced rows are under 70% of their median over the         the priced row
                   previous 7 days (unpriced rows are not counted, #375)               count
``priced_share``   a shop's priced share is more than 20 points under that median      the share, in %
``run_deadline``   the scheduled run had not finished by 06:00 Beirut                  finish time, or
                                                                                       "unfinished" /
                                                                                       "not started"
``budget``         the ledger cut shops off in this run: the calculated daily cap      how many shops
                   or a shop's own nightly allowance ran out (#538); the comment       were cut off
                   names every shop cut off and why
``catch_up_budget``  the week's catch-up allowance ran out with shops still queued     how many shops
                   (posted by the catch-up job, ``app.scout.catalog_catchup``)         are still queued
``catch_up_stuck``  shops in the reading queue failed several reads in a row (#575)    how many shops
``not_fresh``      live shops whose newest catalogue is not a complete read: one       how many shops
                   comment names every one, its reason and its read time (#575)
=================  ==================================================================  ================

A shop cut off by the budget appears in the one ``budget`` alert, not in a ``read_status`` alert of its own.
A shop the nightly run skipped because its first read is unfinished (``catch_up_pending``, #538) or because
``nightly_refresh`` is off is not an alert: the catch-up job reads the first, and the run summary lists both.

Only a shop read this run (status ``ok``, a fresh snapshot) is judged on size and price share. A shop
skipped by the nightly run (``nightly_refresh: false``, #364), stopped by its budget (``budget``) or by
the evaluation lock (``stopped``), or failed carries an earlier file or a partial read: it raises at most
``read_status``, and the baseline uses fresh snapshots only.

A shop with no report line (``not in report``, or no entry at all) was not finished by the refresh: a step
timeout or a cancelled job killed it mid-shop, and its partial or earlier file was published not fresh. Each
such shop raises ``read_status`` with value ``not in report``, unless the directory says the nightly run
does not read it (disabled, ``nightly_refresh: false``) or it is not in the directory any more. Trial shops
are read nightly and do alert. A budget or evaluation-lock stop writes its own report line (``budget``,
``stopped``) and is not this case. When no shop reported at all, the one whole-run ``no report`` alert
stands for them all.

The size check counts priced rows because unpriced listings come and go with the reader: since #356 the
catalogue drops them, which shrank some shops' rows by half with no fewer priced products (#375).

Every alert comment carries one JSON line, the contract the repair agent (#311) reads::

    {"shop_id": "<id or null for the whole run>", "check": "<check>", "value": <value>, "run_id": "<id or null>"}

Commands::

    python -m app.scout.catalog_health check --run <run_id>   after publish
    python -m app.scout.catalog_health deadline               the 06:00 Beirut watchdog
    python -m app.scout.catalog_health automatic-today        exit 4 when today's automatic run succeeded

An automatic run has trigger ``schedule``: GitHub's cron or the outside timer (#372). ``automatic-today``
counts only an automatic run that finished and published at least one fresh shop (#538): a run that started
and failed (never finished, abandoned, or nothing fresh) lets the 01:47 backup go ahead. Runs of the refresh
job never overlap (one concurrency group), so an unfinished run seen by the backup has died.

Alerts are posted with ``GITHUB_TOKEN`` to ``GITHUB_REPOSITORY``; without a token they are only
printed. An alert already on the issue (same shop, check and run) is not posted again.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
import json
import os
from statistics import median
import sys
import urllib.error
import urllib.parse
import urllib.request

from app.scout import shops as shop_dir
from app.scout.catalog_store import (CatalogStore, NOT_IN_REPORT, RETIRED, StoreError, as_utc, is_abandoned, is_fresh,
                                     redact, utcnow, ENV)

LABEL = 'catalogue-health'
ROW_SHARE = 0.70          # priced rows under 70% of the 7-day median
PRICED_DROP = 20.0        # priced share down by more than 20 points
WINDOW = timedelta(days=7)
DEADLINE = time(6, 0)     # Beirut wall-clock time
OK_STATUSES = {'ok', 'skipped', RETIRED}
BUDGET_STATUS = 'budget'
ALREADY_RAN_EXIT = 4      # `automatic-today`: today's automatic run already exists

try:
    from zoneinfo import ZoneInfo
    BEIRUT = ZoneInfo('Asia/Beirut')
except Exception:          # no time zone database: winter time, the schedule's own assumption
    BEIRUT = timezone(timedelta(hours=2), 'Asia/Beirut')


@dataclass(frozen=True)
class Alert:
    shop_id: str | None
    check: str
    value: object
    run_id: str | None
    detail: str = ''

    def line(self) -> str:
        return json.dumps(dict(shop_id=self.shop_id, check=self.check, value=self.value, run_id=self.run_id),
                          ensure_ascii=False)

    def key(self) -> tuple:
        return self.shop_id, self.check, self.run_id

    def comment(self) -> str:
        subject = f'`{self.shop_id}`' if self.shop_id else 'the whole run'
        run = f' Run `{self.run_id}`.' if self.run_id else ''
        return (f'Catalogue health alert: **{self.check}** for {subject}.\n\n{self.detail}{run}\n\n'
                f'```json\n{self.line()}\n```\n')


def deadline_for(started: datetime) -> datetime:
    """06:00 Beirut on the Beirut date the run started, in UTC."""
    local_day = as_utc(started).astimezone(BEIRUT).date()
    return datetime.combine(local_day, DEADLINE, tzinfo=BEIRUT).astimezone(timezone.utc)


def beirut_midnight(now: datetime) -> datetime:
    return datetime.combine(as_utc(now).astimezone(BEIRUT).date(), time(0), tzinfo=BEIRUT).astimezone(timezone.utc)


def baseline(store: CatalogStore, run: dict) -> dict[str, dict]:
    """Each shop's medians over fresh snapshots from the 7 days before this run (this run excluded):
    ``priced`` (priced rows) and ``share`` (priced share in %, None without rows)."""
    since = run['started_at'] - WINDOW
    priced: dict[str, list[int]] = {}
    shares: dict[str, list[float]] = {}
    for s in store.snapshots(since=since):
        if s.run_id == run['run_id'] or not s.fresh or s.started_at >= run['started_at']:
            continue
        priced.setdefault(s.shop_id, []).append(s.priced_count)
        if s.row_count:
            shares.setdefault(s.shop_id, []).append(100.0 * s.priced_count / s.row_count)
    return {shop: dict(priced=median(values), share=median(shares[shop]) if shares.get(shop) else None)
            for shop, values in priced.items()}


def nightly_shops(directory: list) -> set[str]:
    """The shop ids the nightly refresh reads: enabled, with ``nightly_refresh`` on (trial shops included)."""
    return {s.shop_id for s in directory
            if getattr(s, 'enabled', True) and getattr(s, 'nightly_refresh', True)}


def unreported(run: dict, directory: list | None) -> dict[str, str]:
    """The shops this run should have reported and did not, with why: {shop_id: detail}.

    Without a directory, every shop the run recorded with no report line. With one, only the shops the
    nightly refresh reads, and also those the run has no entry for at all (killed before their first save)."""
    def silent(entry: dict) -> bool:
        return str(entry.get('status', '')).lower() in ('', NOT_IN_REPORT)
    live = None if directory is None else nightly_shops(directory)
    out = {}
    for shop_id, s in run['shops'].items():
        if silent(s) and (live is None or shop_id in live):
            held = ' Its partial or earlier file was published, not fresh.' if s.get('published') else ''
            out[shop_id] = f'The shop wrote no report line: the refresh was killed or cut short in this shop.{held}'
    for shop_id in sorted((live or set()) - set(run['shops'])):
        out[shop_id] = ('The shop wrote no report line and published no file: the refresh was killed or cut '
                        'short before it saved anything for this shop.')
    return out


def check_run(store: CatalogStore, run_id: str, *, directory: list | None = None) -> list[Alert]:
    """The run's alerts. ``directory`` is the shop directory (``shops.load()``); the command passes it so that
    a live shop with no report line is told apart from a skipped or retired one (#408)."""
    run = store.run(run_id)
    if run is None:
        raise StoreError('unknown run id')
    alerts: list[Alert] = []
    no_report = all(str(s.get('status', '')).lower() in ('', NOT_IN_REPORT) for s in run['shops'].values())
    if no_report:
        alerts.append(Alert(None, 'read_status', 'no report', run_id,
                            'The refresh reported no shop: it did not run or stopped before its first shop.'))
    silent = {} if no_report else unreported(run, directory)
    for shop_id in sorted(set(run['shops']) | set(silent)):
        if shop_id in silent:
            alerts.append(Alert(shop_id, 'read_status', NOT_IN_REPORT, run_id, silent[shop_id]))
            continue
        s = run['shops'][shop_id]
        status = str(s.get('status', '')).lower()
        if status and status not in OK_STATUSES and status not in (NOT_IN_REPORT, BUDGET_STATUS):
            why = f" Reason: {s['reason']}." if s.get('reason') else ''
            alerts.append(Alert(shop_id, 'read_status', status, run_id,
                                f'The shop ended the run with status `{status}`.{why}'))
    cut = budget_alert(run)
    if cut is not None:
        alerts.append(cut)
    base = baseline(store, run)
    for snap in store.snapshots(run_id=run_id):
        b = base.get(snap.shop_id)
        if not snap.fresh or not b:   # not read this run (skipped, budget, stopped, failed): no size alerts
            continue
        if snap.priced_count < ROW_SHARE * b['priced']:
            alerts.append(Alert(snap.shop_id, 'row_count', snap.priced_count, run_id,
                                f"{snap.priced_count} priced rows ({snap.row_count} rows in all) against a 7-day "
                                f"median of {b['priced']:g} priced rows (alert under {ROW_SHARE:.0%})."))
        if snap.row_count and b['share'] is not None:
            share = round(100.0 * snap.priced_count / snap.row_count, 1)
            if b['share'] - share > PRICED_DROP:
                alerts.append(Alert(snap.shop_id, 'priced_share', share, run_id,
                                    f"{share:.1f}% of rows priced against a 7-day median of {b['share']:.1f}% "
                                    f'(alert when down more than {PRICED_DROP:g} points).'))
    # A scheduled run started after 06:00 Beirut (a late or proving run) is the watchdog's business, not an alert
    # of its own: the watchdog has already reported that day's missing run.
    deadline = deadline_for(run['started_at'])
    if (run['trigger'] == 'schedule' and run['finished_at'] and run['finished_at'] > deadline
            and run['started_at'] < deadline):
        alerts.append(Alert(None, 'run_deadline', run['finished_at'].isoformat(), run_id,
                            'The scheduled run finished after 06:00 Beirut.'))
    return alerts


def budget_alert(run: dict) -> Alert | None:
    """One ``budget`` alert naming every shop the ledger cut off in this run (status ``budget``), or None."""
    cut = {sid: s for sid, s in run['shops'].items() if str(s.get('status', '')).lower() == BUDGET_STATUS}
    if not cut:
        return None
    from app.scout.catalog_budget import daily_cap
    lines = '\n'.join(f"- `{sid}`: {str(s.get('reason') or 'no reason recorded')[:200]}" for sid, s in sorted(cut.items()))
    return Alert(None, 'budget', len(cut), run['run_id'],
                 f'The shared ledger cut off {len(cut)} shop(s) in this run. The calculated daily cap is '
                 f'{daily_cap():,} requests; each shop may also book at most its own nightly allowance (#538). '
                 f'Shops cut off:\n\n{lines}\n\nTheir partial files were published, not fresh, with their last '
                 'complete read time.')


def catch_up_budget_alert(week: str, queued: list[str], run_id: str | None = None) -> Alert:
    """The week's catch-up allowance ran out with shops still waiting for their first read (#538)."""
    from app.scout.catalog_budget import CATCH_UP_WEEKLY
    names = ', '.join(f'`{s}`' for s in queued)
    return Alert(None, 'catch_up_budget', len(queued), run_id,
                 f'The catch-up allowance of week {week} ({CATCH_UP_WEEKLY:,} requests) ran out with '
                 f'{len(queued)} shop(s) still queued: {names}. They are read when the next week starts, or '
                 'sooner if the allowance is raised in app/scout/catalog_budget.py.')


def stuck_alert(stuck: dict[str, str]) -> Alert:
    """Shops in the reading queue whose reads keep failing (#575): {shop_id: last reason}."""
    lines = '\n'.join(f'- `{sid}`: {why[:200]}' for sid, why in sorted(stuck.items()))
    return Alert(None, 'catch_up_stuck', len(stuck), None,
                 f'{len(stuck)} shop(s) in the reading queue failed several reads in a row with no progress. They are '
                 f'still tried, after every other shop:\n\n{lines}\n\n')


def not_fresh_alert(store: CatalogStore, run: dict, directory: list) -> Alert | None:
    """Every live shop whose newest snapshot is not a complete read, or that has none (#575)."""
    newest = {}
    for s in store.snapshots():   # newest first
        newest.setdefault(s.shop_id, s)
    lines = []
    for shop in sorted(directory, key=lambda s: s.shop_id):
        if not getattr(shop, 'enabled', True) or getattr(shop, 'trial', False):
            continue
        snap = newest.get(shop.shop_id)
        if snap is not None and snap.fresh:
            continue
        entry = run['shops'].get(shop.shop_id) or {}
        why = entry.get('reason') or entry.get('status') or 'not read in this run'
        last = snap.fetched_at.isoformat(timespec='minutes') if snap is not None and snap.fetched_at else 'none'
        lines.append(f'- `{shop.shop_id}`: {str(why)[:160]} (catalogue read time: {last})')
    if not lines:
        return None
    return Alert(None, 'not_fresh', len(lines), run['run_id'],
                 f'{len(lines)} live shop(s) are not fresh after this run:\n\n' + '\n'.join(lines) + '\n\n')


def succeeded(run: dict) -> bool:
    """A run that finished, was not abandoned and published at least one fresh shop."""
    return (run['finished_at'] is not None and not is_abandoned(run)
            and any(is_fresh(s) and s.get('published', True) for s in run['shops'].values()))


def automatic_run_today(store: CatalogStore, now: datetime | None = None) -> dict | None:
    """Today's (Beirut date) automatic run that succeeded, or None.

    The outside timer (#372) and GitHub's backup cron both start automatic runs; the second one skips when the
    first succeeded. A started run that failed (#538) does not count, so the backup goes ahead."""
    now = as_utc(now) or utcnow()
    today = now.astimezone(BEIRUT).date()
    todays = [r for r in store.runs(since=beirut_midnight(now)) if r['trigger'] == 'schedule'
              and r['started_at'].astimezone(BEIRUT).date() == today and succeeded(r)]
    return todays[-1] if todays else None   # runs() lists newest first: the day's first good run


def check_deadline(store: CatalogStore, now: datetime | None = None) -> list[Alert]:
    """The watchdog: after 06:00 Beirut, today's scheduled run must have finished."""
    now = as_utc(now) or utcnow()
    today = now.astimezone(BEIRUT).date()
    deadline = datetime.combine(today, DEADLINE, tzinfo=BEIRUT).astimezone(timezone.utc)
    if now < deadline:
        return []
    todays = [r for r in store.runs(since=beirut_midnight(now)) if r['trigger'] == 'schedule'
              and r['started_at'].astimezone(BEIRUT).date() == today]
    if any(r['finished_at'] and r['finished_at'] <= deadline for r in todays):
        return []
    if store.locks_between(beirut_midnight(now), now):   # an evaluation window skipped the run (#324)
        return []
    if not todays:
        return [Alert(None, 'run_deadline', 'not started', None,
                      f'No scheduled catalogue run had started on {today:%Y-%m-%d} by 06:00 Beirut.')]
    latest = todays[0]
    value = latest['finished_at'].isoformat() if latest['finished_at'] else 'unfinished'
    return [Alert(None, 'run_deadline', value, latest['run_id'],
                  'The scheduled run had not finished by 06:00 Beirut.')]


# ---- GitHub -----------------------------------------------------------------------------------------
class GitHub:
    """The few issue calls the alerts need, with the Actions token."""

    def __init__(self, token: str, repo: str, api: str = 'https://api.github.com'):
        self.token, self.repo, self.api = token, repo, api.rstrip('/')

    def _call(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(self.api + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Authorization': f'Bearer {self.token}',
                                              'Accept': 'application/vnd.github+json',
                                              'X-GitHub-Api-Version': '2022-11-28',
                                              'User-Agent': 'techscout-catalogue-health'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b'null')

    def find_issue(self, label: str) -> int | None:
        q = urllib.parse.urlencode(dict(labels=label, state='open', per_page=20, sort='created', direction='asc'))
        issues = [i for i in self._call('GET', f'/repos/{self.repo}/issues?{q}') if 'pull_request' not in i]
        return issues[0]['number'] if issues else None

    def comments(self, issue: int, since: datetime) -> list[str]:
        out, page = [], 1
        while page <= 10:
            q = urllib.parse.urlencode(dict(since=since.strftime('%Y-%m-%dT%H:%M:%SZ'), per_page=100, page=page))
            batch = self._call('GET', f'/repos/{self.repo}/issues/{issue}/comments?{q}')
            out += [c.get('body') or '' for c in batch]
            if len(batch) < 100:
                break
            page += 1
        return out

    def comment(self, issue: int, body: str) -> None:
        self._call('POST', f'/repos/{self.repo}/issues/{issue}/comments', dict(body=body))


def posted_keys(bodies: list[str]) -> set[tuple]:
    keys = set()
    for body in bodies:
        for line in body.splitlines():
            line = line.strip()
            if line.startswith('{') and '"check"' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                keys.add((d.get('shop_id'), d.get('check'), d.get('run_id')))
    return keys


def post(alerts: list[Alert], github, *, since: datetime, issue: int | None = None) -> dict:
    """Post each alert not already on the issue since ``since``. Returns counts."""
    if not alerts:
        return dict(alerts=0, posted=0, already=0)
    issue = issue or github.find_issue(LABEL)
    if issue is None:
        raise StoreError(f'no open issue labelled {LABEL}')
    seen = posted_keys(github.comments(issue, since=as_utc(since)))
    posted = already = 0
    for a in alerts:
        if a.key() in seen:
            already += 1
            continue
        github.comment(issue, a.comment())
        seen.add(a.key())
        posted += 1
    return dict(alerts=len(alerts), posted=posted, already=already, issue=issue)


def github_from_env() -> GitHub | None:
    token, repo = os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    return GitHub(token, repo) if token and repo else None


def load_directory() -> list | None:
    """The shop directory, or None when it cannot be read: every unreported shop then alerts (#408)."""
    try:
        return shop_dir.load()
    except (OSError, ValueError, TypeError) as exc:
        print(f'catalog_health: the shop directory could not be read ({type(exc).__name__}); every shop '
              'without a report line is alerted', file=sys.stderr)
        return None


def main(argv: list[str] | None = None, store: CatalogStore | None = None, github=None,
         directory: list | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m app.scout.catalog_health')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('check')
    p.add_argument('--run', required=True)
    p.add_argument('--issue', type=int)
    p.add_argument('--dry-run', action='store_true', help='print alerts without posting them')
    p = sub.add_parser('deadline')
    p.add_argument('--issue', type=int)
    p.add_argument('--dry-run', action='store_true')
    sub.add_parser('automatic-today', help=f'exit {ALREADY_RAN_EXIT} when today\'s automatic run already succeeded')
    args = parser.parse_args(argv)
    url = None
    try:
        store = store or CatalogStore.from_env()
        url = store.url
        store.create()
        if args.command == 'automatic-today':
            run = automatic_run_today(store)
            print(json.dumps(dict(run_id=run['run_id'], started_at=run['started_at'].isoformat(),
                                  finished_at=run['finished_at'].isoformat() if run['finished_at'] else None)
                             if run else dict(run_id=None)))
            return ALREADY_RAN_EXIT if run else 0
        if args.command == 'check':
            directory = directory if directory is not None else load_directory()
            alerts = check_run(store, args.run, directory=directory)
            run = store.run(args.run)
            stale = not_fresh_alert(store, run, directory) if directory is not None and run['finished_at'] else None
            alerts += [stale] if stale is not None else []
            since = run['started_at'] - timedelta(hours=1)
        else:
            alerts = check_deadline(store)
            since = beirut_midnight(utcnow())
        for a in alerts:
            print(a.line())
        github = None if args.dry_run else (github or github_from_env())
        if github is None:
            print(json.dumps(dict(alerts=len(alerts), posted=0, note='not posted (no GitHub token or --dry-run)')))
        else:
            issue = args.issue or (int(os.environ['CATALOG_HEALTH_ISSUE'])
                                   if os.environ.get('CATALOG_HEALTH_ISSUE', '').isdigit() else None)
            print(json.dumps(post(alerts, github, since=since, issue=issue)))
        return 0
    except StoreError as exc:
        print(f'catalog_health: {exc}', file=sys.stderr)
        return 1
    except urllib.error.HTTPError as exc:
        print(f'catalog_health: GitHub answered HTTP {exc.code}', file=sys.stderr)
        return 1
    except Exception as exc:   # never print connection details
        print(f'catalog_health: {type(exc).__name__}: {redact(exc, url or os.environ.get(ENV))}'[:600],
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
