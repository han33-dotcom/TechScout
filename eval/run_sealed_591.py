"""Test A of #591: the conversation reader on the sealed half of the #583 messages.

Usage (paid, about USD 0.50; needs Hasan's yes in the session that runs it):

    python -m eval.run_sealed_591 --sealed <file> --inference var/inference-sol62.json --out <file.json> --cap 2.00

Right before the run `check_sealed` compares the file with its committed SHA-256, counts and format; anything but 'ok'
stops the run. ``--check-only`` does just that, free. The full report holds sealed texts, so ``--out`` and the sealed
file must be outside the repository; only ids and marks are printed. Marking and rules are #583's, unchanged.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'acceptance/scout/reader-583'


def outside(path: Path) -> Path:
    path = path.resolve()
    if path == ROOT or ROOT in path.parents:
        raise SystemExit(f'must be outside the repository: {path.name}')
    return path


def load(sealed: Path) -> list[dict]:
    from eval.reader_583 import check_sealed
    manifest = json.loads((FOLDER / 'sealed-manifest.json').read_text(encoding='utf-8'))
    public = json.loads((FOLDER / 'messages-visible.json').read_text(encoding='utf-8'))['items']
    state = check_sealed(sealed, manifest, public)
    if state != 'ok':
        raise SystemExit(f'sealed file {state}')
    return json.loads(sealed.read_text(encoding='utf-8'))['items']


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--sealed', type=Path, required=True)
    ap.add_argument('--inference', type=Path)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--cap', type=Decimal, default=Decimal('2.00'))
    ap.add_argument('--check-only', action='store_true')
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    items = load(outside(args.sealed))
    print(f'sealed file ok: {len(items)} items')
    if args.check_only:
        return 0
    if not args.out or not args.inference:
        raise SystemExit('--out and --inference are required')
    out = outside(args.out)
    if out.exists():
        raise SystemExit('the first result stands: the output file already exists')
    from app.inference import PATH_VARIABLE
    os.environ[PATH_VARIABLE] = str(args.inference.resolve())
    from app.scout.__main__ import ledger_budget, make_provider
    from app.scout.conversation_reader import READER_EFFORT, READER_INPUT_BYTES, READER_OUTPUT_TOKENS, \
        READER_SECONDS, READER_VERSION
    from eval.run_reader_583 import run
    provider = make_provider(READER_INPUT_BYTES, READER_OUTPUT_TOKENS, READER_SECONDS)
    route = provider.settings.routes[0]
    started = datetime.now(timezone.utc)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    report = run(provider, items, cap=args.cap, budget_factory=ledger_budget,
                 run_tag='sealed' + started.strftime('%Y%m%dT%H%M%S'))
    report = dict(issue=591, test='test A (#583 sealed half)', reader=READER_VERSION, commit=commit, model=route.model,
                  serving_provider=route.provider, effort=READER_EFFORT, started=started.isoformat(),
                  finished=datetime.now(timezone.utc).isoformat(), cap_usd=str(args.cap), **report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps(dict(n=report['marks'], verdict=report['verdict'], usd=report['usd']), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
