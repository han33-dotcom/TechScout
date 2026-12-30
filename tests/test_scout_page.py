"""Offline tests for the page (app/scout/page.py, #589, #590, #628, #665): its markup and its chat.

The page's own script runs in Node on a small stand-in for the browser's document, against a made-up server that
answers in the shape of the conversation API. No network, no shops, no model. Without Node the behaviour tests are
skipped; the markup tests always run.
"""
import json
import re
import shutil
import subprocess
import unittest

from app.scout.page import PAGE

NODE = shutil.which('node')
SCRIPT = PAGE.split('<script>', 1)[1].split('</script>', 1)[0]
WORDS = SCRIPT[SCRIPT.index('const WORDS'):SCRIPT.index('function active(')]

DOM = r"""
class El{constructor(tag){this.tag=tag;this.kids=[];this.attrs={};this.dataset={};this.style={};this.handlers={};
  this.className='';this.value='';this.hidden=false;this.own='';this.clientWidth=1200;this.scrollHeight=20;
  const me=this;this.classList={add(c){me.className+=' '+c},contains:c=>me.className.split(' ').includes(c),
   toggle(c,on){const s=new Set(me.className.split(' '));on?s.add(c):s.delete(c);me.className=[...s].join(' ')}}}
 set textContent(v){this.kids=[];this.own=v} get textContent(){return this.own+this.kids.map(k=>k.textContent).join('|')}
 get childElementCount(){return this.kids.length} appendChild(k){this.kids.push(k);return k}
 setAttribute(k,v){this.attrs[k]=v} getAttribute(k){return this.attrs[k]} removeAttribute(k){delete this.attrs[k]}
 hasAttribute(k){return k in this.attrs} addEventListener(k,f){this.handlers[k]=f} focus(){} closest(){return this}
 click(){if(this.handlers.click)this.handlers.click({target:this})} querySelector(){return new El('use')}
 get content(){return {cloneNode:()=>new El('svg')}}
 find(cls){return (this.className.split(' ').includes(cls)?[this]:[]).concat(...this.kids.map(k=>k.find?k.find(cls):[]))}}
const ids={};for(const m of PAGE.matchAll(/<(\w+)([^>]*?) id="([\w-]+)"([^>]*)>/g)){const e=new El(m[1]);e.hidden=/ hidden\b/.test(m[2]+m[4]);ids[m[3]]=e}
globalThis.document={getElementById:i=>{if(!ids[i])throw new Error('no element '+i);return ids[i]},createElement:t=>new El(t),
 createTextNode:t=>({textContent:t}),querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},documentElement:new El('html')};
globalThis.matchMedia=()=>({matches:false,addEventListener(){}});globalThis.location={hash:'',pathname:'/'};globalThis.addEventListener=()=>{};
const mem={...(globalThis.MEM||{})};globalThis.localStorage={getItem:k=>k in mem?mem[k]:null,setItem:(k,v)=>{mem[k]=v}};
globalThis.setInterval=()=>1;globalThis.clearInterval=()=>{};globalThis.setTimeout=()=>{};
const settle=async()=>{for(let i=0;i<20;i++)await null};
"""

# The rest of the document the chat needs, and a server that records every call.
MORE = r"""
Object.assign(El.prototype,{replaceWith(n){const p=this.parent;n.parent=p;p.kids[p.kids.indexOf(this)]=n},
 remove(){const p=this.parent;if(p)p.kids.splice(p.kids.indexOf(this),1)},focus(){},
 all(f){return (f(this)?[this]:[]).concat(...this.kids.map(k=>k.all?k.all(f):[]))}});
El.prototype.appendChild=function(k){k.parent=this;this.kids.push(k);return k};
El.prototype.offsetTop=0;
const calls=[];let timers=[];
globalThis.setTimeout=f=>{timers.push(f);return timers.length};
globalThis.fetch=async(u,o)=>{o=o||{};calls.push({u,method:o.method||'GET',body:o.body?JSON.parse(o.body):null,key:(o.headers||{})['X-Conversation-Key']||null});
 const k=(o.method||'GET')+' '+u,a=srv[k];const v=typeof a==='function'?a(o.body?JSON.parse(o.body):null):a;
 if(v==='down')throw new Error('down');if(!v)return {ok:false,status:404,json:async()=>({})};
 const [status,j]=Array.isArray(v)&&typeof v[0]==='number'?v:[200,v];
 return {ok:status<300,status,json:async()=>JSON.parse(JSON.stringify(j))}};
const srv={'GET /api/conversations':[]};
const say=async(t,f)=>{const home=!$('view-home').hidden&&f!=='f2';$(home?'text':'reply').value=t;$(home?'f':'f2').handlers.submit({preventDefault(){}});for(let i=0;i<60;i++)await null};
const wait=async()=>{const t=timers;timers=[];for(const f of t)await f();for(let i=0;i<60;i++)await null};
const btn=(text,root)=>($('view-chat'),[...$('conv').all(x=>x.tag==='button'&&x.textContent===text),...$('talk-note').all(x=>x.tag==='button'&&x.textContent===text)].pop());
const press=async text=>{const b=btn(text);if(!b)throw new Error('no button '+text);if(b.disabled)throw new Error('disabled '+text);b.click();for(let i=0;i<60;i++)await null};
const print=x=>console.log(JSON.stringify(x));
"""


def run(body, mem=None, before=''):
    """Run ``body`` after the page's script; ``before`` runs after the document is made and before that script (a page
    opened with something already in its address)."""
    code = (f'const PAGE={json.dumps(PAGE)};globalThis.MEM={json.dumps(mem or {})};{DOM}\n{MORE}\n{before}\n{SCRIPT}\n'
            f'(async()=>{{{body}}})().catch(e=>{{console.error(e);process.exit(1)}})')
    done = subprocess.run([NODE, '-'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


NOW = '2026-12-02T18:00:00Z'


def buyer(turn, text, **extra):
    return dict(turn=turn, role='buyer', text=text, **extra)


def scout(turn, kind='answer', text='', **extra):
    return dict(dict(turn=turn, role='scout', kind=kind, text=text, offers=[], at=NOW), **extra)


def offer(tier='best', **extra):
    return dict(dict(tier=tier, shop='Alpha Shop', title='Phone X 128GB', price='100.00', currency='USD', in_stock=True,
                     condition='new', url='https://alpha.example/p/x', outside_directory=False, price_note=None,
                     gaps=[]), **extra)


def record(number, state='current', read_at=NOW, **extra):
    return dict(number=number, state=state, read_at=read_at, offer=offer(**extra))


def state(*messages, **extra):
    turn = max((m['turn'] for m in messages), default=0)
    return dict(dict(id='c1', version=3, status='idle', can_write=True, turn=turn, messages=list(messages),
                     offers={},
                     progress=dict(kind=None, queue=0, events=[], last=0), limits=dict(reached=None, start_new=True),
                     error=None), **extra)


def draw(talk, then="print({conv:$('conv').textContent,note:$('talk-note').textContent})", mem=None):
    """Open a conversation from the server and look at it."""
    return run(f"srv['GET /api/conversations/c1']={json.dumps(talk)};await openTalk('c1');{then}", mem)


class MarkupTests(unittest.TestCase):
    def test_the_removed_parts_left_nothing_behind(self):
        for gone in ('/api/runs', '/api/saved', '/api/offers', 'show_options', 'undo_reject', 'Exact match', 'Best matches',
                     'Not this one', 'Your link', 'Guest', 'demo'):
            self.assertNotIn(gone, PAGE, gone)

    def test_home_sidebar_and_phone_bar(self):
        self.assertIn('placeholder="Find me the cheapest iPhone 17 under $1,000"', PAGE)
        self.assertIn("'Cheapest iPhone 17 under $1,000'", PAGE)
        bar = PAGE[PAGE.index('<nav class="mobile-nav"'):]
        self.assertEqual(re.findall(r'data-page="(\w+)"', bar[:bar.index('</nav>')]), ['scout', 'recent'])
        side = PAGE[PAGE.index('<aside'):PAGE.index('</aside>')]
        self.assertEqual(side.count('data-new'), 1)
        self.assertNotIn('data-page', side)
        self.assertIn('href="/admin"', side)

    def test_the_reply_box_has_a_label(self):
        self.assertIn('for="reply" id="reply-label"', PAGE)
        self.assertNotIn('aria-describedby', PAGE)

    def test_every_id_the_script_asks_for_is_in_the_markup(self):
        for name in re.findall(r"\$\('([\w-]+)'\)", SCRIPT):
            self.assertIn(f'id="{name}"', PAGE, name)

    def test_text_is_never_drawn_as_markup(self):
        for unsafe in ('innerHTML', 'outerHTML', 'insertAdjacent', 'document.write', 'eval('):
            self.assertNotIn(unsafe, SCRIPT)


@unittest.skipUnless(NODE, 'Node is not installed')
class ThreadTests(unittest.TestCase):
    def test_numbered_cards_sit_inside_the_turn_that_showed_them(self):
        got = draw(state(buyer(1, 'Phone X under $500'), scout(1, 'options', offers=['o1', 'o2']),
                         offers=dict(o1=record(1), o2=record(2, tier='alternative', shop='Beta', gaps=['over your budget']))),
                   "print({turns:$('conv').kids.map(t=>[t.find('bubble').length,t.find('card').length]),"
                   "num:$('conv').find('num').map(x=>x.textContent),text:$('conv').textContent})")
        self.assertEqual(got['turns'], [[1, 2]])
        self.assertEqual(got['num'], ['1', '2'])
        for part in ('USD 100.00', 'listed price; VAT and delivery not checked', 'In stock|New', 'Open at Alpha Shop',
                     'Checked, but not a match', 'over your budget'):
            self.assertIn(part, got['text'])
        self.assertNotIn('As read at', got['text'])

    def test_bold_marks_in_a_reply_are_not_drawn(self):
        # #665: an Arabic reply showed "**Cepter Atilius X1 — PrimeLeb**" with its marks.
        text = '**Cepter X1 — PrimeLeb، $177.00**: خياري الأول. **LG 27MR400**: ok.\n2 ** 3 and **open stay'
        conv = draw(state(buyer(1, 'x **mine**'), scout(1, 'answer', text)))['conv']
        for part in ('Cepter X1 — PrimeLeb، $177.00: خياري', 'LG 27MR400: ok.', '2 ** 3 and **open stay', 'x **mine**'):
            self.assertIn(part, conv)
        self.assertNotIn('**Cepter', conv)
        self.assertNotIn('**LG', conv)

    def test_what_the_shop_does_not_state_is_a_caution_and_so_is_an_unreviewed_seller(self):
        look = "print([$('conv').find('caution').map(x=>x.textContent),$('conv').textContent])"
        talk = [buyer(1, 'x'), scout(1, 'options', offers=['o1'])]
        plain, _ = draw(state(*talk, offers=dict(o1=record(1))), look)
        self.assertEqual(plain, [])
        doubts, text = draw(state(*talk, offers=dict(o1=record(1, in_stock=None, condition='not_stated',
                                                               outside_directory=True, price_note='VAT included'))), look)
        self.assertEqual(doubts, ['Stock not published', 'Condition not stated', '|Seller not reviewed by TechScout'])
        self.assertIn('VAT included', text)
        self.assertNotIn('VAT and delivery not checked', text)

    def test_cards_have_no_buttons(self):
        got = draw(state(buyer(1, 'x'), scout(1, 'options', offers=['o1']), offers=dict(o1=record(1))),
                   "print($('conv').all(x=>x.tag==='button').length)")
        self.assertEqual(got, 0)

    def test_older_results_are_dated_and_so_are_old_readings_in_new_results(self):
        old = '2026-12-02T15:00:00Z'
        talk = state(buyer(1, 'x'), scout(1, 'options', offers=['o1'], at=old),
                     buyer(2, 'max 200'), scout(2, 'options', offers=['o2', 'o3']),
                     offers=dict(o1=record(1, 'earlier', price='90.00'), o2=record(1), o3=record(2, read_at=old)))
        first, second = draw(talk, "print($('conv').kids.map(t=>t.textContent))")
        self.assertIn('USD 90.00', first)
        self.assertIn('As read at', first)
        self.assertEqual(second.count('As read at'), 1)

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
        self.assertIn('متوفر|جديد', got[1][2])


@unittest.skipUnless(NODE, 'Node is not installed')
class SendingTests(unittest.TestCase):
    START = "srv['POST /api/conversations']=[202,{conversation:'c1',key:'k1',turn:1}];"

    def test_a_first_message_starts_a_conversation_and_keeps_its_key(self):
        done = state(buyer(1, 'Phone X'), scout(1, 'options', offers=['o1']), offers=dict(o1=record(1)))
        going = state(buyer(1, 'Phone X'), status='running', version=2,
                      progress=dict(kind='searching', queue=0, events=[]))
        got = run(self.START + f"srv['GET /api/conversations/c1']={json.dumps(going)};await say('Phone X');"
                  "const a=[$('conv').textContent,$('go2').getAttribute('aria-label'),$('go2').type,$('conv').find('card').length,$('busy-dot').hidden];"
                  f"srv['GET /api/conversations/c1']={json.dumps(done)};await wait();"
                  "print({a,b:[$('conv').textContent,$('go2').getAttribute('aria-label'),$('go2').type,$('talk-status').textContent,$('busy-dot').hidden],"
                  "posts:calls.filter(c=>c.method==='POST'),key:calls[calls.length-1],keys:mem['techscout-keys']})")
        self.assertIn('Searching the shops...', got['a'][0])
        self.assertEqual(got['a'][1:], ['Stop', 'button', 0, False])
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

    def test_a_pressed_stop_says_so_until_the_turn_ends(self):
        going = state(buyer(1, 'x'), status='running', progress=dict(kind='searching', queue=0, events=[], last=0))
        press = ("srv['POST /api/conversations/c1/stop']=[%s,{}];"
                 "$('go2').handlers.click({preventDefault(){}});for(let i=0;i<60;i++)await null;print($('conv').textContent)")
        self.assertIn('Stopping...', draw(going, press % 200))
        self.assertNotIn('Stopping...', draw(going, press % 409))    # that turn had already ended

    def test_an_interruption_is_not_called_a_stop(self):
        self.assertIn('interrupted before it finished', draw(state(buyer(1, 'x'), status='interrupted'))['conv'])

    def test_nothing_is_sent_twice_while_scout_works(self):
        got = draw(state(buyer(1, 'x'), status='running'), "await say('again','f2');"
                   "print([calls.filter(c=>c.method==='POST').length,$('reply').value])")
        self.assertEqual(got, [0, 'again'])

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

    def test_recent_lists_the_conversations_and_opens_each(self):
        got = run("srv['GET /api/conversations']=[{id:'c1',first:'Laptop talk',status:'idle'},{id:'c2',first:'Phone talk',status:'idle'}];"
                  f"srv['GET /api/conversations/c2']={json.dumps(state(buyer(1, 'Phone talk'), scout(1, text='Hi'), id='c2'))};"
                  "await loadRecent();const names=$('recent').kids.map(k=>k.textContent);$('recent').kids[1].click();"
                  "for(let i=0;i<60;i++)await null;print([names,$('conv').textContent,"
                  "$('recent').kids.filter(k=>k.attrs['aria-current']).map(k=>k.textContent)])")
        self.assertEqual(got[0], ['Laptop talk', 'Phone talk'])
        self.assertIn('Hi', got[1])
        self.assertEqual(got[2], ['Phone talk'])

    def test_the_filter_narrows_recent_searches(self):
        got = run("srv['GET /api/conversations']=Array.from({length:12},(_,i)=>({id:'c'+i,first:'Old '+i,status:'idle'}));"
                  "await loadRecent();const rows=()=>$('recent').kids.map(k=>k.textContent);const n=rows().length;"
                  "$('recent-find').click();$('recent-q').value='old 11';renderRecent();const a=rows();"
                  "$('recent-q').handlers.keydown({key:'Escape'});print([n,a,rows().length,$('recent-q').hidden])")
        self.assertEqual(got, [10, ['Old 11'], 10, True])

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


# The address the page keeps: history.replaceState only changes location.hash here.
ADDRESS = ("globalThis.history={replaceState(a,b,u){const i=String(u).indexOf('#');"
           "location.hash=i<0?'':String(u).slice(i)}};")


@unittest.skipUnless(NODE, 'Node is not installed')
class SidebarTests(unittest.TestCase):
    def test_sidebar_and_recent_remember_being_closed(self):
        got = run("print([$('app').classList.contains('side-closed'),$('top-new').hidden,$('recent-body').hidden])",
                   mem={'techscout-side': 'closed', 'techscout-recent': 'closed'})
        self.assertEqual(got, [True, False, True])

    def test_the_team_link_shows_only_in_a_marked_browser(self):
        probe = "print([$('team-nav').hidden,$('team-link').hidden])"
        self.assertEqual(run(probe), [True, True])
        self.assertEqual(run(probe, mem={'techscout-team': '1'}), [False, False])


@unittest.skipUnless(NODE, 'Node is not installed')
class ReviewTests(unittest.TestCase):
    """What the review of the hosted chat on 3 Dec 2026 asked of the page (#665)."""

    def test_a_failed_turn_offers_try_again_and_sends_the_same_words(self):
        talk = state(buyer(1, 'Phone X'), scout(1, 'notice', 'The search could not finish.', retry=True))
        got = draw(talk, "const had=!!btn('Try again');srv['POST /api/conversations/c1/messages']=[202,{turn:2}];"
                         "await press('Try again');print({had,sent:calls.filter(c=>c.method==='POST').map(c=>c.body.text)})")
        self.assertEqual(got, dict(had=True, sent=['Phone X']))

    def test_try_again_needs_the_mark_and_the_right_to_write(self):
        look = "print(!!btn('Try again'))"
        cases = dict(
            unmarked=state(buyer(1, 'Phone X'), scout(1, 'notice', 'Stopped.')),
            read_only=state(buyer(1, 'Phone X'), scout(1, 'notice', 'x', retry=True), can_write=False),
            an_older_turn=state(buyer(1, 'Phone X'), scout(1, 'notice', 'x', retry=True), buyer(2, 'again'),
                                scout(2, text='Here.')))
        for name, talk in cases.items():
            self.assertFalse(draw(talk, look), name)

    def test_the_three_languages_have_the_same_words(self):
        keys = ("const keys=o=>Object.keys(o).sort().flatMap(k=>typeof o[k]==='object'?keys(o[k]).map(x=>k+'.'+x):[k]);"
                "console.log(JSON.stringify(['en','ar','arabizi'].map(l=>keys(WORDS[l]))))")
        got = subprocess.run([NODE, '-e', WORDS + keys], capture_output=True, text=True, encoding='utf-8')
        en, ar, arabizi = json.loads(got.stdout)
        self.assertEqual(en, ar)
        self.assertEqual(en, arabizi)
        self.assertIn('cond.open_box', en)

    def test_a_turn_scout_answered_in_arabizi_has_arabizi_labels(self):
        talk = state(buyer(1, 'baddi telephone'), scout(1, 'options', 'Hayde el options.', offers=['o1'], lang='arabizi'),
                     offers=dict(o1=record(1)), language='arabizi')
        got = draw(talk, "print([$('conv').textContent,$('reply').placeholder,$('conv').kids[0].dir,$('conv').kids[0].lang])")
        for part in ('Mawjoud', 'Jdid', 'Efta7 3and Alpha Shop'):
            self.assertIn(part, got[0])
        self.assertNotIn('In stock', got[0])
        self.assertEqual(got[1:], ['Ktob la Scout', 'ltr', 'ar-Latn'])

    def test_without_the_servers_language_the_page_still_tells_arabic_from_english(self):
        talk = state(buyer(1, 'بدي تلفون'), scout(1, 'options', 'هيدا', offers=['o1']), offers=dict(o1=record(1)))
        got = draw(talk, "print([$('conv').textContent,$('reply').placeholder,$('conv').kids[0].dir])")
        self.assertIn('متوفر', got[0])
        self.assertEqual(got[1:], ['اكتب إلى Scout', 'rtl'])

    def test_a_running_turn_shows_how_long_it_has_waited_and_says_when_it_is_slow(self):
        going = state(buyer(1, 'Phone X'), status='running', progress=dict(kind='searching', queue=0, events=[], last=0))
        got = draw(going, "const a=$('conv').textContent,status=$('talk-status').textContent;const real=Date.now;"
                          "Date.now=()=>real()+83000;updateWait();const b=$('conv').textContent;"
                          "srv['GET /api/conversations/c1'].status='idle';await wait();print({a,status,b,c:$('conv').textContent})")
        self.assertRegex(got['a'], r'Searching the shops\.\.\. 0:0\d')
        self.assertNotIn('longer than usual', got['a'])
        self.assertEqual(got['status'], 'Searching the shops...')        # read aloud once, not every second
        self.assertRegex(got['b'], r'Searching the shops\.\.\. 1:2\d')
        self.assertIn('This is taking longer than usual. You can wait, or stop and try again.', got['b'])
        self.assertNotIn('Searching', got['c'])

    def test_each_turn_has_its_own_waiting_clock(self):
        """Found in review: the clock of the second turn started where the first one had been left."""
        first = state(buyer(1, 'Phone X'), status='running', progress=dict(kind='searching', queue=0, events=[], last=0))
        done = state(buyer(1, 'Phone X'), scout(1, 'options', 'Here.'))
        second = state(buyer(1, 'Phone X'), scout(1, 'options', 'Here.'), buyer(2, 'cheaper?'), status='running',
                       turn=2, version=5, progress=dict(kind='searching', queue=0, events=[], last=0))
        got = draw(first, "const real=Date.now;let shift=0;Date.now=()=>real()+shift;"
                          f"srv['GET /api/conversations/c1']={json.dumps(done)};await wait();shift=240000;"
                          f"srv['POST /api/conversations/c1/messages']=[202,{{turn:2}}];"
                          f"srv['GET /api/conversations/c1']={json.dumps(second)};await say('cheaper?','f2');"
                          "print($('conv').textContent)")
        self.assertRegex(got, r'Searching the shops\.\.\. 0:0\d')
        self.assertNotIn('longer than usual', got)

    def test_the_address_remembers_the_open_conversation_and_a_reload_returns_to_it(self):
        talk = state(buyer(1, 'Phone X'), scout(1, text='Hi'))
        opened = run(before=ADDRESS, body=f"srv['GET /api/conversations/c1']={json.dumps(talk)};await openTalk('c1');"
                                   "const a=location.hash;$('top-new').click();document.click&&0;"
                                   "print([a])")
        self.assertEqual(opened, ['#c=c1'])
        back = run(before=ADDRESS + f"location.hash='#c=c1';srv['GET /api/conversations/c1']={json.dumps(talk)};", body=
                   "for(let i=0;i<60;i++)await null;print([$('conv').textContent,!$('view-chat').hidden,location.hash])")
        self.assertIn('Hi', back[0])
        self.assertEqual(back[1:], [True, '#c=c1'])

    def test_a_reload_with_an_unknown_or_odd_address_stays_home(self):
        for hash_ in ('#c=gone', '#c=../../x', '#c='):
            got = run(before=ADDRESS + f"location.hash={json.dumps(hash_)};", body=
                      "for(let i=0;i<60;i++)await null;print([$('conv').textContent,!$('view-home').hidden,location.hash,"
                           "calls.filter(c=>c.u.includes('..')).length])")
            self.assertEqual((got[0], got[1], got[3]), ('', True, 0), hash_)
        self.assertEqual(got[2], '#c=')
        gone = run(before=ADDRESS + "location.hash='#c=gone';", body="for(let i=0;i<60;i++)await null;print(location.hash)")
        self.assertEqual(gone, '')   # a conversation that no longer exists leaves the address

    def test_recent_marks_a_conversation_that_is_running_before_it_is_opened(self):
        got = run("srv['GET /api/conversations']=[{id:'c7',first:'Earbuds',status:'running'},{id:'c8',first:'Laptop',status:'idle'}];"
                  "await loadRecent();const a=$('recent').kids.map(k=>[k.textContent,k.className]);"
                  "srv['GET /api/conversations']=[{id:'c7',first:'Earbuds',status:'idle'},{id:'c8',first:'Laptop',status:'idle'}];"
                  "await wait();print({a,b:$('recent').kids.map(k=>[k.textContent,k.className])})")
        self.assertEqual(got['a'], [['Earbuds', 'recent running'], ['Laptop', 'recent']])
        self.assertEqual(got['b'], [['Earbuds', 'recent'], ['Laptop', 'recent']])   # the list is read again while one runs


if __name__ == '__main__':
    unittest.main()
