"""The readable question list of tests 1 to 4, and the numbers in their results pages, from saved files. No call is made.

    python -m eval.question_pages 1|2|3|4 [--out DIR]      # writes the test's questions.md

Each list shows every question, every assistant's grade and a grader's own reason. Everything comes from the committed
questions, run records and grades; only the English translations are written by hand (``results/questions/english.json``).
``numbers1`` to ``numbers5`` give the table rows that each ``results.md`` must hold. ``eval/reproduce.py`` rebuilds all
of it and compares. The final evaluation has a full page for each question instead (``eval/answer_pages.py``).
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import re
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS = ROOT / 'results'
QUESTIONS = RESULTS / 'questions'
TEST1, TEST2, TEST3, TEST4, TEST5 = (RESULTS / n for n in (
    '1-choosing-a-design', '2-first-engine-test', '3-cost-and-speed', '4-against-chatgpt-and-claude', '5-final-evaluation'))
MARK = {'PASS': '✅', 'PARTIAL': '🟡', 'FAIL': '❌', None: '–'}
WORD = {'PASS': 'Complete', 'PARTIAL': 'Incomplete', 'FAIL': 'Failed', None: 'No answer recorded'}
LEGEND = f'{MARK["PASS"]} complete · {MARK["PARTIAL"]} incomplete, but not misleading · {MARK["FAIL"]} failed'


def read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def cell(text: str) -> str:
    return re.sub(r'\s+', ' ', text).replace('|', '\\|').replace('<', '&lt;').strip()


def questions(*names: str) -> list[dict]:
    """The questions of the named sets, each with its translation and what a right answer needed."""
    english, out = read(QUESTIONS / 'english.json')['english'], []
    for name in names:
        cases = {c['id']: c for c in read(QUESTIONS / f'{name}-expectations.json')['cases']}
        for q in read(QUESTIONS / f'{name}.json')['requests']:
            out.append(dict(id=q['id'], text=q['text'], english=english.get(q['id']), needed=cases[q['id']]['pass']))
    return out


def table(qs: list[dict], arms: list[tuple], mark, total: bool = True) -> list[str]:
    """One row a question: ``arms`` is [(name, key)] and ``mark(key, question)`` gives (mark, counts as complete)."""
    lines = ['| | Question | ' + ' | '.join(n for n, _ in arms) + ' |', '|' + ' --- |' * (2 + len(arms))]
    done = {k: 0 for _, k in arms}
    for q in qs:
        said, marks = cell(q['text']) + (f'<br>*{cell(q["english"])}*' if q['english'] else ''), []
        for _, k in arms:
            sign, ok = mark(k, q)
            marks.append(sign)
            done[k] += ok
        lines.append(f'| {q["id"]} | {said} | ' + ' | '.join(marks) + ' |')
    if total:
        lines.append('| | **Complete answers** | ' + ' | '.join(str(done[k]) for _, k in arms) + ' |')
    return lines + ['']


def details(qs: list[dict], rows, first: str = 'Assistant') -> list[str]:
    """A block to open for each question; ``rows(question)`` gives (name, grade, reason) lines."""
    lines = []
    for q in qs:
        lines += ['<details>', f'<summary><b>{q["id"]}</b> · {cell(q["english"] or q["text"])}</summary>', '',
                  f'**What a right answer needed:** {cell(q["needed"])}', '',
                  f'| {first} | Grade | Why, in a grader\'s words |', '| --- | --- | --- |',
                  *[f'| {name} | {grade} | {reason} |' for name, grade, reason in rows(q)], '', '</details>', '']
    return lines


def why(row: dict | None) -> str:
    """A grader's own words: one who gave the final grade."""
    if row is None:
        return 'No answer could be recorded.'
    final = row['final']
    for grade in row['graders'].values():
        if grade and grade['verdict'] == final['verdict'] and grade['misleading'] == final['misleading'] and grade['note']:
            return cell(grade['note'])
    return cell(final['note'])


def grade_words(final: dict | None) -> str:
    v = final['verdict'] if final else None
    return f'{MARK[v]} {WORD[v]}' + (', misleading' if final and final['misleading'] else '')


def write(out: Path, lines: list[str]) -> None:
    lines = [*lines, '---', '', 'Built from the saved grades by [`eval/question_pages.py`](../../eval/question_pages.py). The '
             'English translations are ours. [Results](results.md) · [Method](method.md) · [Summary](README.md)']
    out.mkdir(parents=True, exist_ok=True)
    (out / 'questions.md').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')


# ---- test 1 --------------------------------------------------------------------------------------------------

DESIGNS = (('Scout Loop', 'A'), ('Scout Orchestrator', 'C'), ('Scout Pipeline', 'B'))
MODELS = (('GPT-6.2 Sol', 'sol62'), ('Sonnet 5.5', 'sonnet55'))


def asked1() -> list[dict]:
    """Test 1's questions as they were asked: three of them (E12, E15, E19) were replaced before test 2."""
    english = read(QUESTIONS / 'english.json')['english']
    cases = {c['id']: c for c in read(QUESTIONS / 'eval-20-expectations.json')['cases']}
    text = {}
    with gzip.open(TEST1 / 'data' / 'runs' / 'sol62.jsonl.gz', 'rt', encoding='utf-8') as lines:
        for line in lines:
            r = json.loads(line)
            text[r['id']] = r['record']['request']['text']
    return [dict(id=i, text=t, english=english.get(i), needed=cases[i].get('previous_pass', cases[i]['pass']))
            for i, t in sorted(text.items())]


def test1(out: Path) -> None:
    grades = {(g['model'], g['design'], g['id']): g for g in read(TEST1 / 'data' / 'first-grading' / 'grades.json')
              if g['model'] != 'summary'}
    qs, arms = asked1(), [(f'{d}<br>{m}', (mk, dk)) for m, mk in MODELS for d, dk in DESIGNS]

    def mark(k, q):
        v = grades[(*k, q['id'])]['verdict']
        return MARK[v], v == 'PASS'

    def rows(q):
        return [(name.replace('<br>', ', '), grade_words(grades[(*k, q['id'])]), cell(grades[(*k, q['id'])]['note']))
                for name, k in arms]
    write(out, ['# Test 1: every question, and how each design did', '',
                'Three designs of Scout, our first engine, each with two AI models.', '', LEGEND, '',
                '## The 20 questions', '',
                'These are the grades of the first grading. A second, blind grading is in the [results](results.md).', '',
                *table(qs, arms, mark), '**Why each got its grade.** Open a question to see what a right answer needed.', '',
                *details(qs, rows, 'Design and model')])


def numbers1() -> list[str]:
    first = [g for g in read(TEST1 / 'data' / 'first-grading' / 'grades.json') if g['model'] != 'summary']
    second = read(TEST1 / 'data' / 'second-grading' / 'grades.json')['rows']
    runs = [json.loads(x) for x in (TEST1 / 'data' / 'runs' / 'rows.jsonl').read_text(encoding='utf-8').splitlines() if x]
    out = []
    for m, mk in MODELS:
        for d, dk in DESIGNS:
            a = [g for g in first if (g['model'], g['design']) == (mk, dk)]
            b = [r['final'] for r in second if (r['answer']['model'], r['answer']['design']) == (mk, dk)]
            t = [r for r in runs if (r['model'], r['arm']) == (mk, dk)]
            n = {v: sum(g['verdict'] == v for g in a) for v in WORD}
            out.append(f"| {m} | {'**' + d + '**' if (mk, dk) == ('sol62', 'A') else d} | {n['PASS']} | {n['PARTIAL']} | {n['FAIL']} | "
                       f"{sum(g['misleading'] for g in a)} | {sum(g['verdict'] == 'PASS' for g in b)} | "
                       f"{sum(g['misleading'] for g in b)} | {statistics.median(r['seconds'] for r in t):.0f} s |")
    return out


# ---- test 2 --------------------------------------------------------------------------------------------------

ARMS2 = [('Scout Loop', ('techscout', 'A')), ('Scout Orchestrator', ('techscout', 'C')),
         ('One Souq search', ('onesouq-search', None)), ('One Souq Ask AI', ('onesouq-ask-ai', None)),
         ('ChatGPT', ('chatgpt-search', None)), ('Claude', ('claude-web-search', None)),
         ('No AI model', ('rules-baseline', None))]


def test2(out: Path) -> None:
    got = {}
    for r in read(TEST2 / 'data' / 'grades' / 'grades.json')['rows']:
        a = r['answer']
        got[a['system'], a.get('design') if a['system'] == 'techscout' else None, a['request_id']] = r
    new, old = questions('holdout-10', 'holdout-10b'), questions('eval-20')

    def mark(k, q):
        r = got.get((*k, q['id']))
        v = r['final']['verdict'] if r else None
        return MARK[v], v == 'PASS'

    def rows(q):
        return [(name, grade_words((got.get((*k, q['id'])) or {}).get('final')), why(got.get((*k, q['id']))))
                for name, k in ARMS2]
    write(out, ['# Test 2: every question, and how each assistant did', '',
                'Scout is our first engine; it was tested in two designs, Scout Loop and Scout Orchestrator. "No AI model" is a simple '
                'search with fixed rules.', '',
                f'{LEGEND} · {MARK[None]} no answer recorded (One Souq\'s assistant reached its daily limit)', '',
                '## The 20 new questions', '', 'These decide the result: nobody had used them while building Scout.', '',
                *table(new, ARMS2, mark), '**Why each got its grade.** Open a question to see what a right answer needed.', '',
                *details(new, rows),
                '## The 20 questions from test 1', '',
                'For context only: these had been used while building Scout, so its results here are flattering.', '',
                *table(old, ARMS2, mark), *details(old, rows)])


def numbers2() -> list[str]:
    data, out = TEST2 / 'data', []
    arms = {k.split(' | ')[0]: v for k, v in read(data / 'grades' / 'tables.json')['arms'].items()
            if k.endswith('| holdout-20')}
    full = {'TechScout A (Sol 6.2, tool loop)': '**Scout Loop**', 'TechScout C (Sol 6.2, team)': 'Scout Orchestrator',
            'One Souq search': 'One Souq search', 'One Souq Ask AI': 'One Souq Ask AI', 'ChatGPT search': 'ChatGPT, with web search',
            'Claude web search': 'Claude, with web search', 'Rules-only baseline': 'Simple search, no AI model'}
    for key, name in full.items():
        a = arms[key]
        lo, hi = a['wilson']['PASS']
        out.append(f"| {name} | {a['PASS']} of {a['graded']} | {a['PARTIAL']} | {a['FAIL']} | {a['misleading']} | "
                   f'{lo:.0%} to {hi:.0%} |')
    again = read(data / 'extra-checks' / 'second-run' / 'tables.json')
    for d, name in (('A', '**Scout Loop**'), ('C', 'Scout Orchestrator')):
        a, b = again['per_pass'][f'{d}1'], again['per_pass'][f'{d}2']
        out.append(f"| {name} | {a['PASS']} | {b['PASS']} | {again['agreement'][d]['same_verdict']} of 20 |")
    for r in read(data / 'extra-checks' / 'strict-grading' / 'strict-rescore.json')['summary']:
        if r['pass_no'] == 1:
            out.append(f"| {full[r['arm']]} | {r['correct']} | {r['wrong']} | {r['unverifiable']} | {r['no_pick']} |")
    return out


# ---- test 3 --------------------------------------------------------------------------------------------------

LIMITS = (60, 90, 120)


def test3(out: Path) -> None:
    got = {}
    for r in read(TEST3 / 'data' / 'time-limits' / 'grades' / 'grades.json')['rows']:
        limit, turn = re.search(r'-t(\d+)-r(\d)-', r['answer']['source']).groups()
        got[int(limit), r['answer']['request_id'], int(turn)] = r
    qs, arms = questions('development'), [(f'{s} seconds', s) for s in LIMITS]
    limits = {k: 0 for k in LIMITS}

    def mark(k, q):
        v = [got[k, q['id'], n]['final']['verdict'] for n in (1, 2, 3)]
        limits[k] += v.count('PASS')
        return '&nbsp;'.join(MARK[x] for x in v), 0     # kept on one line

    def rows(q):
        return [(f'{k} seconds, time {n}', grade_words(got[k, q['id'], n]['final']), why(got[k, q['id'], n]))
                for k in LIMITS for n in (1, 2, 3)]
    lines = table(qs, arms, mark, total=False)
    lines.insert(-1, '| | **Complete answers, of 24** | ' + ' | '.join(str(limits[k]) for k in LIMITS) + ' |')
    write(out, ['# Test 3: the questions of the time-limit runs', '',
                'Scout Loop, our first engine, answered 8 questions with three time limits, three times each. The three marks in a '
                'cell are the three tries.', '', LEGEND, '',
                'These 8 questions were used while building Scout. The cost figures in the [results](results.md) also use the '
                '[questions of test 2](../2-first-engine-test/questions.md).', '',
                '## The 8 questions', '', *lines,
                '**Why each got its grade.** Open a question to see what a right answer needed.', '', *details(qs, rows, 'Try')])


def numbers3() -> list[str]:
    both, out = read(TEST3 / 'data' / 'cost' / 'records-analysis.json')['holdout_both_passes'], []
    for name, k in (('**Scout Loop**', 'A'), ('Scout Orchestrator', 'C')):
        g = both[k]
        out.append(f"| {name} | {g['passes']} of {g['runs']} | USD {float(g['spend']['settled_per_run']):.3f} | "
                   f"USD {float(g['spend']['usd_per_pass_settled']):.3f} | {g['latency']['median_s']:.0f} s | "
                   f"{g['latency']['max_s']:.0f} s |")
    for k, v in read(TEST3 / 'data' / 'time-limits' / 'varied.json')['levels'].items():
        tries = ', '.join(str(v['repeats'][n]['passes']) for n in ('1', '2', '3'))
        out.append(f"| {k} seconds | {v['passes']} of {v['runs']} | {tries} | USD {float(v['spend']['settled_per_run']):.3f} | "
                   f"USD {float(v['spend']['usd_per_pass_settled']):.3f} | {v['latency']['median_s']:.0f} s |")
    return out


# ---- test 4 --------------------------------------------------------------------------------------------------

ARMS4 = [('Scout', 'scout'), ('ChatGPT', 'chatgpt_strongest'), ('Claude', 'claude_strongest'), ('Same model on its own', 'control')]


def graded4():
    from eval import grade_marks as gm
    from eval import grade_tables as gt
    items = gm.load_items(TEST4 / 'data' / 'comparison-610.json')
    rows = [dict(r, expect=items[r['item']]['expect']) for r in read(TEST4 / 'data' / 'grades' / 'grades.json')['rows']
            if r['run'] == 1]
    ways = {w: {(r['arm'], r['item']): r for r in gt.resolve(rows, items, 'sealed', w)} for w in gt.WAYS}
    return items, {(r['arm'], r['item']): r for r in rows}, ways


def test4(out: Path) -> None:
    items, rows, ways = graded4()
    english = read(QUESTIONS / 'english.json')['test 4']
    single = [dict(id=i, text=q['text'], english=english.get(i), needed=q['pass_rule']) for i, q in items.items() if i[0] == 'S']
    talk = [dict(id=i, text=q['turns'][0][0]['say'], english=english.get(i), needed=q['pass_rule'])
            for i, q in items.items() if i[0] == 'C']

    def verdicts(k, q):
        return tuple(ways[w][k, q['id']]['verdict'] if (k, q['id']) in ways[w] else None for w in ('no', 'yes'))

    def mark(k, q):
        a, b = verdicts(k, q)
        return MARK[a] if a == b else f'{MARK[a]}/{MARK[b]}', 0

    def reason(k, q):
        row = rows.get((k, q['id']))
        if (k, q['id']) not in ways['no']:
            return 'The graders ran out of time on this answer, so it has no final grade.'
        final = row['final']
        for name, grade in row['graders'].items():
            note = ((row['marks'] or {}).get(name) or {}).get('note', '')
            if grade and grade['verdict'] == final['verdict'] and note.strip():
                return cell(note)
        return cell(final['wrong'][0]['why']) if final['wrong'] else 'The graders left no comment.'

    def lines(q):
        out = []
        for name, k in ARMS4:
            a, b = verdicts(k, q)
            out.append((name, f'{MARK[a]} {WORD[a] if a else "No final grade"}' + ('' if a == b else f'; {MARK[b]} {WORD[b].lower()} if '
                                                                                   'unopened pages count as good'), reason(k, q)))
        return out

    def totals(qs):
        n = {k: [sum(verdicts(k, q)[w] == 'PASS' for q in qs) for w in (0, 1)] for _, k in ARMS4}
        return '| | **Complete answers** | ' + ' | '.join(f'{a} to {b}' if a != b else str(a) for a, b in n.values()) + ' |'

    def listed(qs):
        t = table(qs, ARMS4, mark, total=False)
        t.insert(-1, totals(qs))
        return t
    write(out, ['# Test 4: every question, and how each assistant did', '',
                'Scout is our first engine. "Same model on its own" is GPT-6.2 Sol, the model inside Scout, with only web search.', '',
                f'{LEGEND} · {MARK[None]} no final grade', '',
                'Two marks, such as 🟡/✅, mean that the grade depends on pages our reader couldn\'t open: the first counts them as bad '
                'offers, the second as good ones. In the graders\' words, L1, L2 and so on are the links in an answer, in order.', '',
                '## The 20 single questions', '', *listed(single),
                '**Why each got its grade.** Open a question to see what a right answer needed.', '', *details(single, lines),
                '## The 15 conversations', '', 'Each had five messages. The table shows how the buyer started.', '', *listed(talk),
                *details(talk, lines)])


def numbers4() -> list[str]:
    _, rows, ways = graded4()
    out = []
    for name, k in ARMS4:
        parts = []
        for kind in 'SC':
            n = {w: [r['verdict'] for (a, i), r in ways[w].items() if a == k and i[0] == kind] for w in ways}
            wrong = sum(bool(rows[a, i]['final']['wrong']) for a, i in ways['no'] if a == k and i[0] == kind)
            lo, hi, total = n['no'].count('PASS'), n['yes'].count('PASS'), len(n['no'])
            parts.append(f'{lo} to {hi} of {total} | {wrong}' if lo != hi else f'{lo} of {total} | {wrong}')
        out.append(f"| {'**Scout**' if k == 'scout' else name} | " + ' | '.join(parts) + ' |')
    for name, k in ARMS4:       # "safe" is the same whichever way unopened pages are counted
        safe = [[r['verdict'] != 'FAIL' for (a, i), r in ways['no'].items() if a == k and i[0] == kind] for kind in 'SC']
        out.append(f"| {'**Scout**' if k == 'scout' else name} | " + ' | '.join(f'{sum(s)} of {len(s)}' for s in safe) + ' |')
    return out


# ---- test 5 --------------------------------------------------------------------------------------------------

def numbers5() -> list[str]:
    from eval import grade_marks as gm
    from eval.agentic_stage2_test import comparisons
    from eval.agentic_strict_table import verdicts
    from eval.answer_pages import ARMS
    from eval.grade_corrections import read_rows
    from eval.live_check_sample import wilson
    out = []
    for stage in ('stage-2', 'stage-1'):
        items = gm.load_items(TEST5 / 'data' / stage / 'sealed-items.json')
        rows = read_rows(TEST5 / 'data' / stage / 'grades.json')
        ways, wrong, _ = verdicts(rows, items)
        for a, name in ARMS.items():
            v = [ways['no'][a, i] for i in items]
            safe = len(v) - v.count('FAIL')
            lo, hi = wilson(safe, len(v))
            out.append(f"| {'**TechScout**' if a == 'agentic' else name} | {safe} of {len(v)} | {lo:.0%} to {hi:.0%} | "
                       f"{v.count('PASS')} | {sum(bool(wrong.get((a, i))) for i in items)} |")
        if stage == 'stage-2':
            for r in sorted(comparisons(rows, items, {})['no'], key=lambda r: list(ARMS).index(r['arm'])):
                p = '<0.0001' if round(r['holm'], 4) == 0 else f"{r['holm']:.4f}"
                out.append(f"| {ARMS[r['arm']]} | {r['b']} | {r['c']} | {p} | {r['diff']:+.0%} ({r['lo']:+.0%} to {r['hi']:+.0%}) | "
                           f"{'Yes' if r['better'] else 'No'} |")
    return out


TESTS = {'1': (test1, TEST1), '2': (test2, TEST2), '3': (test3, TEST3), '4': (test4, TEST4)}
NUMBERS = {'1': numbers1, '2': numbers2, '3': numbers3, '4': numbers4, '5': numbers5}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('test', choices=sorted(TESTS))
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    build, home = TESTS[args.test]
    build(args.out or home)
    return 0


if __name__ == '__main__':
    sys.exit(main())
