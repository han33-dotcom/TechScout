"""Write the run lock for the issue #272 evaluation before any of its requests is run.

    python eval/lock_272.py > acceptance/scout/eval-20/run-lock.json

Extends eval/scout_lock.py: the same model route, prompt versions, limits, shop directory hash and
catalog index dates, plus the pipeline prompt version, the designs compared, the number of runs, the
SHA-256 of the 20 requests and of their grading expectations (read only after every run finishes), and
the commits combined for this run. Commit the lock, then run without changing code, config or indexes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval import scout_lock  # noqa: E402
from app.scout import pipeline  # noqa: E402

REQUESTS = 'acceptance/scout/requests/eval-20.json'
EXPECTATIONS = 'acceptance/scout/requests/eval-20-expectations.json'
MODELS = ('sol62', 'sonnet55')


def main() -> int:
    # The base lock runs as its own process (it reconfigures stdout); only its input list is replaced.
    code = ('import sys; sys.path.insert(0, "."); from eval import scout_lock; '
            f'scout_lock.INPUTS = [{REQUESTS!r}]; sys.exit(scout_lock.main())')
    done = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
                          env=dict(os.environ, PYTHONIOENCODING='utf-8'), check=True)
    lock = json.loads(done.stdout)
    lock['issue'] = 272
    lock['prompts']['pipeline'] = pipeline.PROMPT_VERSION
    models = {}
    for name in MODELS:
        inference = json.loads((ROOT / 'var' / f'inference-{name}.json').read_text(encoding='utf-8-sig'))['inference']
        route = inference['route']
        models[name] = dict(config=f'var/inference-{name}.json', model=route['model'],
                            serving_provider=route['provider'], effort=inference.get('effort'), rates=route['rates'],
                            pricing_checked_on=inference.get('pricing_checked_on'), fallback='disabled')
    lock['model'] = 'see models: the same designs, limits and requests run on each model'
    lock['models'] = models
    lock['expectations'] = {EXPECTATIONS: scout_lock.sha(ROOT / EXPECTATIONS)}
    lock['combined'] = {
        'main': '81bfa67 (PR #269 merged)',
        'fix/scout-shared-checker': '2b4f9b2 (PR #279, checker fixes)',
        'ahmad/scout-pipeline': '6ab8eae (PR #278, designs B and C; not merged)',
        'test/scout-eval-20': 'd686663 (PR #270, the 20 requests with E19 replaced)'}
    lock['designs'] = {'A': 'single tool loop (app.scout.agent)', 'B': 'pipeline, code orchestrates and writes',
                       'C': 'team, LLM orchestrator and search agent'}
    lock['runs'] = ('one run per request, design and model (120 runs). Each request runs all six model and design '
                    'combinations back to back before the next request; the model order alternates and the design '
                    'order rotates from request to request.')
    lock['scope'] = 'listed (buyer contract v2: listed prices before VAT and delivery)'
    lock['order'] = ['E01-E20 in file order']
    lock['smoke_test'] = 'development request D08 on A, B and C with each model, before this lock; not scored'
    lock['rule'] = ('Run on this commit with no code, prompt, directory or index change. The expectations file is '
                    'read only after all 120 runs have finished.')
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(lock, indent=1, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
