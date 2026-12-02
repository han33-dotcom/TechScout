"""The shop directory in the catalogue database (#556): shops, their admissions and every change to them.

The directory used to be ``config/scout-shops.json`` with evidence in ``config/shop-admission/``, changed
through pull requests. It is data, so it moves to the catalogue database (Neon, schema ``catalog``), and the
history below replaces the pull request as the record of who changed what, when and why.

Tables (their own ``MetaData``: the nightly catalogue jobs call ``CatalogStore.create()`` with a login that
may not create tables, so these are created only by ``setup``):

* ``shops``: the current state of each shop, one row per shop. ``status`` is one of ``STATUSES``; the
  directory the scout reads is the shops in ``DIRECTORY`` (today's file: trial, live and disabled).
* ``shop_events``: append-only history. One row per change: status move, field change, block or unblock,
  with its actor (``workflow:<name>#<run id>`` or ``github:<login>``), reason, evidence and code commit.
* ``shop_admissions``: append-only. One row per admission contract result, waiver or imported record, with
  the evidence record (URLs, page hashes, short quotes; never page bodies) and its SHA-256.
* ``blocked_hosts``: hosts that may never join. Adding or removing one is also a ``shop_events`` row.
* ``shop_provenance``: what each provenance key means.

``setup`` is the migration: idempotent, run from main by ``shop-directory.yml`` with the catalogue writer
login (``catalog_writer`` owns the schema). On Postgres it also installs triggers that refuse UPDATE, DELETE
and TRUNCATE on the two append-only tables, whatever the role, and, once the ``shop_writer`` login exists
(created with SQL, ``CREATE ROLE shop_writer LOGIN PASSWORD ...``, not in the Neon console, whose roles join
``neon_superuser``), grants it INSERT only on those two tables and
nothing on the catalogue runs. Its connection string is ``TECHSCOUT_SHOPS_WRITER_URL``, a secret of the
GitHub environment ``demo``, which only main may use (the shop trial and discovery jobs already run in it).

Every change goes through ``ShopDirectory.apply`` (or ``block_host``/``unblock_host``): it checks the move
against ``ALLOWED``, refuses while an evaluation lock is active, validates the entry with the same rules as
the file (``shops.check``), and writes the shop row and its history row in one transaction.

Commands (the connection string comes from an environment variable and is never printed)::

    setup [--url-env NAME]                         create the tables and the append-only triggers
    import --registry FILE --evidence DIR [--actor A] [--commit SHA]
                                                   one-time, idempotent import of the repository files
    parity --registry FILE --evidence DIR          exit 1 if the database differs from the files
    export [--out FILE]                            the directory in the file's format (sorted by shop id)
    materialize --to DIR                           DIR/scout-shops.json and DIR/shop-admission/ from the database
    status                                         shops per status
    history [SHOP_ID] [--limit N]                  the newest changes, one JSON line each
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import (JSON, BigInteger, Boolean, Column, DateTime, Integer, MetaData, String, Table, Text,
                        UniqueConstraint, delete, select, text, update)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError

from app.scout import catalog_store as cs
from app.scout import shops as shop_dir

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = cs.SCHEMA
READ_ENV = cs.ENV                          # TECHSCOUT_CATALOG_URL: any login that can read the schema
WRITE_ENV = 'TECHSCOUT_SHOPS_WRITER_URL'   # the shop_writer login, only in workflows that run from main

STATUSES = ('candidate', 'trial', 'live', 'disabled', 'rejected', 'blocked')
DIRECTORY = ('trial', 'live', 'disabled')   # what the scout's directory lists, as the file did
# Status moves. A move to the same status is a field or flag change. ``import`` may set any status: it
# mirrors the repository file before the cut-over.
ALLOWED: dict[str | None, frozenset[str]] = {
    None: frozenset({'candidate', 'trial', 'rejected', 'blocked'}),
    'candidate': frozenset({'trial', 'rejected', 'blocked'}),
    'trial': frozenset({'live', 'disabled', 'blocked'}),
    'live': frozenset({'disabled', 'blocked'}),
    'disabled': frozenset({'trial', 'live', 'blocked'}),
    'rejected': frozenset({'candidate', 'blocked'}),
    'blocked': frozenset({'candidate'}),   # only a person, on a shop-review issue
}
# The entry's fields besides shop_id and status, as the file had them, with the file's defaults.
FIELDS = ('name', 'origin', 'platform', 'country', 'city', 'currency', 'provenance', 'notes', 'feed_url',
          'search_url', 'categories', 'nightly_refresh', 'github_blocked')
DEFAULTS = dict(country=None, city=None, currency=None, provenance='', notes='', feed_url=None, search_url=None,
                categories=[], nightly_refresh=True, github_blocked=False, enabled=True, trial=False)
# The file's key order, so an export reads like the file did.
KEY_ORDER = ('shop_id', 'name', 'origin', 'platform', 'country', 'city', 'currency', 'provenance', 'notes',
             'feed_url', 'search_url', 'categories', 'enabled', 'trial', 'nightly_refresh', 'github_blocked')
ACTOR_PREFIXES = ('workflow:', 'github:')
EVIDENCE_SKIP = ('approved.json', 'blocked.json')
PURPOSE = ('Lebanese shops the scout agent may search and read: an export of catalog.shops (#556). The database '
           'is the directory; this file is a copy for evaluation locks and offline reruns, never edited by hand.')

shop_metadata = MetaData(schema=SCHEMA)
JSONType = JSON().with_variant(JSONB(), 'postgresql')
SerialId = BigInteger().with_variant(Integer(), 'sqlite')   # SQLite autoincrements INTEGER keys only

SHOPS = Table(
    'shops', shop_metadata,
    Column('shop_id', String(80), primary_key=True),
    Column('status', String(16), nullable=False),
    Column('name', Text, nullable=False),
    Column('origin', Text, nullable=False, unique=True),
    Column('platform', String(20), nullable=False),
    Column('country', String(8)),
    Column('city', Text),
    Column('currency', String(8)),
    Column('provenance', Text, nullable=False, default=''),
    Column('notes', Text, nullable=False, default=''),
    Column('feed_url', Text),
    Column('search_url', Text),
    Column('categories', JSONType),
    Column('nightly_refresh', Boolean, nullable=False, default=True),
    Column('github_blocked', Boolean, nullable=False, default=False),
    Column('updated_at', DateTime(timezone=True), nullable=False),
    Column('version', Integer, nullable=False),
)

EVENTS = Table(
    'shop_events', shop_metadata,
    Column('id', SerialId, primary_key=True, autoincrement=True),
    Column('at', DateTime(timezone=True), nullable=False),
    Column('shop_id', String(80), index=True),      # NULL for a blocked-host change
    Column('kind', String(16), nullable=False),     # import, status, fields, block, unblock
    Column('from_status', String(16)),
    Column('to_status', String(16)),
    Column('changes', JSONType),                    # {field: [old, new]}; for a host change {host: [...]}
    Column('reason', Text, nullable=False),
    Column('actor', Text, nullable=False),
    Column('evidence_ref', Text),                   # admission id, catalogue run, issue or comment URL, file@commit
    Column('source_commit', String(40)),            # the commit of the code that made the change
)

ADMISSIONS = Table(
    'shop_admissions', shop_metadata,
    Column('id', SerialId, primary_key=True, autoincrement=True),
    Column('shop_id', String(80), nullable=False, index=True),
    Column('kind', String(16), nullable=False),     # collect, recheck, first_read, waiver, import
    Column('decided_at', DateTime(timezone=True), nullable=False),
    Column('contract', Integer),
    Column('passed', Boolean),
    Column('decision', JSONType),                   # {passed, checks, failed, unclear}
    Column('waived', JSONType),                     # checks a team member waived on a shop-review issue
    Column('review_issue', Integer),
    Column('record', JSONType, nullable=False),     # the evidence record (or the waiver entry)
    Column('record_sha256', String(64), nullable=False),
    Column('actor', Text, nullable=False),
    Column('source_commit', String(40)),
    UniqueConstraint('shop_id', 'record_sha256', name='shop_admissions_record_once'),
)

BLOCKED = Table(
    'blocked_hosts', shop_metadata,
    Column('host', String(253), primary_key=True),
    Column('reason', Text, nullable=False),
    Column('added_at', DateTime(timezone=True), nullable=False),
    Column('actor', Text, nullable=False),
)

PROVENANCE = Table(
    'shop_provenance', shop_metadata,
    Column('key', String(80), primary_key=True),
    Column('description', Text, nullable=False),
)

APPEND_ONLY = ('shop_events', 'shop_admissions')
WRITER_ROLE = 'shop_writer'
# The writer login's rights, granted by ``setup`` (run as catalog_writer, which owns the schema) once the
# login exists. Reading: catalog_writer's default privileges already give catalog_read (demo_read and the
# team's *_read logins) SELECT on every table it creates, these included.
GRANTS_SQL = f"""DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{WRITER_ROLE}') THEN
    GRANT USAGE ON SCHEMA {SCHEMA} TO {WRITER_ROLE};
    GRANT SELECT ON {SCHEMA}.catalog_eval_locks TO {WRITER_ROLE};
    GRANT SELECT, INSERT, UPDATE ON {SCHEMA}.shops, {SCHEMA}.shop_provenance TO {WRITER_ROLE};
    GRANT SELECT, INSERT ON {SCHEMA}.shop_events, {SCHEMA}.shop_admissions TO {WRITER_ROLE};
    GRANT SELECT, INSERT, DELETE ON {SCHEMA}.blocked_hosts TO {WRITER_ROLE};
    GRANT USAGE ON SEQUENCE {SCHEMA}.shop_events_id_seq, {SCHEMA}.shop_admissions_id_seq TO {WRITER_ROLE};
  END IF;
END $$"""
GUARD_SQL = [
    f"""CREATE OR REPLACE FUNCTION {SCHEMA}.shop_history_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION '%.% is append-only', TG_TABLE_SCHEMA, TG_TABLE_NAME; END $$""",
] + [stmt for table in APPEND_ONLY for stmt in (
    f'DROP TRIGGER IF EXISTS {table}_append_only ON {SCHEMA}.{table}',
    f'CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON {SCHEMA}.{table} '
    f'FOR EACH STATEMENT EXECUTE FUNCTION {SCHEMA}.shop_history_append_only()',
)]


class DirectoryError(cs.StoreError):
    """A change the directory refuses: not an allowed move, a bad entry, a blocked host, a bad actor."""


def record_sha(record) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def status_of(entry: dict) -> str:
    """The status of a file entry: enabled and trial, enabled, or not enabled."""
    if not entry.get('enabled', True):
        return 'disabled'
    return 'trial' if entry.get('trial', False) else 'live'


def blocked_by(host: str, blocked_hosts) -> str | None:
    """The blocked host that ``host`` is, or is a subdomain of (the admission contract's rule)."""
    from app.scout.admission import bare_host
    host = bare_host(host)
    for b in blocked_hosts:
        b = bare_host(str(b))
        if b and (host == b or host.endswith('.' + b)):
            return b
    return None


def git_head(root: Path = ROOT) -> str | None:
    out = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True)
    return out.stdout.strip() or None if out.returncode == 0 else None


def workflow_actor(environ=os.environ) -> str | None:
    """``workflow:<name>#<run id>`` inside GitHub Actions, else None."""
    run, name = environ.get('GITHUB_RUN_ID'), environ.get('GITHUB_WORKFLOW')
    return f'workflow:{name}#{run}' if run and name else None


class ShopDirectory:
    """Reads and changes the directory in the catalogue database. ``store`` gives the engine and the
    evaluation lock."""

    def __init__(self, store: cs.CatalogStore):
        self.store = store
        self.engine = store.engine

    @classmethod
    def from_env(cls, *, write: bool = False, environ=os.environ) -> 'ShopDirectory':
        name = WRITE_ENV if write else READ_ENV
        url = (environ.get(name) or '').strip()
        if not url:
            raise cs.StoreError(f'{name} is not set')
        return cls(cs.CatalogStore(url))

    def create(self) -> None:
        """Create the tables (idempotent) and, on Postgres, the append-only triggers. Needs a login that
        may create objects in the schema."""
        shop_metadata.create_all(self.engine, checkfirst=True)
        if not self.store.sqlite:
            self.store.create()   # catalog_eval_locks, which the grants name
            with self.engine.begin() as db:
                for stmt in GUARD_SQL + [GRANTS_SQL]:
                    db.execute(text(stmt))

    # ---- reads -------------------------------------------------------------------------------------
    @staticmethod
    def _entry(row) -> dict:
        """A shop row in the file's shape: every key, the file's defaults filled in."""
        entry = {k: row[k] for k in ('shop_id',) + FIELDS}
        entry['categories'] = list(entry['categories'] or [])
        entry['provenance'], entry['notes'] = entry['provenance'] or '', entry['notes'] or ''
        entry['enabled'] = row['status'] in ('trial', 'live')
        entry['trial'] = row['status'] == 'trial'
        entry['status'] = row['status']
        return entry

    def shops(self, statuses=DIRECTORY) -> list[dict]:
        """Shops with these statuses, as entries in the file's shape plus ``status``, by shop id."""
        query = select(SHOPS).order_by(SHOPS.c.shop_id)
        if statuses is not None:
            query = query.where(SHOPS.c.status.in_(tuple(statuses)))
        with self.engine.connect() as db:
            return [self._entry(r) for r in db.execute(query).mappings()]

    def shop(self, shop_id: str) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(select(SHOPS).where(SHOPS.c.shop_id == shop_id)).mappings().first()
        return self._entry(row) if row else None

    def blocked(self) -> list[dict]:
        with self.engine.connect() as db:
            return [dict(host=r['host'], reason=r['reason'])
                    for r in db.execute(select(BLOCKED).order_by(BLOCKED.c.host)).mappings()]

    def provenance_keys(self) -> dict[str, str]:
        with self.engine.connect() as db:
            return {r['key']: r['description']
                    for r in db.execute(select(PROVENANCE).order_by(PROVENANCE.c.key)).mappings()}

    def admissions(self, shop_id: str | None = None, *, kind: str | None = None) -> list[dict]:
        query = select(ADMISSIONS).order_by(ADMISSIONS.c.id)
        if shop_id is not None:
            query = query.where(ADMISSIONS.c.shop_id == shop_id)
        if kind is not None:
            query = query.where(ADMISSIONS.c.kind == kind)
        with self.engine.connect() as db:
            rows = [dict(r) for r in db.execute(query).mappings()]
        for r in rows:
            r['decided_at'] = cs.as_utc(r['decided_at'])
        return rows

    def latest_record(self, shop_id: str) -> dict | None:
        """The newest evidence record of a shop (not a waiver), as ``config/shop-admission/<id>.json`` was."""
        rows = [r for r in self.admissions(shop_id) if r['kind'] != 'waiver']
        return rows[-1]['record'] if rows else None

    def approvals(self) -> list[dict]:
        """The team's waivers, in the shape of ``approved.json`` entries."""
        return [dict(shop_id=r['shop_id'], checks=list(r['waived'] or []), issue=r['review_issue'],
                     approved_by=r['actor'].removeprefix('github:'))
                for r in self.admissions(kind='waiver')]

    def events(self, shop_id: str | None = None, *, limit: int | None = None) -> list[dict]:
        query = select(EVENTS).order_by(EVENTS.c.id.desc())
        if shop_id is not None:
            query = query.where(EVENTS.c.shop_id == shop_id)
        if limit:
            query = query.limit(limit)
        with self.engine.connect() as db:
            rows = [dict(r) for r in db.execute(query).mappings()]
        for r in rows:
            r['at'] = cs.as_utc(r['at'])
        return rows

    def export(self) -> dict:
        """The directory in the file's format: header, provenance keys, one entry per shop (file defaults
        left out), sorted by shop id so the bytes are the same for the same directory."""
        shops = []
        for entry in self.shops():
            entry.pop('status')
            shops.append({k: entry[k] for k in KEY_ORDER
                          if k in ('shop_id', 'name', 'origin', 'platform') or entry[k] != DEFAULTS.get(k)})
        return dict(purpose=PURPOSE, provenance_keys=self.provenance_keys(), shops=shops)

    # ---- changes -----------------------------------------------------------------------------------
    @staticmethod
    def _check_who(reason: str, actor: str) -> None:
        if not (reason or '').strip():
            raise DirectoryError('every change needs a reason')
        if not isinstance(actor, str) or not actor.startswith(ACTOR_PREFIXES) or len(actor) <= len('github:'):
            raise DirectoryError('the actor must be workflow:<name>#<run id> or github:<login>')

    def _not_locked(self) -> None:
        lock = self.store.active_lock()
        if lock:
            raise cs.EvalLocked(f"evaluation lock #{lock['issue']} is active since {lock['since']}; the shop "
                                'directory does not change until it ends')

    def apply(self, shop_id: str, *, to_status: str | None = None, fields: dict | None = None, reason: str,
              actor: str, evidence_ref: str | None = None, source_commit: str | None = None,
              kind: str | None = None, now: datetime | None = None) -> dict | None:
        """Change one shop: its status (``to_status``), its fields, or both, and record the change. Returns
        the history row, or None when nothing changes (so repeating a change is harmless)."""
        self._check_who(reason, actor)
        fields = dict(fields or {})
        unknown = set(fields) - set(FIELDS)
        if unknown:
            raise DirectoryError(f'{shop_id}: unknown fields {sorted(unknown)}')
        if to_status is not None and to_status not in STATUSES:
            raise DirectoryError(f'{shop_id}: unknown status {to_status}')
        self._not_locked()
        now = cs.as_utc(now) or cs.utcnow()
        with self.engine.begin() as db:
            current = db.execute(select(SHOPS).where(SHOPS.c.shop_id == shop_id).with_for_update()
                                 ).mappings().first()
            before = dict(current) if current else None
            from_status = before['status'] if before else None
            status = to_status or from_status
            if status is None:
                raise DirectoryError(f'{shop_id}: a new shop needs a status')
            if kind != 'import' and status != from_status and status not in ALLOWED[from_status]:
                raise DirectoryError(f'{shop_id}: {from_status or "new"} -> {status} is not an allowed move')
            if from_status == 'blocked' and status != 'blocked' and not (
                    actor.startswith('github:') and evidence_ref):
                raise DirectoryError(f'{shop_id}: only a team member on a shop-review issue may unblock a shop')
            base = {k: before[k] for k in FIELDS} if before else {k: DEFAULTS.get(k) for k in FIELDS}
            after = dict(base, **fields)
            after['categories'] = list(after['categories'] or [])
            for k in ('provenance', 'notes'):
                after[k] = after[k] or ''
            for k in ('name', 'origin', 'platform'):
                if not after.get(k):
                    raise DirectoryError(f'{shop_id}: {k} is required')
            entry = dict(after, shop_id=shop_id, enabled=status in ('trial', 'live'), trial=status == 'trial')
            try:
                shop_dir.check(shop_dir.from_row(entry))
            except ValueError as exc:
                raise DirectoryError(str(exc)) from None
            if status in ('candidate', 'trial', 'live'):   # a disabled entry may stay on record (hicart)
                hosts = [r['host'] for r in db.execute(select(BLOCKED.c.host)).mappings()]
                hit = blocked_by(after['origin'], hosts)
                if hit:
                    raise DirectoryError(f'{shop_id}: {after["origin"]} is on the blocked list ({hit})')
            changes = {k: [base[k] if before else None, after[k]] for k in FIELDS
                       if not before or base[k] != after[k]}
            if before and status == from_status and not changes:
                return None
            values = dict(after, status=status, updated_at=now)
            if before:
                done = db.execute(update(SHOPS).where(SHOPS.c.shop_id == shop_id,
                                                      SHOPS.c.version == before['version'])
                                  .values(**values, version=before['version'] + 1)).rowcount
                if done != 1:
                    raise DirectoryError(f'{shop_id}: changed by someone else at the same time; try again')
            else:
                try:
                    db.execute(SHOPS.insert().values(shop_id=shop_id, version=1, **values))
                except IntegrityError:
                    raise DirectoryError(f'{shop_id}: the shop id or origin is already in the directory') from None
            event = dict(at=now, shop_id=shop_id,
                         kind=kind or ('status' if status != from_status else 'fields'),
                         from_status=from_status, to_status=status, changes=changes, reason=reason.strip(),
                         actor=actor, evidence_ref=evidence_ref, source_commit=source_commit)
            event['id'] = db.execute(EVENTS.insert().values(**event)).inserted_primary_key[0]
        return event

    def block_host(self, host: str, reason: str, *, actor: str, evidence_ref: str | None = None,
                   source_commit: str | None = None, now: datetime | None = None) -> dict | None:
        from app.scout.admission import bare_host
        self._check_who(reason, actor)
        self._not_locked()
        host, now = bare_host(host), cs.as_utc(now) or cs.utcnow()
        if not host:
            raise DirectoryError('no host to block')
        with self.engine.begin() as db:
            if db.execute(select(BLOCKED.c.host).where(BLOCKED.c.host == host)).first():
                return None
            db.execute(BLOCKED.insert().values(host=host, reason=reason.strip(), added_at=now, actor=actor))
            event = dict(at=now, shop_id=None, kind='block', from_status=None, to_status=None,
                         changes={'host': [None, host]}, reason=reason.strip(), actor=actor,
                         evidence_ref=evidence_ref, source_commit=source_commit)
            event['id'] = db.execute(EVENTS.insert().values(**event)).inserted_primary_key[0]
        return event

    def unblock_host(self, host: str, reason: str, *, actor: str, evidence_ref: str,
                     source_commit: str | None = None, now: datetime | None = None) -> dict | None:
        """Only a team member, on a shop-review issue (``evidence_ref``), removes a host from the list."""
        from app.scout.admission import bare_host
        self._check_who(reason, actor)
        if not actor.startswith('github:') or not evidence_ref:
            raise DirectoryError('only a team member on a shop-review issue may unblock a host')
        self._not_locked()
        host, now = bare_host(host), cs.as_utc(now) or cs.utcnow()
        with self.engine.begin() as db:
            if not db.execute(delete(BLOCKED).where(BLOCKED.c.host == host)).rowcount:
                return None
            event = dict(at=now, shop_id=None, kind='unblock', from_status=None, to_status=None,
                         changes={'host': [host, None]}, reason=reason.strip(), actor=actor,
                         evidence_ref=evidence_ref, source_commit=source_commit)
            event['id'] = db.execute(EVENTS.insert().values(**event)).inserted_primary_key[0]
        return event

    def record_admission(self, shop_id: str, record: dict, *, kind: str, actor: str,
                         source_commit: str | None = None, waived=(), review_issue: int | None = None,
                         now: datetime | None = None) -> int | None:
        """Add one admission row. The same record for the same shop is stored once (returns None)."""
        self._check_who('admission', actor)
        decision = record.get('decision') if isinstance(record.get('decision'), dict) else None
        sha = record_sha(record)
        with self.engine.begin() as db:
            if db.execute(select(ADMISSIONS.c.id).where(ADMISSIONS.c.shop_id == shop_id,
                                                        ADMISSIONS.c.record_sha256 == sha)).first():
                return None
            return db.execute(ADMISSIONS.insert().values(
                shop_id=shop_id, kind=kind, decided_at=cs.as_utc(now) or cs.parse_time(record.get('checked_at'))
                or cs.utcnow(), contract=record.get('contract') if isinstance(record.get('contract'), int) else None,
                passed=decision.get('passed') if decision else None, decision=decision,
                waived=list(waived) or None, review_issue=review_issue, record=record, record_sha256=sha,
                actor=actor, source_commit=source_commit)).inserted_primary_key[0]

    # ---- the one-time import -----------------------------------------------------------------------
    def import_repo(self, registry: Path, evidence_dir: Path, *, actor: str, source_commit: str | None,
                    now: datetime | None = None) -> dict:
        """Copy ``config/scout-shops.json`` and ``config/shop-admission/`` into the database. Idempotent: a
        second run with the same files changes nothing. A file entry that differs from its row is brought
        in line (with an ``import`` event), so the files stay the source until the cut-over."""
        at = (source_commit or 'working tree')[:12]
        doc = json.loads(Path(registry).read_text(encoding='utf-8'))
        shop_dir.load(registry)   # the file itself must pass the directory rules
        summary = dict(shops=0, records=0, waivers=0, blocked=0, provenance=0, unchanged=0)
        with self.engine.begin() as db:
            have = {r['key']: r['description'] for r in db.execute(select(PROVENANCE)).mappings()}
            for key, description in (doc.get('provenance_keys') or {}).items():
                if key not in have:
                    db.execute(PROVENANCE.insert().values(key=key, description=description))
                elif have[key] != description:
                    db.execute(update(PROVENANCE).where(PROVENANCE.c.key == key).values(description=description))
                else:
                    continue
                summary['provenance'] += 1
        blocked_doc = Path(evidence_dir) / 'blocked.json'
        if blocked_doc.is_file():
            for b in json.loads(blocked_doc.read_text(encoding='utf-8')).get('blocked', []):
                if self.block_host(b['host'], b.get('reason') or 'blocked', actor=actor, source_commit=source_commit,
                                   evidence_ref=f'config/shop-admission/blocked.json@{at}', now=now):
                    summary['blocked'] += 1
        listed = set()
        for row in doc['shops']:
            sid = row['shop_id']
            listed.add(sid)
            fields = {k: row.get(k, DEFAULTS.get(k)) for k in FIELDS}
            if self.apply(sid, to_status=status_of(row), fields=fields, kind='import', actor=actor,
                          reason=f'imported from config/scout-shops.json at {at}', source_commit=source_commit,
                          evidence_ref=f'config/scout-shops.json@{at}', now=now):
                summary['shops'] += 1
            else:
                summary['unchanged'] += 1
        for path in sorted(Path(evidence_dir).glob('*.json')):
            if path.name in EVIDENCE_SKIP:
                continue
            record = json.loads(path.read_text(encoding='utf-8'))
            sid = record.get('shop_id') or path.stem
            if sid not in listed and self.shop(sid) is None:
                # Evidence kept after the shop left the directory (or never joined it): known, not listed.
                origin = record.get('origin') or ''
                platform = (record.get('detected') or {}).get('platform') if isinstance(record.get('detected'),
                                                                                         dict) else None
                self.apply(sid, to_status='rejected', kind='import', actor=actor, source_commit=source_commit,
                           fields=dict(name=record.get('name') or sid, origin=origin.rstrip('/'),
                                       platform=platform if platform in shop_dir.PLATFORMS else 'unknown',
                                       provenance=record.get('provenance_key') or record.get('provenance') or ''),
                           reason=f'imported: evidence record without a directory entry at {at} '
                                  '(the shop left or never joined the directory; git history has why)',
                           evidence_ref=f'config/shop-admission/{path.name}@{at}', now=now)
                summary['shops'] += 1
            if self.record_admission(sid, record, kind='import', actor=actor, source_commit=source_commit, now=now):
                summary['records'] += 1
        approved_doc = Path(evidence_dir) / 'approved.json'
        if approved_doc.is_file():
            for a in json.loads(approved_doc.read_text(encoding='utf-8')).get('approved', []):
                login = str(a.get('approved_by') or '').strip()
                if not login:
                    raise DirectoryError(f"approved.json: {a.get('shop_id')} names no approver")
                if self.record_admission(a['shop_id'], a, kind='waiver', actor=f'github:{login}',
                                         source_commit=source_commit, waived=a.get('checks') or (),
                                         review_issue=a.get('issue'), now=now):
                    summary['waivers'] += 1
        return summary

    def parity(self, registry: Path, evidence_dir: Path) -> list[str]:
        """Differences between the database and the repository files; empty when they agree."""
        problems = []
        file_doc = json.loads(Path(registry).read_text(encoding='utf-8'))
        mine = {s.shop_id: asdict(s) for s in shop_dir.load(registry)}
        theirs = {e['shop_id']: asdict(shop_dir.from_row(e)) for e in self.shops()}
        for sid in sorted(set(mine) | set(theirs)):
            if sid not in theirs:
                problems.append(f'{sid}: in the file, not in the database directory')
            elif sid not in mine:
                problems.append(f'{sid}: in the database directory, not in the file')
            elif mine[sid] != theirs[sid]:
                diff = {k: [mine[sid][k], theirs[sid][k]] for k in mine[sid] if mine[sid][k] != theirs[sid][k]}
                problems.append(f'{sid}: differs (file, database): {json.dumps(diff, ensure_ascii=False)}')
        if (file_doc.get('provenance_keys') or {}) != self.provenance_keys():
            problems.append('provenance keys differ')
        blocked_doc = Path(evidence_dir) / 'blocked.json'
        if blocked_doc.is_file():
            from app.scout.admission import bare_host
            want = {bare_host(b['host']) for b in json.loads(blocked_doc.read_text(encoding='utf-8'))['blocked']}
            got = {b['host'] for b in self.blocked()}
            if want != got:
                problems.append(f'blocked hosts differ: only in file {sorted(want - got)}, '
                                f'only in database {sorted(got - want)}')
        for path in sorted(Path(evidence_dir).glob('*.json')):
            if path.name in EVIDENCE_SKIP:
                continue
            record = json.loads(path.read_text(encoding='utf-8'))
            sid = record.get('shop_id') or path.stem
            if self.latest_record(sid) != record:
                problems.append(f'{sid}: the newest evidence record in the database is not {path.name}')
        approved_doc = Path(evidence_dir) / 'approved.json'
        if approved_doc.is_file():
            want = sorted(json.dumps(a, sort_keys=True) for a in
                          json.loads(approved_doc.read_text(encoding='utf-8'))['approved'])
            got = sorted(json.dumps(a, sort_keys=True) for a in self.approvals())
            if want != got:
                problems.append('waivers differ from approved.json')
        return problems


class Writer:
    """What a workflow writes: shop moves, field changes and admission records, as one actor at one commit.
    Workflows build it with ``from_env`` (the shop_writer login, ``workflow:<name>#<run id>``, GITHUB_SHA)."""

    def __init__(self, directory: ShopDirectory, *, actor: str, source_commit: str | None = None):
        self.directory, self.actor, self.source_commit = directory, actor, source_commit

    @classmethod
    def from_env(cls, environ=os.environ) -> 'Writer':
        actor = workflow_actor(environ)
        if not actor:
            raise DirectoryError('shop directory writes run in GitHub Actions (workflow:<name>#<run id>)')
        return cls(ShopDirectory.from_env(write=True, environ=environ), actor=actor,
                   source_commit=environ.get('GITHUB_SHA') or None)

    def record(self, shop_id: str, record: dict, *, kind: str) -> int | None:
        return self.directory.record_admission(shop_id, record, kind=kind, actor=self.actor,
                                               source_commit=self.source_commit)

    def move(self, shop_id: str, to_status: str | None, reason: str, *, fields: dict | None = None,
             evidence_ref: str | None = None) -> dict | None:
        return self.directory.apply(shop_id, to_status=to_status, fields=fields, reason=reason, actor=self.actor,
                                    evidence_ref=evidence_ref, source_commit=self.source_commit)

    def add_provenance(self, key: str, description: str) -> bool:
        with self.directory.engine.begin() as db:
            if db.execute(select(PROVENANCE.c.key).where(PROVENANCE.c.key == key)).first():
                return False
            db.execute(PROVENANCE.insert().values(key=key, description=description))
        return True

    def close(self) -> None:
        self.directory.engine.dispose()


def dumps_directory(doc: dict) -> str:
    """The directory as text in the file's layout: one shop per line."""
    head = {k: v for k, v in doc.items() if k != 'shops'}
    text_ = json.dumps(head, indent=2, ensure_ascii=False)[:-2]
    lines = ',\n'.join('    ' + json.dumps(s, ensure_ascii=False) for s in doc['shops'])
    return text_ + ',\n  "shops": [\n' + lines + '\n  ]\n}\n'


def materialize(directory: ShopDirectory, to: Path) -> dict:
    """Write the database's directory in the repository's layout under ``to``: ``scout-shops.json`` and
    ``shop-admission/`` (each shop's newest evidence record, ``approved.json``, ``blocked.json``). Jobs run
    this after checkout so every reader keeps reading the same paths; evidence files the database does not
    hold are removed first, so nothing stale is left behind."""
    to = Path(to)
    evidence = to / 'shop-admission'
    evidence.mkdir(parents=True, exist_ok=True)
    for old in evidence.glob('*.json'):
        old.unlink()
    (to / 'scout-shops.json').write_text(dumps_directory(directory.export()), encoding='utf-8', newline='\n')
    records = 0
    for entry in directory.shops(statuses=None):
        record = directory.latest_record(entry['shop_id'])
        if record is not None:
            (evidence / f"{entry['shop_id']}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
            records += 1
    approved = directory.approvals()
    (evidence / 'approved.json').write_text(json.dumps(dict(
        purpose="The team's decisions on shop-review exceptions, exported from catalog.shop_admissions (#556).",
        approved=approved), ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    blocked = directory.blocked()
    (evidence / 'blocked.json').write_text(json.dumps(dict(
        purpose='Hosts that may never join the directory, exported from catalog.blocked_hosts (#556).',
        blocked=blocked), ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return dict(shops=len(directory.shops()), records=records, waivers=len(approved), blocked=len(blocked))


def _jsonable(row: dict) -> dict:
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in row.items()}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog='python -m app.scout.shop_store')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('setup')
    p.add_argument('--url-env', default=READ_ENV)
    for name in ('import', 'parity'):
        p = sub.add_parser(name)
        p.add_argument('--registry', type=Path, default=ROOT / 'config' / 'scout-shops.json')
        p.add_argument('--evidence', type=Path, default=ROOT / 'config' / 'shop-admission')
        if name == 'import':
            p.add_argument('--actor')
            p.add_argument('--commit')
    p = sub.add_parser('export')
    p.add_argument('--out', type=Path)
    p = sub.add_parser('materialize')
    p.add_argument('--to', type=Path, required=True)
    sub.add_parser('status')
    p = sub.add_parser('history')
    p.add_argument('shop_id', nargs='?')
    p.add_argument('--limit', type=int, default=20)
    args = ap.parse_args(argv)
    url, directory = None, None
    try:
        if args.cmd == 'setup':
            url = (os.environ.get(args.url_env) or '').strip()
            if not url:
                raise cs.StoreError(f'{args.url_env} is not set')
            directory = ShopDirectory(cs.CatalogStore(url))
            directory.create()
            print('shop directory tables ready')
            return 0
        write = args.cmd == 'import'
        url = os.environ.get(WRITE_ENV if write else READ_ENV)
        directory = ShopDirectory.from_env(write=write)
        if args.cmd == 'import':
            actor = args.actor or workflow_actor()
            if not actor:
                raise DirectoryError('--actor github:<login> is needed outside GitHub Actions')
            commit = args.commit or git_head()
            print(json.dumps(directory.import_repo(args.registry, args.evidence, actor=actor, source_commit=commit)))
            problems = directory.parity(args.registry, args.evidence)
            for line in problems:
                print(f'parity: {line}', file=sys.stderr)
            return 1 if problems else 0
        if args.cmd == 'parity':
            problems = directory.parity(args.registry, args.evidence)
            for line in problems:
                print(line)
            print(f'{len(problems)} difference(s) between the database and the repository files')
            return 1 if problems else 0
        if args.cmd == 'export':
            out = dumps_directory(directory.export())
            if args.out:
                args.out.write_text(out, encoding='utf-8', newline='\n')
            else:
                sys.stdout.write(out)
            return 0
        if args.cmd == 'materialize':
            print(json.dumps(materialize(directory, args.to)))
            return 0
        if args.cmd == 'status':
            counts: dict[str, int] = {}
            for e in directory.shops(statuses=None):
                counts[e['status']] = counts.get(e['status'], 0) + 1
            print(json.dumps(dict(shops=counts, blocked_hosts=len(directory.blocked()))))
            return 0
        if args.cmd == 'history':
            for e in directory.events(args.shop_id, limit=args.limit):
                print(json.dumps(_jsonable(e), ensure_ascii=False))
            return 0
    except cs.EvalLocked as exc:
        print(f'shop_store: {exc}', file=sys.stderr)
        return cs.LOCKED_EXIT
    except Exception as exc:   # never print the connection string
        print(f'shop_store: {cs.redact(f"{type(exc).__name__}: {exc}", url)}', file=sys.stderr)
        return 1
    finally:
        if directory is not None:
            directory.engine.dispose()
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
