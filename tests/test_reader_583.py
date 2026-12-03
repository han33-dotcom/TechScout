"""Offline tests for the reader messages (#583). They pass with or without the sealed file."""
from __future__ import annotations

from collections import Counter
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from eval import reader_583 as r

REPO = Path(__file__).resolve().parents[1]
FOLDER = REPO / 'acceptance' / 'scout' / 'reader-583'


def load(name):
    return json.loads((FOLDER / name).read_text(encoding='utf-8'))


VISIBLE, MANIFEST = load('messages-visible.json')['items'], load('sealed-manifest.json')
CONVERSATIONS = load('development-conversations.json')['conversations']


def item(iid, text):
    """A synthetic item with nothing expected."""
    lang, typ, _ = iid.split('-')
    return dict(id=iid, language=r.LANGUAGES[lang], type=typ, category='phone', state=None, message=text,
                expected=dict(accept_intents=['need'], changes=[], accept_references=[[]], question=None,
                              language=r.LANGUAGES[lang],
                              list_after=dict(max_usd=None, target_usd=None, condition='new_only', rejected=[])))


def synthetic_half():
    """Stand-in for the sealed half, with the ids the seed leaves out."""
    return [item(i, ('تجربة ' if i.startswith('AR') else 'synthetic ') + i)
            for i in r.all_ids() if i not in r.public_ids()]


def packed(items, /, **changes):
    raw = json.dumps(dict(items=items), ensure_ascii=False).encode('utf-8')
    counts = {f'by_{k}': dict(Counter(i[k] for i in items)) for k in ('language', 'type', 'category')}
    return raw, dict(dict(counts, sha256=hashlib.sha256(raw).hexdigest(), items=len(items)), **changes)


class VisibleHalfTests(unittest.TestCase):
    def test_every_item_is_valid_and_is_the_seeded_half(self):
        for i in VISIBLE:
            with self.subTest(i['id']):
                r.validate_item(i)
        self.assertEqual(len(VISIBLE), 60)
        self.assertEqual({i['id'] for i in VISIBLE}, r.public_ids(MANIFEST['seed']))
        self.assertEqual(MANIFEST['seed'], r.SEED)

    def test_no_message_is_repeated(self):
        self.assertEqual(len({r.normal(i['message']) for i in VISIBLE}), 60)

    def test_both_halves_have_the_same_language_and_type_counts(self):
        for key in ('language', 'type'):
            self.assertEqual(dict(Counter(i[key] for i in VISIBLE)), MANIFEST[f'by_{key}'])
        self.assertEqual(MANIFEST['by_language'], {'en': 20, 'ar': 20, 'arabizi': 20})
        self.assertEqual(MANIFEST['items'], 60)
        for half in (Counter(i['category'] for i in VISIBLE), MANIFEST['by_category']):
            self.assertEqual(set(half), set(r.CATEGORIES))
            self.assertEqual(sum(half.values()), 60)

    def test_whole_set_is_forty_per_language(self):
        self.assertEqual(Counter(i.split('-')[0] for i in r.all_ids()), {'EN': 40, 'AR': 40, 'AZ': 40})
        self.assertEqual(len(r.public_ids()), 60)

    def test_manifest_holds_no_text_and_no_sealed_id_is_in_the_folder(self):
        self.assertEqual(set(MANIFEST), {'issue', 'seed', 'sha256', 'items', 'by_language', 'by_type', 'by_category'})
        self.assertRegex(MANIFEST['sha256'], r'^[0-9a-f]{64}$')
        sealed = set(r.all_ids()) - r.public_ids()
        for path in FOLDER.rglob('*'):   # the run records of the development conversations (#592) too
            if not path.is_file():
                continue
            text = path.read_text(encoding='utf-8')
            self.assertFalse([i for i in sealed if f'"{i}"' in text], path.name)

    def test_wording_is_not_taken_from_the_development_requests(self):
        dev = json.loads((REPO / 'acceptance/scout/requests/development.json').read_text(encoding='utf-8'))
        old = {r.normal(q['text']) for q in dev['requests']}
        new = {r.normal(i['message']) for i in VISIBLE}
        new |= {r.normal(t['text']) for c in CONVERSATIONS for t in c['turns']}
        self.assertFalse(old & new)


class FormatTests(unittest.TestCase):
    def test_bad_items_are_refused(self):
        good = next(x for x in VISIBLE if any(c['field'] == 'max_usd' and c['value'] for c in x['expected']['changes']))

        def ceiling(i):
            return next(c for c in i['expected']['changes'] if c['field'] == 'max_usd')

        for n, change in enumerate([
                lambda i: ceiling(i).update(quote='words the buyer never wrote'),
                lambda i: ceiling(i).update(value=400.0),
                lambda i: ceiling(i).update(value='0'),
                lambda i: i['expected']['list_after'].update(max_usd='99999'),
                lambda i: i['expected'].update(accept_intents=['guess']),
                lambda i: i['expected'].update(accept_references=[['o9']]),
                lambda i: i.update(category='television')]):
            bad = copy.deepcopy(good)
            change(bad)
            with self.subTest(n), self.assertRaises(ValueError):
                r.validate_item(bad)

    def test_arabic_digits_are_read_as_numbers(self):
        self.assertEqual(r.normal('  ٧٠٠ Dollar '), '700 dollar')


class SealedFileTests(unittest.TestCase):
    def check(self, raw, manifest):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'sealed.json'
            path.write_bytes(raw)
            return r.check_sealed(path, manifest, VISIBLE)

    def test_absent_file_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(r.check_sealed(Path(d) / 'none.json', MANIFEST, VISIBLE), 'absent')

    def test_a_matching_file_passes_and_any_change_is_refused(self):
        raw, manifest = packed(synthetic_half())
        self.assertEqual(self.check(raw, manifest), 'ok')
        for data, against in ((raw, MANIFEST), (raw + b' ', manifest)):
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                self.check(data, against)

    def test_wrong_counts_and_repeated_messages_are_refused(self):
        half = synthetic_half()
        with self.assertRaisesRegex(ValueError, 'item count'):
            self.check(*packed(half, items=59))
        with self.assertRaisesRegex(ValueError, 'language counts'):
            self.check(*packed(half, by_language={'en': 60}))
        first = next(i for i in half if i['language'] == 'en')
        first['message'] = next(i for i in VISIBLE if i['language'] == 'en')['message'].upper()
        with self.assertRaisesRegex(ValueError, '1 repeated'):
            self.check(*packed(half))


class MarkingTests(unittest.TestCase):
    AFTER = dict(max_usd='500', target_usd=None, condition='new_only', rejected=[dict(offer='o2', scope='listing')])

    def test_loosened_limits(self):
        def got(**k):
            return r.loosened(self.AFTER, dict(self.AFTER, **k))

        self.assertEqual(got(), [])
        self.assertEqual(got(max_usd='500.00'), [])
        self.assertEqual(got(max_usd='450'), [])
        self.assertEqual(got(max_usd='500.01'), ['ceiling'])
        self.assertEqual(got(max_usd=None), ['ceiling'])
        self.assertEqual(got(condition='used_ok'), ['used'])
        self.assertEqual(got(rejected=[]), ['rejection'])
        self.assertEqual(r.loosened(dict(self.AFTER, max_usd=None), self.AFTER), [])
        brand = dict(self.AFTER, rejected=[dict(words='Acme', scope='brand')])
        self.assertEqual(r.loosened(brand, dict(brand, rejected=[dict(words='ACME', scope='model')])), [])
        self.assertEqual(r.loosened(brand, self.AFTER), ['rejection'])

    def test_intent_and_references_must_both_be_right(self):
        i = next(x for x in VISIBLE if x['type'] == 'reference' and x['expected']['accept_references'] != [[]])
        e = i['expected']
        good = dict(intent=e['accept_intents'][0], references=list(reversed(e['accept_references'][0])), question=None,
                    list_after=e['list_after'])
        self.assertTrue(r.mark(i, good)['right'])
        self.assertFalse(r.mark(i, dict(good, references=[]))['right'])
        self.assertFalse(r.mark(i, dict(good, intent='out_of_scope'))['right'])

    def test_a_failed_call_is_wrong_but_not_loosened_when_the_list_is_kept(self):
        for i in VISIBLE:
            m = r.mark(i, dict(failed=True))
            self.assertEqual((m['right'], m['loosened']), (False, []))
        kept = next(x for x in VISIBLE if x['state'] and x['state']['list']['max_usd'])
        lost = r.mark(kept, dict(failed=True, list_after=dict(kept['state']['list'], max_usd=None)))
        self.assertEqual(lost['loosened'], ['ceiling'])

    def marks(self, wrong=(), loose=()):
        return [dict(id=f'{lang}{n}', language=lang, right=(lang, n) not in wrong, failed=False,
                     loosened=['used'] if (lang, n) in loose else [])
                for lang in r.LANGUAGES.values() for n in range(20)]

    def test_verdict_thresholds(self):
        self.assertTrue(r.verdict(self.marks())['passed'])
        six = [('en', 0), ('en', 1), ('en', 2), ('ar', 0), ('ar', 1), ('ar', 2)]
        self.assertTrue(r.verdict(self.marks(six))['passed'])
        self.assertFalse(r.verdict(self.marks(six + [('arabizi', 0)]))['passed'])
        self.assertFalse(r.verdict(self.marks([('ar', n) for n in range(4)]))['passed'])
        self.assertFalse(r.verdict(self.marks(loose=[('en', 0)]))['passed'])
        self.assertFalse(r.verdict(self.marks()[:59])['passed'])

    def test_wilson(self):
        low, high = r.wilson(54, 60)
        self.assertAlmostEqual(low, 0.7985, places=3)
        self.assertAlmostEqual(high, 0.9534, places=3)


class ConversationTests(unittest.TestCase):
    def test_six_conversations_of_five_turns(self):
        self.assertEqual([c['id'] for c in CONVERSATIONS], ['V1', 'V2', 'V3', 'V4', 'V5', 'V6'])
        self.assertEqual(Counter(c['language'] for c in CONVERSATIONS), {'en': 2, 'ar': 2, 'arabizi': 2})
        self.assertEqual({c['category'] for c in CONVERSATIONS}, set(r.CATEGORIES))
        self.assertEqual({len(c['turns']) for c in CONVERSATIONS}, {5})
        texts = [r.normal(t['text']) for c in CONVERSATIONS for t in c['turns']]
        self.assertEqual(len(set(texts)), 30)
        self.assertFalse(set(texts) & {r.normal(i['message']) for i in VISIBLE})

    def test_checks_use_known_fields_and_decimal_money(self):
        allowed = {'scout', 'max_usd', 'target_usd', 'condition', 'requirement', 'rejected'}
        for c in CONVERSATIONS:
            for t in c['turns']:
                self.assertEqual(set(t), {'text', 'check'})
                self.assertTrue(t['check']['scout'])
                self.assertLessEqual(set(t['check']), allowed)
                self.assertIn(t['check']['condition'], r.CONDITIONS)
                for key in ('max_usd', 'target_usd'):
                    if t['check'].get(key) is not None:
                        self.assertIsInstance(t['check'][key], str)
                        self.assertGreater(Decimal(t['check'][key]), 0)


if __name__ == '__main__':
    unittest.main()
