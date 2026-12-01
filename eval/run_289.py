"""Run the issue #289 evaluation: designs A and C on Sol 6.2 over eval-20 and holdout-20 (80 runs), interleaved.

    python eval/run_289.py plan                       # print the locked run order (ids only)
    python eval/run_289.py fetch                      # the run's checks, then the pinned snapshot; no runs
    python eval/run_289.py run                        # the 80 runs, after eval/lock_289.py --commit-lock
    python eval/run_289.py records                    # copy the records, compressed, into the lock folder
    python eval/run_289.py run --smoke --requests acceptance/scout/requests/development.json --ids D08

``run`` refuses to start unless ``acceptance/scout/eval-289/run-lock.json`` is committed, the checkout is the
locked commit (only the lock folder may differ), the request, expectations and shop directory hashes still match,
and the catalogue store's eval-lock is active for #289 on the locked catalogue run. Before the first run it fetches
the pinned catalogue snapshot into ``var/scout-catalog/`` (the previous folder is moved aside) and checks every
shop file against the lock. Each request then runs A and C back to back in the locked order, one call of
``eval/run_scout.py`` each; full reports land in ``var/scout-eval/289/<model>/<design>/<id>.json`` and one row per
run is appended to ``var/scout-eval/289/rows.jsonl``. A run whose report already exists is not run again, so the
same command resumes after a failure. When all 80 reports exist the runner calls
``catalog_store eval-lock end --issue 289``; otherwise it lists what is missing and leaves the lock active.

``--smoke`` skips the lock, eval-lock and fetch steps, runs only development requests and writes to
``var/scout-eval/289-smoke/``.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import lock_289 as lk  # noqa: E402
from app.scout.catalog import MAX_AGE_ENV  # noqa: E402

OUT = 'var/scout-eval/289'
SMOKE_OUT = 'var/scout-eval/289-smoke'
RECORDS = f'{lk.LOCK_DIR}/runs'
ALL_MODELS = ('sol62', 'sonnet55')
ALL_DESIGNS = ('A', 'B', 'C')
# Each run is a new process, so a shop's "slow down" is not remembered across runs: pause longer.
GAP_S = 10.0
STOP_CREDITS = 2   # eval/run_scout.py exit code when the provider reports insufficient credits
# The sk- pattern needs a leading boundary: product URL slugs such as ".../hard-disk-<model>" contain "sk-"
# after a letter and are not keys (17 such false positives in the #289 records).
SECRET_PATTERNS = (re.compile(r'(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}'), re.compile(r'postgres(?:ql)?(?:\+\w+)?://', re.I),
                   re.compile(r'Bearer\s+[A-Za-z0-9._-]{20,}'))


class RunError(Exception):
    pass


def emit(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


# ---- plan ---------------------------------------------------------------------------------------------
def plan(order: list[dict], models) -> list[dict]:
    """One step per request and model: the designs to run back to back, in the locked order. The model order
    alternates from one request to the next when there are several."""
    steps = []
    for i, item in enumerate(order):
        chosen = tuple(models) if i % 2 == 0 else tuple(models)[::-1]
        for model in chosen:
            steps.append(dict(item, model=model))
    return steps


def report_path(out: Path, model: str, design: str, rid: str) -> Path:
    return out / model / design / f'{rid}.json'


def missing(out: Path, steps: list[dict]) -> list[tuple[str, str, str]]:
    return [(s['model'], d, s['id']) for s in steps for d in s['designs']
            if not report_path(out, s['model'], d, s['id']).exists()]


# ---- checks before the first run ------------------------------------------------------------------------
def load_lock(root: Path = lk.ROOT) -> dict:
    path = root / lk.LOCK_PATH
    if not path.exists():
        raise RunError(f'{lk.LOCK_PATH} does not exist: run eval/lock_289.py --commit-lock and commit it first')
    return json.loads(path.read_text(encoding='utf-8'))


def lock_problems(lock: dict, *, models, designs, root: Path = lk.ROOT, git=lk.run_git) -> list[str]:
    problems = lk.commit_problems(lock, git)
    if lock.get('issue') != lk.ISSUE:
        problems.append(f'the lock is for issue {lock.get("issue")}, not {lk.ISSUE}')
    hashes = lk.input_hashes(root)
    for section in ('inputs', 'expectations'):
        for path, want in (lock.get(section) or {}).items():
            if hashes.get(path, {}).get('sha256') != want.get('sha256'):
                problems.append(f'{path} changed since the lock')
    directory = lock.get('shop_directory') or {}
    if lk.locked_directory_sha(lock, root) != directory.get('sha256'):
        problems.append(f"{directory.get('path') or lk.REGISTRY} changed since the lock")
    if sorted(models) != sorted(lock.get('models') or {}):
        problems.append(f'models {list(models)} are not the locked models {sorted(lock.get("models") or {})}')
    if sorted(designs) != sorted(lock.get('designs') or {}):
        problems.append(f'designs {list(designs)} are not the locked designs {sorted(lock.get("designs") or {})}')
    for name, want in (lock.get('models') or {}).items():
        try:
            got = lk.model_section(name, root)
        except (OSError, KeyError, ValueError, lk.LockError) as exc:
            problems.append(f'model {name}: {exc}')
            continue
        if any(got.get(k) != want.get(k) for k in ('model', 'serving_provider', 'effort', 'rates')):
            problems.append(f'model {name}: route, effort or rates changed since the lock')
    return problems


def eval_lock_problems(lock: dict, cli=lk.catalog_cli) -> list[str]:
    active, info = lk.eval_lock_status(cli)
    if active is None:
        return [f'cannot read the eval-lock status: {info.get("error", "")}']
    if not active:
        return ['no evaluation lock is active: run eval/lock_289.py --commit-lock first']
    problems = []
    if info.get('issue') != lk.ISSUE:
        problems.append(f'the active evaluation lock is for issue {info.get("issue")}, not {lk.ISSUE}')
    if info.get('catalog_run') != lock['catalogue']['run_id']:
        problems.append(f'the active evaluation lock pins catalogue run {info.get("catalog_run")}, '
                        f'not {lock["catalogue"]["run_id"]}')
    return problems


def snapshot_problems(lock: dict, folder: Path) -> list[str]:
    """Every locked shop file is in the folder with the locked SHA-256, and no other shop file is."""
    from app.scout.catalog_store import read_shop_file, shop_files
    want = lock['catalogue']['shops']
    have = {}
    for path in shop_files(folder):
        try:
            have[path.stem] = read_shop_file(path).sha256
        except (OSError, ValueError) as exc:
            have[path.stem] = f'unreadable ({type(exc).__name__})'
    problems = [f'{shop}: missing from {folder.name}' for shop in want if shop not in have]
    problems += [f'{shop}: SHA-256 differs from the lock' for shop in want if shop in have and have[shop] != want[shop]['sha256']]
    problems += [f'{shop}: not in the locked catalogue' for shop in have if shop not in want]
    return problems


def fetch_snapshot(lock: dict, folder: Path, cli=lk.catalog_cli, now=None) -> dict:
    """Put the pinned catalogue run in ``folder``, unless it is already there (a resumed run)."""
    if folder.exists() and not snapshot_problems(lock, folder):
        return dict(fetched=False, reason='the pinned snapshot is already in place')
    moved = None
    if folder.exists():
        stamp = (now or datetime.now(timezone.utc)).strftime('%Y%m%dT%H%M%SZ')
        moved = folder.with_name(f'{folder.name}.before-{lk.ISSUE}-{stamp}')
        folder.rename(moved)
    run_id = lock['catalogue']['run_id']
    done = cli('fetch', str(folder), '--run', run_id)
    if done.returncode != 0:
        raise RunError(f'catalog_store fetch --run {run_id} failed: {(done.stderr or "").strip()[-300:]}')
    problems = snapshot_problems(lock, folder)
    if problems:
        raise RunError('the fetched catalogue does not match the lock: ' + '; '.join(problems[:8]))
    return dict(fetched=True, run_id=run_id, shops=len(lock['catalogue']['shops']),
                moved_aside=str(moved) if moved else None)


# ---- running -------------------------------------------------------------------------------------------
def run_step(step: dict, designs: list[str], requests: Path, out: Path, *, gap: float = GAP_S,
             spawn=subprocess.run, root: Path = lk.ROOT, pinned: dict | None = None) -> tuple[int, list[dict]]:
    """Run one request on the given designs back to back with one model (one eval/run_scout.py process)."""
    model = step['model']
    # run_scout.py writes <out>/<arm>/<id>.json for several arms, but <out>/<id>.json for one.
    target = out / model if len(designs) > 1 else out / model / designs[0]
    env = dict(os.environ, TECHSCOUT_INFERENCE_CONFIG=str(root / 'var' / f'inference-{model}.json'),
               PYTHONIOENCODING='utf-8')
    cmd = [sys.executable, str(root / 'eval' / 'run_scout.py'), str(requests), '--out', str(target),
           '--ids', step['id'], '--arm', *designs, '--gap', str(gap)]
    if pinned:
        # Every process checks that the folder still holds the locked catalogue run (it refuses to run on
        # another one), and searches with the window's age limit so no shop changes search mode mid-way.
        cmd += ['--catalog-run', pinned['run_id']]
        env[MAX_AGE_ENV] = str(pinned['search_max_age_hours'])
    done = spawn(cmd, cwd=root, env=env, capture_output=True, text=True, encoding='utf-8')
    if done.stderr:
        logs = out / 'logs'
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / f"{step['n']:02d}-{step['id']}-{model}.stderr.txt").open('a', encoding='utf-8') as f:
            f.write(done.stderr)
    rows = []
    for line in (done.stdout or '').splitlines():
        if line.startswith('{"arm"'):
            rows.append(dict(json.loads(line), model=model, set=step['set'], request_order=step['n'],
                             design_order=step['designs']))
    return done.returncode, rows


def execute(steps: list[dict], requests_for: dict, out: Path, *, gap: float = GAP_S, spawn=subprocess.run,
            sleep=time.sleep, pinned: dict | None = None) -> int:
    """Run every step's missing designs; returns 0, or STOP_CREDITS when the provider is out of credits."""
    out.mkdir(parents=True, exist_ok=True)
    rows_file = out / 'rows.jsonl'
    for step in steps:
        todo = [d for d in step['designs'] if not report_path(out, step['model'], d, step['id']).exists()]
        if not todo:
            continue
        code, rows = run_step(step, todo, requests_for[step['set']], out, gap=gap, spawn=spawn, pinned=pinned)
        with rows_file.open('a', encoding='utf-8') as f:
            for row in rows:
                row['at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                emit(row)
        if code == STOP_CREDITS:
            emit(dict(stopped='the model provider reports insufficient credits; no more runs', id=step['id']))
            return STOP_CREDITS
        if code != 0:
            emit(dict(model=step['model'], id=step['id'], designs=todo, returncode=code))
        sleep(gap)
    return 0


def summary(out: Path, steps: list[dict]) -> list[dict]:
    rows = []
    for s in steps:
        for d in s['designs']:
            path = report_path(out, s['model'], d, s['id'])
            if path.exists():
                rec = json.loads(path.read_text(encoding='utf-8'))
                rows.append(dict(n=s['n'], set=s['set'], id=s['id'], model=s['model'], arm=d,
                                 status=rec.get('status'), seconds=rec.get('seconds'),
                                 usd=(rec.get('spend') or {}).get('settled_usd')))
    return rows


def checked_lock(models, designs, *, git=lk.run_git, cli=lk.catalog_cli, root: Path = lk.ROOT) -> dict:
    lock = load_lock(root)
    problems = lock_problems(lock, models=models, designs=designs, root=root, git=git)
    problems += eval_lock_problems(lock, cli)
    if problems:
        raise RunError('refusing to start: ' + '; '.join(problems))
    return lock


def cmd_fetch(args, *, git=lk.run_git, cli=lk.catalog_cli, root: Path = lk.ROOT) -> int:
    """The same checks as ``run``, then the pinned snapshot into the catalogue folder; no run."""
    lock = checked_lock(tuple(args.models), tuple(args.designs), git=git, cli=cli, root=root)
    emit(dict(catalogue=fetch_snapshot(lock, root / lk.CATALOG_DIR, cli)))
    return 0


def cmd_run(args, *, git=lk.run_git, cli=lk.catalog_cli, spawn=subprocess.run, sleep=time.sleep,
            root: Path = lk.ROOT) -> int:
    models, designs = tuple(args.models), tuple(args.designs)
    if args.smoke:
        requests = Path(args.requests or 'acceptance/scout/requests/development.json')
        scored = {Path(p).name for _, req, exp in lk.SETS for p in (req, exp)} | {Path(lk.MANIFEST).name}
        if requests.name in scored:
            raise RunError('--smoke runs development requests only, never eval-20 or holdout requests')
        ids = lk.request_ids(root / requests if not requests.is_absolute() else requests)
        if args.ids:
            ids = [i for i in ids if i in args.ids]
        if not ids:
            raise RunError('no request selected')
        order = lk.run_order([('smoke', ids)], designs)
        requests_for = {'smoke': requests}
        out = root / (args.out or SMOKE_OUT)
        if out.resolve() == (root / OUT).resolve():
            raise RunError(f'--smoke never writes to {OUT}')
    else:
        if args.requests or args.ids:
            raise RunError('--requests and --ids are for --smoke only: the scored run uses the locked sets')
        lock = checked_lock(models, designs, git=git, cli=cli, root=root)
        order = lock['order']
        if order != lk.locked_order(root, designs=tuple(lock['designs'])):
            raise RunError('the request files no longer give the locked order')
        requests_for = {name: Path(req) for name, req, _ in lk.SETS}
        out = root / (args.out or OUT)
        emit(dict(catalogue=fetch_snapshot(lock, root / lk.CATALOG_DIR, cli)))
        pinned = dict(run_id=lock['catalogue']['run_id'],
                      search_max_age_hours=lock['catalogue'].get('search_max_age_hours',
                                                                 lk.default_max_age_hours() + lk.WINDOW_HOURS))
        since = (datetime.now(timezone.utc) - datetime.fromisoformat(lock['locked_at'])).total_seconds() / 3600
        if since > lk.WINDOW_HOURS:
            emit(dict(warning=f'{since:.1f} h since the lock, past its {lk.WINDOW_HOURS} h window: shops may now '
                              'count as stale and be searched live; record this with the results'))
    steps = plan(order, models)
    emit(dict(start=len(steps), runs=sum(len(s['designs']) for s in steps), out=str(out), smoke=args.smoke,
              already_done=sum(len(s['designs']) for s in steps) - len(missing(out, steps))))
    code = execute(steps, requests_for, out, gap=args.gap, spawn=spawn, sleep=sleep,
                   pinned=None if args.smoke else pinned)
    left = missing(out, steps)
    (out / 'summary.json').write_text(json.dumps(summary(out, steps), indent=1), encoding='utf-8')
    if left:
        emit(dict(incomplete=len(left), missing=[f'{m}/{d}/{i}' for m, d, i in left],
                  next='run the same command again to resume; the eval-lock stays active'))
        return code or 1
    if args.smoke:
        emit(dict(done=True, smoke=True))
        return 0
    done = cli('eval-lock', 'end', '--issue', str(lk.ISSUE))
    if done.returncode != 0:
        raise RunError(f'all runs finished, but eval-lock end failed: {(done.stderr or "").strip()[-300:]}')
    emit(dict(done=True, eval_lock='ended', runs=sum(len(s['designs']) for s in steps)))
    return 0


# ---- records -------------------------------------------------------------------------------------------
def secret_values(environ=os.environ, env_file: Path | None = None) -> dict[str, str]:
    """Values that must never appear in a committed record: keys, tokens, passwords and URLs in the
    environment and the repository .env. Returned by name so a finding can be reported without its value."""
    names = ('KEY', 'TOKEN', 'SECRET', 'PASSWORD', 'URL')
    found = {k: v for k, v in environ.items() if any(n in k.upper() for n in names) and len(v or '') >= 12}
    path = env_file if env_file is not None else lk.ROOT / '.env'
    try:
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                v = v.strip().strip('"\'')
                if len(v) >= 12:
                    found[f'.env:{k.strip()}'] = v
    except OSError:
        pass
    return found


def scan(text: str, secrets: dict[str, str]) -> list[str]:
    hits = [name for name, value in secrets.items() if value in text]
    hits += [p.pattern for p in SECRET_PATTERNS if p.search(text)]
    return hits


def cmd_records(args, *, root: Path = lk.ROOT, environ=os.environ) -> int:
    src, dest = root / args.src, root / args.dest
    if args.smoke and dest.resolve() == (root / RECORDS).resolve():
        raise RunError(f'smoke records never go to {RECORDS}: pass --dest')
    if args.smoke:
        ids = lk.request_ids(root / (args.requests or 'acceptance/scout/requests/development.json'))
        order = lk.run_order([('smoke', [i for i in ids if not args.ids or i in args.ids])], tuple(args.designs))
    else:
        order = load_lock(root)['order']
    steps = plan(order, args.models)
    left = missing(src, steps)
    if left and not args.allow_partial:
        raise RunError(f'{len(left)} runs have no report yet (first: {"/".join(left[0])}); pass --allow-partial '
                       'to copy what exists')
    secrets = secret_values(environ, root / '.env')
    dest.mkdir(parents=True, exist_ok=True)
    written = {}
    for model in args.models:
        lines, findings = [], []
        for design in args.designs:   # ordered by design, then request, like the #272 records
            for s in steps:
                path = report_path(src, model, design, s['id'])
                if s['model'] != model or design not in s['designs'] or not path.exists():
                    continue
                text = path.read_text(encoding='utf-8')
                for hit in scan(text, secrets):
                    findings.append(f'{model}/{design}/{s["id"]}: {hit}')
                lines.append(json.dumps(dict(model=model, arm=design, id=s['id'], set=s['set'],
                                             record=json.loads(text)), ensure_ascii=False))
        if findings:
            raise RunError('possible secrets in the records, nothing written: ' + '; '.join(findings[:8]))
        body = ('\n'.join(lines) + '\n').encode('utf-8') if lines else b''
        with open(dest / f'{model}.jsonl.gz', 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as gz:
            gz.write(body)
        rows = [r for r in summary(src, steps) if r['model'] == model]
        (dest / f'{model}-summary.json').write_text(json.dumps(rows, indent=1) + '\n', encoding='utf-8')
        written[model] = len(lines)
    if (src / 'rows.jsonl').exists():
        text = (src / 'rows.jsonl').read_text(encoding='utf-8')
        if scan(text, secrets):
            raise RunError('possible secrets in rows.jsonl, not copied')
        shutil.copyfile(src / 'rows.jsonl', dest / 'rows.jsonl')
    emit(dict(records=written, dest=str(dest), missing=len(left)))
    return 0


def cmd_plan(args, *, root: Path = lk.ROOT) -> int:
    order = load_lock(root)['order'] if (root / lk.LOCK_PATH).exists() else lk.locked_order(root)
    for step in plan(order, args.models):
        emit(step)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='python eval/run_289.py', description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('plan', 'fetch', 'run', 'records'):
        s = sub.add_parser(name)
        s.add_argument('--models', nargs='+', default=list(lk.MODELS), choices=ALL_MODELS)
        s.add_argument('--designs', nargs='+', default=list(lk.DESIGNS), choices=ALL_DESIGNS)
        if name in ('run', 'records'):
            s.add_argument('--smoke', action='store_true', help='development requests only; no lock checks')
            s.add_argument('--requests', help='with --smoke: a development requests file')
            s.add_argument('--ids', nargs='+', help='with --smoke: request ids')
    run = sub.choices['run']
    run.add_argument('--out', help=f'default {OUT} ({SMOKE_OUT} with --smoke)')
    run.add_argument('--gap', type=float, default=GAP_S, help='seconds between runs')
    rec = sub.choices['records']
    rec.add_argument('--src', default=OUT)
    rec.add_argument('--dest', default=RECORDS)
    rec.add_argument('--allow-partial', action='store_true')
    args = p.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.command == 'run' and not args.smoke and (lk.ROOT / lk.LOCK_PATH).exists():
        locked = (load_lock(lk.ROOT).get('shop_directory') or {}).get('path')
        if locked == lk.SHOPS_SNAPSHOT:
            # #556: the runs read the exact directory exported with the lock, never the live database.
            os.environ['TECHSCOUT_SHOPS_FILE'] = str(lk.ROOT / lk.SHOPS_SNAPSHOT)
    try:
        if args.command == 'plan':
            return cmd_plan(args)
        if args.command == 'fetch':
            return cmd_fetch(args)
        if args.command == 'run':
            return cmd_run(args)
        return cmd_records(args)
    except (RunError, lk.LockError) as exc:
        print(f'run_289: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
