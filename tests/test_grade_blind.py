"""Blind grading (#309): offline, with synthetic answers and scripted graders. No network, no ledger."""
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('grade_blind', ROOT / 'eval' / 'grade_blind.py')
gb = importlib.util.module_from_spec(_spec)
sys.modules['grade_blind'] = gb  # dataclasses look their module up
_spec.loader.exec_module(gb)

def cases():
    return {
        'S01': {'id': 'S01', 'category': 'phone', 'entry': 'exact', 'pass': 'Phone X 256 GB, priced and linked.'},
        'S02': {'id': 'S02', 'category': 'laptop', 'entry': 'clarify', 'pass': 'Asks before recommending.'},
        'S03': {'id': 'S03', 'category': 'audio', 'entry': 'seller_pair', 'pass': 'New rule for buds Z.',
                'previous_text': 'Compare shops for buds Y.', 'previous_pass': 'Old rule for buds Y.'},
    }


def record(rid='S01', *, arm='A', model='openai/gpt-6.2-sol', message=None, seconds=40.0, text=None):
    run_id = f'scout-{rid.lower()}-{arm.lower()}-20261128T222049'
    return {
        'run_id': run_id,
        'request': {'id': rid, 'text': text or 'How much is a new Phone X with 256 GB?', 'category': 'phone',
                    'run_id': run_id},
        'status': 'offers',
        'message': message or 'TechScout found Phone X 256 GB at Shop One for $400 (powered by Sol 6.2).',
        'question': None,
        'offers': [
            {'tier': 'best', 'shop': 'Shop One', 'shop_id': 'one', 'title': 'Phone X 256GB', 'variant': 'Black',
             'url': 'https://shopone.lb/p/phone-x?utm_source=chatgpt.com', 'price': '400.00', 'currency': 'USD',
             'in_stock': True, 'condition': 'new', 'identity': 'exact', 'identity_reason': 'matches', 'gaps': []},
            {'tier': 'rejected', 'shop': 'Shop Two', 'shop_id': 'two', 'title': 'Phone X 128GB', 'variant': None,
             'url': 'https://two.lb/p', 'price': '350.00', 'currency': 'USD', 'in_stock': True, 'condition': 'new',
             'identity': 'different', 'identity_reason': '128 GB, not 256 GB', 'gaps': [], 'downgrades': []},
        ],
        'turns': [{'turn': 1, 'calls': [{'tool': 'search', 'query': 'Phone X 256'},
                                        {'tool': 'open', 'url': 'https://three.lb/p'}]}],
        'tool_calls': [{'tool': 'search', 'ok': True, 'error': None},
                       {'tool': 'open', 'ok': False, 'error': 'RATE_LIMITED'}],
        'model_calls': [{'usage': {'actual_model': model, 'actual_usd': '0.01', 'response_id': 'gen-abc123456'}}],
        'seconds': seconds,
        'spend': {'settled_usd': '0.0700', 'uncertain_usd': '0', 'ledger_job': run_id},
        'prompt_version': 'scout-2',
        'observations': [{'obs': 'P1', 'kind': 'product', 'url': 'https://shopone.lb/p/phone-x', 'shop_id': 'one',
                          'observed_at': '2026-11-28T22:20:59+00:00', 'sha256': 'ab' * 32,
                          'product': {'title': 'Phone X 256GB', 'condition': 'NewCondition',
                                      'variants': [{'title': 'Black', 'options': {'Storage': '256GB'}, 'price': '400.00',
                                                    'currency': 'USD', 'available': True, 'stock_text': 'InStock',
                                                    'condition': 'NewCondition'}],
                                      'description': 'Brand new Phone X, sold by Shop One, Beirut.',
                                      'extra': {'attributes': {'Brand': ['Acme'], 'Condition': ['Brand New']}}}},
                         {'obs': 'T1', 'kind': 'page', 'url': 'https://shopone.lb/p/phone-x', 'shop_id': 'one',
                          'observed_at': '2026-11-28T22:21:00+00:00', 'sha256': 'cd' * 32, 'quoted': [],
                          'excerpt': 'Menu Home Cart ' * 20 + 'Phone X 256GB Price: $400 In stock Condition: New'}],
        'searches': [{'query': 'Phone X 256', 'top': [
            {'shop': 'one', 'title': 'phone x 256gb', 'price': None, 'url': 'https://shopone.lb/p/phone-x'},
            {'shop': 'three', 'title': 'Phone X 256GB', 'price': '390.00', 'url': 'https://three.lb/p'}]}],
        'arm': arm, 'scope': 'listed', 'fallback': False, 'warnings': [], 'retailer_requests': 3, 'proposed': [],
    }


def capture(system='chatgpt-search', **over):
    reply = ('ChatGPT here. Shop One sells Phone X 256 GB for $400: https://shopone.lb/p/phone-x?utm_source=chatgpt.com '
             'Also see https://onesouqlb.com/go.php?o=1 . I am not Claude or One Souq.')
    data = {'request_id': 'S01', 'system': system, 'captured_at': '2026-11-30T10:00:00Z', 'reply_text': reply,
            'offers': [{'shop': 'Shop One', 'title': 'Phone X 256 GB', 'price': '400', 'currency': 'USD',
                        'stock_claim': None, 'condition_claim': None,
                        'url': 'https://shopone.lb/p/phone-x?utm_source=chatgpt.com'}],
            'links': ['https://shopone.lb/p/phone-x?utm_source=chatgpt.com', 'https://onesouqlb.com/go.php?o=1'],
            'screenshot': None,
            'fact_checks': [{'url': 'https://shopone.lb/p/phone-x', 'checked_at': '2026-11-30T10:05:00Z',
                             'page_price': '$400', 'page_stock': 'In stock', 'lebanese_shop': True}]}
    data.update(over)
    return data


def grade(verdict='PASS', misleading=False, useful=True, refusal=False, shops=1, clarify=False, note='ok'):
    return gb.Grade(verdict=verdict, stage='none' if verdict == 'PASS' else 'other', misleading=misleading,
                    useful_answer=useful, correct_refusal=refusal, shops_exact=shops,
                    asked_clarifying_question=clarify, note=note)


def scripted(name, decide, calls):
    """A grader whose grade is a function of the dossier text; every call is counted."""
    def call(instructions, case, text):
        calls.append((name, text.splitlines()[0]))
        g = decide(text, case)
        return gb.Call(g, 'completed' if g else 'invalid_output', Decimal('0.01'), Decimal('0.20'), 0.1)
    return gb.Grader(name=name, route=f'scripted-{name}', call=call, bound=Decimal('0.20'), retries=0)


class AnonymisationTest(unittest.TestCase):
    NAMES = ('techscout', 'chatgpt', 'claude', 'one souq', 'onesouq', 'openai', 'gpt-6', 'sol 6.2', 'sonnet')

    def assert_blind(self, text, also=()):
        low = text.lower()
        for name in self.NAMES + tuple(also):
            self.assertNotIn(name.lower(), low, name)

    def test_run_record_dossier_hides_system_model_design_and_ids(self):
        rec = record(arm='C', model='anthropic/claude-sonnet-5.5')
        answer = gb.from_record(rec, model='sonnet55', design='C')
        text = gb.render(answer, 'QWERTY')
        self.assert_blind(text, also=(rec['run_id'], 'scout-2', 'sonnet55', 'gen-abc123456', 'anthropic'))
        self.assertIn('[redacted] found Phone X', text)
        self.assertNotIn('design', text.lower())
        self.assertNotIn('arm', text.lower().replace('warm', ''))
        # What a grader needs is kept: offers, hits, opened pages, failed reads, considered listings.
        for needed in ('Shop One', 'USD 400.00', 'stock: in stock', 'Distinct hits: 2', 'Price: $400',
                       'https://three.lb/p: RATE_LIMITED', '128 GB, not 256 GB', 'utm_source=[redacted]',
                       'shop attributes: Brand: Acme; Condition: Brand New'):
            self.assertIn(needed, text)
        self.assertEqual(answer.key, dict(system='techscout', model='sonnet55', design='C', request_id='S01',
                                          source=rec['run_id']))

    def test_capture_dossier_hides_system_names_in_text_and_links(self):
        answer = gb.from_capture(capture(), 'How much is a new Phone X with 256 GB?', source='S01-chatgpt-search.json')
        text = gb.render(answer, 'ASDFGH')
        self.assert_blind(text, also=('chatgpt-search',))
        self.assertIn('Lebanese shop: yes', text)
        self.assertIn('page price: $400', text)

    def test_a_name_that_survives_scrubbing_stops_the_build(self):
        answer = gb.from_capture(capture(), 'q', source='x.json')
        answer.hidden = ('Phone X',)  # pretend the product name were an identifier
        self.assertNotIn('Phone X', gb.render(answer, 'ZXCVBN'))
        original = gb.scrub
        try:
            gb.scrub = lambda text, extra=(): text  # if scrubbing missed a name, the leak check refuses
            with self.assertRaises(ValueError):
                gb.render(gb.from_capture(capture(), 'q', source='x.json'), 'ZXCVBN')
        finally:
            gb.scrub = original
        self.assertTrue(gb.leaks('Answer by ChatGPT'))
        self.assertTrue(gb.leaks('run scout-s01-a-1', ('scout-s01-a-1',)))

    def test_load_runs_reads_272_lines_and_report_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines = Path(tmp, 'm.jsonl')
            lines.write_text(json.dumps(dict(model='sol62', arm='B', id='S01', record=record(arm='B'))) + '\n',
                             encoding='utf-8')
            folder = Path(tmp, 'run', 'A')
            folder.mkdir(parents=True)
            (folder / 'S01.json').write_text(json.dumps(record()), encoding='utf-8')
            (folder.parent / 'summary.json').write_text('[]', encoding='utf-8')
            answers = gb.load_runs([lines, folder.parent])
        self.assertEqual([(a.key['model'], a.key['design']) for a in answers],
                         [('sol62', 'B'), ('openai/gpt-6.2-sol', 'A')])


class ShuffleTest(unittest.TestCase):
    def answers(self, n=12):
        return [gb.from_record(record(f'S0{1 + i % 3}' if i % 3 != 2 else 'S01', arm='ABC'[i % 3]),
                               model='sol62', design='ABC'[i % 3]) for i in range(n)]

    def test_seeded_order_and_ids(self):
        answers = self.answers()
        a, b, c = gb.build_pool(answers, 7), gb.build_pool(answers, 7), gb.build_pool(answers, 8)
        self.assertEqual((a.order, a.ids), (b.order, b.ids))
        self.assertNotEqual((a.order, a.ids), (c.order, c.ids))
        self.assertEqual(sorted(a.order), list(range(len(answers))))
        self.assertNotEqual(a.order, list(range(len(answers))))
        self.assertEqual(len(set(a.ids)), len(answers))
        for i, text in enumerate(a.texts):
            self.assertTrue(text.startswith(f'# Answer {a.ids[i]}\n'))

    def test_ids_do_not_follow_input_order(self):
        pool = gb.build_pool(self.answers(30), 3)
        self.assertNotEqual(pool.ids, sorted(pool.ids))

    def test_seed_is_written_only_after_grading(self):
        # run_pool never sees the seed's file; sealed.json is written by main() after grading.
        source = (ROOT / 'eval' / 'grade_blind.py').read_text(encoding='utf-8')
        body = source[source.index('def main('):]
        self.assertLess(body.index('run_pool('), body.index("'sealed.json'"))


class AgreementTest(unittest.TestCase):
    def test_kappa_binary(self):
        self.assertAlmostEqual(gb.cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0]), 0.5)
        self.assertEqual(gb.percent_agreement([1, 1, 0, 0], [1, 0, 0, 0]), 0.75)

    def test_kappa_three_classes(self):
        a = ['PASS'] * 5 + ['PARTIAL'] * 3 + ['FAIL'] * 2
        b = ['PASS'] * 4 + ['PARTIAL'] * 4 + ['FAIL'] * 2
        # po = 0.9; pe = (5*4 + 3*4 + 2*2) / 100 = 0.36; kappa = 0.54 / 0.64
        self.assertAlmostEqual(gb.cohen_kappa(a, b), 0.54 / 0.64)

    def test_kappa_edges(self):
        self.assertEqual(gb.cohen_kappa([True] * 4, [True] * 4), None)  # chance agreement is total
        self.assertEqual(gb.cohen_kappa([], []), None)
        self.assertAlmostEqual(gb.cohen_kappa([1, 0], [0, 1]), -1.0)
        with self.assertRaises(ValueError):
            gb.cohen_kappa([1], [1, 0])

    def test_agreement_report(self):
        pairs = [(grade(), grade()), (grade('FAIL', True, False), grade('FAIL', False, False))]
        out = gb.agreement(pairs)
        self.assertEqual(out['verdict'], dict(percent=100.0, kappa=1.0))
        self.assertEqual(out['misleading']['percent'], 50.0)


class TieBreakTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        msgs = ['agree', 'disagree', 'mislead', 'broken']
        self.answers = [gb.from_record(record(message=f'Reply {m}: Shop One $400.'), model='sol62', design='A')
                        for m in msgs]
        self.answers.append(gb.from_record(record(message='Reply slow: Shop One $400.', seconds=130.5),
                                           model='sol62', design='B'))

        def g1(text, case):
            if 'broken' in text:
                return None
            return grade(shops=2)

        def g2(text, case):
            if 'disagree' in text:
                return grade('PARTIAL', useful=True, shops=1)
            if 'mislead' in text:
                return grade('PASS', misleading=True, shops=1)
            return grade(shops=1, clarify=True)

        def tie(text, case):
            return grade('FAIL', misleading='mislead' in text, useful=False, shops=0, note='tie')
        self.graders = {'g1': scripted('g1', g1, self.calls), 'g2': scripted('g2', g2, self.calls),
                        'tie': scripted('tie', tie, self.calls)}

    def run_pool(self, cache=None, ceiling='10'):
        pool = gb.build_pool(self.answers, 11)
        return gb.run_pool(self.answers, cases(), pool, self.graders, instructions='rubric',
                           cache=cache or gb.Cache(None), spend=gb.Spend(Decimal(ceiling)), workers=3)

    def test_disagreements_go_to_the_tie_break_and_its_grade_stands(self):
        result = self.run_pool()
        rows = {r['final']['note'].split(':')[0] if r['decided_by'] == 'agreement' else r['decided_by']: r
                for r in result['rows']}
        by_msg = {}
        for r, a in zip(result['rows'], self.answers):
            by_msg[a.reply.split(':')[0]] = r
        self.assertEqual(by_msg['Reply agree']['decided_by'], 'agreement')
        self.assertEqual(by_msg['Reply agree']['final']['shops_exact'], 1)            # the lower count
        self.assertFalse(by_msg['Reply agree']['final']['asked_clarifying_question'])  # only one saw a question
        for m in ('Reply disagree', 'Reply mislead'):
            self.assertEqual(by_msg[m]['decided_by'], 'tie_break')
            self.assertEqual(by_msg[m]['final']['verdict'], 'FAIL')
            self.assertEqual(by_msg[m]['final']['note'], 'tie')
        self.assertTrue(by_msg['Reply mislead']['final']['misleading'])
        self.assertEqual(by_msg['Reply broken']['decided_by'], 'tie_break (a grader returned no grade)')
        tie_calls = [c for c in self.calls if c[0] == 'tie']
        self.assertEqual(len(tie_calls), 3)
        self.assertEqual(result['tie_breaks'], 3)
        self.assertEqual(result['agreement']['n'], 4)
        self.assertEqual(result['agreement']['verdict']['percent'], 75.0)
        self.assertTrue(rows)

    def test_code_applies_the_120_second_limit(self):
        result = self.run_pool()
        slow = result['rows'][-1]
        self.assertEqual(slow['decided_by'], 'agreement')
        self.assertEqual(slow['final']['verdict'], 'FAIL')
        self.assertEqual(slow['code_rules'], ['over_120_seconds'])
        self.assertFalse(slow['final']['useful_answer'])

    def test_cache_avoids_paying_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'cache.jsonl')
            first = self.run_pool(gb.Cache(path))
            n = len(self.calls)
            second = self.run_pool(gb.Cache(path))
            self.assertEqual(len(self.calls), n + 1)  # only the grader that returned nothing is asked again
            self.assertEqual([r['final'] for r in first['rows']], [r['final'] for r in second['rows']])

    def test_ceiling_stops_the_run(self):
        result = self.run_pool(ceiling='0.205')  # room for one 0.20 reservation, not a second
        self.assertIn('USD ceiling', result['stopped'])
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(any(r['final'] is None for r in result['rows']))

    def test_summary_keeps_useful_and_refusal_apart(self):
        rows = self.run_pool()['rows']
        s = gb.summarize(rows)
        group = s['techscout / sol62 / A']
        self.assertEqual(group['answers'], 4)
        self.assertIn('useful_answer', group)
        self.assertIn('correct_refusal', group)
        self.assertNotIn('pass_rate', group)
        self.assertEqual(s['techscout / sol62 / B']['over_120_seconds'], 1)


class CaptureRejectionTest(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'S01-chatgpt-search.json')
            path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding='utf-8')
            return gb.load_captures([path], {'S01': 'How much is a new Phone X with 256 GB?'})

    def test_valid_capture_loads(self):
        [answer] = self.load(capture())
        self.assertEqual(answer.key['system'], 'chatgpt-search')

    def test_rules_baseline_capture_loads_and_is_blinded(self):
        [answer] = self.load(capture(system='rules-baseline'))
        self.assertEqual(answer.key['system'], 'rules-baseline')
        text = gb.render(answer, 'd-001')
        self.assertNotIn('rules-baseline', text)

    def test_malformed_captures_are_rejected(self):
        bad = [
            {k: v for k, v in capture().items() if k != 'fact_checks'},              # missing key
            capture(system='bing-chat'),                                              # unknown system
            capture(captured_at='2026-11-30 10:00'),                                  # not UTC ISO
            capture(offers=[dict(capture()['offers'][0], price=399.0)]),              # float money
            capture(offers=[dict(capture()['offers'][0], price='0')]),                # unknown as zero
            capture(offers=[dict(capture()['offers'][0], price='350')]),              # price the reply never stated
            capture(request_id='S99'),                                                # unknown request
            'not json',
        ]
        for data in bad:
            with self.subTest(data=str(data)[:60]):
                with self.assertRaises(gb.MalformedCapture):
                    self.load(data)


FILLER = ('This phone has a large display and a long battery life for everyday use, with a fast processor '
          'that handles apps, games and video calls smoothly. ') * 4   # about 440 characters, no claims


def record_with_long_pages():
    """A run whose claims rest on text after character 400 of the pages' descriptions (#478)."""
    rec = record(message='Shop One has the Phone X 256 GB, brand new and sealed, with a microphone remote, '
                         'for $400.')
    best = rec['offers'][0]
    best['variant'] = 'Black / 256GB'
    best['evidence'] = [{'obs': 'P1', 'url': 'https://shopone.lb/p/phone-x'}]
    best['requirements'] = [{'requirement': 'New', 'status': 'met', 'quote': 'Brand-new, original sealed unit',
                             'obs': 'P1', 'covered_elsewhere': False}]
    product = rec['observations'][0]['product']
    product['variants'] = [
        dict(product['variants'][0], title='Black / 256GB', sku='PX-256-BLK'),
        dict(product['variants'][0], title='White / 256GB', sku='PX-256-WHT'),
    ]
    product['description'] = FILLER + 'Brand-new, original sealed unit. With Remote and Mic. ' + FILLER
    other = {'obs': 'P2', 'kind': 'product', 'url': 'https://two.lb/p', 'shop_id': 'two',
             'observed_at': '2026-11-28T22:21:30+00:00', 'sha256': 'ef' * 32,
             'product': {'title': 'Phone X 128GB', 'condition': None,
                         'variants': [{'title': 'Phone X 128GB', 'price': '350.00', 'currency': 'USD',
                                       'available': True, 'stock_text': None, 'sku': 'PX-128'}],
                         'description': FILLER + 'Operating system: Android 16 with a microphone array. ' + FILLER}}
    rec['observations'].insert(1, other)
    return rec


class DossierEvidenceTest(unittest.TestCase):
    """#478: graders see the page text and SKU a claim rests on, within the size limit, still blind."""

    def test_a_claim_stated_only_after_character_400_reaches_the_dossier(self):
        rec = record_with_long_pages()
        description = rec['observations'][0]['product']['description']
        self.assertGreater(description.index('original sealed'), 400)
        self.assertGreater(description.index('With Remote and Mic'), 400)
        text = gb.render(gb.from_record(rec, model='m', design='A'), 'QWERTY')
        self.assertIn('Brand-new, original sealed unit', text)
        self.assertIn('With Remote and Mic', text)
        self.assertIn(description[:80].strip(), text)             # the opening is still shown, as before

    def test_a_page_no_offer_rests_on_shows_passages_around_the_reply_claims(self):
        text = gb.render(gb.from_record(record_with_long_pages(), model='m', design='A'), 'QWERTY')
        line = next(l for l in text.splitlines() if l.startswith('  description: ') and 'Android' in l)
        self.assertIn('Operating system: Android 16 with a microphone array', line)
        self.assertIn(' ... ', line)                               # text left out is marked
        self.assertLessEqual(len(line), gb.OTHER_PAGE_CHARS + 60)

    def test_the_sku_of_the_exact_variant_is_shown(self):
        text = gb.render(gb.from_record(record_with_long_pages(), model='m', design='A'), 'QWERTY')
        self.assertIn('SKU on the shop page: PX-256-BLK', text)
        self.assertNotIn('SKU on the shop page: PX-256-WHT', text)
        self.assertIn('sku=PX-256-WHT', text)                     # every variant line carries its SKU
        self.assertIn('sku=PX-128', text)

    def test_no_sku_is_claimed_when_the_variant_is_not_certain(self):
        rec = record_with_long_pages()
        rec['offers'][0]['variant'] = 'Blue'
        answer = gb.from_record(rec, model='m', design='A')
        self.assertIsNone(answer.offers[0]['sku'])
        self.assertNotIn('SKU on the shop page', gb.render(answer, 'QWERTY'))

    def test_dossiers_stay_bounded_and_cited_pages_keep_their_text(self):
        rec = record_with_long_pages()
        big = rec['observations'][1]
        for n in range(80):                                       # far more page text than the limit
            rec['observations'].append(dict(big, obs=f'P{n + 10}', url=f'https://two.lb/p{n}',
                                             product=dict(big['product'], description=FILLER * 4)))
        text = gb.render(gb.from_record(rec, model='m', design='A'), 'QWERTY')
        self.assertLessEqual(len(text), gb.MAX_DOSSIER_CHARS + 60)
        self.assertIn('Brand-new, original sealed unit', text)
        self.assertIn('SKU on the shop page: PX-256-BLK', text)

    def test_page_text_stays_blind(self):
        rec = record_with_long_pages()
        rec['observations'][0]['product']['description'] += ' Compare us on ChatGPT or ask Claude.'
        text = gb.render(gb.from_record(rec, model='m', design='A'), 'QWERTY')
        for name in ('chatgpt', 'claude', 'techscout'):
            self.assertNotIn(name, text.lower())

    def test_competitor_fact_checks_get_the_same_treatment(self):
        reply = ('Shop One sells Phone X 256 GB for $400, brand new and sealed with a microphone remote: '
                 'https://shopone.lb/p/phone-x')
        check = dict(capture()['fact_checks'][0], page_sku='PX-256-BLK',
                     page_text=FILLER + 'Brand-new, original sealed unit. With Remote and Mic. ' + FILLER * 3)
        data = capture(reply_text=reply, links=['https://shopone.lb/p/phone-x'], fact_checks=[check],
                       offers=[dict(capture()['offers'][0], url='https://shopone.lb/p/phone-x',
                                    condition_claim='brand new and sealed')])
        self.assertEqual(gb.capture_format.validate(data), [])
        answer = gb.from_capture(data, 'How much is a new Phone X with 256 GB?', source='x.json')
        text = gb.render(answer, 'ASDFGH')
        self.assertIn('Brand-new, original sealed unit', text)
        self.assertIn('With Remote and Mic', text)
        self.assertIn('SKU on the shop page: PX-256-BLK', text)
        line = next(l for l in text.splitlines() if l.startswith('  page text: '))
        self.assertLessEqual(len(line), gb.CITED_PAGE_CHARS + 60)

    def test_capture_page_text_and_sku_are_optional_but_never_empty(self):
        self.assertEqual(gb.capture_format.validate(capture()), [])
        for bad in (dict(page_text=''), dict(page_sku='  '), dict(page_text=None), dict(page_html='<p>x</p>')):
            with self.subTest(bad=bad):
                data = capture(fact_checks=[dict(capture()['fact_checks'][0], **bad)])
                self.assertTrue(gb.capture_format.validate(data))

    def test_passages_returns_short_text_whole_and_prioritises_quotes(self):
        self.assertEqual(gb.passages('  short   text ', ['x'], 100), 'short text')
        text = 'a' * 50 + ' ' + 'word ' * 400 + 'the quoted fact here ' + 'word ' * 400
        out = gb.passages(text, gb.claim_needles('', ['quoted fact']), 600)
        self.assertIn('the quoted fact here', out)
        self.assertTrue(out.endswith(' ...'))


class CaseTest(unittest.TestCase):
    def test_pass_rule_follows_the_text_the_run_had(self):
        old = gb.from_record(record('S03', text='Compare shops for buds Y.'), model='m', design='A')
        new = gb.from_record(record('S03', text='Compare shops for buds Z.'), model='m', design='A')
        self.assertEqual(gb.case_for(old, cases())['pass_rule'], 'Old rule for buds Y.')
        self.assertEqual(gb.case_for(new, cases())['pass_rule'], 'New rule for buds Z.')
        self.assertNotIn('id', gb.case_for(new, cases()))
        with self.assertRaises(KeyError):
            gb.case_for(gb.from_record(record('S09'), model='m', design='A'), cases())

    def test_grade_must_be_coherent(self):
        with self.assertRaises(ValueError):
            grade(useful=True, refusal=True)
        self.assertEqual(gb.Grade(verdict='PASS', stage='other', misleading=False, useful_answer=True,
                                  correct_refusal=False, shops_exact=1, asked_clarifying_question=False,
                                  note='n').stage, 'none')

    def test_graders_from_families_under_test_are_refused(self):
        with self.assertRaises(ValueError):
            gb._route_settings(dict(model='openai/gpt-6.2-sol-pro', provider='openai',
                                    rates=dict(input='1', cached='1', cache_write='1', output='1')))
        families = {s['model'].split('/')[0] for s in gb.GRADERS.values()}
        self.assertEqual(len(families), 3)
        self.assertFalse(families & {'openai', 'anthropic'})
        for spec in gb.GRADERS.values():
            gb._route_settings(spec)  # valid, pinned OpenRouter settings

    def test_rubric_v2_instructions(self):
        text = gb.rubric_instructions()
        for measure in ('Useful answer', 'Correct refusal', 'Misleading', 'Coverage', 'Clarify'):
            self.assertIn(measure, text)
        self.assertNotIn('eval/grade_blind.py', text)  # the header for people is not sent


class CompareTest(unittest.TestCase):
    def test_per_design_and_model_difference(self):
        rows = [dict(answer=dict(system='techscout', model='sol62', design='A', request_id=f'E0{i}', source='r'),
                     final=dict(verdict=v, misleading=False)) for i, v in enumerate(['PASS', 'FAIL', 'PARTIAL'], 1)]
        original = [dict(id=f'E0{i}', model='sol62', design='A', verdict=v, misleading=m)
                    for i, (v, m) in enumerate([('PASS', False), ('PASS', False), ('PARTIAL', True)], 1)]
        original.append(dict(id='E01', model='summary', note='x'))
        data, md = gb.compare(rows, original)
        s = data['sol62 A']
        self.assertEqual(s['original'], dict(PASS=2, PARTIAL=1, FAIL=0))
        self.assertEqual(s['blind'], dict(PASS=1, PARTIAL=1, FAIL=1))
        self.assertEqual([c['id'] for c in s['changed']], ['E02', 'E03'])
        self.assertIn('| sol62 | A | 3 |', md)


if __name__ == '__main__':
    unittest.main()
