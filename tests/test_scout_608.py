"""#608 regressions found by the #607 development runs (acceptance/scout/development-607/ at the v1.0-course tag).

Synthetic shops, scripted models and a fake clock only: no network, no paid model, no ledger, no evaluation requests.
Each test names the run record it comes from.
"""
from decimal import Decimal
import unittest

from app.scout.agent import CLAIMS_WARNING, RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.claims import unsupported_claims
from app.scout.evidence import Evidence
from app.scout.storefronts import Product, Variant
from app.scout.verify import Final, check_offers

from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401  (no real catalogue cache)
from tests.test_scout import ALPHA, BETA, GAMMA, NOW, ScriptedProvider, claim, product_obs, step, web
from tests.test_scout_summary_claims import SHOPS

IPAD_REQ = dict(text='I want the new iPad Pro M4 11-inch with 32 GB of RAM and 512 GB storage', mode='delivery',
                destination='Tripoli')
LINEUP = ('The 11-inch iPad Pro M4 has no 32 GB RAM configuration: it comes with 8 GB of RAM with 256 GB or '
          '512 GB storage, and 16 GB with 1 TB or 2 TB.')


def ipad(shop, price, *, available=True):
    v = Variant('1', '512GB', {'Storage': '512GB', 'Condition': 'Brand New'}, Decimal(price), currency='USD',
                available=available)
    return Product(shop, SHOPS[shop].name, 'shopify', '1', 'iPad Pro M4 11-inch Silver WiFi',
                   f'https://{shop}.example/products/ipad-pro', 'shopify_product_js',
                   f'https://{shop}.example/products/ipad-pro.js', 'h' * 64, NOW, variants=[v])


def impossible_offers(status='impossible'):
    """Two real 512 GB models proposed as the closest alternatives; the 32 GB RAM requirement is unmet."""
    ev = Evidence()
    north = product_obs(ev, ipad('north', '1075.00'))
    south = product_obs(ev, ipad('south', '1135.00'))
    unmet = [dict(requirement='32 GB RAM', status='unmet', evidence_obs=None, quote=None)]
    fin = Final.model_validate(dict(
        status=status, request_kind='exact', message='x', question=None, budget_max_usd=None,
        offers=[claim(o.obs_id, variant_id='1', identity='near', identity_reason='512 GB, not 32 GB RAM',
                      requirements=unmet) for o in (north, south)]))
    return check_offers(fin, ev, SHOPS, IPAD_REQ), ev


class ImpossibleExplanationTests(unittest.TestCase):
    """D05-r1 and D05-r2: the model explained which configurations the 11-inch iPad Pro M4 has (8 GB with 256 or
    512 GB, 16 GB with 1 or 2 TB). The summary check read those figures as claims about the offers ('spec: "8 GB"',
    '"16 GB"', '"1 TB"', '"2 TB"'), replaced the summary, and the buyer lost the reason the request is impossible."""

    def test_the_lineup_explanation_of_an_impossible_answer_is_kept(self):
        offers, ev = impossible_offers()
        self.assertEqual([o.tier for o in offers], ['alternative', 'alternative'])
        message = LINEUP + ' The closest real model is the 512 GB at North Mobile for USD 1075.00.'
        self.assertEqual(unsupported_claims(message, offers, IPAD_REQ, ev, SHOPS, status='impossible'), [])

    def test_the_same_figures_are_still_claims_in_an_ordinary_answer(self):
        offers, ev = impossible_offers('offers')
        bad = unsupported_claims(LINEUP, offers, IPAD_REQ, ev, SHOPS, status='offers')
        self.assertIn('spec: "8 GB"', bad)

    def test_figures_said_of_a_shop_or_with_a_price_are_still_checked(self):
        offers, ev = impossible_offers()
        for message in ('North Mobile has the 11-inch with 16 GB of RAM.',
                        'The 16 GB configuration costs USD 1075.00.',
                        'North Mobile has the 512 GB model. It has 16 GB of RAM and a 1 TB drive.'):
            with self.subTest(message):
                self.assertTrue(unsupported_claims(message, offers, IPAD_REQ, ev, SHOPS, status='impossible'))

    def test_sentences_about_the_shown_offers_are_still_checked(self):
        """Review of #608, finding 0: the exemption covered any first sentence and any 'comes with' or 'up to'
        sentence after a shop sentence, so figures said of the shown offers went unchecked."""
        offers, ev = impossible_offers()
        for message in ('Both alternatives have 16 GB of RAM and a 1 TB drive.',
                        'The alternatives come with 16 GB of RAM.',
                        'North Mobile has the 512 GB model. It comes with 16 GB of RAM and a 1 TB drive.',
                        'North Mobile has the 512 GB model. It has up to 2 TB.',
                        'North Mobile has the 512 GB model. The 16 GB configuration is this one.'):
            with self.subTest(message):
                self.assertTrue(unsupported_claims(message, offers, IPAD_REQ, ev, SHOPS, status='impossible'))
        # Line-up wording after a shop sentence, with no pronoun and no pointer at an offer, is still a line-up.
        message = ('North Mobile has the 512 GB model at USD 1075.00. The 11-inch M4 was never made with 32 GB: '
                   'the 1 TB and 2 TB configurations have 16 GB.')
        self.assertEqual(unsupported_claims(message, offers, IPAD_REQ, ev, SHOPS, status='impossible'), [])

    def test_features_in_a_lineup_sentence_are_still_checked(self):
        offers, ev = impossible_offers()
        bad = unsupported_claims('The 11-inch iPad Pro M4 comes with 8 GB of RAM and a 5G modem in every '
                                 'configuration.', offers, IPAD_REQ, ev, SHOPS, status='impossible')
        self.assertIn('connectivity: "5G"', bad)
        self.assertFalse([b for b in bad if b.startswith('spec:')], bad)

    def test_the_agent_checks_features_said_of_an_offer_in_an_impossible_answer(self):
        """Review of #608, finding 0 (b): 'It comes with active noise cancelling ...' after a shop sentence."""
        message = ('Alpha Shop has the black pair at USD 42.00. It comes with active noise cancelling and up to '
                   '80 hours of battery.')
        fin = dict(status='impossible', request_kind='exact', message=message, offers=[claim('P1', identity='near')],
                   question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([step('open', [dict(tool='open',
                                                                 url='https://alpha.example/products/sony-ch520')]),
                                             step('done', final_=fin)]),
                           web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        result = agent.run(dict(text='New Sony WH-CH520 Pro Max headphones', mode='delivery', destination='Batroun'))
        self.assertNotIn(message, result.message)
        self.assertTrue(any(w.startswith(CLAIMS_WARNING) and 'noise cancelling' in w for w in result.warnings),
                        result.warnings)

    def test_stock_wording_in_a_lineup_sentence_is_still_checked(self):
        ev = Evidence()
        sold_out = product_obs(ev, ipad('north', '1075.00', available=False))
        fin = Final.model_validate(dict(status='impossible', request_kind='exact', message='x', question=None,
                                        budget_max_usd=None,
                                        offers=[claim(sold_out.obs_id, variant_id='1', identity='near')]))
        offers = check_offers(fin, ev, SHOPS, IPAD_REQ)
        bad = unsupported_claims('The 8 GB configuration with 512 GB is in stock.', offers, IPAD_REQ, ev, SHOPS,
                                 status='impossible')
        self.assertIn('stock: "in stock"', bad)

    def test_the_agent_keeps_an_impossible_answers_explanation(self):
        """End to end in design A: the agent passes the answer's status to the summary check."""
        req = dict(text='New Sony WH-CH520 Pro Max headphones delivered to Batroun', mode='delivery',
                   destination='Batroun')
        message = ('The WH-CH520 only comes in one version, with a 20 Hz bass range and up to 50 hours of battery. '
                   'Alpha Shop has the black pair at USD 42.00.')

        def run(status):
            fin = dict(status=status, request_kind='exact', message=message, offers=[claim('P1', identity='near')],
                       question=None, budget_max_usd=None)
            w = web()
            agent = ScoutAgent(ScriptedProvider([step('open', [dict(tool='open',
                                                                     url='https://alpha.example/products/sony-ch520')]),
                                                 step('done', final_=fin)]),
                               web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
            return agent.run(req)

        kept = run('impossible')
        self.assertTrue(kept.message.startswith(message), kept.message)
        self.assertFalse(any(w.startswith(CLAIMS_WARNING) for w in kept.warnings), kept.warnings)
        replaced = run('offers')   # the same words in an ordinary answer are a spec claim about the offer
        self.assertTrue(any(w.startswith(CLAIMS_WARNING) and '20 Hz' in w for w in replaced.warnings),
                        replaced.warnings)


LAPTOP_REQ = dict(text='I need a new laptop for programming with at least 16 GB RAM and 512 GB SSD, under $800',
                  mode='delivery', destination='Beirut')


def laptop(shop, title, price, *, options=None, variant='Default Title'):
    v = Variant('1', variant, options or {'Title': variant}, Decimal(price), currency='USD', available=True)
    return Product(shop, SHOPS[shop].name, 'shopify', '1', title, f'https://{shop}.example/products/laptop',
                   'shopify_product_js', f'https://{shop}.example/products/laptop.js', 'h' * 64, NOW, variants=[v])


def needs_final(*offers):
    return Final.model_validate(dict(status='offers', request_kind='needs', message='x', question=None,
                                     budget_max_usd=None, offers=list(offers)))


class LaptopSummaryTests(unittest.TestCase):
    """D04-r1, D04-r3: two needs answers whose summaries were replaced although the cards supported them."""

    def test_a_bracketed_new_tag_in_the_title_is_condition_wording(self):
        """D04-r1 and D04-r3: Laptops King titles end "(New)". The checker left the condition unknown, so the
        summary's 'listed as new' was flagged and replaced."""
        ev = Evidence()
        obs = product_obs(ev, laptop('north', 'ACER ASPIRE GO 15 Laptop Ryzen 7 16GB RAM 512GB NVMe 15.6" FHD (New)',
                                     '725.00'))
        reqs = [dict(requirement='At least 16 GB RAM', status='met', evidence_obs=None, quote='16GB RAM')]
        offer = check_offers(needs_final(claim(obs.obs_id, variant_id='1', condition_quote='(New)',
                                               requirements=reqs)), ev, SHOPS, LAPTOP_REQ)[0]
        self.assertEqual((offer.condition, offer.tier), ('new', 'best'))
        self.assertEqual(unsupported_claims('North Mobile lists the Acer as new at USD 725.00.', [offer], LAPTOP_REQ,
                                            ev, SHOPS), [])

    def test_a_bare_new_or_marketing_new_is_still_not_condition_wording(self):
        from app.scout.verify import says_new
        for quote in ('New', 'The new Acer Aspire Go 15', '(New arrivals)', 'New 2024 model'):
            with self.subTest(quote):
                self.assertFalse(says_new(quote))
        self.assertTrue(says_new('[Brand New]', title='Acer Aspire Go 15 [Brand New]'))
        self.assertTrue(says_new('(New)', own_values=['(New)']))   # the variant's own option value
        self.assertFalse(says_new('(New)'))                         # a tag with no title end or option behind it
        self.assertFalse(says_new('(Used)'))

    def test_a_new_tag_counts_only_at_the_title_end_and_not_when_denied_or_said_of_a_part(self):
        """Review of #608, finding 1: '(New)' anywhere in the description ('Battery replaced (New)', 'not (New)')
        made a laptop 'new'."""
        reqs = [dict(requirement='At least 16 GB RAM', status='met', evidence_obs=None, quote='16GB RAM')]
        cases = [
            ('Lenovo ThinkPad T14 Gen 2 i5 16GB RAM 512GB SSD', 'Battery replaced (New). Minor scratches on the lid.'),
            ('Lenovo ThinkPad T14 Gen 2 i5 16GB RAM 512GB SSD', 'Comes with a charger (new). Unit tested and working.'),
            ('Lenovo ThinkPad T14 Gen 2 i5 16GB RAM 512GB SSD', 'This laptop is not (New).'),
            ('Lenovo ThinkPad T14 16GB RAM 512GB not (New)', ''),
            ('iPhone 13 128GB Battery (New)', ''),
            ('Lenovo ThinkPad T14 (New) 16GB RAM 512GB refurbished keyboard', ''),
        ]
        for title, description in cases:
            with self.subTest(title=title, description=description):
                ev = Evidence()
                from dataclasses import replace
                obs = product_obs(ev, replace(laptop('north', title, '725.00'), description=description))
                offer = check_offers(needs_final(claim(obs.obs_id, variant_id='1', condition_quote='(New)',
                                                       requirements=reqs)), ev, SHOPS, LAPTOP_REQ)[0]
                self.assertNotEqual(offer.condition, 'new')
                self.assertTrue(unsupported_claims('North Mobile has the ThinkPad, listed as new.', [offer],
                                                   LAPTOP_REQ, ev, SHOPS))

    def test_a_new_tag_as_the_variants_option_counts(self):
        ev = Evidence()
        obs = product_obs(ev, laptop('north', 'Lenovo ThinkPad T14 16GB RAM 512GB', '725.00',
                                     options={'Condition': '(New)'}, variant='(New)'))
        offer = check_offers(needs_final(claim(obs.obs_id, variant_id='1', condition_quote='(New)')), ev, SHOPS,
                             LAPTOP_REQ)[0]
        self.assertEqual(offer.condition, 'new')

    def test_a_minimum_storage_is_met_by_a_larger_drive(self):
        """D04-r3: 'spec: "512 GB"' flagged a summary that said the picks have at least 512 GB, because one pick has
        a 1 TB drive."""
        ev = Evidence()
        a = product_obs(ev, laptop('north', 'Lenovo IdeaPad Slim 3, Core i5, 16GB RAM, 512GB SSD', '685.00'))
        b = product_obs(ev, laptop('south', 'ASUS Vivobook 15, i7-1355U, 16GB, 1TB Nvme', '699.00'))
        offers = check_offers(needs_final(claim(a.obs_id, variant_id='1', condition_quote=None, condition='unknown'),
                                          claim(b.obs_id, variant_id='1', condition_quote=None, condition='unknown')),
                              ev, SHOPS, LAPTOP_REQ)
        self.assertEqual(sorted(o.tier for o in offers), ['best', 'best'])
        for message in ('Both have at least 16 GB RAM and 512 GB SSD.',
                        'Each has 16 GB of RAM and at least 512 GB of storage.',
                        'All picks come with 512 GB or more.'):
            with self.subTest(message):
                self.assertEqual(unsupported_claims(message, offers, LAPTOP_REQ, ev, SHOPS), [])
        # Stated exactly, or as a minimum the offer does not reach, it is still a claim to check.
        self.assertIn('spec: "512 GB"', unsupported_claims('Both have a 512 GB SSD.', offers, LAPTOP_REQ, ev, SHOPS))
        self.assertTrue(unsupported_claims('Both have at least 2 TB of storage.', offers, LAPTOP_REQ, ev, SHOPS))


class MinimumLimitTests(unittest.TestCase):
    """Review of #608, finding 3: 'at least 512 GB' was met by a card-slot limit or an upgrade ceiling."""

    def one(self, title, request):
        ev = Evidence()
        obs = product_obs(ev, laptop('north', title, '450.00'))
        fin = Final.model_validate(dict(status='offers', request_kind='exact', message='x', question=None,
                                        budget_max_usd=None, offers=[claim(obs.obs_id, variant_id='1')]))
        return check_offers(fin, ev, SHOPS, request), ev

    def test_a_card_limit_or_upgrade_ceiling_does_not_meet_a_minimum(self):
        phone_req = dict(text='I need a new phone with at least 8 GB RAM under $500', mode='delivery',
                         destination='Beirut')
        offers, ev = self.one('Samsung Galaxy A55 8GB 256GB, microSD up to 1TB', phone_req)
        for message in ('It has at least 512 GB of storage.', 'It has 512 GB or more storage.'):
            with self.subTest(message):
                self.assertIn('spec: "512 GB"', unsupported_claims(message, offers, phone_req, ev, SHOPS))
        offers, ev = self.one('Dell Inspiron 15 16GB RAM 512GB SSD (expandable to 2TB)', LAPTOP_REQ)
        self.assertIn('spec: "1 TB"', unsupported_claims('It has at least 1 TB of SSD storage.', offers, LAPTOP_REQ,
                                                         ev, SHOPS))

    def test_the_items_own_larger_capacity_still_meets_a_minimum(self):
        offers, ev = self.one('Dell Inspiron 15 16GB RAM 1TB SSD (expandable to 2TB)', LAPTOP_REQ)
        self.assertEqual(unsupported_claims('It has at least 512 GB of storage.', offers, LAPTOP_REQ, ev, SHOPS), [])


class SlowShopTests(unittest.TestCase):
    """#607 runs: one live shop ('gamma') was SLOW in most runs (for example D02-r1, D04-r2, D06-r2, D07-r2,
    D08-r2) and every later search of the run waited for it again, up to the full live wait (9 s), only to drop it.
    Now a shop that was SLOW is not asked again by the run's later searches, unless a search names it."""

    def setUp(self):
        import time
        from app.scout import catalog
        self.search = ShopSearch(web(), [ALPHA, BETA])
        real, self.asked = self.search._one, []

        def one(shop, *args):
            self.asked.append(shop.shop_id)
            if shop.shop_id == 'beta':
                time.sleep(1.6)   # with a run deadline a search waits at least 1 s
            return real(shop, *args)
        self.search._one = one
        old = catalog.SEARCH_SECONDS
        catalog.SEARCH_SECONDS = 0.2
        self.addCleanup(setattr, catalog, 'SEARCH_SECONDS', old)

    def run_agent(self, second_search):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has the black pair at USD 42.00.',
                   offers=[claim('P1')], question=None, budget_max_usd=None)
        agent = ScoutAgent(ScriptedProvider([step('search', [dict(tool='search', query='sony wh-ch520')]),
                                             step('search again', [second_search]),
                                             step('done', final_=fin)]),
                           web=self.search.web, search=self.search, config=RunConfig(max_turns=5))
        return agent.run(dict(text='New black Sony WH-CH520 delivered to Batroun', mode='delivery',
                              destination='Batroun'))

    def test_a_slow_shop_is_not_asked_again_in_the_same_run(self):
        result = self.run_agent(dict(tool='search', query='wh-ch520 black'))
        self.assertEqual(result.searches[0]['failed'], {'beta': 'SLOW'})
        self.assertEqual(self.asked.count('beta'), 1)
        self.assertEqual((result.searches[1]['shops_asked'], result.searches[1]['failed']), (1, {}))
        self.assertFalse(result.fallback)
        self.assertEqual(result.offers[0].shop_id, 'alpha')
        provider_saw = result.turns[1]['calls'][0]
        self.assertNotIn('shop_ids', provider_saw)   # the record keeps the model's own call

    def test_the_model_is_told_and_a_search_naming_the_shop_asks_it(self):
        result = self.run_agent(dict(tool='search', query='wh-ch520 black', shop_ids=['alpha', 'beta']))
        self.assertEqual(self.asked.count('beta'), 2)
        self.assertEqual(result.searches[1]['shops_asked'], 2)

    def test_the_model_sees_which_shops_were_left_out(self):
        from app.scout import agent as agent_module
        seen = []
        real = agent_module.run_searches

        def spy(tools, calls, slow):
            out = real(tools, calls, slow)
            seen.append([r['result'].get('not_asked_slow') for r in out])
            return out
        agent_module.run_searches = spy
        self.addCleanup(setattr, agent_module, 'run_searches', real)
        self.run_agent(dict(tool='search', query='wh-ch520 black'))
        self.assertEqual(seen, [[None], [['beta']]])


class ToolDeadlineTests(unittest.TestCase):
    """After-608 re-run, D08-r1 (acceptance/scout/development-607/after-608/reports/D08-r1.json at that tag): four parallel
    searches took 31-72 s in their local catalogue lookup, which no deadline stops. The answer call could only start
    at 95 s, the model did not finish, and the run fell back. A turn's tools now stop being waited for at the
    research deadline."""

    class FakeTools:
        def __init__(self, delays):
            self.delays = delays

        def run_one(self, call):
            import time
            time.sleep(self.delays[call['query']])
            return dict(call=call, result=dict(hits=[], query=call['query']))

        def run_many(self, calls):   # pragma: no cover - only without a deadline
            return [self.run_one(c) for c in calls]

    def test_a_call_past_the_deadline_is_reported_and_not_waited_for(self):
        import time
        from app.scout import agent as agent_module
        tools = self.FakeTools({'fast': 0.0, 'stuck': 3.0})
        old = agent_module.TOOL_GRACE_S
        agent_module.TOOL_GRACE_S = 0.1
        self.addCleanup(setattr, agent_module, 'TOOL_GRACE_S', old)
        started = time.monotonic()
        out = agent_module.run_until(tools, [dict(tool='search', query='fast', url=None),
                                             dict(tool='search', query='stuck', url=None)], time.monotonic() + 0.3)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(out[0]['result'], dict(hits=[], query='fast'))
        self.assertEqual(out[1]['result']['error'], 'DEADLINE')
        self.assertEqual(out[1]['call'], dict(tool='search', query='stuck'))   # in call order, as the model sent it

    def test_without_a_deadline_every_call_is_waited_for(self):
        from app.scout import agent as agent_module
        out = agent_module.run_until(self.FakeTools({'a': 0.0}), [dict(tool='search', query='a')], None)
        self.assertEqual(out[0]['result']['query'], 'a')

    def test_a_fallback_keeps_codes_list_of_leads(self):
        """The same run: code's fallback text named the leads ("Apple iPhone 16 128GB ..."); the summary check read
        "128GB" as a spec claim and replaced it with "No suitable offer could be confirmed", dropping the leads."""
        w = web()
        agent = ScoutAgent(ScriptedProvider([step('search', [dict(tool='search', query='sony wh-ch520 64GB')]),
                                             'timeout', 'timeout']),
                           web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=2))
        from app.scout import agent as agent_module
        real = agent_module.fallback_final

        def with_lead(request, evidence, leads=None, *, cause='time'):
            return real(request, evidence.__class__(), [dict(shop='Alpha Shop', title='Sony WH-CH520 64GB edition',
                                                             url='https://alpha.example/products/sony-ch520')],
                        cause=cause)
        agent_module.fallback_final = with_lead
        self.addCleanup(setattr, agent_module, 'fallback_final', real)
        result = agent.run(dict(text='New Sony WH-CH520 headphones', mode='delivery', destination='Batroun'))
        self.assertTrue(result.fallback)
        self.assertIn('Alpha Shop: Sony WH-CH520 64GB edition', result.message)
        self.assertFalse(any(w.startswith(CLAIMS_WARNING) for w in result.warnings), result.warnings)


class AbandonedCallTests(unittest.TestCase):
    """Review of #608, finding 5: a search abandoned at the research deadline kept running after run() returned and
    appended to the returned record's tool_calls and searches, and to the run's evidence."""

    def test_a_late_search_changes_neither_the_returned_record_nor_the_evidence(self):
        import json
        import threading
        import time
        from app.scout import agent as agent_module
        w = web()
        search = ShopSearch(w, [ALPHA, BETA])
        real, finished = search.search, threading.Event()

        def slow_search(query, **kw):
            if 'stuck' in query:
                time.sleep(11.0)   # a slow local catalogue lookup that no deadline stops
                try:
                    return real('sony wh-ch520', **kw)   # its hits would be pre-opened: evidence adds
                finally:
                    finished.set()
            return real(query, **kw)
        search.search = slow_search
        old = agent_module.TOOL_GRACE_S
        agent_module.TOOL_GRACE_S = 0.2
        self.addCleanup(setattr, agent_module, 'TOOL_GRACE_S', old)
        seen = []
        real_closed = agent_module.RunEvidence.add

        def spy(ev, prefix, **kwargs):
            seen.append(ev)
            return real_closed(ev, prefix, **kwargs)
        agent_module.RunEvidence.add = spy
        self.addCleanup(setattr, agent_module.RunEvidence, 'add', real_closed)
        fin = dict(status='no_match', request_kind='exact', message='Nothing confirmed.', offers=[], question=None,
                   budget_max_usd=None)
        agent = ScoutAgent(ScriptedProvider([
            step('search', [dict(tool='search', query='stuck sony'), dict(tool='search', query='nothing here at all')]),
            step('done', final_=fin)]), web=w, search=search, config=RunConfig(max_turns=4, research_until_s=9.0))
        result = agent.run(dict(text='New black Sony WH-CH520', mode='delivery', destination='Batroun'))
        self.assertEqual(result.turns[0]['calls'][0]['error'], 'DEADLINE')
        before = json.dumps(result.public(), default=str)
        evidence = seen[0] if seen else None
        count = len(evidence.all()) if evidence is not None else 0
        self.assertTrue(finished.wait(15))
        time.sleep(0.5)   # the late search's pre-opens run and fail
        self.assertEqual(json.dumps(result.public(), default=str), before)
        if evidence is not None:
            self.assertEqual(len(evidence.all()), count)
            self.assertTrue(evidence.closed)


class FailedReadRecordTests(unittest.TestCase):
    """#607 runs had 1 to 8 failed shop reads a run (RATE_LIMITED, ROBOTS, HTTP_4XX, RESTING), but the record's
    tool-call list holds only timings and codes in completion order, so which page failed could not be told. The
    turn record now keeps each call with its error code."""

    def test_a_failed_read_keeps_its_url_and_code_in_the_turn_record(self):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has the black pair at USD 42.00.',
                   offers=[claim('P1')], question=None, budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([
            step('open two', [dict(tool='open', url='https://alpha.example/products/sony-ch520'),
                              dict(tool='open', url='https://not-a-shop.example/products/x')]),
            step('done', final_=fin)]), web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        result = agent.run(dict(text='New black Sony WH-CH520 delivered to Batroun', mode='delivery',
                                destination='Batroun'))
        calls = result.turns[0]['calls']
        self.assertNotIn('error', calls[0])
        self.assertEqual(calls[1]['url'], 'https://not-a-shop.example/products/x')
        self.assertTrue(calls[1]['error'])
        self.assertEqual(calls[1]['error'], next(c['error'] for c in result.tool_calls if not c['ok']))


if __name__ == '__main__':
    unittest.main()
