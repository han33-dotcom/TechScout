"""Comparison #610: Scout's arm and the same-model control, run together (#613). Guide: eval/scout_runs_613.md.

    python -m eval.scout_runs_613 plan
    python -m eval.scout_runs_613 run    --requests FILE --sha256 HASH --inference FILE --catalog-run RUN --out DIR
                                         --stop-usd 60 --already-usd X --graders-usd Y [--live]
    python -m eval.scout_runs_613 status --out DIR
    python -m eval.scout_runs_613 wrong  --out DIR --arm scout --id C01 --run-no 1 --turn 2 --text ".."   # a departure
    python -m eval.scout_runs_613 export --out DIR --to DIR2

Scout answers through the real conversation API in this process, as the deployed server runs it: hybrid turns,
``TECHSCOUT_SCOUT_MESSAGES=append`` and every limit of a message and a conversation. Only the page's daily limit is
raised, in this process. The control runs through ``eval/control_611.py``. The buyer's lines come from the same fixed
code as every arm (``control_611``, ``buyer_rules_613`` and ``cli_runs_613.judge``).

Nothing is sent without ``--live``, which needs Hasan's yes in the session. Before each model call its worst case is
written to disk and must fit under ``--stop-usd`` less what is already spent and what the graders need. A run can be
stopped and started again with the same command: finished items are never repeated and nothing is overwritten.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import functools
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import buyer_rules_613 as rules  # noqa: E402
from eval import cli_runs_613 as runs  # noqa: E402
from eval import comparison_610 as c610  # noqa: E402
from eval import control_611 as c611  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import scout_view_613 as view  # noqa: E402

Stop = c611.Stop
SCOUT_COMMIT = '437c4ba'             # Scout's final version (#613): app/ and config/ must be exactly this
RULES_COMMIT = '8d3d3bc'             # the buyer rules of the ChatGPT and Claude arms
SAME_RULES = ('eval/buyer_rules_613.py', 'eval/control_611.py', 'eval/cli_runs_613.py')
MODEL, EFFORT = c611.MODEL, c611.EFFORT
PLAN_STOP_USD = Decimal(80)          # Amendment 5
TURN_SECONDS = 120                   # Scout's own limit for a message (protocol, section 2)
SEND_TRIES = c611.SEND_TRIES
SETTLE_SECONDS = 240                 # a stopped turn or background search ends within this, or the run stops
WARM_SECONDS = 900
COUNTED = {'ok', 'error', 'empty', 'timeout'}
BUYER_JOB_USD = Decimal(1)           # the ledger's limit for one buyer job
CONTROL_JOB = {'single': Decimal(2), 'card': Decimal(3)}   # what must be free before a control item starts
PAIR_MINUTES = 60
READ_EVERY = timedelta(minutes=30)
READER_TIMEOUT = 1500
# The longest an item can take, in seconds: every message sent twice and each send at its limit.
LONGEST = {('scout', 'single'): 4 * TURN_SECONDS, ('scout', 'card'): 10 * TURN_SECONDS,
           ('control', 'single'): 4 * c611.CALL_SECONDS, ('control', 'card'): 10 * c611.CALL_SECONDS}
# Provider answers that are our setup, not Scout failing to answer (the control's SETUP_FAULTS).
SETUP_STATUSES = {'insufficient_credits', 'access_denied', 'unavailable', 'model_mismatch', 'unsupported_parameters'}
SEARCHED_AT_LEAST = Decimal('0.9')   # of the live shops, with a fresh snapshot now and at the end of the run
RUN_HOURS = 8
# Settings of the deployed server; a variable below in the shell would make this another Scout.
SET = dict(TECHSCOUT_ENGINE='scout', TECHSCOUT_SCOUT_MESSAGES='append', TECHSCOUT_CONVERSATION='on', TECHSCOUT_CONVERSATION_TURNS='hybrid',
           TECHSCOUT_SHOPS_SOURCE='database')
UNSET = ('TECHSCOUT_CATALOG_MAX_AGE_HOURS', 'TECHSCOUT_MANUFACTURER_DIRECTORIES', 'TECHSCOUT_UCP_PROFILE_URL',
         'TECHSCOUT_INFERENCE_JSON', 'TECHSCOUT_SHOPS_DIR')
NEEDED = ('TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT', 'TECHSCOUT_CATALOG_URL')
# Estimates, not measurements: (low, likely, high) USD. The control's likely is its one paid check (USD 0.18 a message).
EST = dict(single=('0.06', '0.12', '0.30'), card=('0.25', '0.45', '1.00'), message=('0.10', '0.18', '0.30'))
MINUTES = dict(single=1.2, card=4.0, message=0.6)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


# ---- what runs -----------------------------------------------------------------------------------------------------

def selection(*, conversation=True, repeats=True, control=True, have=None) -> list[tuple[str, str, int]]:
    """Every (arm, item, run) of this process, in the order they run: single pairs, card pairs, then Scout's repeats.
    The two arms of an item stand next to each other and the one that goes first changes with every item."""
    arms = ('scout', 'control') if control else ('scout',)
    planned = [k for k in c610.plan(conversation) if k[0] in arms and (repeats or k[2] == 1)
               and (have is None or k[1] in have)]
    first = [k for k in planned if k[2] == 1]
    out = []
    for n, item in enumerate(sorted({k[1] for k in first}, key=lambda i: (i[0] != 'S', i))):
        pair = [k for a in (arms if n % 2 == 0 else arms[::-1]) for k in first if k[:2] == (a, item)]
        out += pair
    return out + sorted((k for k in planned if k[2] > 1), key=lambda k: (k[2], k[1][0] != 'S', k[1]))


def estimate(keys) -> list[str]:
    out, total, minutes = [], [Decimal(0)] * 3, 0.0
    for arm in dict.fromkeys(k[0] for k in keys):
        mine = [k for k in keys if k[0] == arm]
        cards = sum(k[1].startswith('C') for k in mine)
        low, high = runs.messages(mine)
        if arm == 'scout':
            usd = [Decimal(s) * (len(mine) - cards) + Decimal(c) * cards for s, c in zip(EST['single'], EST['card'])]
            took = MINUTES['single'] * (len(mine) - cards) + MINUTES['card'] * cards
        else:
            usd = [Decimal(m) * n for m, n in zip(EST['message'], (low, (low + high) // 2, high))]
            took = MINUTES['message'] * (low + high) / 2
        total, minutes = [a + b for a, b in zip(total, usd)], minutes + took
        out.append(f'{arm}: {len(mine)} items ({len(mine) - cards} singles, {cards} cards), {low} to {high} messages, '
                   f'USD {usd[0]} to {usd[2]}, likely {usd[1]}, about {took:.0f} minutes')
    out.append(f'all: {len(keys)} items, USD {total[0]} to {total[2]}, likely {total[1]}, about {minutes:.0f} minutes '
               'without the page reader (estimates)')
    return out


# ---- before anything is sent ---------------------------------------------------------------------------------------

def git(*args, root: Path = ROOT) -> str:
    done = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise Stop(f'git {args[0]}: {done.stderr.strip()[:200]}')
    return done.stdout


def check_code(root: Path = ROOT, *, base: str = SCOUT_COMMIT, rules_base: str | None = RULES_COMMIT) -> str:
    """The commit, when the tree is clean, app/ and config/ are Scout's final version and the buyer rules are the
    ones the other arms ran with."""
    if git('status', '--porcelain', '--untracked-files=all', root=root).strip():
        raise Stop('the working tree is not clean')
    hidden = [x for x in git('ls-files', '--others', '--ignored', '--exclude-standard', '--', 'app', 'config',
                             root=root).splitlines() if '__pycache__' not in x]
    if hidden:
        raise Stop('ignored files in app/ or config/: ' + ', '.join(hidden[:3]))
    if [x for x in git('ls-files', '-v', root=root).splitlines() if x[:1].islower() or x[:1] == 'S']:
        raise Stop('some files are hidden from git status (assume-unchanged or skip-worktree)')
    if git('diff', '--name-only', base, 'HEAD', '--', 'app', 'config', root=root).strip():
        raise Stop(f'app/ or config/ is not {base}')
    if rules_base and git('diff', '--name-only', rules_base, 'HEAD', '--', *SAME_RULES, root=root).strip():
        raise Stop(f'the buyer rules are not those of the other arms ({rules_base})')
    return git('rev-parse', 'HEAD', root=root).strip()


def check_imports(root: Path = ROOT) -> None:
    import app.scout.conversation_api as a
    if not Path(a.__file__).resolve().is_relative_to(root):
        raise Stop('the scout was imported from another folder')


def check_requests(path: Path, sha: str, *, trial: bool) -> dict:
    """The items as the buyer says them; pass rules and expectations are dropped by ``control_611.load``."""
    items = c611.load(path, sha)
    if not trial:
        if json.loads(runs.MANIFEST.read_text('utf-8'))['sha256'] != sha.lower():
            raise Stop('this is not the sealed file of #610')
        if set(items) != {k[1] for k in c610.plan()}:
            raise Stop('the file does not hold every planned item')
    return items


def check_env(environ) -> None:
    missing = [n for n in NEEDED if not (environ.get(n) or '').strip()]
    if missing:
        raise Stop('not set: ' + ', '.join(missing))
    wrong = [n for n in UNSET if (environ.get(n) or '').strip()]
    if wrong:
        raise Stop('the deployed server does not set these: ' + ', '.join(wrong))


def check_route(cfg) -> None:
    if (cfg.route.model, cfg.route.provider, cfg.effort) != (MODEL, c611.PROVIDER, EFFORT):
        raise Stop(f'the inference file must be {MODEL} on {c611.PROVIDER} at effort {EFFORT}')


def check_catalogue(search, run_id: str, now: datetime, hours: int = RUN_HOURS) -> dict:
    """Shops with a fresh snapshot of the pinned run, now and after the run; refused when too few."""
    folder = search.catalog()
    if folder.pinned_run != run_id:
        raise Stop(f'the local catalogue is not run {run_id}')
    ages = [folder.age(s.shop_id, now) for s in search.shops]
    limit = search.allowed_age() - timedelta(hours=hours)
    fresh = sum(a is not None and a <= limit for a in ages)
    if not ages or Decimal(fresh) / len(ages) < SEARCHED_AT_LEAST:
        raise Stop(f'only {fresh} of {len(ages)} live shops have a snapshot of run {run_id} that stays fresh for {hours} h')
    return dict(run_id=run_id, live_shops=len(ages), fresh_shops=fresh)


def stale_shops(search, now: datetime) -> list[str]:
    """Live shops whose snapshot of the pinned run is missing or too old now: Scout reads those live."""
    folder, allowed = search.catalog(), search.allowed_age()
    return sorted(s.shop_id for s in search.shops if (age := folder.age(s.shop_id, now)) is None or age > allowed)


class Freshness:
    """Before each item: the catalogue is still the pinned run, and shops that fell to live reads are written down."""

    def __init__(self, search, run_id: str, path: Path, *, now=now_utc, emit=print):
        self.search, self.run_id, self.path, self.now, self.emit = search, run_id, path, now, emit
        self.seen = set()
        if path.exists():
            for line in path.read_text('utf-8').splitlines():
                self.seen.update(json.loads(line)['stale'])

    def __call__(self, key) -> None:
        if self.search.catalog().pinned_run != self.run_id:
            raise Stop('the local catalogue changed during the run')
        at = self.now()
        new = [x for x in stale_shops(self.search, at) if x not in self.seen]
        if new:
            self.seen.update(new)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8', newline='\n') as fh:
                fh.write(json.dumps(dict(at=iso(at), before='/'.join(map(str, key)), stale=new)) + '\n')
            self.emit(f'snapshot no longer fresh, read live from now on: {", ".join(new)}')


# ---- money ---------------------------------------------------------------------------------------------------------

class Meter:
    """Scout's model spending on disk: a hold is written before the call and its end after it, so a crash leaves the
    worst case counted. With ``others()`` (the control's booked and held money) it may never pass ``ceiling``."""

    def __init__(self, path: Path, ceiling: Decimal, others=lambda: Decimal(0)):
        self.path, self.ceiling, self.others = Path(path), ceiling, others
        self.lock, self.who, self.refused = threading.RLock(), None, 0
        self.rows, self.open = [], {}
        if self.path.exists():
            for line in self.path.read_text('utf-8').splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    raise Stop(f'{self.path.name} has an unreadable line; the money spent is not known') from None
                self._take(row)

    def _take(self, row: dict) -> None:
        self.rows.append(row)
        if row['event'] == 'hold':
            self.open[row['id']] = row
        else:
            self.open.pop(row['id'], None)

    def _write(self, row: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(json.dumps(row) + '\n')
            fh.flush()
            os.fsync(fh.fileno())
        self._take(row)

    def total(self, who=None) -> Decimal:
        """Settled, plus every call that is out or whose cost is unknown at its worst case."""
        with self.lock:
            rows = [r for r in self.rows if r['event'] == 'end'] + list(self.open.values())
            return sum((Decimal(r['usd']) for r in rows if who is None or r['who'] == who), Decimal(0))

    def left(self) -> Decimal:
        return self.ceiling - self.total() - self.others()

    def hold(self, usd: Decimal) -> str | None:
        with self.lock:
            if not usd.is_finite() or usd < 0 or usd > self.left():
                self.refused += 1
                return None
            i = secrets.token_hex(8)
            self._write(dict(event='hold', id=i, who=self.who, usd=str(usd), at=iso(now_utc())))
            return i

    def end(self, i: str, usd: Decimal | None) -> None:
        """None: unknown, so the whole hold stays. A cost above the hold is counted as it is."""
        with self.lock:
            hold = self.open.get(i)
            if hold is not None:
                known = usd is not None and usd.is_finite() and usd >= 0
                self._write(dict(event='end', id=i, who=hold['who'], usd=str(usd) if known else hold['usd'],
                                 known=known, at=iso(now_utc())))


class Watch:
    """What went wrong on our side during a message, and the models that answered."""

    def __init__(self):
        self.faults, self.models = [], set()

    def fault(self, text: str) -> None:
        self.faults.append(text)


class _Job:
    """A ledger job that says why it refused."""

    def __init__(self, inner, watch: Watch):
        self._inner, self._watch = inner, watch

    def reserve(self, *args, **kw):
        from app.accounting import BudgetDenied
        try:
            return self._inner.reserve(*args, **kw)
        except BudgetDenied as exc:
            # A buyer job's own USD 1 and 120 s are Scout's limits as deployed. The rest is the project's money.
            if not str(exc).startswith(('buyer:', 'Run deadline')):
                self._watch.fault(f'the ledger refused a call: {exc}')
            raise

    def __getattr__(self, name):
        return getattr(self._inner, name)


class MeteredBudget:
    """A model call's ledger budget that first takes its worst case from the meter."""

    def __init__(self, inner, meter: Meter, watch: Watch):
        for k, v in (('_inner', inner), ('_meter', meter), ('_watch', watch)):
            object.__setattr__(self, k, v)
        job = getattr(inner, 'job', None)
        if job is not None:
            inner.job = _Job(job, watch)

    def reserve_spend(self, amount):
        if amount is None:
            return self._inner.reserve_spend(None)
        i = self._meter.hold(Decimal(str(amount)))
        if i is None:
            self._watch.fault('the stop limit refused a call')
            return None
        try:
            held = self._inner.reserve_spend(amount)
        except BaseException as exc:
            self._meter.end(i, None)      # it may have been reserved: the worst case stays
            self._watch.fault(f'the ledger failed ({type(exc).__name__})')
            raise
        if held is None:
            self._meter.end(i, Decimal(0))
            return None
        return _Held(held, self._meter, i)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)


class _Held:
    def __init__(self, inner, meter: Meter, i: str):
        self._inner, self._meter, self._i = inner, meter, i

    def commit(self, actual):
        cost = None
        try:
            cost = None if actual is None else Decimal(str(actual))
        except InvalidOperation:
            pass
        try:
            self._inner.commit(actual)
        finally:
            self._meter.end(self._i, cost)

    def release(self):
        self._inner.release()             # a refused release keeps the hold, in the ledger and here
        self._meter.end(self._i, Decimal(0))

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install(turns, meter: Meter, watch: Watch) -> None:
    """Every model call of the conversation's turns (the reader, each search, each background search) goes through the
    meter, and provider faults are seen."""
    seen = set()

    def metered(budget):
        if budget is None:
            watch.fault('a model call without a ledger budget')
            raise Stop('a model call without a ledger budget')
        return MeteredBudget(budget, meter, watch)

    def guarded(make, *args):
        try:
            return make(*args)
        except Stop:
            raise
        except Exception as exc:
            watch.fault(f'the ledger could not open a job ({type(exc).__name__})')
            raise

    def watched(provider):
        if provider is None or id(provider) in seen:
            return
        inner = provider.generate

        @functools.wraps(inner)           # the agent looks at the keywords this takes
        def generate(*args, **kw):
            result = inner(*args, **kw)
            model = (result.usage or {}).get('actual_model')
            if model:
                watch.models.add(model)
            if result.status in SETUP_STATUSES:
                watch.fault(f'the model route answered {result.status}')
            return result
        provider.generate = generate
        seen.add(id(provider))

    watched(turns.reader_provider)
    reader_budget, runner_factory = turns.reader_budget, turns.runner_factory
    if reader_budget is None:
        raise Stop('the reader has no ledger budget')
    turns.reader_budget = lambda run_id: metered(guarded(reader_budget, run_id))

    def runner():
        made = runner_factory()
        watched(getattr(made, 'provider', None))
        inner = getattr(made, 'budget_factory', None)

        def factory(run_id):
            budget, job = guarded(inner, run_id) if inner else (None, None)
            return metered(budget), job
        made.budget_factory = factory
        return made
    turns.runner_factory = runner


# ---- records -------------------------------------------------------------------------------------------------------

def write_json(path: Path, value) -> None:
    """Whole or not at all, and on the disk before it counts as saved."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(value, ensure_ascii=False, indent=1) + '\n')
        fh.flush()
        os.fsync(fh.fileno())
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:           # Windows: something reads the old file for a moment
            if attempt == 7:
                raise
            time.sleep(0.1 * (attempt + 1))


class Store(runs.Store):
    """Scout's records, one per (arm, item, run). The control's are in ``control/``, so the arms can't mix."""

    def load(self, key, item, arm=None) -> dict:
        p = self.path(key)
        if p.exists():
            rec = json.loads(p.read_text('utf-8'))
            if (rec['arm'], rec['item'], rec['run'], rec['kind'], rec['language']) != (
                    *key, item['kind'], item['language']):
                raise Stop(f'{p.name} holds another item')
            return rec
        return dict(id=key[1], item=key[1], run=key[2], arm=key[0], kind=item['kind'], language=item['language'],
                    model=MODEL, effort=EFFORT, started=c611.now(), finished=None, conversation=None, key=None,
                    turns=[], departures=[], done=False)

    def put(self, rec: dict) -> None:
        write_json(self.path((rec['arm'], rec['item'], rec['run'])), rec)


class ControlStore(c611.Store):
    def put(self, rec: dict) -> None:
        write_json(self.path(rec['id']), rec)


class ControlRunner(c611.Runner):
    """The control's runner, with a crash treated as for Scout: a send left ``sending`` (the process died or was
    stopped by hand while it was out) is interrupted, not a used try, and its booked hold stays counted."""

    def turn(self, rec: dict) -> None:
        turn, n = rec['turns'][-1], len(rec['turns'])
        departures = rec.setdefault('departures', [])
        for a in turn['attempts']:
            if a['status'] == 'sending':
                a['status'] = 'interrupted'          # booked_usd is left as it is
                departures.append(f'turn {n}: the run was interrupted while a message was out')
                self.store.put(rec)
        used = sum(a['status'] not in ('not_sent', 'interrupted') and a['status'] not in c611.SETUP_FAULTS
                   for a in turn['attempts'])
        for _ in range(used, SEND_TRIES):
            sent = [a for a in turn['attempts'] if a['status'] != 'not_sent']
            last = sent[-1]['status'] if sent else None
            status = self.attempt(rec)
            if last == 'interrupted' or last in c611.SETUP_FAULTS:
                departures.append(f'turn {n}: sent again after the run stopped ({last})')
                self.store.put(rec)
            if status == 'ok':
                return
        turn['status'] = 'no_answer'
        self.store.put(rec)


# ---- Scout ---------------------------------------------------------------------------------------------------------

SAME = {'origin': 'http://testserver'}


class Scout:
    """One message to Scout through HTTP, as the page sends it."""

    def __init__(self, client, service, watch: Watch, *, seconds=TURN_SECONDS, settle=SETTLE_SECONDS, poll=0.25,
                 clock=time.monotonic, sleep=time.sleep):
        self.client, self.service, self.watch = client, service, watch
        self.seconds, self.settle, self.poll, self.clock, self.sleep = seconds, settle, poll, clock, sleep
        self.posted = None                 # the clock when the message itself was posted

    def headers(self, rec: dict) -> dict:
        from app.scout.conversation_api import KEY_HEADER
        return {**SAME, KEY_HEADER: rec['key']}

    def state(self, rec: dict) -> dict:
        r = self.client.get(f'/api/conversations/{rec["conversation"]}', headers=self.headers(rec))
        if r.status_code != 200:
            raise Stop(f'{rec["item"]}: the conversation could not be read ({r.status_code})')
        return r.json()

    def running(self, state: dict) -> bool:
        return state.get('status') in ('queued', 'running')

    def send(self, rec: dict, text: str, a: dict, saved) -> dict | None:
        """Post the message; None and ``a`` filled when it was refused. ``saved`` writes the record."""
        if rec['conversation'] is None:
            self.posted = self.clock()
            r = self.client.post('/api/conversations', json=dict(text=text, client_id=a['client_id']), headers=SAME)
        else:
            for _ in range(3):     # a background search that has just ended may have saved a new version: read it again
                version = self.state(rec)['version']
                self.posted = self.clock()
                r = self.client.post(f'/api/conversations/{rec["conversation"]}/messages', headers=self.headers(rec),
                                     json=dict(text=text, client_id=a['client_id'], expects=version))
                if r.status_code != 409:
                    break
        body = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
        if r.status_code == 202:
            if rec['conversation'] is None:
                rec.update(conversation=body['conversation'], key=body['key'])
            a['turn'] = body['turn']
            saved()
            return body
        # Scout's own limits (a conversation's messages, shop pages or money, or a message too long) are its answer.
        # Anything else is this harness or this computer.
        own = r.status_code == 422 or (r.status_code == 429 and body.get('limit') in ('messages', 'shop_requests', 'spend'))
        a.update(status='error' if own else 'setup', detail=f'refused {r.status_code}: {body.get("limit") or "message"}')
        return None

    def wait(self, rec: dict, a: dict, started: float) -> dict | None:
        """The state once the turn has ended, or None when it still runs after the limit (it is then stopped).
        ``started``: when the message was posted. A turn seen ended is kept, even when this loop sees it late."""
        while True:
            state = self.state(rec)
            if not self.running(state):
                return state
            if self.clock() - started > self.seconds:
                self.client.post(f'/api/conversations/{rec["conversation"]}/stop', json=dict(turn=a['turn']),
                                 headers=self.headers(rec))
                return None
            self.sleep(self.poll)

    def quiet(self, rec: dict, *, stop_background: bool) -> None:
        """Wait until nothing of this conversation runs: no call of one item is out while another is measured."""
        until = self.clock() + self.settle
        asked = False
        while True:
            state = self.state(rec)
            bg = state.get('background') or {}
            busy = stop_background and bg.get('state') in ('queued', 'running')
            if busy and not asked:
                asked = True
                self.client.post(f'/api/conversations/{rec["conversation"]}/stop', json=dict(turn=bg['turn']),
                                 headers=self.headers(rec))
            if not self.running(state) and not busy and not (asked and self._searching(rec)):
                return
            if self.clock() > until:
                raise Stop(f'{rec["item"]}: Scout did not end its work in {self.settle} s')
            self.sleep(self.poll)

    def _searching(self, rec: dict) -> bool:
        bg = getattr(self.service, '_background', {}).get(rec['conversation'])
        return bg is not None and not bg.finished.is_set()

    def spent(self, rec: dict) -> Decimal:
        conv = self.service.store.get(rec['conversation']) if rec['conversation'] else None
        c = conv.counters if conv else dict(spend_settled_usd='0', spend_uncertain_usd='0')
        return Decimal(c['spend_settled_usd']) + Decimal(c['spend_uncertain_usd'])

    def worst(self, rec: dict) -> Decimal:
        """The most the next message can spend: the conversation's allowance, and one buyer job for the calls that
        read the message."""
        from app.scout.conversation_api import CONVERSATION_USD
        return max(Decimal(0), CONVERSATION_USD - self.spent(rec)) + BUYER_JOB_USD

    def taken(self, rec: dict, a: dict) -> dict | None:
        """After a restart: the finished turn of a message that was out, when Scout saved it."""
        if rec['conversation'] is None:
            return None
        conv = self.service.store.get(rec['conversation'])
        n = a['turn'] or (conv.seen_client_id(a['client_id']) if conv else None)
        if n is None:
            return None
        a['turn'] = n
        state = self.state(rec)
        done = state['turn'] != n or state['status'] in ('idle', 'limit')
        return state if done and any(m.get('turn') == n and m['role'] == 'scout' for m in state['messages']) else None


def failed(state: dict, n: int) -> bool:
    """The server's own message that the turn failed (or nothing, after an interruption)."""
    from eval.run_dev_conversations import is_failure_notice
    said = [m for m in state['messages'] if m.get('turn') == n and m.get('role') == 'scout']
    if not said:
        return True
    return any(m.get('kind') == 'notice' and (m.get('retry') or is_failure_notice(m.get('text') or '')) for m in said)


class Runner:
    def __init__(self, store: Store, items: dict, scout: Scout, meter: Meter, *, emit=print):
        self.store, self.items, self.scout, self.meter, self.emit = store, items, scout, meter, emit

    def job(self, key) -> str:
        item = self.items[key[1]]
        rec = self.store.load(key, item)
        if rec['done']:
            return 'done'
        self.meter.who = '/'.join(map(str, key))
        while not c611.finished(rec):
            turns = rec['turns']
            if turns and turns[-1]['status'] is None:
                self.turn(rec)
            elif c611.waiting(rec):
                runs.judge(item, rec)
                self.compare(rec)
            else:
                turns.append(c611.new_turn(c611.next_line(item, rec)))
                self.store.put(rec)
                self.turn(rec)
            self.store.put(rec)
        rec['spend_usd'] = str(self.meter.total(self.meter.who))
        rec.update(done=True, finished=rec['finished'] or c611.now())
        self.store.put(rec)
        if rec['conversation']:
            self.scout.quiet(rec, stop_background=True)
            self.faults(rec, 'after the last message')
        rec['spend_usd'] = str(self.meter.total(self.meter.who))
        self.store.put(rec)
        self.emit(f'{"/".join(map(str, key))} ' + ' '.join(t['status'] for t in rec['turns']))
        return 'done'

    def compare(self, rec: dict) -> None:
        """For a person: the rules counted fewer options than the cards shown, where that can change the next line."""
        turn = rec['turns'][-1]
        cards = {(c['title'], c['variant']) for c in turn['reply']['cards'] if c['status'] is None}
        read = turn['read']['options']
        if min(read, 2) < min(len(cards), 2):
            turn['check'] = f'{len(cards)} cards were shown and the rules counted {read} options'

    def turn(self, rec: dict) -> None:
        turn, n = rec['turns'][-1], len(rec['turns'])
        for a in turn['attempts']:
            if a['status'] == 'sending':
                state = self.scout.taken(rec, a)
                if state is not None:
                    rec['departures'].append(f'turn {n}: the run was interrupted while Scout answered; its saved answer is used')
                    self.close(rec, a, state, at=next(m['at'] for m in reversed(state['messages'])
                                                      if m.get('turn') == a['turn'] and m['role'] == 'scout'))
                else:
                    a['status'] = 'interrupted'
                    rec['departures'].append(f'turn {n}: the run was interrupted while a message was out')
                self.store.put(rec)
        while turn['status'] is None:
            counted = [a for a in turn['attempts'] if a['status'] in COUNTED]
            if len(counted) >= SEND_TRIES:                     # protocol, section 2: an error is resent once
                turn['status'] = 'no_answer'
                return
            if rec['conversation'] is not None:
                # A turn stopped at its limit may still be ending. Before a resend after a timeout nothing of the first
                # send may still run, so two paid searches are never out at once.
                self.scout.quiet(rec, stop_background=bool(counted) and counted[-1]['status'] == 'timeout')
            self.faults(rec, f'turn {n}: before this message')
            worst = self.scout.worst(rec)
            if worst > self.meter.left():
                raise Stop(f'stop limit: USD {self.meter.left()} left, USD {worst} needed for the next message')
            last = turn['attempts'][-1]['status'] if turn['attempts'] else None
            if last in COUNTED:
                rec['departures'].append(f'turn {n}: sent again after {last}')
            elif last is not None:
                rec['departures'].append(f'turn {n}: sent again after the run stopped ({last})')
            elif n > 1 and rec['conversation'] is None:
                rec['departures'].append(f'turn {n}: no earlier message was taken, so this one opens a new conversation')
            a = dict(sent=c611.now(), received=None, status='sending', client_id=secrets.token_hex(12), turn=None, seconds=0,
                     detail=None)
            turn['attempts'].append(a)
            self.store.put(rec)
            self.scout.posted = None
            started = self.scout.clock()
            body = self.scout.send(rec, turn['say'], a, lambda: self.store.put(rec))
            started = self.scout.posted if self.scout.posted is not None else started   # measured from the send
            if body is None:
                a.update(received=c611.now(), seconds=round(self.scout.clock() - started, 3))
            else:
                state = self.scout.wait(rec, a, started)
                a.update(received=c611.now(), seconds=round(self.scout.clock() - started, 3))
                if state is None:
                    a['status'] = 'timeout'
                else:
                    self.close(rec, a, state)
            faults = '; '.join(dict.fromkeys(self.scout.watch.faults))[:300]
            self.scout.watch.faults.clear()
            if faults and a['status'] == 'ok':
                # Scout answered and the answer was paid for: it is kept, and the run stops for a person to look.
                rec['departures'].append(f'turn {n}: a fault on our side during this answer ({faults}); the answer is kept')
                self.store.put(rec)
                raise Stop(f'{rec["arm"]}/{rec["item"]}: {faults}')
            if faults:                                         # our side: the failure is not Scout's, and is not counted
                a.update(status='setup', detail=faults)
                turn.update(status=None, reply=None)
            self.store.put(rec)
            if a['status'] == 'setup':
                rec['departures'].append(f'turn {n}: a send stopped the run ({a["detail"]})')
                self.store.put(rec)
                raise Stop(f'{rec["arm"]}/{rec["item"]}: {a["detail"]}')

    def faults(self, rec: dict, where: str) -> None:
        """Faults on our side between messages (a background search, a stop) are written down, never lost."""
        if self.scout.watch.faults:
            rec['departures'].append(f'{where}: a fault on our side ({"; ".join(dict.fromkeys(self.scout.watch.faults))[:300]})')
            self.scout.watch.faults.clear()
            self.store.put(rec)

    def close(self, rec: dict, a: dict, state: dict, at: str | None = None) -> None:
        """Fill the attempt and the turn from a turn that ended. ``at``: when Scout saved it (after a restart)."""
        turn = rec['turns'][-1]
        if at is not None:
            at = max(at, a['sent'], key=gl.utc)      # Scout saves whole seconds
            a.update(received=at, seconds=round((gl.utc(at) - gl.utc(a['sent'])).total_seconds(), 3))
            if a['seconds'] > self.scout.seconds:
                a['status'] = 'timeout'
                return
        shown = view.render(state, a['turn'])
        a['kinds'] = shown['kinds']
        if failed(state, a['turn']):
            a.update(status='error', detail=(shown['notices'] or ['no message'])[0][:200])
        elif shown['empty']:
            a['status'] = 'empty'
        else:
            a['status'] = 'ok'
            turn.update(status='ok', reply=shown)


# ---- the graders' format -------------------------------------------------------------------------------------------

def transcript(rec: dict, models=()) -> dict:
    """A Scout record in the graders' format (eval/grade_links.py), up to its last decided turn."""
    turns, departures = [], list(rec['departures'])
    for n, t in enumerate(rec['turns'], 1):
        if t['status'] is None:
            break
        ok = t['status'] == 'ok'
        last = [a for a in t['attempts'] if a['status'] in COUNTED][-1]
        reply = t['reply'] if ok else dict(text='', links=[])
        turns.append(dict(buyer=t['say'], reply=reply['text'], links=reply['links'], status=t['status'],
                          sent_at=last['sent'], replied_at=last['received'], judgment=t['judgment'],
                          shown={k: reply.get(k) for k in ('cards', 'questions', 'changes', 'notices', 'suggested', 'language')},
                          sends=[{k: a.get(k) for k in ('sent', 'received', 'status', 'seconds', 'detail')}
                                 for a in t['attempts']]))
        if t.get('check'):
            turns[-1]['check'] = t['check']
    return dict(format=1, arm=rec['arm'], item=rec['item'], run=rec['run'], language=rec['language'], model=rec['model'],
                effort=rec['effort'], turns=turns, departures=departures, interface='conversation API in process',
                started=rec['started'], finished=rec['finished'], cost_usd=rec.get('spend_usd'))


def control_transcript(rec: dict) -> dict:
    """The control's own adapter, up to the last decided turn."""
    turns = []
    for t in rec['turns']:
        if t['status'] is None:
            break
        turns.append(t)
    t = c611.transcript(dict(rec, turns=turns))
    return dict(t, departures=t['departures'] + rec.get('departures', []))


def pair_gap(a: dict, b: dict) -> float:
    """Minutes between the first messages of an item's two arms."""
    return round(abs((gl.utc(a['turns'][0]['sent_at']) - gl.utc(b['turns'][0]['sent_at'])).total_seconds()) / 60, 1)


def transcripts(store: Store, control: ControlStore, *, partial: bool) -> list[dict]:
    out = []
    for rec in store.all():
        if rec['done'] or partial and any(t['status'] for t in rec['turns']):
            out.append(transcript(rec))
    for rec in control.all():
        if rec['done'] or partial and any(t['status'] for t in rec['turns']):
            out.append(control_transcript(rec))
    if not partial:
        by = {(t['arm'], t['item']): t for t in out if t['run'] == 1}
        for (arm, item), t in by.items():
            other = by.get(('control', item)) if arm == 'scout' else None
            if other and pair_gap(t, other) > PAIR_MINUTES:
                for x in (t, other):
                    x['departures'].append(f'Scout and the control ran this item {pair_gap(t, other)} minutes apart')
    return out


# ---- the page reader -----------------------------------------------------------------------------------------------

def reader_command(folder: Path, evidence: Path) -> list[str]:
    return [sys.executable, '-m', 'eval.grade_links', 'read', str(folder), '--out', str(evidence), '--live']


def run_reader(folder: Path, evidence: Path) -> int:
    """The same reader as every arm, in its own process: its pauses at a slow shop never reach Scout's reads."""
    try:
        return subprocess.run(reader_command(folder, evidence), cwd=ROOT, timeout=READER_TIMEOUT).returncode
    except subprocess.TimeoutExpired:
        return 1


class Reading:
    def __init__(self, out: Path, store: Store, control: ControlStore, *, reader=run_reader, now=now_utc, emit=print):
        self.folder, self.evidence = out / 'reading', out / 'evidence'
        self.store, self.control, self.reader, self.now, self.emit = store, control, reader, now, emit
        self.broken = False

    def refresh(self) -> list[dict]:
        """Every answered message so far, also of open items, where the reader finds it."""
        found = transcripts(self.store, self.control, partial=True)
        for t in found:
            problems = gl.validate(t)
            if problems:
                raise Stop(f'{gl.name_of(t)}: {"; ".join(problems)}')
            path = self.folder / t['arm'] / f'{t["item"]}-{t["run"]}.json'
            text = json.dumps(t, ensure_ascii=False, indent=1) + '\n'
            if not path.exists() or path.read_text('utf-8') != text:
                write_json(path, t)
        return found

    def oldest(self) -> datetime | None:
        links = gl.wanted(self.refresh(), gl.Evidence(self.evidence), self.now())
        return links[0]['shown_at'] if links else None

    def due(self, ahead: timedelta) -> bool:
        """A reply would wait more than 30 minutes for the reader if the next item takes its longest."""
        oldest = self.oldest()
        return oldest is not None and self.now() - oldest + ahead >= READ_EVERY

    def read(self) -> None:
        for _ in range(2):
            if self.oldest() is None:
                return
            self.emit('reading the links shown so far')
            if self.reader(self.folder, self.evidence) == 0:
                return
        self.broken = True
        raise Stop('the page reader failed twice; run it by hand within the hour: '
                   + subprocess.list2cmdline(reader_command(self.folder, self.evidence)))


# ---- the run -------------------------------------------------------------------------------------------------------

def control_done(control: ControlStore, item: str) -> bool:
    p = control.path(item)
    return p.exists() and json.loads(p.read_text('utf-8'))['done']


def run(keys, items, env, *, store: Store, control: ControlStore, reading: Reading, meter: Meter, emit=print) -> int:
    """Every item in order; what is done is left alone. Returns how many are done."""
    scout = Runner(store, items, env.scout, meter, emit=emit)

    def done(key):
        if key[0] == 'control':
            return control_done(control, key[1])
        p = store.path(key)
        return p.exists() and json.loads(p.read_text('utf-8'))['done']

    def money(key):
        kind = items[key[1]]['kind']
        return CONTROL_JOB[kind] if key[0] == 'control' else Decimal('1.50') + BUYER_JOB_USD

    try:
        for n, key in enumerate(keys):
            if done(key):
                continue
            ahead = timedelta(seconds=LONGEST[key[0], items[key[1]]['kind']])
            if reading.due(ahead):
                reading.read()
            # A pair starts only when both arms can start, so money never leaves an item with one arm.
            partner = keys[n + 1] if n + 1 < len(keys) and keys[n + 1][1:] == key[1:] and not done(keys[n + 1]) else None
            need = money(key) + (money(partner) if partner else 0)
            if need > meter.left():
                raise Stop(f'stop limit: USD {meter.left()} left, USD {need} needed to start {key[1]}')
            env.before(key)
            if key[0] == 'scout':
                scout.job(key)
            else:
                # The control's own check is on its own money, so it gets what Scout leaves of the limit.
                limit = meter.ceiling - meter.total()
                if limit <= 0:
                    raise Stop('stop limit: nothing left for the control')
                result = ControlRunner(control, send=env.control_send, hold=env.control_hold, stop_usd=limit,
                                     reader=runs.judge).item(items[key[1]])
                emit(f'control/{key[1]} {result}')
        reading.read()
    except BaseException:
        if not reading.broken:
            try:
                reading.read()            # what was answered is still read in time
            except Stop as exc:
                emit(f'LINKS NOT READ: {exc}')
        raise
    return sum(done(k) for k in keys)


def money_of(args) -> Decimal:
    """What Scout and the control may spend together."""
    values = (args.stop_usd, args.already_usd, args.graders_usd)
    if not all(v.is_finite() and v >= 0 for v in values) or args.stop_usd <= 0:
        raise Stop('the amounts must be known and not negative')
    if args.stop_usd > PLAN_STOP_USD:
        raise Stop(f'--stop-usd is above the protocol\'s USD {PLAN_STOP_USD}')
    if args.graders_usd <= 0:
        raise Stop("the graders' money must be set aside")
    left = args.stop_usd - args.already_usd - args.graders_usd
    if left <= 0:
        raise Stop('nothing is left for the runs')
    return left


def frozen_money(out: Path, args) -> None:
    """The amounts of the first start hold for every restart; a restart may lower the limit, never raise it."""
    path = out / 'money.json'
    now = dict(stop_usd=str(args.stop_usd), already_usd=str(args.already_usd), graders_usd=str(args.graders_usd))
    if not path.exists():
        write_json(path, dict(now, at=c611.now()))
        return
    old = json.loads(path.read_text('utf-8'))
    raised = [k for k, up in (('stop_usd', 1), ('already_usd', -1), ('graders_usd', -1))
              if (Decimal(now[k]) - Decimal(old[k])) * up > 0]
    if raised:
        raise Stop('a restart may not raise the limit of the first start (' + ', '.join(
            f'--{k.replace("_", "-")} {old[k]}' for k in raised) + ')')


def api_limits() -> dict:
    from app.scout import conversation_api as api
    return {k: str(getattr(api, k)) for k in ('MAX_TEXT', 'MAX_MESSAGES', 'MAX_SEARCHES', 'MAX_SHOP_REQUESTS',
                                              'CONVERSATION_USD', 'SEARCH_RESERVE_USD', 'MIN_SEARCH_RESERVE_USD',
                                              'QUICK_RESERVE_USD', 'SEARCH_LANES', 'QUICK_LANES', 'MAX_QUEUED')}


def live(args, builder) -> int:
    ceiling = money_of(args)
    items = check_requests(args.requests, args.sha256, trial=args.trial)
    have = set(items) if args.trial else None
    if args.ids:                                   # a subset of the items (the agentic experiment's quick check)
        if not set(args.ids) <= set(items):
            raise Stop('--ids names an item the file does not hold')
        have = set(args.ids) & (have if have is not None else set(items))
    keys = selection(conversation=not args.no_conversation, repeats=not args.no_repeats, control=not args.no_control,
                     have=have)
    store, control = Store(args.out), ControlStore(args.out / 'control')
    if args.requests.resolve().is_relative_to(store.out):
        raise Stop('the request file must not be inside --out')
    with c611.Lock(SimpleNamespace(out=store.out)):
        commit = args.check_code()
        frozen_money(store.out, args)
        meter = Meter(store.out / 'spend.jsonl', ceiling, others=control.spent)
        watch = Watch()
        # Fixed before anything is built or sent: this folder belongs to these items, this code and this order.
        runs.frozen(store, dict(
            trial=args.trial, requests=args.sha256.lower(), commit=commit, scout_version=args.scout_commit,
            selection=[list(k) for k in keys], catalogue_run=args.catalog_run,
            inference_sha256=hashlib.sha256(args.inference.read_bytes()).hexdigest(),
            rules=hashlib.sha256(Path(rules.__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
            settings=SET, limits=api_limits(), turn_seconds=TURN_SECONDS, model=MODEL, effort=EFFORT))
        started = dict(at=c611.now(), commit=commit, stop_usd=str(args.stop_usd), already_usd=str(args.already_usd),
                       graders_usd=str(args.graders_usd), scout_and_control_usd=str(ceiling),
                       spent_before=str(meter.total() + control.spent()), dropped=[
                           n for n, on in (('cards', args.no_conversation), ('repeats', args.no_repeats),
                                           ('control', args.no_control)) if on])
        env = builder(args, store, meter, watch)
        try:
            write_json(store.out / f'start-{started["at"][:19].replace(":", "")}-{secrets.token_hex(2)}.json',
                       dict(started, environment=env.facts))
            reading = Reading(store.out, store, control, reader=env.reader)
            done = run(keys, items, env, store=store, control=control, reading=reading, meter=meter)
            print(f'{done} of {len(keys)} items done')
            return 0
        finally:
            env.close()
            print(f'Scout USD {meter.total()}, control USD {control.spent()}, limit USD {ceiling}; models {sorted(watch.models)}')


def build(args, store: Store, meter: Meter, watch: Watch):
    """The real Scout, control and reader. Contacts the catalogue database and the ledger; sends no message."""
    from eval import run_dev_conversations as dev
    check_imports()
    for parent in [ROOT, *ROOT.parents]:
        if (parent / '.env').exists():
            dev.load_env_key(parent / '.env', 'OPENROUTER_API_KEY')
            break
    key = os.environ.get('OPENROUTER_API_KEY', '')
    if not key.strip():
        raise Stop('OPENROUTER_API_KEY is not set')
    check_env(os.environ)
    os.environ.update(SET, TECHSCOUT_INFERENCE_CONFIG=str(args.inference.resolve()),
                      TECHSCOUT_CONVERSATIONS_DIR=str(store.out / 'conversations'))
    os.environ.pop('TECHSCOUT_SHOPS_FILE', None)
    from app.inference import load_inference_config
    from app.scout import conversation_api as api, shops
    from app.scout.catalog import ShopSearch
    from app.scout.conversation_turn import turn_mode
    from app.scout.web import SafeWeb
    cfg = load_inference_config(args.inference)
    check_route(cfg)
    if turn_mode(os.environ) != 'hybrid':
        raise Stop('the turn mode is not hybrid')
    # The exact shop directory and catalogue run of the first start, for every start.
    pinned = store.out / 'shops' / 'scout-shops.json'
    if not pinned.exists():
        pinned.parent.mkdir(parents=True, exist_ok=True)
        pinned.write_bytes((shops.ensure_current() / 'scout-shops.json').read_bytes())
    else:
        shops.ensure_current()
    os.environ['TECHSCOUT_SHOPS_FILE'] = str(pinned)
    search = ShopSearch(SafeWeb())
    search.ensure_snapshot(args.catalog_run)
    catalogue = check_catalogue(search, args.catalog_run, now_utc())
    from fastapi.testclient import TestClient
    from app.scout.server import create_app
    old_day = api.DAY_USD
    api.DAY_USD = Decimal(100_000)                 # the page's daily limit only; --stop-usd replaces it here
    app = create_app(allowed_hosts=('testserver',), refresh_catalog=True, conversations=True,
                     runs_dir=store.out / 'runs')
    service = app.state.conversations
    install(service.runner, meter, watch)
    if not app.state.warmed.wait(WARM_SECONDS) or app.state.server_state.get('warm_error'):
        service.close(5)
        api.DAY_USD = old_day
        raise Stop('the catalogue and the shop indexes did not load')

    before = Freshness(search, args.catalog_run, store.out / 'stale-shops.jsonl')

    def close():
        service.close(10)
        api.DAY_USD = old_day
    return SimpleNamespace(scout=Scout(TestClient(app), service, watch), before=before, close=close, reader=run_reader,
                           control_send=c611.openrouter_client(key), control_hold=c611.ledger_hold,
                           facts=dict(catalogue=catalogue, shops_sha256=hashlib.sha256(pinned.read_bytes()).hexdigest(),
                                      route=dict(model=cfg.route.model, provider=cfg.route.provider, effort=cfg.effort),
                                      day_usd=str(api.DAY_USD), deployed_day_usd=str(old_day), python=sys.version.split()[0]))


# ---- outputs -------------------------------------------------------------------------------------------------------

def coverage(store: Store, control: ControlStore) -> tuple[list[tuple], list[tuple]]:
    """(done, not finished) of the selection recorded at the first start."""
    keys = [tuple(k) for k in json.loads((store.out / 'settings.json').read_text('utf-8'))['selection']]
    have = {(r['arm'], r['item'], r['run']) for r in store.all() if r['done']}
    have |= {('control', r['id'], 1) for r in control.all() if r['done']}
    return [k for k in keys if k in have], [k for k in keys if k not in have]


def tried(arm: str, status: str) -> bool:
    """A send that counts as one of a turn's two tries."""
    if arm == 'scout':
        return status in COUNTED
    return status not in ('not_sent', 'sending', 'interrupted') and status not in c611.SETUP_FAULTS


def status(store: Store, control: ControlStore) -> list[str]:
    done, left = coverage(store, control)
    out = []
    for arm in ('scout', 'control'):
        recs = [r for r in (store.all() if arm == 'scout' else control.all())]
        turns = [t for r in recs for t in r['turns']]
        sends = Counter(a['status'] for t in turns for a in t['attempts'])
        resent = sum(max(0, sum(tried(arm, a['status']) for a in t['attempts']) - 1) for t in turns)
        out.append(f'{arm}: {sum(k[0] == arm for k in done)} done, {sum(k[0] == arm for k in left)} not finished, '
                   f'{resent} resends, {sum(t["status"] == "no_answer" for t in turns)} unanswered turns, '
                   f'sends {dict(sends)}')
    stale = store.out / 'stale-shops.jsonl'
    if stale.exists():
        out.append('shops read live after their snapshot aged: ' + ', '.join(
            x for line in stale.read_text('utf-8').splitlines() for x in json.loads(line)['stale']))
    out.append('not finished: ' + (' '.join('/'.join(map(str, k)) for k in left) or 'none'))
    out.append('rules to check by hand: ' + (' '.join(f'{r["arm"]}/{r["item"]}/{r["run"]} turn {n}' for r in store.all()
                                                      for n, t in enumerate(r['turns'], 1) if t.get('check')) or 'none'))
    return out


def export(store: Store, control: ControlStore, to: Path) -> str:
    to = to.resolve()
    if to.is_relative_to(store.out) or to.exists() and any(to.iterdir()):
        raise Stop('--to must be an empty folder outside --out')
    if json.loads((store.out / 'settings.json').read_text('utf-8'))['trial']:
        raise Stop('this folder holds a trial, not the comparison')
    Store(to)                                      # refuses a folder inside the repository
    done, left = coverage(store, control)
    found = transcripts(store, control, partial=False)
    if sorted((t['arm'], t['item'], t['run']) for t in found) != sorted(done):
        raise Stop('the records do not match the recorded selection')
    problems = [f'{gl.name_of(t)}: {p}' for t in found for p in gl.validate(t)]
    if problems:
        raise Stop('; '.join(problems))
    for t in found:
        write_json(to / t['arm'] / f'{t["item"]}-{t["run"]}.json', t)
    return f'{len(found)} written; not finished, left out: ' + (' '.join('/'.join(map(str, k)) for k in left) or 'none')


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    cmds = {c: sub.add_parser(c) for c in ('plan', 'run', 'status', 'wrong', 'export')}
    for c in ('plan', 'run'):
        for f in ('no-conversation', 'no-repeats', 'no-control'):
            cmds[c].add_argument(f'--{f}', action='store_true', help="the protocol's drop order; fixed at the first start")
    r = cmds['run']
    for f in ('requests', 'inference'):
        r.add_argument(f'--{f}', type=Path, required=True)
    for f in ('sha256', 'catalog-run'):
        r.add_argument(f'--{f}', required=True)
    for f in ('stop-usd', 'already-usd', 'graders-usd'):
        r.add_argument(f'--{f}', type=Decimal, required=True)
    r.add_argument('--trial', action='store_true', help='made-up items of the same shape; never exported')
    r.add_argument('--ids', nargs='+', help='run only these items (the agentic experiment, Amendment 3)')
    r.add_argument('--scout-commit', default=SCOUT_COMMIT,
                   help=f'the commit app/ and config/ must equal (default {SCOUT_COMMIT}, the #613 version)')
    r.add_argument('--live', action='store_true', help="required: this spends money and needs Hasan's yes")
    for c in ('run', 'status', 'wrong', 'export'):
        cmds[c].add_argument('--out', type=Path, required=True)
    for f in ('arm', 'id', 'text'):
        cmds['wrong'].add_argument(f'--{f}', required=True)
    for f in ('run-no', 'turn'):
        cmds['wrong'].add_argument(f'--{f}', type=int, required=True)
    cmds['export'].add_argument('--to', type=Path, required=True)
    return ap


def main(argv=None, *, builder=build, code=check_code) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd == 'plan':
            keys = selection(conversation=not args.no_conversation, repeats=not args.no_repeats, control=not args.no_control)
            print('\n'.join(estimate(keys)))
            return 0
        store = Store(args.out)
        control = ControlStore(store.out / 'control')
        if args.cmd == 'status':
            print('\n'.join(status(store, control)))
            print(f'Scout USD {Meter(store.out / "spend.jsonl", Decimal(0)).total()}, control USD {control.spent()}')
            return 0
        if args.cmd == 'export':
            print(export(store, control, args.to))
            return 0
        if args.cmd == 'wrong':
            with c611.Lock(SimpleNamespace(out=store.out)):
                where, path = (control, control.path(args.id)) if args.arm == 'control' else                     (store, store.path((args.arm, args.id, args.run_no)))
                rec = json.loads(path.read_text('utf-8'))
                rec.setdefault('departures', []).append(
                    f'turn {args.turn}: the buyer rules chose wrongly: {args.text}')
                where.put(rec)
            return 0
        if not args.live:
            raise Stop("nothing sent: a paid run needs --live and Hasan's yes in the session")
        args.out = store.out
        args.check_code = (lambda: code(base=args.scout_commit)) if args.scout_commit != SCOUT_COMMIT else code
        return live(args, builder)
    except KeyboardInterrupt:
        print('STOPPED by hand; run the same command again to go on', file=sys.stderr)
        return 1
    except (Stop, ValueError, OSError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
