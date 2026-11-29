"""Run the issue #272 evaluation: every request on designs A, B and C with each model, interleaved.

    python eval/run_272.py acceptance/scout/requests/eval-20.json --out var/scout-eval/272
    python eval/run_272.py acceptance/scout/requests/development.json --ids D08 --out var/scout-eval/272-smoke

For each request, in file order, all six model and design combinations run back to back, so they see
nearly the same shop prices and stock. The model order alternates and the design order rotates from one
request to the next. Each combination is one call of eval/run_scout.py with that model's inference
configuration; reports land in <out>/<model>/<design>/<id>.json and one summary row per run is appended
to <out>/rows.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
MODELS = ('sol62', 'sonnet55')
DESIGNS = ('A', 'B', 'C')
# Each run is a new process, so a shop's "slow down" is not remembered across runs: pause longer.
GAP_S = 10.0


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('requests')
    p.add_argument('--out', required=True)
    p.add_argument('--ids', nargs='*')
    args = p.parse_args(argv)
    raw = json.loads(Path(args.requests).read_text(encoding='utf-8'))
    ids = [r['id'] for r in raw['requests'] if not args.ids or r['id'] in args.ids]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = out / 'rows.jsonl'
    for n, rid in enumerate(ids):
        models = MODELS if n % 2 == 0 else MODELS[::-1]
        designs = DESIGNS[n % 3:] + DESIGNS[:n % 3]
        for model in models:
            env = dict(os.environ, TECHSCOUT_INFERENCE_CONFIG=str(ROOT / 'var' / f'inference-{model}.json'),
                       PYTHONIOENCODING='utf-8')
            cmd = [sys.executable, str(ROOT / 'eval' / 'run_scout.py'), args.requests, '--out', str(out / model),
                   '--ids', rid, '--arm', *designs, '--gap', str(GAP_S)]
            done = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8')
            with rows.open('a', encoding='utf-8') as f:
                for line in done.stdout.splitlines():
                    if line.startswith('{"arm"'):
                        row = dict(json.loads(line), model=model, request_order=n + 1)
                        f.write(json.dumps(row, ensure_ascii=False) + '\n')
                        print(json.dumps(row, ensure_ascii=False), flush=True)
            time.sleep(GAP_S)
            if done.returncode != 0:
                print(json.dumps(dict(model=model, id=rid, returncode=done.returncode,
                                      stderr=done.stderr[-800:])), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
