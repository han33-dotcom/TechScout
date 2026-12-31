"""The readable question pages of the final evaluation (eval/answer_pages.py). Offline, from committed records."""
import json
import re
import unittest

from eval import answer_pages as ap


class AnswerPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels = json.loads((ap.BASE / 'questions' / 'labels.json').read_text(encoding='utf-8'))
        cls.data = ap.load()
        cls.order = sorted(cls.data[0], key=lambda i: (i[0] != 'S', i))
        cls.pages = {i: ap.page(cls.data[0][i], cls.data, cls.labels, cls.order) for i in cls.order}

    def test_every_question_shows_all_six_answers_and_a_reason_for_each_grade(self):
        self.assertEqual(len(self.pages), 30)
        for i, text in self.pages.items():
            rows = [r for r in text.split('\n') if r.startswith('| ') and any(f' {w}' in r for w in ap.WORD.values())]
            with self.subTest(i):
                self.assertEqual((len(rows), text.count('<details>'), text.count('</details>')), (6, 6, 6))
                self.assertTrue(all(len(r.split(' | ')[2].strip(' |')) > 10 for r in rows), rows)

    def test_every_arabic_and_arabizi_line_is_translated(self):
        for (arm, i), (turns, _) in self.data[5].items():
            if self.data[0][i]['language'] != 'en':
                for t in turns:
                    self.assertIn(t['buyer'].strip(), self.labels['english'], f'{arm} {i}')

    def test_one_answer_cannot_take_over_the_page(self):
        for i, text in self.pages.items():
            with self.subTest(i):
                self.assertEqual(len(re.findall(r'(?m)^#{1,6} ', text)), 5)      # the page's own headings
                self.assertNotIn('![', text)
        shown = ap.reply_text('# Big\n![x](https://a.example/p.png) <img src=y> </details>')
        self.assertEqual(shown, '**Big**\n[x](https://a.example/p.png) &lt;img src=y> &lt;/details>')

    def test_the_index_adds_up_to_the_published_totals(self):
        text = ap.index(self.data, self.labels, self.order)
        self.assertIn('| ✅ Complete | 15 | 7 | 5 | 7 | 1 | 3 |', text)
        self.assertIn('| 🟡 Safe, incomplete | 13 | 14 | 12 | 10 | 8 | 2 |', text)
        self.assertIn('| Questions with a wrong claim | 1 | 7 | 13 | 13 | 20 | 1 |', text)


if __name__ == '__main__':
    unittest.main()
