"""The trial's pass/fail check, run by the reading queue (#575): a trial shop's completed first full read is
checked straight away and the shop goes live, or to a ``shop-review`` issue, with no second read.

The rule is the admission contract's (``admission.first_read_check``). The shop moves only through the shop
directory's transition function (``shop_store.ShopDirectory.apply``, #556), which writes ``catalog.shop_events``
and refuses during an evaluation lock. The read that decides is either the one the queue just made
(``after_read``) or a complete read published since the shop's admission evidence was collected
(``settle``, e.g. a catch-up or nightly run): the trial record says which, or why the shop is read again.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

from app.scout import admission as adm
from app.scout import server_reads as sr
from app.scout.catalog_budget import UNREAD_FIRST_READ
from app.scout.catalog_refresh import first_read_left
from app.scout.catalog_store import is_fresh, redact


def workflow_run_url() -> str:
    return sr._run_url()


class Trials:
    """The trial shops of one queue run. ``github`` None: nothing can be decided (``plan``, or the shop-review
    issues could not be listed), and trial shops stay queued for their read."""

    def __init__(self, entries: list[dict], *, store, github=None, writer_factory: Callable | None = None,
                 skip: set[str] = frozenset(), say: Callable[[str], None] = print, records: dict | None = None):
        self.store, self.github, self.say = store, github, say
        self._writer, self._writer_factory = None, writer_factory
        self.entries = {e['shop_id']: e for e in entries
                        if e.get('trial') is True and e.get('enabled', True) is not False}
        self.records = {sid: (records or {}).get(sid) if records is not None else adm.read_record(sid)
                        for sid in self.entries}
        self.busy: dict[str, str] = {sid: 'left alone (CATCH_UP_SKIP)' for sid in self.entries if sid in skip}
        trials = {sid: self.trial(sid) for sid in self.entries}
        issues = []
        if github is not None:
            try:
                issues = github.review_issues()
            except Exception as exc:  # noqa: BLE001 - without the list an issue could be opened twice
                say(f'::warning::the shop-review issues could not be listed ({type(exc).__name__}); '
                    'no trial is decided in this run')
                self.github = None
        self.busy.update(sr.busy_shops(list(self.entries.values()), issues, trials))
        for sid, record in self.records.items():
            if record is None:
                self.busy.setdefault(sid, 'no evidence record in the shop directory')

    def trial(self, sid: str) -> dict:
        return dict((self.records.get(sid) or {}).get('trial') or {})

    def pending(self) -> set[str]:
        """Trial shops that still need a first full read."""
        return {sid for sid in self.entries if sid not in self.busy
                and sr.shop_step(sid, self.trial(sid)).kind == 'first_read'}

    @property
    def writer(self):
        if self._writer is None:
            self._writer = (self._writer_factory or _writer_from_env)()
        return self._writer

    def close(self) -> None:
        if self._writer is not None and hasattr(self._writer, 'close'):
            self._writer.close()

    # ---- reads already published ---------------------------------------------------------------------
    def settle(self) -> None:
        """Decide every trial shop that already has its first full read: recorded, or published since its
        evidence was collected."""
        if self.github is None:
            return
        for sid in sorted(set(self.entries) - set(self.busy)):
            self._guarded(sid, lambda: self._settle(sid))

    def _settle(self, sid: str) -> None:
        trial = self.trial(sid)
        if not trial.get('first_read'):
            found, why = self._published(sid)
            if found is None:
                self.say(f'{sid}: on trial, {why}')
                trial['reread_reason'] = why
                self.records[sid] = dict(self.records[sid], trial=trial)   # saved with the read it leads to
                return
            trial['first_read'] = found
            self.say(f"{sid}: {why}: {found['reason']}")
            self._save(sid, trial)
        self._decide(sid)

    def _published(self, sid: str) -> tuple[dict | None, str]:
        record, trial = self.records[sid], self.trial(sid)
        since = sr._when(trial.get('retried_at') if trial.get('retried_by') else record.get('checked_at'))
        if since is None:
            return None, 'read again: no time is recorded that earlier reads could be compared with'
        snap = next((s for s in self.store.snapshots(shop_id=sid) if s.fresh), None)
        if snap is None:
            return None, 'no complete read published yet'
        if snap.started_at < since:
            return None, (f'read again: the last complete read (run {snap.run_id}) is older than its evidence or '
                          f'the team\'s retry ({since.isoformat(timespec="minutes")})')
        [full] = self.store.snapshots(run_id=snap.run_id, shop_id=sid, with_data=True)
        payload = json.loads(full.body.decode('utf-8'))
        entry = self.entries[sid]
        left = first_read_left(SimpleNamespace(platform=entry.get('platform'), feed_url=entry.get('feed_url')), payload)
        report = (self.store.run(snap.run_id) or {}).get('shops', {}).get(sid)
        if left is not None or not is_fresh(report):
            return None, f'read again: run {snap.run_id} is not a finished first read ({left or "its report"})'
        result = adm.first_read_check(report, payload.get('rows') or [])
        # The read happened at the snapshot's time, not when it is checked here.
        result.update(catalog_run=snap.run_id, read_from='published catalogue run',
                      checked_at=(snap.fetched_at or snap.started_at).isoformat(timespec='seconds'))
        return result, f'the complete read of run {snap.run_id} is accepted as its first full read'

    # ---- a read of this run -----------------------------------------------------------------------------
    def after_read(self, sid: str, report: dict, rows: list[dict], *, run_id: str, where: str) -> None:
        """Check the read this run just made and published. A pass with pages left is not a verdict."""
        if self.github is None or sid not in self.entries or sid in self.busy:
            return
        status = report.get('status')
        if status in sr.NOT_A_TRY or report.get('cut') or (status != 'ok' and report.get('read')):
            return
        if report.get('partial') and int(report.get('catch_up_left') or 0) > UNREAD_FIRST_READ:
            return
        if where != 'aws-demo' and status != 'ok':
            return   # shops refuse GitHub's runners (#354): only a read on the server counts as a failed try

        def record():
            trial = self.trial(sid)
            result = adm.first_read_check(report, rows)
            result.update(catalog_run=run_id, read_from=where)
            trial['first_read'] = result
            tries = dict(trial.get('tries') or {})
            tries['first_read'] = int(tries.get('first_read') or 0) + 1
            trial['tries'] = tries
            self._save(sid, trial)
            self.say(f"{sid}: first full read ({where}): {result['reason']}")
            self._decide(sid)
        self._guarded(sid, record)

    # ---- the verdict --------------------------------------------------------------------------------------
    def _save(self, sid: str, trial: dict) -> None:
        record = dict(self.records[sid], trial=trial)
        self.writer.record(sid, record, kind='trial')
        self.records[sid] = record

    def _decide(self, sid: str) -> None:
        trial = self.trial(sid)
        step = sr.shop_step(sid, trial)
        if step.kind == 'go_live':
            first = trial['first_read']
            self.writer.move(sid, 'live', f"clean first full read on trial: {first.get('reason')} (#310, no spot-check)",
                             evidence_ref=f"catalogue run {first.get('catalog_run')}; workflow run {workflow_run_url()}")
            self.busy[sid] = 'live'
            self.say(f'{sid}: live')
        elif step.kind == 'review_issue':
            title, body = sr.issue_text(sid, self.entries[sid], trial, step.reason, workflow_run_url())
            # The issue names the shop, so even if saving its link fails the next run leaves the shop alone.
            trial['review_issue'] = self.github.open_issue(title, body)
            self.busy[sid] = f"sent to the team: {trial['review_issue']}"
            self.say(f"{sid}: opened {trial['review_issue']}")
            self._save(sid, trial)

    def _guarded(self, sid: str, act: Callable[[], None]) -> None:
        """One shop's failed write never stops the queue; the next run decides it from its record."""
        try:
            act()
        except Exception as exc:  # noqa: BLE001 - never print connection details
            text = str(exc)
            for name in ('TECHSCOUT_SHOPS_WRITER_URL', 'TECHSCOUT_CATALOG_URL'):
                text = redact(text, os.environ.get(name))
            self.say(f'::warning::{sid}: the trial could not be decided ({type(exc).__name__}: {text[:200]})')


def _writer_from_env():
    from app.scout.shop_store import Writer
    return Writer.from_env()


def rows_of(folder: Path, sid: str) -> list[dict]:
    try:
        rows = json.loads((Path(folder) / f'{sid}.json').read_text(encoding='utf-8')).get('rows')
    except (OSError, ValueError, AttributeError):
        return []
    return rows if isinstance(rows, list) else []
