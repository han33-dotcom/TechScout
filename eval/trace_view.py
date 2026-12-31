"""Render one scout run record as a readable timeline (issue #387).

    python eval/trace_view.py results/1-choosing-a-design/data/runs/sol62.jsonl.gz B E09

The input is a run-record file as committed for #272 (one JSON object per line, gzip or plain):
``{"model": ..., "arm": "A"|"B"|"C", "id": "E09", "record": {...}}``. The output shows, in order:

1. the request;
2. the timeline: each model call (role or turn, start time, duration, tokens, USD) and each tool call
   or stage (searches with their queries, page opens with URL, status and time);
3. the observations read in the run (URL, UTC time, SHA-256, and the page data a claim can rest on);
4. what the model proposed, and what the code checker decided, with the observation each claim rests on;
5. the final answer the buyer saw.

Offline: it reads only the file it is given. No keys, no network, no model.

What the records keep and what they do not: a design A turn lists the calls the model asked for (tool,
URL or query) and ``tool_calls`` lists their outcomes (status and milliseconds) in completion order, so
within one turn an outcome is not tied to a URL. Designs B and C record stages instead of turns; their
page opens are shown from the ``open`` stage (hosts that failed, with the reason) and from the
observations (pages that were read, with URL and time). The viewer prints what is recorded and says
where a link is missing rather than guessing it.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import textwrap
from decimal import Decimal, InvalidOperation
from pathlib import Path

WIDTH = 100


def load_record(path: Path | str, arm: str, request_id: str) -> dict:
    """The line for one design and request, as ``{"model", "arm", "id", "record"}``."""
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            if str(row.get('arm', '')).upper() == arm.upper() and str(row.get('id', '')).upper() == request_id.upper():
                return row
    raise LookupError(f'no record for design {arm} and request {request_id} in {path}')


def _dec(value) -> Decimal | None:
    if value is None or value == '':
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _usd(value) -> str:
    amount = _dec(value)
    return 'USD unknown' if amount is None else f'USD {amount}'


def _secs(value) -> str:
    return '   ?   ' if value is None else f'{float(value):6.1f}s'


def _ms(value) -> str:
    return '?' if value is None else f'{int(value)} ms'


def _wrap(text: str, indent: str) -> list[str]:
    lines = []
    for para in str(text).splitlines() or ['']:
        lines.extend(textwrap.wrap(para, WIDTH - len(indent), break_long_words=False, break_on_hyphens=False) or [''])
    return [indent + line for line in lines]


def _short(text, n: int = 90) -> str:
    text = ' '.join(str(text or '').split())
    return text if len(text) <= n else text[:n - 1] + '…'


def _model_call_line(call: dict, label: str) -> str:
    usage = call.get('usage') or {}
    tokens = usage.get('tokens') or {}
    cost = usage.get('actual_usd')
    cost_text = _usd(cost) if usage.get('billing') == 'known' else f'{_usd(cost)} ({usage.get("billing") or "billing unknown"})'
    model = usage.get('actual_model') or 'model not recorded'
    return (f'MODEL  {label}: {call.get("status")}, {_ms(call.get("ms"))}, '
            f'in {tokens.get("input_tokens", "?")} / out {tokens.get("output_tokens", "?")} tokens, '
            f'{cost_text}, {model}, attempt {call.get("attempt", "?")}')


def _timeline_turns(rec: dict) -> list[str]:
    """Design A: the model drives turns; each turn's requested calls carry URL or query."""
    out = []
    calls_by_turn: dict[int, list[dict]] = {}
    for call in rec.get('model_calls') or []:
        calls_by_turn.setdefault(call.get('turn'), []).append(call)
    outcomes = list(rec.get('tool_calls') or [])
    cursor = 0
    for turn in rec.get('turns') or []:
        n = turn.get('turn')
        out.append(f'{_secs(turn.get("at_s"))}  TURN {n}' + ('  (final answer)' if turn.get('finished') else ''))
        for call in calls_by_turn.get(n, []):
            out.append(f'           {_model_call_line(call, f"turn {n}")}')
        if turn.get('notes'):
            out.extend(_wrap(f'model note: "{turn["notes"]}"', '           '))
        requested = turn.get('calls') or []
        for i, call in enumerate(requested, 1):
            target = call.get('url') or call.get('query') or ''
            extra = f' terms={call["terms"]}' if call.get('terms') else ''
            out.append(f'           TOOL   {i}. {call.get("tool")} {target}{extra}')
        done = outcomes[cursor:cursor + len(requested)]
        cursor += len(requested)
        if done:
            parts = [f'{o.get("tool")} {"ok" if o.get("ok") else o.get("error")} {_ms(o.get("ms"))}' for o in done]
            out.extend(_wrap('outcomes (completion order): ' + '; '.join(parts), '                  '))
    if cursor < len(outcomes):
        out.append(f'           {len(outcomes) - cursor} more tool outcomes not attributed to a recorded turn')
    return out


def _stage_lines(stage: dict) -> list[str]:
    name = stage.get('stage')
    if name == 'plan':
        lines = [f'PLAN   kind={stage.get("kind")} status={stage.get("status")}']
        if stage.get('brief'):
            lines += _wrap(f'brief: "{stage["brief"]}"', '                  ')
        for q in stage.get('queries') or []:
            lines.append(f'                  query: {q}')
        for r in stage.get('requirements') or []:
            lines.append(f'                  requirement: {r}')
        return lines
    if name == 'search':
        return [f'SEARCH {stage.get("queries")} queries, {stage.get("leads")} leads from {stage.get("shops_with_leads")} of '
                f'{stage.get("shops_answered")} shops answering, slowest {stage.get("slowest_s")} s']
    if name == 'choose':
        return [f'CHOOSE by {stage.get("by")}: {stage.get("chosen")} of {stage.get("strong")} strong leads, '
                f'{stage.get("shops")} shops']
    if name == 'open':
        lines = [f'OPEN   asked {stage.get("asked")}, opened {stage.get("opened")}, '
                 f'slowed then retried {stage.get("slowed_then_retried")}, late {stage.get("late")}']
        for item in stage.get('unreadable') or []:
            lines.append(f'                  not read: {item}')
        return lines
    if name == 'verify':
        return [f'VERIFY {stage.get("listings")} listings judged in {stage.get("calls")} model calls '
                f'(judged {stage.get("judged")}, stray {stage.get("stray")})']
    rest = {k: v for k, v in stage.items() if k not in ('stage', 'at_s')}
    return [f'{str(name).upper():6} {json.dumps(rest, ensure_ascii=False)}']


def _timeline_stages(rec: dict) -> list[str]:
    """Designs B and C: code-run stages, with model calls placed by their start time."""
    events = []
    for i, stage in enumerate(rec.get('turns') or []):
        events.append((stage.get('at_s') or 0.0, 1, i, _stage_lines(stage)))
    for i, call in enumerate(rec.get('model_calls') or []):
        events.append((call.get('at_s') or 0.0, 0, i, [_model_call_line(call, call.get('role') or 'call')]))
    out = []
    for at, _, _, lines in sorted(events, key=lambda e: (e[0], e[1], e[2])):
        out.append(f'{_secs(at)}  {lines[0]}')
        out.extend(lines[1:])
    outcomes = rec.get('tool_calls') or []
    if outcomes:
        out.append('')
        out.append('  Tool outcomes in completion order (the record keeps no URL per outcome; read pages are listed')
        out.append('  under Observations with URL and time, failed hosts under OPEN above):')
        parts = [f'{o.get("tool")} {"ok" if o.get("ok") else o.get("error")} {_ms(o.get("ms"))}' for o in outcomes]
        out.extend(_wrap('; '.join(parts), '    '))
    return out


def _searches(rec: dict, top: int) -> list[str]:
    out = []
    for s in rec.get('searches') or []:
        failed = s.get('failed') or {}
        out.append(f'  "{s.get("query")}": {s.get("seconds")} s, {s.get("shops_answered")}/{s.get("shops_asked")} shops '
                   f'answered' + (f', {len(failed)} failed ({", ".join(sorted(set(failed.values())))})' if failed else ''))
        for hit in (s.get('top') or [])[:top]:
            out.append(f'      {hit.get("shop")}: {_short(hit.get("title"), 70)} - '
                       f'{_usd(hit.get("price")) if hit.get("price") is not None else "no price in index"}')
            out.append(f'        {hit.get("url")}')
    return out


def _observations(rec: dict) -> list[str]:
    out = []
    for obs in rec.get('observations') or []:
        out.append(f'  [{obs.get("obs")}] {obs.get("kind")} from {obs.get("shop_id")} at {obs.get("observed_at")} '
                   f'sha256 {str(obs.get("sha256"))[:12]}')
        out.append(f'       {obs.get("url")}')
        product = obs.get('product')
        if product:
            out.append(f'       "{_short(product.get("title"), 88)}" (source {product.get("source")}, '
                       f'condition {product.get("condition") or "not stated"})')
            for v in product.get('variants') or []:
                stock = {True: 'in stock', False: 'out of stock', None: 'stock unknown'}.get(v.get('available'), v.get('available'))
                price = 'price unknown' if v.get('price') is None else f'{v.get("currency") or "?"} {v.get("price")}'
                out.append(f'       variant {v.get("variant_id")}: {price}, {stock} ("{v.get("stock_text")}"), '
                           f'condition {v.get("condition") or "not stated"}')
            if product.get('description'):
                out.extend(_wrap(f'description: "{_short(product["description"], 300)}"', '       '))
        elif obs.get('excerpt') is not None:
            out.extend(_wrap(f'excerpt: "{_short(obs.get("excerpt"), 200)}"', '       '))
            if obs.get('quoted'):
                out.append(f'       quoted: {obs.get("quoted")}')
    return out


def _proposed(rec: dict) -> list[str]:
    out = []
    for p in rec.get('proposed') or []:
        identity = p.get('identity') or p.get('match')
        reason = p.get('identity_reason') or p.get('reason')
        out.append(f'  {p.get("obs")} variant {p.get("variant_id")}: {identity}, condition {p.get("condition")}'
                   + (f' (quote "{p.get("condition_quote")}")' if p.get('condition_quote') else ''))
        if reason:
            out.extend(_wrap(f'reason: "{reason}"', '      '))
        for r in p.get('requirements') or []:
            out.append(f'      requirement "{r.get("requirement")}": {r.get("status")}'
                       + (f', quote "{_short(r.get("quote"), 60)}" from {r.get("evidence_obs")}' if r.get('quote') else ''))
    return out


def _checked(rec: dict) -> list[str]:
    out = []
    for o in rec.get('offers') or []:
        verdict = 'VERIFIED (complete)' if o.get('complete') else 'not verified'
        price = 'price unknown' if o.get('price') is None else f'{o.get("currency") or "?"} {o.get("price")}'
        out.append(f'  {str(o.get("tier")).upper():12} {o.get("shop")}: {price}, {o.get("identity")}, '
                   f'condition {o.get("condition")}, {"in stock" if o.get("in_stock") else "not in stock" if o.get("in_stock") is False else "stock unknown"} -> {verdict}')
        out.append(f'      {_short(o.get("variant") or o.get("title"), 92)}')
        for gap in o.get('gaps') or []:
            out.append(f'      gap: {gap}')
        for d in o.get('downgrades') or []:
            out.append(f'      downgrade: {d}')
        for ev in o.get('evidence') or []:
            out.append(f'      rests on {ev.get("obs")}: {ev.get("source")} read at {ev.get("observed_at")}, '
                       f'sha256 {str(ev.get("sha256"))[:12]}')
            out.append(f'        {ev.get("read") or ev.get("url")}')
        for r in o.get('requirements') or []:
            if r.get('quote'):
                out.append(f'      requirement "{r.get("requirement")}" {r.get("status")}: quote "{_short(r.get("quote"), 60)}" '
                           f'in {r.get("obs")}')
            else:
                out.append(f'      requirement "{r.get("requirement")}" {r.get("status")} (no quote)')
    return out


def _totals(rec: dict) -> list[str]:
    calls = rec.get('model_calls') or []
    tin = sum(int(((c.get('usage') or {}).get('tokens') or {}).get('input_tokens') or 0) for c in calls)
    tout = sum(int(((c.get('usage') or {}).get('tokens') or {}).get('output_tokens') or 0) for c in calls)
    known = [_dec((c.get('usage') or {}).get('actual_usd')) for c in calls
             if (c.get('usage') or {}).get('billing') == 'known']
    unknown = len(calls) - len(known)
    spend = rec.get('spend') or {}
    line = (f'  {len(calls)} model calls, {tin} input + {tout} output tokens, '
            f'USD {sum((k for k in known if k is not None), Decimal("0"))} from calls with known billing')
    if unknown:
        line += f' ({unknown} calls with billing not known: not counted as zero)'
    return [line,
            f'  ledger: settled {_usd(spend.get("settled_usd"))}, uncertain {_usd(spend.get("uncertain_usd"))}',
            f'  {len(rec.get("tool_calls") or [])} tool calls, {rec.get("retailer_requests")} retailer requests, '
            f'{rec.get("seconds")} s, fallback {rec.get("fallback")}']


def _price_scope(rec: dict) -> str:
    """The price scope: ``price_scope`` in newer records (#522); older records wrote it over ``scope``."""
    if rec.get('price_scope'):
        return rec['price_scope']
    return rec.get('scope') if isinstance(rec.get('scope'), str) else None


def render(row: dict, *, top_hits: int = 3) -> str:
    rec = row.get('record') or {}
    req = rec.get('request') or {}
    arm = row.get('arm') or rec.get('arm')
    lines = [
        '=' * WIDTH,
        f'RUN {rec.get("run_id")}   model {row.get("model")}   design {arm}   request {row.get("id")}',
        f'prompt {rec.get("prompt_version")}   scope {_price_scope(rec)}   status {rec.get("status")}',
        '=' * WIDTH,
        '',
        '1. REQUEST',
        *_wrap(f'"{req.get("text")}"', '  '),
        f'  category: {req.get("category") or "not given"}',
        '',
        '2. TIMELINE (seconds from the start of the run)',
        *(_timeline_turns(rec) if arm == 'A' else _timeline_stages(rec)),
        '',
        f'   Searches ({len(rec.get("searches") or [])}), top {top_hits} hits each:',
        *_searches(rec, top_hits),
        '',
        f'3. OBSERVATIONS read in this run ({len(rec.get("observations") or [])})',
        *_observations(rec),
        '',
        '4a. MODEL PROPOSED (claims, before the code checker)',
        *(_proposed(rec) or ['  nothing proposed']),
        '',
        '4b. CODE CHECKER DECIDED (what the buyer is told is true, and what each claim rests on)',
        *(_checked(rec) or ['  no offers']),
        '',
        '5. FINAL ANSWER',
        f'  status: {rec.get("status")}' + (f'   question: {rec.get("question")}' if rec.get('question') else ''),
        *_wrap(rec.get('message') or '', '  | '),
    ]
    if rec.get('warnings'):
        lines += ['', '  warnings:', *[f'  - {w}' for w in rec['warnings']]]
    lines += ['', '6. TOTALS', *_totals(rec), '']
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Render one scout run record as a readable timeline.')
    parser.add_argument('runs', help='runs file (.jsonl.gz or .jsonl), e.g. results/1-choosing-a-design/data/runs/sol62.jsonl.gz')
    parser.add_argument('arm', help='design: A, B or C')
    parser.add_argument('id', help='request id, e.g. E09')
    parser.add_argument('--top-hits', type=int, default=3, help='search hits shown per query (default 3)')
    args = parser.parse_args(argv)
    try:
        row = load_record(args.runs, args.arm, args.id)
    except (LookupError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    text = render(row, top_hits=args.top_hits)
    out = sys.stdout
    if hasattr(out, 'reconfigure'):
        out.reconfigure(encoding='utf-8')
    out.write(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
