"""The ordinary suite never reads the catalogue database (AGENTS.md, Tests).

The shop directory's default source is the database (#576), so a developer's ``TECHSCOUT_CATALOG_URL`` would
otherwise let a test that forgets its synthetic directory read the live one. Discovery imports every test
module before it runs any test, so clearing the settings here covers ``python -m unittest discover -s tests``.
"""
import os
import unittest
from unittest import mock

for _name in ('TECHSCOUT_CATALOG_URL', 'TECHSCOUT_SHOPS_WRITER_URL', 'TECHSCOUT_SHOPS_SOURCE',
              'TECHSCOUT_SHOPS_DIR', 'TECHSCOUT_SHOPS_FILE'):
    os.environ.pop(_name, None)

from app.catalogue import store as cs  # noqa: E402
from app.shops import directory as shops  # noqa: E402


class OfflineSuite(unittest.TestCase):
    def test_the_suite_has_no_catalogue_login_and_a_missing_one_is_an_error(self):
        self.assertNotIn('TECHSCOUT_CATALOG_URL', os.environ)
        with mock.patch.object(shops, '_materialized', None), self.assertRaises(cs.StoreError):
            shops.load()


if __name__ == '__main__':
    unittest.main()
