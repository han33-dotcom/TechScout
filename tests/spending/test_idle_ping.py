"""A pooled ledger connection that died while idle is replaced before a booking uses it (#400)."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import create_engine, exc, text

from app.spending.ledger import IDLE_PING_S, Ledger, ping_after_idle
from app.spending.tables import Storage


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def kill_pooled_connection(engine):
    """Close the DBAPI connection sitting idle in the pool, as Neon does when it suspends."""
    with engine.connect() as connection:
        raw = connection.connection.dbapi_connection
    raw.close()


class IdlePingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)  # runs last, after the engines are disposed
        self.url = f"sqlite:///{Path(self.tmp.name) / 'ledger.db'}"

    def engine(self, clock=None):
        engine = create_engine(self.url, future=True)
        self.addCleanup(engine.dispose)
        if clock is not None:
            ping_after_idle(engine, clock=clock)
        return engine

    def test_without_the_ping_a_connection_that_died_idle_fails_the_next_use(self):
        engine = self.engine()
        kill_pooled_connection(engine)
        with self.assertRaises(exc.ProgrammingError):
            with engine.connect() as connection:
                connection.execute(text('SELECT 1'))

    def test_a_connection_that_died_while_idle_is_replaced(self):
        clock = Clock()
        engine = self.engine(clock)
        kill_pooled_connection(engine)
        clock.now += IDLE_PING_S + 1
        with engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT 1')).scalar(), 1)

    def test_a_recently_used_connection_is_not_pinged(self):
        # Busy bookings pay no extra round trip: within IDLE_PING_S the pooled connection is used
        # as is, so a connection killed just now is not noticed until it has been idle long enough.
        clock = Clock()
        engine = self.engine(clock)
        kill_pooled_connection(engine)
        clock.now += IDLE_PING_S - 1
        with self.assertRaises(exc.ProgrammingError):
            with engine.connect() as connection:
                connection.execute(text('SELECT 1'))

    def test_a_healthy_idle_connection_is_kept(self):
        clock = Clock()
        engine = self.engine(clock)
        with engine.connect() as connection:
            first = connection.connection.dbapi_connection
        clock.now += IDLE_PING_S + 1
        with engine.connect() as connection:
            self.assertIs(connection.connection.dbapi_connection, first)

    def test_every_ledger_installs_the_ping_once(self):
        storage = Storage(self.url)
        self.addCleanup(storage.engine.dispose)
        Ledger(storage, 'test-campaign', fixture=True)
        Ledger(storage, 'test-campaign', fixture=True)
        self.assertTrue(storage.engine._ledger_idle_ping)


if __name__ == '__main__':
    unittest.main()
