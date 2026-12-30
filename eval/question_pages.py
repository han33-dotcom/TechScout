"""A readable list of a test's questions, with every assistant's grade and why, from saved files. No call is made.

    python -m eval.question_pages 2 [--out DIR]      # writes questions.md of test 2

Everything comes from the committed questions, what a right answer needed, and the blind grades; only the English
translations are written by hand (``results/questions/english.json``). ``eval/reproduce.py`` rebuilds the page and
compares it. The final evaluation has a full page for each question instead (``eval/answer_pages.py``).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS = ROOT / 'results'
QUESTIONS = RESULTS / 'questions'
MARK = {'PASS': '✅', 'PARTIAL': '🟡', 'FAIL': '❌', None: '–'}
WORD = {'PASS': 'Complete', 'PARTIAL': 'Incomplete', 'FAIL': 'Failed', None: 'No answer recorded'}
TEST2 = RESULTS / '2-first-engine-test'
ARMS2 = (('Scout Loop', 'techscout', 'A'), ('Scout Orchestrator', 'techscout', 'C'), ('One Souq search', 'onesouq-search', None),
         ('One Souq Ask AI', 'onesouq-ask-ai', None), ('ChatGPT', 'chatgpt-search', None),
         ('Claude', 'claude-web-search', None), ('No AI model', 'rules-baseline', None))


def read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def cell(text: str) -> str:
    return re.sub(r'\s+', ' ', text).replace('|', '\\|').replace('<', '&lt;').strip()


def questions(*names: str) -> list[dict]:
    """The questions of the named sets, each with its translation and what a right answer needed."""
    english, out = read(QUESTIONS / 'english.json')['english'], []
    for name in names:
        cases = read(QUESTIONS / f'{name}-expectations.json')['cases']
        cases = {c['id']: c for c in cases} if isinstance(cases, list) else cases
        for q in read(QUESTIONS / f'{name}.json')['requests']:
            out.append(dict(id=q['id'], text=q['text'], english=english.get(q['id']), needed=cases[q['id']]['pass']))
    return out


def why(row: dict | None) -> str:
    """A grader's own words: one who gave the final grade."""
    if row is None:
        return 'No answer could be recorded.'
    final = row['final']
    for grade in row['graders'].values():
        if grade and grade['verdict'] == final['verdict'] and grade['misleading'] == final['misleading'] and grade['note']:
            return cell(grade['note'])
    return cell(final['note'])


def test2(out: Path) -> None:
    rows = {}
    for r in read(TEST2 / 'data' / 'grades' / 'grades.json')['rows']:
        a = r['answer']
        rows[a['system'], a.get('design') if a['system'] == 'techscout' else None, a['request_id']] = r
    new, old = questions('holdout-10', 'holdout-10b'), questions('eval-20')
    names = [n for n, _, _ in ARMS2]

    def grade(arm, q):
        return rows.get((arm[1], arm[2], q['id']))

    def table(qs):
        lines = ['| | Question | ' + ' | '.join(names) + ' |', '|' + ' --- |' * (2 + len(names))]
        for q in qs:
            said = cell(q['text']) + (f'<br>*{cell(q["english"])}*' if q['english'] else '')
            marks = []
            for arm in ARMS2:
                r = grade(arm, q)
                marks.append(MARK[r['final']['verdict'] if r else None])
            lines.append(f'| {q["id"]} | {said} | ' + ' | '.join(marks) + ' |')
        total = ' | '.join(str(sum(bool(grade(arm, q)) and grade(arm, q)['final']['verdict'] == 'PASS' for q in qs))
                           for arm in ARMS2)
        return lines + [f'| | **Complete answers** | {total} |', '']

    def details(qs):
        lines = []
        for q in qs:
            lines += ['<details>', f'<summary><b>{q["id"]}</b> · {cell(q["english"] or q["text"])}</summary>', '',
                      f'**What a right answer needed:** {cell(q["needed"])}', '',
                      '| Assistant | Grade | Why, in a grader\'s words |', '| --- | --- | --- |']
            for arm in ARMS2:
                r = grade(arm, q)
                v = r['final']['verdict'] if r else None
                bad = ', misleading' if r and r['final']['misleading'] else ''
                lines.append(f'| {arm[0]} | {MARK[v]} {WORD[v]}{bad} | {why(r)} |')
            lines += ['', '</details>', '']
        return lines

    text = ['# Test 2: every question, and how each assistant did', '',
            'Scout is our first engine; it was tested in two designs, Scout Loop and Scout Orchestrator. "No AI model" is a simple '
            'search with fixed rules.', '',
            f'{MARK["PASS"]} complete · {MARK["PARTIAL"]} incomplete, but not misleading · {MARK["FAIL"]} failed · '
            f'{MARK[None]} no answer recorded (One Souq\'s assistant reached its daily limit)', '',
            '## The 20 new questions', '', 'These decide the result: nobody had used them while building Scout.', '',
            *table(new), '**Why each got its grade.** Open a question to see what a right answer needed.', '', *details(new),
            '## The 20 questions from test 1', '',
            'For context only: these had been used while building Scout, so its results here are flattering.', '',
            *table(old), *details(old),
            '---', '', 'Built from the saved grades by [`eval/question_pages.py`](../../eval/question_pages.py). The English '
            'translations are ours. [Results](results.md) · [Method](method.md) · [Summary](README.md)']
    out.mkdir(parents=True, exist_ok=True)
    (out / 'questions.md').write_text('\n'.join(text) + '\n', encoding='utf-8', newline='\n')


def numbers2() -> list[str]:
    """The table rows of test 2's results.md, from the saved tables. eval/reproduce.py checks that the page has them."""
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


TESTS = {'2': (test2, TEST2)}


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
