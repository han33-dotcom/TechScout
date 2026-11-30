"""Registry repairs stay true to their evidence (#311). Offline: no shop is contacted.

Each repair pull request opened by ``app.scout.repair`` adds a fixture to
``tests/fixtures/registry-repairs/``: a reduced capture of the shop's robots.txt rules and platform
probes read in that repair, and the registry fields the repair set. This module replays every capture
through ``SafeWeb`` and ``shops.detect`` and checks that ``config/scout-shops.json`` still agrees with
it. Changing a repaired entry by hand later means deleting its fixture in the same pull request.

    python -m unittest tests.test_scout_registry_repairs -v
"""
import unittest

from app.scout import shops
from app.scout.repair import ROOT, check_fixture, load_fixtures


class RegistryRepairFixtures(unittest.TestCase):
    def test_every_repair_fixture_matches_the_registry(self):
        registry = shops.load()
        for path, fixture in load_fixtures(ROOT):
            with self.subTest(fixture=path.name):
                self.assertEqual(check_fixture(fixture, registry), [])

    def test_fixtures_hold_no_page_text(self):
        for path, fixture in load_fixtures(ROOT):
            with self.subTest(fixture=path.name):
                for answer in fixture.get('responses') or []:
                    self.assertLessEqual(len(answer.get('body') or ''), 600)


if __name__ == '__main__':
    unittest.main()
