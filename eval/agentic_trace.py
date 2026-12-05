"""Print one answer of the Agentic engine's evaluation (#614) as a trace: request, turns, code's checks, grade.

    python -m eval.agentic_trace acceptance/scout/agentic-experiment/stage-2 agentic S06

Joins the exported transcript (``transcripts/<arm>/<item>.json``, or ``<item>-1.json`` for the apps) with its row in
``grades.json``. Line numbers point into the transcript file, so a document can cite them. Offline: no call is made.

What the exported transcripts keep for the Agentic engine: each turn's buyer line, reply, links, send and reply times,
cost, and per send the number of code checks of the draft (``rounds``; more than 1 means code sent a draft back) and
whether the limit forced an answer (``forced``). They do not keep the tool calls or the checker's messages; the
runner's own records were not committed. For the apps, the web searches and tool calls are in ``events``.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import textwrap

WIDTH = 100


def transcript_path(stage_dir: Path, arm: str, item: str) -> Path:
    base = Path(stage_dir) / 'transcripts' / arm
    for name in (f'{item}.json', f'{item}-1.json'):
        if (base / name).exists():
            return base / name
    raise FileNotFoundError(f'no transcript for {arm} {item} in {base}')


def _lines(path: Path) -> dict:
    """Line numbers of each turn's "buyer" and "reply" keys, in order."""
    found = dict(buyer=[], reply=[])
    for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        s = line.strip()
        for key in found:
            if s.startswith(f'"{key}":'):
                found[key].append(n)
    return found


def _secs(a: str | None, b: str | None) -> str:
    if not a or not b:
        return 'no reply'
    d = datetime.fromisoformat(b.replace('Z', '+00:00')) - datetime.fromisoformat(a.replace('Z', '+00:00'))
    return f'{d.total_seconds():.1f} s'


def _wrap(text: str, indent: str = '    ') -> list[str]:
    out = []
    for para in text.splitlines() or ['']:
        out += textwrap.wrap(para, WIDTH, initial_indent=indent, subsequent_indent=indent) or [indent]
    return out


def render(stage_dir: Path, arm: str, item: str) -> str:
    path = transcript_path(stage_dir, arm, item)
    t = json.loads(path.read_text(encoding='utf-8'))
    rows = json.loads((Path(stage_dir) / 'grades.json').read_text(encoding='utf-8'))['rows']
    g = next((r for r in rows if r['arm'] == arm and r['item'] == item and r['run'] == 1), None)
    where = _lines(path)
    out = [f'{arm} {item} ({t["language"]}), model {t["model"]} {t.get("effort") or ""}'.rstrip(),
           f'transcript: {path.as_posix()}', '']
    for n, turn in enumerate(t['turns']):
        bl = where['buyer'][n] if n < len(where['buyer']) else '?'
        rl = where['reply'][n] if n < len(where['reply']) else '?'
        out.append(f'TURN {n + 1}  buyer at line {bl}, reply at line {rl}, status {turn["status"]}')
        out += _wrap('BUYER: ' + turn['buyer'])
        for s in turn['sends']:
            extra = ''
            if 'rounds' in s:
                extra = f', code checks of the draft: {s["rounds"]}, forced: {s.get("forced") or "no"}'
            out.append(f'    SEND {s["sent"]} -> {s["received"] or "-"} ({_secs(s["sent"], s["received"])}), '
                       f'{s["status"]}{extra}')
        if 'cost_usd' in turn:
            out.append(f'    COST USD {turn["cost_usd"]} (all sends of this turn)')
        for e in turn.get('events') or []:
            if e.get('type') in ('web_search', 'tool_use'):
                out.append(f'    {e["type"].upper()}: ' + str(e.get('query') or e.get('name') or '')[:90])
        out += _wrap('REPLY: ' + turn['reply'])
        out.append('')
    if g is None:
        out.append('GRADE: none')
        return '\n'.join(out) + '\n'
    f = g['final']
    out.append(f'GRADE  decided by {g["decided_by"]}; links read: {json.dumps(g["links"])}')
    if f is None:
        out.append('    no final grade')
        return '\n'.join(out) + '\n'
    out.append(f'    verdict {f["verdict"]} (unverified picks as good: {f["yes"]["verdict"]}), outcome {f["outcome"]}, '
               f'good picks {f["goods"]}, pick pages opened {f["pick_opened"]}')
    pts = {k: v for k, v in f['points'].items() if v != 'na'}
    if pts:
        out.append(f'    card rules: {pts}')
    for kind in ('wrong', 'unsupported'):
        for c in f[kind]:
            out += _wrap(f'{kind.upper()} (reply {c["reply"]}): "{c["quote"]}" - {c["why"]}')
    for k, m in (g.get('marks') or {}).items():
        if m and m.get('note'):
            out += _wrap(f'GRADER {k}: {m["note"]}')
    return '\n'.join(out) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('stage_dir', type=Path)
    ap.add_argument('arm')
    ap.add_argument('item')
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        print(render(args.stage_dir, args.arm, args.item), end='')
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
