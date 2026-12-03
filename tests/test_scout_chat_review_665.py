"""Fixes after the review of the hosted chat on 3 Dec 2026 (#665): the ledger connections of a long-running page, what
a failed turn counts and says, a first message that is a link, replies that code shortens instead of replacing, the
chat's own text, offers a search excluded, the scope notice for a laptop's graphics card and the order of confirmed-new
offers. Offline: scripted models, synthetic shops, a fake ledger; no paid model, no real shop, no database."""
from decimal import Decimal
import logging
import unittest
from unittest import mock

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError

from app.scout import __main__ as cli
from app.scout import conversation_api as api
from app.scout import scope
from app.scout.agent import RunConfig, ScoutAgent, deterministic_message, salvaged, unsupported_amounts
from app.scout.claims import shop_namer, unsupported_claims
from app.scout.catalog import ShopSearch
from app.scout.conversation import Brief
from app.scout.conversation_turn import (BUYER_LINK, QUESTIONS, REPLIES, CappedBudget, ScoutTurns, TurnStopped,
                                         chat_text, excluded_cards, failed_spend, mark_search_message)
from app.scout.evidence import Evidence
from app.scout.verify import check_offers, currency_amounts, stated_new_first
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout import (ALPHA, BETA, GAMMA, REQ, SHOPS, ScriptedProvider, claim, final, make_product,
                              product_obs, step, web)
from tests.test_scout_conversation_api import ApiCase, Step
from tests.test_scout_conversation_reader import Scripted, answer
from tests.test_scout_conversation_turn import (EARLIER, NOW, THREE, FakeRunner, Result, conversation,
                                                headphones_under_130, offer, turns)

OPEN = step('open', [dict(tool='open', url='https://alpha.example/products/sony-ch520')])
NL = chr(10)


# ------------------------------------------------------------------------------------------------- the ledger
class FakeEngine:
    def __init__(self, dialect='sqlite'):
        self.dialect = mock.Mock()
        self.dialect.name = dialect
        self.disposed = 0

    def dispose(self):
        self.disposed += 1


class FakeLedger:
    def __init__(self, failures=0):
        self.storage = mock.Mock(engine=FakeEngine())
        self.failures, self.opened = failures, []

    def open_job(self, job_id, kind):
        if self.failures:
            self.failures -= 1
            cause = Exception('too many connections for role "ledger_demo"')
            cause.sqlstate = getattr(self, 'sqlstate', '53300')
            raise OperationalError('SELECT 1', {}, cause)
        self.opened.append((job_id, kind))
        return mock.Mock(run_id=job_id)


class SharedLedgerTests(unittest.TestCase):
    """One ledger (one connection pool) per process: a new one per search and per message left its connections open
    until Python's cycle collector ran, and the hosted page's ledger login allows 10."""

    def setUp(self):
        cli._LEDGERS.clear()
        self.addCleanup(cli._LEDGERS.clear)
        self.env = mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_URL': 'postgresql+psycopg://x/y',
                                                  'TECHSCOUT_ACCOUNTING_PROJECT': 'techscout'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_every_job_uses_the_same_ledger(self):
        made = []
        with mock.patch('app.accounting.Ledger.configured', side_effect=lambda: made.append(FakeLedger()) or made[-1]):
            for run_id in ('reader-c1-1', 'scout-conv-1', 'reader-c1-2', 'scout-conv-2'):
                budget, job = cli.ledger_budget(run_id)
                self.assertEqual(job.run_id, run_id)
        self.assertEqual(len(made), 1)
        self.assertEqual([j for j, _ in made[0].opened], ['reader-c1-1', 'scout-conv-1', 'reader-c1-2', 'scout-conv-2'])
        self.assertEqual({k for _, k in made[0].opened}, {'buyer'})

    def test_other_settings_get_their_own_ledger_and_the_old_pool_is_closed(self):
        made = []
        with mock.patch('app.accounting.Ledger.configured', side_effect=lambda: made.append(FakeLedger()) or made[-1]):
            first = cli.shared_ledger()
            self.assertIs(cli.shared_ledger(), first)
            with mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_PROJECT': 'another'}):
                second = cli.shared_ledger()
        self.assertIsNot(second, first)
        self.assertEqual((first.storage.engine.disposed, second.storage.engine.disposed), (1, 0))

    def test_a_refused_connection_is_tried_once_more(self):
        ledger = FakeLedger(failures=1)
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            _, job = cli.ledger_budget('scout-conv-9')
        self.assertEqual((job.run_id, ledger.opened), ('scout-conv-9', [('scout-conv-9', 'buyer')]))
        # The pool is kept: a connection another lane holds would be left open with a pool that was thrown away.
        self.assertEqual(ledger.storage.engine.disposed, 0)

    def test_a_lock_timeout_is_not_waited_for_twice(self):
        ledger = FakeLedger(failures=1)
        ledger.sqlstate = cli.LOCK_NOT_AVAILABLE
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            with self.assertRaises(OperationalError):
                cli.ledger_budget('scout-conv-9')
        self.assertEqual((ledger.failures, ledger.opened), (0, []))   # one try, no second one

    def test_without_ledger_settings_nothing_is_kept(self):
        with mock.patch.dict('os.environ', {'TECHSCOUT_ACCOUNTING_URL': '', 'TECHSCOUT_ACCOUNTING_PROJECT': ''}):
            with mock.patch('app.accounting.Ledger.configured', side_effect=[FakeLedger(), FakeLedger()]) as made:
                self.assertIsNot(cli.shared_ledger(), cli.shared_ledger())
        self.assertEqual((made.call_count, cli._LEDGERS), (2, {}))

    def test_a_second_refusal_is_the_callers(self):
        ledger = FakeLedger(failures=2)
        with mock.patch('app.accounting.Ledger.configured', return_value=ledger):
            with self.assertRaises(OperationalError):
                cli.ledger_budget('scout-conv-9')
        self.assertEqual(ledger.opened, [])

    def test_each_new_postgres_connection_gets_a_lock_timeout(self):
        engine = create_engine('postgresql+psycopg://user@localhost:1/none')   # never connected
        cli._lock_timeout(engine)
        cli._lock_timeout(engine)   # registered once
        self.assertTrue(event.contains(engine, 'connect', cli.set_lock_timeout))
        lite = create_engine('sqlite://')
        cli._lock_timeout(lite)
        self.assertFalse(event.contains(lite, 'connect', cli.set_lock_timeout))
        connection = mock.Mock()
        cli.set_lock_timeout(connection)
        connection.cursor.return_value.execute.assert_called_once_with("SET lock_timeout = '30s'")
        connection.commit.assert_called_once()   # a setting made in a rolled-back transaction is undone


# ------------------------------------------------------------------------------------- what a failed turn counts
class Reservation:
    def __init__(self, log):
        self.log = log

    def commit(self, actual):
        self.log.append(('commit', actual))

    def release(self):
        self.log.append(('release',))


class Budget:
    def __init__(self):
        self.log = []

    def reserve_spend(self, amount):
        return Reservation(self.log)


class BudgetRunner(FakeRunner):
    """A search runner with a ledger budget: ``calls`` are (reserved, settled) pairs made before it raises."""

    def __init__(self, calls=(), opens=True):
        super().__init__(error=RuntimeError('boom'))
        self.calls, self.opens = calls, opens
        self.budget_factory = lambda run_id: (Budget(), None)

    def run(self, request):
        if self.opens:
            budget, _ = self.budget_factory(request['run_id'])
            for reserved, settled in self.calls:
                held = budget.reserve_spend(Decimal(reserved))
                if settled is not None:
                    held.commit(Decimal(settled))
        return super().run(request)


class FailedSpendTests(unittest.TestCase):
    def failed(self, runner):
        t, _ = turns(answer('need', []), runner=runner)
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        with self.assertLogs('app.scout.conversation_turn', level='ERROR') as logs:
            out = t.prepare(conv, dict(n=2, text='show me others', action=None)).run(lambda e: None, lambda: False)
        self.assertIn('Traceback', logs.output[0])   # why it failed is in the server log (#665)
        self.assertIn('boom', logs.output[0])
        return out

    def test_a_search_that_failed_before_any_call_counts_only_the_reader(self):
        """3 Dec 2026: a search that failed when it opened its ledger job, before any model call, counted its whole
        USD 1.00 allowance."""
        for runner in (BudgetRunner(opens=False), BudgetRunner()):
            out = self.failed(runner)
            self.assertEqual(Decimal(out['spend_usd']), Decimal('0.004'))   # the scripted reader's call
            self.assertEqual((out['messages'][0]['kind'], out['messages'][0]['retry']), ('notice', 'list'))
            self.assertEqual(out['messages'][0]['text'], REPLIES['search_failed']['en'])
            self.assertEqual(out['offers'], THREE)

    def test_settled_calls_count_at_their_cost_and_an_open_one_at_its_worst_case(self):
        out = self.failed(BudgetRunner(calls=[('0.29', '0.02'), ('0.29', None)]))
        self.assertEqual(Decimal(out['spend_usd']), Decimal('0.004') + Decimal('0.02') + Decimal('0.29'))

    def test_a_runner_without_a_ledger_budget_still_counts_its_whole_allowance(self):
        out = self.failed(FakeRunner(error=RuntimeError('boom')))
        self.assertEqual(Decimal(out['spend_usd']), Decimal('0.004') + Decimal('1.00'))

    def test_failed_spend(self):
        cap = Decimal('1.00')
        self.assertEqual(failed_spend(None, cap), cap)
        self.assertEqual(failed_spend([], cap), Decimal('0'))
        a, b = CappedBudget(None, cap), CappedBudget(None, cap)
        a.reserve_spend(Decimal('0.29')).commit(Decimal('0.03'))
        b.reserve_spend(Decimal('0.29'))
        self.assertEqual(failed_spend([a, b], cap), Decimal('0.32'))
        self.assertEqual(failed_spend([a, b], Decimal('0.25')), Decimal('0.25'))   # never more than the allowance

    def test_a_reader_whose_ledger_job_cannot_be_opened_cost_nothing(self):
        def refuse(run_id):
            raise OperationalError('SELECT 1', {}, Exception('too many connections'))
        t = ScoutTurns(reader_provider=Scripted(answer('need', [])), runner_factory=FakeRunner, reader_budget=refuse,
                       clock=lambda: NOW)
        with self.assertLogs('app.scout.conversation_turn', level='ERROR') as logs:
            with self.assertRaises(TurnStopped) as raised:
                t.prepare(conversation(), dict(n=1, text='a phone', action=None))
        self.assertEqual(raised.exception.spend_usd, '0')
        self.assertEqual(api._dec(raised.exception.spend_usd), Decimal('0'))   # the API settles the turn at this
        self.assertIn('too many connections', logs.output[0])

    def test_a_reader_call_that_raised_after_it_was_sent_counts_its_hold(self):
        """Found in review: a database error after the call was sent left no usage, and the turn counted nothing."""
        class Raises:
            def generate(self, instructions, data, output, *, budget, cancelled=None, timeout_seconds=None,
                         effort=None):
                budget.reserve_spend(Decimal('0.1395'))   # reserved and sent; then the ledger write fails
                raise OperationalError('UPDATE', {}, Exception('canceling statement due to lock timeout'))
        t = ScoutTurns(reader_provider=Raises(), runner_factory=FakeRunner, reader_budget=lambda run_id: Budget(),
                       clock=lambda: NOW)
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out = t.prepare(conv, dict(n=2, text='the first one', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(Decimal(out['spend_usd']), Decimal('0.2790'))   # two attempts, each held at its worst case
        self.assertEqual(out['messages'][0]['kind'], 'notice')

    def test_a_later_message_the_reader_cannot_read_can_be_sent_again(self):
        t, _ = turns('timeout', 'timeout')
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out = t.prepare(conv, dict(n=2, text='the first one', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual((out['messages'][0]['kind'], out['messages'][0].get('retry')), ('notice', True))


class ApiFailureTests(ApiCase):
    """The same through the conversation API: what the conversation's limits count, what the server log says and what
    the page is told."""

    def test_a_turn_that_failed_before_any_paid_call_counts_nothing_and_can_be_sent_again(self):
        self.runner.add(Step(prepare_error=TurnStopped('the ledger could not be reached', spend=Decimal('0'))))
        with self.assertLogs('app.scout.conversation_api', level='WARNING') as logs:
            cid, key = self.start()
            s = self.wait(cid, key)
        c = self.stored(cid).counters
        self.assertEqual((c['spend_settled_usd'], c['spend_uncertain_usd']), ('0', '0'))
        self.assertEqual(s['limits']['spend_left_usd'], '1.50')
        last = s['messages'][-1]
        self.assertEqual((last['kind'], last['text'], last['retry'], last['lang']),
                         ('notice', api.READER_FAILED, True, 'en'))
        log = ' | '.join(logs.output)
        self.assertIn('prepare failed: TurnStopped: the ledger could not be reached', log)
        self.assertIn('Traceback', log)

    def test_a_failure_of_unknown_cost_still_counts_its_whole_reservation(self):
        self.runner.add(Step(prepare_error=RuntimeError('reader down')))
        with self.assertLogs('app.scout.conversation_api', level='WARNING'):
            cid, key = self.start()
            self.wait(cid, key)
        self.assertEqual(self.stored(cid).counters['spend_uncertain_usd'], '0.3')

    def test_a_failed_search_is_logged_with_its_cause_and_can_be_sent_again(self):
        self.runner.add(Step('search', run_error=RuntimeError('shops down')))
        with self.assertLogs('app.scout.conversation_api', level='WARNING') as logs:
            cid, key = self.start()
            s = self.wait(cid, key)
        self.assertEqual((s['messages'][-1]['text'], s['messages'][-1]['retry']), (api.SEARCH_FAILED, True))
        self.assertIn('run failed: RuntimeError: shops down', ' | '.join(logs.output))

    def test_the_state_names_the_language_and_whether_a_model_was_named(self):
        brief = Brief(exact_model='Samsung Galaxy S25 256GB', language='arabizi').to_dict()
        self.runner.add(Step(brief=brief))
        cid, key = self.start('baddi Samsung Galaxy S25 256GB')
        s = self.wait(cid, key)
        self.assertEqual((s['language'], s['named_model']), ('arabizi', True))


class SameOrderTests(unittest.TestCase):
    """A question about the cards on screen that brings the same cards back keeps their order."""

    def conv(self):
        return dict(offers={k: dict(state='current', number=i) for i, k in enumerate(('o1', 'o2', 'o3'), 1)},
                    messages=[dict(turn=1, role='buyer', text='earbuds'),
                              dict(turn=1, role='scout', kind='options', text='Here.', offers=['o1', 'o2', 'o3'])])

    def plan(self, intent):
        return mock.Mock(turn=2, reading=dict(intent=intent))

    def test_the_same_cards_keep_their_order_after_a_question(self):
        from app.scout.conversation_steps import same_order
        self.assertEqual(same_order(self.conv(), self.plan('ask_offers'), ['o3', 'o1', 'o2'], None), ['o1', 'o2', 'o3'])

    def test_other_cards_a_wish_or_another_kind_of_message_take_the_new_order(self):
        from app.scout.conversation_steps import same_order
        new = ['o3', 'o1', 'o2']
        self.assertEqual(same_order(self.conv(), self.plan('ask_offers'), ['o3', 'o1', 'o4'], None), ['o3', 'o1', 'o4'])
        self.assertEqual(same_order(self.conv(), self.plan('ask_offers'), ['o3', 'o1'], None), ['o3', 'o1'])
        self.assertEqual(same_order(self.conv(), self.plan('ask_offers'), new, 'Lightest first.'), new)
        self.assertEqual(same_order(self.conv(), self.plan('feedback'), new, None), new)
        self.assertEqual(same_order(self.conv(), mock.Mock(turn=2, reading=None), new, None), new)


class RecentStatusTests(ApiCase):
    def test_recent_says_running_only_while_this_server_runs_the_turn(self):
        gate = self.gate()
        self.runner.add(Step(gate=gate))
        cid, key = self.start()
        self.until(lambda: self.client.get('/api/conversations').json()[0]['status'] in ('queued', 'running'))
        gate.set()
        self.wait(cid, key)
        self.assertEqual(self.client.get('/api/conversations').json()[0]['status'], 'idle')
        # A file left "running" by a restart is not shown as running: no turn of it is running here.
        stale = [dict(id='f' * 32, updated_at='2026-12-03T09:00:00Z', status='running', first='a phone', turn=1)]
        with mock.patch.object(self.service.store, 'recent', return_value=stale):
            self.assertEqual(self.client.get('/api/conversations').json()[0]['status'], 'interrupted')


class HealthRouteTests(ApiCase):
    def test_the_page_tells_its_memory_and_nothing_else(self):
        r = self.client.get('/api/health')
        self.assertEqual((r.status_code, r.json()), (200, dict(memory=None)))   # a laptop has no container counters


class ApiNoticeTests(unittest.TestCase):
    def test_the_log_line_names_the_error_without_a_login(self):
        exc = OperationalError('SELECT 1', {}, Exception(
            'connection to postgresql://demo:s3cret@db.example/ledger failed: too many connections'))
        line = api.why(exc)
        self.assertTrue(line.startswith('OperationalError: '))
        self.assertIn('too many connections', line)
        self.assertNotIn('s3cret', line)
        self.assertLessEqual(len(line), 330)
        self.assertEqual(api.why(RuntimeError()), 'RuntimeError')

    def test_only_a_failed_turn_can_be_sent_again(self):
        self.assertEqual(api.RETRY_NOTICES, {api.READER_FAILED, api.QUICK_FAILED, api.SEARCH_FAILED})
        for other in (api.STOPPED, api.MONEY_USED, api.DAY_USED, api.SEARCHES_USED, api.BUSY):
            self.assertNotIn(other, api.RETRY_NOTICES)


# ---------------------------------------------------------------------------------------------- the first message
class FirstMessageTests(unittest.TestCase):
    LINK = 'is this a good price? https://alpha.example/products/sony-ch520?variant=11'

    def test_a_link_with_a_question_is_searched_not_asked_about(self):
        """3 Dec 2026: the reader read it as unclear and Scout asked "Which option do you mean?" with no option on
        screen."""
        for reading in (answer('unclear', question='reference'), answer('unclear'), answer('ask_offers')):
            t, _ = turns(reading)
            p = t.prepare(conversation(), dict(n=1, text=self.LINK, action=None))
            self.assertEqual((p.lane, p.plan.kind, p.plan.text), ('search', 'first_search', self.LINK))

    def test_a_link_does_not_skip_the_question_about_the_buyers_money(self):
        for question in ('currency', 'max_usd'):
            t, _ = turns(answer('unclear', question=question))
            p = t.prepare(conversation(), dict(n=1, text='is this ok for 500000? https://alpha.example/products/x',
                                               action=None))
            self.assertEqual((p.lane, p.plan.kind), ('quick', 'ask'), question)

    def test_an_unclear_first_message_is_never_asked_which_option(self):
        t, _ = turns(answer('unclear', question='reference'))
        p = t.prepare(conversation(), dict(n=1, text='that one', action=None))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual((p.plan.kind, out['messages'][0]['text']), ('ask', QUESTIONS['clarify']['en']))

    def test_with_cards_on_screen_the_reference_question_stays(self):
        t, _ = turns(answer('unclear', question='reference'))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out = t.prepare(conv, dict(n=2, text='that one', action=None)).run(lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['reference']['en'])

    def test_every_scout_message_names_its_language(self):
        b = headphones_under_130()
        b.language = 'arabizi'
        t, _ = turns(answer('unclear', language='arabizi'))
        out = t.prepare(conversation(b, THREE, EARLIER), dict(n=2, text='shu?', action=None)).run(
            lambda e: None, lambda: False)
        self.assertEqual(out['messages'][0]['lang'], 'arabizi')


# ------------------------------------------------------------------------------------- summaries: amounts, salvage
class AmountTests(unittest.TestCase):
    def offers(self, *prices):
        ev = Evidence()
        obs = []
        for i, price in enumerate(prices):
            p = make_product(price=price)
            p.url = f'https://alpha.example/products/x{i}'
            obs.append(product_obs(ev, p))
        return check_offers(final([claim(o.obs_id) for o in obs]), ev, SHOPS, dict(REQ, text='a phone around $150'))

    def test_how_far_a_card_lies_from_the_buyers_figure_needs_a_word_that_says_which_way(self):
        offers, req = self.offers('155.82'), dict(REQ, text='a phone around $150')
        for text in ('It is $5.82 over your budget.', 'USD 5.82 more than you wanted to spend.',
                     'Se3ro USD 155.82, ya3ne USD 5.82 aktar men budget-ak.', 'سعره 155.82$ أي 5.82$ أكثر من ميزانيتك.',
                     'Aghla bi $5.82 3an el $150.', 'ya3ne $5.82 fo2 l budget taba3ak',
                     'Se3ro $155.82, ya3ne $5.82 zeyde 3an el $150.', 'ya3ne $5.82 ziyade'):
            self.assertEqual(unsupported_amounts(text, offers, req), [], text)
        for text in ('Delivery is $5.82.', 'It is $7 over your budget.',
                     'It is $5.82 under your budget.',            # the card is over it, not under
                     'Wireless charger included, worth $5.82.',   # "less" inside "wireless" is not a comparison
                     'The Plus model is $5.82.', 'It is $5.82, see the cards below.'):
            self.assertTrue(unsupported_amounts(text, offers, req), text)

    def test_under_the_figure_reads_the_other_way(self):
        offers, req = self.offers('140.00'), dict(REQ, text='a phone, max $150')
        self.assertEqual(unsupported_amounts('It is $10 under your maximum.', offers, req), [])
        self.assertEqual(unsupported_amounts('Ar5as b $10 men el max.', offers, req), [])
        self.assertTrue(unsupported_amounts('It is $10 over your maximum.', offers, req))
        self.assertTrue(unsupported_amounts('Delivery is USD 10 extra.', offers, req))

    def test_the_rule_between_two_cards_is_as_it_was(self):
        offers, req = self.offers('140.00', '155.00'), dict(REQ, text='a phone')
        self.assertEqual(unsupported_amounts('The second is $15 cheaper.', offers, req), [])
        self.assertTrue(unsupported_amounts('Delivery is $15.', offers, req))


class SalvageTests(unittest.TestCase):
    START = 'Take the Sony at Alpha Shop, the black pair with the long battery and the carrying pouch.'

    def test_sentences_that_fail_are_left_out_and_the_rest_is_checked_again(self):
        bad = lambda text: '99 kg' in text   # noqa: E731
        named = lambda text: 'Shop' in text   # noqa: E731
        message = self.START + ' It weighs 99 kg.' + NL + 'Alpha Shop also lists the white pair, which is in stock.'
        self.assertEqual(salvaged(message, bad, named),
                         (self.START + NL + 'Alpha Shop also lists the white pair, which is in stock.', 1))
        self.assertEqual(salvaged('It weighs 99 kg.', bad, named), (None, 0))            # nothing left
        self.assertEqual(salvaged('Fine. Also fine.', bad, named), (None, 0))            # nothing to leave out
        # No sentence fails alone but the whole does (three picks named across sentences): not salvaged.
        self.assertEqual(salvaged(self.START + ' Two.', lambda text: text.count('.') > 1, named), (None, 0))

    def test_a_sentence_that_leans_on_one_left_out_goes_with_it(self):
        """Found in review: with "Beta Store's pair is brand new." left out, "It costs USD 39.00." read as Alpha Shop's
        price. After a sentence is left out, the next ones are kept only from the first that names a shop itself."""
        bad = lambda text: 'brand new' in text   # noqa: E731
        named = lambda text: 'Shop' in text or 'Store' in text   # noqa: E731
        text, n = salvaged(self.START + " Beta Store's pair is brand new. It costs USD 39.00.", bad, named)
        self.assertEqual((text, n), (self.START, 2))
        # A new line does not make a sentence stand on its own; one that names a shop does.
        text, n = salvaged(self.START + NL + "Beta Store's pair is brand new." + NL + 'It is in stock.' + NL
                           + 'Gamma Store has the white one in stock. It is the cheapest of the three.', bad, named)
        self.assertEqual((text, n), (self.START + NL + 'Gamma Store has the white one in stock. It is the cheapest '
                                     'of the three.', 2))

    def test_after_a_sentence_is_left_out_an_amount_needs_its_own_shop(self):
        """Found in review, second round: "Beta Store's pair is brand new. Alpha Shop's costs more. It costs USD 30."
        kept the last two, and USD 30.00 (Beta Store's) read as Alpha Shop's. The amount check ties no amount to a
        shop, so once a sentence is gone, a later one with an amount is kept only when it names its own shop."""
        bad = lambda text: 'brand new' in text   # noqa: E731
        named = lambda text: 'Shop' in text or 'Store' in text   # noqa: E731
        amount = lambda text: 'USD' in text   # noqa: E731
        message = (self.START + " Beta Store's pair is brand new. Alpha Shop's costs more. It costs USD 30.00. "
                   'Alpha Shop asks USD 42.00 for it.')
        text, n = salvaged(message, bad, named, amount)
        self.assertEqual((text, n), (self.START + " Alpha Shop's costs more. Alpha Shop asks USD 42.00 for it.", 2))
        # Before anything is left out, a sentence with an amount stays where the model put it.
        fine = self.START + ' It costs USD 42.00. It weighs 99 kg.'
        self.assertEqual(salvaged(fine, lambda text: '99 kg' in text, named, amount),
                         (self.START + ' It costs USD 42.00.', 1))

    def test_too_little_left_is_not_a_reply(self):
        bad = lambda text: 'USD 38' in text   # noqa: E731
        named = lambda text: 'Store' in text   # noqa: E731
        self.assertEqual(salvaged('Which one? Beta Store has the pair for USD 38.00 with a pouch. It is brand new.', bad,
                                  named), (None, 0))
        long_bad = 'Beta Store has the pair for USD 38.00. ' * 8
        self.assertEqual(salvaged(self.START + ' ' + long_bad, bad, named), (None, 0))   # under a third is left

    def test_with_real_checks_a_price_or_condition_never_moves_to_another_shop(self):
        ev = Evidence()
        other = make_product(title='Sony WH-CH520 Wireless Headphones', price='39.00', shop='beta',
                             options={'Color': 'Black'})
        other.shop_name = 'Beta Store'
        beta = product_obs(ev, other)
        alpha = product_obs(ev, make_product(price='42.00'))
        fin = final([claim(beta.obs_id, condition='unknown', condition_quote=None), claim(alpha.obs_id)])
        req = dict(REQ, text='black Sony WH-CH520')
        offers = check_offers(fin, ev, SHOPS, req, scope='listed')
        self.assertEqual({(o.shop, o.condition) for o in offers}, {('Alpha Shop', 'new'), ('Beta Store', 'unknown')})

        def has_problem(text):
            return bool(unsupported_amounts(text, offers, req, ev)
                        or unsupported_claims(text, offers, req, ev, SHOPS, status='offers'))
        names = shop_namer(offers, SHOPS)
        for message in ("Alpha Shop lists the black pair. Beta Store's pair is brand new. It costs USD 39.00.",
                        'Beta Store has the pair for USD 38.00. It is brand new and in stock.',
                        'Beta Store has it for USD 38.00. It is an exact match and the cheapest.',
                        '- Alpha Shop: USD 42.00, brand new' + NL + '- Beta Store: USD 39.00, brand new' + NL
                        + 'Both are in stock.'):
            kept, _ = salvaged(message, has_problem, names, lambda text: bool(currency_amounts(text)))
            for leaked in ('It costs USD 39.00', 'It is brand new', 'It is an exact match', 'Both are in stock'):
                self.assertNotIn(leaked, kept or '', message)
        again = "Beta Store's pair is brand new. Alpha Shop's costs more. It costs USD 39.00."
        self.assertEqual(salvaged(again, has_problem, names, lambda text: bool(currency_amounts(text))), (None, 0))

    def run_agent(self, message, keep):
        fin = dict(status='offers', request_kind='exact', message=message, offers=[claim('P1')], question=None,
                   budget_max_usd=None)
        w = web()
        agent = ScoutAgent(ScriptedProvider([OPEN, step('done', final_=fin)]), web=w,
                           search=ShopSearch(w, [ALPHA, BETA, GAMMA]), config=RunConfig(max_turns=5))
        agent.keep_confirmed_sentences = keep
        return agent.run(dict(REQ))

    MESSAGE = ('Alpha Shop has the black pair at USD 42.00, in stock, with the long battery you asked about. '
               'A carrying pouch costs USD 7 more.')

    def test_the_chat_keeps_the_confirmed_sentences(self):
        result = self.run_agent(self.MESSAGE, keep=True)
        self.assertIn('Alpha Shop has the black pair at USD 42.00, in stock', result.message)
        self.assertNotIn('USD 7', result.message)
        self.assertIn("I left out a part I couldn't confirm on the shop pages.", result.message)
        self.assertEqual((result.parts['replaced'], result.parts['shortened']), (False, 1))
        self.assertTrue(any('not verified' in w for w in result.warnings))      # what was wrong stays on record
        self.assertTrue(any('shortened' in w for w in result.warnings))
        self.assertEqual(unsupported_amounts(result.message, result.offers, REQ), [])

    def test_a_single_search_still_replaces_the_summary(self):
        result = self.run_agent(self.MESSAGE, keep=False)
        self.assertNotIn('Alpha Shop has the black pair at USD 42.00, in stock', result.message)
        self.assertEqual((result.parts['replaced'], result.parts['shortened']), (True, 0))
        self.assertIn(result.parts['summary'], result.message)
        self.assertEqual(result.parts['brief'], "I couldn't confirm my written answer on the shop pages, so I left it "
                                                'out. The cards show what I checked.')
        self.assertEqual(result.public()['parts'], result.parts)

    def test_a_summary_with_nothing_to_keep_is_replaced_in_the_chat_too(self):
        result = self.run_agent('Best deal: USD 1 at Alpha Shop!', keep=True)
        self.assertTrue(result.parts['replaced'])
        self.assertNotIn('USD 1 ', result.message)

    def test_the_brief_replacement_keeps_what_no_card_shows(self):
        ev = Evidence()
        a = product_obs(ev, make_product(price='42.00'))
        gone = product_obs(ev, make_product(title='Sony WH-CH520 Wireless Headphones', price='40.00', available=False,
                                            shop='beta'))
        fin = final([claim(a.obs_id), claim(gone.obs_id)])
        offers = check_offers(fin, ev, SHOPS, REQ)
        full, brief = deterministic_message(fin, offers), deterministic_message(fin, offers, brief=True)
        self.assertIn('42.00', full)
        self.assertNotIn('42.00', brief)                            # the offer in stock: its card shows it
        self.assertIn('Checked but out of stock', brief)            # no card shows this one
        self.assertIn('40.00', brief)


# --------------------------------------------------------------------------------------------- the chat's own text
PARTS = dict(summary='Top picks for your needs (up to three):\n- Alpha Shop: Sony - USD 42.00. Why: meets wireless',
             replaced=True, shortened=0, brief='(brief)',
             catalogue=dict(live='Searched live: no fresh catalogue for Beta Store.',
                            older='Searched in an older catalogue (no fresh one, and the shop has no live search): '
                                  'Gamma.'))


def public(**kw):
    message = '\n'.join([PARTS['summary'], "I couldn't verify these are new; the shop doesn't say: Alpha Shop.",
                         'Prices are the listed prices, before VAT and delivery.', PARTS['catalogue']['live'],
                         PARTS['catalogue']['older'], "TechScout doesn't arrange delivery."])
    return dict(dict(message=message, parts=dict(PARTS)), **kw)


class ChatTextTests(unittest.TestCase):
    def test_the_coverage_lines_are_for_the_team_not_the_buyer(self):
        text = chat_text(public(parts=dict(PARTS, replaced=False)), True)
        self.assertNotIn('catalogue', text)
        self.assertEqual(text.split('\n')[-3:], ["I couldn't verify these are new; the shop doesn't say: Alpha Shop.",
                                                 'Prices are the listed prices, before VAT and delivery.',
                                                 "TechScout doesn't arrange delivery."])
        self.assertIn('Top picks', text)   # the model's own summary stays

    def test_a_replaced_summary_is_not_listed_again_above_its_cards(self):
        text = chat_text(public(), True)
        self.assertTrue(text.startswith('(brief)\n'))
        self.assertNotIn('Top picks', text)
        self.assertIn("the shop doesn't say: Alpha Shop", text)   # code's own lines stay

    def test_a_coverage_line_inside_a_sentence_of_the_reply_is_left_alone(self):
        live = PARTS['catalogue']['live']
        said = 'I read this on the page: ' + live + ' That is all.'
        text = chat_text(dict(message=said + NL + live, parts=dict(PARTS, replaced=False, summary=said)), True)
        self.assertEqual(text, said)

    def test_without_cards_the_replacement_is_the_answer(self):
        self.assertIn('Top picks', chat_text(public(), False))

    def test_a_result_without_parts_is_shown_as_it_is(self):
        self.assertEqual(chat_text(dict(message='As it is.\nSearched live: no fresh catalogue for X.'), True),
                         'As it is.\nSearched live: no fresh catalogue for X.')
        self.assertEqual(chat_text(dict(), True), '')

    def test_a_search_in_the_chat_shows_its_text_this_way(self):
        found = offer(5, 'Sony WH-1000XM5', '129.00')
        runner = FakeRunner(Result(offers=[found], **public()))
        t, _ = turns(answer('need', []), runner=runner)
        out = t.prepare(conversation(headphones_under_130(), THREE, EARLIER),
                        dict(n=2, text='something with ANC', action=None)).run(lambda e: None, lambda: False)
        text = out['messages'][0]['text']
        self.assertTrue(text.startswith('(brief)'))
        self.assertNotIn('catalogue', text)
        self.assertTrue(runner.keep_confirmed_sentences)   # the chat asks the search to keep confirmed sentences


class ExcludedTests(unittest.TestCase):
    def rows(self):
        far = dict(offer(7, 'Samsung Galaxy S25 FE', '640.00', tier='rejected'), identity='near',
                   downgrades=['does not meet: Galaxy S25'])
        dear = dict(offer(8, 'Samsung Galaxy S25 256GB', '850.00', tier='rejected'),
                    downgrades=['over the stated maximum of USD 650'])
        gone = dict(offer(9, 'Samsung Galaxy S25 256GB Blue', '640.00', tier='unavailable'), in_stock=False)
        used = dict(offer(10, 'Samsung Galaxy S25 256GB used', '500.00', tier='rejected', condition='used'))
        return far, dear, gone, used

    def test_excluded_offers_are_named_with_why(self):
        from app.scout.conversation_turn import merge_offers
        far, dear, gone, used = self.rows()
        pub = dict(offers=[far, dear, gone, used])
        offers, shown = merge_offers({}, pub, Brief(exact_model='Samsung Galaxy S25 256GB', max_usd='650'), NOW)
        self.assertEqual(shown, [])
        got = excluded_cards(offers, pub)
        self.assertEqual([x['why'] for x in got], ['different', 'over_max', 'out_of_stock'])   # at most three
        self.assertEqual([offers[x['offer']]['offer']['title'] for x in got],
                         ['Samsung Galaxy S25 FE', 'Samsung Galaxy S25 256GB', 'Samsung Galaxy S25 256GB Blue'])
        self.assertEqual(excluded_cards(offers, dict(offers=[used]))[0]['why'], 'not_new')
        # The list's own maximum also says so, when the checker gave another reason (out of stock, over the maximum).
        dear_and_gone = dict(gone, title='Samsung Galaxy S25 256GB Black', price='850.00', url=gone['url'] + '?v=2')
        offers2, _ = merge_offers({}, dict(offers=[dear_and_gone]), Brief(), NOW)
        self.assertEqual(excluded_cards(offers2, dict(offers=[dear_and_gone]), '650')[0]['why'], 'over_max')
        self.assertEqual(excluded_cards(offers2, dict(offers=[dear_and_gone]))[0]['why'], 'out_of_stock')
        self.assertEqual(excluded_cards(offers2, dict(offers=[dear_and_gone]), 'lots')[0]['why'], 'out_of_stock')

    def test_a_fact_from_the_page_comes_before_the_models_verdict(self):
        """Found in review: a used pair of the model asked for was listed as "a different model", because a listing no
        model reviewed gets the verdict "similar" by default."""
        from app.scout.conversation_turn import merge_offers
        used_near = dict(offer(11, 'Sony WH-CH520 (Used)', '30.00', tier='rejected', condition='used'), identity='near')
        dear_near = dict(offer(12, 'Sony WH-CH520 Blue', '90.00', tier='rejected'), identity='near',
                         downgrades=['over the stated maximum of USD 60'])
        only_near = dict(offer(13, 'Sony WH-CH520 White', '40.00', tier='rejected'), identity='near')
        pub = dict(offers=[used_near, dear_near, only_near])
        offers, _ = merge_offers({}, pub, Brief(), NOW)
        self.assertEqual([x['why'] for x in excluded_cards(offers, pub)], ['not_new', 'over_max', 'other'])

    def test_never_a_card_the_buyer_rejected_the_buyers_link_or_one_without_a_page(self):
        from app.scout.conversation_turn import merge_offers
        far, dear, gone, _ = self.rows()
        outside = dict(dear, title='From my link', url='https://elsewhere.example/p/1', outside_directory=True)
        no_page = dict(gone, title='No page', url=None)
        pub = dict(offers=[far, dear, outside, no_page])
        offers, _ = merge_offers({}, pub, Brief(), NOW)
        by_title = {e['offer']['title']: oid for oid, e in offers.items()}
        offers[by_title['Samsung Galaxy S25 FE']]['state'] = 'rejected'          # the buyer said "not this one"
        offers[by_title['Samsung Galaxy S25 256GB']]['state'] = BUYER_LINK
        self.assertEqual(excluded_cards(offers, pub), [])

    def test_the_message_says_what_the_page_needs(self):
        from app.scout.conversation_turn import merge_offers
        far, dear, _, _ = self.rows()
        pub = dict(offers=[far, dear])
        offers, _ = merge_offers({}, pub, Brief(), NOW)
        message = dict(text='x')
        mark_search_message(message, pub, offers, [], True)
        self.assertEqual([x['why'] for x in message['excluded']], ['different', 'over_max'])
        self.assertNotIn('retry', message)
        shown = dict(text='x')
        mark_search_message(shown, pub, offers, ['o1'], True)        # with options shown, nothing more is listed
        self.assertNotIn('excluded', shown)
        late = dict(text='x')
        mark_search_message(late, dict(pub, fallback=True), offers, [], True)
        self.assertEqual(late['retry'], 'list')                      # out of time: the buyer may try again
        self.assertNotIn('excluded', late)                           # no model reviewed these: no reasons to give
        asking = dict(text='x')
        mark_search_message(asking, pub, offers, [], False)          # a question shows no offers
        self.assertNotIn('excluded', asking)


# ------------------------------------------------------------------------------------------- scope and card order
class ScopeTests(unittest.TestCase):
    def test_a_laptops_graphics_card_is_not_a_pc_part_request(self):
        """3 Dec 2026: "new laptop ... must have 32GB RAM and an RTX graphics card" got the notice that TechScout
        doesn't cover desktop computers and PC parts."""
        for text in ('new laptop for mechanical engineering, SolidWorks, must have 32GB RAM and an RTX graphics card, '
                     'up to $1400', 'laptop with a good gpu under 1000', 'بدي لابتوب مع كرت شاشة قوي',
                     'monitor for my gaming pc'):
            gate = scope.classify(text)
            self.assertEqual((gate.covered, gate.excluded), (True, []), text)

    def test_alone_it_is_still_outside_the_five_categories(self):
        for text in ('I need a graphics card RTX 4060', 'best gpu for my desktop', 'بدي كرت شاشة',
                     'gaming pc with rtx 4070'):
            gate = scope.classify(text)
            self.assertEqual((gate.excluded, gate.answer_now), (['desktops'], True), text)
        self.assertTrue(scope.classify('بدي شاشة 27 انش').covered)   # a screen is still a monitor


class NewFirstTests(unittest.TestCase):
    """For a buyer whose own words ask for new, the picks whose page says new come first; which offers are picks does
    not change (review: a plain new-first sort of the checker demoted cheaper offers to alternatives)."""

    def checked(self, text):
        ev = Evidence()
        unknown = product_obs(ev, make_product(title='Sony WH-CH520 Wireless Headphones', price='39.00', shop='beta',
                                               options={'Color': 'Black'}))
        new = product_obs(ev, make_product(price='42.00'))
        fin = final([claim(unknown.obs_id, condition='unknown', condition_quote=None), claim(new.obs_id)])
        request = dict(REQ, text=text)
        return check_offers(fin, ev, SHOPS, request, scope='listed'), request

    def test_the_checker_still_orders_by_price(self):
        offers, _ = self.checked('New black Sony WH-CH520')
        self.assertEqual([o.price for o in offers if o.tier == 'best'], [Decimal('39.00'), Decimal('42.00')])

    def test_a_buyer_who_asked_for_new_sees_the_offer_marked_new_first(self):
        """3 Dec 2026: a "new laptop" request showed the offer of unstated condition as card 1 and the reply's pick,
        the one marked new, as card 2."""
        for text in ('New black Sony WH-CH520', 'black Sony WH-CH520, brand new', 'baddi Sony WH-CH520 jdid'):
            offers, request = self.checked(text)
            ordered = stated_new_first(offers, request)
            self.assertEqual([(o.condition, o.price) for o in ordered if o.tier == 'best'],
                             [('new', Decimal('42.00')), ('unknown', Decimal('39.00'))], text)
            self.assertEqual(sorted(map(id, ordered)), sorted(map(id, offers)))   # the same offers, none added or lost

    def test_without_the_word_or_with_used_accepted_price_decides(self):
        for text in ('black Sony WH-CH520', 'New black Sony WH-CH520, used is fine'):
            offers, request = self.checked(text)
            self.assertEqual([o.price for o in stated_new_first(offers, request) if o.tier == 'best'],
                             [Decimal('39.00'), Decimal('42.00')], text)

    def test_only_the_picks_change_places(self):
        offers, request = self.checked('New black Sony WH-CH520')
        offers[0].tier = 'alternative'   # the cheaper one of unstated condition is not a pick
        self.assertEqual([o.price for o in stated_new_first(offers, request)], [Decimal('39.00'), Decimal('42.00')])


class MemoryStatusTests(unittest.TestCase):
    """The team console's server status names the container's memory, so memory during a search can be read on the
    server without AWS access (#593 task 6.3)."""

    def folder(self, files):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, text in files.items():
            path = Path(tmp.name) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='ascii')
        return Path(tmp.name)

    def test_the_containers_own_counters_in_megabytes(self):
        from app.scout.server import memory_status
        mb = 2**20
        v2 = self.folder({'memory.current': f'{405 * mb}\n', 'memory.peak': f'{916 * mb}\n',
                          'memory.max': f'{1500 * mb}\n'})
        self.assertEqual(memory_status(v2), dict(now_mb=405, peak_mb=916, limit_mb=1500))
        v1 = self.folder({'memory/memory.usage_in_bytes': str(300 * mb), 'memory/memory.max_usage_in_bytes':
                          str(700 * mb), 'memory/memory.limit_in_bytes': str(2**62)})
        self.assertEqual(memory_status(v1), dict(now_mb=300, peak_mb=700, limit_mb=None))   # no cap
        uncapped = self.folder({'memory.current': str(10 * mb), 'memory.max': 'max\n'})
        self.assertEqual(memory_status(uncapped), dict(now_mb=10, peak_mb=None, limit_mb=None))

    def test_a_laptop_has_no_such_counters(self):
        from app.scout.server import memory_status
        self.assertIsNone(memory_status(self.folder({})))


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    unittest.main()
