"""The agentic experiment as the page's conversation engine, beside Scout (``TECHSCOUT_ENGINE=agentic``).

``TECHSCOUT_ENGINE`` picks who answers a conversation on the scout page: ``scout`` (the default, and anything that is
not ``agentic``) keeps Scout's own turns (``app/scout/conversation_turn.py``) exactly as they are; ``agentic`` answers
every typed message with one turn of the experiment (``experiments/agentic``, design in its README): the model works
freely with tools, then code checks what it wrote. Switching back is the same one line set to ``scout``.

What this module adds, and nothing more:
- a turn runner for the conversation API (``conversation_api.TurnRunner``): its limits, lanes, day spend, Stop and
  saving stay the API's;
- every model call and web search is held in the shared ledger before it is sent and settled at its reported cost; an
  unknown cost keeps its hold (as the experiment's own runner does). The turn also stays within the allowance the API
  reserved for it;
- the checked picks and alternatives become the page's offer cards (shop, title, price, stock, condition, link), drawn
  by the page's own card code. Only what the experiment's checker passed is shown with facts; "Exact match" is never
  claimed, because the experiment does not check identity.

The experiment's state between turns (the buyer's list, the offers shown) is saved with each reply in the
conversation file (``agentic`` on the scout message), so a restart loses nothing. Clicks have no meaning here: the
buyer types. Money is Decimal; times are UTC.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import itertools
import logging
import os
import threading
import time
from typing import Callable

from app.scout.conversation_api import TurnFailed, conversation_language

log = logging.getLogger(__name__)

ENGINE_ENV = 'TECHSCOUT_ENGINE'
ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'
WEB_PROMPT = ("Find product pages of shops in Lebanon for the query. List up to 6 as: shop - product - price as "
              "listed - URL of the shop's own product page. Only shops selling in Lebanon. No advice.")
MAX_HISTORY_TURNS = 8      # earlier buyer messages and replies sent with each turn (the newest ones)
MAX_STATE_SHOWN = 40       # offers kept in the saved state for "the second one" and the like
MIN_HOLD_USD = Decimal('0.05')   # below this much left, the turn stops instead of making another paid call
# A web search's own worst case: its server tools stop past USD 0.50 (``max_cost`` below), plus one more step and up to
# 3,000 output tokens. Holding it at this, not at the turn's whole allowance, leaves room for the turn to answer when a
# search fails or its cost is not stated (its whole hold is then kept, never zero).
WEB_HOLD_USD = Decimal('0.70')

TYPE_INSTEAD = {
    'en': 'Type what you would like, and I will look.',
    'ar': 'اكتب شو بدّك، وأنا بدوّر.',
    'arabizi': 'Ktob shu baddak, w ana bdawwer.',
}
NOT_CHECKED = {
    'en': "Also found, not checked (the page didn't open):",
    'ar': 'لقيت كمان، بس ما قدرت إفتح الصفحة لأتأكد:',
    'arabizi': 'La2et kamen, bas ma 2dert efta7 el safha:',
}


def engine(environ=os.environ) -> str:
    """'agentic' only when ``TECHSCOUT_ENGINE`` says so; Scout otherwise."""
    return 'agentic' if environ.get(ENGINE_ENV, '').strip().lower() == 'agentic' else 'scout'


# --------------------------------------------------------------------------------------------------------------------
# Paid calls


class Meter:
    """One turn's paid calls: each is held in the ledger before it is sent and settled at its reported cost. The turn
    stops (``StopRun``) before its holds would pass ``allowance`` (what the conversation API reserved for it)."""

    def __init__(self, hold: Callable, job_prefix: str, allowance: Decimal | None):
        self.hold, self.prefix, self.allowance = hold, job_prefix, allowance
        self.lock = threading.Lock()
        self.n = 0
        self.settled = Decimal(0)
        self.in_flight = Decimal(0)
        self.uncertain = False
        self.web = None

    def spent(self) -> Decimal:
        """What the turn has spent, holds still uncertain counted at their whole amount."""
        with self.lock:
            return self.settled + self.in_flight

    def paid(self, usd: Decimal, seconds: float, send: Callable, read_cost: Callable):
        """``send()`` makes the call; ``read_cost(reply)`` gives its USD or None. Returns (reply, booked USD)."""
        from app.accounting import BudgetDenied
        from experiments.agentic.agent import StopRun
        with self.lock:
            if self.allowance is not None:
                left = self.allowance - self.settled - self.in_flight
                if left < MIN_HOLD_USD:
                    raise StopRun('the turn reached its allowance')
                usd = min(usd, left)        # a call near the end of the allowance holds what is left
            self.n += 1
            job = f'{self.prefix}:{self.n}'
            self.in_flight += usd
        try:
            hold = self.hold(job, usd, min(112.0, seconds + 7))
        except BudgetDenied as exc:
            with self.lock:
                self.in_flight -= usd
            raise StopRun(f'the ledger refused the hold: {exc}') from None
        except Exception:
            with self.lock:
                self.in_flight -= usd
            raise
        from experiments.agentic import agent
        hold.record(dict(provider='openrouter', purpose='agentic-page', model=agent.MODEL, reserved_usd=str(usd)))
        hold.dispatch()
        started, reply, cost = time.monotonic(), None, None
        try:
            reply = send()
            cost = read_cost(reply)
        finally:
            with self.lock:
                self.in_flight -= usd
                try:
                    if cost is None:
                        hold.uncertain()
                    else:
                        hold.complete(cost, time.monotonic() - started)
                except BudgetDenied:
                    cost = None
                if cost is None:
                    self.uncertain = True
                    self.settled += usd
                else:
                    self.settled += cost
        return reply, (cost if cost is not None else usd)


def ledger_hold(job_id: str, usd: Decimal, seconds: float):
    """A buyer job in the shared ledger, as the page's searches use (one per paid call)."""
    from app.accounting import Charge
    from app.scout.__main__ import open_buyer_job, shared_ledger
    job = open_buyer_job(shared_ledger(), job_id)
    job.enter_final_phase()
    return job.reserve('model', Charge(usd), seconds)


def model_cost(reply) -> Decimal | None:
    """OpenRouter's reported cost of a model call; None (the hold stays uncertain) when it is not known."""
    from app.openrouter import _accounting
    from experiments.agentic import agent
    if type(reply) is not dict or reply.get('model') != agent.MODEL:
        raise ValueError('another model answered')
    try:
        return _accounting(reply)[1]
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError):
        return None


def web_cost(reply) -> Decimal | None:
    """A web search's cost, only when OpenRouter states how many searches it made; else unknown (kept as held)."""
    cost = model_cost(reply)
    details = (reply.get('usage') or {}).get('server_tool_use_details') if type(reply) is dict else None
    count = details.get('web_search_requests') if type(details) is dict else None
    return cost if type(count) is int and count >= 0 else None


def sources_of(message: dict) -> list[dict]:
    out = []
    for a in message.get('annotations') or []:
        kind = a.get('type') if isinstance(a, dict) else None
        body = a.get(kind) if kind in ('url_citation', 'web_search_citation') else None
        if isinstance(body, dict) and isinstance(body.get('url'), str):
            out.append(dict(url=body['url'], title=body.get('title')))
    return out


# --------------------------------------------------------------------------------------------------------------------
# The turn runner


class AgenticTurns:
    """``conversation_api.TurnRunner`` for ``TECHSCOUT_ENGINE=agentic``.

    shop_access() -> (web reader, ShopSearch), the same access and shop rules as Scout's searches; refresh(), when
    given, brings the catalogue up to date before a turn. Tests pass ``deps_factory(meter) -> agent.Deps`` (fakes)."""

    def __init__(self, *, shop_access: Callable, refresh: Callable | None = None, api_key: str | None = None,
                 hold: Callable = ledger_hold, deps_factory: Callable | None = None, lebtech=None):
        self.shop_access, self.refresh, self.hold = shop_access, refresh, hold
        self.api_key = api_key
        self.deps_factory = deps_factory
        self._lebtech = lebtech
        self._lock = threading.Lock()

    def lebtech(self):
        with self._lock:
            if self._lebtech is None:
                from experiments.agentic.lebtech import LebTech
                self._lebtech = LebTech()     # one per process: its spacing and cache are shared by every turn
            return self._lebtech

    def prepare(self, conversation: dict, turn: dict):
        return _Prepared(self, conversation, turn)

    def deps(self, meter: Meter):
        if self.deps_factory is not None:
            return self.deps_factory(meter)
        from app.provider_http import post_json
        from app.scout.evidence import Evidence
        from app.scout.tools import Tools
        from experiments.agentic import agent
        key = self.api_key or os.environ.get('OPENROUTER_API_KEY', '')
        if not key.strip():
            raise RuntimeError('OPENROUTER_API_KEY is not set')
        headers = {'X-OpenRouter-Metadata': 'enabled'}

        def model(body, seconds):
            return meter.paid(agent.MODEL_HOLD_USD, seconds,
                              lambda: post_json(ENDPOINT, key, body, seconds=seconds, parse_float=Decimal,
                                                headers=headers), model_cost)

        def web(query, seconds):
            if len(query.strip()) < 3:
                return dict(error='empty query'), Decimal(0)
            body = dict(model=agent.MODEL, messages=[dict(role='system', content=WEB_PROMPT),
                                                     dict(role='user', content=query[:300])],
                        tools=[dict(type='openrouter:web_search', parameters=dict(engine='native'))],
                        stop_server_tools_when=[dict(type='step_count_is', step_count=4),
                                                dict(type='max_cost', max_cost_in_dollars=0.5)],
                        reasoning=dict(effort='low'), max_tokens=3000, stream=False,
                        provider=dict(order=[agent.PROVIDER], only=[agent.PROVIDER], allow_fallbacks=False,
                                      require_parameters=True, data_collection='deny'))
            reply, usd = meter.paid(WEB_HOLD_USD, seconds,
                                    lambda: post_json(ENDPOINT, key, body, seconds=seconds, parse_float=Decimal,
                                                      headers=headers), web_cost)
            msg = (reply.get('choices') or [{}])[0].get('message') or {}
            return dict(text=str(msg.get('content') or '')[:4000], sources=sources_of(msg)[:10],
                        note='Leads only: open the shop pages before any claim.'), usd

        if self.refresh is not None:
            self.refresh()
        web_reader, search = self.shop_access()
        meter.web = web_reader          # its request count is the turn's shop requests

        def tools_factory():
            t = Tools(web_reader, search, Evidence())
            t.attach_terms = False                      # listed prices only: no delivery terms are read
            t.deadline = time.monotonic() + agent.TURN_SECONDS
            return t
        return agent.Deps(model=model, web=web, tools_factory=tools_factory, lebtech=self.lebtech())


class _Prepared:
    lane = 'search'          # every typed message may search and read shop pages
    spend_usd = '0'          # prepare reads nothing and calls no model

    def __init__(self, owner: AgenticTurns, conversation: dict, turn: dict):
        self.owner, self.conversation, self.turn = owner, conversation, turn
        self.text = (turn.get('text') or '').strip()
        self.lang = conversation_language(conversation, self.text or None)
        self.search_allowance_usd: Decimal | None = None   # set by the conversation API before run
        if not self.text:
            self.lane = 'quick'   # a click: nothing to search

    def run(self, emit, cancelled) -> dict:
        conv = self.conversation
        if not self.text:
            return dict(brief=conv['brief'], messages=[dict(kind='notice', text=TYPE_INSTEAD.get(self.lang,
                                                                                                TYPE_INSTEAD['en']))],
                        offers={}, spend_usd='0', searched=False, shop_requests=0, notice=None)
        from experiments.agentic import agent
        state, history = saved_state(conv), history_of(conv)
        meter = Meter(self.owner.hold, f'agentic:{conv["id"][:12]}:t{self.turn["n"]}', self.search_allowance_usd)
        try:
            deps = self.owner.deps(meter)
            result = agent.run_turn(state, self.text, history, deps)
        except agent.StopRun as exc:
            raise TurnFailed(str(exc), spend_usd=_money(meter.spent()), shop_requests=shop_requests(meter)) from None
        except Exception as exc:
            if meter.n:
                raise TurnFailed(type(exc).__name__, spend_usd=_money(meter.spent()),
                                 shop_requests=shop_requests(meter)) from None
            raise
        spend = _money(meter.spent())
        if result.status != 'ok' or result.final is None:
            log.warning('agentic turn ended %s (last steps: %s)', result.status, result.steps[-3:])
            raise TurnFailed(f'agentic turn {result.status}', spend_usd=spend, shop_requests=shop_requests(meter))
        emit(dict(type='progress', kind='writing'))
        return answer(conv, self.turn['n'], state, result, self.lang, spend, shop_requests(meter))


def shop_requests(meter: Meter) -> int:
    n = getattr(meter.web, 'requests', 0)
    return n if type(n) is int and n >= 0 else 0


def _money(value: Decimal) -> str:
    return format(max(value, Decimal(0)).normalize(), 'f')


def saved_state(conv: dict) -> dict:
    """The experiment's state after the newest reply that holds one (a failed turn saved none)."""
    for m in reversed(conv.get('messages') or []):
        if m.get('role') == 'scout' and isinstance(m.get('agentic'), dict):
            return copy.deepcopy(m['agentic'])
    return {}


def history_of(conv: dict) -> list[dict]:
    """Earlier buyer messages and replies as the model saw them, the newest ``MAX_HISTORY_TURNS`` turns."""
    out, turns = [], {}
    for m in conv.get('messages') or []:
        t = turns.setdefault(m.get('turn'), dict(buyer=None, reply=None))
        if m.get('role') == 'buyer' and m.get('text'):
            t['buyer'] = m['text']
        elif m.get('role') == 'scout' and isinstance(m.get('agentic_reply'), str):
            t['reply'] = m['agentic_reply']
    for n in sorted(k for k in turns if isinstance(k, int))[-MAX_HISTORY_TURNS - 1:]:
        t = turns[n]
        if t['buyer'] and t['reply']:
            out += [dict(role='user', content=t['buyer']), dict(role='assistant', content=t['reply'])]
    return out


def answer(conv: dict, n: int, state: dict, result, lang: str, spend: str, requests: int = 0) -> dict:
    """The conversation API's TurnOutput from one checked agentic turn."""
    from experiments.agentic import verify
    final, pages = result.final, result.pages
    words = verify.WORDS.get(lang, verify.WORDS['en'])
    offers = {oid: dict(entry, state='earlier') for oid, entry in (conv.get('offers') or {}).items()
              if entry.get('state') == 'current'}
    taken = {int(k[1:]) for k in conv.get('offers') or {}}
    ids = (f'o{i}' for i in itertools.count(1) if i not in taken)
    shown = []
    rows = [('best', p) for p in final.get('picks') or []] + [('alternative', p) for p in final.get('alternatives') or []]
    for number, (tier, p) in enumerate(rows, 1):
        page = pages.get(verify.key(p['url']))
        price = verify.money(p.get('price'))
        if page is None or price is None:
            continue
        oid = next(ids)
        offer = dict(engine='agentic', tier=tier, shop=page.shop, title=' '.join(str(p.get('title') or page.title or
                                                                                      'product').split())[:140],
                     url=p['url'], price=f'{price:.2f}', currency=str(p.get('currency') or 'USD').upper(),
                     in_stock=True if p.get('stock') == 'in_stock' else None,
                     condition=p.get('condition') if p.get('condition') in verify.CONDITIONS else 'not_stated',
                     outside_directory=not page.directory,
                     price_note=words['vat'] if verify.vat_included(page) else None,
                     gaps=[words[p['why']]] if tier == 'alternative' and p.get('why') in verify.WHY + (verify.OUTSIDE,)
                     else [])
        offers[oid] = dict(number=number, state='current', offer=offer, read_at=page.read_at)
        shown.append(oid)
    lines = [final['message'].strip() if result.message_ok and (final.get('message') or '').strip()
             else (words['fallback'] if final.get('picks') else words['none'])]
    unverified = [u for u in final.get('unverified') or [] if isinstance(u, dict) and isinstance(u.get('url'), str)]
    if unverified:
        lines.append(NOT_CHECKED.get(lang, NOT_CHECKED['en']) + '\n' + '\n'.join(
            '- ' + ' '.join(str(u.get('title') or u['url']).split())[:120] + (f" ({u['shop']})" if u.get('shop') else '')
            + f" {u['url']}" for u in unverified[:5]))
    if (final.get('question') or '').strip():
        lines.append(final['question'].strip())
    lines.append(result.list_line)
    state = dict(state, shown=(state.get('shown') or [])[-MAX_STATE_SHOWN:])
    message = dict(kind='options' if shown else 'answer', text='\n\n'.join(x for x in lines if x), lines=lines,
                   offers=shown, agentic=state, agentic_reply=result.reply)
    return dict(brief=conv['brief'], messages=[message], offers=offers, spend_usd=spend, searched=True,
                shop_requests=requests, notice=None)
