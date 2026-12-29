"""The page's connection to the spending ledger (app/scout/spending.py) and money read from text (app/scout/money.py).

Offline: a fake ledger, no database.
"""
from decimal import Decimal
import unittest
from unittest import mock

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError

from app.scout import spending
from app.scout.money import currency_amounts, dec


def open_job(run_id):
    return spending.open_buyer_job(spending.shared_ledger(), run_id)


class FakeEngine:
    def __init__(self, dialect='sqlite'):
        self.dialect = mock.Mock()
        self.dialect.name = dialect
        self.disposed = 0

    def dispose(self):
        self.disposed += 1


class FakeLedger:
    def __init__(self, failures=0):
        self.storage = mock.Mock(engine=FakeEngine())
        self.failures, self.opened = failures, []

    def open_job(self, job_id, kind):
        if self.failures:
            self.failures -= 1
            cause = Exception('too many connections for role "ledger_demo"')
            cause.sqlstate = getattr(self, 'sqlstate', '53300')
            raise OperationalError('SELECT 1', {}, cause)
        self.opened.append((job_id, kind))
        return mock.Mock(run_id=job_id)


class SharedLedgerTests(unittest.TestCase):
    """One ledger (one connection pool) per process: a new one per search and per message left its connections open
    until Python's cycle collector ran, and the hosted page's ledger login allows 10."""

    def setUp(self):
        spending._LEDGERS.clear()
        self.addCleanup(spending._LEDGERS.clear)
        self.env = mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_URL': 'postgresql+psycopg://x/y',
                                                  'TECHSCOUT_ACCOUNTING_PROJECT': 'techscout'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_every_job_uses_the_same_ledger(self):
        made = []
        with mock.patch('app.accounting.Ledger.configured', side_effect=lambda: made.append(FakeLedger()) or made[-1]):
            for run_id in ('reader-c1-1', 'scout-conv-1', 'reader-c1-2', 'scout-conv-2'):
                job = open_job(run_id)
                self.assertEqual(job.run_id, run_id)
        self.assertEqual(len(made), 1)
        self.assertEqual([j for j, _ in made[0].opened], ['reader-c1-1', 'scout-conv-1', 'reader-c1-2', 'scout-conv-2'])
        self.assertEqual({k for _, k in made[0].opened}, {'buyer'})

    def test_other_settings_get_their_own_ledger_and_the_old_pool_is_closed(self):
        made = []
        with mock.patch('app.accounting.Ledger.configured', side_effect=lambda: made.append(FakeLedger()) or made[-1]):
            first = spending.shared_ledger()
            self.assertIs(spending.shared_ledger(), first)
            with mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_PROJECT': 'another'}):
                second = spending.shared_ledger()
        self.assertIsNot(second, first)
        self.assertEqual((first.storage.engine.disposed, second.storage.engine.disposed), (1, 0))

    def test_a_refused_connection_is_tried_once_more(self):
        ledger = FakeLedger(failures=1)
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            job = open_job('scout-conv-9')
        self.assertEqual((job.run_id, ledger.opened), ('scout-conv-9', [('scout-conv-9', 'buyer')]))
        # The pool is kept: a connection another lane holds would be left open with a pool that was thrown away.
        self.assertEqual(ledger.storage.engine.disposed, 0)

    def test_a_lock_timeout_is_not_waited_for_twice(self):
        ledger = FakeLedger(failures=1)
        ledger.sqlstate = spending.LOCK_NOT_AVAILABLE
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            with self.assertRaises(OperationalError):
                open_job('scout-conv-9')
        self.assertEqual((ledger.failures, ledger.opened), (0, []))   # one try, no second one

    def test_without_ledger_settings_nothing_is_kept(self):
        with mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_URL': '', 'TECHSCOUT_ACCOUNTING_PROJECT': ''}):
            with mock.patch('app.accounting.Ledger.configured', side_effect=[FakeLedger(), FakeLedger()]) as made:
                self.assertIsNot(spending.shared_ledger(), spending.shared_ledger())
        self.assertEqual((made.call_count, spending._LEDGERS), (2, {}))

    def test_a_second_refusal_is_the_callers(self):
        ledger = FakeLedger(failures=2)
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            with self.assertRaises(OperationalError):
                open_job('scout-conv-9')
        self.assertEqual(ledger.opened, [])

    def test_each_new_postgres_connection_gets_a_lock_timeout(self):
        engine = create_engine('postgresql+psycopg://user@localhost:1/none')   # never connected
        spending._lock_timeout(engine)
        spending._lock_timeout(engine)   # registered once
        self.assertTrue(event.contains(engine, 'connect', spending.set_lock_timeout))
        lite = create_engine('sqlite://')
        spending._lock_timeout(lite)
        self.assertFalse(event.contains(lite, 'connect', spending.set_lock_timeout))
        connection = mock.Mock()
        spending.set_lock_timeout(connection)
        connection.cursor.return_value.execute.assert_called_once_with("SET lock_timeout = '30s'")
        connection.commit.assert_called_once()   # a setting made in a rolled-back transaction is undone


class MoneyTests(unittest.TestCase):
    def test_only_a_believable_amount_is_a_number(self):
        self.assertEqual((dec('NaN'), dec('sNaN'), dec('Infinity'), dec('-3')), (None, None, None, None))
        self.assertEqual((dec('12.5'), dec('$1,299')), (Decimal('12.50'), Decimal('1299.00')))

    def test_an_amount_counts_only_beside_its_currency(self):
        def read(text):
            return [(a, cur) for a, cur, _, _ in currency_amounts(text)]
        self.assertEqual(read('was $1,299.00, now 1199 USD'), [(Decimal('1299.00'), 'USD'), (Decimal('1199.00'), 'USD')])
        self.assertEqual(read('LBP 3,150,000 or 90000000 ليرة'), [(Decimal('3150000.00'), 'LBP'), (Decimal('90000000.00'), 'LBP')])
        self.assertEqual(read('iPhone 15 Pro 256GB, call 03 123456'), [])


if __name__ == '__main__':
    unittest.main()
