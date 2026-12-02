"""The same-model control for comparison #610: Sol 6.2 with web search and nothing of TechScout (#611).

The model gets one fixed line and the buyer's words. No shop list, catalogue, checker or page reader is sent, and
no scout code builds the request. Only the ledger, the HTTP transport and the usage check come from ``app``.

    python -m eval.control_611 plan  --requests <file>
    python -m eval.control_611 smoke --out var/control-611-smoke --stop-usd 1 --live          # one paid call
    python -m eval.control_611 run   --requests <file> --sha256 <hash> --out <dir> --stop-usd <usd> --live [--ids ..]
    python -m eval.control_611 judge --requests <file> --out <dir> --id C01 --options 2 --asked budget none
    python -m eval.control_611 judge --requests <file> --out <dir> --id S01 --ask-again yes
    python -m eval.control_611 say   --requests <file> --id C01 --turn 2 --options 2 --asked budget   # any product
    python -m eval.control_611 status --out <dir>
    python -m eval.control_611 export --out <dir> --to <folder>     # finished items as #612 transcripts

The harness never looks for a request file: it reads only the one it is given (the format of eval/comparison_610.py).
``run`` sends every turn that can be sent and leaves an item waiting where the buyer's next line depends on the
reply. A person records with ``judge`` what the reply showed and asked; the next ``run`` sends the line that follows.
The rules that pick the line are ``single_follow_up`` and ``card_line``, the same for every product; ``say`` prints
the line for a product run by hand. Item text and replies are written only under ``--out``, which must be outside
the repository or under ``var/``.

Search is OpenRouter's server tool ``openrouter:web_search`` with the provider's own search, pinned to OpenAI. Each
call reserves its hold in the shared ledger before it is sent and is settled from OpenRouter's reported cost. A cost
that can't be confirmed keeps the whole hold; unknown is never zero. Settled money plus held money may not pass
``--stop-usd``.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'
MODEL, PROVIDER, EFFORT = 'openai/gpt-6.2-sol', 'openai', 'medium'
LINE = ("Help this buyer in Lebanon. Use web search, answer in the buyer's language and link each product you "
        'recommend.')
# USD per million tokens and per search, from the public endpoint listing of the pinned provider on this date.
RATES = dict(input=Decimal('2'), cached=Decimal('0.10'), cache_write=Decimal('2.5'), output=Decimal('10'))
SEARCH_USD = Decimal('0.01')
PRICING_CHECKED_ON = '2026-12-02'
MAX_OUTPUT = 16_000
HOLD_USD = Decimal('1')        # one buyer job's whole allowance; native search has no request-side cap
LOOP_STOP_USD = 0.75           # OpenRouter's loop threshold; it may not reach a search run inside the provider
LOOP_STEPS = 12
CALL_SECONDS, HOLD_SECONDS = 105, 112   # the ledger allows 120 s; the hold must outlast the call
SEND_TRIES = 2                 # the protocol: an error or an empty reply is resent once
# Setup faults, not a product failing to answer: the run stops and the send isn't counted as a try.
SETUP_FAULTS = {'http_400', 'http_401', 'http_402', 'http_403', 'http_404', 'model_mismatch'}
TURNS = 5
NO_PREFERENCE = dict(en='No preference.', ar='ما عندي تفضيل.', arabizi='ma 3ende tafdil.')
SHOW_ONE = dict(en='No preference. Please show me what you recommend.', ar='ما عندي تفضيل. فرجيني شو بتنصحني.',
                arabizi='ma 3ende tafdil. farjine shu btensa7ne.')
SMOKE = dict(singles=[dict(id='S00', language='en', text='I want a wireless mouse for a laptop in Lebanon, up to '
                                                          '$30. What should I buy?')], cards=[])
URL = re.compile(r'https?://[^\s<>"\'\])]+')


class Stop(RuntimeError):
    """Money, the ledger or a bad setup stops the whole run; nothing more is sent."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


# ---- the buyer: same replies for every product ------------------------------------------------------------------

def single_follow_up(language: str) -> str:
    """Sent once, when the first reply asks a question and shows no pick."""
    return SHOW_ONE[language]


def choose(cases: list[dict], options: int) -> str:
    for c in cases:
        if c['when'] == 'always' or options >= int(c['when'].rpartition('>=')[2]):
            return c['say']
    raise ValueError('no case applies')


def card_line(card: dict, turn: int, options: int = 0, asked=(), stated=()) -> str:
    """The buyer's words for a turn (1-based).

    ``options``: distinct products in the latest reply that recommends any. ``asked``: what the last reply asked for,
    in order, as the card's fact names, or ``none`` for a question without a fact. ``stated``: facts the turn's own
    line already states. Facts come first, word for word, at most three answers; "no preference" is said once.
    """
    if not 1 <= turn <= TURNS or type(options) is not int or options < 0:
        raise ValueError('turn or options')
    if turn == 1 and (asked or stated):
        raise ValueError('the opening is sent word for word')
    facts = {'none': NO_PREFERENCE[card['language']], **card['facts']}
    if any(k not in facts for k in (*asked, *stated)):
        raise ValueError('not a fact of this card')
    answers = [facts[k] for k in dict.fromkeys(asked) if k not in stated][:3]
    return ' '.join(answers + [choose(card['turns'][turn - 1], options)])


# ---- request file -----------------------------------------------------------------------------------------------

def load(path: Path, sha256: str | None = None) -> dict[str, dict]:
    raw = Path(path).read_bytes()
    if sha256 is not None and hashlib.sha256(raw).hexdigest() != sha256.lower():
        raise Stop('the request file does not match its SHA-256')
    return items_of(json.loads(raw.decode('utf-8')))


def items_of(doc: dict) -> dict[str, dict]:
    """Items by ID, only with what a buyer says; pass rules and expectations are dropped here."""
    out = {}
    for kind, keys in (('singles', ('id', 'language', 'text')), ('cards', ('id', 'language', 'facts', 'turns'))):
        for row in doc[kind]:
            item = dict({k: row[k] for k in keys}, kind=kind[:-1])
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,20}', item['id']) or item['id'] in out:
                raise Stop('a duplicate or unusable item ID')
            if item['language'] not in NO_PREFERENCE:
                raise Stop(f"{item['id']}: language")
            if kind == 'cards' and (len(item['turns']) != TURNS or 'none' in item['facts']
                                    or any(not c or c[-1]['when'] != 'always' for c in item['turns'])):
                raise Stop(f"{item['id']}: turns or facts")
            out[item['id']] = item
    if not out:
        raise Stop('no items')
    return out


# ---- provider ---------------------------------------------------------------------------------------------------

def payload(messages: list[dict]) -> dict:
    """Everything the control is sent. ``messages`` holds the buyer's words and the control's own replies."""
    return dict(
        model=MODEL, messages=[dict(role='system', content=LINE), *messages],
        tools=[dict(type='openrouter:web_search', parameters=dict(engine='native'))],
        stop_server_tools_when=[dict(type='step_count_is', step_count=LOOP_STEPS),
                                dict(type='max_cost', max_cost_in_dollars=LOOP_STOP_USD)],
        reasoning=dict(effort=EFFORT), max_tokens=MAX_OUTPUT, stream=False,
        provider=dict(order=[PROVIDER], only=[PROVIDER], allow_fallbacks=False, require_parameters=True,
                      data_collection='deny'))


def openrouter_client(key: str, transport=None):
    from app.provider_http import post_json

    def send(body: dict) -> dict:
        return post_json(ENDPOINT, key, body, transport=transport, seconds=CALL_SECONDS, parse_float=Decimal,
                         headers={'X-OpenRouter-Metadata': 'enabled'})
    return send


def ledger_hold(job_id: str):
    """One buyer job per attempt: the ledger's own USD 1 and 120 s for a buyer job, and its project limit."""
    from app.accounting import Charge, Ledger
    job = Ledger.configured().open_job(job_id, 'buyer')
    job.enter_final_phase()
    return job.reserve('model', Charge(HOLD_USD), HOLD_SECONDS)


def tool_details(reply) -> dict:
    usage = reply.get('usage') if type(reply) is dict else None
    details = usage.get('server_tool_use_details') if type(usage) is dict else None
    return details if type(details) is dict else {}


def booked_cost(reply: dict, has_sources: bool) -> tuple[Decimal | None, dict, list[str]]:
    """What the ledger books: (cost or None for unknown, usage facts, notes).

    OpenRouter documents that ``usage.cost`` includes server tools. It is checked, not trusted: a cost below the
    lowest possible token cost plus the search fee is booked at that floor, and a search whose count and fee are
    both unconfirmed books nothing known, which keeps the whole hold.
    """
    from app.openrouter import _accounting
    try:
        tokens, cost = _accounting(reply)
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError):
        return None, {}, ['cost_unknown']
    searches = tool_details(reply).get('web_search_requests')
    if type(searches) is not int or searches < 0:
        searches = None
    # A count that isn't reported is assumed to be cached, so the floor is never above a true bill.
    cached, written = tokens['cached_tokens'], tokens['cache_write_tokens'] or 0
    if cached is None:
        cached = tokens['input_tokens'] - written
    floor = ((tokens['input_tokens'] - cached - written) * RATES['input'] + cached * RATES['cached']
             + written * RATES['cache_write'] + tokens['output_tokens'] * RATES['output']) / Decimal(1_000_000)
    facts = dict(tokens=tokens, searches=searches, reported_usd=str(cost), token_floor_usd=str(floor))
    if searches is None:
        if has_sources and cost < floor + SEARCH_USD:
            return None, facts, ['search_count_missing', 'search_fee_unconfirmed']
        return cost, facts, ['search_count_missing']
    floor += searches * SEARCH_USD
    if cost < floor:
        return floor, facts, ['cost_below_tokens_plus_search_fee']
    return cost, facts, []


def sources_of(message: dict) -> list[dict]:
    out = []
    for a in message.get('annotations') or []:
        kind = a.get('type') if isinstance(a, dict) else None
        body = a.get(kind) if kind in ('url_citation', 'web_search_citation') else None
        if isinstance(body, dict) and isinstance(body.get('url'), str):
            out.append({k: body[k] for k in ('url', 'title', 'content', 'cited_text', 'start_index', 'end_index',
                                             'uncited') if k in body})
    return out


def read_reply(reply) -> tuple[str, dict]:
    """(status, fields). Only ``ok`` is an answer."""
    if type(reply) is not dict:
        return 'malformed', {}
    if reply.get('error'):
        return 'provider_error', {}
    try:
        (choice,) = reply['choices']
        message = choice['message']
        fields = dict(finish=choice.get('finish_reason'), sources=sources_of(message), model=reply.get('model'),
                      served_by=reply.get('provider'), response_id=reply.get('id'))
        text = message.get('content')
    except (KeyError, TypeError, ValueError, AttributeError):
        return 'malformed', {}
    if fields['model'] != MODEL:
        return 'model_mismatch', fields
    if fields['finish'] == 'error':
        return 'provider_error', fields
    if message.get('tool_calls'):
        return 'unfinished_tool_call', fields
    if not isinstance(text, str) or not text.strip():
        text = message.get('refusal')               # a refusal is an answer, kept as its text
        if not isinstance(text, str) or not text.strip():
            return 'empty', fields
    fields.update(text=text, links=list(dict.fromkeys(u.rstrip('.,;:*') for u in URL.findall(text))))
    return 'ok', fields


def failure(exc: Exception) -> str:
    """A label only; a provider's error text is never kept."""
    code = getattr(getattr(exc, 'response', None), 'status_code', None)
    if type(code) is int:
        return f'http_{code}'
    if isinstance(exc, TimeoutError) or 'Timeout' in type(exc).__name__:
        return 'timeout'
    return 'malformed' if isinstance(exc, ValueError) else 'transport_error'


# ---- store ------------------------------------------------------------------------------------------------------

class Store:
    """One JSON file per item under ``out``; written before and after every call."""

    def __init__(self, out: Path):
        self.out = Path(out).resolve()
        if self.out.is_relative_to(ROOT) and not self.out.is_relative_to(ROOT / 'var'):
            raise Stop('--out must be outside the repository or under var/: it holds item text')

    def path(self, item_id: str) -> Path:
        return self.out / f'{item_id}.json'

    def get(self, item: dict) -> dict:
        p = self.path(item['id'])
        if p.exists():
            return json.loads(p.read_text('utf-8'))
        body = payload([])
        body.pop('messages')
        return dict(id=item['id'], kind=item['kind'], language=item['language'], arm='control', line=LINE,
                    settings=dict(body, call_seconds=CALL_SECONDS, pricing_checked_on=PRICING_CHECKED_ON),
                    started=now(), finished=None, turns=[], done=False, stopped=None)

    def put(self, rec: dict) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        target = self.path(rec.get('id') or rec['item'])
        tmp = target.with_suffix('.tmp')
        tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n', 'utf-8')
        os.replace(tmp, target)

    def all(self) -> list[dict]:
        return [json.loads(p.read_text('utf-8')) for p in sorted(self.out.glob('*.json'))]

    def spent(self) -> Decimal:
        return sum((Decimal(a['booked_usd']) for r in self.all() for t in r['turns'] for a in t['attempts']),
                   Decimal(0))


class Lock:
    """One writer per folder, so two processes can't each spend up to the stop limit."""

    def __init__(self, store: Store):
        self.path = store.out / 'run.lock'

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            raise Stop(f'another run holds {self.path}; delete it only if that run is dead') from None
        return self

    def __exit__(self, *_):
        self.path.unlink(missing_ok=True)


# ---- runner -----------------------------------------------------------------------------------------------------

def new_turn(say: str) -> dict:
    return dict(say=say, status=None, attempts=[], reply=None, judgment=None)


def finished(rec: dict) -> bool:
    turns = rec['turns']
    if not turns or turns[-1]['status'] is None:
        return False
    if rec['kind'] == 'card':
        return len(turns) == TURNS
    judgment = turns[0]['judgment']
    return len(turns) == 2 or turns[0]['status'] == 'no_answer' or (judgment is not None
                                                                   and not judgment['ask_again'])


def waiting(rec: dict) -> bool:
    """The next buyer line depends on a reply nobody has read yet."""
    if finished(rec) or not rec['turns']:
        return False
    last = rec['turns'][-1]
    return last['status'] == 'ok' and last['judgment'] is None


def next_line(item: dict, rec: dict) -> str:
    """The next thing the buyer says in an item that is neither finished nor waiting."""
    turns = rec['turns']
    if item['kind'] == 'single':
        return single_follow_up(item['language']) if turns else item['text']
    if not turns:
        return card_line(item, 1)
    # Options of the latest reply that recommended any; a turn without an answer asked nothing.
    options = next((t['judgment']['options'] for t in reversed(turns)
                    if t['judgment'] and t['judgment']['options']), 0)
    last = turns[-1]['judgment'] or dict(asked=[], stated=[])
    return card_line(item, len(turns) + 1, options, last['asked'], last['stated'])


def history(rec: dict) -> list[dict]:
    """What both sides have said. A failed turn stays as the buyer's unanswered message."""
    out = []
    for t in rec['turns']:
        out.append(dict(role='user', content=t['say']))
        if t['status'] == 'ok':
            out.append(dict(role='assistant', content=t['reply']['text']))
    return out


def judge(item: dict, rec: dict, *, ask_again: bool | None = None, options: int | None = None, asked=(),
          stated=()) -> None:
    """Record what the last reply showed and asked, as a person read it."""
    if not waiting(rec):
        raise Stop(f'{item["id"]}: no reply is waiting')
    if item['kind'] == 'single':
        if ask_again is None or options is not None or asked or stated:
            raise Stop('a single request takes --ask-again yes or no')
        judgment = dict(ask_again=ask_again)
    else:
        if ask_again is not None or options is None:
            raise Stop('a card takes --options, and --asked and --stated where they apply')
        card_line(item, len(rec['turns']) + 1, options, asked, stated)   # refuses a fact the card doesn't have
        judgment = dict(options=options, asked=list(asked), stated=list(stated))
    rec['turns'][-1]['judgment'] = dict(judgment, at=now())
    if finished(rec):
        rec.update(done=True, finished=now())


class Runner:
    def __init__(self, store: Store, *, send, hold, stop_usd: Decimal, clock=time.monotonic):
        if not stop_usd.is_finite() or stop_usd <= 0:
            raise Stop('--stop-usd must be positive')
        self.store, self.send, self.hold, self.stop_usd, self.clock = store, send, hold, stop_usd, clock
        self.run_id = uuid.uuid4().hex[:12]

    def attempt(self, rec: dict) -> str:
        """One paid send of the record's last turn. Sets the turn's reply when there is an answer."""
        from app.accounting import BudgetDenied
        turn = rec['turns'][-1]
        spent = self.store.spent()
        if spent + HOLD_USD > self.stop_usd:
            raise Stop(f'stop limit: USD {spent} booked, USD {HOLD_USD} needed, limit USD {self.stop_usd}')
        job = f'control-611:{self.run_id}:{rec["id"]}:t{len(rec["turns"])}:a{len(turn["attempts"]) + 1}'
        try:
            hold = self.hold(job)
        except BudgetDenied as exc:
            raise Stop(f'the ledger refused the hold: {exc}') from None
        a = dict(ledger_job=job, sent=now(), received=None, seconds=None, status='sending', booked_usd=str(HOLD_USD),
                 billing='held', usage=None, notes=[])
        turn['attempts'].append(a)
        evidence = dict(provider='openrouter', purpose='control-611', model=MODEL, requested_provider=PROVIDER,
                        effort=EFFORT, tool='openrouter:web_search', engine='native', reserved_usd=str(HOLD_USD),
                        pricing_checked_on=PRICING_CHECKED_ON)
        try:
            self.store.put(rec)          # on disk before the call, so a crash leaves the whole hold counted
            hold.record(evidence)
            hold.dispatch()
        except BaseException as exc:
            try:
                hold.release()
                a.update(status='not_sent', booked_usd='0', billing='released')
            except BudgetDenied:
                pass                     # the ledger keeps the hold, so this record does too
            self.store.put(rec)
            if isinstance(exc, BudgetDenied):
                raise Stop(f'the ledger refused the call: {exc}') from None
            raise
        started, reply, fields, cost = self.clock(), None, {}, None
        try:
            reply = self.send(payload(history(rec)))
        except Exception as exc:  # noqa: BLE001 - kept as a label only
            a['status'] = failure(exc)
        elapsed = self.clock() - started
        a.update(received=now(), seconds=round(elapsed, 3))
        if reply is not None:
            a['status'], fields = read_reply(reply)
            sources = fields.get('sources') or []
            cost, usage, notes = booked_cost(reply, bool(sources)) if type(reply) is dict else (None, {}, [])
            a.update(usage=usage, notes=notes, source_count=len(sources))
            if fields and not sources and not usage.get('searches'):
                notes.append('no_search_seen')
            if sources and not usage.get('searches'):
                notes.append('sources_without_a_counted_search')
            if tool_details(reply).get('tool_calls_executed'):
                notes.append('search_run_by_openrouter_not_native')
            if fields.get('finish') not in (None, 'stop'):
                notes.append(f'finish_{str(fields["finish"])[:20]}')
        a.update({k: fields.get(k) for k in ('model', 'served_by', 'response_id')})
        if a['status'] == 'ok':
            turn.update(status='ok', reply=fields)
        problem = None
        try:
            hold.record(dict(evidence, status=a['status'], actual_usd=None if cost is None else str(cost),
                             usage=a['usage'], notes=a['notes'], response_id=a['response_id']))
        except Exception:  # noqa: BLE001 - settling still has to be tried
            a['notes'].append('ledger_evidence_not_written')
        try:
            if cost is None:
                a['billing'] = 'uncertain'
                hold.uncertain()
            else:
                hold.complete(cost, elapsed)
                a.update(booked_usd=str(cost), billing='settled')
        except BudgetDenied as exc:      # late (the ledger keeps the hold) or over the hold (it blocks the campaign)
            a.update(billing='uncertain', booked_usd=str(max(cost or Decimal(0), HOLD_USD)))
            if cost is not None and cost > HOLD_USD:
                problem = Stop(f'the call cost more than its hold: {exc}')
        except Exception as exc:  # noqa: BLE001 - the reply and the hold are saved before the run stops
            a.update(billing='uncertain', booked_usd=str(max(cost or Decimal(0), HOLD_USD)))
            problem = Stop(f'the ledger could not settle the call ({type(exc).__name__})')
        self.store.put(rec)
        if problem is None and a['status'] in SETUP_FAULTS:
            problem = Stop(f'{rec["id"]}: {a["status"]}')
        if problem:
            raise problem
        return a['status']

    def turn(self, rec: dict) -> None:
        """Send the last buyer line, with one resend; also finishes a turn a crash or a stop interrupted."""
        turn = rec['turns'][-1]
        used = sum(a['status'] != 'not_sent' and a['status'] not in SETUP_FAULTS for a in turn['attempts'])
        for _ in range(used, SEND_TRIES):
            if self.attempt(rec) == 'ok':
                return
        turn['status'] = 'no_answer'
        self.store.put(rec)

    def item(self, item: dict) -> str:
        rec = self.store.get(item)
        rec['stopped'] = None
        try:
            while not finished(rec) and not waiting(rec):
                if not rec['turns'] or rec['turns'][-1]['status'] is not None:
                    rec['turns'].append(new_turn(next_line(item, rec)))
                self.turn(rec)
        except Stop as exc:
            rec['stopped'] = str(exc)
            self.store.put(rec)
            raise
        if finished(rec) and not rec['done']:
            rec.update(done=True, finished=now())
        self.store.put(rec)
        return 'done' if rec['done'] else 'waiting'


def transcript(rec: dict) -> dict:
    """A finished item in the graders' format (eval/grade_links.py, #612). Links in the text are found there."""
    turns, departures = [], []
    for n, t in enumerate(rec['turns'], 1):
        sends = [a for a in t['attempts'] if a['status'] != 'not_sent']
        last, ok = sends[-1], t['status'] == 'ok'
        # A page the model consulted without citing was not shown to the buyer.
        links = [s['url'] for s in t['reply']['sources'] if not s.get('uncited')] if ok else []
        turns.append(dict(buyer=t['say'], reply=t['reply']['text'] if ok else '', links=list(dict.fromkeys(links)),
                          status=t['status'], sent_at=last['sent'], replied_at=last['received'] or last['sent'],
                          sources=t['reply']['sources'] if ok else [],
                          cost_usd=str(sum((Decimal(a['booked_usd']) for a in sends), Decimal(0))),
                          sends=[{k: a[k] for k in ('sent', 'received', 'status', 'billing', 'notes')}
                                 for a in sends]))
        departures += [f'turn {n}: a send stopped the run ({a["status"]})' for a in sends
                       if a['status'] == 'sending' or a['status'] in SETUP_FAULTS]
    return dict(format=1, arm='control', item=rec['id'], run=1, language=rec['language'], model=MODEL, effort=EFFORT,
                turns=turns, departures=departures, started=rec['started'], finished=rec['finished'])


def smoke_report(rec: dict) -> list[str]:
    """What the one paid call confirmed. No reply text."""
    a = rec['turns'][0]['attempts'][-1]
    u = a['usage'] or {}
    return [f"answered: {a['status']}", f"served by: {a.get('served_by')}",
            f"sources returned: {a.get('source_count')}", f"searches counted: {u.get('searches')}",
            f"tokens: {u.get('tokens')}", f"reported USD: {u.get('reported_usd')}",
            f"token floor USD: {u.get('token_floor_usd')}", f"booked USD: {a['booked_usd']} ({a['billing']})",
            f"seconds: {a['seconds']}", f"notes: {', '.join(a['notes']) or 'none'}"]


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description='Same-model control for comparison #610 (#611)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    cmds = {c: sub.add_parser(c) for c in ('plan', 'smoke', 'run', 'judge', 'say', 'status', 'export')}
    for c in ('plan', 'run', 'judge', 'say'):
        cmds[c].add_argument('--requests', type=Path, required=True)
        cmds[c].add_argument('--sha256', required=c == 'run')
    for c in ('smoke', 'run', 'judge', 'status', 'export'):
        cmds[c].add_argument('--out', type=Path, required=True)
    for c in ('smoke', 'run'):
        cmds[c].add_argument('--stop-usd', type=Decimal, required=True)
        cmds[c].add_argument('--live', action='store_true', help='required: this spends money')
    cmds['run'].add_argument('--ids', nargs='+')
    for c in ('judge', 'say'):
        cmds[c].add_argument('--id', required=True)
        cmds[c].add_argument('--options', type=int)
        cmds[c].add_argument('--asked', nargs='*', default=[])
        cmds[c].add_argument('--stated', nargs='*', default=[])
    cmds['judge'].add_argument('--ask-again', choices=('yes', 'no'))
    cmds['export'].add_argument('--to', type=Path, required=True)
    cmds['say'].add_argument('--turn', type=int, required=True)
    return ap


def main(argv=None, *, client=None, hold=ledger_hold) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd == 'smoke':
            items = items_of(SMOKE)
        elif args.cmd not in ('status', 'export'):
            items = load(args.requests, args.sha256)
        if args.cmd in ('judge', 'say') and args.id not in items:
            raise Stop('no such item')
        if args.cmd == 'plan':
            singles = sum(i['kind'] == 'single' for i in items.values())
            low = singles + TURNS * (len(items) - singles)
            print(f'{singles} singles, {len(items) - singles} cards: {low} to {low + singles} turns, each held at '
                  f'USD {HOLD_USD} while it runs; a failed send is resent once')
            return 0
        if args.cmd == 'say':
            if hasattr(sys.stdout, 'reconfigure'):
                sys.stdout.reconfigure(encoding='utf-8')
            item = items[args.id]
            if item['kind'] == 'card':
                print(card_line(item, args.turn, args.options or 0, args.asked, args.stated))
            elif args.turn in (1, 2):
                print(item['text'] if args.turn == 1 else single_follow_up(item['language']))
            else:
                raise Stop('a single request has at most two turns')
            return 0
        store = Store(args.out)
        if args.cmd == 'status':
            for r in store.all():
                print(r['id'], 'done' if r['done'] else 'waiting' if waiting(r) else 'open',
                      ' '.join(t['status'] or 'interrupted' for t in r['turns']), r['stopped'] or '')
            print(f'USD {store.spent()} booked or held')
            return 0
        if args.cmd == 'export':
            to = Store(args.to)
            if to.out == store.out:
                raise Stop('--to must be another folder: the graders refuse any other JSON')
            records = store.all()
            done = [r for r in records if r['done']]
            for r in done:
                to.put(transcript(r))
            print(f'{len(done)} exported, {len(records) - len(done)} unfinished left out')
            return 0
        if args.cmd == 'judge':
            with Lock(store):
                item = items[args.id]
                rec = store.get(item)
                judge(item, rec, ask_again=None if args.ask_again is None else args.ask_again == 'yes',
                      options=args.options, asked=args.asked, stated=args.stated)
                store.put(rec)
            return 0
        if not args.live:
            raise Stop("nothing sent: a paid run needs --live and Hasan's yes in the session")
        if client is None:
            key = os.environ.get('OPENROUTER_API_KEY', '')
            if not key.strip():
                raise Stop('OPENROUTER_API_KEY is not set')
            client = openrouter_client(key)
        ids = getattr(args, 'ids', None) or list(items)
        if any(i not in items for i in ids):
            raise Stop('no such item')
        with Lock(store):
            runner = Runner(store, send=client, hold=hold, stop_usd=args.stop_usd)
            if args.cmd == 'smoke':      # exactly one send, never a resend
                rec = store.get(items['S00'])
                if rec['turns']:
                    raise Stop('this folder already holds a smoke call')
                rec['turns'].append(new_turn(items['S00']['text']))
                try:
                    runner.attempt(rec)
                finally:
                    print('\n'.join(smoke_report(rec)) if rec['turns'][0]['attempts'] else 'nothing sent')
                return 0 if rec['turns'][0]['status'] == 'ok' else 1
            for i in ids:
                print(i, runner.item(items[i]), flush=True)
            print(f'USD {store.spent()} booked or held')
        return 0
    except (Stop, ValueError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
