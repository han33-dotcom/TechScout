"""Offline tests for the chat on the scout page (app/scout/page.py, #590), switched on by TECHSCOUT_CONVERSATION.

The page's two scripts run in Node on the stand-in document of test_scout_page, against a made-up server that answers in
the shape of docs/conversation-design.md section 8. No network, no shops, no model.
"""
import json
import re
import os
import shutil
import subprocess
import sys
import unittest

from app.scout import page as page_module
from app.scout.conversation_api import switched_on
from app.scout.page import SEARCH_PAGE, TALK_SCRIPT, TALK_STYLE, conversation_on, conversation_page
from tests.test_scout_page import DOM, offer

NODE = shutil.which('node')
TALK_PAGE = conversation_page(SEARCH_PAGE)

# The parts of a document the chat needs beyond the single search, and a server that records every call.
MORE = r"""
Object.assign(El.prototype,{replaceWith(n){const p=this.parent;n.parent=p;p.kids[p.kids.indexOf(this)]=n},
 remove(){const p=this.parent;if(p)p.kids.splice(p.kids.indexOf(this),1)},focus(){},
 all(f){return (f(this)?[this]:[]).concat(...this.kids.map(k=>k.all?k.all(f):[]))}});
El.prototype.appendChild=function(k){k.parent=this;this.kids.push(k);return k};
El.prototype.offsetTop=0;
const calls=[],answers_=[];let timers=[];
globalThis.setTimeout=f=>{timers.push(f);return timers.length};
globalThis.fetch=async(u,o)=>{o=o||{};calls.push({u,method:o.method||'GET',body:o.body?JSON.parse(o.body):null,key:(o.headers||{})['X-Conversation-Key']||null});
 const k=(o.method||'GET')+' '+u,a=srv[k];const v=typeof a==='function'?a(o.body?JSON.parse(o.body):null):a;
 if(v==='down')throw new Error('down');if(!v)return {ok:false,status:404,json:async()=>({})};
 const [status,j]=Array.isArray(v)&&typeof v[0]==='number'?v:[200,v];
 return {ok:status<300,status,json:async()=>JSON.parse(JSON.stringify(j))}};
const srv={'GET /api/saved':[],'GET /api/conversations':[]};
const say=async(t,f)=>{const home=!$('view-home').hidden&&f!=='f2';$(home?'text':'reply').value=t;$(home?'f':'f2').handlers.submit({preventDefault(){}});for(let i=0;i<60;i++)await null};
const wait=async()=>{const t=timers;timers=[];for(const f of t)await f();for(let i=0;i<60;i++)await null};
const btn=(text,root)=>($('view-chat'),[...$('conv').all(x=>x.tag==='button'&&x.textContent===text),...$('talk-note').all(x=>x.tag==='button'&&x.textContent===text)].pop());
const press=async text=>{const b=btn(text);if(!b)throw new Error('no button '+text);if(b.disabled)throw new Error('disabled '+text);b.click();for(let i=0;i<60;i++)await null};
const print=x=>console.log(JSON.stringify(x));
"""


def run(body, mem=None):
    scripts = TALK_PAGE.split('<script>')[1:]
    first, second = (s.split('</script>', 1)[0] for s in scripts)
    code = (f'const PAGE={json.dumps(TALK_PAGE)};globalThis.MEM={json.dumps(mem or {})};{DOM}\n{MORE}\n{first}\n{second}\n'
            f'(async()=>{{{body}}})().catch(e=>{{console.error(e);process.exit(1)}})')
    done = subprocess.run([NODE, '-'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


NOW = '2026-12-02T18:00:00Z'
NEW_ONLY = dict(key='condition', text='New only', removable=False)


def buyer(turn, text, **extra):
    return dict(turn=turn, role='buyer', text=text, **extra)


def change(id_, field, text, **extra):
    return dict(id=id_, field=field, op='set', text=text, undo=dict(type='undo', change=id_), **extra)


def scout(turn, kind='answer', text='', **extra):
    return dict(dict(turn=turn, role='scout', kind=kind, text=text, offers=[], quick_replies=[], at=NOW), **extra)


def record(number, state='current', read_at=NOW, **extra):
    return dict(number=number, state=state, read_at=read_at, offer=offer(**extra))


def state(*messages, **extra):
    turn = max((m['turn'] for m in messages), default=0)
    return dict(dict(id='c1', version=3, status='idle', can_write=True, turn=turn, messages=list(messages),
                     chips=[dict(key='subject', text='Phone', removable=True), NEW_ONLY], offers={},
                     progress=dict(kind=None, queue=0, events=[], last=0), limits=dict(reached=None, start_new=True),
                     error=None, background=None), **extra)


def draw(talk, then="print({conv:$('conv').textContent,note:$('talk-note').textContent})", mem=None):
    """Open a conversation from the server and look at it."""
    return run(f"srv['GET /api/conversations/c1']={json.dumps(talk)};await openTalk('c1');{then}", mem)


class SwitchTests(unittest.TestCase):
    def test_off_by_default_and_the_page_is_then_exactly_the_single_search(self):
        for value in (None, '', 'off', '0', 'no', 'false', '1', 'true', 'yes', 'anything'):
            self.assertFalse(conversation_on(value), value)
        for value in ('on', ' ON '):
            self.assertTrue(conversation_on(value), value)
            self.assertTrue(switched_on({'TECHSCOUT_CONVERSATION': value}))   # page and routes agree
        for value, talk in ((None, False), ('off', False), ('on', True)):
            env = {k: v for k, v in os.environ.items() if k != 'TECHSCOUT_CONVERSATION'}
            if value:
                env['TECHSCOUT_CONVERSATION'] = value
            got = subprocess.run([sys.executable, '-c', 'import app.scout.page as p;print(p.PAGE==p.SEARCH_PAGE,'
                                  '"/api/conversations" in p.PAGE)'], capture_output=True, text=True, env=env,
                                 cwd=str(page_module.__file__).rsplit('app', 1)[0], timeout=60)
            self.assertEqual(got.stdout.split(), [str(not talk), str(talk)], got.stderr)

    def test_the_search_page_carries_nothing_of_the_chat(self):
        for part in ('/api/conversations', 'talk-note', 'i-stop', 'X-Conversation-Key'):
            self.assertNotIn(part, SEARCH_PAGE)
            self.assertIn(part, TALK_PAGE)

    def test_a_changed_page_is_refused_rather_than_half_built(self):
        with self.assertRaises(ValueError):
            conversation_page(SEARCH_PAGE.replace('<form id="f2"', '<form id="f3"'))

    def test_every_id_the_chat_asks_for_is_in_the_markup(self):
        for name in re.findall(r"\$\('([\w-]+)'\)", TALK_SCRIPT):
            self.assertIn(f'id="{name}"', TALK_PAGE, name)

    def test_text_is_never_drawn_as_markup(self):
        for unsafe in ('innerHTML', 'outerHTML', 'insertAdjacent', 'document.write', 'eval('):
            self.assertNotIn(unsafe, TALK_SCRIPT)

    def test_hasans_removals_stay_removed(self):
        for gone in ('Got it', 'remove_chip', 'Choose', "like:'", '$600', 'Not checked yet'):
            self.assertNotIn(gone, TALK_SCRIPT, gone)
        self.assertNotIn('.brief', TALK_STYLE)

    def test_english_and_arabic_have_the_same_words(self):
        block = TALK_SCRIPT[TALK_SCRIPT.index('const WORDS'):TALK_SCRIPT.index('// chat: the conversation')]
        if NODE:
            got = subprocess.run([NODE, '-e', block + 'console.log(JSON.stringify([Object.keys(WORDS.en).sort(),'
                                  'Object.keys(WORDS.ar).sort()]))'], capture_output=True, text=True, encoding='utf-8')
            en, ar = json.loads(got.stdout)
            self.assertEqual(en, ar)


@unittest.skipUnless(NODE, 'Node is not installed')
class ThreadTests(unittest.TestCase):
    def test_numbered_cards_sit_inside_the_turn_that_showed_them(self):
        got = draw(state(buyer(1, 'Phone X under $500'), scout(1, 'options', offers=['o1', 'o2']),
                         offers=dict(o1=record(1), o2=record(2, tier='alternative', shop='Beta', identity='near'))),
                   "print({turns:$('conv').kids.map(t=>[t.find('bubble').length,t.find('card').length]),"
                   "num:$('conv').find('num').map(x=>x.textContent),text:$('conv').textContent})")
        self.assertEqual(got['turns'], [[1, 2]])
        self.assertEqual(got['num'], ['1', '2'])
        for part in ('Best matches', 'Close alternatives', 'USD 100.00', 'In stock|New|Exact match', 'Open at Alpha Shop'):
            self.assertIn(part, got['text'])
        self.assertNotIn('As read at', got['text'])

    def test_the_buyers_link_is_its_own_group_drawn_like_a_current_card(self):
        # #658: the conversation sends the buyer's link with the state buyer_link: its own group and label, not an option.
        got = draw(state(buyer(1, 'is this a good deal? https://other.example/p'),
                         scout(1, 'options', offers=['o1', 'o2', 'o3']),
                         offers=dict(o1=record(1), o2=record(2, 'buyer_link', tier='buyer_listing', shop='Other Seller',
                                                             outside_directory=True),
                                     o3=record(3, 'buyer_link', tier='rejected', shop='Third Seller',
                                               outside_directory=True))),
                   "print({text:$('conv').textContent,old:$('conv').find('old').length,cards:$('conv').find('card').length})")
        for part in ('Best matches', 'Your link: a seller TechScout has not reviewed', 'Not a recommendation.',
                     'Your link: checked and excluded', 'Seller not reviewed by TechScout', 'Open at Other Seller'):
            self.assertIn(part, got['text'])
        self.assertEqual((got['cards'], got['old']), (3, 0))
        self.assertNotIn('Not this one', got['text'])

    def test_cards_have_no_like_reject_or_choose_buttons(self):
        got = draw(state(buyer(1, 'x'), scout(1, 'options', offers=['o1']), offers=dict(o1=record(1))),
                   "print($('conv').all(x=>x.tag==='button').length)")
        self.assertEqual(got, 0)

    def test_older_results_are_dated_and_so_are_old_readings_in_new_results(self):
        old = '2026-12-02T15:00:00Z'
        talk = state(buyer(1, 'x'), scout(1, 'options', offers=['o1'], at=old, cards=dict(o1=offer(price='90.00'))),
                     buyer(2, 'max 200'), scout(2, 'options', offers=['o1', 'o2']),
                     offers=dict(o1=record(1, price='100.00'), o2=record(2, read_at=old)))
        first, second = draw(talk, "print($('conv').kids.map(t=>t.textContent))")
        self.assertIn('USD 90.00', first)   # what that message showed, not the newer price
        self.assertIn('As read at', first)
        self.assertEqual(second.count('As read at'), 1)

    def test_rejected_unchecked_and_gone_offers_show_no_price_and_no_link(self):
        talk = state(buyer(1, 'x'), scout(1, 'options', offers=['o1', 'o2', 'o3']),
                     offers=dict(o1=record(1, 'rejected'), o2=record(2, 'unchecked'), o3=record(3, 'unavailable')))
        got = draw(talk)['conv']
        for part in ('Not this one', "Couldn't re-check this one just now", 'No longer available'):
            self.assertIn(part, got)
        self.assertNotIn('USD', got)
        self.assertNotIn('Open at', got)

    def test_undo_of_a_rejection_is_sent_as_an_action_with_the_key_and_version(self):
        talk = state(buyer(1, 'x'), scout(1, 'options', offers=['o1']), offers=dict(o1=record(1, 'rejected')))
        got = draw(talk, "srv['POST /api/conversations/c1/messages']=[202,{turn:2}];await press('Undo');"
                         "print(calls.filter(c=>c.method==='POST'))", mem={'techscout-keys': json.dumps(dict(c1='k1'))})
        self.assertEqual(got[0]['key'], 'k1')
        self.assertEqual(got[0]['body']['action'], dict(type='undo_reject', offer='o1'))
        self.assertEqual(got[0]['body']['expects'], 3)

    def test_a_budget_question_always_offers_just_show_me_options(self):
        got = draw(state(buyer(1, 'a laptop'), scout(1, 'question', 'What is the most you want to spend?')),
                   "const before=$('conv').find('chip').map(x=>x.textContent);srv['POST /api/conversations/c1/messages']=[202,{turn:2}];"
                   "await press('Just show me options');print([before,calls.pop.call(calls.filter(c=>c.method==='POST')).body.action])")
        self.assertEqual(got, [['Just show me options'], dict(type='show_options')])

    def test_a_confirmation_shows_the_servers_own_answers_only(self):
        talk = state(buyer(1, 'x'), scout(1, 'options', offers=['o1']), buyer(2, 'ok 1200'),
                     scout(2, 'question', 'Raise your maximum to $1,200?', quick_replies=[
                         dict(text='Yes', action=dict(type='answer', question='q1', value='yes')),
                         dict(text='No', action=dict(type='answer', question='q1', value='no'))]),
                     offers=dict(o1=record(1)))
        got = draw(talk, "const c=$('conv').find('chip').map(x=>x.textContent);srv['POST /api/conversations/c1/messages']=[202,{turn:3}];"
                         "await press('Yes');print([c,calls.filter(c=>c.method==='POST')[0].body.action])")
        self.assertEqual(got, [['Yes', 'No'], dict(type='answer', question='q1', value='yes')])

    def test_a_list_the_cards_repeat_is_not_written_twice(self):
        got = draw(state(buyer(1, 'x'), scout(1, 'options', 'Updated your list:\n1. Phone X 128GB at Alpha Shop (checked 17:00)',
                                              offers=['o1']), offers=dict(o1=record(1))))['conv']
        self.assertIn('Updated your list:', got)
        self.assertNotIn('(checked 17:00)', got)

    def test_a_search_summary_without_cards_is_marked_as_not_checked(self):
        self.assertIn("Scout's note, not checked:", draw(state(buyer(1, 'x'), scout(1, 'answer', 'No such phone.', run_id='r')))['conv'])
        self.assertNotIn('not checked', draw(state(buyer(1, 'x'), scout(1, 'answer', "You're welcome.")))['conv'])

    def test_each_applied_change_has_the_servers_undo(self):
        talk = state(buyer(1, 'phone max 300'), scout(1, changes=[change('u1.1', 'max_usd', 'Max $300')]),
                     buyer(2, 'max 200'), scout(2, changes=[change('u2.1', 'max_usd', 'Max $200 (was $300)')]),
                     buyer(3, 'not the second'), scout(3, changes=[change('u3.1', 'rejected', 'Not Beta', item=dict(offer='o2'))]))
        got = draw(talk, "srv['POST /api/conversations/c1/messages']=[202,{turn:4}];const t=$('conv').kids.map(x=>x.find('changes').map(c=>c.textContent).join());"
                         "const n=$('conv').all(x=>x.tag==='button').length;await press('Undo');print([t,n,calls.filter(c=>c.method==='POST')[0].body.action])")
        self.assertEqual(got[0][0], '')   # the first message's understanding is not listed ("Got it" was removed)
        self.assertIn('Max $200 (was $300)', got[0][1])
        self.assertIn('Not Beta', got[0][2])
        self.assertEqual(got[1], 2)
        self.assertEqual(got[2], dict(type='undo', change='u3.1'))

    def test_only_the_newest_change_of_a_thing_can_be_undone(self):
        talk = state(buyer(1, 'phone'), scout(1), buyer(2, 'max 300'), scout(2, changes=[change('u2.1', 'max_usd', 'Max $300')]),
                     buyer(3, 'max 200'), scout(3, changes=[change('u3.1', 'max_usd', 'Max $200 (was $300)')]))
        self.assertEqual(draw(talk, "print($('conv').kids.map(x=>x.all(y=>y.tag==='button').length))"), [0, 0, 1])

    def test_the_chosen_offer_shows_the_final_card_as_read_then(self):
        card = dict(offer='o1', number=1, title='Phone X 128GB', shop='Alpha Shop', price='95.00', currency='USD',
                    in_stock=None, condition='unknown', url='https://alpha.example/p/x', read_at=NOW)
        got = draw(state(buyer(1, 'x'), scout(1, text='Good choice', offers=['o1'], card=card), offers=dict(o1=record(1))))['conv']
        for part in ('Your pick', 'USD 95.00', 'Stock not published', 'Condition not stated', 'As read at'):
            self.assertIn(part, got)

    def test_an_answer_about_cards_keeps_its_lines_and_is_not_a_pick(self):
        got = draw(state(buyer(1, 'x'), scout(1, text='I re-checked it:\n1. Phone X at Alpha: 20 h battery', offers=['o1']),
                         offers=dict(o1=record(1))))['conv']
        self.assertIn('1. Phone X at Alpha: 20 h battery', got)
        self.assertNotIn('Your pick', got)

    def test_offers_that_are_gone_stay_in_a_refines_text(self):
        got = draw(state(buyer(1, 'x'), scout(1, 'options', 'Updated:\n1. A (checked)\nNot current:\n2. B: sold out', offers=['o1']),
                         offers=dict(o1=record(1), o2=record(2, 'unavailable'))))['conv']
        self.assertIn('2. B: sold out', got)
        self.assertNotIn('1. A (checked)', got)

    def test_why_a_recheck_failed_is_said_as_the_server_found_it(self):
        for outcome, said in (('failed', "Couldn't re-check"), ('unmatched', 'The listing changed'), ('out_of_stock', 'Out of stock now'),
                              ('over_max', 'Over your maximum now'), ('not_suitable', 'No longer fits your list')):
            got = draw(state(buyer(1, 'x'), scout(1, 'options', offers=['o1']),
                             offers=dict(o1=dict(record(1, 'unavailable'), recheck=dict(outcome=outcome)))))['conv']
            self.assertIn(said, got)
            self.assertNotIn('USD', got)

    def test_every_recheck_outcome_has_its_words(self):
        from app.scout import conversation_recheck as rc
        for outcome in (rc.FAILED, rc.UNMATCHED, rc.OUT_OF_STOCK, rc.OVER_MAX, rc.NOT_SUITABLE):
            self.assertEqual(len(re.findall(r"[{,]" + outcome + r":", "".join(re.findall(r"recheck:{[^}]*}", TALK_SCRIPT)))), 2, outcome)

    def test_a_tapped_answer_reads_as_the_buyers_reply(self):
        talk = state(buyer(1, 'x'), scout(1, 'question', 'Raise it?', quick_replies=[
            dict(text='Eh', action=dict(type='answer', question='q1', value='yes'))]),
            buyer(2, '', action=dict(type='answer', question='q1', value='yes')), scout(2, text='Done'),
            buyer(3, '', action=dict(type='show_options')), scout(3, text='Ok'),
            buyer(4, '', action=dict(type='undo', change='u1.1')), scout(4, text='Ok'))
        self.assertEqual(draw(talk, "print($('conv').find('bubble').map(b=>b.textContent))"),
                         ['You: |x', 'You: |Eh', 'You: |Just show me options'])

    def test_show_options_is_not_offered_before_a_product_is_known(self):
        got = draw(state(buyer(1, 'hello'), scout(1, 'question', 'What would you like?'), chips=[NEW_ONLY]),
                   "print($('conv').find('chip').length)")
        self.assertEqual(got, 0)

    def test_events_of_this_turn_only_with_drops(self):
        e = dict(type='offer', id='o1', entry=record(1))
        talk = state(buyer(1, 'x'), scout(1), buyer(2, 'y'), status='running', progress=dict(kind='searching', queue=0, last=4, events=[
            dict(e, id='o9', seq=1, turn=1), dict(e, seq=2, turn=2), dict(e, id='o2', entry=record(2, shop='Beta'), seq=3, turn=2),
            dict(type='drop', id='o1', reason='over_max', seq=4, turn=2)]))
        got = draw(talk, "print([$('conv').find('card').length,$('conv').textContent])")
        self.assertEqual(got[0], 1)
        self.assertIn('Beta', got[1])

    def test_hostile_text_and_addresses_stay_text(self):
        bad = '<img src=x onerror=alert(1)>'
        got = draw(state(buyer(1, bad), scout(1, 'options', bad, offers=['o1']),
                         offers=dict(o1=record(1, title=bad, url='javascript:alert(1)'))),
                   "print({text:$('conv').textContent,links:$('conv').all(x=>x.tag==='a').length,"
                   "img:$('conv').all(x=>x.tag==='img').length})")
        self.assertEqual(got['text'].count(bad), 3)
        self.assertEqual((got['links'], got['img']), (0, 0))

    def test_arabic_turns_are_right_to_left_with_arabic_labels(self):
        talk = state(buyer(1, 'بدي لابتوب للجامعة'), scout(1, 'question', 'شو أقصى مبلغ؟'), buyer(2, '1000'),
                     scout(2, 'options', offers=['o1']), buyer(3, 'show me something cheaper please'), scout(3, 'answer', 'ok'),
                     offers=dict(o1=record(1)))
        got = draw(talk, "print($('conv').kids.map(t=>[t.dir,t.lang,t.textContent]))")
        self.assertEqual([t[:2] for t in got], [['rtl', 'ar'], ['rtl', 'ar'], ['ltr', 'en']])
        self.assertIn('أفضل النتائج', got[1][2])
        self.assertIn('متوفر|جديد|مطابق تماماً', got[1][2])


@unittest.skipUnless(NODE, 'Node is not installed')
class SendingTests(unittest.TestCase):
    START = "srv['POST /api/conversations']=[202,{conversation:'c1',key:'k1',turn:1}];"

    def test_a_first_message_starts_a_conversation_and_keeps_its_key(self):
        done = state(buyer(1, 'Phone X'), scout(1, 'options', offers=['o1']), offers=dict(o1=record(1)))
        going = state(buyer(1, 'Phone X'), status='running', version=2,
                      progress=dict(kind='searching', queue=0, events=[dict(kind='card', offer='o1')]), offers=dict(o1=record(1)))
        got = run(self.START + f"srv['GET /api/conversations/c1']={json.dumps(going)};await say('Phone X');"
                  "const a=[$('conv').textContent,$('go2').getAttribute('aria-label'),$('go2').type,$('conv').find('card').length,$('busy-dot').hidden];"
                  f"srv['GET /api/conversations/c1']={json.dumps(done)};await wait();"
                  "print({a,b:[$('conv').textContent,$('go2').getAttribute('aria-label'),$('go2').type,$('talk-status').textContent,$('busy-dot').hidden],"
                  "posts:calls.filter(c=>c.method==='POST'),key:calls[calls.length-1],keys:mem['techscout-keys']})")
        self.assertIn('Searching the shops...', got['a'][0])
        self.assertEqual(got['a'][1:], ['Stop', 'button', 1, False])
        self.assertNotIn('Searching the shops...', got['b'][0])
        self.assertEqual(got['b'][1:], ['Send', 'submit', 'Scout replied.', True])
        self.assertEqual(got['posts'][0]['body']['text'], 'Phone X')
        self.assertNotIn('expects', got['posts'][0]['body'])
        self.assertTrue(got['posts'][0]['body']['client_id'])
        self.assertEqual(json.loads(got['keys']), dict(c1='k1'))

    def test_a_follow_up_names_the_version_it_read(self):
        got = draw(state(buyer(1, 'x'), scout(1)), "srv['POST /api/conversations/c1/messages']=[202,{turn:2}];await say('max 200','f2');"
                   "print(calls.filter(c=>c.method==='POST')[0])", mem={'techscout-keys': '{"c1":"k1"}'})
        self.assertEqual((got['body']['text'], got['body']['expects'], got['key']), ('max 200', 3, 'k1'))

    def test_a_lost_reply_is_resent_with_the_same_client_id(self):
        got = run("srv['POST /api/conversations']='down';await say('Phone X');const t=$('conv').textContent;" + self.START
                  + f"srv['GET /api/conversations/c1']={json.dumps(state(buyer(1, 'Phone X'), scout(1, text='Hi')))};await press('Try again');"
                  "print([t,calls.filter(c=>c.method==='POST').map(c=>c.body.client_id),$('conv').textContent,$('conv').find('bubble').length])")
        self.assertIn('Could not reach TechScout.', got[0])
        self.assertIn('Phone X', got[0])
        self.assertEqual(len(got[1]), 2)
        self.assertEqual(got[1][0], got[1][1])
        self.assertIn('Hi', got[2])
        self.assertEqual(got[3], 1)

    def test_a_change_in_another_tab_gives_the_text_back_and_shows_the_newest(self):
        newer = state(buyer(1, 'x'), scout(1), buyer(2, 'other tab'), scout(2, text='Newest'), version=5)
        got = draw(state(buyer(1, 'x'), scout(1)), "srv['POST /api/conversations/c1/messages']=[409,{}];"
                   f"srv['GET /api/conversations/c1']={json.dumps(newer)};await say('mine','f2');"
                   "print([$('reply').value,$('conv').textContent])")
        self.assertEqual(got[0], 'mine')
        self.assertIn('Newest', got[1])
        self.assertIn('changed in another tab', got[1])

    def test_refusals_say_so_and_lose_nothing(self):
        for status, body, want in ((422, dict(detail='Too long.'), 'Too long.'), (429, {}, 'Scout is busy'),
                                   (500, {}, 'Something went wrong'), (404, {}, 'no longer available')):
            got = draw(state(buyer(1, 'x'), scout(1)), f"srv['POST /api/conversations/c1/messages']={json.dumps([status, body])};"
                       "await say('mine','f2');print([$('conv').textContent+$('talk-note').textContent,$('reply').value])")
            self.assertIn(want, got[0], status)
            self.assertIn('mine', ' '.join(got), status)
        got = draw(state(buyer(1, 'x'), scout(1)), "srv['POST /api/conversations/c1/messages']=[403,{}];await say('mine','f2');"
                   "print([$('talk-note').textContent,$('f2').hidden,$('reply').value])")
        self.assertIn('another browser', got[0])
        self.assertEqual(got[1:], [True, 'mine'])
        got = run("srv['POST /api/conversations']=[429,{detail:'The daily limit is reached.'}];await say('Phone X');"
                  "print([$('view-home').hidden,$('state').textContent,$('text').value])")
        self.assertEqual(got, [False, 'The daily limit is reached.', 'Phone X'])

    def test_stop_names_the_turn_and_try_again_repeats_the_message(self):
        going = state(buyer(1, 'x'), scout(1), buyer(2, 'cheaper'), status='running')
        cut = dict(going, status='interrupted', version=4)
        got = draw(going, "srv['POST /api/conversations/c1/stop']=[200,{}];"
                   f"srv['GET /api/conversations/c1']={json.dumps(cut)};$('go2').handlers.click({{preventDefault(){{}}}});await settle();await settle();await settle();"
                   "const t=$('conv').textContent;srv['POST /api/conversations/c1/messages']=[202,{turn:3}];await press('Try again');"
                   "print([t,calls.filter(c=>c.method==='POST').map(c=>c.body)])")
        self.assertIn('Stopped.', got[0])
        self.assertEqual(got[1][0], dict(turn=2))
        self.assertEqual((got[1][1]['text'], got[1][1]['expects']), ('cheaper', 4))

    def test_an_interruption_is_not_called_a_stop(self):
        self.assertIn('interrupted before it finished', draw(state(buyer(1, 'x'), status='interrupted'))['conv'])

    def test_nothing_is_sent_twice_while_scout_works(self):
        got = draw(state(buyer(1, 'x'), status='running'), "await say('again','f2');"
                   "print([calls.filter(c=>c.method==='POST').length,$('reply').value,$('state2').textContent])")
        self.assertEqual(got, [0, 'again', ''])

    def test_waiting_in_line_read_only_and_limits(self):
        self.assertIn('You are number 2', draw(state(buyer(1, 'x'), status='queued', progress=dict(kind='searching', queue=2, events=[])))['conv'])
        for extra, want, again in ((dict(can_write=False), 'started in another browser', True),
                                   (dict(status='limit'), 'reached its limit', True),
                                   (dict(limits=dict(reached='daily', start_new=False)), 'limit for today', False),
                                   (dict(limits=dict(reached='spend')), 'reached its limit', True),
                                   (dict(error='Nothing more can be added to it.'), 'Nothing more can be added', True)):
            got = draw(state(buyer(1, 'x'), scout(1), **extra), "print([$('talk-note').textContent,$('f2').hidden])")
            self.assertIn(want, got[0])
            self.assertEqual('New search' in got[0], again)
            self.assertTrue(got[1])

    def test_the_last_turn_before_a_limit_can_still_be_stopped(self):
        got = draw(state(buyer(1, 'x'), status='running', limits=dict(reached='messages')), "print([$('f2').hidden,$('go2').type])")
        self.assertEqual(got, [False, 'button'])

    def test_a_server_that_could_not_save_says_so_and_can_be_retried(self):
        got = draw(state(buyer(1, 'x'), scout(1)), "srv['POST /api/conversations/c1/messages']=[503,{detail:'Not saved. Try again shortly.'}];"
                   "await say('mine','f2');print($('conv').textContent)")
        self.assertIn('Not saved. Try again shortly.', got)
        self.assertIn('Try again', got)

    def test_an_older_state_never_replaces_a_newer_one(self):
        got = draw(state(buyer(1, 'x'), scout(1, text='Newest'), version=9),
                   f"take({json.dumps(state(buyer(1, 'x'), version=2))},opened);print($('conv').textContent)")
        self.assertIn('Newest', got)

    def test_recent_lists_conversations_before_old_searches_and_opens_each(self):
        got = run("srv['GET /api/conversations']=[{id:'c1',first:'Laptop talk',status:'idle'}];"
                  "srv['GET /api/saved']=[{index:0,run_id:'old',text:'Old search'}];"
                  f"srv['GET /api/conversations/c1']={json.dumps(state(buyer(1, 'Laptop talk'), scout(1, text='Hi')))};"
                  "srv['GET /api/saved/0']={run_id:'old',request:{text:'Old search'},status:'no_match',offers:[],warnings:[],searches:[],message:''};"
                  "await loadSaved();const names=$('recent').kids.map(k=>k.textContent);await openRow(rows()[0]);const a=$('conv').textContent;"
                  "await openRow(rows()[1]);const b=[$('conv').textContent,$('answer').textContent,$('view-chat').className.includes('talk')];"
                  + self.START + "await say('New one','f2');print([names,a,b,$('conv').textContent,calls.filter(c=>c.method==='POST')[0].u])")
        self.assertEqual(got[0], ['Laptop talk', 'Old search'])
        self.assertIn('Hi', got[1])
        self.assertIn('Old search', got[2][0])
        self.assertIn('Past search', got[2][1])
        self.assertFalse(got[2][2])
        self.assertNotIn('Old search', got[3])   # writing under an old search starts a new conversation
        self.assertEqual(got[4], '/api/conversations')

    def test_a_reply_that_arrives_after_another_conversation_was_opened_stays_away(self):
        other = state(buyer(1, 'Other'), scout(1, text='Other answer'), id='c2')
        got = run(f"srv['GET /api/conversations/c2']={json.dumps(other)};srv['GET /api/conversations/c1']={json.dumps(state(buyer(1, 'Phone X'), status='running'))};"
                  "let go;const real=fetch;globalThis.fetch=async(u,o)=>{if((o||{}).method==='POST')await new Promise(r=>go=r);return real(u,o)};" + self.START
                  + "await say('Phone X');await openTalk('c2');go();for(let i=0;i<60;i++)await null;"
                  "print([$('conv').textContent,JSON.parse(mem['techscout-keys']),$('busy-dot').hidden])")
        self.assertIn('Other answer', got[0])
        self.assertNotIn('Phone X', got[0])
        self.assertEqual(got[1], dict(c1='k1'))
        self.assertFalse(got[2])


if __name__ == '__main__':
    unittest.main()
