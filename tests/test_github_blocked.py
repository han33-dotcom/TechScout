"""The directory's ``github_blocked`` field (#532): shops the nightly run reads on the demo server."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from app.scout import shops as shop_dir


class GithubBlockedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_the_registry_field_needs_nightly_refresh_off(self):
        path = self.tmp / 'shops.json'
        row = dict(shop_id='a', name='A', origin='https://a.example', platform='woocommerce', github_blocked=True)
        path.write_text(json.dumps(dict(shops=[row])))
        with self.assertRaises(ValueError):
            shop_dir.load(path)
        path.write_text(json.dumps(dict(shops=[dict(row, nightly_refresh=False)])))
        self.assertTrue(shop_dir.load(path)[0].github_blocked)

    def test_the_directory_marks_tech_zone(self):
        shop = next(s for s in shop_dir.load() if s.shop_id == 'tech_zone')
        self.assertTrue(shop.github_blocked)
        self.assertFalse(shop.nightly_refresh)


if __name__ == '__main__':
    unittest.main()
