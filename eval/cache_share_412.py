"""Cached share of input tokens, and what it saves, per role, per call and per run (#412).

The run records keep each model call's input and output tokens and its settled cost, but not how many input
tokens the provider read from its prompt cache or wrote to it. The shared ledger keeps those for every attempt
(``provider_usage.tokens``: ``cached_tokens``, ``cache_write_tokens``). So there are two steps:

    python eval/cache_share_412.py fetch --records acceptance/scout/eval-289/runs/sol62.jsonl.gz \\
        --out acceptance/scout/caching-412/ledger-289.json.gz
    python eval/cache_share_412.py report --records 289=acceptance/scout/eval-289/runs/sol62.jsonl.gz \\
        --ledger acceptance/scout/caching-412/ledger-289.json.gz [--calls] [--json <summary.json>]
    python eval/cache_share_412.py prefix

``fetch`` reads the model attempts of every run's ledger job (read-only) and keeps only counts, money, status and
the route's rates: no prompt, answer or credential. ``report`` works offline from the records and that file. It
prints Markdown tables and can write a JSON summary. Several ``--records LABEL=PATH`` give one section each; with
exactly two labels (before and after) it also pairs the runs by request id. ``prefix`` estimates each role's fixed
leading text in tokens, offline, to compare with the route's 1,024-token minimum.

Records are a ``.jsonl.gz`` of ``{"model", "arm", "id", "set", "record"}`` lines (as in ``eval-289/runs``) or a
folder of ``eval/run_scout.py`` reports (``<id>.json``, also in arm sub-folders).

A ledger attempt is joined to a record's model call by equal input tokens, output tokens and settled USD. Money is
Decimal. Unknown stays unknown, never zero: a call without known usage, or whose cached count is not in the
ledger, is left out of the token sums and shares and counted in ``calls_usage_unknown`` / ``calls_cache_unknown``.
Prices are each attempt's own rates from the ledger (USD per million tokens): ``input`` for tokens neither read
nor written, ``cached`` for tokens read from the cache, ``cache_write`` for tokens written to it.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
MILLION = Decimal(1_000_000)
SHARE = Decimal('0.001')
USD = Decimal('0.0000001')
BREAK_MARGIN = 128   # a later loop call reading fewer than (previous input - this) tokens lost its prefix
NOW_MARGIN = 64      # tokens of the previous call's per-call tail ("now" block, closing brackets) never reusable
NOT_APPLICABLE = 'n/a'   # the append estimate where no call it covers exists (a first call, design C)


def load_records(path) -> list[dict]:
    """The runs in a ``.jsonl(.gz)`` records file or a folder of run_scout reports."""
    p = Path(path)
    if p.is_dir():
        out = []
        for f in sorted(p.rglob('*.json')):
            rec = json.loads(f.read_text(encoding='utf-8'))
            if isinstance(rec, dict) and 'model_calls' in rec:
                out.append(dict(arm=rec.get('arm'), id=(rec.get('request') or {}).get('id') or f.stem,
                                set=None, record=rec))
        return out
    opener = gzip.open if p.suffix == '.gz' else open
    with opener(p, 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def job_id(record: dict) -> str | None:
    return (record.get('spend') or {}).get('ledger_job') or record.get('run_id')


def ledger_rows(attempts) -> list[dict]:
    """The model attempts of one ledger job, oldest first, reduced to counts, money, status and rates."""
    rows = []
    for a in attempts:
        if a.get('kind') != 'model':
            continue
        u = a.get('provider_usage') or {}
        rows.append(dict(created=a.get('created'), ledger_status=a.get('status'), status=u.get('status'),
                         billing=u.get('billing'), prompt_version=u.get('prompt_version'), tokens=u.get('tokens'),
                         actual_usd=u.get('actual_usd'), reserved_usd=u.get('reserved_usd'),
                         pricing=u.get('pricing'), latency_ms=u.get('latency_ms')))
    return sorted(rows, key=lambda r: (r['created'] is None, r['created'] or 0))


def fetch(records: list[dict], ledger) -> dict:
    """Every run's ledger model attempts, keyed by ledger job id."""
    out = {}
    for entry in records:
        job = job_id(entry['record'])
        if job and job not in out:
            out[job] = ledger_rows(ledger.job_attempts(job))
    return out


def write_ledger(path: Path, data: dict) -> None:
    """One job per line, sorted; a ``.gz`` file is byte-reproducible (no file name or time in its header)."""
    text = '{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(data[k], sort_keys=True, separators=(",", ":"))}'
                              for k in sorted(data)) + '\n}\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == '.gz':
        with path.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as fh:
            fh.write(text.encode('utf-8'))
    else:
        path.write_text(text, encoding='utf-8')


def read_ledger(path: Path) -> dict:
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as fh:
        return json.load(fh)


def _dec(value) -> Decimal | None:
    return None if value in (None, '') else Decimal(str(value))


def _stage(role: str, nth: int, call: dict) -> str:
    """A finer label inside a role: design A's first call (only a cross-run cache can help it) and later calls;
    design C's orchestrator plan (its first call) and review, which writes the buyer's answer."""
    if role == 'loop':
        return 'first call' if call.get('turn') == 1 and call.get('attempt', 1) == 1 else 'later calls'
    if role == 'orchestrator':
        return 'plan' if nth == 1 else 'review (writes the answer)'
    return role


def calls(entry: dict, rows: list[dict]) -> list[dict]:
    """The run's model calls in record order, each with its ledger cache counts when they can be matched."""
    rec = entry['record']
    arm = entry.get('arm') or rec.get('arm') or '?'
    used: set[int] = set()
    seen: Counter = Counter()
    out = []
    previous = None   # the previous loop call's input tokens (design A), to see where a prefix was lost
    for n, c in enumerate(rec.get('model_calls') or [], 1):
        u = c.get('usage') or {}
        role = c.get('role') or 'loop'
        seen[role] += 1
        tokens = u.get('tokens') if u.get('billing') == 'known' else None
        row = dict(run=rec.get('run_id'), id=entry.get('id'), arm=arm, n=n, role=role,
                   stage=_stage(role, seen[role], c), turn=c.get('turn'), attempt=c.get('attempt'),
                   status=c.get('status'), recovery=bool(c.get('recovery')), ms=c.get('ms'),
                   input_tokens=None, output_tokens=None, cached_tokens=None, cache_write_tokens=None,
                   settled_usd=None, uncertain_usd=None, pricing=None, prefix_lost=None, previous_input=None)
        if tokens:
            row.update(input_tokens=tokens.get('input_tokens'), output_tokens=tokens.get('output_tokens'),
                       settled_usd=u.get('actual_usd'))
            for i, a in enumerate(rows):
                t = a.get('tokens') or {}
                if i in used or t.get('input_tokens') != row['input_tokens'] \
                        or t.get('output_tokens') != row['output_tokens'] \
                        or _dec(a.get('actual_usd')) != _dec(row['settled_usd']):
                    continue
                used.add(i)
                row.update(cached_tokens=t.get('cached_tokens'), cache_write_tokens=t.get('cache_write_tokens'),
                           pricing=a.get('pricing'))
                break
        elif u.get('billing') == 'unknown':
            row['uncertain_usd'] = u.get('reserved_usd')
        if role == 'loop':
            row['previous_input'] = previous
            if previous is not None and row['cached_tokens'] is not None:
                row['prefix_lost'] = row['cached_tokens'] < previous - BREAK_MARGIN
            previous = row['input_tokens']
        out.append(row)
    return out


def money(row: dict) -> dict | None:
    """One call's input cost split by cache use, at its route's rates (Decimal USD), or None when unknown.

    ``net_saving_usd`` is what caching changed against sending every input token at the plain input rate:
    the reads' saving less the writes' premium."""
    p = row.get('pricing')
    i, o, c, w = row['input_tokens'], row['output_tokens'], row['cached_tokens'], row['cache_write_tokens']
    if not p or None in (i, o, c, w):
        return None
    rate = {k: Decimal(str(p[k])) for k in ('input', 'cached', 'cache_write', 'output')}
    plain = i - c - w
    input_usd = (plain * rate['input'] + c * rate['cached'] + w * rate['cache_write']) / MILLION
    read_saving = c * (rate['input'] - rate['cached']) / MILLION
    write_premium = w * (rate['cache_write'] - rate['input']) / MILLION
    request = Decimal(str(p.get('request') or '0'))
    return dict(input_usd=input_usd, read_saving_usd=read_saving, write_premium_usd=write_premium,
                net_saving_usd=read_saving - write_premium,
                estimate_usd=input_usd + o * rate['output'] / MILLION + request)


def append_saving(row: dict) -> Decimal | None:
    """An estimate, not a measurement: what a design A call would have saved had it read the previous call's whole
    prompt (less ``NOW_MARGIN``) from the cache, as a conversation of appended messages could. The tokens it wrote
    instead would be read at the cached rate rather than written at the cache-write rate. It covers only design A
    calls after a run's first call (``applies_append``); None when its inputs are unknown."""
    m, prev = money(row), row.get('previous_input')
    if m is None or prev is None:
        return None
    moved = min(row['cache_write_tokens'], max(0, prev - NOW_MARGIN - row['cached_tokens']))
    rate = {k: Decimal(str(row['pricing'][k])) for k in ('cached', 'cache_write')}
    return moved * (rate['cache_write'] - rate['cached']) / MILLION


def applies_append(row: dict) -> bool:
    """Whether the appended-messages estimate covers this call: design A's loop, after the run's first call."""
    return row['role'] == 'loop' and row['stage'] == 'later calls'


def share(part: int, whole: int) -> Decimal | None:
    return None if not whole else (Decimal(part) / Decimal(whole)).quantize(SHARE)


def summarize(rows: list[dict]) -> dict:
    """Totals over calls. Token sums, shares and the cache money cover only calls whose input, output, cached and
    written counts are all known; settled USD covers every call with known usage; uncertain USD is the reservation
    kept for a call whose usage is unknown. A total with no known call behind it is None (unknown), never 0. The
    append estimate is ``NOT_APPLICABLE`` when no call it covers is present (first calls, design C), and None when
    it covers calls but none of their inputs are known."""
    known = [r for r in rows if r['input_tokens'] is not None]
    full = [r for r in known if r['cached_tokens'] is not None and r['cache_write_tokens'] is not None]
    parts = [m for m in (money(r) for r in full) if m is not None]
    total = lambda key: sum((m[key] for m in parts), Decimal(0)) if parts else None  # noqa: E731
    tokens = {k: (sum(r[k] for r in full) if full else None)
              for k in ('input_tokens', 'cached_tokens', 'cache_write_tokens', 'output_tokens')}
    applies = [r for r in rows if applies_append(r)]
    estimates = [v for v in (append_saving(r) for r in applies) if v is not None]   # None: inputs unknown
    append = (NOT_APPLICABLE if not applies else sum(estimates, Decimal(0)) if estimates else None)
    settled = [_dec(r['settled_usd']) for r in known if r['settled_usd'] is not None]
    lost = [r for r in rows if r.get('prefix_lost') is not None]
    return dict(calls=len(rows), calls_usage_unknown=len(rows) - len(known),
                calls_cache_unknown=len(known) - len(full), **tokens,
                cached_share=share(tokens['cached_tokens'], tokens['input_tokens']),
                write_share=share(tokens['cache_write_tokens'], tokens['input_tokens']),
                settled_usd=sum(settled, Decimal(0)) if settled else None,
                uncertain_usd=sum((_dec(r['uncertain_usd']) for r in rows if r['uncertain_usd']), Decimal(0)),
                input_usd=total('input_usd'), read_saving_usd=total('read_saving_usd'),
                write_premium_usd=total('write_premium_usd'), net_saving_usd=total('net_saving_usd'),
                estimate_matches=sum(1 for r, m in zip(full, (money(r) for r in full))
                                     if m is not None and r['settled_usd'] is not None
                                     and m['estimate_usd'].quantize(USD) == _dec(r['settled_usd']).quantize(USD)),
                prefix_checked=len(lost), prefix_lost=sum(1 for r in lost if r['prefix_lost']),
                append_saving_estimate_usd=append, append_estimate_calls=len(applies),
                append_estimate_unknown=len(applies) - len(estimates))


def timing(record: dict) -> dict:
    """Design A: seconds from the run's start to the end of its first completed model call and to the call that
    wrote the final answer (None when the model never finished), and the whole run."""
    turns = [t for t in record.get('turns') or [] if 'turn' in t]
    final = next((t.get('at_s') for t in turns if t.get('finished')), None)
    return dict(first_call_s=turns[0].get('at_s') if turns else None, final_answer_s=final,
                run_s=record.get('seconds'))


def run_row(entry: dict, rows: list[dict]) -> dict:
    rec = entry['record']
    return dict(id=entry.get('id'), arm=entry.get('arm') or rec.get('arm'), run=rec.get('run_id'),
                status=rec.get('status'), prompt_version=rec.get('prompt_version'),
                fallback=rec.get('fallback'), **(timing(rec) if (entry.get('arm') or rec.get('arm')) == 'A' else {}),
                **summarize(rows))


def section(records: list[dict], ledger: dict) -> dict:
    """Per-role groups, per-run rows and per-call rows for one set of records."""
    runs, every = [], []
    for entry in records:
        rows = calls(entry, ledger.get(job_id(entry['record'])) or [])
        every += rows
        runs.append(run_row(entry, rows))
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in every:
        groups[f"{r['arm']} | all roles"].append(r)
        groups[f"{r['arm']} | {r['role']}"].append(r)
        if r['stage'] != r['role']:
            groups[f"{r['arm']} | {r['role']}: {r['stage']}"].append(r)
    by_arm: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        by_arm[r['arm']].append(r)
    return dict(groups={k: summarize(v) for k, v in sorted(groups.items())},
                per_run={arm: spread(rows) for arm, rows in sorted(by_arm.items())},
                runs=runs, calls=every)


def spread(runs: list[dict]) -> dict:
    """Mean and median over runs of cost, cached share and (design A) time to the first call and final answer."""
    def stats(values, places):
        values = [v for v in values if v is not None]
        if not values:
            return None
        q = Decimal(1).scaleb(-places)
        return dict(n=len(values), mean=(sum(values, Decimal(0)) / len(values)).quantize(q),
                    median=Decimal(statistics.median(values)).quantize(q))
    out = dict(runs=len(runs),
               settled_usd=stats([r['settled_usd'] for r in runs], 7),
               cached_share=stats([r['cached_share'] for r in runs], 3),
               net_saving_usd=stats([r['net_saving_usd'] for r in runs], 7))
    if any('first_call_s' in r for r in runs):
        out.update(first_call_s=stats([_dec(r.get('first_call_s')) for r in runs], 1),
                   final_answer_s=stats([_dec(r.get('final_answer_s')) for r in runs], 1),
                   run_s=stats([_dec(r.get('run_s')) for r in runs], 1))
    return out


def pairs(before: dict, after: dict) -> list[dict]:
    """Runs of the same request id in two sections, side by side."""
    a = {r['id']: r for r in after['runs']}
    keys = ('settled_usd', 'cached_share', 'input_tokens', 'cached_tokens', 'cache_write_tokens', 'calls',
            'first_call_s', 'final_answer_s', 'run_s', 'status')
    return [dict(id=b['id'], before={k: b.get(k) for k in keys}, after={k: a[b['id']].get(k) for k in keys})
            for b in before['runs'] if b['id'] in a]


def jsonable(value):
    if isinstance(value, Decimal):
        return format(value.normalize() if value == value.to_integral() else value, 'f')
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    return value


def _f(value, places=4):
    if value is None:
        return 'unknown'
    if isinstance(value, Decimal):
        return format(value.quantize(Decimal(1).scaleb(-places)), 'f')
    return str(value)


def _pct(value):
    return 'unknown' if value is None else f'{(value * 100).quantize(Decimal("0.1"))}%'


def markdown(label: str, sec: dict, *, with_calls: bool = False) -> str:
    out = [f'## {label}', '', '### Per role', '',
           '| Group | Calls | Unknown | Input tokens | Cached | Written | Cached share | Written share | '
           'Settled USD | Read saving USD | Write premium USD | Net saving USD | Lost prefixes | '
           'Append estimate USD |',
           '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for name, g in sec['groups'].items():
        out.append(f"| {name} | {g['calls']} | {g['calls_usage_unknown'] + g['calls_cache_unknown']} | "
                   f"{_f(g['input_tokens'])} | {_f(g['cached_tokens'])} | {_f(g['cache_write_tokens'])} | "
                   f"{_pct(g['cached_share'])} | {_pct(g['write_share'])} | {_f(g['settled_usd'])} | "
                   f"{_f(g['read_saving_usd'])} | {_f(g['write_premium_usd'])} | {_f(g['net_saving_usd'])} | "
                   f"{g['prefix_lost']}/{g['prefix_checked']} | {_f(g['append_saving_estimate_usd'])} |")
    out += ['', '### Per run (mean / median)', '']
    for arm, s in sec['per_run'].items():
        places = lambda k: 4 if 'usd' in k else 3 if 'share' in k else 1  # noqa: E731
        parts = [f"{k}: {_f(v['mean'], places(k))} / {_f(v['median'], places(k))}"
                 for k, v in s.items() if isinstance(v, dict)]
        out.append(f"- {arm} ({s['runs']} runs): " + '; '.join(parts))
    out += ['', '| Run | Arm | Status | Calls | Input | Cached | Share | Settled USD | First call s | Final s | Run s |',
            '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in sec['runs']:
        out.append(f"| {r['id']} | {r['arm']} | {r['status']} | {r['calls']} | {_f(r['input_tokens'])} | "
                   f"{_f(r['cached_tokens'])} | {_pct(r['cached_share'])} | {_f(r['settled_usd'])} | "
                   f"{_f(r.get('first_call_s'))} | {_f(r.get('final_answer_s'))} | {_f(r.get('run_s'))} |")
    if with_calls:
        out += ['', '### Per call', '',
                '| Run | Call | Role | Turn | Status | Input | Cached | Written | Share | Settled USD | ms | Prefix lost |',
                '|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---|']
        for c in sec['calls']:
            out.append(f"| {c['id']} | {c['n']} | {c['role']}: {c['stage']} | {c['turn'] or ''} | {c['status']} | "
                       f"{_f(c['input_tokens'])} | {_f(c['cached_tokens'])} | {_f(c['cache_write_tokens'])} | "
                       f"{_pct(share(c['cached_tokens'], c['input_tokens'])) if c['cached_tokens'] is not None else 'unknown'} | "
                       f"{_f(_dec(c['settled_usd']), 7)} | {_f(c['ms'])} | "
                       f"{'' if c['prefix_lost'] is None else ('yes' if c['prefix_lost'] else 'no')} |")
    return '\n'.join(out) + '\n'


MIN_CACHED_PREFIX = 1024   # tokens: the route's (GPT-5.6 and later) minimum cacheable prompt prefix


def tokens_estimate(text: str) -> tuple[int, str]:
    """Token count by tiktoken's o200k_base when installed, else the documented chars/4 rule."""
    try:
        import tiktoken
        return len(tiktoken.get_encoding('o200k_base').encode(text)), 'o200k_base'
    except Exception:  # noqa: BLE001 - not installed, or no encoding file offline
        return -(-len(text) // 4), 'chars/4'


def prefixes() -> list[dict]:
    """The fixed text at the start of each role's request: system prompt plus the output schema, and for design A
    also the user message's fixed keys (directory and limits). Offline: no shop, ledger or model is contacted."""
    sys.path.insert(0, str(ROOT))
    from app.model_provider import _schema
    from app.scout import pipeline as pl
    from app.scout.agent import RunConfig, Step, listed_prompt
    from app.scout.shops import load as load_shops   # offline: TECHSCOUT_SHOPS_FILE names an exported directory
    shops = [s for s in load_shops() if s.enabled and not getattr(s, 'trial', False)]
    fixed = json.dumps(dict(directory=[dict(id=s.shop_id, name=s.name, platform=s.platform, city=s.city)
                                       for s in shops],
                            limits=dict(max_turns=RunConfig().max_turns,
                                        note='Each turn is one model call; finish before turns run out.')),
                       ensure_ascii=False)
    system = listed_prompt() + json.dumps(_schema(Step))
    parts = [('A loop', 'system prompt + schema', system),
             ('A loop', 'system prompt + schema + directory and limits (inside the one user message)',
              system + fixed[:-1]),
             ('C orchestrator: plan', 'system prompt + schema', pl.ORCH_PROMPT + json.dumps(_schema(pl.OrchPlan))),
             ('C orchestrator: review', 'system prompt + schema', pl.REVIEW_PROMPT + json.dumps(_schema(pl.Review))),
             ('C search_agent: queries', 'system prompt + schema',
              pl.SEARCH_QUERY_PROMPT + json.dumps(_schema(pl.Queries))),
             ('C search_agent: pick', 'system prompt + schema', pl.SEARCH_PICK_PROMPT + json.dumps(_schema(pl.Picks))),
             ('C verifier', 'system prompt + schema', pl.VERIFY_PROMPT + json.dumps(_schema(pl.Judgements)))]
    out = []
    for role, part, text in parts:
        n, method = tokens_estimate(text)
        out.append(dict(role=role, part=part, chars=len(text), tokens=n, method=method))
    return out


def _labelled(values: list[str]) -> list[tuple[str, Path]]:
    out = []
    for v in values:
        label, _, path = v.partition('=')
        out.append((label, Path(path)) if path else (Path(v).stem, Path(v)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('fetch', help='read the runs\' model attempts from the shared ledger (read-only)')
    f.add_argument('--records', nargs='+', required=True)
    f.add_argument('--out', required=True)
    r = sub.add_parser('report', help='offline tables from records and a fetched ledger file')
    r.add_argument('--records', nargs='+', required=True, help='LABEL=PATH (or PATH)')
    r.add_argument('--ledger', nargs='+', required=True)
    r.add_argument('--arm', nargs='*', help='only these arms')
    r.add_argument('--json', help='write the summary here')
    r.add_argument('--calls', action='store_true', help='include per-call rows (tables and JSON)')
    sub.add_parser('prefix', help='estimate each role\'s fixed leading text in tokens (offline)')
    args = ap.parse_args(argv)
    if args.cmd == 'prefix':
        rows = prefixes()
        print('| Role | Fixed part | Characters | Tokens (est.) | Method | At least 1,024 |')
        print('|---|---|---:|---:|---|---|')
        for p in rows:
            print(f"| {p['role']} | {p['part']} | {p['chars']} | {p['tokens']} | {p['method']} | "
                  f"{'yes' if p['tokens'] >= MIN_CACHED_PREFIX else 'no'} |")
        return 0
    if args.cmd == 'fetch':
        sys.path.insert(0, str(ROOT))
        from app.accounting import Ledger
        ledger = Ledger.configured()
        records = [e for p in args.records for e in load_records(p)]
        data = fetch(records, ledger)
        write_ledger(Path(args.out), data)
        print(json.dumps(dict(jobs=len(data), model_attempts=sum(len(v) for v in data.values()),
                              jobs_without_attempts=sorted(k for k, v in data.items() if not v))))
        return 0
    ledger: dict = {}
    for path in args.ledger:
        ledger.update(read_ledger(Path(path)))
    sections = {}
    for label, path in _labelled(args.records):
        records = [e for e in load_records(path) if not args.arm or (e.get('arm') or e['record'].get('arm')) in args.arm]
        sections[label] = section(records, ledger)
        print(markdown(label, sections[label], with_calls=args.calls))
    summary = {label: dict(groups=s['groups'], per_run=s['per_run'], runs=s['runs'],
                           **(dict(calls=[{k: v for k, v in c.items() if k != 'pricing'} for c in s['calls']])
                              if args.calls else {}))
               for label, s in sections.items()}
    if len(sections) == 2:
        before, after = sections.values()
        summary['pairs'] = pairs(before, after)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(jsonable(summary), indent=1, ensure_ascii=False) + '\n',
                                   encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
