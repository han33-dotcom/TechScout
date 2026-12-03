import tempfile
import unittest
from pathlib import Path

from eval import run_sealed_591 as r


class SealedRunnerTests(unittest.TestCase):
    def test_refuses_paths_in_the_repository(self):
        with self.assertRaises(SystemExit):
            r.outside(r.ROOT / 'x.json')

    def test_refuses_an_absent_or_changed_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 's.json'
            with self.assertRaises(SystemExit):
                r.main(['--sealed', str(p), '--check-only'])
            p.write_text('{"items": []}', encoding='utf-8')
            with self.assertRaises(ValueError):
                r.main(['--sealed', str(p), '--check-only'])


if __name__ == '__main__':
    unittest.main()
