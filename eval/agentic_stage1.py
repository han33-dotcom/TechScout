"""The agentic experiment's stage 1 (its protocol, Amendment 6): six arms on the sealed set, item by item.

    python -m eval.agentic_stage1 run    --items FILE --sha256 HEX --out DIR --catalog-run RUN --agentic-usd N \\
        --work DIR --codex EXE --codex-home DIR --claude EXE --claude-home DIR --lebtech-home DIR [--ids ..] --live
    python -m eval.agentic_stage1 dry    --items FILE --sha256 HEX --out DIR --work DIR --lebtech-home DIR [--ids ..]
    python -m eval.agentic_stage1 status --out DIR

``run`` takes the items in the file's order. For each item, the experiment (``experiments.agentic.run``, frozen code,
one folder per item so that its freeze holds) and the other five arms (``eval.cli_runs_613 --sha256``: Claude Fable
5.2, three Codex models and LebTech's advisor) start together. Every ``READ_EVERY_S`` while they run, and once they
end, the answered turns are exported and their links read: ``eval.grade_links read --gentle --product-data``, then
``--browser``, then ``--retry-slowed --product-data``. The experiment's metered spending stops at ``--agentic-usd``
over all items. Any arm's runner stopping (a setup fault, paid credits, robots or a bot check) stops the run after
that item, so a person can look.

``dry`` is the same with fake ChatGPT, Claude and experiment replies (nothing paid is sent) and the real, free LebTech
advisor and link reader; use it on made-up items only. ``status`` gives, per item, each arm's first message and last
reply in UTC and the item's span, flagged when the arms didn't all run within the same 60 minutes.

No person reads the sealed items or the replies before the runs end: the coordinator prints item IDs, codes and times.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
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

from eval import cli_arms_613 as apps  # noqa: E402
from eval import control_611 as c611  # noqa: E402

READ_EVERY_S = 600
START_GAP_S = 30      # between experiment starts: each refreshes the shared shop directory files as it starts
WINDOW = timedelta(minutes=60)
ARMS = ('agentic', *apps.STAGE1_ARMS)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class Steps:
    """The commands of one stage-1 run. ``call(name, module, argv)`` runs a module's command line; the real run uses a
    separate process for each, logged under ``<out>/logs``."""

    def __init__(self, args):
        self.args, self.out = args, Path(args.out).resolve()
        (self.out / 'logs').mkdir(parents=True, exist_ok=True)

    def call(self, name: str, module: str, argv: list[str]) -> int:
        with open(self.out / 'logs' / f'{name}.log', 'a', encoding='utf-8') as log:
            log.write(f'\n== {utc_now()} {module} {" ".join(argv)}\n')
            log.flush()
            env = dict(os.environ, PYTHONIOENCODING='utf-8')
            return subprocess.run([sys.executable, '-m', module, *argv], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                  env=env).returncode

    def items_argv(self) -> list[str]:
        return ['--sha256', self.args.sha256]

    def agentic(self, item: str, usd: Decimal) -> int:
        a = self.args
        return self.call(f'{item}-agentic', 'experiments.agentic.run',
                         ['run', '--items', str(a.items), *self.items_argv(), '--ids', item,
                          '--out', str(self.out / 'agentic' / item), '--stop-usd', str(usd),
                          '--catalog-run', a.catalog_run, '--live'])

    def others(self, item: str, worker: int = 0) -> int:
        a = self.args
        setup = ['--work', str(a.work), '--lebtech-home', str(lebtech_home(a, worker))]
        for app in ('codex', 'claude'):
            if getattr(a, app, None):
                setup += [f'--{app}', str(getattr(a, app)), f'--{app}-home', str(getattr(a, f'{app}_home'))]
        return self.call(f'{item}-others', 'eval.cli_runs_613',
                         ['run', '--requests', str(a.items), *self.items_argv(), '--out', str(cli_out(self.out, worker)),
                          '--arms', *apps.STAGE1_ARMS, '--ids', item, *setup, '--live'])

    def export(self) -> None:
        to = self.out / 'transcripts'
        for cli in sorted(self.out.glob('cli*')):         # one folder per worker running items at the same time
            if (cli / 'records').exists():
                self.call('export', 'eval.cli_runs_613', ['export', '--out', str(cli), '--to', str(to), '--partial'])
        for folder in sorted((self.out / 'agentic').glob('*')):
            if folder.is_dir():
                self.call('export', 'experiments.agentic.run', ['export', '--out', str(folder),
                                                                '--to', str(to / 'agentic')])

    def read(self) -> None:
        """Every answered turn's links, within the hour of its reply: first reads, the browser, slowed retries."""
        self.export()
        if not (self.out / 'transcripts').exists():
            return
        base = ['read', str(self.out / 'transcripts'), '--out', str(self.out / 'evidence'), '--live']
        self.call('links', 'eval.grade_links', [*base, '--gentle', '--product-data'])
        self.call('links', 'eval.grade_links', [*base, '--browser'])
        self.call('links', 'eval.grade_links', [*base, '--retry-slowed', '--product-data'])


def cli_out(out: Path, worker: int) -> Path:
    return out / ('cli' if worker == 0 else f'cli-{worker}')


def lebtech_home(args, worker: int) -> Path:
    home = Path(args.lebtech_home) / f'w{worker}' if worker else Path(args.lebtech_home)
    home.mkdir(parents=True, exist_ok=True)
    return home


def spent(out: Path) -> Decimal:
    """The experiment's metered spending so far, over its item folders (booked or held)."""
    from experiments.agentic.run import Store
    return sum((Store(f).spent() for f in sorted((out / 'agentic').glob('*')) if f.is_dir()), Decimal('0'))


def log(out: Path, **row) -> None:
    with open(out / 'schedule.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(dict(at=utc_now(), **row)) + '\n')


def run(args, steps: Steps, ids: list[str], *, every: float = READ_EVERY_S, clock=time.monotonic,
        emit=print, at_once: int = 1) -> int:
    if at_once > 1:
        return run_parallel(args, steps, ids, at_once, every=every, clock=clock, emit=emit)
    out = Path(args.out).resolve()
    for item in ids:
        left = Decimal(str(args.agentic_usd)) - spent(out)
        if left <= 0:
            emit(f'{item}: not started, the experiment has used its USD {args.agentic_usd}')
            log(out, item=item, event='not_started', reason='agentic budget used')
            return 1
        codes: dict = {}
        log(out, item=item, event='start', agentic_usd_left=str(left))
        emit(f'{utc_now()} {item}: six arms start')
        threads = [threading.Thread(target=lambda k=k, f=f: codes.__setitem__(k, f()), daemon=True)
                   for k, f in (('agentic', lambda: steps.agentic(item, left)), ('others', lambda: steps.others(item)))]
        for t in threads:
            t.start()
        last = clock()
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(timeout=5)
            if clock() - last >= every and any(t.is_alive() for t in threads):
                steps.read()
                last = clock()
        steps.read()
        log(out, item=item, event='end', codes=codes)
        emit(f'{utc_now()} {item}: done, codes {codes}')
        if any(codes.values()):
            emit(f'STOPPED after {item}: a runner stopped (see {out / "logs"})')
            return 1
    return 0


def run_parallel(args, steps: Steps, ids: list[str], at_once: int, *, every: float, clock, emit,
                 gap: float = START_GAP_S) -> int:
    """``at_once`` items at the same time, each with all six arms together; one reader for everyone's links. The
    experiment's limit is shared: each item gets what is left divided by the items that may run with it."""
    out = Path(args.out).resolve()
    queue, lock, failed = list(ids), threading.Lock(), []
    starts, last_start = threading.Lock(), [float('-inf')]

    def spaced(item, share):
        with starts:                   # two experiment processes must not refresh the directory at the same moment
            wait = last_start[0] + gap - clock()
            if wait > 0:
                time.sleep(wait)
            last_start[0] = clock()
        return steps.agentic(item, share)

    def worker(w: int) -> None:
        while not failed:
            with lock:
                if not queue:
                    return
                item = queue.pop(0)
                left = Decimal(str(args.agentic_usd)) - spent(out)
            if left <= 0:
                log(out, item=item, event='not_started', reason='agentic budget used')
                failed.append(item)
                return
            share = (left / at_once).quantize(Decimal('0.01'))
            codes: dict = {}
            log(out, item=item, event='start', worker=w, agentic_usd_left=str(left), agentic_usd_item=str(share))
            emit(f'{utc_now()} {item}: six arms start (worker {w})')
            pair = [threading.Thread(target=lambda k=k, f=f: codes.__setitem__(k, f()), daemon=True)
                    for k, f in (('agentic', lambda: spaced(item, share)), ('others', lambda: steps.others(item, w)))]
            for t in pair:
                t.start()
            for t in pair:
                t.join()
            log(out, item=item, event='end', worker=w, codes=codes)
            emit(f'{utc_now()} {item}: done, codes {codes}')
            if any(codes.values()):
                failed.append(item)
    workers = [threading.Thread(target=worker, args=(w,), daemon=True) for w in range(at_once)]
    for t in workers:
        t.start()
    last = clock()
    while any(t.is_alive() for t in workers):
        for t in workers:
            t.join(timeout=5)
        if clock() - last >= every and any(t.is_alive() for t in workers):
            steps.read()
            last = clock()
    steps.read()
    if failed:
        emit(f'STOPPED after {failed[0]}: a runner stopped or the budget was used (see {out / "logs"})')
        return 1
    return 0


def status(out: Path) -> list[str]:
    """Each item's arms: turns, first message and last reply (UTC), and whether all ran within the same 60 minutes."""
    rows: dict = {}
    for p in sorted((out / 'transcripts').rglob('*.json')):
        t = json.loads(p.read_text('utf-8'))
        rows.setdefault(t['item'], {})[t['arm']] = t
    lines = []
    for item, arms in sorted(rows.items()):
        times = [(min(x['sent_at'] for x in t['turns']), max(x['replied_at'] for x in t['turns'])) for t in arms.values()]
        span = (max(_utc(b) for _, b in times) - min(_utc(a) for a, _ in times)) if times else timedelta(0)
        missing = [a for a in ARMS if a not in arms]
        flag = '' if span <= WINDOW and not missing else '  <-- ' + ', '.join(
            ([f'span {span}'] if span > WINDOW else []) + ([f'missing {missing}'] if missing else []))
        lines.append(f'{item}: span {span}{flag}')
        for arm in ARMS:
            if arm in arms:
                t = arms[arm]
                lines.append(f'  {arm:17} {len(t["turns"])} turns, {sum(x["status"] == "ok" for x in t["turns"])} '
                             f'answered, {min(x["sent_at"] for x in t["turns"])} to {max(x["replied_at"] for x in t["turns"])}')
    return lines


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


# ---- the free dry run -----------------------------------------------------------------------------------------------

class DrySteps(Steps):
    """Fake ChatGPT, Claude and experiment replies in this process; the real LebTech advisor, exports and link reader."""

    def agentic(self, item: str, usd: Decimal) -> int:
        from experiments.agentic import run as runmod
        a = self.args
        return runmod.main(['run', '--items', str(a.items), *self.items_argv(), '--ids', item,
                            '--out', str(self.out / 'agentic' / item), '--stop-usd', str(usd),
                            '--catalog-run', 'dry', '--live'], deps_factory=fake_agentic)

    def others(self, item: str, worker: int = 0) -> int:
        from eval import cli_runs_613 as runs
        a = self.args
        return runs.main(['run', '--requests', str(a.items), *self.items_argv(), '--out', str(cli_out(self.out, worker)),
                          '--arms', *apps.STAGE1_ARMS, '--ids', item, '--work', str(a.work),
                          '--lebtech-home', str(lebtech_home(a, worker)), '--live'], builder=fake_builder)


def fake_agentic(rec, attempt):
    from types import SimpleNamespace
    from app.scout.evidence import Evidence
    from experiments.agentic import agent
    answer = dict(message='Fake experiment reply (dry run): nothing was looked up.', picks=[])

    def model(body, seconds):
        call = dict(id='c1', type='function', function=dict(name='final_answer', arguments=json.dumps(answer)))
        return dict(model=agent.MODEL, choices=[dict(message=dict(role='assistant', content=None,
                                                                  tool_calls=[call]))]), Decimal('0')
    return agent.Deps(model=model, web=lambda q, s: (dict(text='', sources=[]), Decimal('0')),
                      tools_factory=lambda: SimpleNamespace(evidence=Evidence()),
                      lebtech=SimpleNamespace(call=lambda t, a: dict(error='dry run')))


class FakeApp:
    def __init__(self, app: str):
        self.app = app

    def version(self, cwd) -> str:
        return f'fake {self.app} (dry run)'

    def send(self, arm, text, session, cwd, seconds):
        import uuid
        r = apps.Reply('ok', session=session or str(uuid.uuid4()), sent=apps.utc_now(), model=arm.model,
                       effort=arm.effort, searches=1)
        r.text = f'Fake {arm.name} reply (dry run): nothing was looked up.'
        r.received = apps.utc_now()
        return r


def fake_builder(args, need, store):
    from eval import cli_runs_613 as runs
    from eval.lebtech_chat import LebTechChat
    senders = {n: FakeApp(n) for n in need if n in ('codex', 'claude')}
    if 'lebtech' in need:
        senders['lebtech'] = LebTechChat(runs.check_home(args.lebtech_home))
    return senders, runs.Folders(args.work), runs.Waiter(store.out / 'pauses.jsonl', max_wait=timedelta(hours=1))


# ---- command line -----------------------------------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    cmds = {c: sub.add_parser(c) for c in ('run', 'dry', 'status')}
    for c in ('run', 'dry'):
        cmds[c].add_argument('--items', type=Path, required=True)
        cmds[c].add_argument('--sha256', required=True)
        cmds[c].add_argument('--ids', nargs='+')
        cmds[c].add_argument('--work', type=Path, required=True)
        cmds[c].add_argument('--lebtech-home', type=Path, required=True)
        cmds[c].add_argument('--read-every', type=float, default=READ_EVERY_S, help='seconds between link reads')
        cmds[c].add_argument('--at-once', type=int, default=1, choices=(1, 2, 3), help='items at the same time')
    for c in ('run', 'dry', 'status'):
        cmds[c].add_argument('--out', type=Path, required=True)
    r = cmds['run']
    r.add_argument('--catalog-run', required=True)
    r.add_argument('--agentic-usd', type=Decimal, required=True, help="the experiment's metered limit over all items")
    for app in ('codex', 'claude'):
        r.add_argument(f'--{app}', required=True)
        r.add_argument(f'--{app}-home', type=Path, required=True)
    r.add_argument('--live', action='store_true', help="required: this spends money and plan usage")
    cmds['dry'].add_argument('--agentic-usd', type=Decimal, default=Decimal('1'))
    return ap


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        out = Path(args.out).resolve()
        if out.is_relative_to(ROOT):
            raise c611.Stop('--out must be outside the repository')
        if args.cmd == 'status':
            print('\n'.join(status(out)))
            return 0
        if args.cmd == 'run' and not args.live:
            raise c611.Stop("nothing sent: stage 1 needs --live and Hasan's yes in the session")
        items = c611.load(args.items, args.sha256)
        ids = args.ids or list(items)
        if any(i not in items for i in ids):
            raise c611.Stop('no such item')
        out.mkdir(parents=True, exist_ok=True)
        steps = (Steps if args.cmd == 'run' else DrySteps)(args)
        code = run(args, steps, ids, every=args.read_every, at_once=args.at_once)
        print('\n'.join(status(out)))
        return code
    except (c611.Stop, ValueError, OSError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
