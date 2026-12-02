"""Write the run lock for the issue #289 evaluation before any of its requests is run.

    python eval/lock_289.py --catalog-run latest                   # dry run: print the lock, change nothing
    python eval/lock_289.py --catalog-run <run_id> --commit-lock   # pin, start the eval-lock, write the file

Designs A (tool loop) and C (team) on Sol 6.2 at medium effort, over eval-20 and holdout-20 (holdout-10 plus
holdout-10b): 40 requests x 2 designs = 80 runs. The lock records the commit, the prompt versions, the model
route and rates, the SHA-256 of the request and expectations files (checked against the hashes published on
#281 and #302), the run order, the catalogue run and each shop's snapshot hash, the shops live at lock time and
the shop directory hash.

With ``--commit-lock`` the script refuses to lock a dirty tree or when an evaluation lock is already active,
then runs, in this order:

    python -m app.scout.catalog_store pin <run_id> --note "eval lock #289"
    python -m app.scout.catalog_store eval-lock start --issue 289 --catalog-run <run_id>

and writes ``acceptance/scout/eval-289/run-lock.json``. Commit that file before the first run;
``eval/run_289.py`` refuses to start otherwise. The expectations files are hashed here and never parsed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ISSUE = 289
LOCK_DIR = 'acceptance/scout/eval-289'
LOCK_PATH = f'{LOCK_DIR}/run-lock.json'
REQUESTS_DIR = 'acceptance/scout/requests'
REGISTRY = 'config/scout-shops.json'   # the directory before #556; the #289 locks of November 2026 name it
SHOPS_SNAPSHOT = f'{LOCK_DIR}/shops.json'   # the directory a lock exports from the database (#556)
CATALOG_DIR = 'var/scout-catalog'
MODELS = ('sol62',)
DESIGNS = ('A', 'C')
EFFORT = 'medium'
# The scored sets in run order: (set name, requests file, expectations file). holdout-20 is holdout-10 then
# holdout-10b (acceptance/scout/requests/holdout-20.json).
SETS = (
    ('eval-20', f'{REQUESTS_DIR}/eval-20.json', f'{REQUESTS_DIR}/eval-20-expectations.json'),
    ('holdout-10', f'{REQUESTS_DIR}/holdout-10.json', f'{REQUESTS_DIR}/holdout-10-expectations.json'),
    ('holdout-10b', f'{REQUESTS_DIR}/holdout-10b.json', f'{REQUESTS_DIR}/holdout-10b-expectations.json'),
)
MANIFEST = f'{REQUESTS_DIR}/holdout-20.json'
# Hashes published before any fix landed: (SHA-256 as published, git blob, issue). #281 hashed the Windows
# checkout bytes (CRLF line ends), #302 the committed bytes (LF); the git blob is the same either way.
PUBLISHED = {
    f'{REQUESTS_DIR}/eval-20.json':
        ('393be3bf06ad180b1d96b0d3c7fc36657396d6c7bf9201d02556afae1ffaca25', 'de3bc52f7e7f60b545e0a33809a01fc583c6c048', 281),
    f'{REQUESTS_DIR}/eval-20-expectations.json':
        ('a4ed924b985f28378e8ea52ff62f0bf83ffe97af7ffdaa495dcd9c629c70c0fb', 'c4884848ec72fdae2cb89457c3adb079343c8201', 281),
    f'{REQUESTS_DIR}/holdout-10.json':
        ('cd2383ced0bd6abddf431ae30f6b04c9cafad82a74b7b3caedca88a8ff507065', '16898a0cd38abf867175a49a82060058835ebf57', 281),
    f'{REQUESTS_DIR}/holdout-10-expectations.json':
        ('07d15beb598c524ebb248ed72c68dcd41f294f52a31caa97e7d53f6d3b5e649d', 'a88ae4e872ffad841965f41145eb20320188f2e9', 281),
    f'{REQUESTS_DIR}/holdout-10b.json':
        ('dbe30dbd16ec3b90461cc45c79cea66bc4e7c4ac285cc9ac0245f4e2466eebe6', 'af2c2f5a54167e7db274fecbcc3506036f9a7d8c', 302),
    f'{REQUESTS_DIR}/holdout-10b-expectations.json':
        ('cef2fa59f16803cd487ab7551f8b108d2679bad8f73351899e1f1ac728000c4e', 'ac4c6158428d17d833dfed82718459b6d3156ab0', 302),
    MANIFEST:
        ('6ff13b2587c634c2c787fa915837959e0bf3759eb38b52523d61a6458b6f473d', '5e836c9f8e2262840c1736426e44fae7fbdfae11', 302),
}
# Paths that must not change between the lock and the last run (the lock folder itself may: lock and records).
WATCHED = ('app', 'config', 'eval', REQUESTS_DIR)
# The scout searches a shop's catalogue snapshot only while it is younger than the catalogue age limit (36 h by
# default) and asks the shop live after that. Over the run window, a shop near the limit would switch from
# catalogue to live search part-way through the 80 runs, so the runner raises the limit by this many hours
# (TECHSCOUT_CATALOG_MAX_AGE_HOURS) and the lock lists any shop that only counts as fresh because of it.
WINDOW_HOURS = 8
# The lock pins one catalogue run, and the store can only fetch a run's own snapshots. A partial run (a manual
# catch-up of a few new shops, say) would leave most live shops without a catalogue, so a run is only pinned
# when it has snapshots for at least this share of the live shops.
MIN_COVERAGE = 0.9
# A catalogue run started this recently and not finished is taken to be in progress (an older one was abandoned).
IN_PROGRESS_HOURS = 12
EVAL_LOCK_ACTIVE = 3   # `catalog_store eval-lock status` exit code while a lock is active (0 = none)
DESIGN_NAMES = {'A': 'single tool loop (app.scout.agent)', 'C': 'team, LLM orchestrator and search agent'}


class LockError(Exception):
    pass


# ---- hashing -------------------------------------------------------------------------------------------
def file_hashes(path: Path) -> dict:
    """SHA-256 of the committed (LF) bytes, the same bytes with CRLF line ends, and the git blob id."""
    lf = Path(path).read_bytes().replace(b'\r\n', b'\n')
    crlf = lf.replace(b'\n', b'\r\n')
    blob = hashlib.sha1(b'blob %d\x00' % len(lf) + lf).hexdigest()
    return dict(sha256=hashlib.sha256(lf).hexdigest(), sha256_crlf=hashlib.sha256(crlf).hexdigest(), git_blob=blob)


def published_problems(hashes: dict[str, dict], published: dict = PUBLISHED) -> list[str]:
    problems = []
    for path, (sha, blob, issue) in published.items():
        got = hashes.get(path)
        if got is None:
            problems.append(f'{path}: not hashed')
        elif sha not in (got['sha256'], got['sha256_crlf']) or blob != got['git_blob']:
            problems.append(f'{path}: does not match the hash published on #{issue}')
    return problems


def input_hashes(root: Path = ROOT) -> dict[str, dict]:
    paths = [p for _, req, exp in SETS for p in (req, exp)] + [MANIFEST]
    return {p: file_hashes(root / p) for p in paths}


def directory_path(root: Path = ROOT) -> Path:
    """The shop directory a new lock pins: the repository file, or (database source, #556) the database's
    directory as written for this process. ``commit_lock`` then exports it next to the lock (``SHOPS_SNAPSHOT``)."""
    from app.scout import shops
    if shops.source() == 'database':
        return shops.ensure_current() / 'scout-shops.json'
    return root / REGISTRY


def registry_sha(root: Path = ROOT) -> str:
    return file_hashes(directory_path(root))['sha256']


def locked_directory_sha(lock: dict, root: Path = ROOT) -> str | None:
    """The SHA-256 of the directory a lock pinned, read the way the lock stored it: its exported snapshot
    (``SHOPS_SNAPSHOT``, #556), the repository file, or, once that file is gone from the checkout, the file at
    the locked commit in git history (the #289 locks of November 2026)."""
    path = (lock.get('shop_directory') or {}).get('path') or REGISTRY
    if (root / path).is_file():
        return file_hashes(root / path)['sha256']
    commit = lock.get('candidate_commit')
    if not commit:
        return None
    done = subprocess.run(['git', 'show', f'{commit}:{path}'], cwd=root, capture_output=True)
    if done.returncode != 0:
        return None
    return hashlib.sha256(done.stdout.replace(b'\r\n', b'\n')).hexdigest()


# ---- run order -----------------------------------------------------------------------------------------
def request_ids(path: Path) -> list[str]:
    """Only the ids of a requests file (never its expectations)."""
    return [r['id'] for r in json.loads(Path(path).read_text(encoding='utf-8'))['requests']]


def run_order(sets: list[tuple[str, list[str]]], designs=DESIGNS) -> list[dict]:
    """Each request runs every design back to back; the design order alternates from one request to the
    next across the whole list (eval-20 first, then holdout-20)."""
    order, n = [], 0
    for name, ids in sets:
        for rid in ids:
            first = n % len(designs)
            order.append(dict(n=n + 1, set=name, id=rid, designs=list(designs[first:] + designs[:first])))
            n += 1
    return order


def locked_order(root: Path = ROOT, designs=DESIGNS) -> list[dict]:
    return run_order([(name, request_ids(root / req)) for name, req, _ in SETS], designs)


# ---- git -----------------------------------------------------------------------------------------------
def run_git(*args: str, root: Path = ROOT) -> tuple[int, str]:
    done = subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, encoding='utf-8')
    return done.returncode, done.stdout.strip()


def dirty_paths(git=run_git) -> list[str]:
    return [line[3:] for line in git('status', '--porcelain', '--', *WATCHED)[1].splitlines() if line.strip()]


def commit_problems(lock: dict, git=run_git) -> list[str]:
    """Why the current checkout is not the locked commit (empty when it is): HEAD must be the candidate commit,
    or a descendant that only adds files under the lock folder, with the lock file committed unchanged and no
    local change to the code, config, eval scripts or requests."""
    problems = []
    candidate = lock.get('candidate_commit')
    head = git('rev-parse', 'HEAD')[1]
    if not candidate:
        problems.append('the lock has no candidate commit')
    elif head != candidate:
        if git('merge-base', '--is-ancestor', candidate, 'HEAD')[0] != 0:
            problems.append(f'HEAD {head[:12]} does not descend from the locked commit {candidate[:12]}')
        else:
            changed = [p for p in git('diff', '--name-only', candidate, 'HEAD')[1].splitlines() if p]
            outside = [p for p in changed if not p.startswith(LOCK_DIR + '/')]
            if outside:
                problems.append('files changed since the locked commit: ' + ', '.join(outside[:8]))
    if git('ls-files', '--error-unmatch', LOCK_PATH)[0] != 0:
        problems.append(f'{LOCK_PATH} is not committed')
    elif git('status', '--porcelain', '--', LOCK_PATH)[1]:
        problems.append(f'{LOCK_PATH} has uncommitted changes')
    dirty = dirty_paths(git)
    if dirty:
        problems.append('uncommitted changes: ' + ', '.join(dirty[:8]))
    return problems


# ---- what the lock pins ---------------------------------------------------------------------------------
def model_section(name: str, root: Path = ROOT) -> dict:
    inference = json.loads((root / 'var' / f'inference-{name}.json').read_text(encoding='utf-8-sig'))['inference']
    route = inference['route']
    if inference.get('effort') != EFFORT:
        raise LockError(f'var/inference-{name}.json effort is {inference.get("effort")!r}, not {EFFORT!r}')
    return dict(config=f'var/inference-{name}.json', model=route['model'], serving_provider=route['provider'],
                effort=inference.get('effort'), rates=route['rates'], pricing_checked_on=inference.get('pricing_checked_on'),
                data_collection=inference.get('data_collection'), fallback='disabled')


def prompt_versions() -> dict:
    from app.scout import agent, pipeline, terms
    return dict(agent=agent.PROMPT_VERSION, pipeline=pipeline.PROMPT_VERSION, terms=terms.PROMPT_VERSION)


def limits() -> dict:
    from app.scout import agent
    from app.scout.catalog import SEARCH_SECONDS
    cfg = agent.RunConfig
    return dict(max_turns=cfg.max_turns, research_until_s=cfg.research_until_s, final_by_s=cfg.final_by_s,
                call_seconds=cfg.call_seconds, search_seconds=SEARCH_SECONDS,
                search='catalogue-first (#305): a shop with a fresh snapshot is searched there, others live',
                ledger='shared buyer job per run (120 s window, USD 1 cap)')


def registry_flags(root: Path = ROOT) -> dict:
    """Directory flags that change how shops are read or searched during the runs."""
    from app.scout import shops
    listed = shops.load(directory_path(root))
    return dict(trial=sorted(s.shop_id for s in listed if s.enabled and getattr(s, 'trial', False)),
                nightly_refresh_off=sorted(s.shop_id for s in listed
                                           if s.enabled and not getattr(s, 'nightly_refresh', True)),
                disabled=sorted(s.shop_id for s in listed if not s.enabled))


def default_max_age_hours() -> float:
    from app.scout.catalog import CATALOG_MAX_AGE
    return CATALOG_MAX_AGE.total_seconds() / 3600


def coverage(store, run_id: str, live: list[str]) -> float:
    have = {s.shop_id for s in store.snapshots(run_id=run_id)}
    return round(len(have & set(live)) / len(live), 3) if live else 1.0


def resolve_run(store, spec: str, live: list[str] | None = None) -> tuple[str, list[dict]]:
    """``latest`` is the newest finished, non-test catalogue run with snapshots for at least MIN_COVERAGE of
    the live shops; anything else is a run id. Also returns the newer partial runs it passed over."""
    if spec != 'latest':
        return spec, []
    skipped = []
    for run in store.runs(limit=50):
        if run.get('finished_at') is None or run.get('test'):
            continue
        share = coverage(store, run['run_id'], live or [])
        if share >= MIN_COVERAGE:
            return run['run_id'], skipped
        skipped.append(dict(run_id=run['run_id'], mode=run.get('mode'), coverage=share))
    raise LockError(f'no finished catalogue run covers {MIN_COVERAGE:.0%} of the live shops')


def runs_in_progress(store, now: datetime) -> list[str]:
    out = []
    for run in store.runs(limit=50):
        started = run.get('started_at')
        if run.get('finished_at') is None and started is not None \
                and (now - started).total_seconds() < IN_PROGRESS_HOURS * 3600:
            out.append(run['run_id'])
    return out


def live_shops(root: Path = ROOT) -> list[str]:
    from app.scout import shops
    # A shop on trial (#310) is read by the catalogue but not searched for buyers, so it is not live.
    return sorted(s.shop_id for s in shops.load(directory_path(root))
                  if s.enabled and not getattr(s, 'trial', False))


def iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def catalogue_section(store, run_id: str, live: list[str], now: datetime | None = None) -> dict:
    """The catalogue run and each shop's snapshot, read from the catalogue store (read only)."""
    run = store.run(run_id)
    if run is None:
        raise LockError(f'unknown catalogue run {run_id}')
    if run.get('finished_at') is None:
        raise LockError(f'catalogue run {run_id} has not finished')
    if run.get('test'):
        raise LockError(f'catalogue run {run_id} is a test run')
    snaps = sorted(store.snapshots(run_id=run_id), key=lambda s: s.shop_id)
    if not snaps:
        raise LockError(f'catalogue run {run_id} has no snapshots')
    now = now or datetime.now(timezone.utc)
    limit = default_max_age_hours()
    window_limit = limit + WINDOW_HOURS

    def age(s):
        return None if s.fetched_at is None else round((now - s.fetched_at).total_seconds() / 3600, 1)

    shops = {s.shop_id: dict(sha256=s.sha256, rows=s.row_count, priced=s.priced_count, fresh=s.fresh,
                             fetched_at=iso(s.fetched_at), age_hours_at_lock=age(s)) for s in snaps}
    ages = {k: v['age_hours_at_lock'] for k, v in shops.items() if k in live}
    covered = len([s for s in live if s in shops])
    return dict(run_id=run_id, mode=run.get('mode'), trigger=run.get('trigger'), started_at=iso(run.get('started_at')),
                finished_at=iso(run.get('finished_at')), pinned_before_lock=bool(run.get('pinned')),
                folder=CATALOG_DIR, shops=shops, rows=sum(s.row_count for s in snaps),
                coverage=round(covered / len(live), 3) if live else 1.0, min_coverage=MIN_COVERAGE,
                live_without_snapshot=[s for s in live if s not in shops],
                snapshot_not_live=[s for s in shops if s not in live],
                max_age_hours=limit, search_max_age_hours=window_limit, window_hours=WINDOW_HOURS,
                stale_at_lock=sorted(k for k, a in ages.items() if a is None or a > window_limit),
                fresh_only_by_window=sorted(k for k, a in ages.items() if a is not None and limit < a <= window_limit))


def directory_section(root: Path = ROOT) -> dict:
    from app.scout import shops
    if shops.source() == 'database':
        return dict(path=SHOPS_SNAPSHOT, source='catalog.shops (#556)', sha256=registry_sha(root),
                    runs_read=f'TECHSCOUT_SHOPS_FILE={SHOPS_SNAPSHOT}')
    return dict(path=REGISTRY, sha256=registry_sha(root))


def build_lock(catalog_run: str, store, *, root: Path = ROOT, git=run_git, now: datetime | None = None) -> dict:
    hashes = input_hashes(root)
    problems = published_problems(hashes)
    if problems:
        raise LockError('; '.join(problems))
    live = live_shops(root)
    order = locked_order(root)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    run_id, skipped = resolve_run(store, catalog_run, live)
    catalogue = catalogue_section(store, run_id, live, now)
    catalogue.update(selected_by=catalog_run if catalog_run == 'latest' else 'run id', skipped_partial_runs=skipped)
    return dict(
        issue=ISSUE,
        locked_at=now.isoformat(timespec='seconds'),
        candidate_commit=git('rev-parse', 'HEAD')[1],
        working_tree_clean=not dirty_paths(git),
        prompts=prompt_versions(),
        limits=limits(),
        models={name: model_section(name, root) for name in MODELS},
        designs={d: DESIGN_NAMES[d] for d in DESIGNS},
        scope='listed (buyer contract v2: listed prices before VAT and delivery)',
        inputs={req: hashes[req] for _, req, _ in SETS} | {MANIFEST: hashes[MANIFEST]},
        expectations={exp: hashes[exp] for _, _, exp in SETS},
        published={p: dict(sha256=sha, git_blob=blob, issue=f'#{issue}') for p, (sha, blob, issue) in PUBLISHED.items()},
        shop_directory=directory_section(root),
        shops_live=live,
        shop_flags=registry_flags(root),
        catalogue=catalogue,
        catalogue_runs_in_progress=runs_in_progress(store, now),
        runs=len(order) * len(DESIGNS),
        order=order,
        order_rule=('eval-20 E01-E20 then holdout-20 (holdout-10 H01-H10, holdout-10b H11-H20), in file order. Each '
                    'request runs designs A and C back to back on sol62; the design order alternates from one '
                    'request to the next (A first on odd n).'),
        rule=('Run on this commit with no code, prompt, shop directory or catalogue change and no catalogue run or '
              'shop addition until all 80 runs finish. The expectations files are read only after that.'),
        smoke_test=('development request D08 on A and C with sol62, on the locked commit and the pinned '
                    'catalogue, before the first scored run; not scored'))


# ---- catalog_store CLI ----------------------------------------------------------------------------------
def catalog_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, '-m', 'app.scout.catalog_store', *args], cwd=ROOT, capture_output=True,
                          text=True, encoding='utf-8', env=dict(os.environ, PYTHONIOENCODING='utf-8'))


def eval_lock_status(cli=catalog_cli) -> tuple[bool | None, dict]:
    """(True, info) while an evaluation lock is active, (False, info) when none is, (None, info) when the
    status cannot be read."""
    done = cli('eval-lock', 'status')
    try:
        info = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        info = {}
    if done.returncode == EVAL_LOCK_ACTIVE:
        return True, info
    if done.returncode == 0:
        return False, info
    return None, dict(info, error=(done.stderr or '').strip()[-300:])


def commit_lock(lock: dict, *, root: Path = ROOT, git=run_git, cli=catalog_cli) -> None:
    dirty = dirty_paths(git)
    if dirty:
        raise LockError('uncommitted changes: ' + ', '.join(dirty[:8]))
    if lock['catalogue']['coverage'] < MIN_COVERAGE:
        raise LockError(f"catalogue run {lock['catalogue']['run_id']} covers {lock['catalogue']['coverage']:.0%} of "
                        f"the live shops, under {MIN_COVERAGE:.0%}: pin a full run")
    if lock.get('catalogue_runs_in_progress'):
        raise LockError('a catalogue run is in progress: ' + ', '.join(lock['catalogue_runs_in_progress'])
                        + '; wait for it to finish, then dry-run again')
    active, info = eval_lock_status(cli)
    if active is None:
        raise LockError(f'cannot read the eval-lock status: {info.get("error", "")}')
    if active:
        raise LockError(f'an evaluation lock is already active: {json.dumps(info)}')
    run_id = lock['catalogue']['run_id']
    done = cli('pin', run_id, '--note', f'eval lock #{ISSUE}')
    if done.returncode != 0:
        raise LockError(f'pin failed: {(done.stderr or "").strip()[-300:]}')
    done = cli('eval-lock', 'start', '--issue', str(ISSUE), '--catalog-run', run_id)
    if done.returncode != 0:
        raise LockError(f'eval-lock start failed: {(done.stderr or "").strip()[-300:]}')
    path = root / LOCK_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if lock['shop_directory']['path'] == SHOPS_SNAPSHOT:
        # #556: the exact directory the runs read, exported from the database with the lock.
        data = directory_path(root).read_bytes()
        if file_hashes(directory_path(root))['sha256'] != lock['shop_directory']['sha256']:
            raise LockError('the shop directory changed between the dry run and the lock; run again')
        (root / SHOPS_SNAPSHOT).write_bytes(data)
    path.write_text(json.dumps(lock, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')


def main(argv=None, *, store=None, git=run_git, cli=catalog_cli, root: Path = ROOT) -> int:
    p = argparse.ArgumentParser(prog='python eval/lock_289.py', description=__doc__.split('\n')[0])
    p.add_argument('--catalog-run', required=True,
                   help='the catalogue run to pin, or "latest" for the newest finished, non-test run')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='print the lock only (the default)')
    mode.add_argument('--commit-lock', action='store_true', help='pin the run, start the eval-lock, write the lock')
    args = p.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        if store is None:
            from app.scout.catalog_store import CatalogStore
            store = CatalogStore.from_env()
        lock = build_lock(args.catalog_run, store, root=root, git=git)
        if args.commit_lock:
            commit_lock(lock, root=root, git=git, cli=cli)
            print(json.dumps(lock, indent=1, ensure_ascii=False))
            print(f'wrote {LOCK_PATH}; commit it before the first run', file=sys.stderr)
        else:
            print(json.dumps(lock, indent=1, ensure_ascii=False))
            print('dry run: nothing pinned, locked or written (pass --commit-lock to lock)', file=sys.stderr)
    except LockError as exc:
        print(f'lock_289: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - a store error can quote connection details; never print them
        from app.scout.catalog_store import ENV, redact
        print(f'lock_289: {type(exc).__name__}: {redact(exc, os.environ.get(ENV))}'[:600], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
