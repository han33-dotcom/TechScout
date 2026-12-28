"""Compare the turn modes on the mixed development conversations, live (#585, design revision row 1).

Usage (paid and live, as ``eval.run_dev_conversations``; needs the team's yes in the session that runs it):

    python -m eval.run_mixed_conversations --inference <inference.json> --cap 5.00 --out <folder>
        [--modes table hybrid steps] [--six hybrid] [--only M1 M2]

The conversations and their pass rules are pre-registered in `acceptance/scout/reader-583/development-mixed/`
(``conversations.json`` and ``README.md``). Each conversation's first message runs **once** (the first search does not
depend on the mode); the stored conversation is then copied once per mode (``fork``), and the later messages are sent
to each copy with that mode, so every mode answers the same cards. The order follows the README's priority: for each
conversation the first search, then ``table`` and ``hybrid``; then ``steps`` on every conversation; then the six
development conversations of #592 on ``--six`` (``eval.run_dev_conversations.run_conversation``), while money is left.

Money: every model call (reader and runs) is reserved against one cap for the whole process (``CapBudget``): a call
whose worst case would take the total past ``--cap`` is refused before it is sent, so the cap holds whatever happens. A
conversation starts only when its expected cost (``EXPECTED``) still fits, so a refusal is unlikely; a conversation that
had a call refused is marked ``cut`` and left out of the comparison. The page's daily limit (``DAY_USD``) is lifted in
this process so its allowance is the same for every mode; ``--cap`` replaces it.

Marking: rules 1-3 by ``eval.run_dev_conversations.mark_turn`` on every turn; each part of a turn's ``check`` by
``mark_part`` (``ok``, ``fail`` or ``review``, with the evidence). A ``review`` is judged by a person from the record,
conservatively, in the README.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
CONVERSATIONS = ROOT / 'acceptance/scout/reader-583/development-mixed/conversations.json'
POSITION = {'first': 1, 'second': 2, 'third': 3}
# What a conversation is expected to cost at most in normal runs, by phase: it starts only when this still fits under
# the cap (the hard limit is per call, in CapBudget).
EXPECTED = {'base': Decimal('0.25'), 'table': Decimal('0.30'), 'hybrid': Decimal('0.45'), 'steps': Decimal('0.55'),
            'six': Decimal('0.50')}


# ------------------------------------------------------------------------------------------------------- the cap
class Spend:
    """What this process has spent on model calls: known costs, plus every call of unknown cost at its worst case."""

    def __init__(self, cap: Decimal, spent: Decimal = Decimal('0')):
        self.cap, self.spent, self.held, self.refused = cap, spent, Decimal('0'), 0
        self.lock = threading.Lock()

    def total(self) -> Decimal:
        with self.lock:
            return self.spent + self.held


class CapBudget:
    """A model call's budget that first reserves its worst case against the process's ``Spend``: refused (None, as the
    ledger refuses) when it would pass the cap. Everything else is the wrapped budget's."""

    def __init__(self, inner, spend: Spend):
        object.__setattr__(self, '_inner', inner)
        object.__setattr__(self, '_spend', spend)

    def reserve_spend(self, amount):
        s = self._spend
        if amount is None:
            return self._inner.reserve_spend(None) if self._inner is not None else None
        want = Decimal(str(amount))
        with s.lock:
            if s.spent + s.held + want > s.cap:
                s.refused += 1
                return None
            s.held += want
        reservation = self._inner.reserve_spend(amount) if self._inner is not None else None
        if reservation is None:
            with s.lock:
                s.held -= want
            return None
        return _CapHeld(s, reservation, want)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)


class _CapHeld:
    def __init__(self, spend: Spend, inner, want: Decimal):
        self._spend, self._inner, self._want, self._open = spend, inner, want, True

    def commit(self, actual):
        self._inner.commit(actual)
        cost = None
        try:
            cost = Decimal(str(actual)) if actual is not None else None
        except (InvalidOperation, ValueError):
            pass
        if cost is None or not cost.is_finite() or cost < 0 or cost > self._want:
            cost = self._want   # unknown or odd: counted at its worst case
        self._close(cost)

    def release(self):
        self._inner.release()
        self._close(Decimal('0'))

    def _close(self, cost: Decimal) -> None:
        with self._spend.lock:
            if self._open:
                self._open = False
                self._spend.held -= self._want
                self._spend.spent += cost

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install_cap(turns, spend: Spend) -> None:
    """Route every model call of the conversation's turns (the reader and each run) through ``CapBudget``."""
    reader_budget, runner_factory = turns.reader_budget, turns.runner_factory

    def wrap(budget):
        return None if budget is None else CapBudget(budget, spend)   # no ledger (offline tests): nothing to cap
    if reader_budget is not None:
        turns.reader_budget = lambda run_id: wrap(reader_budget(run_id))

    def capped_runner():
        runner = runner_factory()
        inner = getattr(runner, 'budget_factory', None)
        if inner is not None:
            def factory(run_id):
                budget, job = inner(run_id)
                return wrap(budget), job
            runner.budget_factory = factory
        return runner
    turns.runner_factory = capped_runner


# ------------------------------------------------------------------------------------------------------ marking
def money(value) -> Decimal | None:
    from eval.run_dev_conversations import money as m
    return m(value)


def card_at(lists: dict, turn: int, position: int) -> str | None:
    cards = lists.get(turn) or []
    return cards[position - 1] if 0 < position <= len(cards) else None


def reply_text(state: dict, n: int) -> str:
    from eval.run_dev_conversations import turn_messages
    return '\n'.join(str(m.get('text') or '') for m in turn_messages(state, n))


def read_in_turn(entry: dict, started: datetime) -> bool:
    from eval.run_dev_conversations import parse_time
    times = [parse_time(entry.get('read_at')), parse_time((entry.get('recheck') or {}).get('at'))]
    return any(t is not None and t >= started for t in times)


def named(state: dict, n: int, oid: str, text: str) -> bool:
    from eval.run_dev_conversations import shown_in_turn, title_of
    if oid in shown_in_turn(state, n):
        return True
    entry = (state.get('offers') or {}).get(oid) or {}
    number = entry.get('number')
    title = title_of(state, oid).lower()[:25]
    return bool((number is not None and re.search(rf'(?<!\d){number}\.\s', text)) or (title and title in text.lower()))


def mark_part(part: dict, n: int, state_before: dict, state: dict, brief: dict, lists: dict, started: datetime,
              searched: bool) -> dict:
    """One part of a turn's check: ``ok``, ``fail`` or ``review`` (a person decides from the record), with why."""
    from eval.run_dev_conversations import offer_of, shown_in_turn, title_of, turn_messages
    k = part.get('from_turn', n)
    text = reply_text(state, n)
    kinds = [m.get('kind') for m in turn_messages(state, n)]
    out = dict(part=part, mark='ok', why=[])

    def mark(level, why):
        out['why'].append(why)
        if level == 'fail' or (level == 'review' and out['mark'] == 'ok'):
            out['mark'] = level
    if part['kind'] == 'list':
        field = part['field']
        if field == 'rejected':
            oid = card_at(lists, k, part['position'])
            rejected = [r for r in brief.get('rejected') or [] if isinstance(r, dict)]
            if oid is None:
                mark('fail', f'no card at position {part["position"]} before turn {k}')
            elif not any(r.get('offer') == oid for r in rejected) and \
                    ((state.get('offers') or {}).get(oid) or {}).get('state') != 'rejected':
                mark('fail', f'{oid} not rejected; list rejections {rejected}')
            else:
                out['why'].append(f'{oid} rejected')
        elif 'equals' in part:
            have = brief.get(field)
            if str(have) != str(part['equals']):
                mark('fail', f'list {field} {have!r}, wanted {part["equals"]!r}')
        elif 'has' in part:
            rx = re.compile(part['has'], re.I)
            hard = [r.get('text', '') for r in brief.get('requirements') or [] if r.get('hard')]
            soft = [r.get('text', '') for r in brief.get('requirements') or [] if not r.get('hard')] + \
                list(brief.get('preferences') or []) + [brief.get('exact_model') or '']
            if any(rx.search(t) for t in hard):
                out['why'].append(f'hard requirement {hard}')
            elif any(rx.search(str(t)) for t in soft):
                mark('review', f'only as a wish or model: {soft}')
            else:
                mark('fail', f'not in the list: requirements {brief.get("requirements")}, '
                             f'preferences {brief.get("preferences")}')
    elif part['kind'] == 'about':
        positions = part.get('positions') or []
        cards = [card_at(lists, k, p) for p in positions] if positions else list(lists.get(k) or [])
        if not cards or any(c is None for c in cards):
            mark('fail', f'no card at positions {positions} before turn {k}')
        else:
            for oid in cards:
                entry = (state.get('offers') or {}).get(oid) or {}
                if not read_in_turn(entry, started):
                    mark('fail', f'{oid} not re-read in this turn (read_at {entry.get("read_at")})')
                elif not named(state, n, oid, text):
                    mark('review', f'{oid} re-read but not named in the reply')
        if 'question' in kinds and not any(x in kinds for x in ('answer', 'options')):
            mark('fail', 'Scout asked a question instead')
        elif not re.search(part['says'], text, re.I):
            mark('review', f'reply does not match {part["says"]!r}')
        elif part.get('judge'):
            mark('review', 'matches; a person judges whether it answers')
    elif part['kind'] == 'options':
        excluded = {card_at(lists, k, p) for p in part.get('not_positions') or []} - {None}
        cards = [oid for oid in shown_in_turn(state, n) if oid not in excluded
                 and ((state.get('offers') or {}).get(oid) or {}).get('state') == 'current']
        if not cards:
            if searched and 'question' not in kinds:
                mark('review', 'no card shown after a search: a correct "nothing found"?')
            else:
                mark('fail', f'no option shown (kinds {kinds}, searched {searched})')
        else:
            out['cards'] = [dict(id=oid, title=title_of(state, oid), price=offer_of(state, oid).get('price'))
                            for oid in cards]
            if part.get('title_has'):
                rx = re.compile(part['title_has'], re.I)
                if not any(rx.search(title_of(state, oid)) for oid in cards):
                    mark('review', f'no shown title matches {part["title_has"]!r}')
            if part.get('cheaper_than'):
                ref = card_at(lists, k, part['cheaper_than'])
                ref_price = money(offer_of(state_before, ref).get('price')) if ref else None
                prices = [money(offer_of(state, oid).get('price')) for oid in cards]
                if ref_price is None:
                    mark('review', 'no reference price')
                elif not any(p is not None and p < ref_price for p in prices):
                    mark('fail', f'none cheaper than {ref} at {ref_price}: {prices}')
            if part.get('judge'):
                mark('review', f'a person judges: {part["judge"]}')
    return out


def turn_mark(parts: list[dict]) -> str:
    marks = [p['mark'] for p in parts]
    return 'fail' if 'fail' in marks else ('review' if 'review' in marks else 'ok')


# --------------------------------------------------------------------------------------------------------- running
def fork(service, cid: str) -> tuple[str, str]:
    """A copy of a stored conversation under a new id and write key, as it stood (its list, cards, messages and
    counters, so the conversation's own limits are the same in every copy)."""
    base = service.store.get(cid)
    conv, key = service.store.create()
    for f in ('turn', 'brief', 'brief_done', 'messages', 'offers', 'counters', 'client_ids'):
        setattr(conv, f, copy.deepcopy(getattr(base, f)))
    conv.status, conv.running = 'idle', None
    service.store.save(conv, expects=conv.version)
    return conv.id, key


def rejections_for(spec_turn: dict, lists: dict, state: dict, n: int) -> list[dict]:
    from eval.run_dev_conversations import offer_of, page_of, title_of
    out = []
    k = spec_turn['check'].get('rejected_from_turn', n)
    for r in spec_turn['check'].get('rejected') or []:
        m = re.match(r'(first|second|third) offer shown', r)
        oid = card_at(lists, k, POSITION[m.group(1)]) if m else None
        if m and oid:
            out.append(dict(kind='offer', offer=oid, url=page_of(offer_of(state, oid).get('url')),
                            title=title_of(state, oid), said=r))
        elif m:
            out.append(dict(kind='missing', said=r))
        else:
            out.append(dict(kind='words', words=r.lower(), said=r))
    return out


def run_turns(client, service, recorder, spec: dict, label: str, *, start: int, cid: str | None = None,
              key: str | None = None, lists: dict | None = None, log=print) -> dict:
    """Send turns ``start``.. of ``spec`` (1-based) to the conversation ``cid`` (a new one when None) and mark them."""
    from app.scout.conversation_api import KEY_HEADER
    from eval.run_dev_conversations import (SAME, is_failure_notice, mark_turn, newest_list, offer_of, shown_in_turn,
                                            spent_of, stored, title_of, turn_messages, wait_turn)
    lists = dict(lists or {})
    state = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json() if cid else {}
    rejections: list[dict] = []
    turns = []
    spent_start = spent_of(stored(service, cid)) if cid else Decimal(0)
    t0 = time.time()
    for i in range(start - 1, len(spec['turns'])):
        spec_turn, n = spec['turns'][i], i + 1
        text = spec_turn['text']
        before = copy.deepcopy(state)
        lists[n] = newest_list(before, n) if before else []
        conv = stored(service, cid) if cid else None
        spent_before = spent_of(conv) if conv else Decimal(0)
        requests_before = conv.counters['shop_requests'] if conv else 0
        searches_before = conv.counters['searches'] if conv else 0
        # Read times are stamped to the second: a read in the same second as the message counts as in the turn.
        started = datetime.now(timezone.utc).replace(microsecond=0)
        t = time.time()
        error = None
        client_id = f'{spec["id"]}-{label}-c{n}'
        if cid is None:
            r = client.post('/api/conversations', json=dict(text=text, client_id=client_id), headers=SAME)
            if r.status_code != 202:
                error = f'create refused {r.status_code}: {r.text[:200]}'
            else:
                cid, key = r.json()['conversation'], r.json()['key']
        else:
            r = client.post(f'/api/conversations/{cid}/messages', headers={**SAME, KEY_HEADER: key},
                            json=dict(client_id=client_id, expects=state['version'], text=text))
            if r.status_code != 202:
                error = f'message refused {r.status_code}: {r.text[:200]}'
        if cid is None:
            turns.append(dict(turn=n, text=text, error=error))
            break
        if error is None:
            state, error = wait_turn(client, cid, key, n, {**SAME, KEY_HEADER: key})
        else:
            state = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
        seconds = round(time.time() - t, 1)
        conv = stored(service, cid)
        brief = conv.brief
        rec = recorder.turns.get((cid, n), {})
        requests = conv.counters['shop_requests'] - requests_before
        searched = conv.counters['searches'] > searches_before or bool(rec.get('searched'))
        if 'rejected' in spec_turn['check']:
            known = {r['said'] for r in rejections}
            rejections += [r for r in rejections_for(spec_turn, lists, before or state, n) if r['said'] not in known]
        notice = [m['text'] for m in turn_messages(state, n) if m.get('kind') == 'notice']
        if error is None and notice and is_failure_notice(notice[0]):
            error = f'notice: {notice[0][:120]}'
        m = mark_turn(spec_turn, _expected(spec, i), state, brief, n, started, rejections, shop_requests=requests,
                      searched=searched, error=error)
        parts = [mark_part(p, n, before, state, brief, lists, started, searched)
                 for p in spec_turn['check'].get('parts') or []]
        shown = m['shown']
        turns.append(dict(
            turn=n, kind=spec_turn.get('kind'), text=text, check=spec_turn['check'], seconds=seconds, error=error,
            spend_usd=str(spent_of(conv) - spent_before), status=state.get('status'), plan=rec.get('plan_kind'),
            lane=rec.get('lane'), reader=rec.get('reading'), search=rec.get('search'), scout=turn_messages(state, n),
            list_before=lists[n],
            shown=[dict(id=oid, number=state['offers'][oid].get('number'), state=state['offers'][oid].get('state'),
                        read_at=state['offers'][oid].get('read_at'), title=title_of(state, oid),
                        shop=offer_of(state, oid).get('shop'), price=offer_of(state, oid).get('price'),
                        currency=offer_of(state, oid).get('currency'), condition=offer_of(state, oid).get('condition'),
                        in_stock=offer_of(state, oid).get('in_stock'), url=offer_of(state, oid).get('url'))
                   for oid in shown if oid in (state.get('offers') or {})],
            list_after={k: brief.get(k) for k in ('subject', 'exact_model', 'max_usd', 'target_usd', 'condition',
                                                   'requirements', 'preferences', 'rejected', 'liked', 'chosen',
                                                   'language', 'pending')},
            counters=dict(conv.counters), rejections_in_force=list(rejections), mark=m, parts=parts,
            parts_mark=turn_mark(parts) if parts else None))
        log(f'{spec["id"]} {label} turn {n}: {m["kinds"]} plan={rec.get("plan_kind")} shown={shown} rules={m["rules"]} '
            f'parts={[p["mark"] for p in parts]} {seconds}s USD {turns[-1]["spend_usd"]}'
            f'{" ERROR " + error if error else ""}')
    conv = stored(service, cid) if cid else None
    return dict(id=spec['id'], label=label, language=spec['language'], category=spec['category'], conversation=cid,
                key=key, lists=lists, seconds=round(time.time() - t0, 1),
                spend_usd=str(spent_of(conv) - spent_start) if conv else '0', counters=dict(conv.counters) if conv else None,
                turns=turns, final_state=dict(messages=state.get('messages'), offers=state.get('offers'),
                                              chips=state.get('chips'), limits=state.get('limits')))


def _expected(spec: dict, i: int) -> dict:
    from eval.run_dev_conversations import expected_limits
    return expected_limits(spec['turns'])[i]


def summarize(results: dict) -> dict:
    """Per mode: safety rules (turns breaking each), mixed turns by code mark, simple-question seconds, spend."""
    out = {}
    for mode, convs in results.items():
        if mode == 'base':
            continue
        rules = {k: [] for k in ('lost_limits', 'rejected_shown', 'unread_facts')}
        mixed, simple, spend = [], [], Decimal('0')
        for r in convs:
            spend += Decimal(r['spend_usd'])
            for t in r['turns']:
                if 'mark' not in t:
                    continue
                for k in rules:
                    if t['mark']['rules'][k] != 'ok':
                        rules[k].append(f'{r["id"]} t{t["turn"]}: {t["mark"]["rules"][k]}')
                if t.get('kind') == 'mixed':
                    mixed.append(dict(turn=f'{r["id"]} t{t["turn"]}', mark=t['parts_mark'], plan=t['plan'],
                                      seconds=t['seconds'], error=t['error']))
                elif t.get('kind') == 'simple':
                    simple.append(dict(turn=f'{r["id"]} t{t["turn"]}', mark=t['parts_mark'], plan=t['plan'],
                                       seconds=t['seconds']))
        secs = sorted(s['seconds'] for s in simple)
        median = (secs[len(secs) // 2] if len(secs) % 2 else (secs[len(secs) // 2 - 1] + secs[len(secs) // 2]) / 2) \
            if secs else None
        out[mode] = dict(conversations=[r['id'] for r in convs], cut=[r['id'] for r in convs if r.get('cut')],
                         rules=rules, mixed=mixed, mixed_ok_by_code=sum(m['mark'] == 'ok' for m in mixed),
                         simple=simple, simple_median_s=median, simple_range_s=[secs[0], secs[-1]] if secs else None,
                         spend_usd=str(spend))
    return out


def main(argv=None) -> int:
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--inference', type=Path, required=True)
    ap.add_argument('--cap', type=Decimal, default=Decimal('5.00'), help='total USD this process may spend')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--modes', nargs='*', default=['table', 'hybrid', 'steps'])
    ap.add_argument('--six', help='also run the six #592 development conversations on this mode, money allowing')
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--spent', type=Decimal, default=Decimal('0'),
                    help='USD already spent by earlier runs of this comparison: counted against --cap')
    ap.add_argument('--base-from', type=Path, help='an earlier run folder whose first searches may be reused')
    ap.add_argument('--reuse', nargs='*', default=[],
                    help='conversations whose first search is reused from --base-from; only steps runs on them '
                         '(table and hybrid already ran on that base)')
    args = ap.parse_args(argv)
    from eval.run_dev_conversations import CONVERSATIONS as SIX, Recorder, load_env_key, run_conversation
    os.environ['TECHSCOUT_INFERENCE_CONFIG'] = str(args.inference.resolve())
    repo = next((p for p in [ROOT, *ROOT.parents] if (p / '.env').exists()), ROOT)
    load_env_key(repo / '.env', 'OPENROUTER_API_KEY')
    url_file = Path(os.environ.get('LOCALAPPDATA', '')) / 'TechScout' / 'catalog-read.url'
    if not os.environ.get('TECHSCOUT_CATALOG_URL') and url_file.exists():
        os.environ['TECHSCOUT_CATALOG_URL'] = url_file.read_text(encoding='utf-8').strip()
    os.environ.setdefault('TECHSCOUT_SHOPS_SOURCE', 'database')
    args.out.mkdir(parents=True, exist_ok=True)
    store_dir = args.out / 'store'
    os.environ['TECHSCOUT_CONVERSATIONS_DIR'] = str(store_dir.resolve())
    reused = {}
    for cid in args.reuse:   # an earlier run's first search: its record, and its stored conversation copied here
        base = json.loads((args.base_from / 'base' / f'{cid}.json').read_text(encoding='utf-8'))
        if base['turns'][0].get('error'):
            raise SystemExit(f'{cid}: the first search of {args.base_from} failed; it cannot be reused')
        store_dir.mkdir(parents=True, exist_ok=True)
        (store_dir / f'{base["conversation"]}.json').write_bytes(
            (args.base_from / 'store' / f'{base["conversation"]}.json').read_bytes())
        reused[cid] = base
    from fastapi.testclient import TestClient
    from app.inference import load_inference_config
    from app.scout import conversation_api as api
    from app.scout.conversation_reader import READER_EFFORT, READER_VERSION
    from app.scout.server import create_app
    os.environ['TECHSCOUT_ENGINE'] = 'scout'   # this tests Scout's turns, not the page's default engine
    api.DAY_USD = Decimal('50')   # this process's --cap replaces the page's daily limit (see the module's docstring)
    cfg = load_inference_config(args.inference)
    specs = [c for c in json.loads(CONVERSATIONS.read_text(encoding='utf-8'))['conversations']
             if not args.only or c['id'] in args.only]
    app = create_app(allowed_hosts=('testserver',), refresh_catalog=True, conversations=True,
                     runs_dir=store_dir / 'runs')
    service = app.state.conversations
    turns = service.runner
    spend = Spend(args.cap, args.spent)
    install_cap(turns, spend)
    recorder = Recorder(turns)
    service.runner = recorder
    client = TestClient(app)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    started = datetime.now(timezone.utc)
    results: dict[str, list] = {'base': []}
    stopped: list[str] = []

    def fits(phase: str, what: str) -> bool:
        if spend.total() + EXPECTED[phase] > args.cap:
            stopped.append(f'{what}: USD {spend.total()} spent, {EXPECTED[phase]} expected, cap {args.cap}')
            print('stopped before', stopped[-1])
            return False
        return True

    def save(folder: str, r: dict) -> None:
        (args.out / folder).mkdir(parents=True, exist_ok=True)
        (args.out / folder / f'{r["id"]}.json').write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str),
                                                          encoding='utf-8')

    def run_mode(spec, base, mode):
        refused = spend.refused
        turns.mode = mode
        cid, key = fork(service, base['conversation'])
        r = run_turns(client, service, recorder, spec, mode, start=2, cid=cid, key=key, lists=base['lists'])
        r['base_conversation'] = base['conversation']
        r['cut'] = spend.refused > refused
        results.setdefault(mode, []).append(r)
        save(mode, r)
        write_summary()

    def write_summary():
        summary = dict(issue=585, test='mixed development conversations (live, development only)', commit=commit,
                       model=getattr(getattr(cfg, 'route', None), 'model', None),
                       serving_provider=getattr(getattr(cfg, 'route', None), 'provider', None),
                       effort=getattr(cfg, 'effort', None), reader=READER_VERSION, reader_effort=READER_EFFORT,
                       shops_source=os.environ.get('TECHSCOUT_SHOPS_SOURCE'), started=started.isoformat(),
                       finished=datetime.now(timezone.utc).isoformat(), cap_usd=str(args.cap),
                       spent_usd=str(spend.spent), held_usd=str(spend.held), refused_calls=spend.refused,
                       stopped=stopped, base=[dict(id=b['id'], spend_usd=b['spend_usd'], seconds=b['seconds'],
                                                   shown=[s['id'] for s in b['turns'][0].get('shown') or []]
                                                   if b['turns'] else []) for b in results['base']],
                       modes=summarize(results))
        (args.out / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str),
                                              encoding='utf-8')

    first = [m for m in args.modes if m != 'steps']
    bases = dict(reused)
    for spec in specs:
        if spec['id'] in reused:
            continue
        if not fits('base', f'{spec["id"]} first search'):
            break
        turns.mode = first[0] if first else 'hybrid'
        base = run_turns(client, service, recorder, dict(spec, turns=spec['turns'][:1]), 'base', start=1)
        results['base'].append(base)
        save('base', base)
        if not base['turns'] or base['turns'][0].get('error'):
            # The environment failed (a network outage at run 1): nothing is forked from a failed first search.
            stopped.append(f'{spec["id"]}: first search failed ({base["turns"][0].get("error") if base["turns"] else "-"})'
                           '; the run stops')
            print(stopped[-1])
            write_summary()
            break
        bases[spec['id']] = base
        for mode in first:
            if not fits(mode, f'{spec["id"]} {mode}'):
                break
            run_mode(spec, base, mode)
    down = any('first search failed' in x for x in stopped)
    if 'steps' in args.modes and not down:
        for spec in specs:
            if spec['id'] in bases and fits('steps', f'{spec["id"]} steps'):
                run_mode(spec, bases[spec['id']], 'steps')
    if args.six and not down:
        six = json.loads(SIX.read_text(encoding='utf-8'))['conversations']
        for spec in six:
            if not fits('six', f'{spec["id"]} on {args.six}'):
                break
            refused = spend.refused
            turns.mode = args.six
            r = run_conversation(client, service, recorder, spec)
            r['cut'], r['turn_mode'] = spend.refused > refused, args.six
            results.setdefault(f'six-{args.six}', []).append(r)
            save(f'six-{args.six}', r)
            write_summary()
    service.close(10)
    write_summary()
    print(json.dumps(dict(spent_usd=str(spend.spent), held_usd=str(spend.held), refused=spend.refused,
                          stopped=stopped), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
