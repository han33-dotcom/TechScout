"""The grading guides are the ones the saved grades were made with (results/grading-guides/README.md)."""
import hashlib
import json
from pathlib import Path
import unittest

RESULTS = Path(__file__).resolve().parents[2] / 'results'
USED = {'rubric-v2.md': ('1-choosing-a-design/data/second-grading', '2-first-engine-test/data/grades',
                         '2-first-engine-test/data/extra-checks/second-run/grades', '3-cost-and-speed/data/time-limits/grades'),
        'rubric-comparison.md': ('4-against-chatgpt-and-claude/data/grades', '5-final-evaluation/data/stage-1',
                                 '5-final-evaluation/data/stage-2')}


class GradingGuideTests(unittest.TestCase):
    def test_each_guide_has_the_fingerprint_its_grades_recorded(self):
        for guide, folders in USED.items():
            text = (RESULTS / 'grading-guides' / guide).read_bytes().replace(b'\r\n', b'\n')
            # Grading ran on Windows, where the checkout may end lines with CRLF: either form is the same text.
            prints = {hashlib.sha256(b).hexdigest() for b in (text, text.replace(b'\n', b'\r\n'))}
            for folder in folders:
                with self.subTest(guide=guide, folder=folder):
                    meta = json.loads((RESULTS / folder / 'grades.json').read_text(encoding='utf-8'))['meta']
                    self.assertIn(meta['rubric_sha256'], prints)


if __name__ == '__main__':
    unittest.main()
