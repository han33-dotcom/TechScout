"""An empty spending ledger for a test, in a temporary SQLite file or, with TEST_DATABASE_URL, in a disposable
Postgres database (CI runs both)."""
from datetime import datetime, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tempfile
import unittest

from sqlalchemy import create_engine

from app.spending.ledger import Ledger
from app.spending.ledger_admin import create_tables
from app.spending.tables import Storage, metadata


def drop_ledger(url) -> None:
    engine = create_engine(url)
    metadata.drop_all(engine)
    engine.dispose()


def empty_ledger(url) -> None:
    """The two tables as ``spending.ledger_admin initialize`` makes them, with no project yet."""
    drop_ledger(url)
    engine = create_engine(url)
    with engine.begin() as db:
        create_tables(db)
    engine.dispose()


def temporary_storage(case) -> None:
    """An empty ledger database for one test: ``case.storage``, cleaned up afterwards."""
    directory = case.enterContext(tempfile.TemporaryDirectory())
    case.url = os.environ.get('TEST_DATABASE_URL') or f"sqlite:///{Path(directory) / 'test.db'}"
    empty_ledger(case.url)
    case.storage = Storage(case.url)
    case.addCleanup(drop_ledger, case.url)
    case.addCleanup(case.storage.engine.dispose)


START = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.url = os.environ.get('TEST_DATABASE_URL') or f'sqlite:///{Path(self.tmp) / "ledger.db"}'
        empty_ledger(self.url)
        self.storage = Storage(self.url)
        self.addCleanup(drop_ledger, self.url)
        self.addCleanup(self.storage.engine.dispose)
        self.now = START
        self.ledger = Ledger(self.storage, 'test-campaign', fixture=True, clock=lambda: self.now)
        self.ledger.provision()

    def scope(self, key):
        return self.ledger.snapshot()['scopes'].get(key)
