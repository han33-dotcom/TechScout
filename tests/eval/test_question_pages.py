"""The readable question list of test 2 (eval/question_pages.py). Offline, from committed records."""
from pathlib import Path
import re
import tempfile
import unittest

from eval import question_pages as qp


class Test2Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            qp.test2(Path(tmp))
            cls.text = (Path(tmp) / 'questions.md').read_text(encoding='utf-8')

    def test_all_forty_questions_have_seven_grades_with_a_reason(self):
        self.assertEqual(self.text.count('<details>'), 40)
        parts = self.text.split('<details>')[1:]
        for part in parts:
            rows = [r for r in part.split('</details>')[0].split('\n')[7:] if r.startswith('| ')]
            with self.subTest(part[:60]):
                self.assertEqual(len(rows), 7)
                self.assertTrue(all(len(r.split(' | ')[2].strip(' |')) > 10 for r in rows))
                self.assertIn('**What a right answer needed:** ', part)

    def test_the_totals_are_the_published_ones(self):
        self.assertIn('| | **Complete answers** | 17 | 15 | 3 | 3 | 2 | 2 | 0 |', self.text)     # the 20 new questions
        self.assertIn('| | **Complete answers** | 19 | 15 | 3 | 2 | 0 | 2 | 0 |', self.text)     # the 20 from test 1

    def test_every_arabic_or_arabizi_question_is_translated(self):
        for q in qp.questions('holdout-10', 'holdout-10b', 'eval-20'):
            foreign = re.search(r'[؀-ۿ]|\b(?:baddi|adesh|jdid|jdad)\b', q['text'])
            self.assertEqual(bool(foreign), bool(q['english']), q['text'])


if __name__ == '__main__':
    unittest.main()
