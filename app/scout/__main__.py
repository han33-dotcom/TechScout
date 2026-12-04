"""Run one scout search from the command line.

    python -m app.scout "Find new black Sony WH-CH520 headphones delivered to Batroun" --destination Batroun

Live runs need OPENROUTER_API_KEY (repository .env), var/inference.json and the shared
ledger settings (TECHSCOUT_ACCOUNTING_URL / _PROJECT, loaded by Use-TechScoutLive.ps1).
Every model call is reserved and settled in the shared ledger. The JSON report is written
to var/scout-runs/<run_id>.json.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import threading

from app.scout.agent import (PROMPT, PROMPT_VERSION, RunConfig, ScoutAgent, Step, append_messages,
                             compose_after_check)

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / 'var' / 'scout-runs'
FRAMING = 4096


def make_provider(max_input: int = 96_000, max_output: int = 5_000, timeout: int = 25):
    from app.inference import load_env_file, load_inference_config
    from app.openrouter import OpenRouterConfig, OpenRouterProvider
    load_env_file(names=('OPENROUTER_API_KEY',))
    cfg = load_inference_config()
    settings = OpenRouterConfig(
        enabled=True, purpose='buyer', endpoint=cfg.endpoint, routes=(cfg.route,),
        data_collection=cfg.data_collection, zdr=cfg.zdr, effort=cfg.effort,
        max_input_tokens=max_input, max_output_tokens=max_output, timeout_seconds=timeout,
        prompt_version=PROMPT_VERSION, pricing_checked_on=cfg.pricing_checked_on)
    return OpenRouterProvider(settings)


def data_allowance(provider) -> int:
    from app.model_provider import _schema
    fixed = len(PROMPT.encode('utf-8')) + len(json.dumps(_schema(Step)).encode('utf-8')) + FRAMING + 3000
    # The data travels as a JSON string inside the request JSON, so its quotes are escaped (~+12%).
    return max(20_000, int((provider.settings.max_input_tokens - fixed) / 1.15))


LEDGER_LOCK_TIMEOUT_S = 30   # how long one ledger statement waits for another client's lock before it fails
_LEDGERS: dict = {}
_LEDGERS_LOCK = threading.Lock()


def shared_ledger():
    """This process's one ledger for buyer searches and reader calls: one connection pool, made on first use.

    ``Ledger.configured()`` builds a new pool on every call, and a dropped pool keeps its connections open until
    Python's cycle collector happens to run. A page that opened one per search and one per buyer message so held more
    and more connections; the hosted page's ledger login allows 10, and on 3 Dec 2026 two turns in a row failed at once
    after a burst of searches, before any model call (#665). Each new connection also gets a lock timeout: the same day
    a whole-ledger read from a laptop held the ledger's lock for five minutes and a search waited that long in silence;
    now such a wait ends as a failed turn the buyer can retry."""
    from app.accounting import Ledger
    key = (os.environ.get('TECHSCOUT_ACCOUNTING_URL', '').strip(),
           os.environ.get('TECHSCOUT_ACCOUNTING_PROJECT', '').strip())
    if not all(key):
        return Ledger.configured()   # no ledger settings: it refuses, as before, and nothing is kept
    with _LEDGERS_LOCK:
        ledger = _LEDGERS.get(key)
        if ledger is None:
            ledger = Ledger.configured()
            _lock_timeout(ledger.storage.engine)
            for old in _LEDGERS.values():   # the settings changed (tests): the old pool is closed, not left to linger
                old.storage.engine.dispose()
            _LEDGERS.clear()
            _LEDGERS[key] = ledger
        return ledger


def set_lock_timeout(dbapi_connection, record=None) -> None:
    """Run on each new ledger connection. Committed, because a setting made in a transaction that is rolled back is
    undone with it."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(f"SET lock_timeout = '{LEDGER_LOCK_TIMEOUT_S}s'")
    finally:
        cursor.close()
    dbapi_connection.commit()


def _lock_timeout(engine) -> None:
    if engine.dialect.name != 'postgresql':
        return
    from sqlalchemy import event
    if not event.contains(engine, 'connect', set_lock_timeout):
        event.listen(engine, 'connect', set_lock_timeout)


LOCK_NOT_AVAILABLE = '55P03'   # PostgreSQL's code for a statement that gave up waiting for a lock


def open_buyer_job(ledger, run_id: str):
    """Open the buyer job ``run_id``. A dead or refused connection is tried once more: opening a job changes nothing
    when it fails and is safe to repeat, and the pool replaces a connection that broke. A lock timeout is not tried
    again (the wait was already the timeout's length), and the pool is never thrown away: connections another lane
    holds would stay open until Python collected them."""
    from sqlalchemy.exc import DBAPIError
    try:
        return ledger.open_job(run_id, 'buyer')
    except DBAPIError as exc:
        if getattr(getattr(exc, 'orig', None), 'sqlstate', None) == LOCK_NOT_AVAILABLE:
            raise
        return ledger.open_job(run_id, 'buyer')


def ledger_budget(run_id: str):
    from app.model_provider import JobBudget
    ledger = shared_ledger()
    job = open_buyer_job(ledger, run_id)
    return JobBudget(job, seconds=25), job


def render(result) -> str:
    out = [f'Status: {result.status}   ({result.seconds}s, {len(result.model_calls)} model calls, '
           f'{result.retailer_requests} shop requests, USD {result.spend["settled_usd"]} settled'
           + (f', USD {result.spend["uncertain_usd"]} uncertain' if result.spend['uncertain_usd'] != '0' else '')
           + ')', '', result.message, '']
    if result.question:
        out += [f'Question: {result.question}', '']
    for o in result.offers:
        price = f'{o.currency or ""} {o.price}' if o.price is not None else 'no price'
        total = f' | total USD {o.total}' if o.total is not None else ''
        out.append(f'[{o.tier}{" COMPLETE" if o.complete else ""}] {o.shop}: {o.title} | {o.variant} | '
                   f'{price}{total} | stock {o.in_stock} | condition {o.condition} | identity {o.identity}')
        out.append(f'    {o.url}')
        if o.gaps:
            out.append('    not confirmed: ' + '; '.join(o.gaps))
        if o.downgrades:
            out.append('    checks: ' + '; '.join(o.downgrades))
    for w in result.warnings:
        out.append(f'WARNING: {w}')
    return '\n'.join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='python -m app.scout')
    p.add_argument('text')
    p.add_argument('--mode', choices=('delivery', 'pickup'), default='delivery')
    p.add_argument('--destination', default=None)
    p.add_argument('--category', default=None)
    p.add_argument('--run-id', default=None)
    p.add_argument('--no-ledger', action='store_true', help='development only: skip the shared ledger')
    p.add_argument('--turns', type=int, default=7)
    p.add_argument('--catalog-run', default=None, help='search this catalogue run (fetched into var/scout-catalog)')
    p.add_argument('--live-first', action='store_true', help='the earlier live-first search, for comparison')
    args = p.parse_args(argv)
    from app.scout.catalog import ShopSearch
    from app.scout.web import SafeWeb
    web = SafeWeb()
    search = ShopSearch(web, catalog_first=not args.live_first)
    try:
        snapshot = search.ensure_snapshot(args.catalog_run)
    except RuntimeError as exc:
        print(f'scout: {exc}', file=sys.stderr)
        return 1
    if snapshot['action'] != 'kept':
        print(f"catalogue: {snapshot['action']} ({snapshot.get('reason')}{', ' + snapshot['error'] if snapshot.get('error') else ''})",
              file=sys.stderr)
    provider = make_provider()
    agent = ScoutAgent(provider, web=web, search=search, budget_factory=None if args.no_ledger else ledger_budget,
                       config=RunConfig(max_turns=args.turns, append_messages=append_messages(os.environ),
                                        compose=compose_after_check(os.environ)))
    agent.data_bytes = data_allowance(provider)
    request = dict(text=args.text, mode=args.mode, destination=args.destination, category=args.category,
                   run_id=args.run_id)
    result = agent.run(request)
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f'{result.run_id}.json'
    path.write_text(json.dumps(result.public(), ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    print(render(result))
    print(f'\nReport: {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
