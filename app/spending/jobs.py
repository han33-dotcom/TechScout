"""The page's one connection pool to the shared spending ledger (``app.spending.ledger``), and how it opens a paid job."""
from __future__ import annotations

import os
import threading

LEDGER_LOCK_TIMEOUT_S = 30   # how long one ledger statement waits for another client's lock before it fails
_LEDGERS: dict = {}
_LEDGERS_LOCK = threading.Lock()


def shared_ledger():
    """This process's one ledger for buyer searches and reader calls: one connection pool, made on first use.

    ``Ledger.configured()`` builds a new pool on every call, and a dropped pool keeps its connections open until
    Python's cycle collector happens to run. A page that opened one per search and one per buyer message so held more
    and more connections; the hosted page's ledger login allows 10, and on 3 Dec 2026 two turns in a row failed at once
    after a burst of searches, before any model call (#665). Each new connection also gets a lock timeout: the same day
    a whole-ledger read from a laptop held the ledger's lock for five minutes and a search waited that long in silence;
    now such a wait ends as a failed turn the buyer can retry."""
    from app.spending.ledger import Ledger
    key = (os.environ.get('TECHSCOUT_ACCOUNTING_URL', '').strip(),
           os.environ.get('TECHSCOUT_ACCOUNTING_PROJECT', '').strip())
    if not all(key):
        return Ledger.configured()   # no ledger settings: it refuses, as before, and nothing is kept
    with _LEDGERS_LOCK:
        ledger = _LEDGERS.get(key)
        if ledger is None:
            ledger = Ledger.configured()
            _lock_timeout(ledger.storage.engine)
            for old in _LEDGERS.values():   # the settings changed (tests): the old pool is closed, not left to linger
                old.storage.engine.dispose()
            _LEDGERS.clear()
            _LEDGERS[key] = ledger
        return ledger


def set_lock_timeout(dbapi_connection, record=None) -> None:
    """Run on each new ledger connection. Committed, because a setting made in a transaction that is rolled back is
    undone with it."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(f"SET lock_timeout = '{LEDGER_LOCK_TIMEOUT_S}s'")
    finally:
        cursor.close()
    dbapi_connection.commit()


def _lock_timeout(engine) -> None:
    if engine.dialect.name != 'postgresql':
        return
    from sqlalchemy import event
    if not event.contains(engine, 'connect', set_lock_timeout):
        event.listen(engine, 'connect', set_lock_timeout)


LOCK_NOT_AVAILABLE = '55P03'   # PostgreSQL's code for a statement that gave up waiting for a lock


def open_buyer_job(ledger, run_id: str):
    """Open the buyer job ``run_id``. A dead or refused connection is tried once more: opening a job changes nothing
    when it fails and is safe to repeat, and the pool replaces a connection that broke. A lock timeout is not tried
    again (the wait was already the timeout's length), and the pool is never thrown away: connections another lane
    holds would stay open until Python collected them."""
    from sqlalchemy.exc import DBAPIError
    try:
        return ledger.open_job(run_id, 'buyer')
    except DBAPIError as exc:
        if getattr(getattr(exc, 'orig', None), 'sqlstate', None) == LOCK_NOT_AVAILABLE:
            raise
        return ledger.open_job(run_id, 'buyer')
