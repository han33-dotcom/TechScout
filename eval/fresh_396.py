"""Run the demo and fresh-case requests on the hosted demo page and record what a grader would see (#396).

    python eval/fresh_396.py                      # every request in acceptance/scout/fresh-396/requests.json
    python eval/fresh_396.py --only FRESH-1 FRESH-2
    python eval/fresh_396.py --summary-only       # rebuild summary.md from the saved runs, no network

It talks to the hosted page exactly as the browser does (``POST /api/runs``, then ``GET /api/runs/{id}``
every 2 s), one search at a time. A request with an ``answer`` that finishes with a question is answered
once, as a buyer would. Each finished run is saved as ``runs/<id>.json`` (``<id>-answer.json`` for the
answer) next to the requests file, its result also as ``replay/<run id>.json`` (the demo page's saved-run
format, for the offline replay in docs/demo.md), and ``summary.md`` lists the outcome of each.

The passcode is read from ``TECHSCOUT_DEMO_PASSCODE`` or asked for without echo. It is never printed or
written. Every search is paid by the demo's spend-capped OpenRouter key and booked in the shared ledger
(about USD 0.05-0.10 a search).

The checks are deliberately simple: the final status is one of those expected, and no offer shown as a
match (tier ``best`` or ``alternative``) has a USD price above a hard ceiling. A price in another currency
is listed, not compared.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'acceptance' / 'scout' / 'fresh-396'
URL = 'https://18-199-4-148.sslip.io'
POLL_SECONDS, RUN_TIMEOUT = 2, 360
MATCH_TIERS = ('best', 'alternative')


class Demo:
    def __init__(self, url: str, passcode: str):
        self.url = url.rstrip('/')
        token = base64.b64encode(f'grader:{passcode}'.encode('utf-8')).decode('ascii')
        self.headers = {'Authorization': f'Basic {token}', 'Accept': 'application/json'}

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        headers = dict(self.headers)
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            headers.update({'Content-Type': 'application/json', 'Origin': self.url})
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode('utf-8'))
            except ValueError:
                detail = {'detail': exc.reason}
            return exc.code, detail

    def run(self, text: str, follows: str | None = None) -> dict:
        body = {'text': text, 'design': 'A'} if follows is None else {'text': text, 'follows': follows}
        for _ in range(60):   # another search (a team member's) may be running: wait for it
            status, started = self.call('POST', '/api/runs', body)
            if status != 429:
                break
            time.sleep(5)
        if status == 401:
            raise SystemExit('The passcode was refused (401).')
        if status != 200:
            raise RuntimeError(f'could not start the search: HTTP {status} {started.get("detail")}')
        run_id, deadline = started['run_id'], time.monotonic() + RUN_TIMEOUT
        while time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
            status, polled = self.call('GET', f'/api/runs/{run_id}')
            if status == 200 and polled['status'] in ('done', 'error'):
                return dict(run_id=run_id, page_status=polled['status'], error=polled.get('error'),
                            turns=polled.get('turns'), result=polled.get('result'))
        return dict(run_id=run_id, page_status='timeout', error=f'no result after {RUN_TIMEOUT} s',
                    turns=None, result=None)


def check(run: dict, expect: dict) -> list[str]:
    """Problems with a run against its simple expectations; an empty list means as expected."""
    result = run.get('result') or {}
    if run.get('page_status') != 'done':
        return [f"page status {run.get('page_status')}: {run.get('error')}"]
    problems = []
    if result.get('status') not in expect.get('status', [result.get('status')]):
        problems.append(f"status {result.get('status')}, expected {' or '.join(expect['status'])}")
    ceiling = expect.get('max_usd')
    if ceiling:
        for offer in result.get('offers') or []:
            if (offer.get('tier') in MATCH_TIERS and offer.get('currency') == 'USD' and offer.get('price')
                    and Decimal(offer['price']) > Decimal(ceiling)):
                problems.append(f"{offer['shop']} USD {offer['price']} shown as {offer['tier']}, over USD {ceiling}")
    return problems


def save(folder: Path, name: str, run: dict) -> None:
    """The run as the script saw it, and its result in the demo page's saved-run format for offline replay."""
    (folder / 'runs' / f'{name}.json').write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding='utf-8')
    if run.get('result'):
        (folder / 'replay').mkdir(exist_ok=True)
        (folder / 'replay' / f"{run['run_id']}.json").write_text(
            json.dumps(run['result'], ensure_ascii=False, indent=1), encoding='utf-8')


def offer_line(result: dict) -> str:
    offers = [o for o in result.get('offers') or [] if o.get('tier') in MATCH_TIERS]
    if not offers:
        return 'none'
    parts = []
    for o in offers[:4]:
        price = f"{o['currency']} {o['price']}" if o.get('price') else 'price unknown'
        mark = 'complete' if o.get('complete') else 'not complete'
        parts.append(f"{o['shop']} {price} ({o['tier']}, {mark})")
    more = f' and {len(offers) - 4} more' if len(offers) > 4 else ''
    return '; '.join(parts) + more


def cell(text) -> str:
    return str(text if text is not None else '').replace('|', '\\|').replace('\n', ' ')


def summary(requests: list[dict], folder: Path) -> str:
    lines = ['# Demo and fresh-case runs on the hosted build (#396)', '',
             'Written by `python eval/fresh_396.py`. Design A on the hosted demo page, through the same API as the browser.',
             'Prices are listed prices before VAT and delivery. "As expected" checks only the final status and the hard',
             'ceiling (no USD match above it). "Fallback" means the model did not finish its review and the buyer got',
             'the related listings read in the run, never confirmed matches. Each offer, its evidence and the model',
             'calls are in the run files under `runs/`; they are not graded here.', '',
             '| Id | Kind | Request | Run | Status | Matches shown | Time, calls, shop requests, USD | As expected |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for req in requests:
        for suffix, text, expect in (('', req['text'], req['expect']),
                                     ('-answer', req.get('answer'), req.get('expect_answer'))):
            path = folder / 'runs' / f"{req['id']}{suffix}.json"
            if text is None or not path.is_file():
                if not suffix:
                    lines.append(f"| {req['id']} | {req['kind']} | {cell(req['text'])} | not run | | | | |")
                continue
            run = json.loads(path.read_text(encoding='utf-8'))
            result = run.get('result') or {}
            spend = (result.get('spend') or {}).get('settled_usd')
            cost = (f"{result.get('seconds')} s, {len(result.get('model_calls') or [])} calls, "
                    f"{result.get('retailer_requests')} requests, USD {spend}") if result else ''
            problems = check(run, expect or {})
            status = result.get('status') or run.get('page_status')
            if result.get('fallback'):
                status += ' (fallback: review not finished)'
            lines.append(f"| {req['id']}{suffix} | {req['kind']} | {cell(text)} | `{run['run_id']}` | "
                         f"{status} | {cell(offer_line(result))} | {cost} | "
                         f"{'yes' if not problems else 'no: ' + cell('; '.join(problems))} |")
    lines += ['', '## Replies the buyer saw', '']
    for path in sorted((folder / 'runs').glob('*.json')):
        run = json.loads(path.read_text(encoding='utf-8'))
        result = run.get('result') or {}
        reply = result.get('question') if result.get('status') == 'clarify' else result.get('message')
        lines += [f'**{path.stem}** (`{run["run_id"]}`)', '', '> ' + cell(reply or run.get('error')), '']
    return '\n'.join(lines).rstrip() + '\n'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--url', default=os.environ.get('TECHSCOUT_DEMO_URL', URL))
    parser.add_argument('--requests', type=Path, default=FOLDER / 'requests.json')
    parser.add_argument('--only', nargs='*', help='request ids to run (default: all)')
    parser.add_argument('--summary-only', action='store_true', help='rebuild summary.md from saved runs')
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf-8')
    folder = args.requests.parent
    requests = json.loads(args.requests.read_text(encoding='utf-8'))['requests']
    if not args.summary_only:
        passcode = os.environ.get('TECHSCOUT_DEMO_PASSCODE') or getpass.getpass('Demo passcode: ')
        demo = Demo(args.url, passcode)
        (folder / 'runs').mkdir(parents=True, exist_ok=True)
        for req in requests:
            if args.only and req['id'] not in args.only:
                continue
            print(f"{req['id']}: {req['text']}", flush=True)
            run = demo.run(req['text'])
            save(folder, req['id'], run)
            result = run.get('result') or {}
            print(f"  -> {result.get('status') or run['page_status']}: {offer_line(result)}", flush=True)
            if req.get('answer') and result.get('status') == 'clarify':
                print(f"  answer: {req['answer']}", flush=True)
                answered = demo.run(req['answer'], follows=run['run_id'])
                save(folder, f"{req['id']}-answer", answered)
                answer_result = answered.get('result') or {}
                print(f"  -> {answer_result.get('status') or answered['page_status']}: {offer_line(answer_result)}",
                      flush=True)
    (folder / 'summary.md').write_text(summary(requests, folder), encoding='utf-8')
    print(f'Summary: {(folder / "summary.md").relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
