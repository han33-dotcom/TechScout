"""No test can read the live shop directory: ``tests/__init__.py`` clears the settings before any test loads."""
import os
import subprocess
import sys
import unittest
from unittest import mock

from app.catalogue import store as cs
from app.shops import directory as shops


class OfflineSuite(unittest.TestCase):
    def test_the_suite_has_no_catalogue_login_and_a_missing_one_is_an_error(self):
        self.assertNotIn('TECHSCOUT_CATALOG_URL', os.environ)
        with mock.patch.object(shops, '_materialized', None), self.assertRaises(cs.StoreError):
            shops.load()

    def test_one_test_module_on_its_own_has_no_login_either(self):
        code = "import tests.spending.test_jobs, os; print(os.environ.get('TECHSCOUT_CATALOG_URL'))"
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, TECHSCOUT_CATALOG_URL='postgresql://live'))
        self.assertEqual(done.stdout.strip(), 'None', done.stderr[-300:])


if __name__ == '__main__':
    unittest.main()
