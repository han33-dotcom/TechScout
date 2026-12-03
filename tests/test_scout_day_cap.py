"""The hosted page's spending cap per UTC day as a setting (#609): TECHSCOUT_DAY_USD, with a safe fallback."""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
import unittest.mock

from app.scout import conversation_api as api


class DayLimitTest(unittest.TestCase):
    def limit(self, value=None):
        environ = {} if value is None else {api.DAY_USD_ENV: value}
        return api.day_limit(environ)

    def test_unset_or_blank_keeps_five_dollars(self):
        self.assertEqual(self.limit(), Decimal('5'))
        self.assertEqual(self.limit('  '), Decimal('5'))

    def test_a_valid_amount_is_used_as_decimal(self):
        self.assertEqual(self.limit('10'), Decimal('10'))
        self.assertEqual(self.limit(' 7.50 '), Decimal('7.50'))
        self.assertIsInstance(self.limit('10'), Decimal)

    def test_bad_values_fall_back_to_the_lower_default_and_are_logged(self):
        for bad in ('ten', '0', '-3', '51', 'NaN', 'Infinity', '1e9'):
            with self.subTest(bad=bad), self.assertLogs(api.log, level='ERROR'):
                self.assertEqual(self.limit(bad), Decimal('5'))


class DaySpendLimitTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.clock = lambda: datetime(2026, 12, 5, 10, tzinfo=timezone.utc)

    def test_the_day_uses_the_configured_cap(self):
        day = api.DaySpend(self.root / 'day.json', self.clock, limit=Decimal('10'))
        self.assertEqual(day.left(), Decimal('10'))

    def test_the_setting_is_read_when_no_limit_is_given(self):
        with unittest.mock.patch.dict('os.environ', {api.DAY_USD_ENV: '10'}):
            day = api.DaySpend(self.root / 'day.json', self.clock)
        self.assertEqual(day.left(), Decimal('10'))

    def test_an_unreadable_day_file_still_closes_the_whole_raised_day(self):
        path = self.root / 'broken.json'
        path.write_text('{', encoding='utf-8')
        with self.assertLogs(api.log, level='ERROR'):
            day = api.DaySpend(path, self.clock, limit=Decimal('10'))
        self.assertEqual(day.left(), Decimal('0'))


if __name__ == '__main__':
    unittest.main()
