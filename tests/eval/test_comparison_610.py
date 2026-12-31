"""Offline tests of the #610 comparison check. All items here are made up; the sealed file is not needed."""
from collections import Counter
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from eval import comparison_610 as c

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'results' / '4-against-chatgpt-and-claude' / 'data'
CATS = ['phone', 'laptop', 'tablet', 'monitor', 'headphones']
WORDS = {'en': 'made up request {} in Lebanon', 'ar': 'طلب تجريبي {} بلبنان', 'arabizi': 'talab tajribe {} b lebnen'}
REPLY = {'en': 'a reply', 'ar': 'جواب', 'arabizi': 'jaweb'}


def made_up() -> dict:
    singles, cards = [], []
    for lang, names in c.ids('S', c.SINGLES).items():
        for i, name in enumerate(names):
            singles.append(dict(id=name, language=lang, category=CATS[i % 5], kind='needs', expect='answerable',
                                text=WORDS[lang].format(name), must=['a thing'], prefer=[], max_usd='100',
                                condition='new', pass_rule='a rule'))
    for lang, names in c.ids('C', c.CARDS).items():
        for i, name in enumerate(names):
            say = REPLY[lang]
            turns = [[dict(when='always', say=WORDS[lang].format(name))]]
            turns += [[dict(when='options>=2', say=say), dict(when='always', say=say)] for _ in range(4)]
            cards.append(dict(id=name, language=lang, category=CATS[i % 5], expect='answerable', goal='a goal',
                              facts={'budget': say}, limits=['max 100'], changes=[], turns=turns,
                              final_must=['a thing'], final_max_usd=None, final_condition='new', pass_rule='a rule'))
    for rows in (singles, cards):
        rows[5]['expect'] = 'nothing'
        rows[6].update(expect='out_of_scope', category='other')
    return copy.deepcopy(dict(format=1, issue=610, singles=singles, cards=cards))


class SealedFile(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(c.validate(made_up()), [])

    def broken(self, change, expected):
        doc = made_up()
        change(doc)
        errors = c.validate(doc)
        self.assertTrue(any(expected in e for e in errors), errors)
        return errors

    def test_problems_are_found(self):
        for change, expected in (
            (lambda d: d['singles'].pop(), 'singles: ids'),
            (lambda d: d['cards'].reverse(), 'cards: ids'),
            (lambda d: d['singles'][0].update(max_usd=100.0), 'S01: max_usd'),
            (lambda d: d['singles'][0].update(max_usd='0'), 'S01: max_usd'),
            (lambda d: d['singles'][0].update(max_usd='NaN'), 'S01: max_usd'),
            (lambda d: d['singles'][0].update(text='no place named'), 'S01: text'),
            (lambda d: d['singles'][12].update(text='English in Lebanon'), 'S13: text'),
            (lambda d: d['singles'][0].update(category='other'), 'S01: category'),
            (lambda d: d['singles'][0].update(must=[]), 'S01: must'),
            (lambda d: d['singles'][0].update(note='x'), 'S01: keys'),
            (lambda d: d['singles'][1].update(text=d['singles'][0]['text']), 'duplicate'),
            (lambda d: d['singles'][5].update(expect='answerable'), 'singles: no "nothing'),
            (lambda d: d['cards'][0]['turns'].pop(), 'C01: turns'),
            (lambda d: d['cards'][0]['turns'][1].pop(), 'C01: turn 2'),
            (lambda d: d['cards'][0]['turns'][1].reverse(), 'C01: turn 2'),
            (lambda d: d['cards'][0]['turns'][1][0].update(when='likes it'), 'C01: turn 2'),
            (lambda d: d['cards'][0].update(facts={}), 'C01: facts'),
            (lambda d: d['cards'][0].update(final_must=[]), 'C01: final_must'),
            (lambda d: d['cards'][0].update(final_max_usd=1), 'C01: final limits'),
            (lambda d: d.update(extra=1), 'file: keys'),
        ):
            with self.subTest(expected=expected):
                self.broken(change, expected)

    def test_errors_hold_no_item_text(self):
        def change(d):
            d['singles'][0].update(text='SECRETWORD', max_usd=5)
            d['cards'][0]['turns'][0][0]['say'] = 'SECRETWORD'
        self.assertNotIn('SECRETWORD', ' '.join(self.broken(change, 'S01')))

    def test_command_prints_no_item_text(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'x.json'
            raw = json.dumps(made_up(), ensure_ascii=False).encode()
            path.write_bytes(raw)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(c.main([str(path), '--write', str(Path(d) / 'm.json')]), 0)
                self.assertEqual(c.main([str(path), '--manifest', str(Path(d) / 'm.json')]), 0)
                path.write_bytes(raw + b'\n')
                self.assertEqual(c.main([str(path), '--manifest', str(Path(d) / 'm.json')]), 1)
                path.write_bytes(b'{broken')
                self.assertEqual(c.main([str(path)]), 1)
            self.assertNotIn('made up request', out.getvalue())


class Plan(unittest.TestCase):
    def test_counts(self):
        go, no_go = c.plan(), c.plan(False)
        self.assertEqual((len(go), len(set(go)), len(no_go)), (260, 260, 176))
        first = Counter(arm for arm, _, run in go if run == 1)
        self.assertEqual(first, {**dict.fromkeys(c.MAIN, 35), **dict.fromkeys(c.DEFAULTS, 20)})
        self.assertEqual(Counter(arm for arm, _, run in go if run > 1),
                         {'scout': 48, 'chatgpt_strongest': 16, 'claude_strongest': 16})
        self.assertFalse([x for x in no_go if x[1].startswith('C')])

    def test_repeat_draw_is_fixed_and_balanced(self):
        self.assertEqual(c.repeat_ids(), c.repeat_ids())
        for name, prefix, sizes in (('singles', 'S', c.SINGLES), ('cards', 'C', c.CARDS)):
            drawn = c.repeat_ids()[name]
            by_lang = {lang: len(set(v) & set(drawn)) for lang, v in c.ids(prefix, sizes).items()}
            self.assertEqual(by_lang, c.REPEATS)

    def test_scripted_turn(self):
        cases = [dict(when='options>=2', say='two'), dict(when='options>=1', say='one'),
                 dict(when='always', say='none')]
        self.assertEqual([c.choose(cases, n) for n in range(4)], ['none', 'one', 'two', 'two'])


class Committed(unittest.TestCase):
    def test_protocol_states_the_counts(self):
        text = (FOLDER / 'notes' / 'PROTOCOL.md').read_text('utf-8')
        for part in ('260', '**176**', 'Wilson', 'McNemar', '$35', 'Recall@k is not used', 'seed 610'):
            self.assertIn(part, text)

    def test_manifest_agrees_with_the_code(self):
        path = FOLDER / 'manifest.json'
        if not path.exists():
            self.skipTest('not sealed yet')
        m = json.loads(path.read_text('utf-8'))
        self.assertRegex(m['sha256'], r'^[0-9a-f]{64}$')
        self.assertEqual(m['repeats'], c.repeat_ids())
        self.assertEqual(m['graded_items'], dict(go=260, no_go=176))
        self.assertEqual((m['singles']['language'], m['cards']['language']), (c.SINGLES, c.CARDS))
        sealed = FOLDER / 'comparison-610.json'          # added only after the runs
        if sealed.exists():
            self.assertEqual(c.manifest(sealed.read_bytes()), m)


if __name__ == '__main__':
    unittest.main()
