"""What Scout does with each buyer message or click (#585 tasks 3.2 and 3.3), offline: a scripted reader, a fake or
scripted search runner and synthetic shops. No paid model, no real shop."""
import json
import time
import unittest
from datetime import datetime, timezone
from decimal import Decimal

import httpx2

from app.scout.agent import CONVERSATION_NOTE, RunConfig, ScoutAgent
from app.scout.catalog import ShopSearch
from app.scout.shops import Shop
from app.scout.web import SafeWeb
from app.scout.conversation import Brief, BriefError, ask, first_search_request
from app.scout.conversation_turn import QUESTIONS, ScoutTurns, merge_offers, question_text
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import ALPHA, BETA, GAMMA, ScriptedProvider, claim, step, web
from tests.test_scout_conversation_reader import Scripted, answer, ch

NOW = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)
READ = datetime(2026, 12, 2, 18, 0, 5, tzinfo=timezone.utc)   # when the synthetic shop answers a re-read
SHOP = Shop('alpha', 'Alpha Shop', 'https://shop.example', platform='shopify', country='LB', city='Beirut',
            currency='USD', provenance='test')


def offer(n, title, price, shop='Alpha Shop', tier='best', condition='new'):
    return dict(tier=tier, shop=shop, shop_id=shop.split()[0].lower(), title=title, variant='Black',
                url=f'https://shop.example/products/p{n}', price=price, currency='USD', in_stock=True,
                condition=condition, identity='exact', identity_reason='same model', complete=True, gaps=[],
                requirements=[], evidence=[])


class Shelf:
    """A synthetic Shopify shop at https://shop.example ('alpha' in a test directory) whose product pages a re-check
    reads (#587 task 4.2). Each product is ``/products/p<n>``; its ``.js`` answer is built by ``put``. Pages in
    ``failing`` answer 500, and every request is recorded. No network."""

    def __init__(self):
        self.products, self.failing, self.seen = {}, set(), []
        self.robots = None     # robots.txt text; None answers 404 (everything allowed)
        self.delay = 0.0       # seconds each product answer takes

    def put(self, n, title, price, *, variant='Black', available=True, condition=None, description='', others=()):
        variants = [dict(id=n * 10 + 1, title=variant, option1=variant, price=int(Decimal(price) * 100),
                         available=available, sku=f'SKU{n}')]
        variants += [dict(id=n * 10 + 2 + i, title=v, option1=v, price=int(Decimal(price) * 100), available=True)
                     for i, v in enumerate(others)]
        options = [dict(name='Color')]
        if condition is not None:
            options.append(dict(name='Condition'))
            for v in variants:
                v['option2'] = condition
                v['title'] = f"{v['title']} / {condition}"
        self.products[f'p{n}'] = dict(id=n, title=title, vendor='Test', type='Audio', options=options,
                                      description=description, variants=variants)
        return self

    def stocking(self, *offers):
        for o in offers:
            self.put(int(o['url'].rsplit('/p', 1)[1]), o['title'], o['price'], variant=o['variant'])
        return self

    def handler(self, request):
        self.seen.append(str(request.url))
        path = request.url.path
        if path == '/robots.txt' and self.robots is not None:
            return httpx2.Response(200, text=self.robots)
        if request.url.host != 'shop.example' or path == '/robots.txt' or path.startswith('/api/'):
            return httpx2.Response(404, text='none')
        if path.startswith('/products/') and path.endswith('.js'):
            if self.delay:
                time.sleep(self.delay)
            handle = path[len('/products/'):-3]
            if handle in self.failing:
                return httpx2.Response(500, text='down')
            if handle in self.products:
                return httpx2.Response(200, json=self.products[handle])
        return httpx2.Response(404, text='not found')

    def access(self):
        web = SafeWeb(transport=httpx2.MockTransport(self.handler), resolver=lambda h, p: ['93.184.216.34'],
                      sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: READ)
        return web, ShopSearch(web, [SHOP])

    def reads(self):
        return [u for u in self.seen if u.endswith('.js')]


class Result:
    def __init__(self, **kw):
        self.kw = kw

    def public(self):
        return dict(dict(run_id='scout-x', status='offers', message='Checked offers below.', offers=[],
                         spend=dict(settled_usd='0.21', uncertain_usd='0'), retailer_requests=7), **self.kw)


class FakeRunner:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.requests, self.on_event = result or Result(), error, [], None

    def run(self, request):
        self.requests.append(json.loads(json.dumps(request)))
        if self.on_event:
            self.on_event(dict(kind='turn', turn=1, at_s=1.0, notes='secret notes'))
        if self.error:
            raise self.error
        return self.result


def conversation(brief=None, offers=None, messages=None):
    return dict(id='c' * 32, brief=(brief or Brief()).to_dict(), offers=offers or {}, messages=messages or [])


def shown(*rows):
    """Cards on screen: o1.. as current options from an earlier search."""
    return {f'o{i}': dict(number=i, state='current', offer=o, read_at='2026-12-02T17:00:00Z')
            for i, o in enumerate(rows, start=1)}


THREE = shown(offer(1, 'Sony WH-CH720N', '110.00'), offer(2, 'JBL Tune 770NC', '95.00'),
              offer(3, 'Samsung Galaxy Buds3', '120.00'))
EARLIER = [dict(turn=1, role='buyer', text='headphones under $130'), dict(turn=1, role='scout', text='Here are three.')]


def default_shelf():
    """The shown cards (and a fourth JBL) still on sale at the prices they were shown with."""
    return Shelf().stocking(*(e['offer'] for e in THREE.values()), offer(4, 'JBL Live 670NC', '99.00'))


def turns(*reader_steps, runner=None, shelf=None, mode='table'):
    """Turns on the one-step table by default: these tests are the table's rows (the fallback). The default mode,
    'steps' since 3 Dec 2026, is tested in tests/test_scout_conversation_steps.py."""
    runner = runner or FakeRunner()
    shelf = shelf or default_shelf()
    t = ScoutTurns(reader_provider=Scripted(*reader_steps), runner_factory=lambda: runner, clock=lambda: NOW,
                   shop_access=shelf.access, mode=mode)
    t.shelf = shelf
    return t, runner


def headphones_under_130():
    b = Brief(subject='headphones', max_usd='130', language='en')
    b.sources['max_usd'] = dict(turn=1, quote='under $130')
    return b


class FirstMessageTests(unittest.TestCase):
    def test_an_exact_model_is_todays_search_on_the_exact_words(self):
        t, runner = turns(answer('need', [ch('exact_model', 'set', 'Sony WH-CH520 black', value_text='Sony WH-CH520')]),
                          runner=FakeRunner(Result(offers=[offer(1, 'Sony WH-CH520', '42.00')])))
        p = t.prepare(conversation(), dict(n=1, text='  Sony WH-CH520 black ', action=None))
        self.assertEqual((p.lane, p.plan.kind), ('search', 'first_search'))
        events = []
        out = p.run(events.append, lambda: False)
        sent = runner.requests[0]
        expected = first_search_request('Sony WH-CH520 black', sent['run_id'])
        self.assertEqual(sent, expected)   # byte for byte today's request: no brief, no conversation
        self.assertEqual((out['messages'][0]['kind'], out['messages'][0]['offers']), ('options', ['o1']))
        self.assertEqual(out['offers']['o1']['state'], 'current')
        self.assertEqual(out['brief']['exact_model'], 'Sony WH-CH520')
        self.assertEqual((out['searched'], out['shop_requests']), (True, 7))
        self.assertEqual(Decimal(out['spend_usd']), Decimal('0.004') + Decimal('0.21'))   # reader + search
        self.assertIn(dict(type='offer', id='o1', entry=out['offers']['o1']), events)   # the API's shape (#584)
        self.assertIn(dict(type='progress', kind='searching'), events)
        from app.scout.conversation_api import _check_event
        self.assertTrue(all(_check_event(e) is not None for e in events))   # none is dropped by the API
        self.assertNotIn('secret notes', json.dumps(events))   # the model's notes never reach the page

    def test_a_broad_request_without_a_budget_gets_codes_budget_question_once(self):
        t, runner = turns(answer('need', [ch('subject', 'set', 'laptop', value_text='laptop')]),
                          answer('reply', [ch('max_usd', 'set', '800$', value_text='800')]))
        p = t.prepare(conversation(), dict(n=1, text='I want a laptop', action=None))
        self.assertEqual((p.lane, p.plan.kind), ('quick', 'ask'))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['budget']['en'])
        self.assertFalse(out['searched'])
        conv = conversation(Brief.from_dict(out['brief']), messages=[dict(turn=1, role='buyer', text='I want a laptop'),
                                                                     out['messages'][0]])
        p2 = t.prepare(conv, dict(n=2, text='800$', action=None))
        self.assertEqual(p2.lane, 'search')
        p2.run(lambda e: None, lambda: False)
        sent = runner.requests[0]
        self.assertEqual((sent['brief']['max_usd'], sent['brief']['subject']), ('800', 'laptop'))
        self.assertIn('under $800', sent['text'])

    def test_a_stated_budget_or_just_show_me_searches_at_once(self):
        t, _ = turns(answer('need', [ch('subject', 'set', 'laptop', value_text='laptop'),
                                     ch('max_usd', 'set', 'under $700', value_text='700')]))
        p = t.prepare(conversation(), dict(n=1, text='laptop under $700', action=None))
        self.assertEqual(p.plan.kind, 'first_search')
        t, _ = turns(answer('show_options', [ch('subject', 'set', 'laptop', value_text='laptop')]))
        self.assertEqual(t.prepare(conversation(), dict(n=1, text='just show me laptops', action=None)).plan.kind,
                         'first_search')

    def test_a_failed_read_on_the_first_message_still_searches_todays_way(self):
        t, runner = turns('invalid_request')
        p = t.prepare(conversation(), dict(n=1, text='Sony WH-CH520', action=None))
        self.assertEqual(p.plan.kind, 'first_search')
        p.run(lambda e: None, lambda: False)
        self.assertNotIn('brief', runner.requests[0])

    def test_an_out_of_scope_first_message_goes_to_todays_scope_gate(self):
        t, _ = turns(answer('out_of_scope'))
        self.assertEqual(t.prepare(conversation(), dict(n=1, text='a fridge please', action=None)).plan.kind, 'first_search')


class LaterMessageTests(unittest.TestCase):
    def conv(self, brief=None, offers=THREE):
        return conversation(brief or headphones_under_130(), offers, EARLIER)

    def test_a_plain_raise_applies_at_once_and_searches_with_the_new_maximum(self):
        """4 Dec 2026 (#610): a raise the buyer states plainly is applied, shown with an undo, and searched."""
        t, runner = turns(answer('need', [ch('max_usd', 'set', 'I can go to $200', value_text='200')]))
        p = t.prepare(self.conv(), dict(n=2, text='I can go to $200', action=None))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual((p.lane, out['brief']['max_usd']), ('search', '200'))
        self.assertEqual(runner.requests[0]['brief']['max_usd'], '200')
        self.assertNotIn('question', [m['kind'] for m in out['messages']])

    def test_a_doubtful_raise_is_asked_with_one_tap_and_yes_searches_with_the_new_maximum(self):
        t, runner = turns(answer('need', [ch('max_usd', 'set', 'I can go to $200', value_text='200')]))
        p = t.prepare(self.conv(), dict(n=2, text='maybe I can go to $200', action=None))
        out = p.run(lambda e: None, lambda: False)
        msg = out['messages'][0]
        self.assertEqual((p.lane, msg['kind'], msg['text']), ('quick', 'question', 'Raise your maximum to $200?'))
        self.assertEqual(out['brief']['max_usd'], '130')
        yes = msg['quick_replies'][0]['action']
        conv = self.conv(Brief.from_dict(out['brief']))
        p2 = t.prepare(conv, dict(n=3, text=None, action=yes))
        self.assertEqual(p2.lane, 'search')
        p2.run(lambda e: None, lambda: False)
        self.assertEqual(runner.requests[0]['brief']['max_usd'], '200')
        no = t.prepare(conv, dict(n=3, text=None, action=msg['quick_replies'][1]['action']))
        self.assertEqual((no.lane, no.plan.brief.max_usd), ('quick', '130'))

    def test_a_tap_on_an_old_question_is_refused(self):
        b = headphones_under_130()
        ask(b, 'used', 1, dict(field='condition', op='set', value='used_ok'))
        t, _ = turns()
        with self.assertRaises(BriefError):
            t.prepare(self.conv(b), dict(n=2, text=None, action=dict(type='answer', question='q9', value='yes')))

    def test_a_rejection_with_cards_left_refines_without_a_search(self):
        t, runner = turns(answer('feedback', [ch('rejected', 'add', 'not the JBL', offer='o2', scope='listing')],
                                 references=['o2']))
        p = t.prepare(self.conv(), dict(n=2, text='not the JBL', action=None))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual((p.lane, out['messages'][0]['kind'], out['messages'][0]['offers']), ('quick', 'options', ['o1', 'o3']))
        self.assertNotIn('JBL', out['messages'][0]['text'])
        self.assertEqual(runner.requests, [])

    def test_a_stricter_maximum_keeps_only_cards_within_it(self):
        t, _ = turns(answer('feedback', [ch('max_usd', 'set', 'under $100', value_text='100')]))
        out = t.prepare(self.conv(), dict(n=2, text='actually under $100', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['offers'], ['o2'])

    def test_when_nothing_is_left_a_search_runs_without_the_rejected_offers(self):
        b = headphones_under_130()
        b.rejected = [{'offer': 'o1', 'scope': 'listing'}, {'offer': 'o3', 'scope': 'listing'}]
        t, runner = turns(answer('feedback', [ch('rejected', 'add', 'not the JBL either', offer='o2', scope='listing')]),
                          runner=FakeRunner(Result(offers=[offer(1, 'Sony WH-CH720N', '110.00'),
                                                           offer(4, 'Anker Soundcore Q20i', '60.00')])))
        p = t.prepare(self.conv(b), dict(n=2, text='not the JBL either', action=None))
        self.assertEqual(p.lane, 'search')
        out = p.run(lambda e: None, lambda: False)
        sent = runner.requests[0]['conversation']
        self.assertEqual({x['url'] for x in sent['excluded']}, {'https://shop.example/products/p1',
                                                                'https://shop.example/products/p2',
                                                                'https://shop.example/products/p3'})
        self.assertEqual(sent['earlier_offers'], [])
        # The Sony came back from the search: code keeps it rejected; the new Anker is card 4.
        self.assertEqual(out['messages'][0]['offers'], ['o4'])
        self.assertEqual((out['offers']['o1']['state'], out['offers']['o4']['state']), ('rejected', 'current'))

    def test_a_later_search_sends_the_list_and_earlier_offers_only_as_leads(self):
        t, runner = turns(answer('need', [ch('requirements', 'add', 'with noise cancelling',
                                             value_text='noise cancelling', hard=True)]))
        t.prepare(self.conv(), dict(n=2, text='with noise cancelling', action=None)).run(lambda e: None, lambda: False)
        sent = runner.requests[0]
        self.assertEqual(sent['brief']['requirements'], [{'text': 'noise cancelling', 'hard': True}])
        self.assertIn('noise cancelling', sent['text'])
        self.assertNotIn('Here are three', sent['text'])   # Scout's words never reach the request
        leads = sent['conversation']['earlier_offers']
        self.assertEqual(len(leads), 3)
        self.assertTrue(all('not evidence' in x['note'] for x in leads))
        self.assertEqual(sent['conversation']['latest_message'], 'with noise cancelling')

    def test_choosing_an_offer_replies_with_its_shop_link_and_no_search(self):
        shelf = default_shelf().put(1, 'Sony WH-CH720N', '105.00')   # the price changed since it was shown
        t, runner = turns(answer('choose', [ch('chosen', 'set', "I'll take the first", offer='o1')], references=['o1']),
                          shelf=shelf)
        out = t.prepare(self.conv(), dict(n=2, text="I'll take the first", action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['brief']['chosen'], 'o1')
        self.assertIn('https://shop.example/products/p1', out['messages'][0]['card']['url'])
        self.assertIn('VAT and delivery not checked', out['messages'][0]['text'])
        self.assertIn('USD 105', out['messages'][0]['text'])   # the price re-read in this turn
        self.assertNotIn('110', out['messages'][0]['text'])    # an earlier price is never restated as current
        self.assertEqual(runner.requests, [])

    def newest_ten_eleven(self):
        offers = dict(THREE)
        for oid in offers:
            offers[oid] = dict(offers[oid], state='earlier')
        newest = shown(*[offer(i, 'x', '1') for i in range(1, 10)], offer(10, 'HP Victus 15', '100.00'),
                       offer(11, 'HP OmniBook 7', '105.00'))
        offers.update(o10=newest['o10'], o11=newest['o11'])
        messages = EARLIER + [dict(turn=2, role='buyer', text='skip Lenovo'),
                              dict(turn=2, role='scout', kind='options', text='HP OmniBook first, then Victus.',
                                   offers=['o10', 'o11'])]
        shelf = default_shelf().put(10, 'HP Victus 15', '100.00').put(11, 'HP OmniBook 7', '105.00')
        return dict(self.conv(), offers=offers, messages=messages), shelf

    def test_an_ordinal_that_disagrees_with_the_readers_card_is_asked_never_overridden(self):
        """#592, V1 turn 5 of the live development run: on a list numbered 10, 11, 12, "The first one it is" was read
        as card 11, the one the model's summary named first. Review of #592 (findings 1-4): code never rewrites the
        reader's card; when code's ordinal disagrees, Scout asks which option the buyer means."""
        conv, shelf = self.newest_ten_eleven()
        t, runner = turns(answer('choose', [ch('chosen', 'set', 'The first one it is', offer='o11')], references=['o11']),
                          shelf=shelf)
        p = t.prepare(conv, dict(n=3, text='The first one it is', action=None))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual((p.plan.kind, out['brief']['chosen']), ('ask', None))
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['reference']['en'])
        self.assertEqual(shelf.reads(), [])   # nothing chosen, nothing re-read
        # The reader named no card: code's ordinal fills it (the newest list's first card).
        t, _ = turns(answer('choose', [], references=[]), shelf=shelf)
        out = t.prepare(conv, dict(n=3, text='The first one it is', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['brief']['chosen'], 'o10')
        # The reader and code agree: the reading stands.
        t, _ = turns(answer('feedback', [ch('rejected', 'add', 'وشيل التاني', offer='o11', scope='listing')],
                            references=['o11']), shelf=shelf)
        p = t.prepare(conv, dict(n=3, text='لا خلص، جديد وبس. وشيل التاني', action=None))
        self.assertEqual(p.plan.brief.rejected, [dict(offer='o11', scope='listing')])
        # They disagree on a rejection: nothing is rejected yet, and a stricter limit in the same message still applies.
        t, _ = turns(answer('feedback', [ch('rejected', 'add', 'وشيل التاني', offer='o10', scope='listing'),
                                         ch('max_usd', 'set', 'تحت ١٠٣', value_text='103')], references=['o10']),
                     shelf=shelf)
        p = t.prepare(conv, dict(n=3, text='وشيل التاني، تحت ١٠٣', action=None))
        self.assertEqual((p.plan.kind, p.plan.brief.rejected, p.plan.brief.max_usd), ('ask', [], '103'))

    def test_the_readers_card_number_rule_is_not_a_doubt(self):
        """Development conversations on the multi-step run (3 Dec): the reader's prompt reads "the second one" as card
        number 2. On a newest list of 10 and 11, its pick (card 2, not on the list) is that rule, not the buyer's
        meaning: the second card of the newest list is chosen, with no question. A pick on the newest list that
        disagrees is still asked."""
        conv, shelf = self.newest_ten_eleven()
        t, _ = turns(answer('choose', [ch('chosen', 'set', 'the second one', offer='o2')], references=['o2']), shelf=shelf)
        p = t.prepare(conv, dict(n=3, text="I'll take the second one", action=None))
        out = p.run(lambda e: None, lambda: False)
        self.assertNotEqual(p.plan.kind, 'ask')
        self.assertEqual(out['brief']['chosen'], 'o11')
        t, _ = turns(answer('choose', [ch('chosen', 'set', 'the second one', offer='o10')], references=['o10']), shelf=shelf)
        self.assertEqual(t.prepare(conv, dict(n=3, text="I'll take the second one", action=None)).plan.kind, 'ask')

    def test_words_that_only_look_like_ordinals_never_move_the_readers_card(self):
        """Review of #592, findings 1-4: "wa7ad tene" (another one), "marra tene" (again), the verb "last", "last
        time", "at last", "second-hand", "first-hand" and "أول مرة" (the first time) were read as positions and moved
        a choice, a like or a rejection to another card."""
        from app.scout.conversation_reader import Reading, interpret
        from app.scout.conversation import Change
        from app.scout.conversation_turn import resolve_ordinals
        newest = ['o10', 'o11', 'o12']
        offers = [dict(id=o, number=int(o[1:]), title=t, price_usd='100', condition='new')
                  for o, t in zip(newest, ('Lenovo IdeaPad 5', 'HP Victus 15', 'Asus Vivobook 16'))]
        cases = [
            ('ma 7abbet l Lenovo, farjine wa7ad tene', 'feedback', ['o10'],
             [Change('rejected', 'add', {'offer': 'o10', 'scope': 'listing'}, 'ma 7abbet l Lenovo')]),
            ('l Asus 7elo, bas farjine yeh tene marra', 'feedback', ['o12'], [Change('liked', 'add', 'o12', 'l Asus 7elo')]),
            ('How long does the battery last on the Lenovo?', 'ask_offers', ['o10'], []),
            ("I don't want the Lenovo, last time I bought from that shop it was fake", 'feedback', ['o10'],
             [Change('rejected', 'add', {'offer': 'o10', 'scope': 'listing'}, "I don't want the Lenovo")]),
            ('I will take the Lenovo, at last a good price', 'choose', ['o10'],
             [Change('chosen', 'set', 'o10', 'I will take the Lenovo')]),
            ('Is a second-hand Lenovo cheaper?', 'ask_offers', ['o10'], []),
            ('I will take the Asus, I want it first-hand', 'choose', ['o12'],
             [Change('chosen', 'set', 'o12', 'I will take the Asus')]),
            ('أول مرة بشتري لابتوب، اللينوفو منيح؟', 'ask_offers', ['o10'], []),
        ]
        for text, intent, refs, changes in cases:
            with self.subTest(text=text):
                r = Reading(intent, refs, None, 'en', changes, False, 'completed')
                self.assertIs(resolve_ordinals(r, text, newest), r)
                tr = interpret(headphones_under_130(), 3, text, offers, resolve_ordinals(r, text, newest))
                self.assertEqual(tr.references, refs)
        # A real ordinal that names another card than the reader's ("the first one I saw" with the Sony liked) is
        # asked, never applied to either card.
        r = Reading('feedback', ['o12'], None, 'en', [Change('liked', 'add', 'o12', 'I like the Asus')], False,
                    'completed')
        asked = resolve_ordinals(r, 'I like the Asus more than the first one I saw', newest)
        self.assertEqual((asked.intent, asked.question, asked.references, asked.changes), ('unclear', 'reference', [], []))

    def test_ordinal_words_in_three_languages(self):
        from app.scout.conversation_reader import Reading
        from app.scout.conversation_turn import ordinal_positions, resolve_ordinals
        for text, want in (('On second thought $800 is the ceiling', []), ('بدي واحد تاني', []), ('eza fi shi tani', []),
                           ('farjine wa7ad tene', []), ('tene marra', []), ('battery last', []), ('last year model', []),
                           ('second hand ok?', []), ('أول مرة', []), ('akher shi', []),
                           ('Compare the first two', [1, 2]), ('l awwal ma badde yeh', [1]), ('الأولى حلوة بس بدي أرخص', [1]),
                           ('ma 3ajabne l tene', [2]), ('shil el tani', [2]), ('وشيل التاني', [2]), ('the last one', [-1]),
                           ('el akher', [-1]), ('الأخير', [-1]), ('the third', [3])):
            with self.subTest(text=text):
                self.assertEqual(ordinal_positions(text), want)
        r = Reading('choose', ['o3'], None, 'en', [], False, 'completed')
        # No third card (weakness 1 after #610): asked, never guessed.
        self.assertEqual(resolve_ordinals(r, 'the third one', ['o1', 'o2']).question, 'reference')
        self.assertIs(resolve_ordinals(r, 'the Samsung', ['o1', 'o2']), r)        # no ordinal: kept
        self.assertEqual(resolve_ordinals(r, 'the last one', ['o1', 'o3']).references, ['o3'])   # agree: kept
        # The reader's o3 is not on the newest list: code's "last" stands (weakness 1 after #610).
        self.assertEqual(resolve_ordinals(r, 'the last one', ['o1', 'o2']).references, ['o2'])
        on_list = Reading('choose', ['o1'], None, 'en', [], False, 'completed')
        self.assertEqual(resolve_ordinals(on_list, 'the last one', ['o1', 'o2']).intent, 'unclear')   # on the list: asked
        both = Reading('ask_offers', [], None, 'en', [], False, 'completed')
        self.assertEqual(resolve_ordinals(both, 'Compare the first two', ['o4', 'o5', 'o6']).references, ['o4', 'o5'])
        need = Reading('need', [], None, 'en', [], False, 'completed')
        self.assertIs(resolve_ordinals(need, 'first, a bigger screen', ['o4']), need)   # names no card: kept

    def test_price_words_and_numbers_name_cards_of_the_newest_list(self):
        """Weakness 1 after #610 (reference understood broke on 3 of 10 cards): "the cheapest of them" was read as a card
        that was not on screen. Code reads price words and card numbers from the newest list's own prices."""
        from app.scout.conversation import Change
        from app.scout.conversation_reader import Reading
        from app.scout.conversation_turn import price_references, resolve_ordinals
        newest = ['o10', 'o11', 'o12']
        numbers = {'o10': 10, 'o11': 11, 'o12': 12, 'o2': 2}
        prices = {'o10': (Decimal('105.00'), 'USD'), 'o11': (Decimal('99.50'), 'USD'), 'o12': (Decimal('120'), 'USD')}

        def read(intent, text, refs=(), changes=()):
            r = Reading(intent, list(refs), None, 'en', list(changes), False, 'completed')
            return resolve_ordinals(r, text, newest, numbers, prices)
        for text, want in (("I'll take the cheapest one", ['o11']), ('the cheapest of them please', ['o11']),
                           ('بدي الأرخص', ['o11']), ('baddi el arkhas', ['o11']), ('arkhas wa7ad', ['o11']),
                           ('the most expensive one', ['o12']), ('الأغلى', ['o12']), ('el a8la', ['o12']),
                           ('number 2', ['o11']), ('option 12', ['o12']), ('#10', ['o10']), ('رقم ٢', ['o11']),
                           ('ra2m 3', ['o12'])):
            with self.subTest(text=text):
                self.assertEqual(read('choose', text).references, want)
        self.assertEqual(read('ask_offers', 'compare the cheapest one and the most expensive one').references,
                         ['o11', 'o12'])
        # A card the reader took from an older list (o2) never stands: code's card replaces it.
        moved = read('feedback', 'skip the cheapest one', ['o2'],
                     [Change('rejected', 'add', {'offer': 'o2', 'scope': 'listing'}, 'skip the cheapest one')])
        self.assertEqual((moved.references, moved.changes[0].value['offer']), (['o11'], 'o11'))
        # A card on the newest list that disagrees is asked, as for ordinals.
        self.assertEqual(read('choose', 'the cheapest one', ['o10']).question, 'reference')
        # Doubts ask, whenever the message is about cards: "the cheaper one" among three, a number not on the list.
        self.assertEqual(read('choose', 'the cheaper one').question, 'reference')
        self.assertEqual(read('choose', 'number 7').question, 'reference')
        self.assertEqual(resolve_ordinals(Reading('choose', [], None, 'en', [], False, 'completed'), 'the cheaper one',
                                          ['o10', 'o11'], numbers, prices).references, ['o11'])
        tie = dict(prices, o12=(Decimal('99.50'), 'USD'))
        self.assertEqual(price_references('the cheapest one', newest, tie), ([], True))
        self.assertEqual(price_references('the cheapest one', newest, dict(prices, o12=None)), ([], True))
        self.assertEqual(price_references('the cheapest one', newest, dict(prices, o12=(Decimal('5'), 'LBP'))), ([], True))
        # Not a reference: a new search for the cheapest of a kind, or a need with nothing named, stays as read.
        for text in ('show me the cheapest laptop with 16GB', 'I want the cheapest model with a stylus'):
            r = Reading('need', [], None, 'en', [], False, 'completed')
            self.assertIs(resolve_ordinals(r, text, newest, numbers, prices), r)

    def test_the_cheapest_of_them_after_two_searches_is_the_newest_lists_cheapest(self):
        """The turn as the page runs it: two lists shown; "the cheapest of them" is chosen from the newest one, even
        when the reader names a card of the older list."""
        conv, shelf = self.newest_ten_eleven()
        t, _ = turns(answer('choose', [ch('chosen', 'set', "I'll take the cheapest of them", offer='o1')],
                            references=['o1']), shelf=shelf)
        out = t.prepare(conv, dict(n=3, text="I'll take the cheapest of them", action=None)).run(lambda e: None,
                                                                                               lambda: False)
        self.assertEqual(out['brief']['chosen'], 'o10')   # HP Victus at 100.00, the newest list's cheapest

    def test_thanks_gets_a_fixed_reply(self):
        t, runner = turns(answer('acknowledge'))
        out = t.prepare(self.conv(), dict(n=2, text='thanks!', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['text'], "You're welcome. Tell me if you want to change anything.")
        self.assertEqual(runner.requests, [])

    def test_a_delivery_or_payment_request_is_declined_by_code(self):
        t, runner = turns(answer('out_of_scope'))
        p = t.prepare(self.conv(), dict(n=2, text='can you deliver it to Zahle and take payment?', action=None))
        self.assertEqual(p.lane, 'quick')
        self.assertEqual(runner.requests, [])
        # #610: the decline keeps the options that still fit named (by number and title, no price read now).
        text = p.run(lambda e: None, lambda: False)['messages'][0]['text']
        self.assertNotIn('Tell me which phone', text)
        self.assertIn('Your options above still fit your list: 1. ', text)
        self.assertNotRegex(text.split('Your options above')[1], r'USD|\$')

    def test_a_decline_with_no_option_still_fitting_names_none(self):
        b = headphones_under_130()
        b.max_usd = '10'   # every card on screen is now over the maximum
        t, _ = turns(answer('out_of_scope'))
        out = t.prepare(self.conv(b), dict(n=2, text='can you deliver it to Zahle?', action=None)).run(
            lambda e: None, lambda: False)
        self.assertNotIn('still fit', out['messages'][0]['text'])

    def test_a_failed_read_leaves_the_list_and_asks_to_try_again(self):
        t, runner = turns('timeout', 'timeout')
        out = t.prepare(self.conv(), dict(n=2, text='cheaper ones?', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual((out['messages'][0]['kind'], out['brief']['max_usd']), ('notice', '130'))
        self.assertEqual(runner.requests, [])

    def test_an_unclear_reference_asks_which_option(self):
        t, _ = turns(answer('unclear', question='reference'))
        out = t.prepare(self.conv(), dict(n=2, text='that one', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['reference']['en'])

    def test_questions_are_written_in_the_buyers_language(self):
        b = Brief(subject='laptop', max_usd='600', language='arabizi')
        ask(b, 'raise_max', 3, dict(field='max_usd', op='set', value='690'))
        self.assertEqual(question_text(b, {}), 'Ballesh el max la 690$?')
        b.language = 'ar'
        self.assertEqual(question_text(b, {}), 'رفّع الحد الأقصى لـ 690$؟')
        for kind, langs in QUESTIONS.items():
            self.assertEqual(set(langs), {'en', 'ar', 'arabizi'}, kind)


class ClickTests(unittest.TestCase):
    def conv(self, brief=None):
        return conversation(brief or headphones_under_130(), THREE, EARLIER)

    def test_reject_click_refines_and_show_options_searches(self):
        t, runner = turns()
        out = t.prepare(self.conv(), dict(n=2, text=None, action=dict(type='reject', offer='o1'))).run(
            lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['offers'], ['o2', 'o3'])
        self.assertEqual(t.prepare(self.conv(), dict(n=2, text=None, action=dict(type='show_options'))).lane, 'search')
        self.assertEqual(runner.requests, [])

    def test_removing_the_maximum_asks_first(self):
        t, _ = turns()
        out = t.prepare(self.conv(), dict(n=2, text=None, action=dict(type='remove_chip', key='max_usd'))).run(
            lambda e: None, lambda: False)
        self.assertEqual((out['brief']['max_usd'], out['messages'][0]['text']), ('130', 'Remove your maximum price?'))

    def test_a_click_on_an_unknown_card_is_refused(self):
        t, _ = turns()
        with self.assertRaises(BriefError):
            t.prepare(self.conv(), dict(n=2, text=None, action=dict(type='like', offer='o9')))


class SearchFailureTests(unittest.TestCase):
    def test_a_search_error_keeps_the_list_and_offers(self):
        t, _ = turns(answer('need', [ch('requirements', 'add', 'with ANC', value_text='ANC', hard=True)]),
                     runner=FakeRunner(error=RuntimeError('boom')))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out = t.prepare(conv, dict(n=2, text='with ANC', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['kind'], 'notice')
        self.assertEqual(out['offers'], THREE)

    def test_stop_before_the_search_runs_nothing(self):
        t, runner = turns(answer('show_options'))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out = t.prepare(conv, dict(n=2, text='show me more', action=None)).run(lambda e: None, lambda: True)
        self.assertEqual((out['searched'], runner.requests), (False, []))

    def test_a_rejected_listing_found_again_with_another_variant_stays_rejected(self):
        b = Brief(rejected=[{'offer': 'o1', 'scope': 'listing'}])
        again = dict(offer(1, 'Sony WH-CH720N', '105.00'), url='https://www.SHOP.example/products/p1/?variant=22&utm=x')
        offers, current = merge_offers(THREE, dict(offers=[again]), b, NOW)
        self.assertEqual(current, [])
        self.assertTrue(all(e['state'] != 'current' for e in offers.values()))

    def test_card_ids_are_stable_across_searches(self):
        offers, current = merge_offers(THREE, dict(offers=[offer(2, 'JBL Tune 770NC', '90.00'),
                                                           offer(7, 'Sony WH-1000XM5', '129.00')]), Brief(), NOW)
        self.assertEqual(current, ['o2', 'o4'])
        self.assertEqual((offers['o1']['state'], offers['o2']['offer']['price'], offers['o4']['number']),
                         ('earlier', '90.00', 4))


class ReviewFindingsTests(unittest.TestCase):
    """Confirmed findings of the adversarial review of the turn module, one test each."""

    def test_a_brand_click_rejects_every_card_of_that_brand(self):
        offers = dict(THREE, o4=dict(number=4, state='current', offer=offer(4, 'JBL Live 670NC', '99.00'),
                                     read_at='2026-12-02T17:00:00Z'))
        t, runner = turns()
        conv = conversation(headphones_under_130(), offers, EARLIER)
        out = t.prepare(conv, dict(n=2, text=None, action=dict(type='reject', offer='o2', scope='brand'))).run(
            lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['offers'], ['o1', 'o3'])
        b = Brief.from_dict(out['brief'])
        self.assertTrue(b.is_rejected('o9', 'JBL Tune 670NC'))
        leads = t.search_request(conversation(b, offers, EARLIER), b, 'more', 'r')['conversation']['earlier_offers']
        self.assertFalse(any('JBL' in x['title'] for x in leads))

    def test_a_rejected_listing_refound_under_a_variant_is_never_a_lead_or_a_choice(self):
        b = headphones_under_130()
        b.rejected = [{'offer': 'o1', 'scope': 'listing'}]
        again = dict(offer(1, 'Sony WH-CH720N', '105.00'), url='https://shop.example/products/p1?variant=22')
        offers, _ = merge_offers(THREE, dict(offers=[again]), b, NOW)
        conv = conversation(b, offers, EARLIER)
        t, _ = turns()
        new_id = [k for k, e in offers.items() if e['offer']['url'].endswith('variant=22')][0]
        leads = t.search_request(conv, b, 'more', 'r')['conversation']['earlier_offers']
        self.assertFalse(any('variant=22' in (x['url'] or '') for x in leads))
        out = t.prepare(conv, dict(n=3, text=None, action=dict(type='choose', offer=new_id))).run(lambda e: None, lambda: False)
        self.assertIsNone(out['brief']['chosen'])
        self.assertIn('not this', out['messages'][0]['text'])

    def test_a_card_rejected_by_words_cannot_be_chosen_typed_or_clicked(self):
        b = headphones_under_130()
        b.rejected = [{'words': 'JBL', 'scope': 'brand'}]
        conv = conversation(b, THREE, EARLIER)
        t, _ = turns(answer('choose', [], references=['o2']))
        typed = t.prepare(conv, dict(n=2, text="ok I'll take number 2", action=None)).run(lambda e: None, lambda: False)
        clicked = turns()[0].prepare(conv, dict(n=2, text=None, action=dict(type='choose', offer='o2'))).run(
            lambda e: None, lambda: False)
        for out in (typed, clicked):
            self.assertIsNone(out['brief']['chosen'])

    def test_model_words_match_however_the_shop_spells_them(self):
        for words, title in (('Sony WH-1000XM5', 'Sony WH1000XM5 Wireless'), ('Galaxy Buds3', 'Samsung Galaxy Buds 3'),
                             ('iPhone 15', 'Apple iPhone15 128GB')):
            self.assertTrue(Brief(rejected=[{'words': words, 'scope': 'model'}]).is_rejected(None, title), title)
        self.assertFalse(Brief(rejected=[{'words': 'iPhone 1', 'scope': 'model'}]).is_rejected(None, 'Apple iPhone 15'))
        self.assertFalse(Brief(rejected=[{'words': 'iPhone 15', 'scope': 'model'}]).is_rejected(None, 'Apple iPhone 16 15W'))

    def test_a_later_search_tells_the_model_the_product_and_its_use(self):
        t, runner = turns(answer('need', [ch('subject', 'set', 'laptop', value_text='laptop'),
                                          ch('use', 'add', 'video editing', value_text='video editing')]),
                          answer('reply', [ch('max_usd', 'set', '800$', value_text='800')]))
        out = t.prepare(conversation(), dict(n=1, text='I want a laptop for video editing', action=None)).run(
            lambda e: None, lambda: False)
        conv = conversation(Brief.from_dict(out['brief']), messages=[dict(turn=1, role='buyer', text='x'), out['messages'][0]])
        t.prepare(conv, dict(n=2, text='800$', action=None)).run(lambda e: None, lambda: False)
        text = runner.requests[0]['text']
        for part in ('laptop', 'video editing', 'under $800'):
            self.assertIn(part, text)

    def test_an_out_of_scope_later_message_gets_codes_reply_without_a_search(self):
        for message in ('فيك توصللي ياها عزحلة بكرا؟', 'fik tewsala 3a zahle bokra?', 'tell me a joke', 'hello how are you'):
            t, runner = turns(answer('out_of_scope'))
            p = t.prepare(conversation(headphones_under_130(), THREE, EARLIER), dict(n=2, text=message, action=None))
            self.assertEqual(p.lane, 'quick', message)
            p.run(lambda e: None, lambda: False)
            self.assertEqual(runner.requests, [], message)

    def test_two_variants_on_one_page_are_two_cards(self):
        black = offer(5, 'Sony WH-CH720N', '110.00')
        white = dict(offer(5, 'Sony WH-CH720N', '112.00', tier='alternative'), variant='White')
        offers, current = merge_offers({}, dict(offers=[black, white]), Brief(), NOW)
        self.assertEqual(current, ['o1', 'o2'])
        self.assertEqual(offers['o1']['offer']['price'], '110.00')

    def test_a_broad_request_with_no_category_gets_the_budget_question(self):
        t, _ = turns(answer('need', [ch('use', 'add', 'for gaming', value_text='gaming')]))
        self.assertEqual(t.prepare(conversation(), dict(n=1, text='I need something for gaming', action=None)).plan.kind, 'ask')

    def test_a_failed_or_unpriced_search_never_counts_as_free(self):
        t, _ = turns(answer('show_options'), runner=FakeRunner(error=TimeoutError()))
        out = t.prepare(conversation(headphones_under_130(), THREE, EARLIER), dict(n=2, text='more', action=None)).run(
            lambda e: None, lambda: False)
        self.assertGreaterEqual(Decimal(out['spend_usd']), Decimal('1.00'))
        t, _ = turns(answer('show_options'), runner=FakeRunner(Result(spend=None)))
        out = t.prepare(conversation(headphones_under_130(), THREE, EARLIER), dict(n=2, text='more', action=None)).run(
            lambda e: None, lambda: False)
        self.assertGreaterEqual(Decimal(out['spend_usd']), Decimal('1.00'))


class AllowanceTests(unittest.TestCase):
    """The API (#584) tells a search what it may spend; every model call's reservation counts against it."""

    def test_reservations_past_the_allowance_are_refused(self):
        from app.scout.conversation_turn import CappedBudget

        class Ledger:
            seconds, held = 30, []

            def reserve_spend(self, amount):
                self.held.append(amount)
                return object()
        inner = Ledger()
        capped = CappedBudget(inner, Decimal('0.50'))
        self.assertIsNotNone(capped.reserve_spend(Decimal('0.30')))
        self.assertIsNone(capped.reserve_spend(Decimal('0.30')))   # 0.60 would pass the allowance
        self.assertIsNotNone(capped.reserve_spend(Decimal('0.20')))
        capped.seconds = 12                                          # the agent sets the hold time on the ledger budget
        self.assertEqual((inner.seconds, inner.held), (12, [Decimal('0.30'), Decimal('0.20')]))
        self.assertIsNone(CappedBudget(None, Decimal('1')).reserve_spend(None))

    def test_a_settled_call_holds_its_real_cost_not_its_worst_case(self):
        """#592, V1 turn 3 of the live development run: a later search with about $0.95 left was cut after a few calls
        whose worst cases (about $0.24 each) filled the allowance, while they had really cost about $0.03 each."""
        from app.scout.conversation_turn import CappedBudget

        class Hold:
            def __init__(self, log):
                self.log = log

            def commit(self, actual):
                self.log.append(('commit', actual))

            def release(self):
                self.log.append(('release',))

        class Ledger:
            def __init__(self):
                self.log = []

            def reserve_spend(self, amount):
                return Hold(self.log)
        inner = Ledger()
        capped = CappedBudget(inner, Decimal('0.95'))
        for _ in range(10):   # ten calls, each reserving $0.24 and costing $0.03: all fit, $0.30 really spent
            hold = capped.reserve_spend(Decimal('0.24'))
            self.assertIsNotNone(hold)
            hold.commit(Decimal('0.03'))
        self.assertEqual(capped._held, Decimal('0.30'))
        self.assertEqual(inner.log[0], ('commit', Decimal('0.03')))   # the ledger still settles every call itself
        # An unknown cost keeps the whole worst case; an unsent call holds nothing; the cap still refuses.
        capped.reserve_spend(Decimal('0.24')).commit(None)
        capped.reserve_spend(Decimal('0.24')).release()
        self.assertEqual(capped._held, Decimal('0.54'))
        three = [capped.reserve_spend(Decimal('0.24')) for _ in range(2)]
        self.assertIsNotNone(three[0])
        self.assertIsNone(three[1])                                     # 0.54 + 0.24 + 0.24 would pass 0.95
        # A cost above the worst case (a provider fault) is not believed: the worst case stays held.
        held = capped._held
        three[0].commit(Decimal('5'))
        self.assertEqual(capped._held, held)

    def test_the_runner_gets_a_capped_budget_and_the_reader_cost_is_reported(self):
        made = []

        class Runner(FakeRunner):
            budget_factory = None

            def run(self, request):
                made.append(self.budget_factory('r1'))
                return super().run(request)
        runner = Runner()
        runner.budget_factory = lambda run_id: (None, None)
        t, _ = turns(answer('show_options'), runner=runner)
        p = t.prepare(conversation(headphones_under_130(), THREE, EARLIER), dict(n=2, text='more', action=None))
        self.assertEqual(p.spend_usd, '0.004')
        p.search_allowance_usd = Decimal('0.40')
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual(made[0][0]._cap, Decimal('0.40'))
        self.assertEqual(Decimal(out['spend_usd']), Decimal('0.004') + Decimal('0.21'))

    def test_a_failed_search_counts_its_whole_allowance(self):
        t, _ = turns(answer('show_options'), runner=FakeRunner(error=TimeoutError()))
        p = t.prepare(conversation(headphones_under_130(), THREE, EARLIER), dict(n=2, text='more', action=None))
        p.search_allowance_usd = Decimal('0.40')
        self.assertEqual(Decimal(p.run(lambda e: None, lambda: False)['spend_usd']), Decimal('0.404'))


class AgentConversationTests(unittest.TestCase):
    """The real tool loop on synthetic shops: a later search sees the conversation and code drops rejected offers."""

    def test_the_model_sees_the_conversation_and_a_rejected_listing_is_left_out(self):
        fin = dict(status='offers', request_kind='exact', message='Alpha Shop has the black pair at USD 42.',
                   offers=[claim('P1')], question=None, budget_max_usd=None)
        provider = ScriptedProvider([
            step('search', [dict(tool='search', query='sony wh-ch520', shop_ids=['alpha'])]),
            step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')]),
            step('done', final_=fin)])
        prompts = []
        original = provider.generate

        def generate(instructions, data, output, *, budget, cancelled=None):
            prompts.append(instructions)
            return original(instructions, data, output, budget=budget, cancelled=cancelled)
        provider.generate = generate
        w = web()
        agent = ScoutAgent(provider, web=w, search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        b = Brief(subject='headphones', exact_model='Sony WH-CH520', language='en')
        t = ScoutTurns(reader_provider=Scripted(), runner_factory=lambda: agent, clock=lambda: NOW)
        conv = conversation(b, shown(dict(offer(1, 'Sony WH-CH520 Wireless Headphones', '42.00'),
                                          url='https://alpha.example/products/sony-ch520')), EARLIER)
        conv['offers']['o1']['state'] = 'earlier'
        b.rejected = [{'offer': 'o1', 'scope': 'listing'}]
        conv['brief'] = b.to_dict()
        request = t.search_request(conv, b, 'show me others', 'scout-test')
        result = agent.run(request)
        self.assertTrue(prompts and all(p.endswith(CONVERSATION_NOTE) for p in prompts))
        self.assertEqual(provider.seen[0]['request']['conversation']['excluded'][0]['url'],
                         'https://alpha.example/products/sony-ch520')
        self.assertEqual([o.url for o in result.offers], [])
        self.assertTrue(any('rejected earlier' in w for w in result.warnings))


class BuyerLinkTests(unittest.TestCase):
    """#658 (Hasan's chat page, gap 1): the conversation passed only best and alternative offers on, so the buyer's own
    link never reached the page. Per the buyer contract it is shown apart, labelled as the buyer's link from a seller
    TechScout has not reviewed, never an option and never a pick; when it was excluded or could not be read, the reply
    says why, in the buyer's language."""
    LINK = 'https://other.example/products/sony-ch520'
    TEXT = f'Is this a good deal? {LINK}'

    def listing(self, tier='buyer_listing', **kw):
        return dict(offer(9, 'Sony WH-CH520', kw.pop('price', '39.00'), shop='Other Seller'), url=self.LINK, tier=tier,
                    outside_directory=True, complete=False, **kw)

    def first(self, *offers_, reader=None, **result):
        t, runner = turns(reader or answer('need', [ch('exact_model', 'set', 'Sony WH-CH520', value_text='Sony WH-CH520')]),
                          runner=FakeRunner(Result(offers=list(offers_), **result)))
        p = t.prepare(conversation(), dict(n=1, text=self.TEXT, action=None))
        return t, runner, p.run(lambda e: None, lambda: False)

    def test_the_buyers_listing_is_shown_apart_and_never_an_option_or_a_pick(self):
        from app.scout.conversation_turn import BUYER_LINK, newest_list, suitable
        _, _, out = self.first(offer(1, 'Sony WH-CH520', '42.00'), self.listing())
        msg = out['messages'][0]
        self.assertEqual((msg['kind'], msg['offers']), ('options', ['o1', 'o2']))
        self.assertEqual((out['offers']['o2']['state'], out['offers']['o2']['offer']['tier']), (BUYER_LINK, 'buyer_listing'))
        b = Brief.from_dict(out['brief'])
        self.assertFalse(suitable(b, 'o2', out['offers']['o2']))
        conv = dict(conversation(b, out['offers']), messages=[dict(msg, turn=1, role='scout')])
        self.assertEqual(newest_list(conv, 2), ['o1'])   # "the first" and "the second" are the options only

    def test_choosing_the_buyers_link_is_never_confirmed_as_a_pick(self):
        from app.scout.conversation_turn import REPLIES
        t, _, out = self.first(offer(1, 'Sony WH-CH520', '42.00'), self.listing())
        conv = dict(conversation(Brief.from_dict(out['brief']), out['offers']), messages=out['messages'])
        reads = len(t.shelf.reads())
        p = t.prepare(conv, dict(n=2, text=None, action=dict(type='choose', offer='o2')))
        later = p.run(lambda e: None, lambda: False)
        self.assertEqual(later['messages'][0]['text'], REPLIES['choose_link']['en'])
        self.assertIsNone(later['brief']['chosen'])
        self.assertNotIn('card', later['messages'][0])
        self.assertEqual(len(t.shelf.reads()), reads)   # nothing is re-read from an unreviewed seller

    def test_an_excluded_link_is_shown_with_why_in_the_buyers_language(self):
        from app.scout.conversation_turn import LINK_EXCLUDED, LINK_REASON
        over = self.listing('rejected', price='150.00', downgrades=['over the stated maximum of USD 100'])
        _, _, out = self.first(offer(1, 'Sony WH-CH520', '42.00'), over)
        msg = out['messages'][0]
        self.assertEqual(msg['offers'], ['o1', 'o2'])
        self.assertIn(LINK_EXCLUDED['en'].format(shop='Other Seller', reason=LINK_REASON['over_max']['en']), msg['text'])
        for lang in ('ar', 'arabizi'):
            b = headphones_under_130()
            b.language = lang
            t, _ = turns(answer('need', [ch('use', 'add', 'gym', value_text='gym')], language=lang),
                         runner=FakeRunner(Result(offers=[offer(4, 'JBL Live 670NC', '99.00'), over])))
            later = t.prepare(conversation(b, THREE, EARLIER), dict(n=2, text=f'w hayda? {self.LINK}', action=None))
            text = later.run(lambda e: None, lambda: False)['messages'][0]['text']
            self.assertIn(LINK_EXCLUDED[lang].format(shop='Other Seller', reason=LINK_REASON['over_max'][lang]), text)

    def test_the_multi_step_run_shows_the_link_apart_too(self):
        from app.scout.conversation_turn import BUYER_LINK
        over = self.listing('rejected', price='150.00', downgrades=['over the stated maximum of USD 100'])
        t, _ = turns(answer('need', [ch('use', 'add', 'gym', value_text='gym')]), mode='hybrid',
                     runner=FakeRunner(Result(offers=[offer(4, 'JBL Live 670NC', '99.00'), over])))
        p = t.prepare(conversation(headphones_under_130(), THREE, EARLIER),
                      dict(n=2, text=f'for the gym, and this one? {self.LINK}', action=None))
        self.assertEqual(p.plan.kind, 'run')
        out = p.run(lambda e: None, lambda: False)
        msg = out['messages'][0]
        link = next(k for k, e in out['offers'].items() if e['offer'].get('url') == self.LINK)
        self.assertEqual((msg['offers'][-1], out['offers'][link]['state']), (link, BUYER_LINK))
        self.assertIn('I read your link (Other Seller), but it is not one of the options', msg['text'])

    def test_a_link_that_could_not_be_read_is_said_once(self):
        from app.scout.language import t as words
        row = dict(url='https://instagram.com/p/x', host='instagram.com', outside_directory=True, status='login',
                   obs=None, error=None)
        line = words('link_login', 'en', host='instagram.com')
        _, _, out = self.first(offer(1, 'Sony WH-CH520', '42.00'), buyer_links=[row])
        self.assertEqual(out['messages'][0]['text'].count(line), 1)
        _, _, out = self.first(offer(1, 'Sony WH-CH520', '42.00'), buyer_links=[row], message=f'Checked.\n{line}')
        self.assertEqual(out['messages'][0]['text'].count(line), 1)   # the search said it already: not twice

    def test_a_link_in_a_later_message_is_read_by_that_search(self):
        t, runner = turns(answer('need', [ch('use', 'add', 'gym', value_text='gym')]))
        t.prepare(conversation(headphones_under_130(), THREE, EARLIER),
                  dict(n=2, text=f'for the gym, like this one {self.LINK}', action=None)).run(lambda e: None,
                                                                                              lambda: False)
        self.assertIn(self.LINK, runner.requests[0]['text'].split('\n'))
        self.assertEqual(runner.requests[0]['brief']['max_usd'], '130')


class HumanTimeTests(unittest.TestCase):
    """#658 (Hasan's go/no-go): replies showed "checked 2026-12-03T11:50:40Z". The buyer reads Beirut time, with the
    day only when it is not today; the data keeps UTC."""

    def test_beirut_time_today_and_another_day(self):
        from app.scout.conversation_words import beirut, clock_text
        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(clock_text('2026-12-03T11:50:40Z', 'en', now), '13:50')        # winter: UTC+2
        self.assertEqual(clock_text('2026-12-02T21:30:00Z', 'en', now), '2 Dec, 23:30')
        self.assertEqual(clock_text('2026-12-02T21:30:00Z', 'ar', now), '2 كانون الأول، 23:30')
        self.assertEqual(clock_text('2026-12-02T21:30:00Z', 'arabizi', now), '2 Dec, 23:30')
        self.assertEqual(clock_text('2026-12-03T22:10:00Z', 'en', now), '4 Dec, 00:10')  # tomorrow in Beirut
        self.assertEqual(clock_text('not a time', 'en', now), '')
        summer = datetime(2026, 7, 1, 9, 0, tzinfo=timezone.utc)
        self.assertEqual(clock_text(summer, 'en', summer), '12:00')                       # summer: UTC+3
        self.assertEqual(beirut(summer).utcoffset().total_seconds(), 3 * 3600)

    def test_the_rule_without_a_tz_database_matches_lebanons_clock_changes(self):
        from unittest import mock
        from app.scout import conversation_words as W
        with mock.patch.dict('sys.modules', {'zoneinfo': None}):
            for when, hours in ((datetime(2026, 3, 28, 21, 59, tzinfo=timezone.utc), 2),   # Sun 29 Mar 2026, 00:00
                                (datetime(2026, 3, 28, 22, 0, tzinfo=timezone.utc), 3),
                                (datetime(2026, 10, 24, 20, 59, tzinfo=timezone.utc), 3),  # Sun 25 Oct 2026, 00:00
                                (datetime(2026, 10, 24, 21, 0, tzinfo=timezone.utc), 2)):
                self.assertEqual(W.beirut(when).utcoffset().total_seconds(), hours * 3600, when)

    def test_no_code_reply_template_carries_a_raw_time(self):
        from app.scout import conversation_answer as ca
        from app.scout.conversation_turn import REPLIES
        for table in (REPLIES, dict(head=ca.HEAD, cards=ca.HEAD_CARDS)):
            for key, words in table.items():
                for lang, text in words.items():
                    self.assertNotIn('{read_at}' if table is REPLIES else '({read_at})', text, (key, lang))


if __name__ == '__main__':
    unittest.main()
