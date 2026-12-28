"""Replay made-up conversations through the real conversation API and keep what each turn did (#665).

    python -m eval.chat_replay_665 --inference <inference.json> --out <folder> [--spec <conversations.json>]
        [--only rima maya] [--cap 4.00] [--messages append|single]

Paid and live, like eval/run_dev_conversations.py (the real reader, real searches on live shops, every model call
reserved and settled in the shared ledger), and set up the same way: ``create_app(conversations=True)`` in this process,
the shop directory and catalogue from the database, the page's default turn mode. Development only: the default spec is
the five conversations of the hosted-chat review of 3 Dec 2026 (`acceptance/scout/chat-review-665/conversations.json`),
made up for that review; never an evaluation set.

It marks nothing. For each turn it keeps what a person needs to judge a reply: Scout's messages, the plan and the
reader's output, the search's whole run record (warnings, the parts of the message, model calls) and how many ledger
connections this process holds open after the turn. With ``--show-flagged`` it also prints the text the summary checks
objected to, which the run record does not keep. A spec turn is ``{"text": ...}``, ``{"click": "show_options"}`` or
``{"quick": "Yes"}`` (the quick reply with that text; typed when there is none). The run stops before a conversation
that could pass ``--cap`` (each may spend at most the API's own limit).
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / 'acceptance/scout/chat-review-665/conversations.json'
SAME = {'origin': 'http://testserver'}
TURN_SECONDS = 330
BACKGROUND_SECONDS = 200


class Recorder:
    """Wraps the API's turn runner to keep each turn's plan, reader output and search record."""

    def __init__(self, inner):
        self.inner, self.turns = inner, {}

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def prepare(self, conversation: dict, turn: dict):
        p = self.inner.prepare(conversation, turn)
        key = (conversation.get('id'), turn.get('n'))
        plan = getattr(p, 'plan', None)
        self.turns[key] = dict(plan=getattr(plan, 'kind', None), lane=getattr(p, 'lane', None),
                               reading=getattr(plan, 'reading', None))
        run = p.run

        def recorded(emit, cancelled):
            out = run(emit, cancelled)
            self.turns[key].update(run=out.get('run'), spend_usd=out.get('spend_usd'), searched=out.get('searched'))
            return out
        p.run = recorded
        return p


class LedgerConnections:
    """How many other connections this login holds to the ledger database: a plain SELECT, no lock. None when the
    ledger cannot be asked."""

    def __init__(self, connect=None):
        self.connect, self.pg = connect or self._connect, None

    @staticmethod
    def _connect():
        import psycopg
        url = os.environ['TECHSCOUT_ACCOUNTING_URL'].replace('postgresql+psycopg://', 'postgresql://')
        return psycopg.connect(url, autocommit=True, connect_timeout=10)

    def count(self) -> int | None:
        for _ in (1, 2):
            try:
                if self.pg is None:
                    self.pg = self.connect()
                return self.pg.execute('SELECT count(*) FROM pg_stat_activity WHERE usename=current_user '
                                       'AND pid<>pg_backend_pid()').fetchone()[0]
            except Exception:  # noqa: BLE001 - an idle connection the server dropped: open another, once
                self.pg = None
        return None


def turn_body(turn: dict, state: dict) -> dict:
    """What to send for a spec turn, given the conversation's state before it."""
    if 'text' in turn:
        return dict(text=turn['text'])
    if 'click' in turn:
        return dict(action=dict(type=turn['click']))
    wanted = str(turn.get('quick', '')).lower()
    for m in reversed(state.get('messages') or []):
        if m.get('role') != 'scout':
            continue
        for q in m.get('quick_replies') or []:
            if str(q.get('text', '')).lower() == wanted and isinstance(q.get('action'), dict):
                return dict(action=q['action'])
        break   # only the newest Scout message can be answered with a tap
    return dict(text=turn.get('quick', ''))


def offer_rows(state: dict) -> dict:
    keep = ('tier', 'shop', 'title', 'price', 'condition', 'identity', 'in_stock', 'gaps', 'identity_reason', 'url')
    return {oid: dict(number=e.get('number'), state=e.get('state'), **{k: (e.get('offer') or {}).get(k) for k in keep})
            for oid, e in (state.get('offers') or {}).items()}


def peak_memory_mb() -> int | None:
    """This process's highest memory use so far, in MB (the page code runs in this process)."""
    try:
        if sys.platform == 'win32':
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in (
                        'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage',
                        'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return None
            return round(counters.PeakWorkingSetSize / 2**20)
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(peak / 2**20) if sys.platform == 'darwin' else round(peak / 1024)
    except Exception:  # noqa: BLE001 - a figure for the report, never a reason to stop a paid run
        return None


def wait_turn(client, cid: str, key: str, seconds: float = TURN_SECONDS) -> dict:
    from app.scout.conversation_api import KEY_HEADER
    deadline = time.time() + seconds
    while True:
        state = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
        if state.get('status') not in ('queued', 'running'):
            return state
        if time.time() > deadline:
            return dict(state, timed_out=True)
        time.sleep(0.5)


def run_conversation(client, service, recorder, spec: dict, connections, log=print) -> dict:
    from app.scout.conversation_api import KEY_HEADER
    cid = key = None
    state: dict = {}
    rows = []
    for n, turn in enumerate(spec['turns'], 1):
        started = time.time()
        body = turn_body(turn, state)
        if n == 1:
            r = client.post('/api/conversations', json=dict(text=body.get('text', ''), client_id=f'{spec["id"]}-1'),
                            headers=SAME)
            if r.status_code != 202:
                rows.append(dict(turn=n, sent=body, refused=r.text[:300]))
                break
            cid, key = r.json()['conversation'], r.json()['key']
        else:
            r = client.post(f'/api/conversations/{cid}/messages', headers={**SAME, KEY_HEADER: key},
                            json=dict(client_id=f'{spec["id"]}-{n}', expects=state['version'], **body))
            if r.status_code != 202:
                rows.append(dict(turn=n, sent=body, refused=r.text[:300]))
                log(f'{spec["id"]} turn {n}: refused {r.status_code}')
                continue
        state = wait_turn(client, cid, key)
        rec = recorder.turns.get((cid, n), {})
        said = [m for m in state.get('messages') or [] if m.get('turn') == n and m.get('role') == 'scout']
        row = dict(turn=n, sent=body, seconds=round(time.time() - started, 1), plan=rec.get('plan'),
                   lane=rec.get('lane'), reading=rec.get('reading'), scout=said, limits=state.get('limits'),
                   ledger_connections=connections.count(), run=rec.get('run'), spend_usd=rec.get('spend_usd'),
                   offers=offer_rows(state), timed_out=bool(state.get('timed_out')))
        rows.append(row)
        run = rec.get('run') or {}
        parts = run.get('parts') or {}
        log(f'{spec["id"]} turn {n}: {row["seconds"]}s plan={row["plan"]} kinds={[m.get("kind") for m in said]} '
            f'cards={[m.get("offers") for m in said]} replaced={parts.get("replaced")} '
            f'shortened={parts.get("shortened")} connections={row["ledger_connections"]}')
    counters = None
    if cid:
        deadline = time.time() + BACKGROUND_SECONDS   # a search while asking may still be running
        while time.time() < deadline:
            s = client.get(f'/api/conversations/{cid}', headers={KEY_HEADER: key}).json()
            if not s.get('background') or s['background'].get('state') not in ('queued', 'running'):
                break
            time.sleep(1)
        counters = dict(service.store.get(cid).counters)
    return dict(id=spec['id'], conversation=cid, counters=counters, turns=rows)


def spent(result: dict) -> Decimal:
    c = result.get('counters') or {}
    return Decimal(c.get('spend_settled_usd', '0')) + Decimal(c.get('spend_uncertain_usd', '0'))


def show_flagged(log=print) -> None:
    """Print the text each summary check objected to: the run record keeps only the final message."""
    from app.scout import agent as agent_module
    for name in ('unsupported_amounts', 'unsupported_claims'):
        inner = getattr(agent_module, name)

        def checked(message, *a, _inner=inner, _name=name, **kw):
            found = _inner(message, *a, **kw)
            if found and len(message or '') > 200:   # whole summaries, not the single sentences of a shortening
                log(f'    flagged by {_name}: {found} | text: {message!r}')
            return found
        setattr(agent_module, name, checked)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--inference', type=Path, required=True, help='inference JSON for the route')
    ap.add_argument('--out', type=Path, required=True, help='folder for the records')
    ap.add_argument('--spec', type=Path, default=SPEC, help='the conversations to replay')
    ap.add_argument('--only', nargs='*', help='conversation ids (default: all)')
    ap.add_argument('--cap', type=Decimal, default=Decimal('4.00'), help='total USD this run may count')
    ap.add_argument('--messages', choices=('append', 'single'), default='append',
                    help='TECHSCOUT_SCOUT_MESSAGES for this run (the hosted page runs "append")')
    ap.add_argument('--show-flagged', action='store_true', help='print the text the summary checks objected to')
    return ap


def main(argv=None) -> int:
    sys.path.insert(0, str(ROOT))
    args = parser().parse_args(argv)
    from eval.run_dev_conversations import load_env_key
    os.environ['TECHSCOUT_INFERENCE_CONFIG'] = str(args.inference.resolve())
    if args.messages == 'append':
        os.environ['TECHSCOUT_SCOUT_MESSAGES'] = 'append'
    else:
        os.environ.pop('TECHSCOUT_SCOUT_MESSAGES', None)
    for parent in [ROOT, *ROOT.parents]:
        if (parent / '.env').exists():
            load_env_key(parent / '.env', 'OPENROUTER_API_KEY')
            break
    url_file = Path(os.environ.get('LOCALAPPDATA', '')) / 'TechScout' / 'catalog-read.url'
    if not os.environ.get('TECHSCOUT_CATALOG_URL') and url_file.exists():
        os.environ['TECHSCOUT_CATALOG_URL'] = url_file.read_text(encoding='utf-8').strip()
    os.environ.setdefault('TECHSCOUT_SHOPS_SOURCE', 'database')   # as the hosted page runs
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ['TECHSCOUT_CONVERSATIONS_DIR'] = str((args.out / 'store').resolve())
    os.environ['TECHSCOUT_ENGINE'] = 'scout'   # this replays Scout's turns, not the page's default engine
    from fastapi.testclient import TestClient
    from app.scout.conversation_api import CONVERSATION_USD
    from app.scout.conversation_turn import turn_mode
    from app.scout.server import create_app
    if args.show_flagged:
        show_flagged()
    print(f'turn mode: {turn_mode(os.environ)} | messages: {args.messages}')
    app = create_app(allowed_hosts=('testserver',), refresh_catalog=True, conversations=True,
                     runs_dir=args.out / 'store' / 'runs')
    service = app.state.conversations
    recorder = Recorder(service.runner)
    service.runner = recorder
    client = TestClient(app)
    connections = LedgerConnections()
    specs = [c for c in json.loads(args.spec.read_text(encoding='utf-8'))['conversations']
             if not args.only or c['id'] in args.only]
    total = Decimal(0)
    for spec in specs:
        if total + CONVERSATION_USD > args.cap:
            print(f'stopped before {spec["id"]}: USD {total} counted, cap {args.cap}')
            break
        result = run_conversation(client, service, recorder, spec, connections)
        total += spent(result)
        (args.out / f'{spec["id"]}.json').write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str),
                                                    encoding='utf-8')
        print(f'{spec["id"]}: counters {result["counters"]} | total USD {total}')
    service.close(10)
    print(json.dumps(dict(counted_usd=str(total), peak_memory_mb=peak_memory_mb(), messages=args.messages)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
