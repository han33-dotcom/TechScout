"""Comparison #612: two blind graders and a tie-break over the transcripts and the saved pages.

Each transcript becomes one dossier without the product's name, formatting or tracking words, under a random id and in
a random order. Gemini 4 Carbon and Grok 4.7 mark every dossier; Qwen4 Max marks it when their verdicts or a pick's
goodness differ. Each field is then decided by the majority; where there is none, Qwen4 Max's grade stands. Blinding is
imperfect: style, links and an assistant's own notices can give a product away.

    python -m eval.grade_compare estimate TRANSCRIPTS --evidence DIR --items FILE
    python -m eval.grade_compare grade    TRANSCRIPTS --evidence DIR --items FILE --out DIR --max-usd 12 \
        --already-usd 14.20 --live
    python -m eval.grade_compare sample   TRANSCRIPTS --evidence DIR --items FILE --out DIR

``--items`` is the #610 file, given at run time and never read before the runs end. Every paid call is reserved and
settled in the shared ledger. ``--already-usd`` is what the runs have booked: grading stops where the plan's $80 would
be passed, or at ``--max-usd`` if lower. A restart continues from the saved grades and spending.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import functools
import hashlib
import json
import os
from pathlib import Path
import random
import secrets
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import comparison_610 as c610  # noqa: E402
from eval import grade_blind as gb  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import grade_marks as gm  # noqa: E402

RUBRIC = ROOT / 'results' / 'grading-guides' / 'rubric-comparison.md'
PLAN_USD = Decimal(80)
# The routes of #309. Rates are USD per million tokens at each pinned provider, read from OpenRouter's endpoint list on
# 3 Dec 2026: Gemini costs twice what it did on 29 Nov.
GRADERS = {**gb.GRADERS, 'g1': dict(gb.GRADERS['g1'], rates=dict(input='4.00', cached='0.20', cache_write='0.375',
                                                               output='20.00'))}
PRICING_CHECKED_ON = '2026-12-03'
PRICING_MAX_AGE_DAYS = 2
EXPECTED_OUTPUT_TOKENS = 1500          # the pilot's calls used 150 to 2,200, with a mean of about 600
UNSETTLED_SHARE = Decimal('0.05')      # calls that time out keep their whole reservation; 1 of the pilot's 42 did
MAX_INPUT_BYTES = 80_000
MAX_OUTPUT_TOKENS = 6_000
TIMEOUT_SECONDS = 60                   # the provider's cap; 50 s timed out every Grok 4.7 call on 4 Dec (#614)
LONGEST_SECONDS = 75                   # --timeout-seconds: a recorded departure for dossiers too long for 60 s;
#                                        a grading call is a buyer job, which the ledger holds for under 90 s from its opening
RETRIES = 1


class Spend(gb.Spend):
    """The ceiling, kept in a file: a hold is written before the call, so a crash leaves it as uncertain spending."""

    def __init__(self, ceiling: Decimal, path: Path):
        super().__init__(ceiling)
        self.settled = threading.Condition(self.lock)
        self.path, held = path, {}
        if path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                if row['event'] == 'hold':
                    held[row['id']] = Decimal(row['usd'])
                else:
                    held.pop(row['id'])
                    self.known += Decimal(row['known'])
                    self.uncertain += Decimal(row['uncertain'])
        self.uncertain += sum(held.values(), Decimal(0))

    def _write(self, **row):
        with self.lock, self.path.open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(json.dumps(row) + '\n')

    def start(self, bound: Decimal) -> str:
        with self.settled:
            # Holds of calls in flight clear when they settle, usually for far less: wait for them. Only money really
            # spent (or of unknown cost) stops the run.
            while not self.stopped and self.held and self.known + self.uncertain + self.held + bound > self.ceiling:
                self.settled.wait()
            if not self.stopped and self.known + self.uncertain + self.held + bound > self.ceiling:
                self.stopped = f'USD ceiling {self.ceiling} reached (spent {self.known}, uncertain {self.uncertain})'
            if self.stopped:
                raise gb.BudgetStop(self.stopped)
            self.held += bound
        i = secrets.token_hex(8)
        self._write(event='hold', id=i, usd=str(bound))
        return i

    def end(self, i: str, bound: Decimal, call: gb.Call):
        known = call.usd if call.usd is not None else Decimal(0)
        unsure = Decimal(0) if call.usd is not None else (call.reserved or bound)   # unknown is never zero
        with self.lock:
            self.held -= bound
            self.known += known
            self.uncertain += unsure
            self.settled.notify_all()
        self._write(event='end', id=i, known=str(known), uncertain=str(unsure), status=call.status)


class Cache(gb.Cache):
    def get(self, key):
        row = self.rows.get(key)
        return gm.Marks.model_validate(row['grade']) if row else None


def grade_one(grader: gb.Grader, instructions: str, d: gm.Dossier, cache: Cache, spend: Spend) -> gm.Marks | None:
    key = cache.key(grader.name, grader.route, instructions, d.case, d.text)
    found = cache.get(key)
    if found:
        return found
    for _ in range(1 + grader.retries):
        hold = spend.start(grader.bound)
        call = gb.Call(None, 'error', None)
        try:
            call = grader.call(instructions, d.case, d.text)
        except Exception as exc:      # one broken call never loses the others; its money stays uncertain
            call.status = f'error: {type(exc).__name__}'
        finally:
            spend.end(hold, grader.bound, call)
        if call.status in ('budget_denied', 'insufficient_credits'):
            spend.stop(call.status)
            raise gb.BudgetStop(call.status)
        if call.grade is not None:
            cache.put(key, call.grade, call)
            return call.grade
    return None


def run(dossiers: dict[str, gm.Dossier], graders: dict[str, gb.Grader], *, instructions: str, cache: Cache, spend: Spend,
        workers: int = 6) -> list[dict]:
    marks: dict[tuple[str, str], gm.Marks | None] = {}

    def task(job):
        i, name = job
        try:
            marks[job] = grade_one(graders[name], instructions, dossiers[i], cache, spend)
        except gb.BudgetStop:
            marks[job] = None

    def judged(i, g):
        m = marks.get((i, g))
        return gm.judge(m, dossiers[i]) if m else None

    live = [i for i, d in dossiers.items() if not d.no_answer]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(task, [(i, g) for i in live for g in ('g1', 'g2')]))
    ties = [i for i in live if gm.combine(judged(i, 'g1'), judged(i, 'g2'), None)[1] != 'agreement']
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(task, [(i, 'tie') for i in ties]))
    rows = []
    for i, d in dossiers.items():
        js = {g: judged(i, g) for g in ('g1', 'g2', 'tie')}
        final, how = (gm.no_answer(d.case['kind']), 'code') if d.no_answer else gm.combine(*js.values())
        rows.append(dict(id=i, **d.key, language=d.case['language'], expect=d.case['expect'], final=final, decided_by=how,
                         graders=js, marks={g: (marks[(i, g)].model_dump() if marks.get((i, g)) else None) for g in js},
                         cut=d.cut, model=d.model, effort=d.effort, started=d.turns[0]['sent_at'], links=dict(Counter(x['status'] for x in d.links.values())),
                         late_links=sum(x['late'] for x in d.links.values()),
                         seconds=[(gl.utc(t['replied_at']) - gl.utc(t['sent_at'])).total_seconds() for t in d.turns]))
    return rows


def agreement(rows: list[dict]) -> dict:
    """Agreement of the two graders, before the tie-break."""
    pairs = [(r['graders']['g1'], r['graders']['g2']) for r in rows if r['graders']['g1'] and r['graders']['g2']]
    out = dict(n=len(pairs))
    for name, f in (('verdict', lambda j: j['verdict']), ('goodness', lambda j: str(j['goods'])),
                    ('verdict_yes', lambda j: j['yes']['verdict']), ('goodness_yes', lambda j: str(j['yes']['goods'])),
                    ('wrong', lambda j: bool(j['wrong'])), ('unsupported', lambda j: bool(j['unsupported']))):
        a, b = [f(x) for x, _ in pairs], [f(y) for _, y in pairs]
        out[name] = dict(percent=gb.percent_agreement(a, b), kappa=gb.cohen_kappa(a, b))
    return out


def hand_sample(rows: list[dict], seed: int = c610.SEED) -> list[str]:
    """20% drawn across the arms in proportion (largest remainder), plus every item marked with a wrong claim.
    Returned in random order: nothing shows which were drawn and which were marked wrong."""
    rng = random.Random(seed)
    by_arm: dict[str, list[str]] = {}
    for r in sorted(rows, key=lambda r: (r['arm'], r['item'], r['run'])):
        by_arm.setdefault(r['arm'], []).append(r['id'])
    total = -(-len(rows) // 5)
    quota = {a: len(v) * total // len(rows) for a, v in by_arm.items()}
    order = sorted(by_arm, key=lambda a: (-(len(by_arm[a]) * total % len(rows)), a))
    for a in order[:total - sum(quota.values())]:
        quota[a] += 1
    ids = {i for a, v in by_arm.items() for i in rng.sample(v, quota[a])}
    ids |= {r['id'] for r in rows if r['final'] and r['final']['wrong']}
    out = sorted(ids)
    rng.shuffle(out)
    return out


# ---------------------------------------------------------------- live graders --------------------

def live_graders(tag: str, seconds: float = TIMEOUT_SECONDS, max_output_tokens: int = MAX_OUTPUT_TOKENS) -> dict[str, gb.Grader]:
    """OpenRouter graders, each call in its own buyer job in the shared ledger (reserve, then settle). ``seconds``
    above the provider's 60 s cap lifts that cap in this process only: Scout's own calls are not affected."""
    from app.spending.ledger import Ledger
    from app.spending.inference import load_env_file
    from app.spending.model_calls import JobBudget
    from app.spending import openrouter
    from app.spending.openrouter import OpenRouterProvider, _bound
    if not 0 < seconds <= LONGEST_SECONDS:
        raise SystemExit(f'--timeout-seconds must be at most {LONGEST_SECONDS}')
    if seconds > openrouter.CALL_SECONDS_CAP:
        openrouter.CALL_SECONDS_CAP = float(seconds)
    load_env_file(names=('OPENROUTER_API_KEY',))
    ledger, out = Ledger.configured(), {}
    from app.spending.provider_http import post_json
    key = os.environ.get('OPENROUTER_API_KEY')

    def client(payload, read_seconds=None, *, endpoint):
        # The provider's own client reads for its configured 30 s whatever the call's limit (#614): this one reads
        # for the limit given to the call.
        return post_json(endpoint, key, payload, seconds=read_seconds or seconds,
                         headers={'X-OpenRouter-Metadata': 'enabled'}, parse_float=Decimal)
    for name, spec in GRADERS.items():
        settings = route_settings(spec, max_output_tokens)
        timed = functools.partial(client, endpoint=settings.endpoint)
        timed.accepts_read_seconds = True
        provider = OpenRouterProvider(settings, client=timed)

        def call(instructions, case, text, *, provider=provider, name=name):
            job = ledger.open_job(f'grade612-{tag}-{name}-{secrets.token_hex(6)}', 'buyer')
            started = time.monotonic()
            result = provider.generate(instructions, dict(case=case, dossier=text), gm.Marks,
                                       budget=JobBudget(job, seconds=seconds + 10),
                                       timeout_seconds=seconds)
            u = result.usage or {}
            usd = Decimal(u['actual_usd']) if u.get('actual_usd') is not None else None
            if u.get('billing') == 'not_sent':
                usd = Decimal(0)
            return gb.Call(result.value if result.status == 'completed' else None, result.status, usd,
                           Decimal(u['reserved_usd']) if u.get('reserved_usd') else Decimal(0), time.monotonic() - started,
                           dict(model=u.get('actual_model'), provider=u.get('serving_provider'), tokens=u.get('tokens')))
        out[name] = gb.Grader(name, f'{spec["model"]}@{spec["provider"]}:{spec["effort"]}', call,
                              _bound(settings.routes[0].rates, settings), RETRIES)
    return out


def route_settings(spec: dict, max_output_tokens: int = MAX_OUTPUT_TOKENS):
    from app.spending.openrouter import OpenRouterConfig
    families = {s['model'].split('/')[0] for s in GRADERS.values()}
    if len(families) != 3 or {'openai', 'anthropic'} & families:
        raise ValueError('three model families are needed, none under test')
    route = dict(model=spec['model'], provider=spec['provider'], rates=dict(spec['rates'], request='0'),
                 supported_parameters=['max_tokens', 'response_format', 'structured_outputs', 'reasoning'])
    return OpenRouterConfig(enabled=True, purpose='buyer', routes=(route,), data_collection='deny', effort=spec['effort'],
                            max_input_tokens=MAX_INPUT_BYTES, max_output_tokens=max_output_tokens,
                            prompt_version='rubric-comparison', pricing_checked_on=PRICING_CHECKED_ON)


def estimate(dossiers: dict[str, gm.Dossier], instructions: str, tie_share: str = '0.35') -> dict:
    """Expected USD: 3 bytes a token in, EXPECTED_OUTPUT_TOKENS out, no caching. ``high_usd`` adds calls that time out
    and are repeated: plan with it."""
    from app.spending.openrouter import _bound
    live = [d for d in dossiers.values() if not d.no_answer]
    size = [len((instructions + d.text + json.dumps(d.case, ensure_ascii=False)).encode()) for d in live]
    tokens, out, total, high = Decimal(sum(size)) / 3, {}, Decimal(0), Decimal(0)
    for name, spec in GRADERS.items():
        usd = (tokens * Decimal(spec['rates']['input']) + EXPECTED_OUTPUT_TOKENS * len(live) * Decimal(spec['rates']['output'])) / 1_000_000
        share = Decimal(tie_share) if name == 'tie' else Decimal(1)
        usd *= share
        settings = route_settings(spec)
        high += usd + UNSETTLED_SHARE * share * len(live) * _bound(settings.routes[0].rates, settings)
        out[spec['model']] = str(usd.quantize(Decimal('0.01')))
        total += usd
    return dict(dossiers=len(dossiers), graded=len(live), largest_bytes=max(size, default=0),
                cut=sum(d.cut for d in dossiers.values()), usd=out, total_usd=str(total.quantize(Decimal('0.01'))),
                high_usd=str(high.quantize(Decimal('0.01'))))


def ceiling(max_usd: Decimal, already: Decimal) -> Decimal:
    if not (max_usd.is_finite() and already.is_finite()) or max_usd <= 0 or already < 0:
        raise ValueError('the amounts must be known and not negative')
    left = min(max_usd, PLAN_USD - already)
    if left <= 0:
        raise ValueError(f'the runs already booked ${already} of the ${PLAN_USD} plan')
    return left


def save(out: Path, rows: list[dict], spend: Spend) -> None:
    meta = dict(graded_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), dossiers=len(rows),
                rubric_sha256=hashlib.sha256(RUBRIC.read_bytes()).hexdigest(),
                graders={k: dict(model=v['model'], provider=v['provider'], effort=v['effort']) for k, v in GRADERS.items()},
                known_usd=str(spend.known), uncertain_usd=str(spend.uncertain), stopped=spend.stopped,
                decided_by=dict(Counter(r['decided_by'] for r in rows)), agreement=agreement(rows))
    (out / 'grades.json').write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False, indent=1) + '\n',
                                     encoding='utf-8', newline='\n')


def write_sample(out: Path, rows: list[dict], dossiers: dict[str, gm.Dossier], instructions: str) -> int:
    folder = out / 'hand'
    folder.mkdir(exist_ok=False)
    (folder / 'rubric.md').write_text(instructions, encoding='utf-8')
    ids = hand_sample(rows)
    for i in ids:
        d = dossiers[i]
        (folder / f'{i}.md').write_text(f'# {i}\n\n## Case\n{json.dumps(d.case, ensure_ascii=False, indent=1)}\n\n{d.text}\n',
                                        encoding='utf-8')
    # For each: {"verdict": "PASS|PARTIAL|FAIL", "goods": [true, ...], "wrong": true|false}. The hand check may open a link
    # the reader could not; "goods" then says what it found for that pick.
    (folder / 'hand.json').write_text(json.dumps(dict.fromkeys(ids), indent=1), encoding='utf-8')
    return len(ids)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='command', required=True)
    for name in ('estimate', 'grade', 'sample'):
        s = sub.add_parser(name)
        s.add_argument('transcripts', type=Path)
        s.add_argument('--evidence', type=Path, required=True)
        s.add_argument('--items', type=Path, required=True, help='the #610 file, after the runs')
        if name != 'estimate':
            s.add_argument('--out', type=Path, required=True)
        if name == 'grade':
            s.add_argument('--max-usd', type=Decimal, required=True)
            s.add_argument('--already-usd', type=Decimal, required=True)
            s.add_argument('--live', action='store_true', help='really pay the graders (needs a yes first)')
            s.add_argument('--max-output-tokens', type=int, default=MAX_OUTPUT_TOKENS, choices=range(MAX_OUTPUT_TOKENS, 16001),
                           metavar=f'{MAX_OUTPUT_TOKENS}..16000', help='per grader call; more is a recorded departure')
            s.add_argument('--timeout-seconds', type=float, default=TIMEOUT_SECONDS,
                           help=f'per grader call (default {TIMEOUT_SECONDS}; more is a recorded departure, at most {LONGEST_SECONDS})')
    args = ap.parse_args(argv)
    transcripts, items = gl.load(args.transcripts), gm.load_items(args.items)
    for problem in gm.check_items(transcripts, items):
        print(f'DEPARTURE {problem}')
    instructions = gb.rubric_instructions(RUBRIC)
    evidence, seed, out = gl.Evidence(args.evidence), 'estimate', getattr(args, 'out', None)
    if out and (out / 'sealed-seed.txt').exists():
        seed = (out / 'sealed-seed.txt').read_text().strip()
    elif args.command == 'sample':
        raise SystemExit('nothing was graded in this folder')
    elif out and args.live:
        out.mkdir(parents=True, exist_ok=True)
        seed = secrets.token_hex(16)
        (out / 'sealed-seed.txt').write_text(seed)
    dossiers = gm.build(transcripts, items, evidence, seed)
    if args.command == 'estimate':
        print(json.dumps(estimate(dossiers, instructions), indent=1))
        return 0
    if args.command == 'sample':
        rows = json.loads((out / 'grades.json').read_text(encoding='utf-8'))['rows']
        print(f'{write_sample(out, rows, dossiers, instructions)} dossiers in {out / "hand"}')
        return 0
    limit = ceiling(args.max_usd, args.already_usd)
    cost = estimate(dossiers, instructions)
    print(f'ceiling ${limit}; expected ${cost["total_usd"]}, with timeouts ${cost["high_usd"]}')
    if Decimal(cost['high_usd']) > limit:
        print('WARNING: this may stop before every item is graded')
    age = (datetime.now(timezone.utc).date() - datetime.fromisoformat(PRICING_CHECKED_ON).date()).days
    if age > PRICING_MAX_AGE_DAYS:
        raise SystemExit('the graders\' prices are old: check them again first')
    if not args.live:
        print('Nothing was graded: --live was not given.')
        return 0
    spend = Spend(limit, out / 'spend.jsonl')
    rows = run(dossiers, live_graders(secrets.token_hex(3), args.timeout_seconds, args.max_output_tokens), instructions=instructions, cache=Cache(out / 'cache.jsonl'),
               spend=spend)
    save(out, rows, spend)
    print(dict(Counter(r['decided_by'] for r in rows)), f'known ${spend.known}, uncertain ${spend.uncertain}',
          spend.stopped or '')
    return 1 if spend.stopped or any(r['final'] is None for r in rows) else 0


if __name__ == '__main__':
    sys.exit(main())
