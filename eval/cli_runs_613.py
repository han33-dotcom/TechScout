"""Comparison #610: the ChatGPT and Claude arms, run automatically through their command-line apps (#613).

    python -m eval.cli_runs_613 plan
    python -m eval.cli_runs_613 dry   <setup> --arm chatgpt_strongest [--live]
    python -m eval.cli_runs_613 rules-check                               # the buyer rules on labelled made-up replies
    python -m eval.cli_runs_613 run   <setup> --requests <file> --out <dir> [--arms ..] [--ids ..] [--run-no 1]
                                      [--no-conversation] [--live]
    python -m eval.cli_runs_613 run   <setup> --requests <file> --sha256 <hex> --out <dir> --arms .. [--ids ..]
                                      [--live]          # another sealed set: run 1 only (agentic experiment, stage 1)
    python -m eval.cli_runs_613 control run <control_611 options>         # the #611 arm (paid) with the same rules
    python -m eval.cli_runs_613 wrong --out <dir> --arm .. --id C01 --run-no 1 --turn 2 --text ".."   # a departure
    python -m eval.cli_runs_613 status --out <dir>
    python -m eval.cli_runs_613 export --out <dir> --to <folder> [--partial]   # #612 transcripts (checked)
    python -m eval.cli_runs_613 blind  --out <dir> --to <folder> --key <file>   # no arm, model, time or tool event

``<setup>`` is ``--work <folder> --codex-home <folder> --claude-home <folder> --codex <codex.exe> --claude <claude.exe>``
(and ``--lebtech-home <folder>`` for the ``lebtech`` arm, which keeps its conversations there).
Nothing is sent without ``--live``, which needs Hasan's yes in the session. The harness reads only the request file
it is given, checked against the SHA-256 in the #610 manifest (or ``--sha256`` for another sealed set), and the apps
never see its path.

The buyer's lines come from ``control_611`` and ``buyer_rules_613``: fixed code, the same for every arm (#610, Amendment 1).
A run can be stopped and started again at any time: each message is saved before and after it is sent.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
import threading
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import buyer_rules_613 as rules  # noqa: E402
from eval import cli_arms_613 as apps  # noqa: E402
from eval import comparison_610 as c610  # noqa: E402
from eval import control_611 as c611  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval.live_check_sample import wilson  # noqa: E402

Stop = c611.Stop
MANIFEST = ROOT / 'results/4-against-chatgpt-and-claude/data/manifest.json'
CASES = ROOT / 'eval/cli_rules_cases_613.json'
SEND_TRIES = c611.SEND_TRIES
COUNTED = {'ok', 'error', 'empty', 'timeout', 'wrong_model'}
UNKNOWN_WAIT = timedelta(minutes=20)
STRONGEST = ('chatgpt_strongest', 'claude_strongest')
HOME_LEAKS = ('CLAUDE.md', 'AGENTS.md', 'AGENTS.override.md', 'hooks.json')

# ---- the plan -----------------------------------------------------------------------------------------------------

def jobs(arms, *, conversation: bool = True, run_no=None, ids=None) -> list[list[tuple[str, str, int]]]:
    """Groups of (arm, item, run) that start together. The strongest first, then their repeats, then the defaults,
    so that what the protocol drops first comes last."""
    planned = [k for k in c610.plan(conversation) if k[0] in arms and (run_no is None or k[2] in run_no)
               and (ids is None or k[1] in ids)]
    stage = {k: (2 if k[0] not in STRONGEST else 0 if k[2] == 1 else 1) for k in planned}
    groups: dict = {}
    for k in planned:
        groups.setdefault((stage[k], k[2], k[1][0] != 'S', k[1]), []).append(k)
    return [sorted(groups[g]) for g in sorted(groups)]


def set_jobs(arms, items: dict, ids=None) -> list[list[tuple[str, str, int]]]:
    """Another sealed set (``--sha256``): each item once (run 1), all arms of an item together, in the file's order."""
    return [[(a, i, 1) for a in sorted(arms)] for i in items if ids is None or i in ids]


def messages(keys) -> tuple[int, int]:
    """Fewest and most messages (most: every single also needs its fixed follow-up line)."""
    cards = sum(k[1].startswith('C') for k in keys)
    return len(keys) - cards + c610.TURNS * cards, 2 * (len(keys) - cards) + c610.TURNS * cards


# ---- records ------------------------------------------------------------------------------------------------------

class Store(c611.Store):
    """One record per (arm, item, run); the apps' raw output beside it. Never inside the repository except var/."""

    def path(self, key) -> Path:
        return self.out / 'records' / key[0] / f'{key[1]}-{key[2]}.json'

    def load(self, key, item, arm) -> dict:
        p = self.path(key)
        if p.exists():
            return json.loads(p.read_text('utf-8'))
        return dict(id=key[1], item=key[1], run=key[2], arm=key[0], kind=item['kind'], language=item['language'],
                    model=arm.model, effort=arm.effort, app=arm.app, started=c611.now(), finished=None, session=None,
                    folder=secrets.token_hex(6), turns=[], departures=[], done=False)

    def put(self, rec: dict) -> None:
        write_json(self.path((rec['arm'], rec['item'], rec['run'])), rec)

    def all(self) -> list[dict]:
        return [json.loads(p.read_text('utf-8')) for p in sorted((self.out / 'records').rglob('*.json'))]

    def raw(self, name: str, reply: apps.Reply) -> None:
        folder = self.out / 'raw'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f'{name}.jsonl').write_text(reply.raw, 'utf-8', newline='')
        if reply.stderr:
            (folder / f'{name}.err.txt').write_text(reply.stderr, 'utf-8', newline='')


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', 'utf-8', newline='\n')
    tmp.replace(path)


class Folders:
    """Empty working folders with neutral names, away from any instruction file."""

    def __init__(self, work: Path):
        self.work = Path(work).resolve()
        if 'techscout' in str(self.work).lower() or self.work.is_relative_to(ROOT):
            raise Stop('--work must be outside the project')
        found = apps.leaks(self.work)
        if found:
            raise Stop(f'--work: an app would read {found[0]}; use a folder such as C:\\compare613\\work')

    def empty(self, name: str) -> Path:
        p = self.work / name
        p.mkdir(parents=True, exist_ok=True)
        if any(p.iterdir()) or apps.leaks(p):
            raise Stop(f'the working folder {p} is not empty')
        return p


def check_home(home: Path) -> Path:
    home = Path(home).resolve()
    if not home.is_dir() or 'techscout' in str(home).lower() or home.name in ('.claude', '.codex'):
        raise Stop(f'{home}: give the separate home folder made for these runs')
    for n in HOME_LEAKS:
        if (home / n).exists():
            raise Stop(f'{home / n} would be read by the app; remove it')
    return home


class Waiter:
    """Waits out a plan limit, within a ceiling, and logs each pause. Never buys anything and never works around it."""

    def __init__(self, log: Path | None, *, max_wait=timedelta(hours=6), now=lambda: datetime.now(timezone.utc),
                 sleep=time.sleep, stopped=None):
        self.log, self.max_wait, self.now, self.sleep = log, max_wait, now, sleep
        self.stopped, self.lock = stopped or threading.Event(), threading.Lock()

    def wait(self, reply: apps.Reply, who: str) -> None:
        start = self.now()
        until = start + UNKNOWN_WAIT
        if reply.resets_at:
            until = max(datetime.fromisoformat(reply.resets_at) + timedelta(minutes=2), start + timedelta(minutes=2))
        too_long = until - start > self.max_wait
        row = dict(who=who, at=start.isoformat(timespec='seconds'), until=until.isoformat(timespec='seconds'),
                   stated=bool(reply.resets_at), stopped=too_long, message=reply.detail)
        if self.log:
            with self.lock:
                self.log.parent.mkdir(parents=True, exist_ok=True)
                with self.log.open('a', encoding='utf-8', newline='\n') as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + '\n')
        print(f'plan limit ({who}): waiting until {row["until"]}', flush=True)
        if too_long:
            raise Stop(f'plan limit until {row["until"]}; run the same command again after that')
        while self.now() < until:
            if self.stopped.is_set():
                raise Stop('stopped while waiting for a plan limit')
            self.sleep(min(30, max(1, (until - self.now()).total_seconds())))


# ---- the buyer ------------------------------------------------------------------------------------------------------

def decision(kind: str, read: dict):
    """The part of a read that can change the buyer's next line: the cards only ask for at least one or two options."""
    if kind == 'single':
        return bool(read['asked']) and read['options'] == 0
    return min(read['options'], 2), tuple(read['asked'])


def judge(item: dict, rec: dict) -> None:
    """Record what the waiting reply showed and asked, by fixed rules, in the control's own shape."""
    turn, facts = rec['turns'][-1], item.get('facts') or {}
    turn['read'] = read = rules.read(turn['reply']['text'], facts)
    if item['kind'] == 'single':
        c611.judge(item, rec, ask_again=decision('single', read))
        return
    options = read['options'] or next((t['judgment']['options'] for t in reversed(rec['turns'][:-1])
                                       if t.get('judgment') and t['judgment']['options']), 0)
    line = c611.choose(item['turns'][len(rec['turns'])], options)
    c611.judge(item, rec, options=read['options'], asked=read['asked'], stated=rules.stated(facts, line, read['asked']))


# ---- runner -------------------------------------------------------------------------------------------------------

class Runner:
    def __init__(self, store: Store, items: dict, senders: dict, folders: Folders, waiter: Waiter,
                 *, arms=None, clock=time.time, emit=print):
        self.store, self.items, self.senders = store, items, senders
        self.folders, self.waiter, self.arms = folders, waiter, arms or apps.ALL
        self.clock, self.emit, self.silent = clock, emit, Counter()

    def job(self, key) -> str:
        arm, item = self.arms[key[0]], self.items[key[1]]
        rec = self.store.load(key, item, arm)
        while not c611.finished(rec):
            if self.waiter.stopped.is_set():
                return 'stopped'
            turns = rec['turns']
            if turns and turns[-1]['status'] is None:
                self.turn(rec, arm)
            elif c611.waiting(rec):
                judge(item, rec)
            else:
                turns.append(c611.new_turn(c611.next_line(item, rec)))
                self.store.put(rec)
                self.turn(rec, arm)
            if c611.finished(rec):
                rec.update(done=True, finished=c611.now())
            self.store.put(rec)
        if not rec['done']:
            rec.update(done=True, finished=c611.now())
            self.store.put(rec)
        finished = getattr(self.senders.get(arm.app), 'finished', None)
        if finished:                              # a browser conversation is closed in the thread that opened it
            finished(rec['session'])
        self.emit(f'{"/".join(map(str, key))} ' + ' '.join(t['status'] for t in rec['turns']))
        return 'done'

    def note(self, rec, text: str) -> None:
        rec['departures'].append(text)

    def turn(self, rec: dict, arm: apps.Arm) -> None:
        """Send the open turn until it is answered or has failed by the protocol's rule."""
        turn, n = rec['turns'][-1], len(rec['turns'])
        for a in turn['attempts']:
            if a['status'] == 'sending':         # the process or the laptop stopped: not the product's failure
                a['status'] = 'interrupted'
                self.note(rec, f'turn {n}: the run was interrupted while a message was out; it was sent again')
        while True:
            counted = [a for a in turn['attempts'] if a['status'] in COUNTED]
            spent = sum(a['seconds'] for a in counted)
            left = apps.TURN_SECONDS - spent
            if counted and (len(counted) >= SEND_TRIES or counted[-1]['status'] == 'timeout'
                            or left < apps.MIN_SECONDS):
                turn['status'] = 'no_answer'
                return
            session = rec['session']
            if n > 1 and session is None and not turn['attempts']:
                self.note(rec, f'turn {n}: no earlier message was answered, so this one opens a new conversation')
            elif turn['attempts'] and session:
                # As when a buyer sends again in a chat: the app may keep the unanswered message.
                self.note(rec, f'turn {n}: sent again in the same conversation after {turn["attempts"][-1]["status"]}')
            a = dict(sent=apps.utc_now(), received=None, status='sending', session=session, seconds=0)
            turn['attempts'].append(a)
            self.store.put(rec)
            start = self.clock()
            reply = self.senders[arm.app].send(arm, turn['say'], session, self.folders.empty(rec['folder']), left)
            a.update(reply.record(), seconds=round(self.clock() - start, 3))
            self.store.raw(f'{rec["arm"]}-{rec["item"]}-{rec["run"]}-t{n}-a{len(turn["attempts"])}', reply)
            if reply.status == 'ok':
                rec['session'] = reply.session
                turn.update(status='ok', reply=dict(text=reply.text, searches=reply.searches))
                if not reply.session:
                    self.note(rec, f'turn {n}: the app gave no conversation id')
                self.no_search(arm, reply)
            self.store.put(rec)
            if reply.overage:
                raise Stop('paid usage credits are in use; nothing more is sent')
            if reply.status == 'ok':
                return
            if reply.status == 'setup':
                self.note(rec, f'turn {n}: a send stopped the run (setup); it was sent again')
                self.store.put(rec)
                raise Stop(f'{"/".join((rec["arm"], rec["item"]))}: {reply.detail}')
            if reply.status == 'limit':
                self.waiter.wait(reply, arm.name)

    def no_search(self, arm, reply) -> None:
        """Answering without a search is the product's choice and is only recorded. Five in a row at the start of an
        arm looks like search being off, so the run stops for a person to look. LebTech's advisor has no web search."""
        if arm.app not in ('codex', 'claude'):
            return
        n = self.silent.get(arm.name, 0)
        if reply.searches:
            self.silent[arm.name] = -1
        elif n >= 0:
            self.silent[arm.name] = n + 1
            if n + 1 == 5:
                raise Stop(f'{arm.name}: five first answers without a web search; check that search is on')

    def run(self, groups, at_once: int = 1) -> int:
        """Groups in order; the arms of one item start together."""
        def group(keys):
            with ThreadPoolExecutor(len(keys)) as pool:
                futures = [pool.submit(self.guarded, k) for k in keys]
            return [f.result() for f in futures]
        with ThreadPoolExecutor(at_once) as pool:
            results = [x for r in pool.map(group, groups) for x in r]
        errors = [r for r in results if isinstance(r, BaseException)]
        if errors:
            raise errors[0]
        return sum(r == 'done' for r in results)

    def guarded(self, key):
        if self.waiter.stopped.is_set():
            return 'stopped'
        try:
            return self.job(key)
        except BaseException as exc:         # one fault stops every thread; nothing more is sent
            self.waiter.stopped.set()
            return exc


def command(arm: apps.Arm) -> list[str]:
    """The exact command of an arm, with the app's path and the conversation's id left out."""
    if arm.app == 'lebtech':
        return ['headless Chromium', 'https://lebtechlb.com/', 'Volt advisor', 'type the line', 'Send']
    app = {'codex': apps.Codex, 'claude': apps.Claude}[arm.app](arm.app, Path('home'))
    return app.argv(arm, None) if arm.app == 'codex' else app.argv(arm, None, '<new id>')


def frozen(store: Store, settings: dict) -> None:
    """One folder, one setup: a later start with another model, effort, app version or file is refused."""
    path = store.out / 'settings.json'
    if path.exists():
        old = json.loads(path.read_text('utf-8'))
        changed = sorted(k for k in settings if old.get(k) != settings[k])
        if changed:
            raise Stop('this folder was started with another setup: ' + ', '.join(changed))
    else:
        write_json(path, dict(settings, started=c611.now()))


# ---- outputs ------------------------------------------------------------------------------------------------------

def transcript(rec: dict) -> dict:
    """A finished item in the graders' format (eval/grade_links.py). Links are those the reply's text shows; pages an
    app opened without showing them stay in ``events``."""
    turns, departures = [], list(rec['departures'])
    for n, t in enumerate(rec['turns'], 1):
        if t['status'] is None:                 # still open (--partial)
            break
        ok = t['status'] == 'ok'
        counted = [a for a in t['attempts'] if a['status'] in COUNTED]
        last, text = counted[-1], t['reply']['text'] if ok else ''
        turns.append(dict(buyer=t['say'], reply=text, links=[], status=t['status'], sent_at=last['sent'],
                          replied_at=last['received'], searches=last['searches'], events=last['events'],
                          notes=last['notes'], version=last['version'],
                          sends=[{k: a.get(k) for k in ('sent', 'received', 'status', 'model', 'effort', 'detail', 'resets_at')}
                                 for a in t['attempts']]))
        if ok and not last['searches'] and rec['app'] in ('codex', 'claude'):
            turns[-1]['notes'] = turns[-1]['notes'] + ['no web search seen']
        departures += [f'turn {n}: a plan limit paused the run' for a in t['attempts'] if a['status'] == 'limit']
    return dict(format=1, arm=rec['arm'], item=rec['item'], run=rec['run'], language=rec['language'],
                model=rec['model'], effort=rec['effort'], turns=turns, departures=departures,
                interface='website chat' if rec['app'] == 'lebtech' else 'command-line app', app=rec['app'], started=rec['started'], finished=rec['finished'])


def blind(transcripts: list[dict], salt: str) -> tuple[list[dict], dict]:
    """The conversation and its links only, under a random id and in a random-looking order; and the key."""
    rows, key = [], {}
    for t in transcripts:
        i = hashlib.sha256(f'{salt}{gl.name_of(t)}'.encode()).hexdigest()[:12]
        key[i] = gl.name_of(t)
        turns = []
        for turn in t['turns']:
            reply = gl.URL.sub(lambda m: (gl.clean(gl._trim(m.group(0))) or m.group(0)) + m.group(0)[len(gl._trim(m.group(0))):],
                               turn['reply'])
            turns.append(dict(buyer=turn['buyer'], reply=reply, links=gl.links_of(turn), status=turn['status']))
        rows.append(dict(id=i, language=t['language'], turns=turns))
    return sorted(rows, key=lambda r: r['id']), key


def status(store: Store) -> list[str]:
    recs, out = store.all(), []
    for arm in dict.fromkeys(r['arm'] for r in recs):
        mine = [r for r in recs if r['arm'] == arm]
        turns = [t for r in mine for t in r['turns']]
        secs = sorted(a['seconds'] for t in turns for a in t['attempts'] if a['status'] == 'ok')
        out.append(f'{arm}: {sum(r["done"] for r in mine)} done, {sum(not r["done"] for r in mine)} open, '
                   f'{sum(t["status"] == "no_answer" for t in turns)} unanswered turns, '
                   f'{sum(a["status"] == "limit" for t in turns for a in t["attempts"])} limit pauses, '
                   f'median {secs[len(secs) // 2] if secs else "-"} s a reply')
    return out


def rule_errors(cases: list[dict]) -> dict:
    """The fixed rules against labelled made-up replies: errors that would change the buyer's line."""
    wrong = [c['id'] for c in cases if decision(c['kind'], rules.read(c['reply'], c['facts'])) != decision(c['kind'], c)]
    return dict(n=len(cases), wrong=len(wrong), wrong_ids=wrong, wilson=wilson(len(wrong), len(cases)))


# ---- command line -------------------------------------------------------------------------------------------------

DRY = dict(id='S00', kind='card', language='en', turns=(
    'I want a wireless mouse for a laptop in Lebanon, up to $30. What should I buy?', 'Which of those is the cheapest?'))


def dry_report(app, arm, folders: Folders, store: Store) -> int:
    """Two made-up messages in one conversation. Prints what the app reports, never the reply."""
    cwd, session, ok = folders.empty('d' + secrets.token_hex(6)), None, True
    print('version', app.version(cwd))
    for n, text in enumerate(DRY['turns'], 1):
        r = app.send(arm, text, session, cwd, apps.TURN_SECONDS)
        store.raw(f'dry-{arm.name}-{cwd.name}-t{n}', r)
        print(f'turn {n}: {r.status} {r.detail[:200]} | model {r.model} effort {r.effort} | searches {r.searches} | '
              f'links {len(gl.links_of(dict(reply=r.text)))} | characters {len(r.text)} | notes {r.notes} | '
              f'credits {r.overage} | {r.sent} to {r.received}')
        session, ok = r.session, ok and r.status == 'ok' and bool(r.session) and not r.overage
        if not ok:
            break
    print(f'raw output: {store.out / "raw"}')
    return 0 if ok else 1


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    cmds = {c: sub.add_parser(c) for c in ('plan', 'dry', 'rules-check', 'run', 'status', 'export', 'blind', 'wrong')}
    for c in ('dry', 'run'):
        for f in ('work', 'codex-home', 'claude-home'):
            cmds[c].add_argument(f'--{f}', type=Path)
        cmds[c].add_argument('--codex')
        cmds[c].add_argument('--claude')
        cmds[c].add_argument('--live', action='store_true')
        cmds[c].add_argument('--max-wait-hours', type=float, default=6)
    for c in ('dry', 'run', 'status', 'export', 'blind', 'wrong'):
        cmds[c].add_argument('--out', type=Path, required=c != 'dry',
                             default=ROOT / f'var/cli-613-{c}')
    for c in ('run',):
        cmds[c].add_argument('--requests', type=Path, required=True)
        cmds[c].add_argument('--sha256', help="another sealed set's SHA-256 (not #610): run 1 of each item")
    for c in ('dry', 'run'):
        cmds[c].add_argument('--lebtech-home', type=Path)
    cmds['dry'].add_argument('--arm', choices=sorted(apps.ALL), required=True)
    for c in ('plan', 'run'):
        cmds[c].add_argument('--arms', nargs='+', choices=sorted(apps.ALL), default=list(apps.ARMS))
        cmds[c].add_argument('--no-conversation', action='store_true')
        cmds[c].add_argument('--run-no', nargs='+', type=int, choices=(1, 2, 3))
        cmds[c].add_argument('--ids', nargs='+')
    for f in ('arm', 'id', 'text'):
        cmds['wrong'].add_argument(f'--{f}', required=True)
    for f in ('run-no', 'turn'):
        cmds['wrong'].add_argument(f'--{f}', type=int, required=True)
    cmds['run'].add_argument('--at-once', type=int, default=1, choices=(1, 2, 3), help='items at the same time')
    for c in ('export', 'blind'):
        cmds[c].add_argument('--to', type=Path, required=True)
    cmds['export'].add_argument('--partial', action='store_true',
                                help='answered messages of open items too, so their links are read in time')
    cmds['blind'].add_argument('--key', type=Path, required=True)
    return ap


def build(args, need, store):
    """(senders, folders, waiter). Only builds objects: nothing is sent."""
    if args.work is None:
        raise Stop('--work is needed')
    folders = Folders(args.work)
    waiter = Waiter(store.out / 'pauses.jsonl', max_wait=timedelta(hours=args.max_wait_hours))
    senders = {}
    for name, cls in (('codex', apps.Codex), ('claude', apps.Claude)):
        if name in need:
            exe, home = getattr(args, name), getattr(args, f'{name}_home')
            if not exe or not home:
                raise Stop(f'--{name} and --{name}-home are needed')
            senders[name] = cls(apps.executable(exe), check_home(home))
    if 'lebtech' in need:
        from eval.lebtech_chat import LebTechChat
        if not args.lebtech_home:
            raise Stop('--lebtech-home is needed')
        senders['lebtech'] = LebTechChat(check_home(args.lebtech_home))
    return senders, folders, waiter


def main(argv=None, *, builder=build) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ['control']:          # the #611 harness with the buyer rules; its own --live and stop limit hold
        return c611.main(argv[1:], reader=judge)
    args = parser().parse_args(argv)
    try:
        if args.cmd == 'plan':
            groups = jobs(args.arms, conversation=not args.no_conversation, run_no=args.run_no, ids=args.ids)
            keys = [k for g in groups for k in g]
            for arm in args.arms:
                mine = [k for k in keys if k[0] == arm]
                print(f'{arm}: {len(mine)} items, {"{} to {}".format(*messages(mine))} messages')
            print(f'all: {len(keys)} items, {"{} to {}".format(*messages(keys))} messages')
            return 0
        if args.cmd == 'rules-check':
            print(json.dumps(rule_errors(json.loads(CASES.read_text('utf-8'))), indent=1))
            return 0
        store = Store(args.out)
        if args.cmd == 'wrong':
            with c611.Lock(SimpleNamespace(out=store.out)):
                rec = json.loads(store.path((args.arm, args.id, args.run_no)).read_text('utf-8'))
                rec['departures'].append(f'turn {args.turn}: the buyer rules chose wrongly: {args.text}')
                store.put(rec)
            return 0
        if args.cmd == 'status':
            print('\n'.join(status(store)))
            return 0
        if args.cmd in ('export', 'blind'):
            return outputs(args, store)
        if args.cmd == 'dry' and not args.live:
            print(json.dumps(command(apps.ALL[args.arm]), indent=1))
        if not args.live:
            raise Stop("nothing sent: a live run needs --live and Hasan's yes in the session")
        if args.cmd == 'dry':
            arm = apps.ALL[args.arm]
            senders, folders, _ = builder(args, {arm.app}, store)
            return dry_report(senders[arm.app], arm, folders, store)
        with c611.Lock(SimpleNamespace(out=store.out)):
            return live(args, store, builder)
    except (Stop, ValueError, OSError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


def live(args, store: Store, builder) -> int:
    if getattr(args, 'sha256', None):
        return live_set(args, store, builder)
    sha = json.loads(MANIFEST.read_text('utf-8'))['sha256']
    items = c611.load(args.requests, sha)
    groups = jobs(args.arms, conversation=not args.no_conversation, run_no=args.run_no, ids=args.ids)
    need = {apps.ARMS[a].app for a in args.arms}
    senders, folders, waiter = builder(args, need, store)
    check = folders.empty('v' + secrets.token_hex(6))
    versions = {k: s.version(check) for k, s in sorted(senders.items()) if hasattr(s, 'version')}
    frozen(store, dict(requests=sha, arms={a.name: [a.model, a.effort] for a in apps.ARMS.values()},
                       rules=hashlib.sha256(Path(rules.__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                       commands={a: command(apps.ARMS[a]) for a in sorted(apps.ARMS)},
                       turn_seconds=apps.TURN_SECONDS))
    write_json(store.out / f'versions-{c611.now()[:19].replace(":", "")}.json', versions)
    n = Runner(store, items, senders, folders, waiter).run(groups, args.at_once)
    print(f'{n} of {sum(map(len, groups))} items done')
    return 0


def live_set(args, store: Store, builder) -> int:
    """Another sealed set, checked against the SHA-256 given: run 1 of each item, all chosen arms together."""
    if args.no_conversation or args.run_no:
        raise Stop('another sealed set runs each item once, with its cards')
    items = c611.load(args.requests, args.sha256)
    if args.ids and any(i not in items for i in args.ids):
        raise Stop('no such item')
    arms = {a: apps.ALL[a] for a in args.arms}
    groups = set_jobs(arms, items, args.ids)
    senders, folders, waiter = builder(args, {a.app for a in arms.values()}, store)
    check = folders.empty('v' + secrets.token_hex(6))
    versions = {k: s.version(check) for k, s in sorted(senders.items()) if hasattr(s, 'version')}
    frozen(store, dict(requests=args.sha256.lower(), arms={a.name: [a.model, a.effort] for a in arms.values()},
                       rules=hashlib.sha256(Path(rules.__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                       commands={a: command(arms[a]) for a in sorted(arms)}, turn_seconds=apps.TURN_SECONDS))
    write_json(store.out / f'versions-{c611.now()[:19].replace(":", "")}.json', versions)
    n = Runner(store, items, senders, folders, waiter, arms=arms).run(groups, args.at_once)
    print(f'{n} of {sum(map(len, groups))} items done')
    return 0


def outputs(args, store: Store) -> int:
    records = store.all()
    partial = args.cmd == 'export' and args.partial
    done = [transcript(r) for r in records if r['done'] or partial and any(t['status'] for t in r['turns'])]
    problems = [f'{gl.name_of(t)}: {p}' for t in done for p in gl.validate(t)]
    if problems:
        raise Stop('; '.join(problems))
    to = args.to.resolve()
    if to.is_relative_to(store.out) or (to.exists() and args.cmd == 'blind' and any(to.iterdir())):
        raise Stop('--to must be another folder, and empty for blind')
    Store(to)                                  # refuses a folder inside the repository
    if args.cmd == 'export':
        for t in done:
            write_json(to / t['arm'] / f'{t["item"]}-{t["run"]}.json', t)
    else:
        if args.key.exists() or args.key.resolve().is_relative_to(to):
            raise Stop('--key must be a new file outside --to')
        Store(args.key.parent)
        rows, key = blind(done, secrets.token_hex(16))
        for r in rows:
            write_json(to / f'{r["id"]}.json', r)
        write_json(args.key.resolve(), key)
    print(f'{len(done)} written, {len(records) - len(done)} unfinished left out')
    return 0


if __name__ == '__main__':
    sys.exit(main())
