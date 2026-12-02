"""Store the daily seller catalogue in the team's private catalogue database (Neon Postgres).

``python -m app.scout.catalog refresh`` writes one file per shop to ``var/scout-catalog/``. This
module uploads those files as snapshots under one run, downloads the latest snapshots back into the
same file format, pins runs for evaluation locks and prunes old runs.

Tables (schema ``catalog``, created idempotently):

* ``catalog_runs``: one row per run, with start and finish times (UTC), mode, trigger and each
  shop's read status and counts.
* ``catalog_snapshots``: one shop file per run, gzip-compressed, with its row counts and the
  SHA-256 of the exact file bytes.
* ``catalog_eval_locks``: evaluation windows (#324). While one is active, ``catalog refresh`` and
  ``publish`` refuse to run (exit 3) and the Catalogue workflow skips. At most one is active.

The connection string comes from ``TECHSCOUT_CATALOG_URL`` (the writer login in the daily job, a
read-only login for developers). It is never printed: errors are reported with it removed.

Commands::

    begin --mode daily|catch-up --trigger schedule|manual     prints a new run id
    publish <folder> --report <jsonl> [--run ID] [--test]      uploads every enabled shop's file
    fetch <folder> [--run ID]                                  writes the latest verified files (enabled shops)
    pin <run_id> [--note TEXT] | unpin <run_id>                keeps a run past retention
    prune [--days 7]                                           deletes old, unpinned runs
    discard <run_id>                                           deletes a run marked as a test
    abandon <run_id> --reason TEXT                             closes an unfinished run that published nothing
    status                                                     the latest runs, counts only
    eval-lock start --issue N --catalog-run RUN_ID             starts an evaluation window, pins the run
    eval-lock end --issue N                                    ends it
    eval-lock status                                           one JSON line; exit 0 unlocked, 3 locked
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys

from sqlalchemy import (JSON, Boolean, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, String,
                        Table, Text, create_engine, delete, func, inspect, select, update)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import JSONB

from app.scout.catalog_refresh import replace_with_retry

ENV = 'TECHSCOUT_CATALOG_URL'
SCHEMA = 'catalog'
RETENTION_DAYS = 7
MANIFEST = '_snapshot.json'   # written by fetch; files starting with "_" are not shop files
MODES = ('daily', 'catch-up')
TRIGGERS = ('schedule', 'manual', 'catch-up')   # catch-up: the automatic catch-up job (#538)
ABANDONED = 'abandoned: '   # the run-level error that marks a run closed by `abandon`
NOT_IN_REPORT = 'not in report'   # a published shop file with no refresh report line (#408)
RETIRED = 'retired'   # a shop file left out of publish: the shop is disabled or gone from the directory (#538)
LOCKED_EXIT = 3   # eval-lock status, publish and catalog refresh exit with this while a lock is active

metadata = MetaData(schema=SCHEMA)
JSONType = JSON().with_variant(JSONB(), 'postgresql')

RUNS = Table(
    'catalog_runs', metadata,
    Column('run_id', String(40), primary_key=True),
    Column('started_at', DateTime(timezone=True), nullable=False),
    Column('finished_at', DateTime(timezone=True)),
    Column('mode', String(16), nullable=False),
    Column('trigger', String(16), nullable=False),
    Column('test', Boolean, nullable=False, default=False),
    Column('pinned', Boolean, nullable=False, default=False),
    Column('pin_note', Text),
    Column('shops', JSONType),      # {shop_id: {status, rows, priced, seconds, reason, published, error}}
    Column('errors', JSONType),     # run-level problems: unreadable report lines, files that failed to load
)

SNAPS = Table(
    'catalog_snapshots', metadata,
    Column('run_id', String(40), ForeignKey(f'{SCHEMA}.catalog_runs.run_id', ondelete='CASCADE'),
           primary_key=True),
    Column('shop_id', String(80), primary_key=True),
    Column('origin', Text),
    Column('fetched_at', DateTime(timezone=True)),
    Column('fresh', Boolean, nullable=False),    # the shop was read in this run (report status ok)
    Column('row_count', Integer, nullable=False),
    Column('priced_count', Integer, nullable=False),
    Column('sha256', String(64), nullable=False),
    Column('size', Integer, nullable=False),     # uncompressed bytes
    Column('data', LargeBinary, nullable=False),  # gzip of the exact file bytes
)


LOCKS = Table(
    'catalog_eval_locks', metadata,
    Column('issue', Integer, primary_key=True),
    Column('started_at', DateTime(timezone=True), primary_key=True),
    Column('catalog_run', String(40), nullable=False),
    Column('ended_at', DateTime(timezone=True)),
    Column('active', Boolean, unique=True),   # True while active, NULL once ended: at most one active lock
)


class StoreError(Exception):
    pass


class EvalLocked(StoreError):
    """An evaluation lock is active."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; everything stored is UTC."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def parse_time(text) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return as_utc(value) if value.tzinfo else None   # a naive time has no known zone; store nothing


def sqlalchemy_url(url: str) -> str:
    """Neon hands out ``postgresql://`` (or ``postgres://``); SQLAlchemy needs the psycopg driver named."""
    for prefix in ('postgres://', 'postgresql://'):
        if url.startswith(prefix):
            return 'postgresql+psycopg://' + url[len(prefix):]
    return url


def redact(text: str, url: str | None) -> str:
    """Remove the connection string and its password from an error message."""
    text = str(text)
    if not url:
        return text
    secrets_ = {url, sqlalchemy_url(url)}
    try:
        from sqlalchemy.engine import make_url
        password = make_url(sqlalchemy_url(url)).password
        if password:
            secrets_.add(str(password))
    except Exception:
        pass
    for s in sorted(secrets_, key=len, reverse=True):
        if s:
            text = text.replace(s, '***')
    return text


def new_run_id(now: datetime) -> str:
    return now.strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(3)


def count_rows(rows: list) -> tuple[int, int]:
    """Rows and priced rows: a non-null ``price`` (the H3a contract), or ``price_min`` in older files."""
    def priced(r) -> bool:
        if not isinstance(r, dict):
            return False
        return r.get('price' if 'price' in r else 'price_min') not in (None, '')
    return len(rows), sum(1 for r in rows if priced(r))


@dataclass
class ShopFile:
    shop_id: str
    origin: str | None
    fetched_at: datetime | None
    rows: int
    priced: int
    body: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


def read_shop_file(path: Path) -> ShopFile:
    body = path.read_bytes()
    payload = json.loads(body.decode('utf-8'))
    if not isinstance(payload, dict) or not isinstance(payload.get('rows', []), list):
        raise ValueError('not a catalogue file')
    shop_id = str(payload.get('shop_id') or path.stem)
    if shop_id != path.stem:
        raise ValueError('shop_id does not match the file name')
    rows, priced = count_rows(payload.get('rows') or [])
    return ShopFile(shop_id, payload.get('origin'), parse_time(payload.get('fetched_at')), rows, priced, body)


def shop_files(folder: Path) -> list[Path]:
    return sorted(p for p in Path(folder).glob('*.json') if not p.name.startswith(('_', '.')))


def read_report(path: Path | None) -> tuple[dict[str, dict], list[str]]:
    """The refresh report: one JSON object per shop per line. Other lines are counted as errors."""
    report: dict[str, dict] = {}
    errors: list[str] = []
    if path is None or not Path(path).is_file():
        return report, (['no refresh report'] if path is not None else [])
    for n, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            errors.append(f'report line {n} is not JSON')
            continue
        if not isinstance(entry, dict) or not entry.get('shop_id'):
            errors.append(f'report line {n} has no shop_id')
            continue
        keep = {k: entry[k] for k in ('status', 'rows', 'priced', 'seconds', 'reason', 'error', 'partial',
                                      'catch_up_pending', 'retried', 'first_try', 'requests', 'allowance',
                                      'ceiling', 'catch_up_left', 'read', 'cut') if k in entry}
        for k in ('reason', 'error', 'first_try'):
            if k in keep:
                keep[k] = str(keep[k])[:300]
        report[str(entry['shop_id'])] = keep
    return report, errors


def is_fresh(entry: dict | None) -> bool:
    """Read in full in this run: status ``ok`` and not partial. A shop cut off by its budget, an error or the
    lock, or a catch-up pass with pages left, is never fresh (#538)."""
    return bool(entry) and str(entry.get('status', '')).lower() == 'ok' and not entry.get('partial')


def live_shop_ids(directory=None) -> set[str]:
    """The enabled shops of the directory (``config/scout-shops.json``): only these are published and fetched as
    the latest catalogue. A disabled or removed shop's leftover snapshots drop out (#538)."""
    if directory is None:
        from app.scout import shops as shop_dir
        directory = shop_dir.load()
    return {s.shop_id for s in directory if getattr(s, 'enabled', True)}


def is_abandoned(run: dict) -> bool:
    """A run closed by ``abandon``: its process died before publishing anything."""
    return any(isinstance(e, str) and e.startswith(ABANDONED) for e in run.get('errors') or [])


@dataclass
class Snapshot:
    run_id: str
    shop_id: str
    origin: str | None
    fetched_at: datetime | None
    fresh: bool
    row_count: int
    priced_count: int
    sha256: str
    started_at: datetime | None = None
    body: bytes | None = field(default=None, repr=False)


class CatalogStore:
    def __init__(self, url: str, *, echo: bool = False):
        self.url = url
        kwargs = {}
        if url.startswith('sqlite'):
            # SQLite has no schemas: the tables live in the main database there.
            kwargs['execution_options'] = {'schema_translate_map': {SCHEMA: None}}
        else:
            kwargs['pool_pre_ping'] = True
        self.engine = create_engine(sqlalchemy_url(url), future=True, echo=echo, **kwargs)
        self.sqlite = self.engine.dialect.name == 'sqlite'

    @classmethod
    def from_env(cls) -> 'CatalogStore':
        url = os.environ.get(ENV, '').strip()
        if not url:
            raise StoreError(f'{ENV} is not set')
        return cls(url)

    def create(self) -> None:
        metadata.create_all(self.engine, checkfirst=True)

    # ---- runs -------------------------------------------------------------------------------------
    def begin(self, *, mode: str, trigger: str, test: bool = False, now: datetime | None = None) -> str:
        if mode not in MODES:
            raise StoreError(f'mode must be one of {MODES}')
        if trigger not in TRIGGERS:
            raise StoreError(f'trigger must be one of {TRIGGERS}')
        now = as_utc(now) or utcnow()
        run_id = new_run_id(now)
        with self.engine.begin() as db:
            db.execute(RUNS.insert().values(run_id=run_id, started_at=now, mode=mode, trigger=trigger,
                                            test=test, pinned=False, shops={}, errors=[]))
        return run_id

    def run(self, run_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(RUNS).where(RUNS.c.run_id == run_id)).mappings().first()
        return self._run(row) if row else None

    def runs(self, *, since: datetime | None = None, include_test: bool = False, limit: int | None = None
             ) -> list[dict]:
        query = select(RUNS).order_by(RUNS.c.started_at.desc())
        if since is not None:
            query = query.where(RUNS.c.started_at >= since)
        if not include_test:
            query = query.where(RUNS.c.test.is_(False))
        if limit:
            query = query.limit(limit)
        with self.engine.connect() as db:
            return [self._run(r) for r in db.execute(query).mappings()]

    @staticmethod
    def _run(row) -> dict:
        out = dict(row)
        out['started_at'] = as_utc(out['started_at'])
        out['finished_at'] = as_utc(out['finished_at'])
        out['shops'] = out.get('shops') or {}
        out['errors'] = out.get('errors') or []
        return out

    def publish(self, folder: Path, *, report: dict[str, dict] | None = None, report_errors: list[str] = (),
                run_id: str | None = None, mode: str = 'daily', trigger: str = 'manual', test: bool = False,
                now: datetime | None = None, only: set[str] | None = None) -> dict:
        """Upload every shop file in ``folder`` as a snapshot of one run and finish that run.

        A file whose shop the refresh report does not call ``ok`` (or calls partial) is still uploaded (it
        holds the last good catalogue, with its own ``fetched_at``) but is marked not fresh. With ``only``
        (the enabled shops of the directory), a file of any other shop is left out and recorded as
        ``retired`` in the run (#538)."""
        report = dict(report or {})
        lock = self.active_lock()
        if lock:
            raise EvalLocked(f"evaluation lock #{lock['issue']} is active since {lock['since']}; publishing is "
                             'refused until `eval-lock end`')
        if run_id is None:
            run_id = self.begin(mode=mode, trigger=trigger, test=test, now=now)
        current = self.run(run_id)
        if current is None:
            raise StoreError('unknown run id')
        if current['finished_at'] is not None:
            raise StoreError('run already finished')
        errors = list(report_errors)
        shops: dict[str, dict] = {k: dict(v, published=False) for k, v in report.items()}
        values = []
        for path in shop_files(Path(folder)):
            try:
                f = read_shop_file(path)
            except (OSError, ValueError) as exc:
                errors.append(f'{path.name}: {type(exc).__name__}')
                shops.setdefault(path.stem, {})['error'] = 'unreadable file'
                continue
            if only is not None and f.shop_id not in only:   # disabled or removed: not published (#538)
                shops[f.shop_id] = dict(shops.get(f.shop_id) or {}, status=RETIRED, published=False)
                continue
            entry = shops.setdefault(f.shop_id, {'status': NOT_IN_REPORT})
            entry.update(published=True, file_rows=f.rows, file_priced=f.priced)
            values.append(dict(run_id=run_id, shop_id=f.shop_id, origin=f.origin, fetched_at=f.fetched_at,
                               fresh=is_fresh(report.get(f.shop_id)), row_count=f.rows, priced_count=f.priced,
                               sha256=f.sha256, size=len(f.body), data=gzip.compress(f.body, mtime=0)))
        finished = as_utc(now) or utcnow()
        with self.engine.begin() as db:
            for v in values:
                db.execute(SNAPS.insert().values(**v))
            db.execute(update(RUNS).where(RUNS.c.run_id == run_id)
                       .values(finished_at=finished, shops=shops, errors=errors))
        return dict(run_id=run_id, shops=len(shops), published=len(values),
                    fresh=sum(1 for v in values if v['fresh']), rows=sum(v['row_count'] for v in values),
                    priced=sum(v['priced_count'] for v in values), errors=len(errors))

    # ---- snapshots ---------------------------------------------------------------------------------
    def snapshots(self, *, run_id: str | None = None, shop_id: str | None = None, since: datetime | None = None,
                  with_data: bool = False, include_test: bool = False) -> list[Snapshot]:
        cols = [SNAPS.c.run_id, SNAPS.c.shop_id, SNAPS.c.origin, SNAPS.c.fetched_at,
                SNAPS.c.fresh, SNAPS.c.row_count, SNAPS.c.priced_count, SNAPS.c.sha256,
                RUNS.c.started_at]
        if with_data:
            cols.append(SNAPS.c.data)
        query = (select(*cols).join(RUNS, RUNS.c.run_id == SNAPS.c.run_id)
                 .where(RUNS.c.finished_at.is_not(None)).order_by(RUNS.c.started_at.desc()))
        if run_id is not None:
            query = query.where(SNAPS.c.run_id == run_id)
        elif not include_test:
            query = query.where(RUNS.c.test.is_(False))
        if shop_id is not None:
            query = query.where(SNAPS.c.shop_id == shop_id)
        if since is not None:
            query = query.where(RUNS.c.started_at >= since)
        out = []
        with self.engine.connect() as db:
            for r in db.execute(query).mappings():
                out.append(Snapshot(r['run_id'], r['shop_id'], r['origin'], as_utc(r['fetched_at']), r['fresh'],
                                    r['row_count'], r['priced_count'], r['sha256'], as_utc(r['started_at']),
                                    gzip.decompress(r['data']) if with_data else None))
        return out

    def latest(self, *, run_id: str | None = None, only: set[str] | None = None) -> list[Snapshot]:
        """The newest snapshot of every shop (finished, non-test runs), or every snapshot of one run. With
        ``only``, of those shops alone: a disabled shop's leftovers are not "latest" (#538). A pinned run
        (``run_id``) is always given whole: an evaluation reads exactly what it locked."""
        if run_id is not None:
            if self.run(run_id) is None:
                raise StoreError('unknown run id')
            return self.snapshots(run_id=run_id, with_data=True)
        out = []
        for shop_id, rid in sorted(self._newest().items()):
            if only is None or shop_id in only:
                out.extend(self.snapshots(run_id=rid, shop_id=shop_id, with_data=True))
        return out

    def _newest(self) -> dict[str, str]:
        """shop_id -> the run id of its newest snapshot (finished, non-test runs)."""
        newest: dict[str, tuple] = {}
        for s in self.snapshots():
            key = (s.started_at, s.run_id)
            if s.shop_id not in newest or key > newest[s.shop_id]:
                newest[s.shop_id] = key
        return {shop_id: key[1] for shop_id, key in newest.items()}

    def fetch(self, folder: Path, *, run_id: str | None = None, only: set[str] | None = None) -> dict:
        """Write the latest snapshot of every shop (of ``only``, when given) to ``folder`` after checking its
        SHA-256."""
        folder = Path(folder)
        chosen = self.latest(run_id=run_id, only=only)
        checked = []
        for s in chosen:
            if hashlib.sha256(s.body).hexdigest() != s.sha256:
                raise StoreError(f'snapshot {s.run_id}/{s.shop_id} does not match its SHA-256')
            checked.append(s)
        folder.mkdir(parents=True, exist_ok=True)
        for s in checked:
            target = folder / f'{s.shop_id}.json'
            tmp = target.with_suffix('.json.part')
            try:
                tmp.write_bytes(s.body)
                replace_with_retry(tmp, target)
            except BaseException:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
        manifest = dict(fetched_by='catalog_store', written_at=utcnow().isoformat(), run_id=run_id,
                        shops={s.shop_id: dict(run_id=s.run_id, sha256=s.sha256, rows=s.row_count,
                                               priced=s.priced_count, fresh=s.fresh,
                                               fetched_at=s.fetched_at.isoformat() if s.fetched_at else None)
                               for s in checked})
        (folder / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding='utf-8')
        return dict(shops=len(checked), rows=sum(s.row_count for s in checked),
                    priced=sum(s.priced_count for s in checked), runs=len({s.run_id for s in checked}))

    # ---- evaluation locks (#324) -------------------------------------------------------------------
    @staticmethod
    def _lock(row) -> dict:
        return dict(active=row['ended_at'] is None, issue=row['issue'], catalog_run=row['catalog_run'],
                    since=as_utc(row['started_at']).isoformat(),
                    ended=as_utc(row['ended_at']).isoformat() if row['ended_at'] else None)

    def active_lock(self) -> dict | None:
        """The active lock ({active, issue, catalog_run, since}), or None. A database without the table has
        never been locked."""
        with self.engine.connect() as db:
            if not inspect(db).has_table(LOCKS.name, schema=None if self.sqlite else SCHEMA):
                return None
            row = db.execute(select(LOCKS).where(LOCKS.c.ended_at.is_(None))).mappings().first()
        if row is None:
            return None
        lock = self._lock(row)
        lock.pop('ended')
        return lock

    def lock_start(self, issue: int, catalog_run: str, *, now: datetime | None = None) -> dict:
        """Start an evaluation window on a finished, non-test catalogue run and pin that run.
        Repeating the same start is a no-op; any other start while a lock is active is refused."""
        if type(issue) is not int or issue < 1:
            raise StoreError('the issue must be a positive number')
        current = self.active_lock()
        if current:
            if (current['issue'], current['catalog_run']) == (issue, catalog_run):
                return current
            raise StoreError(f"evaluation lock #{current['issue']} is already active since {current['since']}")
        run = self.run(catalog_run)
        if run is None:
            raise StoreError('unknown catalogue run id')
        if run['finished_at'] is None or run['test']:
            raise StoreError('an evaluation locks a finished, non-test catalogue run')
        if is_abandoned(run):
            raise StoreError('an abandoned catalogue run cannot be locked')
        self.pin(catalog_run, f'evaluation lock #{issue}')
        try:
            with self.engine.begin() as db:
                db.execute(LOCKS.insert().values(issue=issue, started_at=as_utc(now) or utcnow(),
                                                 catalog_run=catalog_run, ended_at=None, active=True))
        except IntegrityError:
            raise StoreError('another evaluation lock started at the same time') from None
        return self.active_lock()

    def lock_end(self, issue: int, *, now: datetime | None = None) -> dict:
        """End the active lock of this issue. The catalogue run stays pinned."""
        current = self.active_lock()
        if not current or current['issue'] != issue:
            raise StoreError(f'no active evaluation lock for #{issue}')
        with self.engine.begin() as db:
            db.execute(update(LOCKS).where(LOCKS.c.issue == issue, LOCKS.c.ended_at.is_(None))
                       .values(ended_at=as_utc(now) or utcnow(), active=None))
        return dict(active=False, issue=None, catalog_run=None, since=None)

    def locks_between(self, start: datetime, end: datetime) -> list[dict]:
        """Locks that were active at some time in [start, end] (the health watchdog excuses them)."""
        with self.engine.connect() as db:
            if not inspect(db).has_table(LOCKS.name, schema=None if self.sqlite else SCHEMA):
                return []
            rows = db.execute(select(LOCKS).where(LOCKS.c.started_at <= end)).mappings().all()
        return [self._lock(r) for r in rows if r['ended_at'] is None or as_utc(r['ended_at']) >= as_utc(start)]

    # ---- retention ---------------------------------------------------------------------------------
    def pin(self, run_id: str, note: str | None = None, *, pinned: bool = True) -> None:
        with self.engine.begin() as db:
            done = db.execute(update(RUNS).where(RUNS.c.run_id == run_id)
                              .values(pinned=pinned, pin_note=note if pinned else None)).rowcount
        if not done:
            raise StoreError('unknown run id')

    def prune(self, *, days: int = RETENTION_DAYS, now: datetime | None = None) -> dict:
        """Delete runs that started more than ``days`` ago, keeping pinned runs and, for every shop, the
        run that holds its newest snapshot (so ``fetch`` never comes back empty)."""
        cutoff = (as_utc(now) or utcnow()) - timedelta(days=days)
        keep = set(self._newest().values())
        with self.engine.begin() as db:
            old = [r for r in db.execute(select(RUNS.c.run_id, RUNS.c.pinned, RUNS.c.started_at)).mappings()
                   if as_utc(r['started_at']) < cutoff and not r['pinned'] and r['run_id'] not in keep]
            ids = [r['run_id'] for r in old]
            removed = 0
            if ids:
                removed = db.execute(delete(SNAPS).where(SNAPS.c.run_id.in_(ids))).rowcount
                db.execute(delete(RUNS).where(RUNS.c.run_id.in_(ids)))
        return dict(runs_deleted=len(ids), snapshots_deleted=removed, kept_as_latest=len(keep))

    def discard(self, run_id: str) -> None:
        """Delete a run marked as a test, with its snapshots. Real runs are only removed by ``prune``."""
        current = self.run(run_id)
        if current is None:
            raise StoreError('unknown run id')
        if not current['test']:
            raise StoreError('only runs marked as a test can be discarded')
        with self.engine.begin() as db:
            db.execute(delete(SNAPS).where(SNAPS.c.run_id == run_id))
            db.execute(delete(RUNS).where(RUNS.c.run_id == run_id))

    def abandon(self, run_id: str, reason: str, *, now: datetime | None = None,
                shops: dict[str, dict] | None = None) -> dict:
        """Close a real run whose process died before publishing (#310): it gets a finish time and the
        reason in its errors, and nothing is published. Only an unfinished, unpinned, non-test run with no
        snapshots qualifies, so a run that published anything keeps its record untouched. The row stays
        for the audit; an abandoned run is never the latest catalogue (it has no snapshots) nor locked.
        ``shops`` records how each shop ended, when known (#575)."""
        reason = ' '.join((reason or '').split())
        if reason.lower().startswith(ABANDONED):
            reason = reason[len(ABANDONED):].strip()
        if not reason:
            raise StoreError('abandoning a run needs a reason')
        with self.engine.begin() as db:
            row = db.execute(select(RUNS).where(RUNS.c.run_id == run_id).with_for_update()).mappings().first()
            if row is None:
                raise StoreError('unknown run id')
            current = self._run(row)
            if current['test']:
                raise StoreError('a test run is discarded, not abandoned')
            if current['finished_at'] is not None:
                raise StoreError('run already finished')
            if current['pinned']:
                raise StoreError('a pinned run cannot be abandoned')
            if db.execute(select(SNAPS.c.shop_id).where(SNAPS.c.run_id == run_id).limit(1)).first():
                raise StoreError('the run has published snapshots; it cannot be abandoned')
            finished = as_utc(now) or utcnow()
            errors = list(current['errors']) + [f'{ABANDONED}{reason}'[:500]]
            db.execute(update(RUNS).where(RUNS.c.run_id == run_id, RUNS.c.finished_at.is_(None))
                       .values(finished_at=finished, errors=errors,
                               **({'shops': {k: dict(v, published=False) for k, v in shops.items()}}
                                  if shops else {})))
        return dict(abandoned=run_id, finished_at=finished.isoformat(), reason=reason)


# ---- command line -----------------------------------------------------------------------------------
def summary_markdown(run: dict) -> str:
    """Counts only: shop ids, statuses and row numbers. Never rows, URLs or reasons with links."""
    lines = [f"### Catalogue run `{run['run_id']}`", '',
             f"Mode {run['mode']}, trigger {run['trigger']}, started {run['started_at']:%Y-%m-%d %H:%M} UTC, "
             f"finished {run['finished_at']:%H:%M} UTC." if run['finished_at'] else 'Not finished.', '',
             '| Shop | Status | Rows | Priced | Uploaded |', '| --- | --- | ---: | ---: | --- |']
    for shop_id, s in sorted(run['shops'].items()):
        status = str(s.get('status', '?')) + (', partial' if s.get('partial') else '') \
            + (', left to catch-up' if s.get('catch_up_pending') else '') + (', retried' if s.get('retried') else '')
        lines.append(f"| {shop_id} | {status} | {s.get('file_rows', s.get('rows', ''))} | "
                     f"{s.get('file_priced', s.get('priced', ''))} | {'yes' if s.get('published') else 'no'} |")
    if run['errors']:
        lines += ['', f"{len(run['errors'])} run errors (see the run record)."]
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None, store: CatalogStore | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m app.scout.catalog_store', description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('begin')
    p.add_argument('--mode', choices=MODES, default='daily')
    p.add_argument('--trigger', choices=TRIGGERS, default='manual')
    p.add_argument('--test', action='store_true')
    p = sub.add_parser('publish')
    p.add_argument('folder', type=Path)
    p.add_argument('--report', type=Path)
    p.add_argument('--run')
    p.add_argument('--mode', choices=MODES, default='daily')
    p.add_argument('--trigger', choices=TRIGGERS, default='manual')
    p.add_argument('--test', action='store_true')
    p.add_argument('--summary', type=Path, help='append a Markdown table of counts (for $GITHUB_STEP_SUMMARY)')
    p.add_argument('--all-shops', action='store_true', help='also publish shops the directory has disabled')
    p = sub.add_parser('fetch')
    p.add_argument('folder', type=Path)
    p.add_argument('--run')
    p.add_argument('--all-shops', action='store_true', help='also fetch shops the directory has disabled')
    p = sub.add_parser('pin')
    p.add_argument('run_id')
    p.add_argument('--note')
    p = sub.add_parser('unpin')
    p.add_argument('run_id')
    p = sub.add_parser('prune')
    p.add_argument('--days', type=int, default=RETENTION_DAYS)
    p = sub.add_parser('discard')
    p.add_argument('run_id')
    p = sub.add_parser('abandon')
    p.add_argument('run_id')
    p.add_argument('--reason', required=True)
    p = sub.add_parser('status')
    p.add_argument('--limit', type=int, default=5)
    p = sub.add_parser('eval-lock', help='evaluation windows: no catalogue runs while one is active')
    lock_sub = p.add_subparsers(dest='lock_command', required=True)
    q = lock_sub.add_parser('start')
    q.add_argument('--issue', type=int, required=True)
    q.add_argument('--catalog-run', required=True)
    q = lock_sub.add_parser('end')
    q.add_argument('--issue', type=int, required=True)
    lock_sub.add_parser('status')
    args = parser.parse_args(argv)
    url = None
    try:
        store = store or CatalogStore.from_env()
        url = store.url
        if args.command == 'eval-lock' and args.lock_command == 'status':
            lock = store.active_lock()   # reading needs no table rights: developers have read-only logins
            print(json.dumps(lock or dict(active=False, issue=None, catalog_run=None, since=None)))
            return LOCKED_EXIT if lock else 0
        store.create()
        if args.command == 'eval-lock':
            if args.lock_command == 'start':
                print(json.dumps(store.lock_start(args.issue, args.catalog_run)))
            else:
                print(json.dumps(store.lock_end(args.issue)))
        elif args.command == 'begin':
            print(store.begin(mode=args.mode, trigger=args.trigger, test=args.test))
        elif args.command == 'publish':
            report, errors = read_report(args.report)
            result = store.publish(args.folder, report=report, report_errors=errors, run_id=args.run,
                                   mode=args.mode, trigger=args.trigger, test=args.test,
                                   only=None if args.all_shops else live_shop_ids())
            print(json.dumps(result))
            if args.summary:
                with open(args.summary, 'a', encoding='utf-8') as out:
                    out.write(summary_markdown(store.run(result['run_id'])))
        elif args.command == 'fetch':
            only = None if args.all_shops or args.run else live_shop_ids()
            print(json.dumps(store.fetch(args.folder, run_id=args.run, only=only)))
        elif args.command == 'pin':
            store.pin(args.run_id, args.note)
            print(json.dumps(dict(pinned=args.run_id)))
        elif args.command == 'unpin':
            store.pin(args.run_id, pinned=False)
            print(json.dumps(dict(unpinned=args.run_id)))
        elif args.command == 'prune':
            print(json.dumps(store.prune(days=args.days)))
        elif args.command == 'discard':
            store.discard(args.run_id)
            print(json.dumps(dict(discarded=args.run_id)))
        elif args.command == 'abandon':
            print(json.dumps(store.abandon(args.run_id, args.reason)))
        elif args.command == 'status':
            for r in store.runs(limit=args.limit):
                print(json.dumps(dict(run_id=r['run_id'], mode=r['mode'], trigger=r['trigger'],
                                      started_at=r['started_at'].isoformat(),
                                      finished_at=r['finished_at'].isoformat() if r['finished_at'] else None,
                                      pinned=r['pinned'], shops=len(r['shops']),
                                      ok=sum(1 for s in r['shops'].values() if is_fresh(s)))))
        return 0
    except EvalLocked as exc:
        print(f'catalog_store: {exc}', file=sys.stderr)
        return LOCKED_EXIT
    except StoreError as exc:
        print(f'catalog_store: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:   # a database error can quote connection details; never print them
        print(f'catalog_store: {type(exc).__name__}: {redact(exc, url or os.environ.get(ENV))}'[:600],
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
