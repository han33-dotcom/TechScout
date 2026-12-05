"""Offline tests for the scout page's script (app/scout/page.py, #589, #628).

The page's own script runs in Node on a small stand-in for the browser's document, with made-up runs. No network.
Without Node the behaviour tests are skipped; the markup tests always run.
"""
import json
import re
import shutil
import subprocess
import unittest

from app.scout.page import PAGE

NODE = shutil.which('node')
SCRIPT = PAGE.split('<script>', 1)[1].split('</script>', 1)[0]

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
const routes={};globalThis.fetch=async u=>{if(!(u in routes))return {ok:false,status:404,json:async()=>({})};return {ok:true,status:200,json:async()=>JSON.parse(JSON.stringify(routes[u]))}};
routes['/api/saved']=[];
globalThis.setInterval=()=>1;globalThis.clearInterval=()=>{};globalThis.setTimeout=()=>{};
const settle=async()=>{for(let i=0;i<20;i++)await null};
"""


def node(body, page=PAGE, mem=None):
    code = (f'const PAGE={json.dumps(page)};globalThis.MEM={json.dumps(mem or {})};{DOM}\n{SCRIPT}\n'
            f'(async()=>{{{body}}})().catch(e=>{{console.error(e);process.exit(1)}})')
    done = subprocess.run([NODE, '-'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def offer(tier='best', **extra):
    return dict(dict(tier=tier, shop='Alpha Shop', title='Phone X 128GB', variant='Default Title', price='100.00',
                     url='https://alpha.example/p/x', currency='USD', in_stock=True, condition='new',
                     identity='near' if tier == 'alternative' else 'exact', identity_reason='Looks right.', complete=True,
                     gaps=[], downgrades=[], outside_directory=False, seller_basis='Alpha Shop: reviewed',
                     evidence=[dict(observed_at='2026-12-01T09:00:00+00:00', source='shopify_catalog')]), **extra)


def result(status='offers', offers=(), **extra):
    return dict(dict(run_id='scout-1', request=dict(text='Phone X'), status=status, offers=list(offers),
                     message='SUMMARY of what was checked', question=None, warnings=[], fallback=False, searches=[],
                     seconds=9.5, model_calls=[], retailer_requests=3, spend=dict(settled_usd='0.01')), **extra)


@unittest.skipUnless(NODE, 'Node is not installed')
class AnswerTests(unittest.TestCase):
    def text(self, run, live=False):
        return node(f"$('view-chat').hidden=false;render({json.dumps(run)},{{live:{json.dumps(live)},runId:'scout-1'}});"
                    "console.log(JSON.stringify({text:$('answer').textContent,cards:$('answer').find('card').length,"
                    "label:$('reply-label').textContent,hint:$('reply').placeholder}))")

    def test_cards_replace_the_summary_and_drop_the_technical_lines(self):
        got = self.text(result(offers=[offer()], warnings=['The model summary mentioned amounts that were not verified: $9']))
        self.assertEqual(got['cards'], 1)
        for shown in ('Best matches', 'Alpha Shop', 'USD 100.00', 'listed price; VAT and delivery not checked',
                      'In stock|New|Exact match', 'Open at Alpha Shop'):
            self.assertIn(shown, got['text'])
        for gone in ('SUMMARY', 'model', '0.01', 'scout-1', 'Fully checked', 'reviewed', '2026-12-01', 'shopify_catalog'):
            self.assertNotIn(gone, got['text'])

    def test_unstated_condition_keeps_its_badge_and_other_gaps_stay(self):
        got = self.text(result(offers=[offer(condition='unknown', gaps=['new condition is not stated by the shop',
                                                                       'not confirmed: 5G'])]))['text']
        self.assertIn('Condition not confirmed', got)
        self.assertNotIn('|New', got)
        self.assertNotIn('new condition is not stated', got)
        self.assertIn('not confirmed: 5G', got)

    def test_only_cautions_are_coloured_and_new_needs_the_shops_word(self):
        self.assertIn('In stock|Used|Exact match', self.text(result(offers=[offer(condition='used')]))['text'])
        self.assertIn('Open box', self.text(result(offers=[offer(condition='open_box')]))['text'])
        kinds = node("const c=card(%s);console.log(JSON.stringify([c.find('caution').map(k=>k.textContent),"
                     "c.find('stop').map(k=>k.textContent)]))" % json.dumps(offer(condition='unknown', in_stock=False)))
        self.assertEqual(kinds, [['Condition not confirmed'], ['Out of stock']])
        self.assertEqual(node("console.log(JSON.stringify(card(%s).find('caution').length))" % json.dumps(offer())), 0)

    def test_at_most_three_close_alternatives_in_the_servers_order(self):
        got = self.text(result(offers=[offer('alternative', shop=f'Shop{i}') for i in range(6)]))
        self.assertEqual(got['cards'], 3)
        self.assertEqual(re.findall(r'Open at (Shop\d)', got['text']), ['Shop0', 'Shop1', 'Shop2'])
        self.assertIn('Close alternatives', got['text'])
        self.assertNotIn('Similar model', got['text'])   # not said again under that same heading
        self.assertIn("Scout's note, not checked: Looks right.", got['text'])

    def test_variant_shows_only_when_the_title_does_not_say_it(self):
        self.assertIn('Phone X 128GB - Black', self.text(result(offers=[offer(variant='Black')]))['text'])
        self.assertNotIn(' - 128gb', self.text(result(offers=[offer(variant='128gb')]))['text'])

    def test_no_match_is_one_line_without_what_was_checked(self):
        got = self.text(result('checked_unavailable', [offer('rejected')],
                               warnings=['Offers outside TechScout categories were excluded: Case']))
        self.assertEqual((got['text'], got['cards']), ("Scout couldn't find a matching offer.", 0))

    def test_out_of_stock_matches_say_so_and_are_not_listed(self):
        got = self.text(result('checked_unavailable', [offer('unavailable', in_stock=False)]))
        self.assertEqual((got['text'], got['cards']), ('The matching offers Scout found were out of stock.', 0))

    def test_a_stopped_search_never_reads_as_a_full_one(self):
        for warning, why in (('The model did not finish in time; x', 'ran out of time'),
                             ('The model did not finish: the ledger refused a model call (spending limit reached); x',
                              'spending limit'),
                             ('The model did not finish: its replies could not be used; x', 'could not be used'),
                             ('The model did not finish: the model service failed (timeout); x', 'AI service failed'),
                             ('', 'Scout stopped')):
            for status, offers in (('no_match', []), ('offers', [offer('alternative')]),
                                   ('checked_unavailable', [offer('rejected')])):
                got = self.text(result(status, offers, fallback=True, warnings=[warning] if warning else []))['text']
                self.assertIn('Scout stopped before finishing this search', got)
                self.assertIn(why, got)
                self.assertIn('may have missed offers', got)
                self.assertNotIn("couldn't find", got)

    def test_the_stopped_wording_matches_what_the_scout_records(self):
        from app.scout.agent import FALLBACK_WARNING
        for cause, why in (('time', 'ran out of time'), ('budget', 'spending limit'), ('replies', 'replies could not'),
                           ('service', 'AI service failed')):
            got = self.text(result('no_match', fallback=True, warnings=[FALLBACK_WARNING[cause] + '; rest']))['text']
            self.assertIn(why, got)

    def test_shops_that_could_not_be_searched_are_said(self):
        failed = dict(query='x', shops_asked=2, shops_answered=0, failed=dict(alpha='timeout', beta='timeout'))
        self.assertEqual(self.text(result('no_match', searches=[failed]))['text'],
                         "Scout couldn't search the shops this time.")
        got = self.text(result('no_match', searches=[dict(failed, shops_answered=1)]))['text']
        self.assertIn("couldn't find a matching offer", got)
        self.assertIn('not a full search', got)

    def test_the_buyers_own_link_shows_with_its_reason_when_excluded(self):
        outside = offer('rejected', outside_directory=True, shop='seller.example', downgrades=['over the stated maximum'])
        got = self.text(result('checked_unavailable', [outside, offer('rejected', shop='Hidden Shop')]))
        self.assertEqual(got['cards'], 1)
        for shown in ("couldn't find a matching offer", 'Your link: checked and excluded', 'Seller not reviewed by TechScout',
                      'over the stated maximum'):
            self.assertIn(shown, got['text'])
        self.assertNotIn('Hidden Shop', got['text'])
        got = self.text(result('checked_unavailable', [offer('rejected', downgrades=['used'])],
                               request=dict(text='Good deal? https://www.alpha.example/p/x/?ref=1')))
        self.assertEqual(got['cards'], 1)
        self.assertNotIn('Seller not reviewed by TechScout', got['text'])

    def test_the_buyers_listing_stays_apart_from_the_best_matches(self):
        got = self.text(result(offers=[offer(), offer('buyer_listing', outside_directory=True)]))['text']
        self.assertLess(got.index('Best matches'), got.index('Your link: a seller TechScout has not reviewed'))
        self.assertIn('Not a recommendation.', got)

    def test_lines_the_contract_needs_survive_the_hidden_summary(self):
        run = result(offers=[offer()], message='SUMMARY\nI could not read the link you sent (instagram.com): login.\n'
                     'Prices note\nDelivery is not offered.', scope=dict(excluded=[], declined=['delivery']),
                     buyer_links=[dict(host='instagram.com', status='login')])
        got = self.text(run)['text']
        self.assertIn('(instagram.com): login.', got)
        self.assertIn('Delivery is not offered.', got)
        self.assertNotIn('SUMMARY', got)
        self.assertNotIn('Prices note', got)
        self.assertIn("doesn't seem to exist", self.text(result('impossible', [offer('alternative')]))['text'])

    def test_every_link_line_names_its_host_as_the_page_expects(self):
        from app.scout import links
        from app.scout.language import t
        for status in (*links.UNREADABLE, *links.NO_SINGLE_PRICE, 'no_offer'):
            for lang in ('en', 'ar', 'arabizi'):
                self.assertIn('(shop.example)', t(f'link_{status}', lang, host='shop.example'), (status, lang))

    def test_out_of_scope_and_impossible_answers_still_explain(self):
        self.assertEqual(self.text(result('out_of_scope', message='TVs are not covered.'))['text'], 'TVs are not covered.')
        got = self.text(result('impossible', message='No such phone.'))['text']
        self.assertEqual(got, "Scout's note, not checked:|No such phone.")

    def test_a_question_is_asked_with_an_accessible_empty_reply_box(self):
        got = self.text(result('clarify', message='New or used?', question='New or used?'), live=True)
        self.assertEqual((got['text'], got['label'], got['hint']), ('New or used?', 'Your answer', ''))


@unittest.skipUnless(NODE, 'Node is not installed')
class SearchStateTests(unittest.TestCase):
    LIVE = ("live={id:'run-2',text:'Tablet Y',turns:[{role:'buyer',text:'Tablet Y'}],status:'running',"
            "events:[{kind:'turn',turn:1,at_s:1,notes:'looking'}],result:null,error:null};showLive(false);")
    STATE = ("const state=()=>({answer:$('answer').textContent,progress:!$('progress-box').hidden,dot:!$('busy-dot').hidden,"
             "replay:!$('which').hidden,conv:$('conv').textContent,open:$('recent').kids.filter(k=>k.attrs&&k.attrs['aria-current'])"
             ".map(k=>k.textContent),running:$('recent').find('running').map(k=>k.textContent),rows:$('recent').kids.map(k=>k.textContent)});")

    def saved(self, n=12):
        return (f"for(let i=0;i<{n};i++){{routes['/api/saved'].push({{index:i,run_id:'old-'+i,text:'Old '+i,status:'offers'}})}}"
                f"routes['/api/saved/0']={json.dumps(result('no_match', run_id='old-0'))};await loadSaved();")

    def test_a_past_search_can_be_opened_while_one_runs_and_the_run_comes_back(self):
        got = node(self.STATE + self.saved() + self.LIVE + "const a=state();await replay(0);const b=state();"
                   f"routes['/api/runs/run-2']={json.dumps(dict(status='done', events=[], error=None, result=result('no_match', [offer('unavailable')], run_id='run-2')))};"
                   "await poll('run-2');await settle();const c=state();openRow({run_id:'run-2',index:0});const d=state();"
                   "console.log(JSON.stringify([a,b,c,d]))")
        running, past, finished, back = got
        self.assertTrue(running['progress'] and running['dot'])
        self.assertEqual((running['running'], running['open']), (['Tablet Y'], ['Tablet Y']))
        self.assertEqual(len(running['rows']), 11)   # the running search and ten past ones
        self.assertIn('Past search. Prices and stock may have changed since.', past['answer'])
        self.assertEqual((past['progress'], past['dot'], past['replay'], past['open'], past['running']),
                         (False, True, True, ['Old 0'], ['Tablet Y']))
        self.assertEqual(finished['answer'], past['answer'])   # the finished run never overwrites what is open
        self.assertFalse(finished['dot'])
        self.assertIn('out of stock', back['answer'])
        self.assertFalse(back['replay'] or back['progress'])

    def test_a_failed_search_says_so_and_stays_in_the_list(self):
        got = node(self.STATE + self.LIVE + "routes['/api/runs/run-2']={status:'error',events:[],result:null,error:'The search could not run (X).'};"
                   "await poll('run-2');await settle();console.log(JSON.stringify(state()))")
        self.assertIn('could not run', got['answer'])
        self.assertEqual((got['progress'], got['dot'], got['running'], got['rows']), (False, False, [], ['Tablet Y']))

    def test_a_search_lost_by_a_restart_is_an_error_not_an_endless_wait(self):
        got = node(self.STATE + self.LIVE + "await poll('run-2');await settle();console.log(JSON.stringify(state()))")
        self.assertIn('The search was lost before it finished', got['answer'])
        self.assertFalse(got['dot'])

    def test_a_bare_answer_refusal_shows_no_text_but_other_refusals_do(self):
        from app.scout.server import VAGUE_ANSWER
        def said(detail):
            return node("globalThis.fetch=async()=>({ok:false,status:422,json:async()=>({detail:%s})});follows='run-1';"
                        "$('reply').value='yes';$('f2').handlers.submit({preventDefault(){}});await settle();"
                        "console.log(JSON.stringify([$('state2').textContent,$('reply').value,$('go2').disabled]))"
                        % json.dumps(detail))
        self.assertEqual(said(VAGUE_ANSWER), ['', 'yes', False])
        self.assertEqual(said('Too long.')[0], 'Too long.')

    def test_the_filter_narrows_recent_searches(self):
        got = node(self.STATE + self.saved() + "$('recent-find').click();$('recent-q').value='old 11';renderRecent();const a=state().rows;"
                   "$('recent-q').handlers.keydown({key:'Escape'});console.log(JSON.stringify([a,state().rows.length,$('recent-q').hidden]))")
        self.assertEqual(got, [['Old 11'], 10, True])

    def test_sidebar_and_recent_remember_being_closed(self):
        got = node("console.log(JSON.stringify([$('app').classList.contains('side-closed'),$('top-new').hidden,$('recent-body').hidden]))",
                   mem={'techscout-side': 'closed', 'techscout-recent': 'closed'})
        self.assertEqual(got, [True, False, True])

    def test_the_team_link_shows_only_in_a_marked_browser(self):
        probe = "console.log(JSON.stringify([$('team-nav').hidden,$('team-link').hidden]))"
        self.assertEqual(node(probe), [True, True])
        self.assertEqual(node(probe, mem={'techscout-team': '1'}), [False, False])


class MarkupTests(unittest.TestCase):
    def test_the_removed_parts_left_nothing_behind(self):
        for gone in ('Ask Scout', 'Lebanon · USD', 'name="design"', 'Design A', 'Design C', 'data-fill', 'Tell me what',
                     'verified prices', 'Workspace', 'Better tech. Smarter', 'Guest', 'view-offers', 'view-settings',
                     'data-page="offers"', 'data-page="settings"', '/api/offers', 'Search history', 'newest first',
                     'How Scout searched', 'Answer in a full sentence', 'reply-help', 'needs one more detail',
                     'Fully checked', 'Replay of saved run', 'model cost', 'Checked but out of stock'):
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


if __name__ == '__main__':
    unittest.main()
