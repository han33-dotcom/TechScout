"""The readable question lists of tests 1 to 4 (eval/question_pages.py). Offline, from committed records."""
from pathlib import Path
import re
import tempfile
import unittest

from eval import question_pages as qp

FOREIGN = re.compile(r'[؀-ۿ]|\b(?:baddi|adesh|addeh|jdid|jdad)\b')
# questions, grades in each question's block, and the published totals of complete answers
EXPECTED = {
    '1': (20, 6, ['| | **Complete answers** | 16 | 11 | 5 | 7 | 7 | 7 |']),
    '2': (40, 7, ['| | **Complete answers** | 17 | 15 | 3 | 3 | 2 | 2 | 0 |',       # the 20 new questions
                  '| | **Complete answers** | 19 | 15 | 3 | 2 | 0 | 2 | 0 |']),     # the 20 from test 1
    '3': (8, 9, ['| | **Complete answers, of 24** | 14 | 16 | 14 |']),
    '4': (35, 4, ['| | **Complete answers** | 5 to 10 | 3 to 9 | 3 to 7 | 4 to 13 |',
                  '| | **Complete answers** | 5 to 7 | 2 to 8 | 2 | 1 to 5 |']),
}


class QuestionPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = {}
        with tempfile.TemporaryDirectory() as tmp:
            for test, (build, _) in qp.TESTS.items():
                build(Path(tmp) / test)
                cls.text[test] = (Path(tmp) / test / 'questions.md').read_text(encoding='utf-8')

    def test_every_question_has_all_its_grades_with_a_reason(self):
        for test, (count, grades, _) in EXPECTED.items():
            parts = self.text[test].split('<details>')[1:]
            self.assertEqual(len(parts), count)
            for part in parts:
                rows = [r for r in part.split('</details>')[0].split('\n')[7:] if r.startswith('| ')]
                with self.subTest(test=test, question=part[:60]):
                    self.assertEqual(len(rows), grades)
                    self.assertTrue(all(len(r.split(' | ')[2].strip(' |')) > 10 for r in rows))
                    self.assertIn('**What a right answer needed:** ', part)

    def test_the_totals_are_the_published_ones(self):
        for test, (_, _, totals) in EXPECTED.items():
            for line in totals:
                self.assertIn(line, self.text[test])

    def test_every_arabic_or_arabizi_question_is_translated(self):
        for q in [*qp.questions('holdout-10', 'holdout-10b', 'eval-20', 'development'), *qp.asked1()]:
            self.assertEqual(bool(FOREIGN.search(q['text'])), bool(q['english']), q['text'])
        items = qp.read(qp.TEST4 / 'data' / 'comparison-610.json')
        foreign = {q['id'] for q in items['singles'] + items['cards'] if q['language'] != 'en'}
        self.assertEqual(set(qp.read(qp.QUESTIONS / 'english.json')['test 4']), foreign)

    def test_test_1_shows_the_questions_as_they_were_asked_then(self):
        now = {q['id']: q['text'] for q in qp.questions('eval-20')}
        self.assertEqual({q['id'] for q in qp.asked1() if q['text'] != now[q['id']]}, {'E12', 'E15', 'E19'})
        self.assertIn('LG UltraGear 24GS60F', self.text['1'])


class SameLayout(unittest.TestCase):
    def test_every_test_folder_has_the_same_pages(self):
        for home in (qp.TEST1, qp.TEST2, qp.TEST3, qp.TEST4, qp.TEST5):
            questions = 'questions' if home == qp.TEST5 else 'questions.md'
            self.assertEqual({p.name for p in home.iterdir()}, {'README.md', 'results.md', questions, 'method.md', 'data'})
            self.assertTrue((home / 'data' / 'README.md').is_file())


if __name__ == '__main__':
    unittest.main()
