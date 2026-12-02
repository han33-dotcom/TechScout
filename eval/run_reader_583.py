"""Run the conversation reader (#585) on the reader test's VISIBLE half (#583) and mark it with #583's own rules.

Usage (paid: each item is one reader call, about USD 0.005-0.01; needs Hasan's yes in the session that runs it):

    python -m eval.run_reader_583 --inference var/inference-sol62.json --cap 1.00 --out <file.json>

Only `acceptance/scout/reader-583/messages-visible.json` is read. The sealed half is test A of #591 and is run by
the tester, not here: this script has no option to load it. Results on the visible half are development results
(the builder saw these items); they are never a test A result. Every call is reserved and settled in the shared
ledger as a buyer job. The run stops before the first item whose two attempts, each counted at its whole ledger
reservation, could pass ``--cap``.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VISIBLE = ROOT / 'acceptance/scout/reader-583/messages-visible.json'


def item_inputs(item: dict):
    """The brief, shown offers and recent messages of one test item, in the reader's own types."""
    from app.scout.conversation import Brief
    state = item['state']
    if state is None:
        return Brief(), [], []
    return Brief.from_list(dict(state['list']), 2), list(state['offers']), list(state['messages'])


def result_for(turn_reading) -> dict:
    """The result shape `eval.reader_583.mark` reads, from the list after code applied the reading."""
    b = turn_reading.outcome.brief
    return dict(failed=turn_reading.reading.failed, intent=turn_reading.intent,
                references=turn_reading.references, question=turn_reading.question,
                list_after=dict(max_usd=b.max_usd, target_usd=b.target_usd, condition=b.condition,
                                rejected=b.rejected))


def spent(calls: list[dict]) -> Decimal:
    """Settled spend of the reader's attempts, or their reservation when the actual cost is unknown."""
    total = Decimal(0)
    for c in calls:
        usage = c.get('usage') or {}
        amount = usage.get('actual_usd') or usage.get('reserved_usd')
        if amount not in (None, ''):
            total += Decimal(str(amount))
    return total


# Used only when the provider states no reservation bound: above one attempt's whole reservation at the reader's
# limits (about USD 0.17 at 63,500 input bytes and 1,200 output tokens on the configured route).
DEFAULT_WORST_ATTEMPT = Decimal('0.25')


def worst_attempt(provider) -> Decimal | None:
    """The most one reader attempt can count: the ledger reservation the provider holds for it, which stays spent in
    full when the actual cost is unknown (a timeout after sending, unknown usage). Summed over the provider's routes,
    since a fallback route reserves again. None when the provider states no bound."""
    from app.openrouter import _bound
    settings = getattr(provider, 'settings', None)
    routes = getattr(settings, 'routes', None)
    if not routes:
        return None
    try:
        return sum((_bound(r.rates, settings) for r in routes), Decimal(0))
    except (AttributeError, TypeError, ArithmeticError):
        return None


def run(provider, items: list[dict], *, cap: Decimal, budget_factory=None, worst_call: Decimal | None = None,
        log=print, run_tag: str = 'run') -> dict:
    """Read and mark each item. ``worst_call`` is the most one attempt can count (default: the provider's own
    reservation bound, else DEFAULT_WORST_ATTEMPT); the run stops before an item whose two attempts could pass
    ``cap``. Spend counts each attempt's actual cost when known and its reservation when not."""
    from app.scout.conversation_reader import read_turn
    from eval.reader_583 import mark, verdict
    if worst_call is None:
        worst_call = worst_attempt(provider) or DEFAULT_WORST_ATTEMPT
    marks, rows, total = [], [], Decimal(0)
    for item in items:
        if total + worst_call * 2 > cap:   # a read may retry once
            log(f'stopped before {item["id"]}: USD {total} spent, cap {cap}')
            break
        brief, offers, recent = item_inputs(item)
        # One ledger job per call, unique per run: a job id the ledger has seen is refused (budget_denied).
        budget, job = budget_factory(f'reader583-{run_tag}-{item["id"]}') if budget_factory else (None, None)
        reading = read_turn(provider, brief, 2, item['message'], offers, recent, budget=budget)
        if job is not None and hasattr(job, 'close'):
            job.close()
        cost = spent(reading.reading.calls)
        total += cost
        m = mark(item, result_for(reading))
        marks.append(m)
        rows.append(dict(id=item['id'], mark=m, result=result_for(reading), reader=dict(
            intent=reading.reading.intent, references=reading.reading.references, question=reading.reading.question,
            language=reading.reading.language, status=reading.reading.status,
            changes=[dict(field=c.field, op=c.op, value=c.value, quote=c.quote) for c in reading.reading.changes],
            refused=[dict(field=c.field, value=c.value, reason=r) for c, r in reading.outcome.refused],
            dropped_references=reading.reading.dropped_references),
            calls=[dict(attempt=c.get('attempt'), status=c.get('status'),
                        ms=(c.get('usage') or {}).get('latency_ms'), usd=str(spent([c]))) for c in reading.reading.calls],
            usd=str(cost)))
        log(f'{item["id"]}: {"right" if m["right"] else "WRONG"}{" LOOSENED " + str(m["loosened"]) if m["loosened"] else ""}'
            f' (USD {cost})')
    v = verdict(marks) if marks else None
    return dict(marks=len(marks), verdict=v, usd=str(total), rows=rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--inference', type=Path, help='inference JSON for the route (default: the configured one)')
    ap.add_argument('--cap', type=Decimal, default=Decimal('1.00'), help='stop before spending more (USD)')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--only', nargs='*', help='item ids to run (default: all 60 visible items)')
    ap.add_argument('--first', nargs='*', default=[], help='run these item ids first (when the cap may stop the run)')
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    from app.scout.__main__ import ledger_budget
    from app.scout.conversation_reader import READER_EFFORT, READER_INPUT_BYTES, READER_OUTPUT_TOKENS, \
        READER_SECONDS, READER_VERSION
    from eval.reader_583 import validate_item
    import os
    from app.inference import PATH_VARIABLE
    if args.inference:
        os.environ[PATH_VARIABLE] = str(args.inference.resolve())
    from app.scout.__main__ import make_provider
    provider = make_provider(READER_INPUT_BYTES, READER_OUTPUT_TOKENS, READER_SECONDS)
    data = json.loads(VISIBLE.read_text(encoding='utf-8'))
    items = data['items']
    for item in items:
        validate_item(item)
    if args.only:
        items = [i for i in items if i['id'] in set(args.only)]
    items = [i for i in items if i['id'] in args.first] + [i for i in items if i['id'] not in args.first]
    route = provider.settings.routes[0]
    worst = worst_attempt(provider) or DEFAULT_WORST_ATTEMPT
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    started = datetime.now(timezone.utc)
    report = run(provider, items, cap=args.cap, budget_factory=ledger_budget, worst_call=worst,
                 run_tag=started.strftime('%Y%m%dT%H%M%S'))
    report = dict(issue=585, test='#583 visible half (development, not test A)', reader=READER_VERSION,
                  commit=commit, model=route.model, serving_provider=route.provider, effort=READER_EFFORT,
                  limits=dict(input_bytes=READER_INPUT_BYTES, output_tokens=READER_OUTPUT_TOKENS, seconds=READER_SECONDS,
                              worst_attempt_usd=str(worst)),
                  started=started.isoformat(), finished=datetime.now(timezone.utc).isoformat(), cap_usd=str(args.cap),
                  **report)
    args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    v = report['verdict'] or {}
    print(json.dumps(dict(right=v.get('right'), n=v.get('n'), by_language=v.get('by_language'),
                          loosened=v.get('loosened'), failed=v.get('failed'), usd=report['usd']), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
