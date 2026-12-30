"""Saved grades with their published corrections applied. No call is made.

``grades.json`` is never edited: it keeps every grade as the graders gave it. A correction is a line in
``corrections.json`` beside it: which wrong claim is removed, by which rule, and the verdict that follows. The scripts
that build the published tables read their rows here, so a table and its correction can't drift apart.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path


def apply(rows: list[dict], corrections: list[dict]) -> list[dict]:
    """The rows with each correction applied to its final grade, both ways of counting unverified picks. A correction
    that doesn't fit the grade it names is an error, never skipped."""
    out = list(rows)
    for c in corrections:
        name = f"{c['arm']} {c['item']} run {c['run']}"
        at = [i for i, r in enumerate(out) if (r['arm'], r['item'], r['run']) == (c['arm'], c['item'], c['run'])]
        if len(at) != 1 or not out[at[0]]['final']:
            raise ValueError(f'correction of {name}: there is not exactly one final grade for it')
        row = copy.deepcopy(out[at[0]])
        for final in (row['final'], row['final']['yes']):
            left = [w for w in final['wrong'] if w['quote'] != c['remove_wrong_claim']]
            if final['verdict'] != c['verdict_before'] or len(left) == len(final['wrong']):
                raise ValueError(f'correction of {name}: the grade does not hold the verdict and claim it names')
            if left:
                raise ValueError(f'correction of {name}: another wrong claim still decides the grade')
            final.update(wrong=left, verdict=c['verdict'])
            if final['points'].get('C5') == 'no':       # C5 is "no wrong claim in any reply"
                final['points']['C5'] = 'yes'
        out[at[0]] = row
    return out


def read_rows(grades: Path) -> list[dict]:
    """The rows of a ``grades.json``, corrected when a ``corrections.json`` lies beside it."""
    grades = Path(grades)
    rows = json.loads(grades.read_text(encoding='utf-8'))['rows']
    fixes = grades.with_name('corrections.json')
    return apply(rows, json.loads(fixes.read_text(encoding='utf-8'))['corrections']) if fixes.is_file() else rows


def note(grades: Path) -> str:
    """One line for a table built from corrected grades; empty when nothing is corrected."""
    fixes = Path(grades).with_name('corrections.json')
    if not fixes.is_file():
        return ''
    named = ', '.join(f"{c['arm']} {c['item']} from {c['verdict_before']} to {c['verdict']} ({c['date']})"
                      for c in json.loads(fixes.read_text(encoding='utf-8'))['corrections'])
    return f'Corrected after publication, as recorded in [corrections.json](corrections.json): {named}.'
