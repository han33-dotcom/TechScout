"""Read-only data for the team's overview screens (#367): the catalogue, the shop-review queue and spend.

Four read functions return plain, JSON-safe data: money as Decimal strings, times as UTC ISO 8601, and an
amount or count that is not known as null, never 0. The shapes, with an example of each, are in
``docs/overview-data.md``.

* ``catalogue_view``: every shop in the shop directory with its flags, its catalogue runs and snapshot
  counts of the last 7 days (``catalog_store``), its health alerts on the ``catalogue-health`` issue (#318),
  and its open repair pull requests and repair comments (``repair``).
* ``search_products``: the products of the latest snapshots, by title words, shop, price and stock.
* ``review_queue``: the open ``shop-review`` issues. For each shop an issue names, the admission checks that
  failed or were unclear come first, with their evidence, re-derived offline by ``admission.decide`` (the
  stored verdict is not trusted); the issue's own text, where the opener's recommendation is, comes after.
* ``spend_view``: model and fetch spend per catalogue run and per scout run from the shared ledger, against
  the campaign budget, with links to the Neon and OpenRouter dashboards.

Nothing here writes. The catalogue store is only asked for runs, snapshots and the evaluation lock. The ledger
is read with plain SELECTs on its two tables, not through ``Ledger``, whose read transaction locks the campaign
header while it reads and would hold up the catalogue's bookings. Both databases are opened read-only
(PostgreSQL ``postgresql_readonly``, SQLite ``mode=ro``), so the database itself refuses a write and a missing
SQLite file is not created. GitHub is read with ``gh api --method GET`` and the caller's own login. Decisions
stay in GitHub: the issue, the ``shop-review`` label and a pull request.

Commands (each prints one JSON document; exit 1 when a source could not be read, with why in ``errors``)::

    python -m app.scout.overview catalogue [--days 7] [--issue N]
    python -m app.scout.overview products [--title WORDS] [--shop ID] [--min-price N] [--max-price N]
                                          [--currency USD] [--stock in|out|unknown] [--limit 50] [--folder DIR]
    python -m app.scout.overview review
    python -m app.scout.overview spend [--days 7]
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Callable
import urllib.parse

from sqlalchemy import create_engine, func, make_url, select

from app.accounting import LIMITS
from app.scout import admission as adm
from app.scout import shops as shop_dir
from app.scout.catalog_budget import daily_cap
from app.scout.catalog_health import LABEL as HEALTH_LABEL
from app.scout.catalog_store import (ENV as CATALOG_ENV, MANIFEST, CatalogStore, as_utc, is_fresh, parse_time,
                                     redact, shop_files, sqlalchemy_url, utcnow)
from app.scout.repair import CHECKS, MARKER, REPAIR_PREFIX, AlertError, alert_from_comment
from app.scout.storefronts import money
from app.storage import accounting_entries as entries, accounting_state

LEDGER_URL_ENV, LEDGER_PROJECT_ENV = 'TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT'
WINDOW_DAYS = 7
REVIEW_LABEL = 'shop-review'
REPAIR_BRANCH = 'repair/'
QUOTE_CHARS = 320
SHOP_FIELDS = ('shop_id', 'name', 'origin', 'platform', 'enabled', 'trial', 'nightly_refresh', 'provenance', 'notes')
READ_FIELDS = ('status', 'reason', 'error', 'partial', 'catch_up_pending', 'retried', 'rows', 'priced', 'requests',
               'published')
STOCK = {'in': True, 'out': False, 'unknown': None}
# Admission checks whose evidence is a list of quotes in the record, and the record key that holds it.
QUOTED = {'lebanese': 'lebanese', 'currency': 'currency', 'delivery': 'delivery', 'own_stock': 'marketplace'}
DIMENSIONS = ('fetches', 'paid_calls', 'active_ms', 'usd', 'calls')   # a ledger scope's usage, in this order
DASHBOARDS = {
    'database': dict(name='Neon console: compute, storage and transfer of the ledger and catalogue databases',
                     url='https://console.neon.tech/app/projects'),
    'model_credits': dict(name='OpenRouter credits', url='https://openrouter.ai/settings/credits'),
    'model_activity': dict(name='OpenRouter activity: calls and cost per model', url='https://openrouter.ai/activity'),
}
REPAIR_MARK = re.compile(r'<!--\s*' + re.escape(MARKER) + r':\s*(\{.*?\})\s*-->')


# ---- values -------------------------------------------------------------------------------------------
def iso(value) -> str | None:
    """A UTC ISO 8601 time from a datetime or an ISO time with a zone (``catalog_store.parse_time``), or None when
    it is not known. Anything else from a file or GitHub (a number, a time without a zone, junk) is unknown: it is
    never read as epoch seconds, which would show 1970 or crash."""
    when = as_utc(value) if isinstance(value, datetime) else parse_time(value) if isinstance(value, str) else None
    return when.isoformat() if when else None


def epoch(value) -> str | None:
    """A ledger time, epoch seconds from the database clock, as UTC ISO 8601; None when it is not a usable number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def amount(value) -> str | None:
    """A known amount as a plain Decimal string; None stays None (unknown)."""
    return None if value is None else format(Decimal(str(value)), 'f')


def read_only_url(url: str) -> str:
    """A SQLite database URL opened read-only (``mode=ro``): a missing file is reported, never created, and a
    write is refused. Other URLs only get their driver named (``sqlalchemy_url``); PostgreSQL is made read-only
    on the engine instead.

    A URL that is already a SQLite URI (``sqlite:///file:PATH?...&uri=true``) keeps its path and is only forced to
    ``mode=ro``. A path that starts with ``/`` (POSIX, or a Windows share ``//server/share/...``) gets an empty
    URI authority (``file:///...``), so a server name is never read as the authority."""
    url = sqlalchemy_url(url)
    u = make_url(url)
    if u.get_backend_name() != 'sqlite' or u.database in (None, '', ':memory:'):
        return url
    if u.database.startswith('file:') and u.query.get('uri') == 'true':
        path = u.database
    else:
        posix = Path(u.database).as_posix()
        path = 'file:' + ('//' if posix.startswith('/') else '') + urllib.parse.quote(posix, safe='/:')
    return u.set(database=path, query={**u.query, 'mode': 'ro', 'uri': 'true'}).render_as_string(hide_password=False)


def failure(source: str, exc: BaseException) -> str:
    """One line for ``errors``: never a connection string or its password."""
    text = str(exc)
    for env in (CATALOG_ENV, LEDGER_URL_ENV):
        text = redact(text, os.environ.get(env))
    return f'{source}: {type(exc).__name__}: {text}'[:300]


# ---- GitHub (read only) --------------------------------------------------------------------------------
class GitHubError(RuntimeError):
    """GitHub could not be read. The message is fixed wording, never a token or a response."""


def issue_record(raw: dict) -> dict:
    return dict(number=raw.get('number'), title=raw.get('title') or '', body=raw.get('body') or '',
                url=raw.get('html_url'), author=(raw.get('user') or {}).get('login'),
                created_at=iso(raw.get('created_at')), updated_at=iso(raw.get('updated_at')),
                labels=[x.get('name') for x in raw.get('labels') or [] if isinstance(x, dict)],
                comments=raw.get('comments'), pull_request=bool(raw.get('pull_request')))


def comment_record(raw: dict) -> dict:
    return dict(id=raw.get('id'), author=(raw.get('user') or {}).get('login'), body=raw.get('body') or '',
                url=raw.get('html_url'), created_at=iso(raw.get('created_at')))


def pull_record(raw: dict) -> dict:
    return dict(number=raw.get('number'), title=raw.get('title') or '', body=raw.get('body') or '',
                url=raw.get('html_url'), head=(raw.get('head') or {}).get('ref') or '', draft=bool(raw.get('draft')),
                author=(raw.get('user') or {}).get('login'), created_at=iso(raw.get('created_at')))


class GitHubReader:
    """Issues, comments and pull requests through ``gh api --method GET`` with the caller's own login.
    There is deliberately no call that writes."""

    def __init__(self, repo: str | None = None, *, run: Callable = subprocess.run):
        self.repo = repo or os.environ.get('GITHUB_REPOSITORY') or adm.REPO
        self.run = run

    def _get(self, path: str, **query):
        url = f'/repos/{self.repo}/{path}?{urllib.parse.urlencode(query)}'
        try:
            done = self.run(['gh', 'api', '--method', 'GET', url], capture_output=True, text=True,
                            encoding='utf-8', timeout=60)
        except FileNotFoundError:
            raise GitHubError('the gh command is not installed') from None
        except subprocess.TimeoutExpired:
            raise GitHubError('gh api timed out') from None
        if done.returncode != 0:
            lines = (done.stderr or '').strip().splitlines()
            raise GitHubError('gh api failed: ' + (lines[-1][:200] if lines else f'exit {done.returncode}'))
        try:
            return json.loads(done.stdout or 'null')
        except ValueError:
            raise GitHubError('gh api did not answer JSON') from None

    def _pages(self, path: str, pages: int, **query) -> list:
        out = []
        for page in range(1, pages + 1):
            batch = self._get(path, per_page=100, page=page, **query)
            if not isinstance(batch, list):
                raise GitHubError('gh api answered something other than a list')
            out += batch
            if len(batch) < 100:
                break
        return out

    def issues(self, label: str, state: str = 'open') -> list[dict]:
        """Issues and pull requests with this label, oldest first."""
        return [issue_record(i) for i in self._pages('issues', 5, labels=label, state=state, sort='created',
                                                      direction='asc')]

    def comments(self, number: int, since: datetime) -> list[dict]:
        since = as_utc(since).strftime('%Y-%m-%dT%H:%M:%SZ')
        return [comment_record(c) for c in self._pages(f'issues/{int(number)}/comments', 10, since=since)]

    def pulls(self, state: str = 'open') -> list[dict]:
        return [pull_record(p) for p in self._pages('pulls', 3, state=state)]


# ---- catalogue ---------------------------------------------------------------------------------------
def shop_state(shop) -> str:
    return 'disabled' if not shop.enabled else 'trial' if shop.trial else 'live'


def repair_key(text: str) -> dict | None:
    """The alert a repair pull request or comment answers, from its hidden marker (``repair.Alert.marker``)."""
    m = REPAIR_MARK.search(text or '')
    try:
        key = json.loads(m.group(1)) if m else None
    except ValueError:
        return None
    if not isinstance(key, dict):
        return None
    return dict(shop_id=key.get('shop_id'), check=key.get('check'), run_id=key.get('run_id'))


def branch_key(head: str) -> dict | None:
    """The alert from a repair branch name, ``repair/<shop>-<check>-<run or norun>``."""
    slug = head[len(REPAIR_BRANCH):]
    for check in sorted(CHECKS, key=len, reverse=True):
        shop_id, sep, run_id = slug.partition(f'-{check}-')
        if sep and shop_id:
            return dict(shop_id=shop_id, check=check, run_id=None if run_id == 'norun' else run_id)
    return None


def health_log(github, *, since: datetime, issue: int | None) -> dict:
    """The alert issue (``issue``, else the oldest open one labelled ``catalogue-health``), its alerts and repair
    comments since ``since``, and the open repair pull requests."""
    found = {i['number']: i for i in github.issues(HEALTH_LABEL, 'open') if not i['pull_request']}
    if issue is None:
        if not found:
            raise GitHubError(f'no open issue labelled {HEALTH_LABEL}')
        issue = min(found)
    url = (found.get(issue) or {}).get('url')
    alerts, notes = [], []
    for c in github.comments(issue, since):
        if (parse_time(c['created_at']) or since) < since:   # GitHub's ``since`` is the last edit, not the post
            continue
        try:
            a = alert_from_comment(c['body'], c['author'], c['url'])
        except AlertError:
            a = None
        key = repair_key(c['body']) if a is None and c['body'].startswith(REPAIR_PREFIX) else None
        if a is not None:
            alerts.append(dict(shop_id=a.shop_id, check=a.check, value=a.value, run_id=a.run_id,
                               posted_at=c['created_at'], url=c['url']))
        elif key:
            notes.append(dict(key, posted_at=c['created_at'], url=c['url']))
    pulls = []
    for p in github.pulls('open'):
        if p['head'].startswith(REPAIR_BRANCH):
            key = repair_key(p['body']) or branch_key(p['head']) or dict(shop_id=None, check=None, run_id=None)
            pulls.append(dict(key, number=p['number'], title=p['title'], url=p['url'], head=p['head'],
                              draft=p['draft'], opened_at=p['created_at']))
    return dict(issue=dict(number=issue, url=url), alerts=alerts, notes=notes, pulls=pulls)


def shop_history(shop_id: str, runs: list[dict], snaps: dict) -> list[dict]:
    """The shop's read status and snapshot counts in each run of the window, newest first."""
    out = []
    for run in runs:
        read = (run['shops'] or {}).get(shop_id)
        snap = snaps.get((run['run_id'], shop_id))
        if read is None and snap is None:
            continue
        out.append(dict(run_id=run['run_id'], started_at=iso(run['started_at']), finished_at=iso(run['finished_at']),
                        mode=run['mode'], trigger=run['trigger'],
                        read=None if read is None else {k: read[k] for k in READ_FIELDS if k in read},
                        snapshot=None if snap is None else dict(rows=snap.row_count, priced=snap.priced_count,
                                                                fresh=snap.fresh, fetched_at=iso(snap.fetched_at))))
    return out


def run_summary(run: dict) -> dict:
    """One catalogue run. Its counts are recorded when it publishes, so they are null while it has not finished."""
    done = run['finished_at'] is not None
    return dict(run_id=run['run_id'], started_at=iso(run['started_at']), finished_at=iso(run['finished_at']),
                mode=run['mode'], trigger=run['trigger'], pinned=bool(run.get('pinned')),
                shops=len(run['shops']) if done else None,
                fresh=sum(1 for s in run['shops'].values() if is_fresh(s)) if done else None,
                errors=len(run['errors']) if done else None)


def catalogue_view(directory: list, store, github, *, now: datetime | None = None, days: int = WINDOW_DAYS,
                   health_issue: int | None = None, store_error: str | None = None) -> dict:
    """Every directory shop with its flags, runs and snapshots of the window, alerts and repairs.

    ``store`` is a ``CatalogStore``, or None when it could not be opened (``store_error`` says why; by default,
    that it is not configured); ``github`` reads issues, comments and pull requests (``GitHubReader``). A source
    that cannot be read leaves its fields null (unknown), not empty, and says why in ``errors``."""
    now = as_utc(now) or utcnow()
    since = now - timedelta(days=days)
    errors: list[str] = []
    runs = snaps = None
    lock = None
    if store is None:
        errors.append(store_error or f'catalogue: the catalogue database is not configured ({CATALOG_ENV})')
    else:
        try:
            runs = store.runs(since=since)
            snaps = {(s.run_id, s.shop_id): s for s in store.snapshots(since=since)}
            current = store.active_lock()
            lock = dict(current) if current else dict(active=False)
        except Exception as exc:   # the database or the network: reported, never shown as "no runs"
            errors.append(failure('catalogue', exc))
            runs = snaps = lock = None
    log = None
    try:
        log = health_log(github, since=since, issue=health_issue)
    except GitHubError as exc:
        errors.append(f'github: {exc}')
    listed = {s.shop_id for s in directory}

    def mine(rows: str, shop_id: str):
        return None if log is None else [{k: v for k, v in r.items() if k != 'shop_id'}
                                         for r in log[rows] if r['shop_id'] == shop_id]
    shops = []
    for shop in directory:
        shops.append(dict({f: getattr(shop, f) for f in SHOP_FIELDS}, state=shop_state(shop),
                          runs=None if runs is None else shop_history(shop.shop_id, runs, snaps),
                          alerts=mine('alerts', shop.shop_id),
                          repair_pull_requests=mine('pulls', shop.shop_id),
                          repair_comments=mine('notes', shop.shop_id)))
    seen = set() if runs is None else {sid for r in runs for sid in r['shops']} | {sid for _, sid in snaps}
    return dict(
        generated_at=iso(now), window=dict(days=days, since=iso(since)),
        evaluation_lock=lock,
        health_issue=None if log is None else log['issue'],
        runs=None if runs is None else [run_summary(r) for r in runs],
        shops=shops,
        other_alerts=None if log is None else [a for a in log['alerts'] if a['shop_id'] not in listed],
        not_in_directory=None if runs is None else sorted(seen - listed),
        errors=errors)


# ---- product search ----------------------------------------------------------------------------------
def latest_files(store, directory: list) -> list[dict]:
    """The latest snapshot of every enabled shop, as ``catalog_store fetch`` would choose it."""
    live = {s.shop_id for s in directory if s.enabled}
    return [dict(shop_id=s.shop_id, run_id=s.run_id, fetched_at=s.fetched_at, body=s.body)
            for s in store.latest(only=live)]


def folder_files(folder: Path) -> list[dict]:
    """The shop files of a local catalogue folder (``var/scout-catalog``), with the run each came from when the
    folder's manifest (``catalog_store fetch``) lists it. Files are not parsed here: ``search_products`` reports a
    file that is not a catalogue file and takes the read time from the file itself when the manifest has none."""
    folder = Path(folder)
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding='utf-8'))
    except (OSError, ValueError):   # a folder written by a local ``catalog refresh`` has no manifest
        manifest = None
    listed = manifest.get('shops') if isinstance(manifest, dict) else None
    out = []
    for p in shop_files(folder):
        entry = listed.get(p.stem) if isinstance(listed, dict) and isinstance(listed.get(p.stem), dict) else {}
        try:
            body = p.read_bytes()
        except OSError:
            body = b''   # unreadable: reported by search_products like any file that is not a catalogue file
        out.append(dict(shop_id=p.stem, run_id=entry.get('run_id'), fetched_at=parse_time(entry.get('fetched_at')),
                        body=body))
    return out


def search_products(files: list[dict], *, title: str | None = None, shop: str | None = None,
                    min_price: Decimal | None = None, max_price: Decimal | None = None, currency: str | None = None,
                    stock: str | None = None, limit: int = 50, now: datetime | None = None) -> dict:
    """Products of the given snapshots that match every filter given, cheapest first, at most ``limit``.

    ``title``: every word must occur in the title (case ignored). Prices are compared in each row's own
    currency, so a price filter usually goes with ``currency``; a row without a price never matches a price
    filter. ``stock``: ``in``, ``out`` or ``unknown`` (the shop did not say)."""
    if stock is not None and stock not in STOCK:
        raise ValueError('stock must be in, out or unknown')
    words = (title or '').lower().split()
    found, errors = [], []
    for f in files:
        if shop and f['shop_id'] != shop:
            continue
        try:
            payload = json.loads(f['body'].decode('utf-8'))
            rows = payload.get('rows') if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                raise ValueError
        except (ValueError, AttributeError, UnicodeDecodeError):
            errors.append(f"{f['shop_id']}: the snapshot is not a catalogue file")
            continue
        # The file's own time is read with the catalogue's parser: anything but an ISO time with a zone is unknown.
        snapshot = dict(run_id=f['run_id'],
                        fetched_at=iso(f['fetched_at']) or iso(parse_time(payload.get('fetched_at'))))
        for r in rows:
            if not isinstance(r, dict) or not all(w in str(r.get('title') or '').lower() for w in words):
                continue
            price = money(r.get('price' if 'price' in r else 'price_min'))   # 0 or unreadable: unknown, never 0
            if (min_price is not None or max_price is not None) and price is None:
                continue
            if (min_price is not None and price < min_price) or (max_price is not None and price > max_price):
                continue
            if currency and str(r.get('currency') or '').upper() != currency.upper():
                continue
            available = r.get('available') if isinstance(r.get('available'), bool) else None
            if stock is not None and available is not STOCK[stock]:
                continue
            found.append((price, dict(shop_id=f['shop_id'], title=r.get('title'), url=r.get('url'),
                                      price=amount(price), currency=r.get('currency'), in_stock=available,
                                      condition=r.get('condition'), read_at=iso(parse_time(r.get('read_at'))),
                                      snapshot=dict(snapshot))))
    found.sort(key=lambda x: (x[0] is None, x[1]['currency'] or '', x[0] or Decimal(0), x[1]['shop_id'],
                              str(x[1]['title'] or '')))
    return dict(generated_at=iso(as_utc(now) or utcnow()),
                query=dict(title=title, shop=shop, min_price=amount(min_price), max_price=amount(max_price),
                           currency=currency, stock=stock, limit=limit),
                snapshots=len(files), matches=len(found), products=[p for _, p in found[:limit]], errors=errors)


# ---- shop-review queue -------------------------------------------------------------------------------
def evidence_records(folder: Path = adm.EVIDENCE_DIR) -> dict[str, dict]:
    """The admission records written from ``catalog.shop_admissions``, one file per shop (the approval and blocked
    lists in the same folder are not records)."""
    out = {}
    for path in sorted(Path(folder).glob('*.json')):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get('shop_id') == path.stem and record.get('origin') \
                and isinstance(record.get('evidence'), dict):
            out[path.stem] = record
    return out


def named_shops(issue: dict, records: dict[str, dict]) -> list[str]:
    """Shops with a record that the issue names: by host, by shop id in backticks or by record path."""
    text = f"{issue['title']}\n{issue['body']}".lower()
    found = []
    for sid, record in records.items():
        host = adm.bare_host(str(record.get('origin', '')))
        if (host and re.search(r'(?<![a-z0-9-])' + re.escape(host) + r'(?![a-z0-9-]|\.[a-z0-9])', text)) \
                or f'`{sid}`' in text or f'shop-admission/{sid}.json' in text:   # older issues name the file
            found.append(sid)
    return found


def check_evidence(name: str, check: dict, record: dict):
    """What the reviewer checks a verdict against: the quotes, or what was detected and counted."""
    if name in QUOTED:
        return [dict({k: item[k] for k in ('kind', 'where') if item.get(k)}, url=item.get('url'),
                     quote=str(item.get('quote', ''))[:QUOTE_CHARS])
                for item in (record.get('evidence') or {}).get(QUOTED[name]) or [] if isinstance(item, dict)]
    products = record.get('products') or {}
    if name == 'platform':
        return dict(detected=record.get('detected'), source=products.get('source'),
                    readable_sample=products.get('readable_sample'))
    if name == 'robots':
        return record.get('robots')
    if name == 'products':
        return dict(by_category=check.get('by_category'), source=products.get('source'),
                    incomplete=record.get('incomplete'))
    return None   # duplicate, blocked and evaluation checks: the reason is the evidence


def trial_check(record: dict, entry: dict | None) -> dict | None:
    """The trial's own failed check, as the Shop decision workflow counts it: a shop on trial whose first full
    read finished but fell below the product rule needs a ``products`` waiver to go live, even when the admission
    contract itself passed (``shop_decision.approve``)."""
    from app.scout.server_reads import first_read_passes
    first = (record.get('trial') or {}).get('first_read') or {}
    if not (entry and entry.get('trial')) or first.get('status') != 'ok' or first_read_passes(first):
        return None
    return dict(check='products', state='failed',
                reason=f"first full read below the product rule ({str(first.get('reason') or 'no reason given')[:300]})",
                evidence=dict(first_read={k: first.get(k) for k in ('status', 'reason', 'catalog_run', 'checked_at',
                                                                     'rows', 'priced_by_category') if k in first}))


def shop_review(sid: str, record: dict, verdict: dict, entry: dict | None, waivers: list[dict]) -> dict:
    bad = verdict['failed'] + verdict['unclear']
    checks = [dict(check=n, state=verdict['checks'][n]['state'], reason=verdict['checks'][n]['reason'],
                   evidence=check_evidence(n, verdict['checks'][n], record)) for n in bad]
    trial = trial_check(record, entry)
    if trial is not None and 'products' not in bad:
        checks.append(trial)
    return dict(
        shop_id=sid, name=record.get('name'), origin=record.get('origin'),
        record=f'catalog.shop_admissions: {sid}', contract=record.get('contract'),
        checked_at=iso(record.get('checked_at')),
        checks=checks,
        passed_checks=[n for n, c in verdict['checks'].items() if c['state'] == 'pass'],
        passed=verdict['passed'],
        pages_read=[dict(url=p.get('url'), read_at=iso(p.get('read_at'))) for p in record.get('pages') or []
                    if isinstance(p, dict)],
        in_directory=None if entry is None else dict(enabled=entry.get('enabled', True),
                                                     trial=entry.get('trial', False)),
        waivers=[dict(issue=w.get('issue'), checks=w.get('checks'), approved_by=w.get('approved_by'))
                 for w in waivers])


def review_queue(github, *, folder: Path = adm.EVIDENCE_DIR, registry: list[dict] | None = None,
                 blocked: list[dict] | None = None, approved: list[dict] | None = None, eval_text: str | None = None,
                 now: datetime | None = None) -> dict:
    """The open ``shop-review`` issues. Per shop the issue names: the failed and unclear checks and their
    evidence first, then the issue's own text (the opener's recommendation), and the link where the team
    decides. Records, registry, blocked list and approvals default to this process's directory."""
    now = as_utc(now) or utcnow()
    try:
        issues = github.issues(REVIEW_LABEL, 'open')
    except GitHubError as exc:
        return dict(generated_at=iso(now), items=None, errors=[f'github: {exc}'])
    registry = adm.load_registry() if registry is None else registry
    blocked = adm.load_blocked() if blocked is None else blocked
    approved = adm.load_approved() if approved is None else approved
    records = evidence_records(folder)
    phones = adm.registry_phones(registry, folder)
    items = []
    for issue in issues:
        shops = []
        for sid in named_shops(issue, records):
            if eval_text is None:   # read only when a verdict is needed; only the shop's host and name are searched
                eval_text = adm.evaluation_text()
            entry = next((s for s in registry if s.get('shop_id') == sid), None)
            verdict = adm.decide(records[sid], registry=registry, blocked=blocked, eval_text=eval_text,
                                 self_entry=entry is not None,
                                 known_phones={k: v for k, v in phones.items() if k != sid})
            shops.append(shop_review(sid, records[sid], verdict, entry,
                                     [w for w in approved if w.get('shop_id') == sid]))
        items.append(dict(
            number=issue['number'], kind='pull_request' if issue['pull_request'] else 'issue',
            title=issue['title'], url=issue['url'], opened_at=issue['created_at'], updated_at=issue['updated_at'],
            shops=shops,
            note=None if shops else 'no committed evidence record is named in this issue; read the issue',
            recommendation=dict(source='issue description', author=issue['author'], text=issue['body']),
            comments=issue['comments']))
    return dict(generated_at=iso(now), items=items, errors=[])


# ---- spend --------------------------------------------------------------------------------------------
class LedgerReader:
    """The shared ledger's two tables (``accounting_state``, ``accounting_entries``), read with plain SELECTs
    and no lock. Catalogue reads are counted in the database (one entry per read, never paid); other calls are
    read whole, since there are few."""

    def __init__(self, engine, project: str | None = None):
        self.engine, self.project = engine, project

    @classmethod
    def from_url(cls, url: str, project: str | None = None) -> 'LedgerReader':
        engine = create_engine(read_only_url(url), future=True)
        if engine.dialect.name == 'postgresql':
            engine = engine.execution_options(postgresql_readonly=True)   # the database refuses any write
        return cls(engine, project)

    def read(self, since: datetime) -> dict:
        start = as_utc(since).timestamp()
        attempts = entries.c.section == 'attempts'
        catalogue = entries.c.job_id.startswith('catalogue:', autoescape=True)
        with self.engine.connect() as db:
            header = db.execute(select(accounting_state.c.payload).where(accounting_state.c.id == 1)).scalar()
            scopes = db.execute(select(entries.c.key, entries.c.payload).where(
                entries.c.section == 'scopes', ~entries.c.key.startswith('buyer:', autoescape=True))).all()
            reads = db.execute(select(entries.c.job_id, entries.c.status, func.count(), func.min(entries.c.created),
                                      func.max(entries.c.created))
                               .where(attempts, catalogue, entries.c.created >= start)
                               .group_by(entries.c.job_id, entries.c.status)).all()
            calls = db.execute(select(entries.c.payload).where(attempts, ~catalogue, entries.c.created >= start)
                               ).scalars().all()
            ids, jobs = sorted({c.get('job') for c in calls if isinstance(c, dict) and c.get('job')}), {}
            for i in range(0, len(ids), 500):
                jobs.update(db.execute(select(entries.c.key, entries.c.payload).where(
                    entries.c.section == 'jobs', entries.c.key.in_(ids[i:i + 500]))).all())
        return dict(header=header, scopes=dict(scopes), reads=[tuple(r) for r in reads], calls=list(calls), jobs=jobs)


def scope_profile(key: str) -> str | None:
    """The ``LIMITS`` profile of a ledger scope key, or None for a scope with no current limit."""
    if key in ('project', 'bootstrap', 'bootstrap:international'):
        return key
    head, _, rest = key.partition(':')
    if head == 'maintenance':
        return 'maintenance:international' if rest.endswith(':international') else 'maintenance'
    if head == 'catalogue':
        return 'catalogue:catch-up' if rest.startswith('catch-up:') else None if rest == 'catch-up' else 'catalogue'
    return {'discovery': 'discovery', 'discovery-reads': 'discovery:reads'}.get(head)


def scope_limits(key: str) -> dict | None:
    """Today's limits of a scope, only the capped dimensions. None when the shop directory can't be read or the scope has no current profile (the
    one-time ``catalogue:catch-up`` before #538)."""
    profile = scope_profile(key)
    if profile is None:
        return None
    cap = list(LIMITS[profile])
    if profile == 'catalogue':   # calculated from today's directory (#538); an earlier day may have had another
        try:
            cap[0] = cap[4] = daily_cap()
        except Exception:  # noqa: BLE001 - the directory can't be read: the limits are unknown, the spend is not
            return None
    return {name: (str(v) if name == 'usd' else v) for name, v in zip(DIMENSIONS, cap) if v is not None}


def usage(values) -> dict:
    return {name: (amount(v) if name == 'usd' else v) for name, v in zip(DIMENSIONS, values)}


def job_spend(calls: list[dict]) -> dict:
    """One job's calls: settled amounts are known; an uncertain or open call keeps its whole bound and its real
    cost is unknown, so ``actual_usd`` is then null."""
    settled = unsettled = Decimal(0)
    model_calls = n_calls = fetches = open_calls = 0
    models = set()
    for c in calls:
        status, values = c.get('status'), c.get('values') or [0, 0, 0, '0', 0]
        if status == 'released':
            continue
        cost = Decimal(str(values[3]))
        if status == 'completed':
            settled += cost
        else:   # uncertain, held or sent: the ledger holds the whole bound
            unsettled += cost
            open_calls += 1 if cost > 0 else 0
        n_calls += values[4]
        fetches += values[0]
        model_calls += c.get('kind') == 'model'
        model = (c.get('provider_usage') or {}).get('actual_model')
        if model:
            models.add(str(model))
    return dict(model_calls=model_calls, calls=n_calls, settled_usd=amount(settled), unsettled_usd=amount(unsettled),
                charged_usd=amount(settled + unsettled), actual_usd=None if open_calls else amount(settled),
                unsettled_calls=open_calls, shop_reads=fetches or None, models=sorted(models))


def spend_view(reader, *, now: datetime | None = None, days: int = WINDOW_DAYS,
               reader_error: str | None = None) -> dict:
    """Spend per catalogue run and per scout run in the window, other jobs by kind, every budget scope against
    its limit, and the campaign against its USD 500. Null where the ledger could not be read; ``reader`` is
    None when it could not be opened (``reader_error`` says why; by default, that it is not configured)."""
    now = as_utc(now) or utcnow()
    since = now - timedelta(days=days)
    out = dict(generated_at=iso(now), window=dict(days=days, since=iso(since)), campaign=None, budgets=None,
               catalogue_runs=None, scout_runs=None, other_jobs=None, dashboards=DASHBOARDS, errors=[])
    if reader is None:
        out['errors'].append(reader_error or f'ledger: the shared ledger is not configured ({LEDGER_URL_ENV})')
        return out
    try:
        data = reader.read(since)
    except Exception as exc:   # the database or the network: reported, never shown as zero spend
        out['errors'].append(failure('ledger', exc))
        return out
    header = data['header'] if isinstance(data['header'], dict) else {}
    fields = header.get('fields') or {}
    if header.get('version') != 2:
        out['errors'].append('ledger: the accounting database has no version 2 campaign header')
        return out
    if reader.project and fields.get('project') != reader.project:
        out['errors'].append(f'ledger: the campaign in the database is not {LEDGER_PROJECT_ENV}')
        return out

    used = data['scopes'].get('project') or [0, 0, 0, '0', 0]   # no project scope yet: nothing was ever reserved
    budget, charged = Decimal(LIMITS['project'][3]), Decimal(str(used[3]))
    out['campaign'] = dict(project=fields.get('project'), blocked=bool(fields.get('blocked')),
                           budget_usd=amount(budget), charged_usd=amount(charged), left_usd=amount(budget - charged),
                           paid_calls=used[1], fetches=used[0], calls=used[4])
    out['budgets'] = [dict(scope=key, used=usage(values), limits=scope_limits(key))
                      for key, values in sorted(data['scopes'].items())]

    runs: dict[str, dict] = {}
    discovery = dict(kind='discovery-reads', jobs=set(), fetches=0)
    for job_id, status, count, first, last in data['reads']:
        _, run_id, shop_id = (str(job_id).split(':', 2) + ['', ''])[:3]
        if run_id.startswith('discovery-'):   # admission reads of shop discovery (#434), booked catalogue-style
            discovery['jobs'].add(job_id)
            discovery['fetches'] += 0 if status == 'released' else count
            continue
        r = runs.setdefault(run_id, dict(run_id=run_id, first_read_at=first, last_read_at=last, shops=0,
                                         fetches=0, returned_unused=0, model_calls=0, usd='0', by_shop={}))
        r['first_read_at'], r['last_read_at'] = min(r['first_read_at'], first), max(r['last_read_at'], last)
        if status == 'released':
            r['returned_unused'] += count
        else:
            r['fetches'] += count
            r['by_shop'][shop_id] = r['by_shop'].get(shop_id, 0) + count
    for r in runs.values():
        r.update(shops=len(r['by_shop']), by_shop=dict(sorted(r['by_shop'].items())),
                 first_read_at=epoch(r['first_read_at']), last_read_at=epoch(r['last_read_at']))
    out['catalogue_runs'] = sorted(runs.values(), key=lambda r: r['first_read_at'] or '', reverse=True)

    per_job: dict[str, list] = defaultdict(list)
    for c in data['calls']:
        if isinstance(c, dict):
            per_job[str(c.get('job'))].append(c)
    scout, other = [], {}
    for job_id, calls in per_job.items():
        job = data['jobs'].get(job_id) or {}
        spent = job_spend(calls)
        if job.get('kind') == 'buyer':
            scout.append(dict(run_id=job_id, started_at=epoch(job.get('started')), **spent))
            continue
        kind = job.get('kind') or 'unknown'
        o = other.setdefault(kind, dict(kind=kind, jobs=0, calls=0, fetches=0, settled_usd=Decimal(0),
                                        unsettled_usd=Decimal(0)))
        o['jobs'] += 1
        o['calls'] += spent['calls']
        o['fetches'] += spent['shop_reads'] or 0
        o['settled_usd'] += Decimal(spent['settled_usd'])
        o['unsettled_usd'] += Decimal(spent['unsettled_usd'])
    out['scout_runs'] = sorted(scout, key=lambda r: r['started_at'] or '', reverse=True)
    out['other_jobs'] = [dict(o, settled_usd=amount(o['settled_usd']), unsettled_usd=amount(o['unsettled_usd']),
                              charged_usd=amount(o['settled_usd'] + o['unsettled_usd']))
                         for _, o in sorted(other.items())]
    if discovery['jobs']:
        out['other_jobs'].append(dict(kind='discovery-reads', jobs=len(discovery['jobs']), calls=discovery['fetches'],
                                      fetches=discovery['fetches'], settled_usd='0', unsettled_usd='0',
                                      charged_usd='0'))
    return out


# ---- command line ------------------------------------------------------------------------------------
def open_store() -> CatalogStore | None:
    """The catalogue store from ``TECHSCOUT_CATALOG_URL``, opened read-only; None when it is not set."""
    url = os.environ.get(CATALOG_ENV, '').strip()
    if not url:
        return None
    store = CatalogStore(read_only_url(url))
    if store.engine.dialect.name == 'postgresql':
        store.engine = store.engine.execution_options(postgresql_readonly=True)
    return store


def open_ledger() -> LedgerReader | None:
    """The ledger from ``TECHSCOUT_ACCOUNTING_URL``, opened read-only; None when it is not set."""
    url = os.environ.get(LEDGER_URL_ENV, '').strip()
    return LedgerReader.from_url(url, os.environ.get(LEDGER_PROJECT_ENV, '').strip() or None) if url else None


def opened(source: str, opener: Callable):
    """(the source, None), or (None, the reason) when it cannot even be opened (a malformed URL, a missing
    driver): the command still prints its JSON, with the reason in ``errors``."""
    try:
        return opener(), None
    except Exception as exc:
        return None, failure(source, exc)


def decimal_arg(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f'not an amount: {text!r}') from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m app.scout.overview', description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('catalogue', help='shops, runs and snapshots of the window, alerts and repairs')
    p.add_argument('--days', type=int, default=WINDOW_DAYS, choices=range(1, 32), metavar='1-31')
    p.add_argument('--issue', type=int, help='the alert issue (default: CATALOG_HEALTH_ISSUE, else the open '
                                             f'issue labelled {HEALTH_LABEL})')
    p = sub.add_parser('products', help='search the latest snapshots')
    p.add_argument('--title')
    p.add_argument('--shop')
    p.add_argument('--min-price', type=decimal_arg)
    p.add_argument('--max-price', type=decimal_arg)
    p.add_argument('--currency')
    p.add_argument('--stock', choices=sorted(STOCK))
    p.add_argument('--limit', type=int, default=50, choices=range(1, 501), metavar='1-500')
    p.add_argument('--folder', type=Path, help='a local catalogue folder instead of the catalogue database')
    sub.add_parser('review', help='the open shop-review issues')
    p = sub.add_parser('spend', help='spend per catalogue run and scout run, against the budget')
    p.add_argument('--days', type=int, default=WINDOW_DAYS, choices=range(1, 32), metavar='1-31')
    args = parser.parse_args(argv)
    store = reader = None
    try:
        if args.command == 'catalogue':
            store, why = opened('catalogue', open_store)
            issue = args.issue or (int(os.environ['CATALOG_HEALTH_ISSUE'])
                                   if os.environ.get('CATALOG_HEALTH_ISSUE', '').isdigit() else None)
            result = catalogue_view(shop_dir.load(), store, GitHubReader(), days=args.days, health_issue=issue,
                                    store_error=why)
        elif args.command == 'products':
            files, errors = [], []
            if args.folder:
                if not args.folder.is_dir():
                    errors.append(f'catalogue: no catalogue folder at {args.folder}; run catalog_store fetch first')
                elif not (files := folder_files(args.folder)):
                    errors.append(f'catalogue: no shop files in {args.folder}; run catalog_store fetch first')
            else:
                store, why = opened('catalogue', open_store)
                if why or store is None:
                    errors.append(why or f'catalogue: the catalogue database is not configured ({CATALOG_ENV}); '
                                         'or give --folder')
                else:
                    try:
                        files = latest_files(store, shop_dir.load())
                    except Exception as exc:
                        errors.append(failure('catalogue', exc))
            result = search_products(files, title=args.title, shop=args.shop, min_price=args.min_price,
                                     max_price=args.max_price, currency=args.currency, stock=args.stock,
                                     limit=args.limit)
            if errors:   # the catalogue itself could not be read: unknown, never an empty catalogue
                result.update(snapshots=None, matches=None, products=None)
            result['errors'] = errors + result['errors']
        elif args.command == 'review':
            result = review_queue(GitHubReader())
        else:
            reader, why = opened('ledger', open_ledger)
            result = spend_view(reader, days=args.days, reader_error=why)
    finally:
        for source in (store, reader):
            if source is not None:
                source.engine.dispose()
    print(json.dumps(result, indent=1))
    return 1 if result['errors'] else 0


if __name__ == '__main__':
    sys.exit(main())
