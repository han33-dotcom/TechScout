"""The agentic experiment (experiments/agentic): its list, its output checks, its loop and its runner, offline.

No model, shop, LebTech server, catalogue or ledger is contacted: every outside call is a fake.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from app.scout.evidence import Evidence, product_text
from app.scout.storefronts import FetchError, Product, Variant
from eval import grade_links as gl
from experiments.agentic import agent, listing, verify
from experiments.agentic import run as runmod
from experiments.agentic.lebtech import GAP_SECONDS, LebTech

T0 = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def page(text='Phone X 256GB brand new, in stock. Price $395', prices=((Decimal('395'), 'USD'),),
         available=(True,), conditions=(), directory=True, core=None, title='Phone X 256GB'):
    return verify.Page(url='https://shop.lb/p/phone-x', shop='Shop LB', directory=directory, read_at='2026-12-04T15:00:00Z',
                       text=text, prices=list(prices), available=list(available), conditions=list(conditions),
                       title=title, core=text if core is None else core)


def pick(**over):
    p = dict(url='https://shop.lb/p/phone-x', title='Phone X 256GB', price='395.00', currency='USD', stock='in_stock',
             condition='new', quotes=[dict(claim='price', text='Price $395'), dict(claim='condition', text='brand new'),
                                      dict(claim='stock', text='in stock')])
    p.update(over)
    return p


class ListTests(unittest.TestCase):
    def test_a_looser_change_applies_at_once_from_the_buyers_words(self):
        lst = listing.fresh()
        msg = 'Used is fine with me, under $550.'
        self.assertEqual(listing.update(lst, dict(field='condition', value='used_ok', quote='Used is fine'), msg, 1),
                         (True, 'applied'))
        self.assertTrue(listing.update(lst, dict(field='max_usd', value='550', quote='under $550'), msg, 1)[0])
        self.assertTrue(listing.update(lst, dict(field='max_usd', value=650, quote='under $550'), msg, 1)[0] is False)
        self.assertEqual((lst['condition'], lst['max_usd']), ('used_ok', '550'))
        line = listing.line(lst, 'en', 1)
        self.assertIn('max $550', line)
        self.assertIn('used or refurbished OK', line)
        self.assertIn('undo', line)
        self.assertTrue(listing.update(lst, dict(field='use', value='school', quote='Used is fine'), msg, 1)[0])
        self.assertIn('for: school', listing.line(lst, 'en', 1))

    def test_a_quote_must_be_the_buyers_and_pounds_are_never_converted(self):
        lst = listing.fresh()
        self.assertFalse(listing.update(lst, dict(field='max_usd', value='300', quote='up to $300'), 'up to 300$', 1)[0])
        ok, why = listing.update(lst, dict(field='max_usd', value='30000000', quote='30000000 LBP'),
                                 'my budget is 30000000 LBP', 1)
        self.assertFalse(ok)
        self.assertIn('dollars', why)
        self.assertIsNone(lst['max_usd'])
        self.assertTrue(listing.update(lst, dict(field='max_usd', value='300', quote='٣٠٠ دولار'),
                                       'بدي لحد ٣٠٠ دولار', 1)[0])


class CheckTests(unittest.TestCase):
    def test_a_good_pick_passes(self):
        draft = dict(message='The Shop LB one is my pick at $395.', picks=[pick()])
        self.assertEqual(verify.check(draft, {verify.key(pick()['url']): page()}, listing.fresh(), 'phone x?'), ([], []))

    def test_every_rule(self):
        lst = dict(listing.fresh(), max_usd='350')
        pages = {verify.key(pick()['url']): page()}
        cases = [
            (pick(url='https://other.lb/x'), 'not opened'),
            (pick(quotes=[dict(claim='price', text='Price $399')]), 'not on the page'),
            (pick(price='420', quotes=[dict(claim='price', text='Price $395')]), 'not a price this page states'),
            (pick(), "over the buyer's maximum"),
            (pick(url='https://lebtechlb.com/product/1'), "comparison site"),
        ]
        for p, want in cases:
            problems, failed = verify.check(dict(message='ok', picks=[p]), pages, lst, '')
            self.assertTrue(any(want in x for x in problems), (want, problems))
            self.assertEqual(failed, [1])

    def test_condition_stock_and_the_message(self):
        lst = listing.fresh()
        used = page(text='HP 15 Condition Used with 0 Scratch $500', prices=((Decimal('500'), 'USD'),))
        p = pick(price='500', condition='not_stated', quotes=[dict(claim='price', text='$500')], stock='not_stated')
        problems, _ = verify.check(dict(message='ok', picks=[p]), {verify.key(p['url']): used}, lst, '')
        self.assertTrue(any('used, refurbished or open box' in x for x in problems))
        self.assertEqual(verify.check(dict(message='ok', picks=[p]), {verify.key(p['url']): used},
                                      dict(lst, condition='used_ok'), ''), ([], []))
        no_new = pick(quotes=[dict(claim='price', text='Price $395')])
        self.assertTrue(any('"new" needs' in x for x in verify.check(
            dict(message='ok', picks=[no_new]), {verify.key(no_new['url']): page()}, lst, '')[0]))
        gone = page(available=(False,))
        self.assertTrue(any('out of stock' in x for x in verify.check(
            dict(message='ok', picks=[pick()]), {verify.key(pick()['url']): gone}, lst, '')[0]))
        problems, failed = verify.check(dict(message='$395 before VAT, or $370 at another shop.', picks=[pick()]),
                                        {verify.key(pick()['url']): page()}, lst, '')
        self.assertEqual(failed, [])
        self.assertTrue(any('VAT' in x for x in problems))
        self.assertTrue(any("'$370'" in x for x in problems))
        self.assertFalse(any("'$395'" in x for x in problems))

    def test_the_reply_labels_prices_from_the_page(self):
        p = page(text='Phone X brand new in stock $395 (final price, 11% VAT included)', directory=False)
        text, links = verify.render(dict(message='Here it is.', picks=[pick()], question='Which colour?',
                                         unverified=[dict(url='https://x.lb/a', title='Phone X at X')]),
                                    {verify.key(pick()['url']): p}, 'en', 'Your list: phone')
        self.assertIn('USD 395.00 (VAT included, as the page says)', text)
        self.assertIn('seller not in our reviewed list', text)
        self.assertIn('not checked', text)
        self.assertTrue(text.endswith('Which colour?'))
        self.assertEqual(links, ['https://shop.lb/p/phone-x', 'https://x.lb/a'])
        text, _ = verify.render(dict(message='x', picks=[pick()]), {verify.key(pick()['url']): page()}, 'ar', 'L')
        self.assertIn('السعر المعروض', text)


def product(url='https://shop.lb/p/phone-x', price='395', condition='new'):
    return Product(shop_id='shoplb', shop_name='Shop LB', platform='shopify', product_id='1',
                   title='Phone X 256GB', url=url, source='json', endpoint=url, sha256='0', observed_at=T0,
                   condition=condition, description='Brand new, sealed. In stock.',
                   variants=[Variant(variant_id='1', title='256GB', price=Decimal(price), currency='USD',
                                     available=True)])


class FakeTools:
    def __init__(self):
        self.evidence = Evidence()
        self.opened, self.allowed = [], []

    def _shop_for(self, url):
        return object() if 'shop.lb' in url else None

    def search(self, query, shop_ids):
        return dict(hits=[dict(shop='Shop LB', title='Phone X', price='395', url='https://shop.lb/p/phone-x')],
                    details=['dropped'])

    def allow_link(self, url):
        self.allowed.append(url)

    def open(self, url):
        if 'shop.lb' not in url and url not in self.allowed:
            raise FetchError('OUT_OF_DIRECTORY', 'not reviewed')
        self.opened.append(url)
        p = product(url)
        obs = self.evidence.add('P', kind='product', url=url, shop_id='shoplb', observed_at=T0, sha256='0',
                                text=product_text(p), product=p)
        return dict(obs=obs.obs_id)


def call(name, args, i):
    return dict(id=f'c{i}', type='function', function=dict(name=name, arguments=json.dumps(args)))


def reply(*calls):
    return dict(model=agent.MODEL, choices=[dict(message=dict(role='assistant', content=None, tool_calls=list(calls)))])


class Clock:
    def __init__(self, step=1.0):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def deps(script, clock=None, tools=None):
    sent = []

    def model(body, seconds):
        sent.append(body)
        return script.pop(0), Decimal('0.02')
    d = agent.Deps(model=model, web=lambda q, s: (dict(text='', sources=[]), Decimal('0.01')),
                   tools_factory=lambda: tools or FakeTools(), lebtech=SimpleNamespace(call=lambda t, a: dict(ok=t)),
                   clock=clock or Clock(), now=lambda: '2026-12-04T15:00:00Z')
    return d, sent


GOOD = dict(message='My pick is the Shop LB one at $395.', picks=[dict(
    url='https://shop.lb/p/phone-x', title='Phone X 256GB', price='395', currency='USD', stock='in_stock', condition='new',
    quotes=[dict(claim='price', text='"price": "395"'), dict(claim='condition', text='Brand new, sealed'),
            dict(claim='stock', text='In stock')])])


class LoopTests(unittest.TestCase):
    def test_tools_then_a_checked_answer_and_one_fix(self):
        bad = dict(GOOD, picks=[dict(GOOD['picks'][0], quotes=[dict(claim='price', text='$399 only')])])
        d, sent = deps([reply(call('update_list', dict(changes=[dict(field='max_usd', value='400',
                                                                       quote='up to $400')]), 1),
                              call('search_catalogue', dict(query='phone x'), 2),
                              call('open_page', dict(url='https://shop.lb/p/phone-x'), 3)),
                        reply(call('final_answer', bad, 4)),
                        reply(call('final_answer', GOOD, 5))])
        state = {}
        out = agent.run_turn(state, 'Phone X 256GB, up to $400, in Lebanon', [], d)
        self.assertEqual(out.status, 'ok')
        self.assertEqual(out.rounds, 2)
        self.assertIn('USD 395.00', out.reply)
        self.assertIn('max $400', out.reply)
        self.assertEqual(state['list']['max_usd'], '400')
        self.assertEqual(state['cards'][0]['price'], '395')
        problems = json.loads(sent[2]['messages'][-1]['content'])['problems']
        self.assertTrue(any('not on the page' in p for p in problems))
        self.assertNotIn('details', json.loads(sent[1]['messages'][-2]['content']))
        self.assertEqual(sent[0]['provider']['only'], ['openai'])

    def test_an_outside_seller_is_opened_once_and_labelled(self):
        tools = FakeTools()
        url = 'https://outside.lb/p/phone-x'
        ans = dict(GOOD, picks=[dict(GOOD['picks'][0], url=url)])
        d, _ = deps([reply(call('open_page', dict(url=url), 1)), reply(call('final_answer', ans, 2))], tools=tools)
        out = agent.run_turn({}, 'phone x', [], d)
        self.assertEqual(tools.allowed, [url])
        self.assertIn('seller not in our reviewed list', out.reply)

    def test_failed_picks_are_dropped_after_the_last_check(self):
        bad = dict(message='Nothing verified.', picks=[dict(GOOD['picks'][0], price='999')])
        d, _ = deps([reply(call('open_page', dict(url='https://shop.lb/p/phone-x'), 1))] +
                    [reply(call('final_answer', bad, i)) for i in range(2, 2 + agent.ROUNDS)])
        out = agent.run_turn({}, 'phone x', [], d)
        self.assertEqual((out.status, out.rounds), ('ok', agent.ROUNDS))
        self.assertNotIn('999', out.reply)

    def test_time_forces_the_answer_and_limits_hold(self):
        d, sent = deps([reply(call('web_search', dict(query='a'), 1), call('web_search', dict(query='b'), 2),
                              call('web_search', dict(query='c'), 3)),
                        reply(call('final_answer', dict(message='No offer I could check.', picks=[]), 4))],
                       clock=Clock(step=20))
        out = agent.run_turn({}, 'phone x', [], d)
        self.assertEqual(out.status, 'ok')
        self.assertEqual(out.forced, 'time')
        self.assertEqual(sent[-1]['tool_choice']['function']['name'], 'final_answer')
        results = [m for m in sent[-1]['messages'] if m['role'] == 'tool']
        self.assertIn('limit reached', results[-1]['content'])


class LebTechTests(unittest.TestCase):
    def test_spacing_cache_market_and_errors(self):
        posts, slept = [], []
        lt = LebTech(post=lambda m: posts.append(m) or dict(result=dict(content=[dict(type='text', text='[1]')])),
                     clock=lambda: 0.0, sleep=slept.append)
        self.assertEqual(lt.call('search_products', dict(query='phone x', max_price_usd=400))['result'], '[1]')
        lt.call('search_products', dict(query='phone x', max_price_usd=400))
        lt.call('get_product_prices', dict(product='123'))
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0]['params']['arguments']['market'], 'LB')
        self.assertEqual(slept, [GAP_SECONDS])
        self.assertIn('error', lt.call('search_products', dict(query='x', category='tv')))
        broken = LebTech(post=lambda m: (_ for _ in ()).throw(OSError()), clock=lambda: 0.0, sleep=lambda s: None)
        self.assertEqual(broken.call('price_history', dict(product='1'))['error'], 'lebtech_unavailable')


class RunnerTests(unittest.TestCase):
    def test_a_single_and_a_card_run_with_the_shared_buyer_and_export_valid_transcripts(self):
        from eval import cli_runs_613 as runs
        items = dict(S01=dict(id='S01', kind='single', language='en', text='Phone X 256GB in Lebanon?'),
                     C01=dict(id='C01', kind='card', language='en', facts=dict(budget='Up to $400.'),
                              turns=[[dict(when='always', say='A phone in Lebanon.')]] + [
                                  [dict(when='always', say=f'Turn {n}.')] for n in range(2, 6)]))

        def factory(rec, a):
            d, _ = deps([reply(call('open_page', dict(url='https://shop.lb/p/phone-x'), 1)),
                         reply(call('final_answer', GOOD, 2))])
            return d
        with tempfile.TemporaryDirectory() as tmp:
            store = runmod.Store(Path(tmp) / 'out')
            runner = runmod.Runner(store, deps_factory=factory, stop_usd=Decimal('5'), reader=runs.judge)
            for i in items.values():
                self.assertEqual(runner.item(i), 'done')
            rec = store.get(items['C01'])
            self.assertEqual(len(rec['turns']), 5)
            for r in store.all():
                t = runmod.transcript(r)
                self.assertEqual(gl.validate(t), [], t['item'])
                self.assertEqual(t['arm'], 'agentic')
            self.assertEqual(gl.validate(dict(runmod.transcript(store.get(items['S01'])), item='S99')),
                             ['arm, item or run is not in the plan'])

    def test_the_meter_stops_before_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = runmod.Store(Path(tmp) / 'out')
            rec = dict(id='S01', turns=[dict(attempts=[])])
            a = dict(calls=[], booked_usd='0')
            rec['turns'][0]['attempts'].append(a)
            held = []
            meter = runmod.Meter(store, __import__('threading').Lock(), Decimal('0.5'),
                                 lambda j, u, s: held.append(u) or SimpleNamespace(
                                     record=lambda e: None, dispatch=lambda: None, uncertain=lambda: None,
                                     complete=lambda c, e: None), 'r')
            got, usd = meter.paid(rec, a, 'model', Decimal('0.4'), 10, lambda: 'reply', lambda r: Decimal('0.1'))
            self.assertEqual((got, usd, a['booked_usd']), ('reply', Decimal('0.1'), '0.1'))
            with self.assertRaises(agent.StopRun):
                meter.paid(rec, a, 'model', Decimal('0.45'), 10, lambda: 'reply', lambda r: Decimal('0.1'))
            self.assertEqual(held, [Decimal('0.4')])

    def test_a_paid_run_needs_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = Path(tmp) / 'items.json'
            items.write_text(json.dumps(dict(singles=[dict(id='S01', language='en', text='x in Lebanon')], cards=[])),
                             'utf-8')
            self.assertEqual(runmod.main(['run', '--items', str(items), '--out', str(Path(tmp) / 'o'),
                                          '--stop-usd', '1', '--catalog-run', 'r']), 1)
            self.assertFalse((Path(tmp) / 'o').exists())


if __name__ == '__main__':
    unittest.main()


class SetShapeTests(unittest.TestCase):
    def doc(self):
        from eval import comparison_610 as c610
        from eval import grade_dry as dry
        made = dry.made_up_items()
        shape = c610.SHAPES['agentic-1']
        out = dict(format=1, issue='agentic-1', singles=[], cards=[])
        for name, prefix in (('singles', 'S'), ('cards', 'C')):
            pool = {lang: [r for r in made[name] if r['language'] == lang and r['expect'] == 'answerable']
                    for lang in c610.LANGS}
            for lang, ids in c610.ids(prefix, shape[name]).items():
                for i, x in zip(ids, pool[lang]):
                    row = json.loads(json.dumps(x).replace(x['id'], i))
                    out[name].append(dict(row, id=i, category=('phone', 'laptop', 'tablet', 'monitor', 'headphones',
                                                               'phone')[len(out[name]) % 6]))
        out['singles'][1]['expect'] = 'nothing'
        out['singles'][2].update(expect='out_of_scope', category='other')
        out['cards'][1]['expect'] = 'nothing'
        return out

    def test_the_smaller_set_is_accepted_and_checked(self):
        from eval import comparison_610 as c610
        doc = self.doc()
        self.assertEqual(c610.validate(doc), [])
        doc['singles'] = doc['singles'][:-1]
        self.assertIn('singles: ids, order or languages', c610.validate(doc))
        self.assertIn('file: format or issue', c610.validate(dict(self.doc(), issue='agentic-9')))


class QuickCheckTests(unittest.TestCase):
    def test_the_scout_runner_takes_a_subset_and_another_pinned_commit(self):
        from eval import scout_runs_613 as sr
        args = sr.parser().parse_args(['run', '--requests', 'r.json', '--inference', 'i.json', '--sha256', 'x',
                                       '--catalog-run', 'c', '--stop-usd', '3', '--already-usd', '0',
                                       '--graders-usd', '0.01', '--out', 'o', '--no-control', '--no-repeats',
                                       '--ids', 'S01', 'C01', '--scout-commit', 'b1801f2'])
        self.assertEqual((args.ids, args.scout_commit), (['S01', 'C01'], 'b1801f2'))
        keys = sr.selection(repeats=False, control=False, have={'S01', 'C01'})
        self.assertEqual(sorted(keys), [('scout', 'C01', 1), ('scout', 'S01', 1)])
        self.assertEqual(sr.parser().parse_args(['run', '--requests', 'r', '--inference', 'i', '--sha256', 'x',
                                                 '--catalog-run', 'c', '--stop-usd', '1', '--already-usd', '0',
                                                 '--graders-usd', '1', '--out', 'o']).scout_commit, sr.SCOUT_COMMIT)


class GeneralRuleTests(unittest.TestCase):
    """The checker's rules are about the output, never about particular items or shops (made-up pages only)."""

    def pages(self, **kw):
        return {verify.key(pick()['url']): page(**kw)}

    def problems(self, p, lst=None, message='ok', pages=None, unverified=None):
        draft = dict(message=message, picks=[p], unverified=unverified or [])
        return verify.check(draft, pages or self.pages(), lst or listing.fresh(), '')[0]

    def test_new_needs_the_products_own_data_not_a_badge(self):
        badge = dict(text='Shop menu New Arrivals | Phone X 256GB Price $395 | Related: Phone Y New',
                     core='{"title": "Phone X 256GB", "description": "Fast phone."}', conditions=())
        badge_pick = pick(quotes=[dict(claim='price', text='Price $395'), dict(claim='condition', text='New')])
        self.assertTrue(any('own data' in x for x in self.problems(badge_pick, pages=self.pages(**badge))))
        two_words = pick(quotes=[dict(claim='price', text='Price $395'), dict(claim='condition', text='Phone Y New')])
        self.assertTrue(any('own data' in x for x in self.problems(two_words, pages=self.pages(**badge))))
        own = dict(badge, core='{"title": "Phone X 256GB", "description": "Brand new, sealed box."}',
                   text=badge['text'] + ' Brand new, sealed box.')
        ok = pick(quotes=[dict(claim='price', text='Price $395'), dict(claim='condition', text='Brand new, sealed')])
        self.assertEqual(self.problems(ok, pages=self.pages(**own)), [])
        self.assertEqual(self.problems(pick(quotes=[dict(claim='price', text='Price $395')]),
                                       pages=self.pages(**dict(badge, conditions=('new',)))), [])

    def test_a_labelled_condition_row_decides_unless_the_page_lists_several(self):
        self.assertEqual(agent.row_conditions('', 'Specs | Condition: Used | Battery 90%'), ['used'])
        self.assertEqual(agent.row_conditions('', 'الحالة: جديد'), ['new'])
        self.assertEqual(agent.row_conditions('', 'el 7ale: jdid'), ['new'])
        self.assertEqual(agent.row_conditions('', 'Filter by Condition: New (12) | Condition: Used (3)'), [])
        self.assertEqual(agent.row_conditions('{"condition row": "Condition: Refurbished"}', 'Condition: New'),
                         ['refurbished'])

    def test_message_condition_words_must_match_the_pick(self):
        p = pick(condition='not_stated', quotes=[dict(claim='price', text='Price $395')])
        for said in ('Shop LB lists it as brand new.', 'Shop LB 3endo jdid.', 'Shop LB بيبيعه جديد.'):
            self.assertTrue(any('says new' in x for x in self.problems(p, message=said)), said)
        for hedged in ("Shop LB doesn't say whether it's new.", 'Shop LB ma bi2oul iza jdid.',
                       'Shop LB ما بيذكر إذا جديد.'):
            self.assertFalse(any('says new' in x for x in self.problems(p, message=hedged)), hedged)

    def test_a_set_aside_product_is_not_a_pick(self):
        lst = dict(listing.fresh(), rejected=['Phone X'])
        self.assertTrue(any('set aside' in x for x in self.problems(pick(), lst=lst)))
        self.assertFalse(any('set aside' in x for x in self.problems(pick(), lst=dict(lst, rejected=['Phone Z']))))

    def test_links_amounts_and_unit_numbers_in_the_message(self):
        other = 'https://other.lb/p/phone-y'
        self.assertTrue(any('neither a pick' in x for x in self.problems(pick(), message=f'See [it]({other}).')))
        self.assertFalse(any('neither a pick' in x for x in self.problems(
            pick(), message=f'See [it]({other}).', unverified=[dict(url=other)])))
        self.assertTrue(any("'$394'" in x for x in self.problems(pick(), message='About $394 at Shop LB.')))
        self.assertTrue(any('1.2 kg' in x for x in self.problems(pick(), message='It weighs 1.2 kg.')))
        self.assertFalse(any('kg' in x for x in self.problems(
            pick(), message='It weighs 1.2 kg.', pages=self.pages(text=page().text + ' Weight 1.2 kg'))))

    def test_held_calls_are_counted_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = runmod.Store(Path(tmp) / 'out')
            rec = dict(id='S01', turns=[dict(attempts=[])])
            a = dict(calls=[], booked_usd='0')
            rec['turns'][0]['attempts'].append(a)
            store.put(rec)
            gate = __import__('threading').Event()
            hold = SimpleNamespace(record=lambda e: None, dispatch=lambda: None, uncertain=lambda: None,
                                   complete=lambda c, e: None)
            meter = runmod.Meter(store, __import__('threading').Lock(), Decimal('2.5'), lambda j, u, s: hold, 'r')
            import threading
            first = threading.Thread(target=lambda: meter.paid(rec, a, 'web', Decimal('1'), 5,
                                                               lambda: gate.wait(5) or 'x', lambda r: Decimal('0.05')))
            first.start()
            while not a['calls']:
                pass
            got = meter.paid(rec, a, 'model', Decimal('1'), 5, lambda: 'y', lambda r: Decimal('0.02'))
            gate.set()
            first.join()
            self.assertEqual(got, ('y', Decimal('0.02')))     # 1 held + 1 new = 2 <= 2.5: before, 1 + 1 + 1 > 2.5


def page2(url='https://shop2.lb/p/phone-x', price='380', shop='Shop Two', text=None):
    return verify.Page(url=url, shop=shop, directory=True, read_at='2026-12-04T15:00:00Z',
                       text=text or f'Phone X 256GB brand new, in stock. Price ${price}',
                       prices=[(Decimal(price), 'USD')], available=[True], conditions=['new'], title='Phone X 256GB',
                       core=f'Phone X 256GB brand new Price ${price}')


def pick2(**over):
    p = dict(url='https://shop2.lb/p/phone-x', title='Phone X 256GB', price='380', currency='USD', stock='in_stock',
             condition='new', quotes=[dict(claim='price', text='Price $380')])
    p.update(over)
    return p


class ImprovementTests(unittest.TestCase):
    def pages(self):
        return {verify.key(pick()['url']): page(), verify.key(pick2()['url']): page2()}

    def test_an_alternative_may_sit_outside_the_limits_and_is_shown_labelled(self):
        lst = dict(listing.fresh(), max_usd='350')
        alt = dict(pick2(), why='over_budget')
        draft = dict(message='Nothing under $350; the nearest is $380.', picks=[], alternatives=[alt])
        self.assertEqual(verify.check(draft, self.pages(), lst, '')[0], [])
        text, links = verify.render(draft, self.pages(), 'en', 'Your list: phone')
        self.assertIn('Checked, but not a match:', text)
        self.assertIn('(1) [Phone X 256GB](https://shop2.lb/p/phone-x): over your budget · USD 380.00', text)
        self.assertEqual(links, ['https://shop2.lb/p/phone-x'])
        self.assertTrue(any('needs "why"' in x for x in verify.check(
            dict(draft, alternatives=[pick2()]), self.pages(), lst, '')[0]))
        self.assertTrue(any('over the buyer' in x for x in verify.check(
            dict(draft, picks=[pick2()], alternatives=[]), self.pages(), lst, '')[0]))

    def test_alternatives_number_after_picks(self):
        draft = dict(message='x', picks=[pick()], alternatives=[dict(pick2(), why='other_model')])
        text, _ = verify.render(draft, self.pages(), 'ar', 'L')
        self.assertIn('(2) [Phone X 256GB](https://shop2.lb/p/phone-x): موديل تاني', text)

    def test_cheapest_only_of_the_lowest_checked_price(self):
        draft = dict(message='Shop LB has the cheapest one.', picks=[pick(), pick2()])
        problems = verify.check(draft, self.pages(), listing.fresh(), '')[0]
        self.assertTrue(any('is cheaper among the offers you checked' in x for x in problems))
        draft = dict(message='Shop Two has the cheapest one I could check.', picks=[pick(), pick2()])
        self.assertEqual(verify.check(draft, self.pages(), listing.fresh(), '')[0], [])

    def test_the_checker_says_what_the_page_shows(self):
        problems = verify.check(dict(message='x', picks=[pick(price='420', quotes=[])]), self.pages(),
                                listing.fresh(), '')[0]
        self.assertTrue(any('The page states: USD 395' in x for x in problems))

    def test_pages_open_together_and_offers_are_remembered_across_turns(self):
        tools = FakeTools()
        urls = ['https://shop.lb/p/phone-x', 'https://shop.lb/p/phone-y']
        ans1 = dict(GOOD, picks=[GOOD['picks'][0]])
        d, sent = deps([reply(call('open_pages', dict(urls=urls), 1)), reply(call('final_answer', ans1, 2))],
                       tools=tools)
        state = {}
        agent.run_turn(state, 'phone x, up to $400', [], d)
        self.assertEqual(tools.opened, urls)
        self.assertEqual([(c['turn'], c['n'], c['kind']) for c in state['shown']], [(1, 1, 'pick')])
        d2, sent2 = deps([reply(call('open_page', dict(url=urls[0]), 1)), reply(call('final_answer', ans1, 2))],
                         tools=FakeTools())
        agent.run_turn(state, 'tell me more about the first one', [], d2)
        self.assertIn('"offers_shown"', sent2[0]['messages'][-1]['content'])
        self.assertEqual([(c['turn'], c['n']) for c in state['shown']], [(1, 1), (2, 1)])
        self.assertIn('open_pages', [t['function']['name'] for t in sent2[0]['tools']])


class SellerAndLimitTests(unittest.TestCase):
    def outside(self, text):
        return verify.Page(url='https://gadgets.example.com/p/phone-x', shop='gadgets.example.com', directory=False,
                           read_at='2026-12-04T15:00:00Z', text=text, prices=[(Decimal('395'), 'USD')],
                           available=[True], conditions=['new'], title='Phone X', core='Phone X brand new')

    def test_an_outside_seller_must_show_it_sells_in_lebanon(self):
        p = pick(url='https://gadgets.example.com/p/phone-x', quotes=[dict(claim='price', text='$395')])
        for text, ok in (('Phone X $395. Ships worldwide.', False), ('Phone X $395. Call +961 70 123 456', True),
                         ('Phone X $395. Showroom: Hamra, Beirut', True), ('هاتف $395 توصيل لكل لبنان', True)):
            problems = verify.check(dict(message='x', picks=[p]), {verify.key(p['url']): self.outside(text)},
                                    listing.fresh(), '')[0]
            self.assertEqual(not any('sells in Lebanon' in x for x in problems), ok, text)
        alt = dict(p, why='other')
        self.assertEqual(verify.check(dict(message='x', picks=[], alternatives=[alt]),
                                      {verify.key(p['url']): self.outside('Phone X $395.')}, listing.fresh(), '')[0], [])

    def test_lebtech_calls_are_capped_per_turn(self):
        calls = [call('search_lebtech', dict(query=f'phone {i}'), i) for i in range(agent.MAX_LEBTECH + 2)]
        d, sent = deps([reply(*calls), reply(call('final_answer', dict(message='No offer I could check.', picks=[]), 99))])
        agent.run_turn({}, 'phone', [], d)
        results = [m['content'] for m in sent[-1]['messages'] if m['role'] == 'tool']
        self.assertEqual(sum('LebTech limit' in r for r in results), 2)
        self.assertEqual(agent.SOFT_SECONDS, 75.0)


class ReaderFallbackTests(unittest.TestCase):
    def test_product_data_only_after_a_slowed_or_failed_page(self):
        from eval import grade_links as links
        now = lambda: T0
        slowed = (dict(url='u', status='slowed', attempts=1, requested=True, read_at=None), None)
        refused = (dict(url='u', status='refused', attempts=1, requested=True, read_at=None), None)
        data = (dict(facts=dict(title='Phone X', text='', product={}), read_at='2026-12-04T15:00:00+00:00',
                     final_url='https://shop.example/products/phone-x', sha256='0'), b'{}')
        orig_open, orig_data = links._open_page, links.product_data
        try:
            links.product_data = lambda web, url: data
            links._open_page = lambda web, url, now: slowed
            row, body = links.open_link(None, 'https://shop.example/products/phone-x', now, fallback=True)
            self.assertEqual((row['status'], row['by'], body), ('opened', 'product-data', b'{}'))
            row, _ = links.open_link(None, 'https://shop.example/products/phone-x', now, fallback=False)
            self.assertEqual(row['status'], 'slowed')
            links._open_page = lambda web, url, now: refused
            row, _ = links.open_link(None, 'https://shop.example/products/phone-x', now, fallback=True)
            self.assertEqual(row['status'], 'refused')           # a refusal is never worked around
        finally:
            links._open_page, links.product_data = orig_open, orig_data

    def test_product_data_reads_a_shopify_product(self):
        from eval import grade_links as links
        from app.scout import storefronts
        seen = []

        class Reader:
            def __init__(self, web, shop):
                seen.append(shop.origin)

            def product(self, url):
                return product('https://shop.example/products/phone-x')
        orig = storefronts.Shopify
        try:
            storefronts.Shopify = Reader
            facts, body = links.product_data(None, 'https://shop.example/products/phone-x?variant=1')
        finally:
            storefronts.Shopify = orig
        self.assertEqual(seen, ['https://shop.example'])
        self.assertEqual(facts['facts']['product']['variants'][0]['price'], '395')
        self.assertIsNone(links.product_data(None, 'https://shop.example/about'))


class BrowserReadTests(unittest.TestCase):
    def web(self, allows=True):
        return SimpleNamespace(robots_for=lambda url: SimpleNamespace(allows=lambda u: allows))

    def test_statuses_and_never_past_a_block(self):
        from eval import grade_links as links
        self.assertEqual(links.browser_status(200, 'Phone X', 'Price $395'), 'opened')
        self.assertEqual(links.browser_status(200, 'Just a moment...', ''), 'bot_check')
        self.assertEqual(links.browser_status(429, '', ''), 'slowed')
        self.assertEqual(links.browser_status(403, '', ''), 'refused')
        self.assertEqual(links.browser_status(404, '', ''), 'gone')
        opened = []
        opener = lambda url: opened.append(url) or (200, url, 'Phone X', '<html><title>Phone X</title><body>'
                                                    + 'Phone X 256GB Price $395 in stock. ' * 20 + '</body></html>', 'x')
        row, body = links.browser_read(self.web(allows=False), 'https://shop.example/p/x', lambda: T0, opener=opener)
        self.assertEqual((row['status'], opened), ('robots', []))
        row, body = links.browser_read(self.web(), 'https://shop.example/p/x', lambda: T0, opener=opener)
        self.assertEqual((row['status'], row['by']), ('opened', 'browser'))
        self.assertIn('$395', row['facts']['text'])

    def test_only_misses_get_a_browser_read_and_only_once(self):
        from eval import grade_links as links
        with tempfile.TemporaryDirectory() as tmp:
            ev = links.Evidence(Path(tmp))
            t = dict(format=1, arm='agentic', item='S01', run=1, language='en', turns=[dict(
                buyer='x', reply='see', status='ok', links=['https://a.example/p/1', 'https://b.example/p/2'],
                sent_at='2026-12-04T15:00:00+00:00', replied_at='2026-12-04T15:00:30+00:00')], departures=[])
            ev.add(dict(url='https://a.example/p/1', host='a.example', read_at='2026-12-04T15:01:00+00:00', status='slowed'))
            ev.add(dict(url='https://b.example/p/2', host='b.example', read_at='2026-12-04T15:01:00+00:00', status='opened'))
            self.assertEqual(links.browser_links([t], ev), ['https://a.example/p/1'])
            got = links.browser_pass([t], ev, web=self.web(), now=lambda: T0, sleep=lambda s: None, emit=lambda m: None,
                                     opener=lambda url: (429, url, '', '', ''))
            self.assertEqual(dict(got), {'slowed': 1})
            self.assertEqual(links.browser_links([t], ev), [])        # one browser read per link
