"""Competitor captures for #307 in the A1 format (#309): validator, reply helper and the
Lebanese-shop evidence rule. Synthetic replies and pages only (gamma.example, made-up "Scout" models); offline.
"""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('competitor_capture', ROOT / 'eval' / 'competitors' / 'capture.py')
cap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cap)

REPLY = ('The cheapest new Scout X 128GB I found is at Gamma Store for $1,299.00 (in stock): '
         'https://gamma.example/p/scout-x-128. Delta Mobile lists it at $1,349 '
         '([link](https://delta.example/scout-x)).')
NOW = '2026-11-29T10:00:00Z'


def offer(**changes):
    base = {'shop': 'Gamma Store', 'title': 'Scout X 128GB', 'price': '1299.00', 'currency': 'USD',
            'stock_claim': 'in stock', 'condition_claim': 'new', 'url': 'https://gamma.example/p/scout-x-128'}
    return {**base, **changes}


def capture(**changes):
    base = cap.new_capture('D99', 'chatgpt-search', REPLY, captured_at=NOW)
    base['offers'] = [offer()]
    return {**base, **changes}


class FormatTests(unittest.TestCase):
    def test_new_capture_is_valid_and_has_exact_keys(self):
        c = cap.new_capture('D99', 'claude-web-search', REPLY, captured_at=NOW, screenshot='shots/D99.png')
        self.assertEqual(list(c), list(cap.CAPTURE_KEYS))
        self.assertEqual(cap.validate(c), [])
        self.assertEqual(c['offers'], [])
        self.assertEqual(c['links'], ['https://gamma.example/p/scout-x-128', 'https://delta.example/scout-x'])

    def test_filled_capture_with_fact_check_is_valid(self):
        c = capture(fact_checks=[cap.fact_check('https://gamma.example/p/scout-x-128', page_price='$1,299',
                                                page_stock='In stock', lebanese_shop=True, checked_at=NOW)])
        self.assertEqual(cap.validate(c), [])
        self.assertEqual(cap.ungrounded(c), [])

    def test_captured_at_must_be_utc(self):
        self.assertIn('captured_at', ' '.join(cap.validate(capture(captured_at='2026-11-29T12:00:00+02:00'))))
        self.assertIn('captured_at', ' '.join(cap.validate(capture(captured_at='2026-11-29T10:00:00'))))
        self.assertEqual(cap.validate(capture(captured_at='2026-11-29T10:00:00+00:00')), [])

    def test_unknown_and_missing_keys_rejected(self):
        extra = capture(model='gpt')
        self.assertIn("capture: unknown key 'model'", cap.validate(extra))
        missing = capture()
        del missing['links']
        self.assertIn("capture: missing 'links'", cap.validate(missing))
        self.assertTrue(any('unknown key' in e for e in cap.validate(capture(offers=[{**offer(), 'total': '1'}]))))

    def test_system_must_be_a_known_arm(self):
        self.assertTrue(cap.validate(capture(system='techscout')))

    def test_price_is_a_plain_string_never_zero_or_float(self):
        for bad in (1299.0, '0', '$1,299', '1,299', 'free'):
            with self.subTest(price=bad):
                self.assertTrue(cap.validate(capture(offers=[offer(price=bad)])))
        self.assertEqual(cap.validate(capture(offers=[offer(price=None, currency=None)])), [])

    def test_price_needs_its_currency(self):
        self.assertTrue(cap.validate(capture(offers=[offer(currency=None)])))
        self.assertTrue(cap.validate(capture(offers=[offer(currency='EUR')])))

    def test_no_answer_capture(self):
        c = cap.new_capture('D99', 'onesouq-ask-ai', cap.no_answer('sign-in required', 'Ask AI asks to log in'),
                            captured_at=NOW)
        self.assertEqual(cap.validate(c), [])
        self.assertEqual(c['links'], [])
        c['offers'] = [offer()]
        self.assertIn('offers: a no-answer capture has no offers', cap.validate(c))
        with self.assertRaises(ValueError):
            cap.no_answer('solved captcha')

    def test_empty_reply_rejected(self):
        self.assertTrue(cap.validate(capture(reply_text='  ')))

    def test_fact_check_fields(self):
        bad = cap.fact_check('gamma.example/x', page_price='', page_stock=None, lebanese_shop='yes',
                             checked_at='yesterday')
        errors = ' '.join(cap.validate(capture(fact_checks=[bad])))
        for field in ('.url', '.checked_at', '.page_price', '.lebanese_shop'):
            self.assertIn(field, errors)

    def test_screenshot_relative_path_only(self):
        for absolute in ('C:/Users/someone/shot.png', 'C:\\shots\\a.png', '/home/someone/shot.png', '\\shot.png'):
            with self.subTest(screenshot=absolute):
                self.assertTrue(cap.validate(capture(screenshot=absolute)))
        self.assertEqual(cap.validate(capture(screenshot='screenshots/E01-chatgpt.jpg')), [])
        self.assertEqual(cap.validate(capture(screenshot=None)), [])


class ReplyHelperTests(unittest.TestCase):
    def test_follow_up_keeps_both_turns_marked(self):
        text = cap.reply_with_follow_up('Which budget do you have?', 'Gamma Store, $1,299.')
        self.assertEqual(text, 'Which budget do you have?\n\n' + cap.FOLLOW_UP_MARK + '\n\nGamma Store, $1,299.')
        self.assertIn(cap.FOLLOW_UP, text)
        self.assertEqual(cap.reply_with_follow_up('Only turn', None), 'Only turn')

    def test_parse_price(self):
        self.assertEqual(cap.parse_price('$1,299.00'), ('1299.00', 'USD'))
        self.assertEqual(cap.parse_price('USD 799'), ('799', 'USD'))
        self.assertEqual(cap.parse_price('89,500,000 LBP'), ('89500000', 'LBP'))
        self.assertEqual(cap.parse_price('89 500 000 ل.ل'), ('89500000', 'LBP'))
        self.assertEqual(cap.parse_price('1299'), (None, None))  # no stated currency, no price
        self.assertEqual(cap.parse_price('$0'), (None, None))
        self.assertEqual(cap.parse_price('Price on request'), (None, None))

    def test_extract_links_trims_punctuation_and_dedupes(self):
        text = 'See https://gamma.example/a. Also (https://gamma.example/a) and <https://delta.example/b>!'
        self.assertEqual(cap.extract_links(text), ['https://gamma.example/a', 'https://delta.example/b'])


class GroundingTests(unittest.TestCase):
    def test_invented_shop_price_and_url_are_flagged(self):
        c = capture(offers=[offer(shop='Epsilon Tech', price='1199', url='https://epsilon.example/p')])
        problems = ' '.join(cap.ungrounded(c))
        self.assertIn("'Epsilon Tech' is not in the reply", problems)
        self.assertIn("'1199' is not in the reply", problems)
        self.assertIn("'https://epsilon.example/p' is not in the reply", problems)

    def test_amount_formats_match(self):
        self.assertEqual(cap.ungrounded(capture(offers=[offer(price='1299')])), [])
        self.assertEqual(cap.ungrounded(capture(offers=[offer(shop='Delta Mobile', price='1349',
                                                              url='https://delta.example/scout-x')])), [])

    def test_shop_named_by_its_host(self):
        c = capture(offers=[offer(shop='gamma.example')])
        self.assertEqual(cap.ungrounded(c), [])


class LebaneseEvidenceTests(unittest.TestCase):
    PAGE = ('Scout X 128GB - $1,299.00 - In stock. Free delivery all over Lebanon. '
            'Visit us in Hamra, Beirut. Call +961 1 234 567.')

    def test_full_evidence_is_lebanese(self):
        e = cap.lebanese_evidence('https://gamma.example/p', self.PAGE)
        self.assertTrue(e['phone_961'])
        self.assertTrue(e['serves_lebanon'])
        self.assertTrue(cap.lebanese_verdict(e))

    def test_lb_domain_counts_as_merchant_evidence(self):
        e = cap.lebanese_evidence('https://shop.gamma.com.lb/p', 'Price $10. Delivery to Beirut in 2 days.')
        self.assertTrue(e['lb_domain'])
        self.assertTrue(cap.lebanese_verdict(e))

    def test_no_merchant_evidence_is_not_lebanese(self):
        e = cap.lebanese_evidence('https://gamma.example/p', 'Scout X $1,299. Ships worldwide from Dubai.')
        self.assertFalse(cap.lebanese_verdict(e))

    def test_partial_evidence_is_unclear(self):
        e = cap.lebanese_evidence('https://gamma.example/p', 'Scout X for 1,299 AED. Call +961 3 123 456.')
        self.assertIsNone(cap.lebanese_verdict(e))


class OperatorNoteTests(unittest.TestCase):
    def test_runner_notes_are_rejected(self):
        for note in ('[Searched the web, read 4 pages]', '[Query 2 (broadened): https://gamma.example/s?q=x]'):
            with self.subTest(note=note):
                errors = cap.validate(capture(reply_text=note + '\n\n' + REPLY))
                self.assertTrue(any('operator note' in e for e in errors), errors)

    def test_markers_and_markdown_links_are_allowed(self):
        text = cap.reply_with_follow_up('Which budget?', '[Gamma Store](https://gamma.example/p) has it.\n' + REPLY)
        self.assertEqual(cap.validate(capture(reply_text=text)), [])
        blocked = cap.new_capture('D99', 'chatgpt-search', cap.no_answer('captcha', 'challenge page'),
                                  captured_at=NOW)
        self.assertEqual(cap.validate(blocked), [])


class SheetTests(unittest.TestCase):
    REQUESTS = [{'id': 'S01', 'category': 'phone', 'text': 'Cheapest new Scout X 128GB?'},
                {'id': 'S02', 'category': 'audio', 'text': 'بدي سماعات جديدة'},
                {'id': 'S03', 'category': 'tablet', 'text': 'Can you recommend a tablet?'}]
    TERMS = {'S01': {'q': 'scout x 128gb', 'sort': 'price_asc'}, 'S02': {'q': 'headphones', 'max': 50},
             'S03': {'q': 'tablet'}}

    def test_arm_order_rotates(self):
        self.assertEqual(cap.arm_order(0), list(cap.SYSTEMS))
        self.assertEqual(cap.arm_order(1)[0], cap.SYSTEMS[1])
        self.assertEqual(cap.arm_order(4), list(cap.SYSTEMS))
        firsts = {cap.arm_order(i)[0] for i in range(4)}
        self.assertEqual(firsts, set(cap.SYSTEMS))

    def test_urls(self):
        self.assertEqual(cap.onesouq_search_url({'q': 'scout x', 'max': 300, 'sort': 'price_asc'}),
                         'https://onesouqlb.com/search.php?q=scout+x&max=300&stock=1&sort=price_asc')
        self.assertEqual(cap.onesouq_ai_url('Under $800?'),
                         'https://onesouqlb.com/search.php?q=Under+%24800%3F&ai=1')

    def test_sheet_keeps_text_and_marks_clarify(self):
        sheet = cap.build_sheet(self.REQUESTS, self.TERMS, {'S03'})
        self.assertIn('Cheapest new Scout X 128GB?', sheet)
        self.assertIn('بدي سماعات جديدة', sheet)
        s03 = sheet.split('## 3. S03')[1]
        self.assertIn('clarify: record the reply and stop', s03)
        self.assertNotIn(cap.FOLLOW_UP, s03)
        self.assertIn(cap.FOLLOW_UP, sheet.split('## 1. S01')[1].split('## 2.')[0])

    def test_sheet_refuses_gaps(self):
        with self.assertRaises(ValueError):
            cap.build_sheet(self.REQUESTS, {'S01': {'q': 'x'}}, set())
        with self.assertRaises(ValueError):
            cap.build_sheet(self.REQUESTS, self.TERMS, {'S09'})

    def test_terms_cover_the_289_requests(self):
        """Request files only; no expectations file is read."""
        req_dir = ROOT / 'acceptance' / 'scout' / 'requests'
        requests = cap.load_request_files([req_dir / f for f in ('eval-20.json', 'holdout-10.json', 'holdout-10b.json')])
        terms = json.loads((ROOT / 'eval' / 'competitors' / 'onesouq-terms-289.json').read_text(encoding='utf-8'))['terms']
        self.assertEqual(len(requests), 40)
        self.assertEqual(sorted(terms), sorted(r['id'] for r in requests))
        for rid, t in terms.items():
            self.assertTrue(t['q'].strip(), rid)
            self.assertLessEqual(set(t), {'q', 'max', 'sort'}, rid)
        sheet = cap.build_sheet(requests, terms, {'E11', 'H10', 'H16'})
        self.assertEqual(sheet.count('\n## '), 40)

    def test_dry_run_captures_load_in_the_blind_grader(self):
        import glob
        import sys
        sys.path.insert(0, str(ROOT))
        from eval import grade_blind
        reqs = grade_blind.load_requests([ROOT / 'acceptance' / 'scout' / 'requests' / 'development.json'])
        answers = grade_blind.load_captures(sorted(glob.glob(str(ROOT / 'eval' / 'competitors' / 'dry-run' / '*.json'))),
                                            reqs)
        self.assertEqual(len(answers), 8)
        for a in answers:
            grade_blind.render(a, 'T1')  # raises if a system name would remain


class CommandTests(unittest.TestCase):
    def run_main(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cap.main(list(argv))
        return code, out.getvalue()

    def test_new_then_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            reply, first, path = Path(tmp, 'r2.txt'), Path(tmp, 'r1.txt'), Path(tmp, 'c.json')
            first.write_text('Do you want new or used?', encoding='utf-8')
            reply.write_text(REPLY, encoding='utf-8')
            code, _ = self.run_main('new', '--request-id', 'D99', '--system', 'chatgpt-search',
                                    '--reply-file', str(first), '--follow-up-file', str(reply), '--out', str(path))
            self.assertEqual(code, 0)
            data = json.loads(path.read_text(encoding='utf-8'))
            self.assertIn(cap.FOLLOW_UP_MARK, data['reply_text'])
            self.assertEqual(self.run_main('validate', str(path))[0], 0)
            data['offers'] = [offer(price='999')]
            path.write_text(json.dumps(data), encoding='utf-8')
            code, out = self.run_main('validate', str(path))
            self.assertEqual(code, 1)
            self.assertIn("'999' is not in the reply", out)

    def test_no_answer_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'c.json')
            self.run_main('new', '--request-id', 'D99', '--system', 'onesouq-search', '--no-answer', 'captcha',
                          '--detail', 'Cloudflare challenge on search page', '--out', str(path))
            data = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(data['reply_text'], '[NO ANSWER: captcha] Cloudflare challenge on search page')
            self.assertEqual(self.run_main('validate', str(path))[0], 0)


if __name__ == '__main__':
    unittest.main()
