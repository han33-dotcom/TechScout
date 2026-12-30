"""A team member's decision on a shop, applied to the shop directory in the catalogue database (#556).

Failed or unclear admissions and trials go to the team as ``shop-review`` issues. A team member decides by
running the **Shop decision** workflow (``shop-decision.yml``, main only) with the issue number; the workflow
passes their GitHub login, which must be one of ``admission.TEAM_LOGINS``. Every decision is a history row
with that login, the issue and the reason, and the workflow comments the result on the issue. This replaces
the pull requests that edited ``approved.json``, ``blocked.json`` and the registry file.

Decisions:

* ``approve --checks a,b``: waive these checks for the shop. The contract is re-run in code on the shop's
  newest evidence record; only the waivable checks (``admission.WAIVABLE``) may be waived, and every check
  still failing or unclear must be named. A candidate, rejected or disabled shop goes on trial; a trial shop goes live.
* ``reject``: a candidate is rejected; a shop on trial or live is disabled.
* ``block``: the shop's host goes on the blocked list (and the shop, if known, is marked blocked).
* ``unblock``: the host comes off the blocked list; the shop, if known, becomes a candidate again.
* ``set --fields JSON``: change directory fields (``nightly_refresh``, ``github_blocked``, ``platform``,
  ``search_url``, ``notes``, ...), for example what the catalogue repair agent proposed.
* ``retry-trial``: clear a trial shop's trial record; the next reading queue run reads it again once the issue
  is closed.

    python -m app.scout.shop_decision DECISION SHOP_ID --issue N --login LOGIN --reason TEXT
        [--checks a,b] [--fields JSON] [--host HOST] [--no-comment]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from app.scout import admission as adm
from app.scout import catalog_store as cs
from app.scout import shop_store as ss
from app.scout import shops as shop_dir
from app.scout.repair import shop_url_problem
from app.scout.server_reads import first_read_passes

DECISIONS = ('approve', 'reject', 'block', 'unblock', 'set', 'retry-trial')


# What ``set`` may change. Identity (name, origin, provenance, country, city, currency) is the admission contract's.
SETTABLE = frozenset({'platform', 'feed_url', 'search_url', 'notes', 'categories', 'nightly_refresh',
                      'github_blocked'})


class DecisionError(ss.DirectoryError):
    pass


def issue_ref(issue: int, repo: str = adm.REPO) -> str:
    return f'https://github.com/{repo}/issues/{issue}'


def approve(directory: ss.ShopDirectory, sid: str, checks: list[str], *, issue: int, login: str, reason: str,
            source_commit: str | None = None, eval_text: str | None = None) -> dict:
    shop = directory.shop(sid)
    if shop is None:
        raise DecisionError(f'{sid}: not in the shop directory database')
    record = directory.latest_record(sid)
    if record is None:
        raise DecisionError(f'{sid}: no evidence record to decide on')
    checks = sorted({c.strip() for c in checks if c.strip()})
    not_waivable = [c for c in checks if c not in adm.WAIVABLE]
    if not_waivable:
        raise DecisionError(f'{sid}: {", ".join(not_waivable)} cannot be waived (waivable: '
                            f'{", ".join(sorted(adm.WAIVABLE))})')
    registry = [e for e in directory.shops() if e['shop_id'] != sid]
    phones = adm.registry_phones(registry)
    decision = adm.decide(record, registry=registry, blocked=directory.blocked(),
                          eval_text=adm.evaluation_text() if eval_text is None else eval_text, known_phones=phones)
    open_checks = set(decision['failed']) | set(decision['unclear'])
    first = (record.get('trial') or {}).get('first_read') or {}
    if shop['status'] == 'trial':
        # A trial shop goes live only on a first full read that finished; a waiver covers its product count only.
        if first.get('status') != 'ok':
            raise DecisionError(f'{sid}: its first full read has not finished; it cannot go live (retry-trial reads '
                                'it again)')
        if not first_read_passes(first):
            open_checks.add('products')   # the first full read fell below the product rule
    missing = sorted(open_checks - set(checks))
    if missing:
        raise DecisionError(f'{sid}: {", ".join(missing)} still fail or are unclear and are not waived')
    to_status = {'candidate': 'trial', 'rejected': 'trial', 'disabled': 'trial', 'trial': 'live'}.get(shop['status'])
    if to_status is None:
        raise DecisionError(f"{sid}: a {shop['status']} shop cannot be approved")
    actor = f'github:{login}'
    entry = dict(shop_id=sid, checks=checks, issue=issue, approved_by=login)
    waiver = directory.record_admission(sid, entry, kind='waiver', actor=actor, source_commit=source_commit,
                                        waived=checks, review_issue=issue)
    if shop['status'] == 'rejected':   # discovery rejected it in code (#575): back to candidate, then on trial
        directory.apply(sid, to_status='candidate', reason=reason, actor=actor, source_commit=source_commit,
                        evidence_ref=f'{issue_ref(issue)} (waiver {waiver})')
    event = directory.apply(sid, to_status=to_status, reason=reason, actor=actor, source_commit=source_commit,
                            evidence_ref=f'{issue_ref(issue)} (waiver {waiver})')
    return dict(shop_id=sid, status=to_status, waived=checks, event=event and event['id'])


def reject(directory: ss.ShopDirectory, sid: str, *, issue: int, login: str, reason: str,
           source_commit: str | None = None) -> dict:
    shop = directory.shop(sid)
    if shop is None:
        raise DecisionError(f'{sid}: not in the shop directory database')
    to_status = {'candidate': 'rejected', 'trial': 'disabled', 'live': 'disabled'}.get(shop['status'])
    if to_status is None:
        raise DecisionError(f"{sid}: a {shop['status']} shop cannot be rejected")
    directory.apply(sid, to_status=to_status, reason=reason, actor=f'github:{login}', source_commit=source_commit,
                    evidence_ref=issue_ref(issue))
    return dict(shop_id=sid, status=to_status)


def block(directory: ss.ShopDirectory, sid: str | None, *, host: str | None, issue: int, login: str, reason: str,
          source_commit: str | None = None) -> dict:
    shop = directory.shop(sid) if sid else None
    host = host or (shop and shop['origin'])
    if not host:
        raise DecisionError('name the shop or the host to block')
    actor = f'github:{login}'
    directory.block_host(host, reason, actor=actor, evidence_ref=issue_ref(issue), source_commit=source_commit)
    if shop is not None and shop['status'] != 'blocked':
        directory.apply(sid, to_status='blocked', reason=reason, actor=actor, source_commit=source_commit,
                        evidence_ref=issue_ref(issue))
    return dict(shop_id=sid, host=adm.bare_host(host), status='blocked')


def unblock(directory: ss.ShopDirectory, sid: str | None, *, host: str | None, issue: int, login: str, reason: str,
            source_commit: str | None = None) -> dict:
    shop = directory.shop(sid) if sid else None
    host = host or (shop and shop['origin'])
    if not host:
        raise DecisionError('name the shop or the host to unblock')
    actor = f'github:{login}'
    directory.unblock_host(host, reason, actor=actor, evidence_ref=issue_ref(issue), source_commit=source_commit)
    if shop is not None and shop['status'] == 'blocked':
        directory.apply(sid, to_status='candidate', reason=reason, actor=actor, source_commit=source_commit,
                        evidence_ref=issue_ref(issue))
    return dict(shop_id=sid, host=adm.bare_host(host), status='candidate' if shop else None)


def set_fields(directory: ss.ShopDirectory, sid: str, fields: dict, *, issue: int, login: str, reason: str,
               source_commit: str | None = None) -> dict:
    if not isinstance(fields, dict) or not fields:
        raise DecisionError('--fields must be a JSON object of directory fields')
    refused = sorted(set(fields) - SETTABLE)
    if refused:
        raise DecisionError(f"{sid}: {', '.join(refused)} cannot be set (allowed: {', '.join(sorted(SETTABLE))})")
    shop = directory.shop(sid)
    if shop is None:
        raise DecisionError(f'{sid}: not in the shop directory database')
    for name in ('feed_url', 'search_url'):   # null clears the field
        problem = shop_url_problem(name, fields[name], shop['origin']) if fields.get(name) is not None else None
        if problem:
            raise DecisionError(f'{sid}: {problem}')
    event = directory.apply(sid, fields=fields, reason=reason, actor=f'github:{login}', source_commit=source_commit,
                            evidence_ref=issue_ref(issue))
    return dict(shop_id=sid, changes=event['changes'] if event else {})


def retry_trial(directory: ss.ShopDirectory, sid: str, *, issue: int, login: str, reason: str,
                source_commit: str | None = None) -> dict:
    """Clear a trial shop's trial record, so the next reading queue run reads it again."""
    shop = directory.shop(sid)
    if shop is None or shop['status'] != 'trial':
        raise DecisionError(f'{sid}: only a shop on trial can retry its trial')
    record = dict(directory.latest_record(sid) or {})
    if not record:
        raise DecisionError(f'{sid}: no evidence record to retry from')
    record['trial'] = dict(retried_by=login, retried_for=issue_ref(issue), reason=reason.strip(),
                           retried_at=adm.utc_now())   # only a later read counts (#575)
    directory.record_admission(sid, record, kind='trial', actor=f'github:{login}', source_commit=source_commit,
                               review_issue=issue)
    return dict(shop_id=sid, status='trial', trial='cleared')


def decide(decision: str, directory: ss.ShopDirectory, sid: str | None, *, issue: int, login: str, reason: str,
           checks: list[str] = (), fields: dict | None = None, host: str | None = None,
           source_commit: str | None = None) -> dict:
    if login not in adm.TEAM_LOGINS:
        raise DecisionError(f'{login} is not a team member who may decide on shops')
    if not (reason or '').strip():
        raise DecisionError('every decision needs a reason')
    if not isinstance(issue, int) or issue < 1:
        raise DecisionError('every decision names its shop-review issue')
    common = dict(issue=issue, login=login, reason=reason, source_commit=source_commit)
    if decision == 'approve':
        return approve(directory, sid, list(checks), **common)
    if decision == 'reject':
        return reject(directory, sid, **common)
    if decision == 'block':
        return block(directory, sid, host=host, **common)
    if decision == 'unblock':
        return unblock(directory, sid, host=host, **common)
    if decision == 'set':
        return set_fields(directory, sid, fields or {}, **common)
    if decision == 'retry-trial':
        return retry_trial(directory, sid, **common)
    raise DecisionError(f'unknown decision {decision}')


def review_issue_ok(issue: int, repo: str, *, run=subprocess.run) -> str | None:
    """None when the issue exists and carries the shop-review label, else the problem."""
    try:
        out = run(['gh', 'issue', 'view', str(issue), '--repo', repo, '--json', 'labels,number'], check=True,
                  capture_output=True, text=True, encoding='utf-8').stdout
    except subprocess.CalledProcessError:
        return f'issue #{issue} was not found'
    labels = {lbl.get('name') for lbl in json.loads(out).get('labels') or []}
    # shop-review: admission and trial decisions; catalogue-health: a repair the agent proposed there.
    return None if labels & {'shop-review', 'catalogue-health'} else \
        f'issue #{issue} is not labelled shop-review or catalogue-health'


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog='python -m app.scout.shop_decision')
    ap.add_argument('decision', choices=DECISIONS)
    ap.add_argument('shop_id', nargs='?')
    ap.add_argument('--issue', type=int, required=True)
    ap.add_argument('--login', required=True)
    ap.add_argument('--reason', required=True)
    ap.add_argument('--checks', default='')
    ap.add_argument('--fields', default='')
    ap.add_argument('--host')
    ap.add_argument('--no-comment', action='store_true')
    args = ap.parse_args(argv)
    repo = os.environ.get('GITHUB_REPOSITORY') or adm.REPO
    url = os.environ.get(ss.WRITE_ENV)
    directory = None
    try:
        problem = None if args.no_comment else review_issue_ok(args.issue, repo)
        if problem:
            raise DecisionError(problem)
        shop_dir.ensure_current()   # the contract reads the directory's evidence files
        directory = ss.ShopDirectory.from_env(write=True)
        result = decide(args.decision, directory, args.shop_id, issue=args.issue, login=args.login,
                        reason=args.reason, checks=args.checks.split(',') if args.checks else [],
                        fields=json.loads(args.fields) if args.fields else None, host=args.host,
                        source_commit=os.environ.get('GITHUB_SHA'))
    except cs.EvalLocked as exc:
        print(f'shop_decision: {exc}', file=sys.stderr)
        return cs.LOCKED_EXIT
    except (ss.DirectoryError, ValueError) as exc:
        print(f'shop_decision: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:   # never print the connection string
        print(f'shop_decision: {cs.redact(f"{type(exc).__name__}: {exc}", url)}', file=sys.stderr)
        return 1
    finally:
        if directory is not None:
            directory.engine.dispose()
    print(json.dumps(result, ensure_ascii=False, default=str))
    if not args.no_comment:
        body = (f'Shop decision by {args.login}:**{args.decision}** `{args.shop_id or args.host}`. '
                f'Reason: {args.reason}\n\nResult: `{json.dumps(result, ensure_ascii=False, default=str)}` '
                f'(recorded in `catalog.shop_events`, #556).')
        subprocess.run(['gh', 'issue', 'comment', str(args.issue), '--repo', repo, '--body', body], check=False)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
