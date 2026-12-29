"""Run the Agentic engine on items in the #610 format, with the same scripted buyer as every product of #613.

    python -m eval.agentic_run plan   --items FILE
    python -m eval.agentic_run run    --items FILE [--sha256 HEX] [--ids S01 C01 ...] --out DIR \
        --stop-usd 5 --catalog-run RUN --live
    python -m eval.agentic_run status --out DIR
    python -m eval.agentic_run export --out DIR --to DIR

``run`` is paid: every model call and web search is one buyer job in the shared ledger, held before it is sent and
settled at its reported cost (an unknown cost keeps the whole hold). It stops before a call would pass --stop-usd.
Items are read without their pass rules (``control_611.items_of``). The buyer's lines come from the same fixed code as
for Scout, the control, ChatGPT and Claude (``cli_runs_613.judge``): nothing is typed by a person and no button is
clicked. The first start freezes the code commit, items, selection and limits; a restart must match them.
"""
from __future__ import annotations

import argparse
import copy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import control_611 as c611  # noqa: E402
from app.agentic import agent  # noqa: E402
from app.agentic.agent import StopRun  # noqa: E402
from app.agentic.lebtech import LebTech  # noqa: E402

ARM = 'agentic'
ENDPOINT = c611.ENDPOINT
SEARCH_HOLD_USD = Decimal('1')      # what one web search holds in the ledger until its cost is known
WEB_PROMPT = ("Find product pages of shops in Lebanon for the query. List up to 6 as: shop - product - price as "
              "listed - URL of the shop's own product page. Only shops selling in Lebanon. No advice.")


class Store(c611.Store):
    def get(self, item: dict) -> dict:
        p = self.path(item['id'])
        if p.exists():
            return json.loads(p.read_text('utf-8'))
        return dict(id=item['id'], kind=item['kind'], language=item['language'], arm=ARM, settings=settings(),
                    started=c611.now(), finished=None, turns=[], done=False, stopped=None, state={})

    def spent(self) -> Decimal:
        return sum((Decimal(a['booked_usd']) for r in self.all() if 'turns' in r for t in r['turns']
                    for a in t['attempts']), Decimal(0))

    def all(self) -> list[dict]:
        return [json.loads(p.read_text('utf-8')) for p in sorted(self.out.glob('*.json')) if p.name != 'frozen.json']


def settings() -> dict:
    a = agent
    return dict(model=a.MODEL, provider=a.PROVIDER, effort=a.EFFORT, turn_seconds=a.TURN_SECONDS,
                soft_seconds=a.SOFT_SECONDS, max_tool_calls=a.MAX_TOOL_CALLS, max_web_searches=a.MAX_WEB_SEARCHES,
                max_lebtech=a.MAX_LEBTECH,
                rounds=a.ROUNDS, turn_usd=str(a.TURN_USD), prompt_sha256=hashlib.sha256(a.PROMPT.encode()).hexdigest())


class Runner(c611.Runner):
    """The control's runner, with one agent turn in place of one model call."""

    def __init__(self, store: Store, *, deps_factory, stop_usd: Decimal, reader=None):
        super().__init__(store, send=None, hold=None, stop_usd=stop_usd, reader=reader)
        self.deps_factory = deps_factory
        self.lock = threading.Lock()

    def attempt(self, rec: dict) -> str:
        turn = rec['turns'][-1]
        if 'state_before' not in turn:
            turn['state_before'] = copy.deepcopy(rec.get('state') or {})
        state = copy.deepcopy(turn['state_before'])      # a resend starts from the same list and cards
        history = []
        for t in rec['turns'][:-1]:
            history.append(dict(role='user', content=t['say']))
            if t['status'] == 'ok':
                history.append(dict(role='assistant', content=t['reply']['text']))
        a = dict(sent=c611.now(), received=None, seconds=None, status='sending', booked_usd='0', billing='settled',
                 calls=[], notes=[])
        turn['attempts'].append(a)
        self.store.put(rec)
        started = time.monotonic()
        try:
            result = agent.run_turn(state, turn['say'], history, self.deps_factory(rec, a))
        except StopRun as exc:
            a.update(status='stopped', received=c611.now(), seconds=round(time.monotonic() - started, 3))
            self.store.put(rec)
            raise c611.Stop(str(exc)) from None
        a.update(status=result.status, received=c611.now(), seconds=round(time.monotonic() - started, 3),
                 steps=result.steps, rounds=result.rounds, forced=result.forced, turn_usd=str(result.usd))
        if result.status == 'ok':
            turn.update(status='ok', reply=dict(text=result.reply, links=result.links,
                                                 sources=[dict(url=u) for u in result.links]))
            rec['state'] = state
        self.store.put(rec)
        return a['status']


class Meter:
    """Holds and settles every paid call of a run in the ledger, and stops before --stop-usd would be passed."""

    def __init__(self, store: Store, runner_lock: threading.Lock, stop_usd: Decimal, hold, run_id: str):
        self.store, self.lock, self.stop_usd, self.hold, self.run_id = store, runner_lock, stop_usd, hold, run_id
        self.n = 0

    def paid(self, rec: dict, a: dict, kind: str, usd: Decimal, seconds: float, send, read_cost):
        """``send()`` makes the call; ``read_cost(reply)`` gives its USD or None. Returns (reply, booked)."""
        from app.accounting import BudgetDenied
        with self.lock:
            spent = self.store.spent()        # the attempt's booked_usd already holds its calls in flight
            if spent + usd > self.stop_usd:
                raise StopRun(f'stop limit: USD {spent} booked, USD {usd} needed, limit USD {self.stop_usd}')
            self.n += 1
            job = f'agentic:{self.run_id}:{rec["id"]}:t{len(rec["turns"])}:{self.n}'
            row = dict(kind=kind, job=job, usd=str(usd), state='held', at=c611.now())
            a['calls'].append(row)
            a['booked_usd'] = str(sum(Decimal(c['usd']) for c in a['calls']))
            self.store.put(rec)
        try:
            hold = self.hold(job, usd, min(112.0, seconds + 7))
        except BudgetDenied as exc:
            row.update(state='refused', usd='0')
            raise StopRun(f'the ledger refused the hold: {exc}') from None
        hold.record(dict(provider='openrouter', purpose='agentic-experiment', model=agent.MODEL, kind=kind,
                         reserved_usd=str(usd)))
        hold.dispatch()
        started, reply, cost = time.monotonic(), None, None
        try:
            reply = send()
            cost = read_cost(reply)
        finally:
            elapsed = time.monotonic() - started
            with self.lock:
                try:
                    if cost is None:
                        hold.uncertain()
                        row.update(state='uncertain')
                    else:
                        hold.complete(cost, elapsed)
                        row.update(state='settled', usd=str(cost))
                except BudgetDenied:
                    row.update(state='uncertain', usd=str(max(cost or Decimal(0), usd)))
                a['booked_usd'] = str(sum(Decimal(c['usd']) for c in a['calls']))
                a['billing'] = 'uncertain' if any(c['state'] == 'uncertain' for c in a['calls']) else 'settled'
                self.store.put(rec)
        return reply, (cost if cost is not None else usd)


def ledger_hold(job_id: str, usd: Decimal, seconds: float):
    from app.accounting import Charge, Ledger
    job = Ledger.configured().open_job(job_id, 'buyer')
    job.enter_final_phase()
    return job.reserve('model', Charge(usd), seconds)


def model_cost(reply) -> Decimal | None:
    if type(reply) is not dict or reply.get('model') != agent.MODEL:
        raise ValueError('another model answered')
    cost, _, _ = c611.booked_cost(reply, False)
    return cost


def live_deps(store: Store, meter: Meter, key: str, web_reader, search, lebtech):
    from app.provider_http import post_json
    from app.scout.evidence import Evidence
    from app.scout.tools import Tools

    def factory(rec, a):
        def model(body, seconds):
            return meter.paid(rec, a, 'model', agent.MODEL_HOLD_USD, seconds,
                              lambda: post_json(ENDPOINT, key, body, seconds=seconds, parse_float=Decimal,
                                                headers={'X-OpenRouter-Metadata': 'enabled'}), model_cost)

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

            def cost(reply):
                if type(reply) is not dict or reply.get('model') != agent.MODEL:
                    raise ValueError('another model answered')
                msg = (reply.get('choices') or [{}])[0].get('message') or {}
                c, _, _ = c611.booked_cost(reply, bool(c611.sources_of(msg)))
                return c
            reply, usd = meter.paid(rec, a, 'web_search', SEARCH_HOLD_USD, seconds,
                                    lambda: post_json(ENDPOINT, key, body, seconds=seconds, parse_float=Decimal,
                                                      headers={'X-OpenRouter-Metadata': 'enabled'}), cost)
            msg = (reply.get('choices') or [{}])[0].get('message') or {}
            return dict(text=str(msg.get('content') or '')[:4000],
                        sources=[dict(url=s['url'], title=s.get('title')) for s in c611.sources_of(msg)][:10],
                        note='Leads only: open the shop pages before any claim.'), usd

        def tools_factory():
            t = Tools(web_reader, search, Evidence())
            t.attach_terms = False                      # listed prices only: no delivery terms are read
            t.deadline = time.monotonic() + agent.TURN_SECONDS
            return t
        return agent.Deps(model=model, web=web, tools_factory=tools_factory, lebtech=lebtech)
    return factory


def transcript(rec: dict) -> dict:
    """A finished item in the graders' format (eval/grade_links.py)."""
    turns = []
    for t in rec['turns']:
        sends = [a for a in t['attempts'] if a['status'] not in ('stopped',)]
        last, ok = sends[-1], t['status'] == 'ok'
        turns.append(dict(buyer=t['say'], reply=t['reply']['text'] if ok else '', links=t['reply']['links'] if ok else [],
                          status=t['status'], sent_at=last['sent'], replied_at=last['received'] or last['sent'],
                          judgment=t['judgment'],
                          cost_usd=str(sum((Decimal(a['booked_usd']) for a in sends), Decimal(0))),
                          sends=[{k: a.get(k) for k in ('sent', 'received', 'status', 'billing', 'forced', 'rounds')}
                                 for a in sends]))
    return dict(format=1, arm=ARM, item=rec['id'], run=1, language=rec['language'], model=agent.MODEL,
                effort=agent.EFFORT, turns=turns, departures=rec.get('departures', []), started=rec['started'],
                finished=rec['finished'])


def commit() -> str:
    out = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True)
    dirty = subprocess.run(['git', 'status', '--porcelain', '--', 'eval', 'app'], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        raise c611.Stop('commit the code first: a paid run records the exact commit it ran')
    return out.stdout.strip()


def freeze(store: Store, facts: dict) -> None:
    path = store.out / 'frozen.json'
    if path.exists():
        old = json.loads(path.read_text('utf-8'))
        if old != facts:
            diff = sorted(k for k in set(old) | set(facts) if old.get(k) != facts.get(k))
            raise c611.Stop(f'this folder was started with other {", ".join(diff)}; use a new --out')
        return
    store.out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(facts, indent=1) + '\n', 'utf-8')


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    cmds = {c: sub.add_parser(c) for c in ('plan', 'run', 'status', 'export')}
    for c in ('plan', 'run'):
        cmds[c].add_argument('--items', type=Path, required=True)
        cmds[c].add_argument('--sha256')
        cmds[c].add_argument('--ids', nargs='+')
    for c in ('run', 'status', 'export'):
        cmds[c].add_argument('--out', type=Path, required=True)
    cmds['run'].add_argument('--stop-usd', type=Decimal, required=True)
    cmds['run'].add_argument('--catalog-run', required=True)
    cmds['run'].add_argument('--live', action='store_true', help='required: this spends money')
    cmds['export'].add_argument('--to', type=Path, required=True)
    return ap


def main(argv=None, *, deps_factory=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd in ('plan', 'run'):
            items = c611.load(args.items, args.sha256)
            ids = args.ids or list(items)
            if any(i not in items for i in ids):
                raise c611.Stop('no such item')
        if args.cmd == 'plan':
            singles = sum(items[i]['kind'] == 'single' for i in ids)
            print(f'{singles} singles and {len(ids) - singles} cards: {singles + 5 * (len(ids) - singles)} to '
                  f'{2 * singles + 5 * (len(ids) - singles)} turns, each up to {agent.TURN_SECONDS:.0f} s and USD '
                  f'{agent.TURN_USD} of model calls (soft) plus up to {agent.MAX_WEB_SEARCHES} web searches')
            return 0
        store = Store(args.out)
        if args.cmd == 'status':
            for r in store.all():
                print(r['id'], 'done' if r['done'] else 'open', ' '.join(t['status'] or '-' for t in r['turns']),
                      r.get('stopped') or '')
            print(f'USD {store.spent()} booked or held')
            return 0
        if args.cmd == 'export':
            to = c611.Store(args.to)
            if to.out == store.out:
                raise c611.Stop('--to must be another folder')
            done = [r for r in store.all() if r['done']]
            for r in done:
                to.put(transcript(r))
            print(f'{len(done)} exported')
            return 0
        if not args.live:
            raise c611.Stop("nothing sent: a paid run needs --live and Hasan's yes in the session")
        from eval import cli_runs_613 as runs
        items_sha = hashlib.sha256(args.items.read_bytes()).hexdigest()
        with c611.Lock(store):
            freeze(store, dict(commit=commit(), items_sha256=items_sha, ids=ids, catalog_run=args.catalog_run,
                               settings=settings()))
            if deps_factory is None:
                deps_factory = build(store, args)
            runner = Runner(store, deps_factory=deps_factory, stop_usd=args.stop_usd, reader=runs.judge)
            for i in ids:
                print(i, runner.item(items[i]), flush=True)
            print(f'USD {store.spent()} booked or held')
        return 0
    except (c611.Stop, ValueError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


def build(store: Store, args):
    """The real reader, catalogue, LebTech and OpenRouter. Contacts the catalogue database and the ledger."""
    from eval import run_dev_conversations as dev
    for parent in [ROOT, *ROOT.parents]:
        if (parent / '.env').exists():
            dev.load_env_key(parent / '.env', 'OPENROUTER_API_KEY')
            break
    key = os.environ.get('OPENROUTER_API_KEY', '')
    if not key.strip():
        raise c611.Stop('OPENROUTER_API_KEY is not set')
    from app.scout import shops
    from app.scout.catalog import ShopSearch
    from app.scout.web import SafeWeb
    shops.ensure_current()
    web = SafeWeb()
    search = ShopSearch(web)
    search.ensure_snapshot(args.catalog_run)
    meter = Meter(store, threading.Lock(), args.stop_usd, ledger_hold, run_id=os.urandom(4).hex())
    return live_deps(store, meter, key, web, search, LebTech())


if __name__ == '__main__':
    sys.exit(main())
