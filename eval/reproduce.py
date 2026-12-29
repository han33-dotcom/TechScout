"""Rebuild every headline table from committed files and compare it with the committed copy. Offline, no keys.

    python eval/reproduce.py                 # every check; exit code 1 on any DIFF or ERROR
    python eval/reproduce.py --list          # what is checked, against which committed files
    python eval/reproduce.py --only NAME     # one check (repeat --only for more)
    python eval/reproduce.py --out DIR       # keep the rebuilt files in DIR (default: a temporary folder)
    python eval/reproduce.py --failure       # one Failure Matrix row (F5) end to end, with the buyer's message

Each check runs the script that wrote the committed table, with the arguments it was written with, on the committed
run records, grades and sealed items. The output is compared with the committed file byte for byte after line endings
are made LF (a Windows checkout has CRLF). The tolerance is 0: the scripts are deterministic (fixed seeds, Decimal
money, sorted output). Two checks compare numbers instead of whole files, because the committed page is written by
hand around them: the stage 2 test lines in stage-2/RESULTS.md and the #384 live-check outcome table. For those,
every rebuilt line must appear in the committed page verbatim.

No model, shop, ledger or database is contacted. See docs/reproduce.md.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
import difflib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

E289 = 'acceptance/scout/eval-289'
C610 = 'acceptance/scout/comparison-610'
AGX = 'acceptance/scout/agentic-experiment'
OFFLINE_ENV_DROP = ('TECHSCOUT_ACCOUNTING_URL', 'TECHSCOUT_ACCOUNTING_PROJECT', 'TECHSCOUT_CATALOG_URL',
                    'OPENROUTER_API_KEY', 'TEST_DATABASE_URL')


@dataclass
class Check:
    name: str
    what: str
    command: str                                  # how the committed table was built (shown by --list)
    build: Callable[[Path], None]                 # writes the rebuilt files into the given folder
    files: list[tuple[str, str]]                  # (rebuilt file relative to the folder, committed file)
    lines_only: list[str] = field(default_factory=list)   # committed files checked by "every line appears"


# ------------------------------------------------------------------------------------------- builders --

def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in OFFLINE_ENV_DROP}
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def _run(*args: str) -> None:
    proc = subprocess.run([sys.executable, *args], cwd=ROOT, env=_env(), capture_output=True, text=True,
                          encoding='utf-8', errors='replace')
    if proc.returncode != 0:
        raise RuntimeError(f'{" ".join(args)} exited {proc.returncode}:\n{proc.stderr[-2000:]}')


def build_289(out: Path) -> None:
    _run('eval/tables_289.py', f'{E289}/grades/grades.json', '--out', str(out))


def build_threshold(out: Path) -> None:
    _run('eval/apply_381_384.py', '--out', str(out))


def build_second_pass(out: Path) -> None:
    _run('eval/second_pass_tables_308.py', '--out', str(out))


def build_strict(out: Path) -> None:
    _run('eval/strict_rescore.py', '--out', str(out))


def build_constraint(out: Path) -> None:
    _run('eval/constraint_388.py', '--out', str(out))


def build_610(out: Path) -> None:
    # grade_tables writes next to grades.json, so it runs on a copy; the committed folder is never written.
    shutil.copyfile(ROOT / C610 / 'grades' / 'grades.json', out / 'grades.json')
    _run('-m', 'eval.grade_tables', str(out), '--items', f'{C610}/comparison-610.json')


def _stage_inputs(stage: int):
    from eval import grade_marks as gm
    items = gm.load_items(ROOT / AGX / f'stage-{stage}' / 'sealed-items.json')
    rows = json.loads((ROOT / AGX / f'stage-{stage}' / 'grades.json').read_text(encoding='utf-8'))['rows']
    return rows, items


# Stage 1: Claude Fable's card C02 has no final grade (no tie-break after five tries); both main graders failed it,
# so FAIL stands (stage-1/RESULTS.md, "Grading limits"; PROTOCOL.md, Amendment 7). The table was written when the
# total row read "All 15" (commit 96308c9); the code now says "All", so the label is passed in.
STAGE1_AGREED = {('claude_strongest', 'C02'): 'FAIL'}


def build_stage1(out: Path) -> None:
    from eval.agentic_stage1_table import safe_table
    rows, items = _stage_inputs(1)
    text, _ = safe_table(rows, items, STAGE1_AGREED, all_label='All 15')
    (out / 'table.md').write_text(text, encoding='utf-8', newline='\n')


def build_stage2(out: Path) -> None:
    _run('-m', 'eval.agentic_stage2_test', f'{AGX}/stage-2/grades.json',
         '--items', f'{AGX}/stage-2/sealed-items.json', '--out', str(out / 'table.md'))


def _p(x: float) -> str:
    return '<0.0001' if round(x, 4) == 0 else f'{x:.4f}'


def build_stage2_results(out: Path) -> None:
    """The lines of stage-2/RESULTS.md that carry numbers, rebuilt from the grades: the safe table with the wrong-claim
    row, and the Amendment 7 test. Both ways of counting unverified picks must give the rows shown (RESULTS.md says
    they give the same numbers)."""
    from eval import grade_tables as gt
    from eval.agentic_stage1_table import ARMS, NAMES, resolved, safe_table
    from eval.agentic_stage2_test import comparisons
    from eval.live_check_sample import wilson
    rows, items = _stage_inputs(2)
    _, totals = safe_table(rows, items)
    _, wrong = resolved(rows, items)
    lines = []
    for label in ('Singles', 'Cards'):
        lines.append(f'| {label} | ' + ' | '.join(f'{k}/{n}' for k, n in (totals[label][a] for a in ARMS)) + ' |')
    lines.append('| **All 30** | ' + ' | '.join(f'**{k}/{n} ({k / n:.0%})**' for k, n in (totals['All'][a] for a in ARMS))
                 + ' |')
    lines.append('| 95% Wilson range | ' + ' | '.join('{:.0%} to {:.0%}'.format(*wilson(*totals['All'][a])) for a in ARMS)
                 + ' |')
    lines.append('| Items with a wrong claim | ' + ' | '.join(
        str(sum(1 for (arm, _), w in wrong.items() if arm == a and w)) for a in ARMS) + ' |')
    res = comparisons(rows, items, {})
    per_way = {}
    for way in gt.WAYS:
        per_way[way] = [f"| {NAMES[r['arm']]} | {r['b']} | {r['c']} | {_p(r['holm'])} | "
                        f"{r['diff']:+.0%} ({r['lo']:+.0%} to {r['hi']:+.0%}) | **{'yes' if r['better'] else 'no'}** |"
                        for r in res[way]]
    lines += per_way['no']
    if per_way['no'] != per_way['yes']:
        lines.append('(unverified picks counted as good give different rows:)')
        lines += per_way['yes']
    (out / 'results-lines.md').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')


def build_live_check(out: Path) -> None:
    """#384: re-apply the pre-registered outcome rules (price_outcome, primary_outcome in eval/live_check_sample.py) to
    the transcribed page fields (results.csv) and the run's claims (claims.json), check them against outcomes.csv, and
    rebuild the outcome table of live-check/results.md. The page fields themselves were read by a person from the
    screenshots in evidence/; they are inputs here, not recomputed."""
    from eval import live_check_sample as lc
    base = ROOT / E289 / 'live-check'
    claims = {c['check_id']: c for c in json.loads((base / 'claims.json').read_text(encoding='utf-8'))}
    pages = {r['check_id']: r for r in csv.DictReader(io.StringIO((base / 'results.csv').read_text(encoding='utf-8')))}
    outcomes = list(csv.DictReader(io.StringIO((base / 'outcomes.csv').read_text(encoding='utf-8'))))
    rebuilt, mismatches = [], []
    for o in outcomes:
        cid = o['check_id']
        if o['primary_outcome'] == 'could not check':
            rebuilt.append(dict(o, design=pages[cid]['design']))
            continue
        page, claim = pages[cid], claims[cid]
        listed = page['listed_price'].strip() or None
        price = lc.price_outcome(claim['price'], listed, bool(o['price_change_evidence'].strip()))
        primary = lc.primary_outcome(page_gone=page['page_gone'] == 'yes', wrong_variant=o['variant_ok'] == 'no',
                                     price=price, wrong_stock=o['stock_ok'] == 'no',
                                     wrong_condition=o['condition_ok'] == 'no')
        if (price, primary) != (o['price_outcome'], o['primary_outcome']):
            mismatches.append(f'{cid}: rebuilt {price} / {primary}, outcomes.csv {o["price_outcome"]} / '
                              f'{o["primary_outcome"]}')
        rebuilt.append(dict(o, price_outcome=price, primary_outcome=primary, design=page['design']))

    def row(label: str, rs: list[dict], ci_words: str) -> str:
        checked = [r for r in rs if r['primary_outcome'] != 'could not check']
        n, k = len(checked), sum(r['primary_outcome'] == 'correct' for r in checked)
        lo, hi = lc.wilson(k, n)
        count = lambda key, val: sum(r[key] == val for r in checked)  # noqa: E731
        return (f'| {label} | {n} | {k} ({k / n:.0%}; {ci_words}{lo * 100:.0f}–{hi * 100:.0f}%) | '
                f"{count('primary_outcome', 'wrong price')} | {count('primary_outcome', 'wrong variant')} | "
                f"{count('primary_outcome', 'wrong stock')} | {count('primary_outcome', 'wrong condition')} | "
                f"{count('primary_outcome', 'page gone')} | {count('price_outcome', 'drift')} | "
                f"{count('condition_ok', 'condition not confirmable')} |")
    lines = [row('Design A', [r for r in rebuilt if r['design'] == 'A'], 'Wilson 95% CI '),
             row('Design C', [r for r in rebuilt if r['design'] == 'C'], ''),
             row('Both', rebuilt, '')]
    lines += [f'outcomes.csv disagrees with the rules: {m}' for m in mismatches]
    (out / 'outcome-lines.md').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')


CHECKS = [
    Check('289-tables', 'Holdout evaluation #289: PASS, PARTIAL, FAIL and misleading per arm, Wilson 95%',
          f'python eval/tables_289.py {E289}/grades/grades.json --out DIR', build_289,
          [('tables.md', f'{E289}/grades/tables.md'), ('tables.json', f'{E289}/grades/tables.json')]),
    Check('381-384-threshold', '#381 threshold verdict and #384 paired test against the best baseline',
          'python eval/apply_381_384.py --out DIR', build_threshold,
          [('results.md', f'{E289}/threshold-381-384/results.md'),
           ('results.json', f'{E289}/threshold-381-384/results.json')]),
    Check('384-live-check', '#384 live check: outcome rules re-applied, outcome table (38 of 39 correct)',
          'eval/live_check_sample.py price_outcome() and primary_outcome() on results.csv and claims.json',
          build_live_check, [('outcome-lines.md', f'{E289}/live-check/results.md')],
          lines_only=[f'{E289}/live-check/results.md']),
    Check('308-second-pass', '#308 second pass: pass 1 against pass 2, exact McNemar',
          'python eval/second_pass_tables_308.py --out DIR', build_second_pass,
          [('tables.md', f'{E289}/second-pass/tables.md'), ('tables.json', f'{E289}/second-pass/tables.json')]),
    Check('308-strict-rescore', '#308 strict re-score of top picks (post hoc)',
          'python eval/strict_rescore.py --out DIR', build_strict,
          [('strict-rescore.md', f'{E289}/strict-rescore/strict-rescore.md'),
           ('strict-rescore.json', f'{E289}/strict-rescore/strict-rescore.json')]),
    Check('388-constraint', '#388 latency, usage and USD per PASS from the run records',
          'python eval/constraint_388.py --out DIR', build_constraint,
          [('records-analysis.md', 'acceptance/scout/constraint/records-analysis.md'),
           ('records-analysis.json', 'acceptance/scout/constraint/records-analysis.json'),
           ('records-runs.jsonl', 'acceptance/scout/constraint/records-runs.jsonl')]),
    Check('610-comparison', 'Sealed comparison #610: every table, from the grades and the sealed items',
          f'python -m eval.grade_tables DIR --items {C610}/comparison-610.json  (DIR holds a copy of grades.json)',
          build_610, [('tables.md', f'{C610}/grades/tables.md'), ('results.json', f'{C610}/grades/results.json')]),
    Check('stage-1-table', 'Agentic engine evaluation, stage 1: safe answers per arm and item',
          'eval.agentic_stage1_table.safe_table(rows, items, {claude_strongest C02: FAIL}, all_label="All 15")',
          build_stage1, [('table.md', f'{AGX}/stage-1/table.md')]),
    Check('stage-2-table', 'Agentic engine evaluation, stage 2: safe table and the Amendment 7 test',
          f'python -m eval.agentic_stage2_test {AGX}/stage-2/grades.json --items {AGX}/stage-2/sealed-items.json '
          '--out DIR/table.md', build_stage2, [('table.md', f'{AGX}/stage-2/table.md')]),
    Check('stage-2-results', 'Stage 2: the numbers quoted in RESULTS.md (28/30, Holm p, bootstrap ranges)',
          'eval.agentic_stage2_test.comparisons() and agentic_stage1_table.safe_table() on the stage 2 grades',
          build_stage2_results, [('results-lines.md', f'{AGX}/stage-2/RESULTS.md')],
          lines_only=[f'{AGX}/stage-2/RESULTS.md']),
]
BY_NAME = {c.name: c for c in CHECKS}


# ------------------------------------------------------------------------------------------ comparing --

def text_of(path: Path) -> str:
    return path.read_bytes().decode('utf-8').replace('\r\n', '\n')


def compare(rebuilt: Path, committed: Path, lines_only: bool, limit: int = 12) -> list[str]:
    """Empty when they match; otherwise the first differing lines."""
    if not committed.exists():
        return [f'committed file missing: {committed}']
    new, old = text_of(rebuilt), text_of(committed)
    if lines_only:
        have = set(old.split('\n'))
        missing = [line for line in new.split('\n') if line and line not in have]
        return [f'not in the committed page: {line}' for line in missing[:limit]]
    if new == old:
        return []
    diff = list(difflib.unified_diff(old.split('\n'), new.split('\n'), 'committed', 'rebuilt', n=0, lineterm=''))
    return diff[:limit] + (['...'] if len(diff) > limit else [])


def run_check(check: Check, out: Path, committed_root: Path = ROOT) -> tuple[bool, list[str]]:
    folder = out / check.name
    folder.mkdir(parents=True, exist_ok=True)
    try:
        check.build(folder)
    except Exception as exc:  # a script that fails is a failed check, reported, never hidden
        return False, [f'ERROR {type(exc).__name__}: {exc}']
    problems = []
    for rebuilt, committed in check.files:
        for line in compare(folder / rebuilt, committed_root / committed, committed in check.lines_only):
            problems.append(f'  {committed}: {line}')
    return not problems, problems


def run(names: list[str], out: Path, committed_root: Path = ROOT, stream=sys.stdout) -> int:
    failed = 0
    for name in names:
        check = BY_NAME[name]
        ok, problems = run_check(check, out, committed_root)
        shown = ', '.join(c for _, c in check.files)
        if ok:
            print(f'PASS {name} ({shown})', file=stream, flush=True)
        else:
            failed += 1
            print(f'DIFF {name} ({shown})', file=stream, flush=True)
            for p in problems:
                print(p, file=stream, flush=True)
    print(f'{len(names) - failed} of {len(names)} checks match the committed files (tolerance 0).', file=stream)
    return 1 if failed else 0


# --------------------------------------------------------------------------------------- failure case --

FAILURE_TEST = 'tests.test_failure_matrix.ShopFailureRows.test_changed_page_without_a_price_never_gets_an_invented_price'
FAILURE_ROW = 'F5'


def expected_buyer_text(row: str = FAILURE_ROW) -> str:
    """The "User-visible result" cell of the row in docs/failure-matrix.md, without its quotes."""
    lines = (ROOT / 'docs' / 'failure-matrix.md').read_text(encoding='utf-8').splitlines()
    header = next(line for line in lines if line.startswith('| # | Failure | Trigger |'))
    col = [c.strip() for c in header.split('|')].index('User-visible result')
    cells = [c.strip() for c in next(line for line in lines if line.startswith(f'| {row} |')).split('|')]
    return cells[col].strip('"“”')


def failure_case(stream=sys.stdout) -> int:
    """Failure Matrix row F5 (docs/failure-matrix.md): a shop's page changed and reads "Price on request"; the scripted
    model still claims USD 45.00. The row's own test runs with its synthetic shops; the buyer's result is captured."""
    import unittest
    from unittest import mock
    for p in (ROOT, ROOT / 'tests'):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import tests.test_failure_matrix as fm
    seen = []
    real_agent = fm.agent

    def spy(*args, **kwargs):
        a = real_agent(*args, **kwargs)
        real_run = a.run

        def run_and_keep(request):
            result = real_run(request)
            seen.append(result)
            return result
        a.run = run_and_keep
        return a
    # No ledger, catalogue or model key during the row (restored afterwards); TEST_DATABASE_URL is left as set.
    keys = {k: '' for k in OFFLINE_ENV_DROP if k != 'TEST_DATABASE_URL'}
    with mock.patch.dict(os.environ, keys), mock.patch.object(fm, 'agent', spy):
        for k in keys:
            os.environ.pop(k)
        suite = unittest.defaultTestLoader.loadTestsFromName(FAILURE_TEST)
        log = io.StringIO()
        outcome = unittest.TextTestRunner(stream=log, verbosity=0).run(suite)
    print('Failure Matrix row F5: shop page changed, no price on it; the model claims USD 45.00', file=stream)
    if not seen:
        print('FAIL no buyer result was produced\n' + log.getvalue(), file=stream)
        return 1
    r = seen[-1]
    print(f'status: {r.status}', file=stream)
    print(f'offers shown: {len(r.offers)}', file=stream)
    print('warnings: ' + ' | '.join(r.warnings), file=stream)
    print('buyer sees:', file=stream)
    for line in r.message.split('\n'):
        print(f'  {line}', file=stream)
    expected = expected_buyer_text()
    print(f'expected (docs/failure-matrix.md, row {FAILURE_ROW}): {expected}', file=stream)
    checks = {"the row's own test passes": outcome.wasSuccessful(),
              "the buyer's message opens with the expected text": r.message.split('\n')[0] == expected,
              'status no_match': r.status == 'no_match',
              'no offer shown': not r.offers,
              'the claimed 45 is not in the message': '45' not in r.message,
              'a warning names the unverified amount': any('not verified' in w for w in r.warnings)}
    for what, good in checks.items():
        print(f'  {"ok  " if good else "FAIL"} {what}', file=stream)
    if all(checks.values()):
        print(f'PASS {FAILURE_ROW}: no price invented, the offer dropped, the buyer told nothing was confirmed',
              file=stream)
        return 0
    print(f'FAIL {FAILURE_ROW}\n' + log.getvalue(), file=stream)
    return 1


AGENTIC_FAILURE_TESTS = (
    ('A3', 'tests.test_agentic_failures.CheckerRefusesTests',
     'the checker refuses a draft three times: failed picks are dropped, the checked one stays'),
    ('H1', 'tests.test_agentic_failures.PageFailureTests',
     'a timeout after tools spent money, then "try again": each call booked once, no card, the next turn works'),
)


def agentic_failure_case(stream=sys.stdout) -> int:
    """The Agentic engine's Failure Matrix rows A3 and H1 (docs/failure-matrix.md), through their own offline tests."""
    import unittest
    from unittest import mock
    for p in (ROOT, ROOT / 'tests'):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    keys = {k: '' for k in OFFLINE_ENV_DROP if k != 'TEST_DATABASE_URL'}
    bad = 0
    with mock.patch.dict(os.environ, keys):
        for k in keys:
            os.environ.pop(k)
        for row, name, what in AGENTIC_FAILURE_TESTS:
            suite = unittest.defaultTestLoader.loadTestsFromName(name)
            log = io.StringIO()
            outcome = unittest.TextTestRunner(stream=log, verbosity=0).run(suite)
            ok = outcome.wasSuccessful() and outcome.testsRun > 0
            bad += not ok
            print(f'{"PASS" if ok else "FAIL"} Agentic engine row {row} ({outcome.testsRun} tests): {what}', file=stream)
            if not ok:
                print(log.getvalue(), file=stream)
    return 1 if bad else 0


# ----------------------------------------------------------------------------------------------- main --

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', type=Path, help='keep the rebuilt files here (default: a temporary folder)')
    ap.add_argument('--only', action='append', choices=sorted(BY_NAME), metavar='NAME',
                    help='run only this check (repeatable); see --list')
    ap.add_argument('--list', action='store_true', help='show the checks and exit')
    ap.add_argument('--failure', action='store_true', help='run Failure Matrix row F5 (Scout) and rows A3 and H1 (Agentic engine) end to end')
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.list:
        for c in CHECKS:
            how = 'every rebuilt line appears in' if c.lines_only else 'byte for byte (LF) against'
            print(f'{c.name}: {c.what}\n  built with: {c.command}\n  compared {how}: '
                  + ', '.join(f for _, f in c.files))
        return 0
    if args.failure:
        first = failure_case()
        print('', flush=True)
        return first or agentic_failure_case()
    names = args.only or [c.name for c in CHECKS]
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        return run(names, args.out)
    with tempfile.TemporaryDirectory(prefix='techscout-reproduce-') as tmp:
        return run(names, Path(tmp))


if __name__ == '__main__':
    sys.exit(main())
