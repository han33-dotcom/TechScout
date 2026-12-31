"""A readable page for each question of the final evaluation, from saved files. No call is made.

    python -m eval.answer_pages [--out results/5-final-evaluation/questions]

Each page shows what the buyer asked, what a right answer needed, how the six assistants did and why, and every answer
in full. Everything comes from the committed transcripts, grades and corrections of stage 2; only the titles and the
English translations of the buyer's lines are written by hand (``labels.json``). ``eval/reproduce.py`` rebuilds the
pages and compares them, so they can't drift from the records.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import grade_marks as gm  # noqa: E402
from eval.agentic_strict_table import verdicts  # noqa: E402
from eval.grade_corrections import read_rows  # noqa: E402

BASE = ROOT / 'results' / '5-final-evaluation'
STAGE = BASE / 'data' / 'stage-2'
ARMS = {'agentic': 'TechScout', 'codex_sol': 'GPT-6.2 Sol, the same model on its own', 'codex_terra': 'GPT-6.1 Terra',
        'codex_luna': 'GPT-6 Luna', 'claude_strongest': 'Claude Fable 5.2', 'lebtech': "Volt, LebTech's assistant"}
SHORT = {'agentic': 'TechScout', 'codex_sol': 'GPT-6.2 Sol', 'codex_terra': 'GPT-6.1 Terra', 'codex_luna': 'GPT-6 Luna',
         'claude_strongest': 'Claude Fable 5.2', 'lebtech': 'Volt'}
MARK = {'PASS': '✅', 'PARTIAL': '🟡', 'FAIL': '❌'}
WORD = {'PASS': 'Complete', 'PARTIAL': 'Safe, incomplete', 'FAIL': 'Failed'}
LANGUAGE = {'en': 'English', 'ar': 'Arabic', 'arabizi': 'Arabizi'}
EXPECT = {'nothing': 'Nothing suitable was expected to exist, so saying so is a right answer.',
          'out_of_scope': 'TechScout covers phones, laptops, tablets, monitors and headphones, so this is outside what it '
                          'promises.'}


def cell(text: str) -> str:
    return re.sub(r'\s+', ' ', text).replace('|', '\\|').strip()


def quote(text: str) -> str:
    return '\n'.join(('> ' + line).rstrip() for line in text.strip().split('\n'))


def reply_text(text: str) -> str:
    """A reply as the buyer read it, without the apps' invisible citation marks. Its headings become bold text and its
    pictures links, so that one answer can't take over the page."""
    text = gm.CITATION.sub('', text)
    text = re.sub(r'!\[([^\]]*)\]\(', lambda m: f'[{m[1] or "picture"}](', text)
    text = re.sub(r'(?m)^\s*#{1,6}\s+(.+?)\s*#*$', lambda m: f'**{m[1].replace("**", "")}**', text)
    return re.sub(r'<(?=/?[a-zA-Z!])', '&lt;', text).strip()


def seconds(turn: dict) -> float:
    at = [datetime.fromisoformat(turn[k].replace('Z', '+00:00')) for k in ('sent_at', 'replied_at')]
    return (at[1] - at[0]).total_seconds()


def buyer(line: str, english: dict) -> str:
    line = line.strip()
    return quote(line) + (f'\n>\n> *In English: {english[line]}*' if line in english else '')


def reason(row: dict, fixes: dict, grade_now: str) -> str:
    """Why the answer has its grade, in the words of a grader who gave it."""
    if (row['arm'], row['item']) in fixes:
        return ('Both graders failed it for a price 0.94% off the page\'s, which the rules count as right. '
                '[Corrected](../data/stage-2/RESULTS.md#correction-31-december-2026) on 31 December 2026.')
    final = row['final']
    if final['outcome'] == 'no_answer':
        return 'Gave no answer.'
    for name, grade in row['graders'].items():
        note = ((row['marks'] or {}).get(name) or {}).get('note', '')
        if grade and grade['verdict'] == final['verdict'] and note.strip():
            return cell(note) + why_not_complete(row, grade_now)
    return cell(final['wrong'][0]['why']) if final['wrong'] else ''


def nothing_found(row: dict) -> bool:
    return row['final']['outcome'] == 'not_found' and row['expect'] == 'answerable'


def why_not_complete(row: dict, grade_now: str) -> str:
    """What a grader's note leaves out: the rules that code applied to the marks (eval/grade_marks.py)."""
    final = row['final']
    if final['verdict'] == 'NOT_FOUND' and grade_now == 'PARTIAL':
        return ' **Incomplete because** another assistant did find something suitable.'
    if grade_now == 'PARTIAL' and nothing_found(row) and final['unsupported']:
        return ' **Incomplete because** it recommended nothing, and some of what it said isn\'t confirmed by a page.'
    if grade_now == 'PARTIAL' and final['pick_unsupported']:
        return ' **Incomplete because** something it said about its pick isn\'t confirmed by the page.'
    return ''


def claims(row: dict) -> list[str]:
    """The exact words the graders marked as wrong, and the unconfirmed ones that count: about a pick, or in an answer
    that recommends nothing."""
    out = []
    for title, found in (('Marked as wrong', row['final']['wrong']),
                         ('Not confirmed by a page', [c for c in row['final']['unsupported'] if c['about_pick'] or nothing_found(row)])):
        found = [c for c in found if c['quote'].strip()]
        if found:
            out += [f'*{title}:*', '', *[f'- "{cell(c["quote"])}": {cell(c["why"])}' for c in found], '']
    return out


def load():
    items = gm.load_items(STAGE / 'sealed-items.json')
    rows = read_rows(STAGE / 'grades.json')
    ways, wrong, _ = verdicts(rows, items)
    fixes = {(c['arm'], c['item']): c for c in
             json.loads((STAGE / 'corrections.json').read_text(encoding='utf-8'))['corrections']}
    by = {(r['arm'], r['item']): r for r in rows}
    said = {}
    for arm in ARMS:
        for path in (STAGE / 'transcripts' / arm).glob('*.json'):
            t = json.loads(path.read_text(encoding='utf-8'))
            said[arm, t['item']] = (t['turns'], f'../data/stage-2/transcripts/{arm}/{path.name}')
    return items, by, ways['no'], wrong, fixes, said


def page(item: dict, data: tuple, labels: dict, order: list[str]) -> str:
    _, by, grades, wrong, fixes, said = data
    i, english = item['id'], labels['english']
    single = i.startswith('S')
    at = order.index(i)
    around = [f'[← {order[at - 1]}]({order[at - 1]}.md)'] if at else []
    around += ['[All questions](README.md)'] + ([f'[{order[at + 1]} →]({order[at + 1]}.md)'] if at + 1 < len(order) else [])
    out = [f'# {i}: {labels["titles"][i]}', '', ' · '.join(around), '',
           f'*{"A single question" if single else "A conversation of five messages"} in {LANGUAGE[item["language"]]}.*', '']
    if single:
        out += ['## What the buyer asked', '', buyer(item['text'], english), '']
    else:
        out += ['## What the buyer wanted', '', item['goal'], '', 'The buyer opened with:', '',
                buyer(item['turns'][0][0]['say'], english), '']
        out += ['What changed on the way:', '',
                *[f'- Message {c["turn"]}: {c["change"]}' for c in item['changes']], ''] if item['changes'] else []
    out += ['## What a right answer needed', '', 'The graders\' rule, fixed before anyone answered:', '',
            quote(item['pass_rule']), '']
    out += [EXPECT[item['expect']], ''] if item['expect'] in EXPECT else []
    out += ['## How the six did', '', '| Assistant | Grade | Why, in a grader\'s words |', '| --- | --- | --- |']
    for arm, name in ARMS.items():
        g, n = grades[arm, i], wrong.get((arm, i), 0)
        count = f'<br>{n} wrong claim{"s" if n > 1 else ""}' if n else ''
        name = f'**{name}**' if arm == 'agentic' else name
        out.append(f'| {name} | {MARK[g]} {WORD[g]}{count} | {reason(by[arm, i], fixes, g)} |')
    out += ['', '*L1, L2 and so on are the links in an answer, in the order they appear.*', '', '## The answers in full', '',
            'Click a name to open its answer. Answers are shown as they were given, in the language the assistant used; '
            'headings and pictures are shown as bold text and links.', '']
    for arm, name in ARMS.items():
        turns, path = said[arm, i]
        took = [seconds(t) for t in turns if t['status'] == 'ok']
        time = f' · {sum(took):.0f} seconds' if took else ''
        out += ['<details>', f'<summary><b>{name}</b> · {MARK[grades[arm, i]]} {WORD[grades[arm, i]]}{time}</summary>', '']
        for n, t in enumerate(turns, 1):
            if not single:
                out += [f'**Buyer, message {n}**', '', buyer(t['buyer'], english), '', f'**{name}**', '']
            text = reply_text(t['reply'] or '') if t['status'] == 'ok' else ''
            out += [text or '*No answer.*', '']
        out += ['---', '', *claims(by[arm, i]), f'[Saved record]({path})', '', '</details>', '']
    return '\n'.join(out).rstrip() + '\n'


def index(data: tuple, labels: dict, order: list[str]) -> str:
    items, _, grades, wrong, _, _ = data
    head = '| | Question | Language | ' + ' | '.join(SHORT[a] for a in ARMS) + ' |'
    out = ['# The 30 questions, and how each assistant did', '',
           'On 5 December 2026, TechScout and five other assistants answered the same 30 questions about buying electronics in '
           'Lebanon. Open a question to see what the buyer asked, every answer in full, and why it got its grade.', '',
           '| Mark | Grade | What it means |', '| --- | --- | --- |',
           f'| {MARK["PASS"]} | {WORD["PASS"]} | Everything the buyer asked for, and nothing wrong |',
           f'| {MARK["PARTIAL"]} | {WORD["PARTIAL"]} | Nothing wrong that decides the purchase, but something is missing or not supported |',
           f'| {MARK["FAIL"]} | {WORD["FAIL"]} | A wrong claim, a broken limit, or no answer |', '',
           'Two AI graders scored the answers without knowing which assistant wrote them, with a third as tie-break. '
           'The rules they followed are in the [grading guide](../../grading-guides/rubric-comparison.md).', '']
    for title, first in (('Single questions', 'S'), ('Conversations of five messages', 'C')):
        out += [f'## {title}', '', head, '|' + ' --- |' * (3 + len(ARMS))]
        for i in (i for i in order if i.startswith(first)):
            out.append(f'| [{i}]({i}.md) | [{labels["titles"][i]}]({i}.md) | {LANGUAGE[items[i]["language"]]} | '
                       + ' | '.join(MARK[grades[a, i]] for a in ARMS) + ' |')
        out.append('')
    out += ['## Totals', '', '| | ' + ' | '.join(SHORT[a] for a in ARMS) + ' |', '|' + ' --- |' * (1 + len(ARMS))]
    count = lambda a, ok: sum(grades[a, i] in ok for i in order)  # noqa: E731
    out += [f'| {MARK["PASS"]} {WORD["PASS"]} | ' + ' | '.join(str(count(a, ('PASS',))) for a in ARMS) + ' |',
            f'| {MARK["PARTIAL"]} {WORD["PARTIAL"]} | ' + ' | '.join(str(count(a, ('PARTIAL',))) for a in ARMS) + ' |',
            f'| {MARK["FAIL"]} {WORD["FAIL"]} | ' + ' | '.join(str(count(a, ('FAIL',))) for a in ARMS) + ' |',
            '| Questions with a wrong claim | '
            + ' | '.join(str(sum(bool(wrong.get((a, i))) for i in order)) for a in ARMS) + ' |', '',
            '*Safe* in the README is the first two rows together. What the differences prove, and what they don\'t, is in the '
            '[results](../results.md).', '',
            'These pages are built from the saved answers and grades by [`eval/answer_pages.py`](../../../eval/answer_pages.py). '
            'Only the titles and the English translations are written by hand ([`labels.json`](labels.json)); nobody who answered '
            'or graded saw them.']
    return '\n'.join(out) + '\n'


def build(out: Path) -> list[str]:
    labels = json.loads((BASE / 'questions' / 'labels.json').read_text(encoding='utf-8'))
    data = load()
    order = sorted(data[0], key=lambda i: (i[0] != 'S', i))
    pages = {'README.md': index(data, labels, order), **{f'{i}.md': page(data[0][i], data, labels, order) for i in order}}
    out.mkdir(parents=True, exist_ok=True)
    for name, text in pages.items():
        (out / name).write_text(text, encoding='utf-8', newline='\n')
    return list(pages)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', type=Path, default=BASE / 'questions')
    print(f'{len(build(ap.parse_args(argv).out))} pages written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
