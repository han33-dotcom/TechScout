"""#308's conditional second pass: designs A and C once more on holdout-20, on the #289 locked code and catalogue.

    python eval/second_pass_308.py plan
    python eval/second_pass_308.py check --code <checkout of the locked commit>
    python eval/second_pass_308.py run   --code <checkout of the locked commit>
    python eval/second_pass_308.py records

This is a repeat run that measures consistency, not a fresh blind test: the scout code, prompts, shop
directory, model route and pinned catalogue snapshot are those of the #289 lock
(``acceptance/scout/eval-289/run-lock.json``), but live shop pages are read again about a day later.

The scout runs from ``--code``, a separate clean checkout of the locked commit, so nothing in the scout is
changed; this script and the records live on current main. ``check`` (also run by ``run``) refuses unless that
checkout is the locked commit with no local change, its request, expectations and shop directory files and its
``var/inference-sol62.json`` match the lock, and its ``var/scout-catalog/`` holds exactly the locked snapshot
files (fetch them first, read-only, with ``python -m app.scout.catalog_store fetch var/scout-catalog --run
<run_id>`` inside ``--code``). It never starts an eval-lock or changes the catalogue.

The order is #289's holdout-20 order with each request's design order reversed (C first where #289 ran A
first), so order effects cancel over the two passes. Each request is one ``eval/run_scout.py`` process with
``--catalog-run`` and the lock's search age limit, as in #289. Reports go to
``var/scout-eval/308-second-pass/sol62/<A|C>/<id>.json``; a run whose report exists is not repeated.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import lock_289 as lk  # noqa: E402
from eval import run_289 as rn  # noqa: E402

OUT = 'var/scout-eval/308-second-pass'
RECORDS = f'{lk.LOCK_DIR}/second-pass/runs'
HOLDOUT_SETS = ('holdout-10', 'holdout-10b')
MODEL = 'sol62'


def second_pass_order(lock: dict) -> list[dict]:
    """#289's holdout steps in their locked order, renumbered 1..20, each with its design order reversed."""
    steps = [s for s in lock['order'] if s['set'] in HOLDOUT_SETS]
    return [dict(n=i + 1, set=s['set'], id=s['id'], designs=list(reversed(s['designs'])),
                 pass1_n=s['n'], pass1_designs=list(s['designs'])) for i, s in enumerate(steps)]


def code_problems(lock: dict, code: Path, *, git=lk.run_git) -> list[str]:
    """Why ``code`` is not a clean checkout of the locked commit with the locked inputs and catalogue."""
    problems = []
    head = git('rev-parse', 'HEAD', root=code)[1]
    if head != lock.get('candidate_commit'):
        problems.append(f'{code} is at {head[:12] or "?"}, not the locked commit {str(lock.get("candidate_commit"))[:12]}')
    dirty = [line[3:] for line in git('status', '--porcelain', '--', *lk.WATCHED, root=code)[1].splitlines()
             if line.strip()]
    if dirty:
        problems.append(f'{code} has local changes: {", ".join(dirty[:5])}')
    hashes = lk.input_hashes(code)
    for section in ('inputs', 'expectations'):
        for path, want in (lock.get(section) or {}).items():
            if hashes.get(path, {}).get('sha256') != want.get('sha256'):
                problems.append(f'{path} in {code} differs from the lock')
    directory = lock.get('shop_directory') or {}
    if lk.locked_directory_sha(lock, code) != directory.get('sha256'):
        problems.append(f'{directory.get("path") or lk.REGISTRY} in {code} differs from the lock')
    want = (lock.get('models') or {}).get(MODEL) or {}
    try:
        got = lk.model_section(MODEL, code)
        if any(got.get(k) != want.get(k) for k in ('model', 'serving_provider', 'effort', 'rates')):
            problems.append(f'var/inference-{MODEL}.json in {code}: route, effort or rates differ from the lock')
    except (OSError, KeyError, ValueError, lk.LockError) as exc:
        problems.append(f'var/inference-{MODEL}.json in {code}: {exc}')
    folder = code / lk.CATALOG_DIR
    if not folder.exists():
        problems.append(f'{folder} does not exist: fetch the pinned run there first')
    else:
        problems += rn.snapshot_problems(lock, folder)
    return problems


def run(lock: dict, code: Path, out: Path, *, gap: float = rn.GAP_S, spawn=subprocess.run,
        sleep=time.sleep) -> int:
    steps = [dict(s, model=MODEL) for s in second_pass_order(lock)]
    pinned = dict(run_id=lock['catalogue']['run_id'], search_max_age_hours=lock['catalogue']['search_max_age_hours'])
    requests_for = {name: Path(req) for name, req, _ in lk.SETS}   # relative: resolved inside ``code``
    out.mkdir(parents=True, exist_ok=True)
    rn.emit(dict(start=len(steps), runs=2 * len(steps), out=str(out), code=str(code),
                 already_done=2 * len(steps) - len(rn.missing(out, steps))))
    for step in steps:
        todo = [d for d in step['designs'] if not rn.report_path(out, MODEL, d, step['id']).exists()]
        if not todo:
            continue
        code_rc, rows = rn.run_step(step, todo, requests_for[step['set']], out, gap=gap, spawn=spawn, root=code,
                                    pinned=pinned)
        with (out / 'rows.jsonl').open('a', encoding='utf-8') as f:
            for row in rows:
                row.update({'pass': 2, 'at': datetime.now(timezone.utc).isoformat(timespec='seconds')})
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                rn.emit(row)
        if code_rc == rn.STOP_CREDITS:
            rn.emit(dict(stopped='the model provider reports insufficient credits; no more runs', id=step['id']))
            return rn.STOP_CREDITS
        if code_rc != 0:
            rn.emit(dict(id=step['id'], designs=todo, returncode=code_rc))
        sleep(gap)
    left = rn.missing(out, steps)
    (out / 'summary.json').write_text(json.dumps(rn.summary(out, steps), indent=1), encoding='utf-8')
    if left:
        rn.emit(dict(incomplete=len(left), missing=[f'{m}/{d}/{i}' for m, d, i in left]))
        return 1
    rn.emit(dict(done=True, runs=2 * len(steps)))
    return 0


def records(lock: dict, src: Path, dest: Path, *, environ=os.environ, env_file: Path | None = None) -> dict:
    """The full reports, compressed and scanned for secrets, as ``sol62.jsonl.gz`` (by design, then request)."""
    steps = [dict(s, model=MODEL) for s in second_pass_order(lock)]
    left = rn.missing(src, steps)
    if left:
        raise rn.RunError(f'{len(left)} runs have no report yet (first: {"/".join(left[0])})')
    secrets = rn.secret_values(environ, env_file if env_file is not None else ROOT / '.env')
    lines, findings = [], []
    for design in lk.DESIGNS:
        for s in steps:
            text = rn.report_path(src, MODEL, design, s['id']).read_text(encoding='utf-8')
            findings += [f'{design}/{s["id"]}: {hit}' for hit in rn.scan(text, secrets)]
            lines.append(json.dumps(dict(model=MODEL, arm=design, id=s['id'], set=s['set'], record=json.loads(text)),
                                    ensure_ascii=False))
    rows_text = (src / 'rows.jsonl').read_text(encoding='utf-8') if (src / 'rows.jsonl').exists() else ''
    findings += [f'rows.jsonl: {hit}' for hit in rn.scan(rows_text, secrets)]
    if findings:
        raise rn.RunError('possible secrets in the records, nothing written: ' + '; '.join(findings[:8]))
    dest.mkdir(parents=True, exist_ok=True)
    with open(dest / f'{MODEL}.jsonl.gz', 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', mtime=0) as gz:
        gz.write(('\n'.join(lines) + '\n').encode('utf-8'))
    (dest / f'{MODEL}-summary.json').write_text(json.dumps(rn.summary(src, steps), indent=1) + '\n', encoding='utf-8')
    if rows_text:
        (dest / 'rows.jsonl').write_text(rows_text, encoding='utf-8')
    return dict(records=len(lines), dest=str(dest))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='python eval/second_pass_308.py', description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('plan')
    for name in ('check', 'run'):
        s = sub.add_parser(name)
        s.add_argument('--code', required=True, help='a clean checkout of the locked commit')
    sub.choices['run'].add_argument('--out', default=OUT)
    sub.choices['run'].add_argument('--gap', type=float, default=rn.GAP_S)
    rec = sub.add_parser('records')
    rec.add_argument('--src', default=OUT)
    rec.add_argument('--dest', default=RECORDS)
    args = p.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        lock = rn.load_lock()
        if args.command == 'plan':
            for step in second_pass_order(lock):
                rn.emit(step)
            return 0
        if args.command == 'records':
            rn.emit(records(lock, ROOT / args.src, ROOT / args.dest))
            return 0
        code = Path(args.code).resolve()
        problems = code_problems(lock, code)
        if problems:
            raise rn.RunError('refusing to start: ' + '; '.join(problems))
        if args.command == 'check':
            rn.emit(dict(ok=True, code=str(code), commit=lock['candidate_commit'],
                         catalogue=lock['catalogue']['run_id'], shops=len(lock['catalogue']['shops'])))
            return 0
        return run(lock, code, ROOT / args.out, gap=args.gap)
    except (rn.RunError, lk.LockError) as exc:
        print(f'second_pass_308: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
