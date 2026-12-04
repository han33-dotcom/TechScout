"""Side check #680: TechScout against LebTech's AI mode on 10 questions, with the tools of #610/#612.

The #610 tools expect its sealed file and plan; this wrapper gives them the check's own 10 items and two arms, and
removes LebTech's name from what graders see. Nothing else about reading links or grading changes.

    python -m eval.lebtech_check check
    python -m eval.lebtech_check read     [--live]                     # our one reader opens every link
    python -m eval.lebtech_check estimate
    python -m eval.lebtech_check grade    --max-usd 1.5 --already-usd X [--live]
    python -m eval.lebtech_check tables                                # the comparison, from grades.json
    python -m eval.lebtech_check scout --out DIR --inference FILE --catalog-run RUN --already-usd X [--live]
    python -m eval.lebtech_check scout-export --out DIR
    python -m eval.lebtech_check readloop --out DIR [--live]           # the 40 check: delayed reads, both arms

Every command takes ``--check 10`` (default, #680's first check) or ``--check 40`` (the rerun on 40 new questions,
``acceptance/scout/lebtech-check-40``), which sets its own folder, money and the changes listed in ``PROFILES``.

Transcripts are ``lebtech/Qnn.json`` and ``scout/Qnn.json`` (#612's transcript format, item ``Snn``).
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import gzip
import hashlib
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import comparison_610 as c610  # noqa: E402
from eval import grade_compare as gc  # noqa: E402
from eval import grade_links as gl  # noqa: E402
from eval import grade_marks as gm  # noqa: E402
from eval.live_check_sample import mcnemar_exact, wilson  # noqa: E402

HERE = ROOT / 'acceptance' / 'scout' / 'lebtech-check'
ITEMS = HERE / 'items.json'
ARMS = ('scout', 'lebtech')
IDS = [f'S{i:02d}' for i in range(1, 11)]
EVIDENCE = HERE / 'evidence'
GRADES = HERE / 'grades'
# The 40-question rerun (decided 4 Dec 2026 by Hasan, before its questions were written): Scout USD 8, graders USD 15,
# the working stop raised to USD 85, a 180 s grader timeout (lowered to 60 s, the provider's cap in app/openrouter.py, before any
# grading: 180 s would have failed every call), Scout's items paced, and every link read 25 to 55 minutes
# after its reply (both arms), because shops answered "slow down" when the reader followed Scout's own reads at once.
PROFILES = {
    '10': dict(folder='lebtech-check', scout_usd='2', graders_usd='1.5', stop_usd='60', grader_timeout=50,
               pace_s=0, read_after_min=0),
    '40': dict(folder='lebtech-check-40', scout_usd='8', graders_usd='15', stop_usd='85', grader_timeout=60,
               pace_s=150, read_after_min=25),
}
PROFILE = PROFILES['10']
LEBTECH_NAMES = [re.compile(p, re.I) for p in (r'leb[\s_-]?tech(?:[\s_-]?lb)?(?:\.com)?', r'لب\s?تك')]


def use(check: str) -> None:
    """Point this module at one check's folder, items and limits."""
    global HERE, ITEMS, IDS, EVIDENCE, GRADES, PROFILE, SCOUT_USD, GRADERS_USD, WORKING_STOP_USD
    PROFILE = PROFILES[check]
    HERE = ROOT / 'acceptance' / 'scout' / PROFILE['folder']
    ITEMS, EVIDENCE, GRADES = HERE / 'items.json', HERE / 'evidence', HERE / 'grades'
    IDS = [r['id'] for r in json.loads(ITEMS.read_text(encoding='utf-8'))['singles']]
    SCOUT_USD, GRADERS_USD = Decimal(PROFILE['scout_usd']), Decimal(PROFILE['graders_usd'])
    WORKING_STOP_USD = Decimal(PROFILE['stop_usd'])
    gc.TIMEOUT_SECONDS = PROFILE['grader_timeout']


def plan(conversation: bool = True) -> list[tuple[str, str, int]]:
    return [(arm, item, 1) for arm in ARMS for item in IDS]


def load_items(path: Path | None = None) -> dict[str, dict]:
    """The check's items as #610 rows. The price-comparison sentence is added to every pass rule the graders see."""
    doc = json.loads(Path(path or ITEMS).read_text(encoding='utf-8'))
    rows, errors = doc['singles'], []
    if [r.get('id') for r in rows] != IDS:
        errors.append('ids')
    for r in rows:
        c610._common(r, r['id'], c610.SINGLE_KEYS, errors)
        if not c610._script(r['text'], r['language']) or not c610.PLACE.search(r['text']):
            errors.append(f'{r["id"]}: text, script or place')
        if not c610._money(r['max_usd']) or r['condition'] not in c610.CONDITIONS or r['kind'] not in c610.KINDS:
            errors.append(f'{r["id"]}: limits or kind')
    if errors:
        raise ValueError('; '.join(errors))
    return {r['id']: dict(r, pass_rule=f'{r["pass_rule"]} {doc["aggregator_rule"]}') for r in rows}


def load(folder: Path | None = None) -> list[dict]:
    """Both arms' transcripts; each file must be in its arm's folder."""
    folder, out = folder or HERE, []
    for arm in ARMS:
        sub = Path(folder) / arm
        if sub.is_dir():
            for t in _orig_load(sub):
                if t['arm'] != arm:
                    raise ValueError(f'{gl.name_of(t)} is in the {arm} folder')
                out.append(t)
    return out


_orig_load = gl.load


def install() -> None:
    """Point the #610/#612 tools at this check."""
    c610.plan = plan
    gl.load = load
    gm.load_items = load_items
    gc.gl.load = load
    gc.gm.load_items = load_items
    if not any(p.pattern == LEBTECH_NAMES[0].pattern for p in gm.NAMES):
        gm.NAMES.extend(LEBTECH_NAMES)


# ---------------------------------------------------------------- tables ---------------------------

def _rate(k: int, n: int) -> str:
    if not n:
        return '0 of 0'
    lo, hi = wilson(k, n)
    return f'{k} of {n} ({k / n:.0%}; Wilson {lo:.0%} to {hi:.0%})'


def resolve(rows: list[dict], way: str) -> dict[tuple[str, str], str]:
    """Final verdict per (arm, item): an honest "not found" on an answerable item is PASS only if no arm showed a good
    pick (#610 section 5, Amendment 2)."""
    def grade(r):
        return r['final'] if way == 'no' else r['final']['yes']
    good = {r['item'] for r in rows if r['final'] and any(grade(r)['goods'])}
    out = {}
    for r in rows:
        v = grade(r)['verdict'] if r['final'] else 'UNGRADED'
        if v == 'NOT_FOUND':
            v = 'PARTIAL' if r['item'] in good else 'PASS'
        out[(r['arm'], r['item'])] = v
    return out


def tables(rows: list[dict], items: dict[str, dict], answered: list[str] | None = None) -> str:
    """The comparison on every question; with ``answered``, the same tables again on only those questions."""
    out = []
    answerable = {i for i, x in items.items() if x['expect'] == 'answerable'}

    def rates(ids: list[str], level: str) -> None:
        for way, label in (('no', 'unverified picks counted as not good'), ('yes', 'unverified picks counted as good')):
            v = resolve(rows, way)
            g = {(r['arm'], r['item']): (r['final'] if way == 'no' else r['final']['yes']) if r['final'] else None
                 for r in rows}
            # An item expected "nothing" becomes answerable when any arm shows a good pick for it.
            ans = [i for i in ids if i in answerable
                   or any(g.get((a, i)) and any(g[(a, i)]['goods']) for a in ARMS)]
            out.extend([f'{level} {label.capitalize()}', '', '| Arm | PASS | Success@1 | Success@3 |', '|---|---|---|---|'])
            for arm in ARMS:
                k = sum(v.get((arm, i)) == 'PASS' for i in ids)
                s1 = sum(bool(g.get((arm, i)) and g[(arm, i)]['goods'][:1] == [True]) for i in ans)
                s3 = sum(bool(g.get((arm, i)) and any(g[(arm, i)]['goods'][:3])) for i in ans)
                out.append(f'| {arm} | {_rate(k, len(ids))} | {_rate(s1, len(ans))} | {_rate(s3, len(ans))} |')
            b = sum(v.get(('scout', i)) == 'PASS' and v.get(('lebtech', i)) != 'PASS' for i in ids)
            c = sum(v.get(('lebtech', i)) == 'PASS' and v.get(('scout', i)) != 'PASS' for i in ids)
            out.extend(['', f'Answerable items: {len(ans)}. Exact two-sided McNemar on PASS over the {len(ids)} pairs: '
                            f'Scout only {b}, LebTech only {c}, p = {mcnemar_exact(b, c):.3g}.', ''])
    rates(IDS, '###')
    if answered is not None:
        out.extend(['### Only the questions LebTech answered (decided after its outage was seen)', '',
                    f'{len(answered)} questions where every LebTech message got a reply; both arms on the same questions. '
                    'The fixed rule above stays the result.', ''])
        rates([i for i in IDS if i in set(answered)], '####')
    out += ['### Each question', '', '| Q | Scout (not good / good) | LebTech (not good / good) |', '|---|---|---|']
    no, yes = resolve(rows, 'no'), resolve(rows, 'yes')
    for i in IDS:
        out.append(f'| Q{i[1:]} | ' + ' | '.join(f'{no.get((a, i), "-")} / {yes.get((a, i), "-")}' for a in ARMS) + ' |')
    out += ['', '### Links and claims', '',
            '| Arm | Links shown | Opened | Not opened (reason) | Picks | Picks verified | Replies with a wrong claim | '
            'Replies with an unsupported claim | Decided by |', '|---|---|---|---|---|---|---|---|---|']
    for arm in ARMS:
        rs = [r for r in rows if r['arm'] == arm]
        links = Counter()
        for r in rs:
            links.update(r['links'])
        picks = [p for r in rs if r['final'] for p in r['final']['pick_opened']]
        wrong = sum(bool(r['final'] and r['final']['wrong']) for r in rs)
        unsup = sum(bool(r['final'] and r['final']['unsupported']) for r in rs)
        closed = ', '.join(f'{k} {n}' for k, n in sorted(links.items()) if k != 'opened') or 'none'
        how = ', '.join(f'{k} {n}' for k, n in sorted(Counter(r['decided_by'] for r in rs).items()))
        out.append(f'| {arm} | {sum(links.values())} | {links["opened"]} | {closed} | {len(picks)} | {sum(picks)} | '
                   f'{wrong} | {unsup} | {how} |')
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------- Scout's arm ----------------------

SCOUT_USD = Decimal('2')          # Scout's cap for this check
GRADERS_USD = Decimal('1.5')      # this check's graders, set aside
WORKING_STOP_USD = Decimal('60')  # the shared working stop (#610, Amendment 7)
# #613's runner asks for a whole conversation's allowance (USD 2.50) free before an item and before each message.
# Here that check asks for USD 0.30 instead (EST's high for one single); the runner's meter, which holds every model
# call's worst case before it is sent and refuses what would pass the ceiling, stays the hard cap at SCOUT_USD.
START_CHECK_USD = Decimal('0.30')


def requests_file(path: Path) -> Path:
    """The 10 questions as the runner reads them: only what the buyer says."""
    doc = json.loads(ITEMS.read_text(encoding='utf-8'))
    rows = [{k: r[k] for k in ('id', 'language', 'text', 'kind', 'category', 'expect')} for r in doc['singles']]
    path.write_text(json.dumps(dict(singles=rows, cards=[]), ensure_ascii=False, indent=1) + '\n', encoding='utf-8',
                    newline='\n')
    return path


def run_scout(out: Path, *, inference: Path, catalog_run: str, already: Decimal, live: bool) -> int:
    """Scout on the 10, one search each, through #613's runner: the same code, settings, route and limits."""
    from eval import scout_runs_613 as sr
    stop = already + GRADERS_USD + SCOUT_USD
    if stop > WORKING_STOP_USD:
        raise SystemExit(f'USD {already} booked leaves less than USD {GRADERS_USD + SCOUT_USD} under the USD '
                         f'{WORKING_STOP_USD} working stop')
    sr.BUYER_JOB_USD = START_CHECK_USD - sr.Decimal('1.50')    # see START_CHECK_USD
    out = Path(out).resolve()
    req = requests_file(out.parent / f'{out.name}-requests.json')
    sha = hashlib.sha256(req.read_bytes()).hexdigest()
    argv = ['run', '--requests', str(req), '--sha256', sha, '--inference', str(inference), '--catalog-run', catalog_run,
            '--out', str(out), '--stop-usd', str(stop), '--already-usd', str(already), '--graders-usd', str(GRADERS_USD),
            '--trial', '--no-control', '--no-repeats', '--no-conversation'] + (['--live'] if live else [])
    print(f'Scout: ceiling USD {SCOUT_USD} (stop {stop} = booked {already} + graders {GRADERS_USD} + Scout {SCOUT_USD})')
    if PROFILE['read_after_min']:
        # Links are read by ``readloop``, 25 to 55 minutes after each reply, never by the runner right after Scout.
        sr.Reading.due = lambda self, ahead: False
        sr.Reading.read = lambda self: self.emit('links left to readloop')
    if PROFILE['pace_s']:
        _run = sr.run

        def paced(keys, items, env, **kw):
            import time
            start, before, n = time.monotonic(), env.before, iter(range(len(keys)))

            def slot(key):
                wait = start + next(n) * PROFILE['pace_s'] - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                return before(key)
            env.before = slot
            return _run(keys, items, env, **kw)
        sr.run = paced
    return sr.main(argv)


def export_scout(out: Path) -> int:
    """Scout's records as transcripts in ``scout/Qnn.json``, and the runner's link reads added to ``evidence``."""
    from eval import scout_runs_613 as sr
    store = sr.Store(Path(out).resolve())
    n = 0
    for rec in store.all():
        if rec['arm'] != 'scout' or not rec['done']:
            continue
        t = sr.transcript(rec)
        problems = gl.validate(t)
        if problems:
            raise SystemExit(f'{gl.name_of(t)}: {problems}')
        path = HERE / 'scout' / f'Q{t["item"][1:]}.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(t, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
        n += 1
    # The runner's reader is the same reader (eval/grade_links.py); its reads join this check's evidence once each.
    src, have = Path(out).resolve() / 'evidence', gl.Evidence(EVIDENCE)
    seen = {(r['url'], r['read_at']) for r in have.rows}
    added = 0
    if (src / 'index.jsonl').exists():
        for line in (src / 'index.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if (row['url'], row['read_at']) in seen:
                continue
            body = gzip.decompress((src / row['file']).read_bytes()) if row.get('file') else None
            have.add({k: v for k, v in row.items() if k != 'file'}, body)
            added += 1
    print(f'{n} Scout transcripts written; {added} link reads added to the evidence')
    return 0


def readloop(out: Path | None, live: bool, *, every_s: int = 240) -> int:
    """Both arms' links, each read 25 to 55 minutes after its reply: export Scout's finished replies, read what is due,
    and repeat until every planned reply exists and no link is left to read."""
    import time
    from datetime import datetime, timedelta, timezone
    after = timedelta(minutes=PROFILE['read_after_min'])
    wanted = gl.wanted

    def due(transcripts, evidence, now):
        return [x for x in wanted(transcripts, evidence, now) if now - x['shown_at'] >= after]
    while True:
        if out:
            export_scout(out)
        gl.wanted = due
        try:
            gl.main(['read', str(HERE), '--out', str(EVIDENCE)] + (['--live'] if live else []))
        finally:
            gl.wanted = wanted
        ts = load()
        left = wanted(ts, gl.Evidence(EVIDENCE), datetime.now(timezone.utc))
        if len(ts) == len(plan()) and not left:
            print('readloop: every reply is in and every link was read')
            return 0
        print(f'readloop: {len(ts)} of {len(plan())} replies, {len(left)} links waiting', flush=True)
        time.sleep(every_s)


def main(argv=None) -> int:
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument('--check', default='10', choices=sorted(PROFILES))
    use(pre.parse_known_args(argv)[0].check)
    install()
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('command', choices=('check', 'read', 'estimate', 'grade', 'tables', 'scout', 'scout-export',
                                        'readloop'))
    ap.add_argument('--check', default='10', choices=sorted(PROFILES))
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--max-usd')
    ap.add_argument('--already-usd')
    ap.add_argument('--out', type=Path, help="Scout's run folder, outside the repository")
    ap.add_argument('--inference', type=Path)
    ap.add_argument('--catalog-run')
    args = ap.parse_args(argv)
    if args.command == 'scout':
        return run_scout(args.out, inference=args.inference, catalog_run=args.catalog_run,
                         already=Decimal(args.already_usd), live=args.live)
    if args.command == 'scout-export':
        return export_scout(args.out)
    if args.command == 'readloop':
        return readloop(args.out, args.live)
    if args.command == 'check':
        items = load_items()
        ts = load()
        for p in gm.check_items(ts, items):
            print(f'DEPARTURE {p}')
        print(f'{len(ts)} transcripts: {dict(Counter(t["arm"] for t in ts))}; '
              f'missing {sorted(set(plan()) - {(t["arm"], t["item"], t["run"]) for t in ts})}')
        return 0
    if args.command == 'read':
        return gl.main(['read', str(HERE), '--out', str(EVIDENCE)] + (['--live'] if args.live else []))
    common = [str(HERE), '--evidence', str(EVIDENCE), '--items', str(ITEMS)]
    if args.command == 'estimate':
        return gc.main(['estimate'] + common)
    if args.command == 'grade':
        return gc.main(['grade'] + common + ['--out', str(GRADES), '--max-usd', args.max_usd,
                                             '--already-usd', args.already_usd] + (['--live'] if args.live else []))
    rows = json.loads((GRADES / 'grades.json').read_text(encoding='utf-8'))['rows']
    answered = None
    if PROFILE['folder'] == 'lebtech-check-40':
        answered = sorted(t['item'] for t in load() if t['arm'] == 'lebtech'
                          and all(x['status'] == 'ok' for x in t['turns']))
    text = tables(rows, load_items(), answered)
    (GRADES / 'tables.md').write_text(text, encoding='utf-8', newline='\n')
    print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
