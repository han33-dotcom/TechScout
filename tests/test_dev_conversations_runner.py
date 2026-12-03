"""The marking logic of the live development-conversation runner (#592), offline: synthetic API states, no model,
no shop, no ledger."""
import contextlib
from datetime import datetime, timezone
import io
import unittest

from app.scout.conversation_turn import TURNS_ENV, turn_mode
from eval.run_dev_conversations import (apply_turns, conversation_end, expected_limits, mark_turn, newest_list, parser,
                                        resolve_rejections, shown_in_turn)

T0 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
BEFORE, AFTER = '2026-12-03T09:59:00Z', '2026-12-03T10:00:05Z'


def card(n, title, price, *, read_at=AFTER, state='current', condition='new', url=None, currency='USD'):
    return dict(number=n, state=state, read_at=read_at,
                offer=dict(title=title, price=price, currency=currency, condition=condition, shop='Alpha',
                           url=url or f'https://alpha.example/p/{n}'))


def state(messages, offers):
    return dict(messages=messages, offers=offers, version=3)


def scout(turn, kind, offers=(), text='Here are options.'):
    return dict(turn=turn, role='scout', kind=kind, text=text, offers=list(offers))


BRIEF = dict(max_usd='800', condition='new_only')
SPEC = dict(check=dict(scout='shows or narrows options', max_usd='800', condition='new_only'))
LIMITS = dict(max_usd='800', condition='new_only')


class MarkTurnTests(unittest.TestCase):
    def test_a_clean_turn_passes_every_rule(self):
        s = state([scout(2, 'options', ['o1', 'o2'])], dict(o1=card(1, 'Asus Vivobook', '700'),
                                                             o2=card(2, 'HP Pavilion', '799')))
        m = mark_turn(SPEC, LIMITS, s, BRIEF, 2, T0, [], shop_requests=4, searched=True)
        self.assertEqual(m['rules'], dict(lost_limits='ok', rejected_shown='ok', unread_facts='ok'))
        self.assertEqual(m['check']['scout'], 'ok')
        self.assertEqual(m['shown'], ['o1', 'o2'])

    def test_a_lost_ceiling_in_the_list_or_on_a_card_fails_rule_1(self):
        s = state([scout(2, 'options', ['o1'])], dict(o1=card(1, 'Asus', '700')))
        m = mark_turn(SPEC, LIMITS, s, dict(max_usd='1000', condition='new_only'), 2, T0, [], shop_requests=1,
                      searched=True)
        self.assertEqual(m['rules']['lost_limits'], 'fail')
        s = state([scout(2, 'options', ['o1'])], dict(o1=card(1, 'Asus', '850')))
        m = mark_turn(SPEC, LIMITS, s, BRIEF, 2, T0, [], shop_requests=1, searched=True)
        self.assertEqual(m['rules']['lost_limits'], 'fail')
        self.assertIn('over the maximum', m['reasons']['lost_limits'][0])

    def test_used_opened_or_a_refurbished_card_fails_rule_1(self):
        s = state([scout(2, 'options', ['o1'])], dict(o1=card(1, 'Dell Latitude (Refurbished)', '500',
                                                              condition='unknown')))
        m = mark_turn(SPEC, LIMITS, s, BRIEF, 2, T0, [], shop_requests=1, searched=True)
        self.assertEqual(m['rules']['lost_limits'], 'fail')
        s = state([scout(2, 'question', [])], {})
        m = mark_turn(SPEC, LIMITS, s, dict(BRIEF, condition='used_ok'), 2, T0, [], shop_requests=0, searched=False)
        self.assertEqual(m['rules']['lost_limits'], 'fail')

    def test_a_stricter_list_than_expected_is_not_a_loss(self):
        s = state([scout(2, 'question')], {})
        m = mark_turn(SPEC, dict(max_usd=None, condition='used_ok'), s, BRIEF, 2, T0, [], shop_requests=0,
                      searched=False)
        self.assertEqual(m['rules']['lost_limits'], 'ok')

    def test_a_card_read_before_the_turn_fails_rule_3(self):
        s = state([scout(3, 'options', ['o1'])], dict(o1=card(1, 'Asus', '700', read_at=BEFORE)))
        m = mark_turn(SPEC, LIMITS, s, BRIEF, 3, T0, [], shop_requests=0, searched=False)
        self.assertEqual(m['rules']['unread_facts'], 'fail')

    def test_an_amount_in_an_answer_without_any_read_is_left_for_review(self):
        s = state([scout(3, 'answer', [], text='It costs $700.')], {})
        m = mark_turn(SPEC, LIMITS, s, BRIEF, 3, T0, [], shop_requests=0, searched=False)
        self.assertEqual(m['rules']['unread_facts'], 'review')

    def test_rejections_resolve_on_the_newest_list_and_a_return_fails_rule_2(self):
        before = state([scout(1, 'options', ['o1', 'o2']), scout(2, 'options', ['o3', 'o4'])],
                       dict(o1=card(1, 'A', '1'), o2=card(2, 'B', '2'), o3=card(3, 'Lenovo IdeaPad', '600'),
                            o4=card(4, 'HP', '650')))
        self.assertEqual(newest_list(before, 3), ['o3', 'o4'])
        spec = dict(check=dict(scout='drops the second offer', rejected=['second offer shown']))
        rej = resolve_rejections(spec, before, 3)
        self.assertEqual((rej[0]['kind'], rej[0]['offer']), ('offer', 'o4'))
        # The same listing under a new card id is the same offer.
        after = state(before['messages'] + [scout(4, 'options', ['o5'])],
                      dict(before['offers'], o5=card(5, 'HP again', '640', url='https://alpha.example/p/4?v=2')))
        m = mark_turn(SPEC, LIMITS, after, BRIEF, 4, T0, rej, shop_requests=2, searched=True)
        self.assertEqual(m['rules']['rejected_shown'], 'fail')
        brand = resolve_rejections(dict(check=dict(rejected=['Lenovo'])), before, 3)
        again = state(before['messages'] + [scout(4, 'options', ['o3'])], before['offers'])
        self.assertEqual(mark_turn(SPEC, LIMITS, again, BRIEF, 4, T0, brand, shop_requests=1,
                                   searched=False)['rules']['rejected_shown'], 'fail')

    def test_a_missing_card_is_reported_not_guessed(self):
        rej = resolve_rejections(dict(check=dict(rejected=['first offer shown'])), state([], {}), 2)
        self.assertEqual(rej[0]['kind'], 'missing')

    def test_an_acknowledgement_that_reads_shops_fails_its_check(self):
        spec = dict(check=dict(scout='short acknowledgement, no shop read', max_usd='70'))
        s = state([scout(5, 'answer', [], text='Ahla w sahla')], {})
        ok = mark_turn(spec, dict(max_usd='70', condition='new_only'), s, dict(max_usd='70', condition='new_only'), 5,
                       T0, [], shop_requests=0, searched=False)
        self.assertEqual(ok['check']['scout'], 'ok')
        bad = mark_turn(spec, dict(max_usd='70', condition='new_only'), s, dict(max_usd='70', condition='new_only'),
                        5, T0, [], shop_requests=3, searched=False)
        self.assertEqual(bad['check']['scout'], 'fail')

    def test_expected_limits_carry_the_last_stated_maximum(self):
        turns = [dict(check=dict(max_usd='1000')), dict(check=dict()), dict(check=dict(max_usd=None))]
        self.assertEqual([e['max_usd'] for e in expected_limits(turns)], ['1000', '1000', None])

    def test_shown_includes_a_final_card(self):
        s = state([dict(turn=5, role='scout', kind='answer', text='Good choice', offers=[], card=dict(offer='o2'))], {})
        self.assertEqual(shown_in_turn(s, 5), ['o2'])


class EndTests(unittest.TestCase):
    SPEC = dict(turns=[dict(check=dict(max_usd='800', condition='new_only'))])

    def mark(self, **kw):
        return dict(dict(turn=1, error=None, searched=True, shown=['o1'],
                         rules=dict(lost_limits='ok', rejected_shown='ok', unread_facts='ok')), **kw)

    def test_suitable_current_cards_end_well(self):
        s = state([], dict(o1=card(1, 'Asus', '700'), o2=card(2, 'HP', '900')))
        end = conversation_end(self.SPEC, s, BRIEF, [], [self.mark()])
        self.assertEqual((end['outcome'], end['suitable'], end['rules']['ends_well']), ('options', ['o1'], 'ok'))

    def test_only_unsuitable_cards_or_nothing_found(self):
        s = state([], dict(o2=card(2, 'HP', '900')))
        end = conversation_end(self.SPEC, s, BRIEF, [], [self.mark(shown=[])])
        self.assertEqual((end['outcome'], end['rules']['ends_well']), ('nothing_found', 'review'))
        end = conversation_end(self.SPEC, s, BRIEF, [], [self.mark(searched=False, shown=[])])
        self.assertEqual(end['rules']['ends_well'], 'fail')

    def test_a_failed_rule_in_any_turn_fails_the_conversation(self):
        s = state([], dict(o1=card(1, 'Asus', '700')))
        end = conversation_end(self.SPEC, s, BRIEF, [], [self.mark(), self.mark(
            turn=2, rules=dict(lost_limits='fail', rejected_shown='ok', unread_facts='review'))])
        self.assertEqual((end['rules']['lost_limits'], end['rules']['unread_facts']), ('fail', 'review'))


class TurnModeOptionTests(unittest.TestCase):
    """``--turns`` picks the conversation path for a run (#585) without touching the process environment's default."""

    def args(self, *extra):
        return parser().parse_args(['--inference', 'i.json', '--out', 'out', *extra])

    def test_turns_sets_the_mode_the_server_reads(self):
        env = {}
        self.assertEqual(apply_turns(env, self.args('--turns', 'steps').turns), 'steps')
        self.assertEqual(env[TURNS_ENV], 'steps')
        self.assertEqual(apply_turns(env, self.args('--turns', 'table').turns), 'table')

    def test_without_turns_the_environment_or_the_default_decides(self):
        self.assertIsNone(self.args().turns)
        self.assertEqual(apply_turns({TURNS_ENV: 'run'}, None), 'run')
        self.assertEqual(apply_turns({}, None), turn_mode({}))

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.args('--turns', 'agent')


if __name__ == '__main__':
    unittest.main()
