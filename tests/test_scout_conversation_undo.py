"""Undo on every change the list takes, and the "Got it" line (#587 task 4.1b, design revision row 9), offline: a
scripted reader, a fake search runner and the synthetic shop of the turn tests. No paid model, no real shop.

The rule each test pins: an undo restores exactly what that one change replaced; an undo that would loosen the list is
confirmed with one tap (revision row 13), a stricter one applies at once; a change the list no longer holds cannot be
undone."""
import unittest

from app.scout import conversation_undo as cu
from app.scout.conversation import Brief, BriefError
from app.scout.conversation_api import _Refused, _check_action
from app.scout.conversation_store import Conversation
from app.scout.conversation_turn import QUESTIONS
from tests.test_scout import isolate_catalogue_cache as setUpModule  # noqa: F401 - no real catalogue cache (#326)
from tests.test_scout_conversation_reader import answer, ch
from tests.test_scout_conversation_turn import EARLIER, THREE, conversation, default_shelf, headphones_under_130, turns


def after(conv, out, n, buyer='', action=None):
    """The conversation as the API saves it after a turn."""
    msgs = list(conv['messages']) + [dict(turn=n, role='buyer', text=buyer, **({'action': action} if action else {}))]
    msgs += [dict(m, turn=n, role='scout') for m in out['messages']]
    return dict(conv, brief=out['brief'], offers=dict(conv['offers'], **out['offers']), messages=msgs)


def step(t, conv, n, text=None, action=None):
    out = t.prepare(conv, dict(n=n, text=text, action=action)).run(lambda e: None, lambda: False)
    return out, after(conv, out, n, text or '', action)


class RecordTests(unittest.TestCase):
    def test_each_change_is_recorded_with_its_words_and_undo(self):
        before = headphones_under_130()
        now = Brief.from_dict(before.to_dict())
        now.max_usd = '100'
        now.preferences.append('lighter')
        now.rejected.append(dict(offer='o2', scope='listing'))
        recs = cu.changes(before, now, 3, THREE)
        self.assertEqual([r['text'] for r in recs], ['Max $100 (was $130)', 'Wish: lighter', 'Not 2. JBL Tune 770NC'])
        self.assertEqual([r['undo'] for r in recs], [dict(type='undo', change=f'u3.{i}') for i in (1, 2, 3)])

    def test_undo_restores_exactly_what_the_change_replaced(self):
        before = headphones_under_130()
        now = Brief.from_dict(before.to_dict())
        now.max_usd = '100'
        now.sources['max_usd'] = dict(turn=3, quote='under $100')
        rec = cu.changes(before, now, 3)[0]
        back = cu.undo(now, rec, 4)
        self.assertEqual((back.max_usd, back.sources['max_usd']), ('130', dict(turn=1, quote='under $130')))

    def test_a_change_overwritten_later_cannot_be_undone(self):
        before = headphones_under_130()
        now = Brief.from_dict(before.to_dict())
        now.max_usd = '100'
        rec = cu.changes(before, now, 3)[0]
        now.max_usd = '90'
        with self.assertRaises(BriefError):
            cu.undo(now, rec, 4)

    def test_what_loosens(self):
        base = headphones_under_130()
        base.rejected.append(dict(offer='o2', scope='listing'))
        base.requirements.append(dict(text='ANC', hard=True))
        cases = [('higher max', dict(max_usd='200'), True), ('no max', dict(max_usd=None), True),
                 ('lower max', dict(max_usd='100'), False), ('used', dict(condition='used_ok'), True),
                 ('offer back', dict(rejected=[]), True), ('need dropped', dict(requirements=[]), True),
                 ('wish only', dict(preferences=['lighter']), False), ('product dropped', dict(subject=None), True)]
        for name, change, want in cases:
            with self.subTest(name):
                restored = Brief.from_dict(dict(base.to_dict(), **change))
                self.assertEqual(cu.loosens(base, restored), want)

    def test_got_it_names_cards_by_number_and_title_in_the_buyers_language(self):
        # Review of #587, finding 6: never the internal id ("Not o2"), and the fixed words in all three languages.
        b = headphones_under_130()
        b.rejected.append(dict(offer='o2', scope='listing'))
        self.assertEqual(cu.got_it(b, THREE), 'Got it: Headphones · Max $130 · New only · Not 2. JBL Tune 770NC')
        self.assertEqual(cu.got_it(b), 'Got it: Headphones · Max $130 · New only · Not option 2')
        b.language = 'ar'
        self.assertEqual(cu.got_it(b, THREE), 'تمام: سماعات · الحد الأقصى 130$ · جديد بس · مش 2. JBL Tune 770NC')
        b.language = 'arabizi'
        self.assertEqual(cu.got_it(b, THREE), 'Tamem: Headphones · Max 130$ · Jdid bas · Mesh 2. JBL Tune 770NC')
        for got in (cu.got_it(b, THREE), cu.got_it(b)):
            self.assertNotIn('o2', got)

    def test_labels_and_the_undo_question_are_in_the_buyers_language(self):
        b = headphones_under_130()
        b.language = 'ar'
        t, _ = turns()
        conv = conversation(b, THREE, EARLIER)
        out, conv = step(t, conv, 2, action=dict(type='reject', offer='o2'))
        rec = out['messages'][0]['changes'][0]
        self.assertEqual(rec['text'], 'مش 2. JBL Tune 770NC')
        self.assertNotIn('Not ', out['messages'][0]['got_it'])
        out, conv = step(t, conv, 3, action=rec['undo'])
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['undo_change']['ar'].format(change='مش 2. JBL Tune 770NC'))


class TurnTests(unittest.TestCase):
    def test_a_lowered_maximum_is_listed_with_an_undo_that_asks_first(self):
        t, runner = turns(answer('need', [ch('max_usd', 'set', 'under $100', value_text='100')]))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, conv = step(t, conv, 2, text='make it under $100')
        msg = out['messages'][0]
        self.assertEqual([c['text'] for c in msg['changes']], ['Max $100 (was $130)'])
        self.assertEqual(msg['got_it'], 'Got it: Headphones · Max $100 · New only')
        undo = msg['changes'][0]['undo']
        searches = len(runner.requests)
        # Undoing back to $130 lets more offers through: one tap confirms it.
        out, conv = step(t, conv, 3, action=undo)
        q = out['messages'][0]
        self.assertEqual((q['kind'], q['text']), ('question', QUESTIONS['undo_change']['en'].format(
            change='Max $100 (was $130)')))
        self.assertEqual(out['brief']['max_usd'], '100')   # nothing loosened yet
        self.assertEqual(len(runner.requests), searches)
        yes = q['quick_replies'][0]['action']
        p = t.prepare(conv, dict(n=4, text=None, action=yes))
        self.assertEqual((p.lane, p.plan.brief.max_usd), ('search', '130'))
        out = p.run(lambda e: None, lambda: False)
        self.assertEqual([c['text'] for c in out['messages'][0]['changes']], ['Max $130 (was $100)'])

    def test_a_no_keeps_the_list(self):
        t, _ = turns(answer('need', [ch('max_usd', 'set', 'under $100', value_text='100')]), answer('reply'))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, conv = step(t, conv, 2, text='make it under $100')
        out, conv = step(t, conv, 3, action=out['messages'][0]['changes'][0]['undo'])
        out, conv = step(t, conv, 4, text='no')
        self.assertEqual(out['brief']['max_usd'], '100')

    def test_undoing_a_confirmed_raise_is_stricter_and_applies_at_once(self):
        b = headphones_under_130()
        from app.scout.conversation import ask
        ask(b, 'raise_max', 1, dict(field='max_usd', op='set', value='200'))
        t, runner = turns()
        conv = conversation(b, THREE, EARLIER)
        yes = dict(type='answer', question=b.pending.id, value='yes')
        p = t.prepare(conv, dict(n=2, text=None, action=yes))
        out = p.run(lambda e: None, lambda: False)
        conv = after(conv, out, 2, '', yes)
        self.assertEqual(out['messages'][0]['changes'][0]['text'], 'Max $200 (was $130)')
        p = t.prepare(conv, dict(n=3, text=None, action=out['messages'][0]['changes'][0]['undo']))
        self.assertEqual(p.plan.brief.max_usd, '130')   # applied at once: no question
        self.assertNotEqual(p.plan.kind, 'ask')

    def test_undoing_a_rejection_is_confirmed_and_a_typed_yes_applies_it(self):
        t, _ = turns(answer('reply'))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, conv = step(t, conv, 2, action=dict(type='reject', offer='o2'))
        rec = out['messages'][0]['changes'][0]
        self.assertEqual(rec['text'], 'Not 2. JBL Tune 770NC')
        out, conv = step(t, conv, 3, action=rec['undo'])
        self.assertEqual(out['messages'][0]['text'], QUESTIONS['undo_change']['en'].format(change=rec['text']))
        self.assertEqual(out['brief']['rejected'], [dict(offer='o2', scope='listing')])
        p = t.prepare(conv, dict(n=4, text='yes', action=None))
        self.assertEqual(p.plan.brief.rejected, [])

    def test_a_wish_undo_applies_at_once_with_the_got_it_line(self):
        t, runner = turns(answer('need', [ch('preferences', 'add', 'lighter', value_text='lighter')]))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, conv = step(t, conv, 2, text='something lighter')
        rec = next(c for c in out['messages'][0]['changes'] if c['field'] == 'preferences')
        out, conv = step(t, conv, 3, action=rec['undo'])
        self.assertEqual(out['brief']['preferences'], [])
        self.assertTrue(out['messages'][0]['text'].startswith('Undone. Got it:'))

    def test_the_api_refuses_an_undo_the_list_no_longer_holds(self):
        t, _ = turns(answer('need', [ch('max_usd', 'set', 'under $100', value_text='100')]),
                     answer('need', [ch('max_usd', 'set', 'under $90', value_text='90')]))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, conv = step(t, conv, 2, text='make it under $100')
        undo = out['messages'][0]['changes'][0]['undo']
        _, conv = step(t, conv, 3, text='actually under $90')
        stored = Conversation(id='c' * 32, version=3, created_at='2026-12-02T17:00:00Z',
                              updated_at='2026-12-02T18:00:00Z', turn=3, brief=conv['brief'], brief_done=conv['brief'],
                              messages=conv['messages'], offers=conv['offers'])
        with self.assertRaises(_Refused) as e:
            _check_action(stored, undo)
        self.assertEqual(e.exception.status, 422)
        for bad in (dict(type='undo', change='u9.9'), dict(type='undo', change='x'), dict(type='undo')):
            with self.assertRaises(_Refused):
                _check_action(stored, bad)
        # The newest change is still undoable.
        newest = conv['messages'][-1]['changes'][0]['undo']
        self.assertEqual(_check_action(stored, newest), newest)

    def test_a_search_turn_lists_its_changes_too(self):
        t, runner = turns(answer('need', [ch('requirements', 'add', 'with ANC', value_text='ANC', hard=True)]))
        conv = conversation(headphones_under_130(), THREE, EARLIER)
        out, _ = step(t, conv, 2, text='with ANC')
        self.assertTrue(out['searched'])
        self.assertEqual([c['text'] for c in out['messages'][0]['changes']], ['Needs: ANC'])


if __name__ == '__main__':
    unittest.main()
