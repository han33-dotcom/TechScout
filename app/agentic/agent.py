"""One buyer turn: the model works freely with tools, then code checks what it wrote.

Order of the loop: the agent reads the buyer's message, its list and the cards on screen; calls tools as it sees fit
(search our catalogue, LebTech, then the web; open shop pages; compare; change the list); and answers with
``final_answer``. Code checks the answer (``verify.check``) and sends any failure back; after ``ROUNDS`` checks, failed
picks are dropped. Limits per turn: ``TURN_SECONDS`` in all (at ``SOFT_SECONDS`` the agent must answer), ``MAX_TOOL_CALLS``
tool calls, ``MAX_WEB_SEARCHES`` web searches and ``TURN_USD`` of model spending.

Scout's own reader and search are reused (``app.scout.tools.Tools``): robots rules, per-shop limits and the reviewed
shop directory hold as in Scout. A shop outside the directory is opened once per page, as a buyer's link is (#368),
and its offers are labelled.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
import json
import re
import time
from typing import Callable
from urllib.parse import urlsplit

from app.agentic import listing, verify
from app.scout.language import carry_language

MODEL, PROVIDER, EFFORT = 'openai/gpt-6.2-sol', 'openai', 'medium'
TURN_SECONDS, SOFT_SECONDS = 120.0, 75.0      # answer at 75 s: development turns reached 112 s of 120
MAX_TOOL_CALLS, MAX_WEB_SEARCHES, MAX_LEBTECH, ROUNDS = 20, 2, 6, 3
TURN_USD = Decimal('0.80')
MODEL_HOLD_USD = Decimal('0.40')
MAX_OUTPUT = 8000
MAX_TOOL_CHARS, PAGE_CHARS = 8000, 5000
MAX_PROMPT_CHARS = 150_000

PROMPT = """You are a shopping assistant for buyers in Lebanon: phones, laptops, tablets, monitors, and headphones or
earbuds, from Lebanese sellers. The buyer buys on the shop's own site; you never order, reserve, pay or message a seller.

How to work
- Read the whole message and handle every part of it in this one reply.
- Keep the buyer's list current with update_list, quoting the buyer's own words. If the buyer clearly allows used
  items, raises or removes the budget, switches model or drops a need, apply it now: the buyer sees the change and can
  undo it: then call update_list with op "undo" for each field your last change touched. Ask a question only when the answer would change your pick, and always together with offers when you have any.
- Add a product to "rejected" only when the buyer turns it down or says they don't want it (quote their words); code
  then keeps it out unless they ask for it back. If they ask for another or a different option instead of the one you
  showed, offer something else and don't return to that one as your recommendation unless they come back to it.
  Asking for something cheaper, better or more is not a rejection: earlier offers stay available.
- In the list, "needs" holds only concrete product requirements the buyer stated (a spec, size, feature or colour).
  What the product is for goes in "use"; the product itself goes in "subject" or "exact_model"; never Lebanon or the
  seller.
- Find candidates by the kind of request. One exact model: find it with search_lebtech, then get_product_prices
  lists every Lebanese shop that has it, cheapest first, with each shop's own link; add search_catalogue. Needs and a
  budget: search_catalogue and cheapest_in_category. web_search is a last resort (at most 2 per turn).
- Search results are leads, not facts. Before you claim a price, stock, condition or spec, open the shop's own product
  page in this turn; open several at once with open_pages. If a shop's page won't open, try the same product at
  another shop. Comparison sites (LebTech and others) are not shop pages.
- "offers_shown" lists every offer shown so far, numbered as the buyer saw it in each reply. Use it for "the second
  one", "the cheapest", "the first one you showed" and the like; "cards_on_screen" is the latest reply's.
- You may call several tools at once. You have about 75 seconds and up to 6 LebTech calls a turn; when told time is
  up, answer with what you verified.
- A seller outside our reviewed shops is a pick only if its own page shows it sells in Lebanon (a +961 number, a
  Lebanese address or a .lb site); otherwise show it as an alternative or leave it out.

Rules
- "Under" and "up to" are hard limits on the listed price; "around" is a preference. New only unless the buyer
  allows used, refurbished or open-box. Call an item new only when the product's own data says so (its condition, title
  or description); a shop's badge or a word elsewhere on the page is not its condition. An offer whose page doesn't
  state the condition can still be recommended: make it a pick with condition not_stated and say so.
- Every product you recommend or link in the message is a pick or listed under "unverified". Numbers about a product
  (price, weight, battery, screen, storage) come only from a page you opened in this turn.
- Never invent a price. Prices are compared as the shops list them; say nothing about VAT, and don't quote delivery
  fees (if asked, say you compare listed prices and the buyer checks delivery on the shop's site).
- If nothing fits, say so plainly and put the nearest checked offers under "alternatives" with why they don't fit.
- Say "cheapest" (or "lowest price") only of the lowest price among the offers you checked, and say it is the
  cheapest you checked.
- Answer in the buyer's language (English, Arabic, or Lebanese Arabic in Latin letters), short and direct.

Your answer: call final_answer.
- message: your reply text. Don't repeat the offer lines; code adds them with their facts and links.
- picks: the products you recommend as meeting the request, best first: 2 or 3 when several fit, so the buyer can
  choose; 1 when only one does. Each from a page you opened in this turn, with price and currency as the page states
  them, stock (in_stock or not_stated), condition (new, used, refurbished, open_box or not_stated), and quotes copied
  exactly from the page for the price and for each claim you make.
- alternatives: checked offers that don't fully fit (why: over_budget, other_model, condition_unknown or other), in
  the same form as picks. They are shown labelled, never as recommendations.
- unverified: products you found but whose page did not open; they are shown without facts.
- question: one short question, or null.
Code checks every pick against its page and tells you what to fix."""

FUNCTIONS = [
    dict(name='update_list', description="Change the buyer's list. Each change needs a quote copied from the buyer's "
         'current message. op "undo" puts a field back to what it was before its last change (value null).', parameters=dict(type='object', properties=dict(changes=dict(type='array', items=dict(
             type='object', properties=dict(
                 field=dict(type='string', enum=list(listing.FIELDS)),
                 op=dict(type='string', enum=['set', 'add', 'remove', 'undo']),
                 value=dict(type=['string', 'number', 'null']),
                 quote=dict(type='string')), required=['field', 'value', 'quote']))), required=['changes'])),
    dict(name='search_catalogue', description="Search the reviewed Lebanese shops' catalogue. Returns leads.",
         parameters=dict(type='object', properties=dict(query=dict(type='string')), required=['query'])),
    dict(name='search_lebtech', description='LebTech: products across 160+ Lebanese shops with their lowest price and '
         'shop count. Leads only.', parameters=dict(type='object', properties=dict(
             query=dict(type='string'), category=dict(type='string', enum=['laptop', 'phone', 'tablet', 'monitor',
                                                                           'audio']),
             max_price_usd=dict(type='number')), required=['query'])),
    dict(name='get_product_prices', description="LebTech: every shop with this exact product in stock, cheapest first, "
         "with links to each shop's own product page.", parameters=dict(type='object', properties=dict(
             product=dict(type='string', description='A LebTech product id or lebtechlb.com product URL')),
             required=['product'])),
    dict(name='cheapest_in_category', description='LebTech: the cheapest products in stock in a category, with an '
         'optional budget and brand.', parameters=dict(type='object', properties=dict(
             category=dict(type='string', enum=['laptop', 'phone', 'tablet', 'monitor', 'audio']),
             max_price_usd=dict(type='number'), brand=dict(type='string')), required=['category'])),
    dict(name='price_history', description="LebTech: about 90 days of a product's lowest price.",
         parameters=dict(type='object', properties=dict(product=dict(type='string')), required=['product'])),
    dict(name='web_search', description='Search the web for Lebanese shop pages. Last resort; at most 2 per turn.',
         parameters=dict(type='object', properties=dict(query=dict(type='string')), required=['query'])),
    dict(name='open_page', description="Open a shop's product page now. Returns its facts and text; quotes must come "
         'from here.', parameters=dict(type='object', properties=dict(url=dict(type='string')), required=['url'])),
    dict(name='open_pages', description="Open up to 6 shops' product pages at once; the same as open_page for each.",
         parameters=dict(type='object', properties=dict(urls=dict(type='array', items=dict(type='string'),
                                                                   maxItems=6)), required=['urls'])),
    dict(name='compare', description='The facts of offers shown so far or opened in this turn, side by side.',
         parameters=dict(type='object', properties=dict(urls=dict(type='array', items=dict(type='string'))),
                         required=['urls'])),
    dict(name='final_answer', description='Your reply to the buyer. Code checks it before the buyer sees it.',
         parameters=dict(type='object', properties=dict(
             message=dict(type='string'),
             picks=dict(type='array', maxItems=verify.MAX_PICKS, items=dict(type='object', properties=dict(
                 url=dict(type='string'), title=dict(type='string'), price=dict(type='string'),
                 currency=dict(type='string', enum=['USD', 'LBP']),
                 stock=dict(type='string', enum=list(verify.STOCKS)),
                 condition=dict(type='string', enum=list(verify.CONDITIONS)),
                 quotes=dict(type='array', items=dict(type='object', properties=dict(
                     claim=dict(type='string', enum=['price', 'stock', 'condition', 'spec']), text=dict(type='string')),
                     required=['claim', 'text']))),
                 required=['url', 'title', 'price', 'currency', 'stock', 'condition', 'quotes'])),
             alternatives=dict(type='array', items=dict(type='object', properties=dict(
                 why=dict(type='string', enum=list(verify.WHY)), url=dict(type='string'), title=dict(type='string'),
                 price=dict(type='string'), currency=dict(type='string', enum=['USD', 'LBP']),
                 stock=dict(type='string', enum=list(verify.STOCKS)),
                 condition=dict(type='string', enum=list(verify.CONDITIONS)),
                 quotes=dict(type='array', items=dict(type='object', properties=dict(
                     claim=dict(type='string', enum=['price', 'stock', 'condition', 'spec']), text=dict(type='string')),
                     required=['claim', 'text']))),
                 required=['why', 'url', 'title', 'price', 'currency', 'stock', 'condition', 'quotes'])),
             unverified=dict(type='array', items=dict(type='object', properties=dict(
                 url=dict(type='string'), title=dict(type='string'), shop=dict(type='string')), required=['url'])),
             question=dict(type=['string', 'null'])), required=['message', 'picks'])),
]
TOOLS = [dict(type='function', function=f) for f in FUNCTIONS]


@dataclass
class Deps:
    """What a turn needs from outside. ``model(body, seconds)`` and ``web(query, seconds)`` are paid and booked by the
    caller, and return (reply, usd)."""
    model: Callable
    web: Callable
    tools_factory: Callable          # () -> app.scout.tools.Tools for this turn
    lebtech: object
    clock: Callable = time.monotonic
    now: Callable = verify.now


@dataclass
class Turn:
    status: str = 'running'
    reply: str = ''
    links: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    usd: Decimal = Decimal(0)
    rounds: int = 0
    forced: str | None = None
    # The checked answer as data, for a page that draws its own cards (app/scout/agentic_turns.py): the draft after
    # the last check, whether its message passed, the pages read in this turn and the list line. Not used by the evaluation.
    final: dict | None = None
    message_ok: bool = True
    pages: dict = field(default_factory=dict)
    list_line: str = ''


def run_turn(state: dict, buyer: str, history: list[dict], deps: Deps,
             cancelled: Callable[[], bool] = lambda: False) -> Turn:
    """One reply to ``buyer``. ``state`` (the list, the cards on screen, the language) is updated in place.
    ``cancelled()`` turns true when the buyer presses Stop: no model call or tool starts after that."""
    started, out = deps.clock(), Turn()
    turn_no = state.setdefault('turn', 0) + 1
    state['turn'] = turn_no
    lst = state.setdefault('list', listing.fresh())
    state['language'] = carry_language(state.get('language'), buyer)
    box = Box(state, buyer, deps, deps.tools_factory())
    context = dict(your_list={k: v for k, v in lst.items() if k not in ('sources', 'changes')},
                   offers_shown=state.get('shown', [])[-20:], cards_on_screen=state.get('cards', []),
                   time_utc=deps.now())
    messages = [dict(role='system', content=PROMPT), *history,
                dict(role='user', content=f"{buyer}\n\n[From code, not the buyer]\n{json.dumps(context, ensure_ascii=False)}")]
    calls = webs = lebtechs = 0
    while True:
        if cancelled():
            out.status = 'stopped'
            return out
        left = TURN_SECONDS - (deps.clock() - started)
        force = None
        if deps.clock() - started > SOFT_SECONDS:
            force = 'time'
        elif out.usd >= TURN_USD:
            force = 'money'
        elif calls >= MAX_TOOL_CALLS:
            force = 'tool calls'
        if left < 5:
            out.status = 'timeout'
            return out
        if force and not out.forced:
            out.forced = force
            messages.append(dict(role='user', content=f'[From code] Stop using tools ({force} is up): call final_answer '
                                                      'now with what you have verified.'))
        body = dict(model=MODEL, messages=_fit(messages), tools=TOOLS,
                    tool_choice=dict(type='function', function=dict(name='final_answer')) if force else 'auto',
                    reasoning=dict(effort=EFFORT), max_tokens=MAX_OUTPUT, stream=False,
                    provider=dict(order=[PROVIDER], only=[PROVIDER], allow_fallbacks=False, require_parameters=True,
                                  data_collection='deny'))
        try:
            reply, usd = deps.model(body, min(105.0, left - 2))
        except StopRun:
            raise
        except Exception as exc:  # noqa: BLE001 - one failed call fails the turn; the runner resends it once
            out.steps.append(dict(model_error=type(exc).__name__))
            out.status = 'model_error'
            return out
        out.usd += usd or 0
        if cancelled():      # the call was already sent: its cost counts, its answer is not used
            out.status = 'stopped'
            return out
        message = _message(reply)
        if message is None:
            out.status = 'malformed'
            return out
        calls_now = message.get('tool_calls') or []
        messages.append({k: v for k, v in message.items() if k in ('role', 'content', 'tool_calls', 'reasoning_details')}
                        | dict(role='assistant'))
        if not calls_now:
            messages.append(dict(role='user', content='[From code] Answer only by calling final_answer.'))
            out.forced = out.forced or 'no tool call'
            continue
        finals = [c for c in calls_now if c['function']['name'] == 'final_answer']
        others = [c for c in calls_now if c['function']['name'] != 'final_answer']
        results = {}
        if others:
            todo = []
            for c in others:
                name = c['function']['name']
                if force or calls >= MAX_TOOL_CALLS:
                    results[c['id']] = dict(error='no more tool calls in this turn: call final_answer')
                    continue
                if name == 'web_search':
                    if webs >= MAX_WEB_SEARCHES:
                        results[c['id']] = dict(error='web search limit reached for this turn')
                        continue
                    webs += 1
                if name in ('search_lebtech', 'get_product_prices', 'cheapest_in_category', 'price_history'):
                    if lebtechs >= MAX_LEBTECH:
                        results[c['id']] = dict(error='LebTech limit reached for this turn: open the shop pages you have')
                        continue
                    lebtechs += 1
                calls += 1
                todo.append(c)
            left = TURN_SECONDS - (deps.clock() - started)
            with ThreadPoolExecutor(max_workers=6) as pool:
                for c, (res, usd) in zip(todo, pool.map(
                        lambda c: (dict(error='stopped'), Decimal(0)) if cancelled() else box.run(c, left), todo)):
                    results[c['id']] = res
                    out.usd += usd
            out.steps += [dict(tool=c['function']['name'], ok='error' not in results[c['id']]) for c in others]
        for c in finals:
            out.rounds += 1
            draft = _args(c)
            if draft is not None:
                draft = verify.settle(draft, box.pages)      # the page's own prices from here on
            problems, failed = verify.check(draft, box.pages, lst, buyer) if draft is not None else (
                ['final_answer arguments are not valid JSON'], [])
            out.steps.append(dict(tool='final_answer', round=out.rounds, problems=len(problems)))
            if not problems or out.rounds >= ROUNDS:
                if draft is None:
                    out.status = 'malformed'
                    return out
                message_ok = not any(p.startswith('message:') for p in problems)
                final = verify.demote_outside(verify.strip_failed(draft, failed), box.pages)
                line = listing.line(lst, state['language'], turn_no)
                out.reply, out.links = verify.render(final, box.pages, state['language'], line, message_ok=message_ok)
                out.final, out.message_ok, out.pages, out.list_line = final, message_ok, box.pages, line
                out.status = 'ok'
                offers = [('pick', p) for p in final['picks']] + [('alternative', p) for p in final['alternatives']]
                cards = [dict(turn=turn_no, n=n, kind=kind, why=p.get('why'), url=p['url'], title=p.get('title'),
                              price=p['price'], currency=p['currency'], condition=p.get('condition'),
                              shop=box.pages[verify.key(p['url'])].shop,
                              read_at=box.pages[verify.key(p['url'])].read_at)
                         for n, (kind, p) in enumerate(offers, 1)]
                if cards:
                    state['cards'] = cards
                    state.setdefault('shown', []).extend(cards)
                out.steps[-1]['dropped'] = len(failed) if problems else 0
                return out
            results[c['id']] = dict(accepted=False, problems=problems,
                                    note=f'Fix these and call final_answer again ({ROUNDS - out.rounds} checks left).')
        for c in calls_now:
            messages.append(dict(role='tool', tool_call_id=c['id'],
                                 content=_cut(json.dumps(results.get(c['id'], dict(error='not run')), ensure_ascii=False,
                                                         default=str))))


class StopRun(RuntimeError):
    """The money limit of the run, or a ledger refusal: the run stops, nothing is lost."""


class Box:
    """The tools of one turn."""

    def __init__(self, state: dict, buyer: str, deps: Deps, tools):
        self.state, self.buyer, self.deps, self.tools = state, buyer, deps, tools
        self.pages: dict[str, verify.Page] = {}

    def run(self, call: dict, left: float) -> tuple[dict, Decimal]:
        name, args = call['function']['name'], _args(call)
        if args is None:
            return dict(error='arguments are not valid JSON'), Decimal(0)
        try:
            if name == 'update_list':
                return self.update_list(args.get('changes') or []), Decimal(0)
            if name == 'search_catalogue':
                return self.search_catalogue(str(args.get('query') or '')), Decimal(0)
            if name in ('search_lebtech', 'get_product_prices', 'cheapest_in_category', 'price_history'):
                tool = 'search_products' if name == 'search_lebtech' else name
                return self.deps.lebtech.call(tool, args), Decimal(0)
            if name == 'web_search':
                return self.deps.web(str(args.get('query') or ''), min(60.0, max(5.0, left - 10)))
            if name == 'open_page':
                return self.open_page(str(args.get('url') or '')), Decimal(0)
            if name == 'open_pages':
                urls = [u for u in args.get('urls') or [] if isinstance(u, str)][:6]
                with ThreadPoolExecutor(max_workers=6) as pool:
                    return dict(pages=list(pool.map(self.open_page, urls))), Decimal(0)
            if name == 'compare':
                return self.compare(args.get('urls') or []), Decimal(0)
        except StopRun:
            raise
        except Exception as exc:  # noqa: BLE001 - a tool failure is the agent's to handle
            return dict(error='tool_failure', reason=type(exc).__name__), Decimal(0)
        return dict(error='unknown tool'), Decimal(0)

    def update_list(self, changes: list) -> dict:
        lst = self.state['list']
        done = []
        for ch in changes[:10]:
            ok, why = listing.update(lst, ch if isinstance(ch, dict) else {}, self.buyer, self.state['turn'])
            done.append(dict(field=(ch or {}).get('field') if isinstance(ch, dict) else None, applied=ok, reason=why))
        return dict(results=done, list={k: v for k, v in lst.items() if k not in ('sources', 'changes')})

    def search_catalogue(self, query: str) -> dict:
        res = self.tools.search(query, None)
        res.pop('details', None)          # pages are opened with open_page, so their quotes are checked
        return res

    def open_page(self, url: str) -> dict:
        from app.scout.storefronts import FetchError
        host = (urlsplit(url).hostname or '').lower()
        if not url.startswith(('http://', 'https://')) or not host:
            return dict(error='give a full https:// product URL')
        if any(host.endswith(h) for h in verify.NOT_SHOPS):
            return dict(error="a comparison site is not a shop's page: open the shop's own product link")
        directory = self.tools._shop_for(url) is not None
        try:
            got = self.tools.open(url)
        except FetchError as exc:
            if exc.code != 'OUT_OF_DIRECTORY':
                return dict(error=exc.code, reason=exc.reason)
            self.tools.allow_link(url)      # a seller outside the directory: this one page, once
            try:
                got = self.tools.open(url)
            except FetchError as exc2:
                return dict(error=exc2.code, reason=exc2.reason)
        obs = self.tools.evidence.get(got.get('obs'))
        if obs is None:
            return dict(error=got.get('error') or 'not_read')
        page = page_of(obs, directory)
        self.pages[verify.key(url)] = page
        self.pages[verify.key(obs.url)] = page
        return dict(url=obs.url, shop=page.shop, reviewed_shop=directory, read_at=page.read_at, title=page.title,
                    variants=[dict(price=format(a, 'f'), currency=c) for a, c in page.prices][:12],
                    available=page.available[:12], conditions=page.conditions[:12],
                    vat_included_on_page=verify.vat_included(page), text=page.text[:PAGE_CHARS],
                    note='Quote the page exactly. Text past this point exists but is not shown.'
                    if len(page.text) > PAGE_CHARS else '')

    def compare(self, urls: list) -> dict:
        rows = []
        cards = {verify.key(c['url']): c for c in self.state.get('shown', []) + self.state.get('cards', [])}
        for u in [x for x in urls if isinstance(x, str)][:6]:
            p = self.pages.get(verify.key(u))
            if p is not None:
                rows.append(dict(url=u, shop=p.shop, title=p.title, read_at=p.read_at, opened_this_turn=True,
                                 prices=[format(a, 'f') + ' ' + c for a, c in p.prices][:6], available=p.available[:6],
                                 conditions=p.conditions[:6], text=p.text[:1500]))
            elif verify.key(u) in cards:
                rows.append(dict(cards[verify.key(u)], opened_this_turn=False,
                                 note='shown earlier: open_page it again before claiming anything new'))
            else:
                rows.append(dict(url=u, error='not opened in this turn and not on screen'))
        return dict(rows=rows)


def page_of(obs, directory: bool) -> verify.Page:
    """What code reads from one observation of Scout's reader."""
    product = obs.product
    text = obs.text + ('\n' + obs.meta['page_text'] if obs.meta.get('page_text') else '')
    if product is None:
        host = (urlsplit(obs.url).hostname or '').removeprefix('www.')
        title = obs.meta.get('title', '')
        # A page without product data: only its title is the product's own; a condition comes from a labelled row.
        return verify.Page(url=obs.url, shop=host, directory=directory, read_at=_iso(obs.observed_at), text=text,
                           title=title, core=title, conditions=row_conditions(title, text),
                           shown=statements(obs.meta, text))
    variants = product.variants or []
    prices = [(v.price, (v.currency or 'USD').upper()) for v in variants if v.price is not None]
    conds = [_condition(v.condition or product.condition) for v in variants] or [_condition(product.condition)]
    conds = [c for c in conds if c] or row_conditions(obs.text, text)
    return verify.Page(url=obs.url, shop=product.shop_name or obs.shop_id or '', directory=directory,
                       read_at=_iso(obs.observed_at), text=text, prices=prices,
                       available=[v.available for v in variants], conditions=conds,
                       title=product.title or '', core=obs.text, shown='\n'.join(filter(None, [
                           product.title, product.description, *(v.stock_text for v in variants),
                           statements(obs.meta, obs.meta.get('page_text') or '')])))


QUESTION = re.compile(r'[^.!?؟\n]*[?؟]')


def statements(meta: dict, text: str) -> str:
    """The page text that states something to a visitor: without what the page hides, its FAQ and help blocks
    (``pages.visible_meta`` keeps those apart), and without questions ("Is it in stock?")."""
    return QUESTION.sub('', meta.get('statement_text', meta.get('visible_text', text)))


def row_conditions(own: str, whole: str) -> list[str]:
    """Conditions stated in a labelled row ("Condition: New"): from the product's own data first; from the whole page
    only when the page names exactly one, so a shop's filter menu ("Condition: New / Used") never decides it."""
    for text in (own, whole):
        found = {_condition(m.group(1)) for m in verify.CONDITION_ROW.finditer(text or '')} - {None}
        if len(found) == 1 or (found and text is own):
            return sorted(found)
    return []


def _condition(raw) -> str | None:
    s = str(raw or '').casefold()
    if not s:
        return None
    for word, name in (('refurb', 'refurbished'), ('renew', 'refurbished'), ('مجدد', 'refurbished'),
                       ('mjadad', 'refurbished'), ('open', 'open_box'), ('used', 'used'), ('pre-owned', 'used'),
                       ('preowned', 'used'), ('like new', 'used'), ('like-new', 'used'), ('مستعمل', 'used'),
                       ('msta3mal', 'used'), ('new', 'new'), ('جديد', 'new'), ('jdid', 'new')):
        if word in s:
            return name
    return None


def _iso(dt) -> str:
    from datetime import timezone
    return dt.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _message(reply) -> dict | None:
    try:
        (choice,) = reply['choices']
        return dict(choice['message'])
    except (KeyError, TypeError, ValueError):
        return None


def _args(call: dict) -> dict | None:
    try:
        args = json.loads(call['function'].get('arguments') or '{}')
    except (ValueError, TypeError, KeyError):
        return None
    return args if isinstance(args, dict) else None


def _cut(text: str) -> str:
    return text if len(text) <= MAX_TOOL_CHARS else text[:MAX_TOOL_CHARS] + ' …[cut]'


def _fit(messages: list[dict]) -> list[dict]:
    """Keep the request under MAX_PROMPT_CHARS: the oldest tool results are shortened first."""
    total = sum(len(json.dumps(m, ensure_ascii=False, default=str)) for m in messages)
    if total <= MAX_PROMPT_CHARS:
        return list(messages)
    out = [dict(m) for m in messages]
    for m in out:
        if m.get('role') == 'tool' and total > MAX_PROMPT_CHARS:
            before = len(m['content'])
            m['content'] = m['content'][:600] + ' …[shortened]'
            total -= before - len(m['content'])
    return out
