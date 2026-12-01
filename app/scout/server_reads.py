"""Shop page reads on the AWS demo server, scheduled from GitHub (#532). Runbook: docs/server-reads.md.

Shopify rate-limits GitHub's shared runner addresses and some shops refuse them outright (#354, #363, #466).
The demo server (#331: EC2 in Frankfurt, one fixed address) reads them without blocks. So those reads run
there, and everything else stays on GitHub: schedules, logs, publishing, PRs, ``shop-review`` issues, CI and
the admission check. What runs on the server:

1. trial first reads and spot-checks (``shop-trial.yml``, one shop per workflow run);
2. the nightly read of the shops marked ``"github_blocked": true`` (one step of ``catalog.yml``);
3. discovery's admission reads of candidate shops (``shop-discovery.yml``);
4. any catalogue read of named registry shops (``catalogue-start`` / ``catalogue-collect``), for other
   workflows such as the automatic catch-up (#538);
5. the Shopify ``/products.json`` probe (``shopify-probe.yml`` with ``where: server``).

Shopify shops read on the server use the cheap ``/products.json`` listing (250 products a request) and fall
back to per-product reads if Shopify refuses its first page (``catalog_refresh``, ``shopify_listing``).

GitHub reaches the server the way deploys do (``demo-deploy.yml``): a short-lived OIDC token for the role
``techscout-demo-github-deploy`` and AWS Systems Manager, no SSH. ``ServerRunner`` refreshes that token by
itself, so a read can outlast the one-hour session. On the server, ``ops/aws-demo/server-read.sh`` starts one
container from the demo's own image, with capped memory and CPU, the catalogue and ledger logins taken from
Parameter Store by the deploy (never the model key), and at most one job at a time. Every request is booked
in the shared ledger and obeys robots.txt and the standard per-shop limits, exactly as on GitHub.

Reads run only during Beirut night hours (22:00-06:00) and never while ``ops/aws-demo/FROZEN`` exists on main,
the repository variable ``SERVER_READS`` is ``off``, the server file ``/opt/techscout/reads-off`` exists or an
evaluation lock is active.

GitHub side:
    python -m app.scout.server_reads guard                     exit 0: server reads may run now; 10: not now
    python -m app.scout.server_reads trial [--live] [--shop ID] [--skip ID,ID]
    python -m app.scout.server_reads admit SHOP_ID [--live]     collect a GitHub-blocked shop, open its PR
    python -m app.scout.server_reads ci-reread --head SHA [--base SHA]   main only: re-read, post a status
    python -m app.scout.server_reads nightly-start --run RUN
    python -m app.scout.server_reads nightly-collect JOB --catalog DIR --report FILE [--wait-minutes N]
    python -m app.scout.server_reads catalogue-start --run RUN --shops ID,ID [--mode daily|catch-up]
                                     [--hours H] [--max-pages N] [--product-reads]
    python -m app.scout.server_reads catalogue-collect JOB --shops ID,ID --catalog DIR --report FILE
                                     [--wait-minutes N]
    python -m app.scout.server_reads shopify-probe ID [ID ...]   1-4 Shopify shops, read from the server
Server side (inside the demo image, started by server-read.sh):
    python -m app.scout.server_reads job <spec>
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
from types import SimpleNamespace
from typing import Callable
import urllib.request
import uuid

from app.scout import admission as adm
from app.scout import shops as shop_dir

ROOT = Path(__file__).resolve().parents[2]
REGION = 'eu-central-1'
INSTANCE_TAG = 'techscout-demo'
DEFAULT_ROLE = 'arn:aws:iam::994939974220:role/techscout-demo-github-deploy'
SCRIPT = ROOT / 'ops' / 'aws-demo' / 'server-read.sh'
FROZEN = ROOT / 'ops' / 'aws-demo' / 'FROZEN'
SWITCH_ENV = 'SERVER_READS'               # repository variable: "off" stops every server read
NOT_NOW = 10                              # exit code of `guard` and of skipped steps: not an error

NIGHT_START, NIGHT_END = 22, 6            # Beirut local hours
# The nightly catalogue reads every shop between about 00:50 and 02:45 UTC; trial reads keep clear of it.
CATALOGUE_QUIET_UTC = (dtime(0, 45), dtime(3, 0))
SPOT_DELAY = timedelta(hours=3)           # a spot-check comes at least 3 hours after the first read
RETRY_AFTER = timedelta(hours=1)          # a failed read is tried again after an hour
MAX_TRIES = 3                             # then the shop goes to the team (shop-review issue)
FIRST_READ_NEEDS = timedelta(minutes=45)  # a first read starts only with this much window left
SPOT_NEEDS = timedelta(minutes=15)
FIRST_READ_MAX = timedelta(hours=2)
SPOT_MAX = timedelta(minutes=30)
NIGHTLY_MAX = timedelta(hours=2, minutes=30)
COLLECT_MAX = timedelta(minutes=20)
CATALOGUE_MAX = timedelta(hours=4)        # a generic catalogue job; always cut at 06:00 Beirut as well
PROBE_MAX = timedelta(minutes=20)
PROBE_SHOPS = 4
REVERIFY_MAX = timedelta(minutes=15)
STATUS_CONTEXT = 'shop-admission/server'          # the commit status the main-side re-read posts
SERVER_CHECK_WORKFLOW = 'admission-server.yml'
SERVER_CHECK_WAIT = timedelta(minutes=40)
_SHA = re.compile(r'[0-9a-f]{40}')
ADMIT_PREFIX = 'shop-admit/'
NOT_A_TRY = {'budget', 'stopped'}         # the ledger or an evaluation lock stopped it, not the shop
SPEC_MAX = 16_000                         # characters of base64 in one SSM command
BRANCH_PREFIX = 'shop-trial/'
_ID = re.compile(r'[a-z0-9_]{1,60}')
_RUN = re.compile(r'[A-Za-z0-9_.-]{1,80}')


# ---- Beirut night hours ----------------------------------------------------------------------------
def _last_sunday(year: int, month: int) -> date:
    day = date(year, month + 1, 1) - timedelta(days=1)
    return day - timedelta(days=(day.weekday() - 6) % 7)


def beirut_offset(now: datetime) -> timedelta:
    """Lebanon: UTC+3 from 00:00 on the last Sunday of March to 00:00 on the last Sunday of October,
    UTC+2 otherwise. Written out so it needs no time-zone database on a runner or in the image."""
    utc = now.astimezone(timezone.utc)
    start = datetime.combine(_last_sunday(utc.year, 3), dtime(0), timezone.utc) - timedelta(hours=2)
    end = datetime.combine(_last_sunday(utc.year, 10), dtime(0), timezone.utc) - timedelta(hours=3)
    return timedelta(hours=3) if start <= utc < end else timedelta(hours=2)


def beirut(now: datetime) -> datetime:
    """Beirut wall-clock time (naive)."""
    utc = now.astimezone(timezone.utc)
    return (utc + beirut_offset(utc)).replace(tzinfo=None)


def night_left(now: datetime) -> timedelta:
    """How much of the Beirut night (22:00-06:00) is left; zero outside it."""
    local = beirut(now)
    if local.hour >= NIGHT_START:
        end = datetime.combine(local.date() + timedelta(days=1), dtime(NIGHT_END))
    elif local.hour < NIGHT_END:
        end = datetime.combine(local.date(), dtime(NIGHT_END))
    else:
        return timedelta(0)
    return end - local


def until_catalogue(now: datetime) -> timedelta:
    """Time until the nightly catalogue's read window starts; zero inside it."""
    utc = now.astimezone(timezone.utc)
    start, end = CATALOGUE_QUIET_UTC
    if start <= utc.time() < end:
        return timedelta(0)
    nxt = datetime.combine(utc.date(), start, timezone.utc)
    if nxt <= utc:
        nxt += timedelta(days=1)
    return nxt - utc


def trial_window(now: datetime) -> timedelta:
    return min(night_left(now), until_catalogue(now))


def guard(now: datetime, *, frozen: bool, switch: str | None, locked: bool | None) -> str | None:
    """Why server reads may not run now, or None. ``locked`` None means the lock could not be checked."""
    if (switch or '').strip().lower() == 'off':
        return f'server reads are switched off (repository variable {SWITCH_ENV}=off)'
    if frozen:
        return 'ops/aws-demo/FROZEN exists on main: the demo server is frozen'
    if night_left(now) <= timedelta(0):
        return f'outside Beirut night hours ({NIGHT_START:02d}:00-{NIGHT_END:02d}:00; now {beirut(now):%H:%M})'
    if locked is None:
        return 'the evaluation lock could not be checked'
    if locked:
        return 'an evaluation lock is active'
    return None


def eval_locked() -> bool | None:
    from app.scout.catalog import active_eval_lock
    try:
        return bool(active_eval_lock())
    except Exception:  # noqa: BLE001 - never print connection details
        return None


def current_guard(now: datetime | None = None) -> str | None:
    now = now or datetime.now(timezone.utc)
    reason = guard(now, frozen=FROZEN.exists(), switch=os.environ.get(SWITCH_ENV), locked=False)
    return reason or guard(now, frozen=False, switch=None, locked=eval_locked())


# ---- the trial: what to do next ----------------------------------------------------------------------
@dataclass
class Step:
    kind: str                     # first_read | spot_check | open_pr | review_issue | wait
    shop_id: str | None = None
    reason: str = ''


def _when(text) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def first_read_passes(first: dict) -> bool:
    counts = first.get('priced_by_category')
    return first.get('status') == 'ok' and isinstance(counts, dict) and adm.product_rule(counts)['passed']


def spot_results(spot: dict) -> list:
    results = spot.get('results')
    return results if isinstance(results, list) else []


def shop_step(sid: str, trial: dict, *, now: datetime, window: timedelta) -> Step:
    """The next trial step of one shop, re-derived from its evidence record like CI does."""
    first, spot = trial.get('first_read') or {}, trial.get('spot_check') or {}
    tries = trial.get('tries') or {}
    first_at, spot_at = _when(first.get('checked_at')), _when(spot.get('checked_at'))

    def read(kind: str, reason: str, needs: timedelta) -> Step:
        if window < needs:
            return Step('wait', sid, f'{reason}; waits for a read window of {int(needs.total_seconds() // 60)} min')
        return Step(kind, sid, reason)

    if not first:
        return read('first_read', 'no first full read yet', FIRST_READ_NEEDS)
    if not first_read_passes(first):
        if first.get('status') == 'ok':
            return Step('review_issue', sid, f"first full read is below the product rule ({first.get('reason')})")
        if int(tries.get('first_read') or 0) >= MAX_TRIES:
            return Step('review_issue', sid, f"first full read did not finish in {tries.get('first_read')} tries "
                                             f"(last: {first.get('reason')})")
        if first_at and now - first_at < RETRY_AFTER:
            return Step('wait', sid, f"first read retry after {first_at + RETRY_AFTER:%H:%M} UTC")
        return read('first_read', f"retry the first read ({first.get('reason')})", FIRST_READ_NEEDS)
    if first_at is None:
        return Step('wait', sid, 'first read has no time')
    current = spot and spot_at is not None and spot_at >= first_at + SPOT_DELAY
    if current:
        verdict = adm.spot_verdict(spot_results(spot))
        if verdict['passed']:
            return Step('open_pr', sid, f"first read and spot-check pass ({verdict['reason']})")
        if verdict['compared'] >= adm.SPOT_MIN_COMPARED:
            return Step('review_issue', sid, f"spot-check: {verdict['reason']}")
        if int(tries.get('spot_check') or 0) >= MAX_TRIES:
            return Step('review_issue', sid, f"spot-check could not read enough pages in {tries.get('spot_check')} "
                                             f"tries ({verdict['reason']})")
        if now - spot_at < RETRY_AFTER:
            return Step('wait', sid, f'spot-check retry after {spot_at + RETRY_AFTER:%H:%M} UTC')
        return read('spot_check', f"retry the spot-check ({verdict['reason']})", SPOT_NEEDS)
    if now - first_at < SPOT_DELAY:
        return Step('wait', sid, f'spot-check after {first_at + SPOT_DELAY:%H:%M} UTC')
    return read('spot_check', 'first read passed; spot-check due', SPOT_NEEDS)


ORDER = ('open_pr', 'review_issue', 'spot_check', 'first_read')   # finish shops before starting new ones


def plan_trial(entries: list[dict], trials: dict[str, dict], *, now: datetime, busy: dict[str, str],
               only: str | None = None, skip=()) -> tuple[Step, list[Step]]:
    """One step for this workflow run (one shop at a time), and every trial shop's state for the log."""
    window = trial_window(now)
    steps = []
    for e in entries:
        sid = e.get('shop_id')
        if e.get('trial') is not True or e.get('enabled', True) is False or (only and sid != only):
            continue
        if sid in skip:
            steps.append(Step('wait', sid, 'skipped (SHOP_TRIAL_SKIP or --skip)'))
        elif sid in busy:
            steps.append(Step('wait', sid, busy[sid]))
        else:
            steps.append(shop_step(sid, trials.get(sid) or {}, now=now, window=window))
    for kind in ORDER:
        for s in steps:
            if s.kind == kind:
                return s, steps
    return Step('wait', None, 'no trial shop needs a step now'), steps


def busy_shops(entries: list[dict], issues: list[dict], prs: list[dict], branches: dict[str, str],
               trials: dict[str, dict]) -> dict[str, str]:
    """Shops the workflow leaves alone: an open shop-review issue names them, an off-trial PR is open (or
    was closed for the branch's current commit), or the workflow already sent them to the team."""
    out = {}
    for e in entries:
        sid = e['shop_id']
        host, name = adm.bare_host(str(e.get('origin', ''))), str(e.get('name', '')).lower()
        for issue in issues:
            text = f"{issue.get('title', '')}\n{issue.get('body', '')}".lower()
            if host in text or re.search(rf'\b{re.escape(sid)}\b', text) or (len(name) >= 5 and name in text):
                out[sid] = f"open shop-review issue #{issue.get('number')}"
                break
        if sid in out:
            continue
        for pr in prs:
            if pr.get('headRefName') != BRANCH_PREFIX + sid:
                continue
            if pr.get('state') == 'OPEN':
                out[sid] = f"off-trial PR open ({pr.get('url')})"
            elif pr.get('state') == 'CLOSED' and pr.get('headRefOid') == branches.get(sid):
                out[sid] = f"off-trial PR was closed ({pr.get('url')}); push to {BRANCH_PREFIX}{sid} to retry"
        if sid not in out and (trials.get(sid) or {}).get('review_issue'):
            out[sid] = f"sent to the team: {trials[sid]['review_issue']}"
    return out


def flip_trial(text: str, sid: str) -> str:
    """The registry text with ``"trial": false`` for one shop, keeping the one-line-per-shop layout."""
    lines = text.split('\n')
    hits = [i for i, line in enumerate(lines) if f'"shop_id": "{sid}"' in line]
    if len(hits) != 1 or '"trial": true' not in lines[hits[0]]:
        raise ValueError(f'{sid}: expected one registry line with "trial": true')
    lines[hits[0]] = lines[hits[0]].replace('"trial": true', '"trial": false', 1)
    out = '\n'.join(lines)
    data = json.loads(out)
    assert next(s for s in data['shops'] if s['shop_id'] == sid)['trial'] is False
    return out


def pr_text(sid: str, entry: dict, trial: dict, run_url: str) -> tuple[str, str]:
    first, spot = trial['first_read'], trial['spot_check']
    verdict = adm.spot_verdict(spot_results(spot))
    counts = ', '.join(f'{k} {v}' for k, v in (first.get('priced_by_category') or {}).items())
    title = f'Take {sid} off trial (#310)'
    body = '\n'.join([
        f"Part of #310 and #532. Takes **{sid}** ({entry.get('origin')}) off trial. It passed the same-day trial "
        'on the AWS demo server, with no laptop: a first full read, then a live spot-check at least 3 hours later.',
        '', '| shop | first full read (catch-up run) | priced, by category | spot-check |', '|---|---|---|---|',
        f"| {sid} | `{first.get('catalog_run')}`: {first.get('rows')} rows, {first.get('priced')} priced | {counts} | "
        f"{str(spot.get('checked_at'))[:16].replace('T', ' ')} UTC: {verdict['matched']} of {verdict['compared']} "
        'matched |', '',
        '- **Ledger:** every request was booked in the `catalogue:catch-up` scope, with the standard per-shop '
        'limits and robots.txt, from the demo server. The evaluation lock was off.',
        '- **Evidence:** `trial.first_read` and `trial.spot_check` in the record; the required `shop-admission` '
        'check re-derives both.',
        '- **Before merging:** check the counted products by eye (#509: the classifier has known false '
        'positives such as games and grips counted as phones); the first read\'s rows are in its catalogue run.',
        f'- Opened by the Shop trial workflow: {run_url}',
        '- A PR opened by the workflow token does not start CI by itself, so the workflow started CI on this '
        'branch (`workflow_dispatch`). If no checks show, re-run CI from the Actions tab.'])
    return title, body


def issue_text(sid: str, entry: dict, trial: dict, reason: str, run_url: str) -> tuple[str, str]:
    host = adm.bare_host(str(entry.get('origin', '')))
    first, spot = trial.get('first_read') or {}, trial.get('spot_check') or {}
    title = f'[shop-review] {host}: trial did not pass ({adm._safe(reason, 90)})'
    lines = [f"{adm._safe(entry.get('name', ''), 80)} ({entry.get('origin')}, `{sid}`) passed the admission "
             'contract but not its same-day trial, run on the AWS demo server by the Shop trial workflow (#532).', '',
             f'**What failed:** {adm._safe(reason, 400)}', '',
             '| step | result |', '| --- | --- |',
             f"| first full read | {adm._safe(first.get('reason') or 'not run', 300)} "
             f"(run `{first.get('catalog_run')}`) |" if first else '| first full read | not run |',
             f"| spot-check | {adm._safe(spot.get('reason') or 'not run', 300)} |" if spot else '| spot-check | not run |',
             '', f'Workflow run: {run_url}. The evidence is on the branch `{BRANCH_PREFIX}{sid}`.', '',
             'Any team member may approve or reject. To retry the trial, delete the branch '
             f'`{BRANCH_PREFIX}{sid}` and close this issue; to remove the shop, delete its registry entry.']
    return title, '\n'.join(lines)


# ---- GitHub: branches, PRs and issues through git and gh ---------------------------------------------
class TrialGitHub:
    """The trial's state lives on one branch per shop, ``shop-trial/<shop_id>``, holding the shop's evidence
    record with its ``trial`` section; the off-trial PR is opened from that branch."""

    def __init__(self, repo: str | None = None, run: Callable = subprocess.run, root: Path = ROOT):
        self.repo, self.run, self.root = repo, run, root

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return self.run(['git', *args], cwd=cwd or self.root, check=True, capture_output=True, text=True,
                        encoding='utf-8').stdout

    def gh(self, *args: str) -> str:
        cmd = ['gh', *args] + (['--repo', self.repo] if self.repo else [])
        return self.run(cmd, cwd=self.root, check=True, capture_output=True, text=True, encoding='utf-8').stdout

    def branches(self) -> dict[str, str]:
        out = self.git('ls-remote', '--heads', 'origin', BRANCH_PREFIX + '*')
        heads = {}
        for line in out.splitlines():
            sha, _, ref = line.partition('\t')
            sid = ref.removeprefix('refs/heads/' + BRANCH_PREFIX)
            if _ID.fullmatch(sid):
                heads[sid] = sha
        return heads

    def branch_trial(self, sid: str) -> dict:
        self.git('fetch', '-q', 'origin', f'refs/heads/{BRANCH_PREFIX}{sid}')
        record = json.loads(self.git('show', f'FETCH_HEAD:config/shop-admission/{sid}.json'))
        return record.get('trial') or {}

    def review_issues(self) -> list[dict]:
        return json.loads(self.gh('issue', 'list', '--label', 'shop-review', '--state', 'open', '--limit', '300',
                                  '--json', 'number,title,body') or '[]')

    def prs(self) -> list[dict]:
        out = json.loads(self.gh('pr', 'list', '--state', 'all', '--limit', '300',
                                 '--json', 'headRefName,headRefOid,state,url') or '[]')
        return [p for p in out if str(p.get('headRefName', '')).startswith(BRANCH_PREFIX)]

    def commit(self, sid: str, files: dict[str, str], message: str, *, from_main: bool, exists: bool) -> None:
        """Write ``files`` on the shop's branch: on top of the branch, or on fresh main for the PR."""
        branch = BRANCH_PREFIX + sid
        self.git('fetch', '-q', 'origin', 'main')
        base = 'origin/main'
        if exists and not from_main:
            self.git('fetch', '-q', 'origin', f'refs/heads/{branch}')
            base = 'FETCH_HEAD'
        tree = Path(tempfile.mkdtemp(prefix='shop-trial-'))
        self.git('worktree', 'add', '-q', '--detach', str(tree), base)
        try:
            for rel, text in files.items():
                (tree / rel).write_text(text, encoding='utf-8')
            self.git('add', '--', *files, cwd=tree)
            self.git('commit', '-q', '-m', message, cwd=tree)
            self.git('push', '-q', '--force', 'origin', f'HEAD:refs/heads/{branch}', cwd=tree)
        finally:
            self.git('worktree', 'remove', '--force', str(tree))

    def commit_branch(self, branch: str, files: dict[str, str], message: str) -> None:
        """One commit on fresh main, pushed to ``branch``."""
        self.git('fetch', '-q', 'origin', 'main')
        tree = Path(tempfile.mkdtemp(prefix='shop-admit-'))
        self.git('worktree', 'add', '-q', '--detach', str(tree), 'origin/main')
        try:
            for rel, text in files.items():
                (tree / rel).write_text(text, encoding='utf-8')
            self.git('add', '--', *files, cwd=tree)
            self.git('commit', '-q', '-m', message, cwd=tree)
            self.git('push', '-q', '--force', 'origin', f'HEAD:refs/heads/{branch}', cwd=tree)
        finally:
            self.git('worktree', 'remove', '--force', str(tree))

    def open_pr_from(self, branch: str, title: str, body: str) -> str:
        url = self.gh('pr', 'create', '--base', 'main', '--head', branch, '--title', title, '--body', body).strip()
        try:
            self.gh('workflow', 'run', 'ci.yml', '--ref', branch)
        except subprocess.CalledProcessError:
            print(f'::warning::CI could not be started on {branch}; start it from the Actions tab')
        return url

    def open_pr(self, sid: str, title: str, body: str) -> str:
        url = self.gh('pr', 'create', '--base', 'main', '--head', BRANCH_PREFIX + sid, '--title', title,
                      '--body', body).strip()
        try:
            self.gh('workflow', 'run', 'ci.yml', '--ref', BRANCH_PREFIX + sid)
        except subprocess.CalledProcessError:
            print(f'::warning::CI could not be started on {BRANCH_PREFIX}{sid}; start it from the Actions tab')
        return url

    def open_issue(self, title: str, body: str) -> str:
        return self.gh('issue', 'create', '--title', title, '--body', body, '--label', 'shop-review').strip()


# ---- the server, through Systems Manager -------------------------------------------------------------
class ServerError(RuntimeError):
    """The server could not be reached or the job failed to run: always reported, never silent."""


class ServerRunner:
    """Runs one read job on the demo server through SSM and brings its output back.

    In a GitHub job with ``id-token: write`` it asks GitHub for a fresh OIDC token every few minutes and
    lets the AWS CLI assume ``AWS_ROLE`` with it, so a long read never outlives its credentials. Elsewhere it
    uses the caller's AWS login (``AWS_PROFILE``). Output comes back in pieces under SSM's output limit."""

    def __init__(self, *, role: str | None = None, region: str = REGION, run: Callable = subprocess.run,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 environ: dict | None = None, poll_s: float = 30.0, opener: Callable = urllib.request.urlopen):
        self.environ = dict(os.environ if environ is None else environ)
        self.role = role or self.environ.get('AWS_ROLE') or DEFAULT_ROLE
        self.region, self.run, self.sleep, self.clock, self.poll_s, self.opener = \
            region, run, sleep, clock, poll_s, opener
        self._token_file: Path | None = None
        self._token_at = float('-inf')
        self._instance: str | None = None

    # credentials
    def _env(self) -> dict:
        env = dict(self.environ, AWS_REGION=self.region, AWS_DEFAULT_REGION=self.region, AWS_PAGER='')
        url, bearer = env.get('ACTIONS_ID_TOKEN_REQUEST_URL'), env.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN')
        if not (url and bearer):
            return env
        if self.clock() - self._token_at > 240:
            request = urllib.request.Request(url + '&audience=sts.amazonaws.com',
                                             headers={'Authorization': f'bearer {bearer}'})
            with self.opener(request, timeout=30) as answer:
                token = json.loads(answer.read().decode('utf-8'))['value']
            if self._token_file is None:
                fd, name = tempfile.mkstemp(prefix='oidc-')
                os.close(fd)
                self._token_file = Path(name)
            self._token_file.write_text(token, encoding='utf-8')
            self._token_at = self.clock()
        for name in ('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN', 'AWS_PROFILE'):
            env.pop(name, None)
        env.update(AWS_ROLE_ARN=self.role, AWS_WEB_IDENTITY_TOKEN_FILE=str(self._token_file),
                   AWS_ROLE_SESSION_NAME=f"server-read-{env.get('GITHUB_RUN_ID', 'local')}")
        return env

    def aws(self, *args: str) -> str:
        try:
            done = self.run(['aws', *args, '--region', self.region], check=True, capture_output=True, text=True,
                            env=self._env())
        except subprocess.CalledProcessError as exc:
            tail = (exc.stderr or '').strip().splitlines()[-1:] or ['']
            raise ServerError(f'aws {args[0]} {args[1]} failed: {tail[0][:300]}') from None
        except OSError as exc:
            raise ServerError(f'the AWS CLI could not run ({type(exc).__name__})') from None
        return (done.stdout or '').strip()

    def instance(self) -> str:
        if self._instance is None:
            out = self.aws('ec2', 'describe-instances', '--filters', f'Name=tag:Name,Values={INSTANCE_TAG}',
                           'Name=instance-state-name,Values=running', '--query',
                           'Reservations[0].Instances[0].InstanceId', '--output', 'text')
            if not out or out == 'None':
                raise ServerError('the demo server is not running (no running instance tagged techscout-demo)')
            self._instance = out
        return self._instance

    def remote(self, *args: str, wait_s: float = 300) -> str:
        """Run ``server-read.sh <args>`` on the server; its standard output. Raises ServerError."""
        script = SCRIPT.read_text(encoding='utf-8').replace('\r\n', '\n').rstrip('\n')
        commands = ["cat > /opt/techscout-read.sh <<'TECHSCOUT_EOF'", script, 'TECHSCOUT_EOF',
                    'bash /opt/techscout-read.sh ' + ' '.join(shlex.quote(a) for a in args)]
        fd, name = tempfile.mkstemp(prefix='ssm-', suffix='.json')
        os.close(fd)
        try:
            Path(name).write_text(json.dumps({'commands': commands, 'executionTimeout': ['600']}), encoding='utf-8')
            command = self.aws('ssm', 'send-command', '--instance-ids', self.instance(), '--document-name',
                               'AWS-RunShellScript', '--comment', f'techscout server read: {args[0]}',
                               '--parameters', f'file://{name}', '--query', 'Command.CommandId', '--output', 'text')
        finally:
            Path(name).unlink(missing_ok=True)
        give_up = self.clock() + wait_s
        while True:
            self.sleep(3)
            try:
                out = json.loads(self.aws('ssm', 'get-command-invocation', '--command-id', command,
                                          '--instance-id', self.instance(), '--output', 'json'))
            except ServerError:
                if self.clock() > give_up:
                    raise
                continue      # the invocation is not visible for a moment after sending
            if out.get('Status') not in ('Pending', 'InProgress', 'Delayed'):
                text = out.get('StandardOutputContent') or ''
                if out.get('Status') != 'Success':
                    raise ServerError(f"server-read.sh {args[0]}: {out.get('Status')} "
                                      f"(exit {out.get('ResponseCode')}): {text.strip()[-300:]}")
                return text
            if self.clock() > give_up:
                raise ServerError(f'server-read.sh {args[0]} did not finish in {int(wait_s)} s')

    def start(self, spec: dict, *, seconds: int) -> str:
        encoded = base64.b64encode(json.dumps(spec, separators=(',', ':')).encode('utf-8')).decode('ascii')
        if len(encoded) > SPEC_MAX:
            raise ServerError('the job spec is too large for one SSM command')
        job_id = f"{spec['job']}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
        out = self.remote('start', job_id, str(int(seconds)), encoded)
        print(f'server: {out.strip()}', file=sys.stderr)
        return job_id

    def status(self, job_id: str) -> tuple[str, int | None, int | None]:
        words = self.remote('status', job_id).split()
        if words[:1] == ['done'] and len(words) == 3:
            return 'done', int(words[1]), int(words[2])
        return (words[0] if words else 'none'), None, None

    def fetch(self, job_id: str, size: int, out_dir: Path) -> Path:
        pieces, n = [], 0
        while sum(len(p) for p in pieces) < size:
            chunk = base64.b64decode(self.remote('chunk', job_id, str(n)).strip())
            if not chunk:
                break
            pieces.append(chunk)
            n += 1
        data = b''.join(pieces)
        if len(data) != size:
            raise ServerError(f'the job output arrived incomplete ({len(data)} of {size} bytes)')
        out_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
            tar.extractall(out_dir, filter='data')
        return out_dir

    def wait(self, job_id: str, *, out_dir: Path, wait_s: float) -> int:
        """Wait for the job, bring back its output (``out/`` and ``job.log``) and return its exit code."""
        give_up = self.clock() + wait_s
        while True:
            state, code, size = self.status(job_id)
            if state == 'done':
                break
            if state != 'running':
                raise ServerError(f'job {job_id} is not on the server (state {state})')
            if self.clock() > give_up:
                try:
                    self.remote('stop', job_id)
                except ServerError:
                    pass
                raise ServerError(f'job {job_id} did not finish in {int(wait_s // 60)} min; it was stopped')
            self.sleep(self.poll_s)
        try:
            self.fetch(job_id, size or 0, out_dir)
        finally:
            try:
                self.remote('clean', job_id)
            except ServerError:
                pass
        log = out_dir / 'job.log'
        if log.is_file():
            print(f'---- server job {job_id} log (last lines) ----', file=sys.stderr)
            print('\n'.join(log.read_text(encoding='utf-8', errors='replace').splitlines()[-40:]), file=sys.stderr)
        return int(code if code is not None else 1)

    def run_job(self, spec: dict, *, seconds: int, out_dir: Path) -> int:
        job_id = self.start(spec, seconds=seconds)
        return self.wait(job_id, out_dir=out_dir, wait_s=seconds + 300)


# ---- the trial on GitHub ------------------------------------------------------------------------------
def _run_url() -> str:
    env = os.environ
    if env.get('GITHUB_RUN_ID'):
        return f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env.get('GITHUB_REPOSITORY', adm.REPO)}" \
               f"/actions/runs/{env['GITHUB_RUN_ID']}"
    return 'a manual run'


def _registry_text() -> str:
    return adm.REGISTRY_PATH.read_text(encoding='utf-8')


def run_trial(*, live: bool, only: str | None, skip: set[str], github: TrialGitHub, runner: ServerRunner | None,
              now: datetime, work: Path, store_factory: Callable | None = None) -> int:
    entries = adm.load_registry()
    branches = github.branches()
    trials = {}
    for e in entries:
        sid = e['shop_id']
        if e.get('trial') is not True:
            continue
        if sid in branches:
            trials[sid] = github.branch_trial(sid)
        else:
            trials[sid] = (adm.read_record(sid) or {}).get('trial') or {}
    busy = busy_shops(entries, github.review_issues(), github.prs(), branches, trials)
    step, steps = plan_trial(entries, trials, now=now, busy=busy, only=only, skip=skip)
    for s in steps:
        print(f'  {s.shop_id}: {s.kind} - {s.reason}')
    print(f'step: {step.kind} {step.shop_id or ""} - {step.reason}')
    if not live or step.kind == 'wait':
        return 0
    sid = step.shop_id
    entry = next(e for e in entries if e['shop_id'] == sid)
    record = adm.read_record(sid)
    if record is None:
        print(f'{sid}: no evidence record on main', file=sys.stderr)
        return 1
    trial = dict(trials.get(sid) or {})
    exists = sid in branches
    rel = f'config/shop-admission/{sid}.json'

    def save(message: str) -> None:
        record['trial'] = trial
        github.commit(sid, {rel: json.dumps(record, ensure_ascii=False, indent=1) + '\n'}, message,
                      from_main=False, exists=exists)

    if step.kind == 'open_pr':
        record['trial'] = trial
        title, body = pr_text(sid, entry, trial, _run_url())
        github.commit(sid, {rel: json.dumps(record, ensure_ascii=False, indent=1) + '\n',
                            'config/scout-shops.json': flip_trial(_registry_text(), sid)},
                      title, from_main=True, exists=exists)
        print(f'opened {github.open_pr(sid, title, body)}')
        return 0
    if step.kind == 'review_issue':
        title, body = issue_text(sid, entry, trial, step.reason, _run_url())
        trial['review_issue'] = github.open_issue(title, body)
        save(f'{sid}: trial sent to the team ({trial["review_issue"]})')
        print(f"opened {trial['review_issue']}")
        return 0

    window = trial_window(now)
    tries = dict(trial.get('tries') or {})
    if step.kind == 'first_read':
        from app.scout.catalog_store import CatalogStore, read_report
        store = (store_factory or CatalogStore.from_env)()
        run_id = store.begin(mode='catch-up', trigger='manual')
        out = work / 'first-read'
        seconds = int(min(window, FIRST_READ_MAX).total_seconds())
        try:
            code = runner.run_job(dict(job='first-read', shop=entry, run_id=run_id), seconds=seconds, out_dir=out)
        except ServerError:
            store.abandon(run_id, 'the server read did not finish (#532)')
            raise
        report_file, shop_file = out / 'out' / 'report.jsonl', out / 'out' / 'catalog' / f'{sid}.json'
        reports = [json.loads(line) for line in report_file.read_text(encoding='utf-8').splitlines()
                   if line.strip()] if report_file.is_file() else []
        report = next((r for r in reports if r.get('shop_id') == sid), None)
        if code != 0 or report is None or not shop_file.is_file():
            store.abandon(run_id, f'server job exit {code}, no report or catalogue file (#532)')
            print(f'{sid}: the server job ended with exit {code} and no catalogue file', file=sys.stderr)
            return 1
        rows = json.loads(shop_file.read_text(encoding='utf-8')).get('rows') or []
        if report.get('status') == 'ok':
            parsed, errors = read_report(report_file)
            print(json.dumps(store.publish(shop_file.parent, report=parsed, report_errors=errors, run_id=run_id)))
        else:
            store.abandon(run_id, f"first read ended {report.get('status')} (#532)")
        result = adm.first_read_check(report, rows)
        result.update(catalog_run=run_id, read_from='aws-demo')
        trial['first_read'] = result
        if report.get('status') not in NOT_A_TRY:
            tries['first_read'] = int(tries.get('first_read') or 0) + 1
        trial['tries'] = tries
        save(f"{sid}: first full read on the demo server: {result['reason']}")
        print(json.dumps(dict(shop_id=sid, **result)))
        return 0
    if step.kind == 'spot_check':
        out = work / 'spot-check'
        seconds = int(min(window, SPOT_MAX).total_seconds())
        code = runner.run_job(dict(job='spot-check', shop=entry, pages=adm.SPOT_PAGES), seconds=seconds,
                              out_dir=out)
        spot_file = out / 'out' / 'spot.json'
        if code != 0 or not spot_file.is_file():
            print(f'{sid}: the server spot-check ended with exit {code} and no result', file=sys.stderr)
            return 1
        result = json.loads(spot_file.read_text(encoding='utf-8'))
        verdict = adm.spot_verdict(spot_results(result))   # re-derived, never the job's own flag
        result.update(passed=verdict['passed'], compared=verdict['compared'], matched=verdict['matched'],
                      reason=verdict['reason'], read_from='aws-demo')
        trial['spot_check'] = result
        tries['spot_check'] = int(tries.get('spot_check') or 0) + 1
        trial['tries'] = tries
        save(f"{sid}: spot-check on the demo server: {verdict['reason']}")
        print(json.dumps(dict(shop_id=sid, **{k: v for k, v in result.items() if k != 'results'})))
        return 0
    return 0


# ---- catalogue jobs: the nightly step and any named shops ---------------------------------------------
def catalogue_spec(entries: list[dict], ids: list[str], *, run_id: str, mode: str = 'daily',
                   max_pages: int | None = None, shopify_listing: bool = True, first_read: bool = False) -> dict:
    """The spec of a ``catalogue`` server job for registry shops (enabled, a readable platform). Unknown,
    disabled or repeated ids are refused, so only directory shops are ever read. ``first_read`` (catch-up mode
    only, #538): a new pass reads only the pages never read."""
    from app.scout.catalog_refresh import MODES
    if mode not in MODES or not _RUN.fullmatch(run_id or '') or not ids or len(set(ids)) != len(ids):
        raise ValueError('bad catalogue job')
    if max_pages is not None and not 1 <= max_pages <= 100_000:
        raise ValueError('bad max_pages')
    if first_read and mode != 'catch-up':
        raise ValueError('first_read is a catch-up pass')
    known = {e.get('shop_id'): e for e in entries if e.get('enabled', True) is not False
             and e.get('platform') in ('shopify', 'woocommerce', 'html', 'merchant_feed')}
    missing = [i for i in ids if i not in known]
    if missing:
        raise ValueError(f"not enabled registry shops: {', '.join(map(str, missing))[:200]}")
    spec = dict(job='catalogue', shops=[known[i] for i in ids], run_id=run_id, mode=mode, max_pages=max_pages,
                shopify_listing=bool(shopify_listing), start_from_published=True)
    if first_read:
        spec['first_read'] = True
    return spec


def blocked_shops(entries: list[dict]) -> list[dict]:
    return [e for e in entries if e.get('github_blocked') is True and e.get('enabled', True) is not False]


def merge_nightly(out_dir: Path, catalog_dir: Path, report_path: Path, allowed: set[str]) -> list[str]:
    """Put the server's shop files and report lines into the nightly run. Everything is checked first;
    a bad file changes nothing. Returns the merged shop ids."""
    from app.scout.catalog_store import read_shop_file
    lines = []
    report_file = out_dir / 'out' / 'report.jsonl'
    if report_file.is_file():
        for line in report_file.read_text(encoding='utf-8').splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get('shop_id') in allowed:
                    lines.append(row)
    files = {}
    for row in lines:
        path = out_dir / 'out' / 'catalog' / f"{row['shop_id']}.json"
        if path.is_file():
            shop_file = read_shop_file(path)        # raises on a file that is not a catalogue file
            if shop_file.shop_id != row['shop_id']:
                raise ValueError(f"{path.name} holds {shop_file.shop_id}")
            files[row['shop_id']] = path.read_bytes()
    merged = {row['shop_id'] for row in lines}
    if not merged:
        return []
    kept = []
    if report_path.is_file():
        for line in report_path.read_text(encoding='utf-8').splitlines():
            try:
                sid = json.loads(line).get('shop_id') if line.strip().startswith('{') else None
            except ValueError:
                sid = None
            if sid not in merged:
                kept.append(line)
    for sid, body in files.items():
        (catalog_dir / f'{sid}.json').write_bytes(body)
    report_path.write_text('\n'.join(kept + [json.dumps(dict(r, read_from='aws-demo'), ensure_ascii=False)
                                             for r in lines]) + '\n', encoding='utf-8')
    return sorted(merged)


# ---- discovery's candidate reads ------------------------------------------------------------------------
class ServerCollector:
    """Discovery's admission ``collect`` for one candidate at a time, run on the demo server. If the server
    cannot be used, the remaining candidates get an ``incomplete`` record (collected again next round)."""

    def __init__(self, runner: ServerRunner, round_id: str, *, work: Path):
        self.runner, self.round_id, self.work, self.down = runner, round_id, work, None

    def _nothing_read(self, shop_id, origin, name, provenance, provenance_url, provenance_key) -> dict:
        record = dict(contract=adm.CONTRACT_VERSION, shop_id=shop_id, name=name, origin=origin.rstrip('/'),
                      provenance=provenance, provenance_key=provenance_key, provenance_url=provenance_url,
                      checked_at=adm.utc_now(), site_title='', pages=[], detected={},
                      robots=dict(listing_url=None, listing_allowed=None, disallow_all=None),
                      evidence=dict(lebanese=[], currency=[], delivery=[], marketplace=[]),
                      products=dict(source=None, counted=0, in_categories=0,
                                    by_category={c: 0 for c in adm.CATEGORIES}, unpriced_in_categories=0,
                                    complete=False, items=[], sample=[], readable_sample=0, listing_pages=0),
                      errors=[f'server: {self.down}'],
                      incomplete=f'the demo server could not read it ({self.down}); collect again later')
        return record

    def collect(self, shop_id: str, origin: str, *, name: str, provenance: str, provenance_url: str | None = None,
                provenance_key: str | None = None) -> dict:
        args = (shop_id, origin, name, provenance, provenance_url, provenance_key)
        if self.down:
            return self._nothing_read(*args)
        out = self.work / shop_id
        spec = dict(job='collect', round_id=self.round_id,
                    candidate=dict(shop_id=shop_id, origin=origin, host=adm.bare_host(origin), name=name[:120],
                                   provenance=provenance[:400], provenance_url=(provenance_url or '')[:400] or None,
                                   provenance_key=provenance_key))
        try:
            code = self.runner.run_job(spec, seconds=int(COLLECT_MAX.total_seconds()), out_dir=out)
            path = out / 'out' / 'record.json'
            if code != 0 or not path.is_file():
                raise ServerError(f'the collect job ended with exit {code}')
            return json.loads(path.read_text(encoding='utf-8'))
        except ServerError as exc:
            self.down = str(exc)[:200]
            print(f'::warning::discovery: server reads stopped for this round: {self.down}')
            return self._nothing_read(*args)


# ---- CI's live re-read and admission of GitHub-blocked shops -------------------------------------------
def slim_record(record: dict) -> dict:
    """What ``reverify`` reads: the quotes and their pages, and the products CI would sample (picked here with
    the same seeded choice, so the server re-reads exactly the pages GitHub would have)."""
    import random
    ev = record.get('evidence') or {}
    items = [i for i in ((record.get('products') or {}).get('items') or []) if isinstance(i, dict) and i.get('url')]
    sample = random.Random(str(record.get('shop_id'))).sample(items, min(adm.REVERIFY_ITEMS, len(items)))
    origin = str(record.get('origin') or '')

    def own(url) -> bool:     # the record comes from a PR: the server reads only the shop's own pages
        return isinstance(url, str) and url.startswith('https://') and adm.same_site(url, origin)
    return dict(shop_id=record.get('shop_id'), name=record.get('name'), origin=origin,
                evidence={g: [dict(url=i.get('url'), where=i.get('where'), quote=i.get('quote'))
                              for i in ev.get(g) or [] if i.get('where') == 'url' or own(i.get('url'))]
                          for g in ('lebanese', 'currency', 'delivery')},
                products=dict(items=[dict(url=i['url'], title=i.get('title')) for i in sample if own(i['url'])]))


def foreign_pages(record: dict) -> list[str]:
    """Quoted pages or sampled products that are not on the shop's own site: not read, a problem."""
    slim = slim_record(record)
    kept = {i['url'] for g in slim['evidence'].values() for i in g} | {i['url'] for i in slim['products']['items']}
    ev = record.get('evidence') or {}
    urls = {i.get('url') for g in ('lebanese', 'currency', 'delivery') for i in ev.get(g) or []
            if i.get('where') != 'url'}
    import random
    items = [i for i in ((record.get('products') or {}).get('items') or []) if isinstance(i, dict) and i.get('url')]
    urls |= {i['url'] for i in random.Random(str(record.get('shop_id'))).sample(items, min(adm.REVERIFY_ITEMS,
                                                                                         len(items)))}
    return [f'{adm._safe(u, 120)} is not on the shop\'s own site; not read' for u in sorted(map(str, urls - kept))]


def ci_reverify(record: dict, *, runner=None, now: datetime | None = None) -> list[str]:
    """CI's ``--live`` re-read of a GitHub-blocked shop, run on the demo server (#532). Every way it cannot
    run is a problem, so the check fails rather than passing unread."""
    now = now or datetime.now(timezone.utc)
    reason = guard(now, frozen=FROZEN.exists(), switch=os.environ.get(SWITCH_ENV), locked=False)
    if reason:
        return [f'GitHub-blocked shop: its live re-read runs on the demo server, which is not reading now '
                f'({reason}); re-run this check in Beirut night hours (22:00-06:00)']
    out = ROOT / 'var' / 'server-reads' / f"reverify-{record.get('shop_id')}"
    try:
        code = (runner or ServerRunner()).run_job(dict(job='reverify', record=slim_record(record)),
                                                  seconds=int(REVERIFY_MAX.total_seconds()), out_dir=out)
    except ServerError as exc:
        return [f'GitHub-blocked shop: the demo server could not re-read it ({str(exc)[:200]})']
    path = out / 'out' / 'reverify.json'
    if code == 3:
        return ['GitHub-blocked shop: an evaluation lock is active; nothing was re-read']
    if code != 0 or not path.is_file():
        return [f'GitHub-blocked shop: the server re-read ended with exit {code} and no result']
    problems = json.loads(path.read_text(encoding='utf-8')).get('problems')
    if not isinstance(problems, list):
        return ['GitHub-blocked shop: the server re-read returned no problem list']
    return foreign_pages(record) + [f'{adm._safe(p, 300)} (read from the demo server)' for p in problems]


# ---- the main-side re-read and the PR check that waits for it ------------------------------------------
def ci_reread(head: str, base: str, *, show: Callable[[str, str], str | None],
              reverify: Callable[[dict], list[str]] = ci_reverify) -> dict[str, list[str]]:
    """Main side (``admission-server.yml``): the GitHub-blocked shops a commit adds or re-enables, each with
    the problems of its server re-read. The commit's files are read as data; none of its code runs."""
    before = json.loads(show(base, 'config/scout-shops.json') or '{"shops": []}')['shops']
    after = json.loads(show(head, 'config/scout-shops.json') or '{"shops": []}')['shops']
    out = {}
    for sid in adm.blocked_additions(before, after):
        if not _ID.fullmatch(str(sid)):
            out[str(sid)[:60]] = ['not a valid shop id']
            continue
        text = show(head, f'config/shop-admission/{sid}.json')
        out[sid] = ['no evidence record'] if text is None else reverify(json.loads(text))
    return out


def status_of(results: dict[str, list[str]]) -> tuple[str, str]:
    """The commit status (state, description of at most 140 characters) for the re-read's results."""
    bad = {sid: p for sid, p in results.items() if p}
    if not results:
        return 'success', 'no GitHub-blocked shop is added'
    if not bad:
        return 'success', f"re-read on the demo server: {', '.join(sorted(results))[:90]}"
    sid, problems = sorted(bad.items())[0]
    return 'failure', f'{sid}: {problems[0]}'[:140]


class MainSideCheck:
    """PR side of ``shop-admission`` for a GitHub-blocked shop. It holds no AWS token: it dispatches
    ``admission-server.yml`` on main for the PR's head commit, then waits for that run's commit status, which
    must come from that workflow, run from main by dispatch."""

    def __init__(self, head: str, base: str | None, *, repo: str, gh: Callable[..., str],
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 sleep: Callable[[float], None] = time.sleep, wait: timedelta = SERVER_CHECK_WAIT,
                 poll_s: float = 30.0):
        if not _SHA.fullmatch(head) or (base and not _SHA.fullmatch(base)):
            raise ValueError('head and base must be full commit ids')
        self.head, self.base, self.repo, self.gh = head, base or '', repo, gh
        self.clock, self.sleep, self.wait, self.poll_s = clock, sleep, wait, poll_s
        self.result: list[str] | None = None

    def __call__(self, record: dict) -> list[str]:
        if self.result is not None:
            return []           # one run checks every blocked shop; its verdict is reported once
        self.result = self._run()
        return self.result

    def _trusted(self, target_url: str) -> bool:
        m = re.search(r'/actions/runs/(\d+)', target_url or '')
        if not m:
            return False
        run = json.loads(self.gh('api', f'repos/{self.repo}/actions/runs/{m.group(1)}'))
        return (str(run.get('path', '')).endswith(f'.github/workflows/{SERVER_CHECK_WORKFLOW}')
                and run.get('head_branch') == 'main' and run.get('event') == 'workflow_dispatch')

    def _run(self) -> list[str]:
        started = self.clock()
        self.gh('workflow', 'run', SERVER_CHECK_WORKFLOW, '--repo', self.repo, '--ref', 'main',
                '-f', f'head_sha={self.head}', '-f', f'base_sha={self.base}')
        print(f'shop-admission: started {SERVER_CHECK_WORKFLOW} on main for {self.head[:12]}; waiting for its '
              f'"{STATUS_CONTEXT}" status', file=sys.stderr)
        while self.clock() - started < self.wait:
            self.sleep(self.poll_s)
            statuses = json.loads(self.gh('api', f'repos/{self.repo}/commits/{self.head}/statuses?per_page=100')
                                  or '[]')
            for st in statuses:     # newest first
                when = _when(st.get('created_at'))
                if st.get('context') != STATUS_CONTEXT or when is None or when < started - timedelta(seconds=60):
                    continue
                if st.get('state') == 'pending':
                    break
                if not self._trusted(st.get('target_url', '')):
                    continue
                if st.get('state') == 'success':
                    return []
                return [f"the re-read on the demo server failed: {st.get('description')} ({st.get('target_url')})"]
        return [f'the re-read on the demo server did not report within {int(self.wait.total_seconds() // 60)} '
                f'min; see the "{SERVER_CHECK_WORKFLOW}" runs, then re-run this check']


def admit_line(line: str, record: dict) -> str:
    """A GitHub-blocked shop's registry line, re-enabled on trial with the platform and currency the
    collector detected; every other field is kept."""
    head, body = line[:len(line) - len(line.lstrip())], line.strip()
    comma = body.endswith(',')
    entry = json.loads(body.rstrip(','))
    detected = record.get('detected') or {}
    entry.pop('enabled', None)
    entry['trial'] = True
    if detected.get('platform') in shop_dir.PLATFORMS and detected.get('platform') not in ('blocked', 'unknown'):
        entry['platform'] = detected['platform']
    if detected.get('currency') in ('USD', 'LBP'):
        entry['currency'] = detected['currency']
    return head + json.dumps(entry, ensure_ascii=False) + (',' if comma else '')


def run_admit(sid: str, *, live: bool, github, runner, work: Path) -> int:
    """Collect a GitHub-blocked shop's admission evidence on the demo server, decide it on GitHub, and open
    the PR that re-enables it on trial (CI re-reads it through the server), or a shop-review issue."""
    registry = adm.load_registry()
    entry = next((e for e in registry if e['shop_id'] == sid), None)
    if entry is None or entry.get('github_blocked') is not True:
        print(f'{sid}: not in the directory with "github_blocked": true', file=sys.stderr)
        return 2
    if not live:
        print(f"{sid}: a live run collects {entry['origin']} on the demo server, decides, and opens a PR or an issue")
        return 0
    today = datetime.now(timezone.utc).date().isoformat()
    collector = ServerCollector(runner, f'admit-{today}', work=work)
    record = collector.collect(sid, entry['origin'], name=entry.get('name') or sid,
                               provenance=f're-collected on the demo server {today} (#532)',
                               provenance_key=entry.get('provenance'))
    if collector.down:
        print(f'{sid}: {collector.down}', file=sys.stderr)
        return 1
    phones = adm.registry_phones(registry)
    verdict = adm.decide(record, registry=registry, blocked=adm.load_blocked(), eval_text=adm.evaluation_text(),
                         self_entry=True, known_phones={k: v for k, v in phones.items() if k != sid})
    record['decision'] = verdict
    print(json.dumps(dict(shop_id=sid, passed=verdict['passed'], failed=verdict['failed'],
                          unclear=verdict['unclear'])))
    if record.get('incomplete'):
        print(f"{sid}: incomplete ({record['incomplete']}); run again later", file=sys.stderr)
        return 1
    if not verdict['passed']:
        title, body = adm.review_issue(record, verdict)
        print(f"opened {github.open_issue(title, body + chr(10) * 2 + 'Collected on the demo server (#532).')}")
        return 0
    lines = _registry_text().split('\n')
    hits = [i for i, line in enumerate(lines) if f'"shop_id": "{sid}"' in line]
    if len(hits) != 1:
        raise ValueError(f'{sid}: expected one registry line')
    lines[hits[0]] = admit_line(lines[hits[0]], record)
    new_text = '\n'.join(lines)
    json.loads(new_text)
    title = f'Admit {sid} on trial, read from the demo server (#532)'
    body = '\n'.join([
        f"Part of #310 and #532. Re-enables **{sid}** ({entry['origin']}) on trial. GitHub's runners can't read "
        'this shop, so its admission evidence was collected on the AWS demo server, and the required '
        '`shop-admission` check re-reads the quoted pages and sampled products there too, in Beirut night hours '
        'only (re-run CI then if it says the server is not reading).', '',
        f"- Contract {record.get('contract')}: passed every check; priced products by category: "
        f"{(record.get('products') or {}).get('by_category')}.",
        '- Every request was booked in the shared ledger with the standard per-shop limits and robots.txt.',
        '- Before merging: check the counted products by eye (#509).',
        f'- Opened by the Shop trial workflow (admit): {_run_url()}'])
    github.commit_branch(ADMIT_PREFIX + sid, {f'config/shop-admission/{sid}.json':
                                              json.dumps(record, ensure_ascii=False, indent=1) + '\n',
                                              'config/scout-shops.json': new_text}, title)
    print(f'opened {github.open_pr_from(ADMIT_PREFIX + sid, title, body)}')
    return 0


# ---- the Shopify /products.json probe -------------------------------------------------------------------
def probe_shopify(shops: list, *, booker, web_factory: Callable | None = None, threads: bool = True) -> list[dict]:
    """Does Shopify throttle this address on ``/products.json``? The catalogue's own pace: one shop at a time,
    pages 1-2, 2 s apart; then every shop at once, pages 3-5, 2 s apart per shop (what a nightly run with several
    Shopify shops does). About five requests per shop, booked and read through SafeWeb. One record per request
    (status, Retry-After; never page bodies) and one per page outcome."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import httpx2
    from app.scout.storefronts import Shopify
    from app.scout.web import FetchError, SafeWeb
    records: list[dict] = []
    lock = threading.Lock()
    phase = threading.local()

    def add(entry):
        with lock:
            records.append(entry)

    class Recording(httpx2.BaseTransport):
        def __init__(self, inner):
            self.inner = inner

        def handle_request(self, request):
            started = time.monotonic()
            entry = dict(kind='request', phase=getattr(phase, 'name', None), host=request.url.host,
                         path=request.url.raw_path.decode('ascii', 'replace')[:80])
            try:
                response = self.inner.handle_request(request)
            except Exception as exc:  # noqa: BLE001 - recorded, then raised as before
                add(dict(entry, status=type(exc).__name__, ms=round((time.monotonic() - started) * 1000)))
                raise
            add(dict(entry, status=response.status_code, ms=round((time.monotonic() - started) * 1000),
                     retry_after=(response.headers.get('retry-after') or '')[:20] or None))
            return response

        def close(self):
            self.inner.close()

    class RecordingWeb(SafeWeb):
        def _client(self, address):
            return Recording(super()._client(address))

    web = (web_factory or (lambda: RecordingWeb(min_interval_s=2.0, per_host_cap=20, run_cap=100,
                                                max_bytes=40 * 1024 * 1024, booker=booker)))()

    def page(shop, step, page_no):
        phase.name = step
        try:
            raw = Shopify(web, shop).catalog_page(page_no)
            outcome = f'ok ({len(raw)} products)'
        except FetchError as exc:
            asked = getattr(exc, 'retry_after', None)
            outcome = exc.code + (f' (Retry-After {asked:g} s)' if asked else '')
        add(dict(kind='outcome', shop=shop.shop_id, phase=step, page=page_no, outcome=outcome))

    for shop in shops:
        for page_no in (1, 2):
            page(shop, 'serial', page_no)

    def parallel(shop):
        for page_no in (3, 4, 5):
            page(shop, 'parallel', page_no)
    if threads:
        with ThreadPoolExecutor(max_workers=len(shops)) as pool:
            list(pool.map(parallel, shops))
    else:
        for shop in shops:
            parallel(shop)
    return records


def probe_summary(records: list[dict]) -> str:
    outcomes = [r for r in records if r.get('kind') == 'outcome']
    refused = [r for r in outcomes if not str(r['outcome']).startswith('ok')]
    statuses: dict[str, int] = {}
    for r in records:
        if r.get('kind') == 'request':
            statuses[str(r.get('status'))] = statuses.get(str(r.get('status')), 0) + 1
    verdict = ('not throttled: every /products.json page was served' if outcomes and not refused else
               f'throttled or refused: {len(refused)} of {len(outcomes)} pages')
    lines = [f'Shopify /products.json from the demo server: {verdict}',
             'HTTP statuses: ' + (', '.join(f'{k} x{v}' for k, v in sorted(statuses.items())) or 'none'),
             '', '| Shop | Phase | Page | Outcome |', '|---|---|---:|---|']
    lines += [f"| {r['shop']} | {r['phase']} | {r['page']} | {r['outcome']} |" for r in outcomes]
    return '\n'.join(lines)


# ---- inside the demo image on the server ----------------------------------------------------------------
def shop_from_entry(entry: dict):
    shop = shop_dir.Shop(**{k: v for k, v in entry.items() if k in shop_dir.Shop.__dataclass_fields__})
    if not _ID.fullmatch(shop.shop_id) or not shop.origin.startswith('https://') or shop.origin.endswith('/') \
            or shop.platform not in shop_dir.PLATFORMS:
        raise ValueError('bad shop entry')
    return shop


def _newest_rows(store, sid: str) -> tuple[str | None, bytes | None]:
    newest = store._newest()
    if sid not in newest:
        return None, None
    snaps = store.snapshots(run_id=newest[sid], shop_id=sid, with_data=True)
    return (newest[sid], snaps[0].body) if snaps else (None, None)


def job_main(encoded: str, *, out: Path | None = None) -> int:
    from app.scout.catalog import active_eval_lock, open_ledger
    from app.scout.catalog_refresh import LedgerBooking, catalogue_web, refresh_all
    from app.scout.catalog_store import CatalogStore
    from app.scout.web import SafeWeb
    spec = json.loads(base64.b64decode(encoded, validate=True))
    out = out or ROOT / 'var' / 'out'
    out.mkdir(parents=True, exist_ok=True)
    try:
        lock = active_eval_lock()
    except Exception as exc:  # noqa: BLE001 - never print connection details
        print(f'server read: the evaluation lock could not be checked ({type(exc).__name__})', file=sys.stderr)
        return 2
    if lock:
        print(f"server read: evaluation lock #{lock['issue']} is active; nothing is read", file=sys.stderr)
        return 3
    kind = spec.get('job')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')

    if kind in ('first-read', 'nightly', 'catalogue'):
        shops = [shop_from_entry(e) for e in (spec['shops'] if kind != 'first-read' else [spec['shop']])]
        run_id = str(spec.get('run_id') or '')
        if not _RUN.fullmatch(run_id):
            raise ValueError('bad run id')
        mode = {'first-read': 'catch-up', 'nightly': 'daily'}.get(kind) or spec.get('mode')
        max_pages = spec.get('max_pages') if kind == 'catalogue' else None
        if mode not in ('daily', 'catch-up') or (max_pages is not None and not isinstance(max_pages, int)):
            raise ValueError('bad catalogue job')
        catalog = out / 'catalog'
        catalog.mkdir(exist_ok=True)
        if kind == 'nightly' or (kind == 'catalogue' and spec.get('start_from_published', True)):
            # planning starts from each shop's last published file (daily changes, an unfinished pass)
            store = CatalogStore.from_env()
            try:
                for shop in shops:
                    _, body = _newest_rows(store, shop.shop_id)
                    if body:
                        (catalog / f'{shop.shop_id}.json').write_bytes(body)
            finally:
                store.engine.dispose()
        booking = LedgerBooking(open_ledger(), run_id, shops, catch_up=mode == 'catch-up',
                                lock_check=active_eval_lock)
        lines = []

        def emit(report):
            lines.append({**report, **booking.finish(report['shop_id'])})
            print(json.dumps(lines[-1], ensure_ascii=False), file=sys.stderr, flush=True)
        try:
            refresh_all(catalogue_web(booker=booking), shops, cache_dir=catalog, mode=mode, emit=emit,
                        max_pages=max_pages, shopify_listing=spec.get('shopify_listing', True) is not False,
                        first_read=mode == 'catch-up' and spec.get('first_read') is True)
        finally:
            booking.close()
            (out / 'report.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in lines),
                                              encoding='utf-8')
        return 0
    if kind == 'spot-check':
        shop = shop_from_entry(spec['shop'])
        pages = max(adm.SPOT_MIN_COMPARED, int(spec.get('pages') or adm.SPOT_PAGES))
        store = CatalogStore.from_env()
        try:
            run_id, body = _newest_rows(store, shop.shop_id)
        finally:
            store.engine.dispose()
        if body is None:
            print(f'server read: {shop.shop_id} has no published catalogue to spot-check', file=sys.stderr)
            return 1
        rows = json.loads(body).get('rows') or []
        booking = LedgerBooking(open_ledger(), f'trial-spot-{stamp}', [shop], catch_up=True,
                                lock_check=active_eval_lock)
        try:
            web = SafeWeb(min_interval_s=3.0, per_host_cap=pages * 3, run_cap=pages * 3, booker=booking)
            result = adm.spot_check(web, shop, rows, pages=pages)
        finally:
            booking.close()
        result['catalog_run'] = run_id
        (out / 'spot.json').write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
        print(result['reason'], file=sys.stderr)
        return 0
    if kind == 'reverify':
        record = spec['record']
        if not _ID.fullmatch(str(record.get('shop_id'))) or not str(record.get('origin', '')).startswith('https://'):
            raise ValueError('bad record')
        shop = SimpleNamespace(shop_id=record['shop_id'], origin=record['origin'])
        booking = LedgerBooking(open_ledger(), f'admission-ci-{stamp}', [shop], catch_up=True,
                                lock_check=active_eval_lock)
        try:
            web = SafeWeb(min_interval_s=2.0, per_host_cap=60, run_cap=1000, max_bytes=adm.COLLECT_MAX_BYTES,
                          booker=booking)
            problems = adm.reverify(record, web)
        finally:
            booking.close()
        (out / 'reverify.json').write_text(json.dumps(dict(problems=problems), ensure_ascii=False), encoding='utf-8')
        print(f'{len(problems)} problem(s)', file=sys.stderr)
        return 0
    if kind == 'shopify-probe':
        shops = [shop_from_entry(e) for e in spec['shops']]
        if not 1 <= len(shops) <= PROBE_SHOPS or any(s.platform != 'shopify' for s in shops):
            raise ValueError('bad probe')
        booking = LedgerBooking(open_ledger(), f'probe-532-{stamp}', shops, catch_up=False,
                                lock_check=active_eval_lock)
        try:
            records = probe_shopify(shops, booker=booking)
        finally:
            booking.close()
        (out / 'probe.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records),
                                         encoding='utf-8')
        print(probe_summary(records), file=sys.stderr)
        return 0
    if kind == 'collect':
        from app.scout import discovery
        cand = spec['candidate']
        if not _ID.fullmatch(str(cand.get('shop_id'))) or not str(cand.get('origin', '')).startswith('https://'):
            raise ValueError('bad candidate')
        round_id = str(spec.get('round_id') or stamp)
        if not _RUN.fullmatch(round_id):
            raise ValueError('bad round id')
        web = discovery.shop_web([SimpleNamespace(host=adm.bare_host(cand['origin']), origin=cand['origin'])],
                                 round_id)
        record = adm.Collector(web).collect(cand['shop_id'], cand['origin'], name=cand['name'],
                                            provenance=cand['provenance'], provenance_url=cand.get('provenance_url'),
                                            provenance_key=cand.get('provenance_key'))
        (out / 'record.json').write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
        return 0
    raise ValueError(f'unknown job {kind!r}')


# ---- command line ----------------------------------------------------------------------------------------
USAGE = __doc__.split('GitHub side:')[1]


def main(argv: list[str]) -> int:
    args = list(argv)
    cmd = args.pop(0) if args else ''
    now = datetime.now(timezone.utc)
    if cmd == 'job' and len(args) == 1:
        return job_main(args[0])
    if cmd == 'guard' and not args:
        reason = current_guard(now)
        print(reason or f'server reads may run now ({beirut(now):%H:%M} Beirut, {night_left(now)} of night left)')
        return NOT_NOW if reason else 0
    if cmd == 'trial':
        live = '--live' in args
        args = [a for a in args if a != '--live']
        only = adm._opt(args, '--shop') or None
        skip = {s.strip() for s in (adm._opt(args, '--skip') or '').split(',') if s.strip()}
        if args:
            print(USAGE, file=sys.stderr)
            return 2
        if live:
            reason = current_guard(now)
            if reason:
                print(f'not now: {reason}')
                return NOT_NOW
        work = ROOT / 'var' / 'server-reads'
        return run_trial(live=live, only=only, skip=skip, github=TrialGitHub(os.environ.get('GITHUB_REPOSITORY')),
                         runner=ServerRunner() if live else None, now=now, work=work)
    if cmd == 'admit' and args:
        sid = args.pop(0)
        live = '--live' in args
        args = [a for a in args if a != '--live']
        if args or not _ID.fullmatch(sid):
            print(USAGE, file=sys.stderr)
            return 2
        if live:
            reason = current_guard(now)
            if reason:
                print(f'not now: {reason}')
                return NOT_NOW
        return run_admit(sid, live=live, github=TrialGitHub(os.environ.get('GITHUB_REPOSITORY')),
                         runner=ServerRunner() if live else None, work=ROOT / 'var' / 'server-reads' / 'admit')
    if cmd == 'ci-reread':
        head, base = adm._opt(args, '--head'), adm._opt(args, '--base') or ''
        if args or not head or not _SHA.fullmatch(head) or (base and not _SHA.fullmatch(base)):
            print(USAGE, file=sys.stderr)
            return 2
        env = os.environ
        if env.get('GITHUB_REF', 'refs/heads/main') != 'refs/heads/main':
            print('ci-reread runs only from main', file=sys.stderr)
            return 2
        gh = TrialGitHub(env.get('GITHUB_REPOSITORY'))
        gh.git('fetch', '-q', 'origin', head)
        base_ref = base or 'origin/main'
        if base:
            gh.git('fetch', '-q', 'origin', base)

        def show(ref, path):
            done = subprocess.run(['git', 'show', f'{ref}:{path}'], cwd=ROOT, capture_output=True, text=True,
                                  encoding='utf-8')
            return done.stdout if done.returncode == 0 else None
        repo = env.get('GITHUB_REPOSITORY') or adm.REPO

        def post(state, description):
            gh.run(['gh', 'api', '-X', 'POST', f'repos/{repo}/statuses/{head}', '-f', f'state={state}',
                    '-f', f'context={STATUS_CONTEXT}', '-f', f'description={description}',
                    '-f', f'target_url={_run_url()}'], check=True, capture_output=True, text=True)
        post('pending', 're-reading GitHub-blocked shops on the demo server')
        try:
            results = ci_reread(head, base_ref, show=show)
        except Exception as exc:  # noqa: BLE001 - always leave a final status
            post('error', f'the re-read could not run ({type(exc).__name__})')
            raise
        state, description = status_of(results)
        post(state, description)
        for sid, problems in sorted(results.items()):
            print(f'{sid}: ' + ('ok' if not problems else '; '.join(problems)))
        print(f'{STATUS_CONTEXT}: {state} - {description}')
        return 0
    if cmd == 'catalogue-start':
        run_id, mode = adm._opt(args, '--run'), adm._opt(args, '--mode') or 'daily'
        ids = [i.strip() for i in (adm._opt(args, '--shops') or '').split(',') if i.strip()]
        hours, pages = adm._opt(args, '--hours'), adm._opt(args, '--max-pages')
        product_reads = '--product-reads' in args
        args = [a for a in args if a != '--product-reads']
        try:
            if args or not run_id:
                raise ValueError('bad arguments')
            spec = catalogue_spec(adm.load_registry(), ids, run_id=run_id, mode=mode,
                                  max_pages=int(pages) if pages else None, shopify_listing=not product_reads)
            limit = timedelta(hours=float(hours)) if hours else CATALOGUE_MAX
            if not timedelta(minutes=5) <= limit <= CATALOGUE_MAX:
                raise ValueError('--hours must be between 0.1 and 4')
        except ValueError as exc:
            print(f'{exc}\n{USAGE}', file=sys.stderr)
            return 2
        reason = current_guard(now)
        if reason:
            print(f'not now: {reason}', file=sys.stderr)
            return NOT_NOW
        print(ServerRunner().start(spec, seconds=int(min(night_left(now), limit).total_seconds())))
        return 0
    if cmd == 'catalogue-collect' and args:
        job_id = args.pop(0)
        ids = {i.strip() for i in (adm._opt(args, '--shops') or '').split(',') if i.strip()}
        catalog, report = adm._opt(args, '--catalog'), adm._opt(args, '--report')
        wait_min = int(adm._opt(args, '--wait-minutes') or '60')
        if args or not ids or not catalog or not report or not _RUN.fullmatch(job_id):
            print(USAGE, file=sys.stderr)
            return 2
        out = ROOT / 'var' / 'server-reads' / 'catalogue'
        code = ServerRunner().wait(job_id, out_dir=out, wait_s=wait_min * 60)
        if code != 0:
            print(f'::error::the server read ended with exit {code}; nothing from it is used')
            return 1
        merged = merge_nightly(out, Path(catalog), Path(report), ids)
        print(f'merged from the demo server: {", ".join(merged) or "none"}')
        return 0
    if cmd == 'shopify-probe':
        known = {e.get('shop_id'): e for e in adm.load_registry()
                 if e.get('enabled', True) is not False and e.get('platform') == 'shopify'}
        if not 1 <= len(args) <= PROBE_SHOPS or len(set(args)) != len(args) or any(a not in known for a in args):
            print(f'give 1-{PROBE_SHOPS} enabled Shopify shop ids', file=sys.stderr)
            return 2
        reason = current_guard(now)
        if reason:
            print(f'not now: {reason}')
            return NOT_NOW
        out = ROOT / 'var' / 'server-reads' / 'probe'
        seconds = int(min(night_left(now), PROBE_MAX).total_seconds())
        code = ServerRunner().run_job(dict(job='shopify-probe', shops=[known[a] for a in args]), seconds=seconds,
                                      out_dir=out)
        path = out / 'out' / 'probe.jsonl'
        if code != 0 or not path.is_file():
            print(f'::error::the probe ended with exit {code}')
            return 1
        records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        text = probe_summary(records)
        print(text)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
                f.write(f'## Shopify probe from the demo server\n\n{text}\n')
        return 0
    if cmd == 'nightly-start':
        run_id = adm._opt(args, '--run')
        if args or not run_id or not _RUN.fullmatch(run_id):
            print(USAGE, file=sys.stderr)
            return 2
        reason = current_guard(now)
        if reason:
            print(f'not now: {reason}', file=sys.stderr)
            return NOT_NOW
        shops = blocked_shops(adm.load_registry())
        if not shops:
            print('no shop is marked github_blocked', file=sys.stderr)
            return NOT_NOW
        seconds = int(min(night_left(now), NIGHTLY_MAX).total_seconds())
        job_id = ServerRunner().start(dict(job='nightly', shops=shops, run_id=run_id), seconds=seconds)
        print(job_id)
        return 0
    if cmd == 'nightly-collect' and args:
        job_id = args.pop(0)
        catalog, report = adm._opt(args, '--catalog'), adm._opt(args, '--report')
        wait_min = int(adm._opt(args, '--wait-minutes') or '60')
        if args or not catalog or not report or not _RUN.fullmatch(job_id):
            print(USAGE, file=sys.stderr)
            return 2
        out = ROOT / 'var' / 'server-reads' / 'nightly'
        code = ServerRunner().wait(job_id, out_dir=out, wait_s=wait_min * 60)
        if code != 0:
            print(f'::error::the server read ended with exit {code}; the run publishes without it')
            return 1
        allowed = {e['shop_id'] for e in blocked_shops(adm.load_registry())}
        merged = merge_nightly(out, Path(catalog), Path(report), allowed)
        print(f'merged from the demo server: {", ".join(merged) or "none"}')
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
