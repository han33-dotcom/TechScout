"""The #384 live check: draw the offer sample from the committed #289 records, and the fixed statistics.

The protocol is acceptance/scout/eval-289/live-check/README.md. The sample, its seed and the statistics
below were fixed before the #289 records were read.

    python eval/live_check_sample.py draw --records acceptance/scout/eval-289/runs/sol62.jsonl.gz \
        --out acceptance/scout/eval-289/live-check

``draw`` refuses to run until the #382 manual baseline has all 20 records (the same person does both,
and the sample shows TechScout's answers). It writes three files and never overwrites them:

- ``checklist.csv``: pass 1. Check id, design, request id and offer URL, with empty columns for what the
  page shows. No claim from the answer and no grade.
- ``claims.json``: pass 2. What the answer said about each sampled offer and when its evidence was read.
  Opened only after every page in the checklist is recorded.
- ``sample.json``: the seed, the records file's SHA-256, the sampling frame and the draw.

Nothing here opens a network connection.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]

SEED = 384
PER_DESIGN = 20
DESIGNS = ('A', 'C')
REQUEST_IDS = tuple(f'H{i:02d}' for i in range(1, 21))
SHOWN_TIERS = ('best', 'alternative')       # offers shown to the buyer as a match
MANUAL_DIR = 'acceptance/scout/eval-289/manual'
CHECK_COLUMNS = ('check_id', 'design', 'request_id', 'url', 'checked_at_utc', 'page_gone', 'page_title',
                 'page_variant', 'listed_price', 'currency', 'stock_wording', 'condition_wording',
                 'evidence_file', 'notes')
OUTCOMES = ('page gone', 'wrong variant', 'wrong price', 'wrong stock', 'wrong condition', 'correct')
BOOTSTRAP_REPS = 10_000


# ---------------------------------------------------------------- the draw -----------------------

def read_records(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _utc(value: str) -> str:
    t = datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)
    return t.replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def evidence_read_at(record: dict, shop_id: str | None, url: str | None = None) -> str | None:
    """When the scout's evidence for this offer was read: the latest ``observed_at`` of the run's
    observations of that URL; failing that, the run time less the snapshot's age when the shop was searched
    in the catalogue. None when the record does not say."""
    seen = [o['observed_at'] for o in record.get('observations') or []
            if url and o.get('url') == url and o.get('observed_at')]
    if seen:
        return max(_utc(s) for s in seen)
    catalog = record.get('catalog') or {}
    at = catalog.get('at')
    if not at:
        return None
    run_at = datetime.fromisoformat(at.replace('Z', '+00:00')).astimezone(timezone.utc)
    shop = (catalog.get('shops') or {}).get(shop_id) or {}
    age = shop.get('age_hours')
    if shop.get('search') not in (None, 'live') and age is not None:
        run_at -= timedelta(hours=float(age))
    return run_at.replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def frame(lines: list[dict]) -> list[dict]:
    """Every holdout-20 offer that designs A and C showed the buyer as a match, once per answer and URL."""
    items, seen = [], set()
    for line in lines:
        design, rid, record = line.get('arm'), line.get('id'), line.get('record') or {}
        if design not in DESIGNS or rid not in REQUEST_IDS:
            continue
        for index, offer in enumerate(record.get('offers') or []):
            if offer.get('tier') not in SHOWN_TIERS or not offer.get('url'):
                continue
            key = (design, rid, offer['url'])
            if key in seen:
                continue
            seen.add(key)
            items.append(dict(design=design, request_id=rid, offer_index=index, tier=offer['tier'],
                              url=offer['url'], offer=offer, record=record))
    items.sort(key=lambda i: (i['design'], i['request_id'], i['offer_index']))
    return items


def draw(items: list[dict], seed: int = SEED, per_design: int = PER_DESIGN) -> list[dict]:
    """Per design: every recommended ('best') offer, then a random fill from the alternatives up to
    ``per_design``; if there are more than ``per_design`` best offers, a random ``per_design`` of them.
    A design with fewer shown offers than ``per_design`` gives all of them. Check ids follow a seeded
    shuffle of the whole sample, so the checklist interleaves designs and requests."""
    rng = random.Random(seed)
    chosen = []
    for design in DESIGNS:
        best = [i for i in items if i['design'] == design and i['tier'] == 'best']
        alts = [i for i in items if i['design'] == design and i['tier'] == 'alternative']
        if len(best) >= per_design:
            picked = rng.sample(best, per_design)
        else:
            picked = best + rng.sample(alts, min(per_design - len(best), len(alts)))
        chosen += picked
    rng.shuffle(chosen)
    return [dict(item, check_id=f'L{n:02d}') for n, item in enumerate(chosen, 1)]


def claim(item: dict) -> dict:
    o, record = item['offer'], item['record']
    return dict(check_id=item['check_id'], design=item['design'], request_id=item['request_id'],
                tier=item['tier'], shop=o.get('shop'), title=o.get('title'), variant=o.get('variant'),
                url=item['url'], price=o.get('price'), currency=o.get('currency'), in_stock=o.get('in_stock'),
                condition=o.get('condition'), identity=o.get('identity'),
                evidence_read_at=evidence_read_at(record, o.get('shop_id'), item['url']),
                run_at=(record.get('catalog') or {}).get('at'))


def manual_done(root: Path = ROOT) -> int:
    log = root / MANUAL_DIR / 'run-log.jsonl'
    if not log.exists():
        return 0
    ids = {json.loads(line).get('request_id') for line in log.read_text(encoding='utf-8').splitlines()
           if line.strip() and json.loads(line).get('event') == 'record'}
    return len(ids & set(REQUEST_IDS))


def write_sample(records: Path, out: Path, *, seed: int = SEED, now=None) -> dict:
    names = ('checklist.csv', 'claims.json', 'sample.json')
    existing = [n for n in names if (out / n).exists()]
    if existing:
        raise FileExistsError(f'already drawn ({", ".join(existing)}); the sample is never redrawn')
    items = frame(read_records(records))
    sample = draw(items, seed)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'checklist.csv').open('w', encoding='utf-8', newline='') as fh:
        writer = csv.writer(fh)
        writer.writerow(CHECK_COLUMNS)
        for item in sorted(sample, key=lambda i: i['check_id']):
            writer.writerow([item['check_id'], item['design'], item['request_id'], item['url']]
                            + [''] * (len(CHECK_COLUMNS) - 4))
    claims = [claim(i) for i in sorted(sample, key=lambda i: i['check_id'])]
    (out / 'claims.json').write_text(json.dumps(claims, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    counts = {d: {t: sum(i['design'] == d and i['tier'] == t for i in items) for t in SHOWN_TIERS} for d in DESIGNS}
    drawn = {d: {t: sum(i['design'] == d and i['tier'] == t for i in sample) for t in SHOWN_TIERS} for d in DESIGNS}
    manifest = dict(issue=384, seed=seed, per_design=PER_DESIGN, records=records.name,
                    records_sha256=sha256(records), frame=counts, drawn=drawn,
                    sample=[dict(check_id=i['check_id'], design=i['design'], request_id=i['request_id'],
                                 offer_index=i['offer_index'], tier=i['tier']) for i in
                            sorted(sample, key=lambda i: i['check_id'])],
                    drawn_at=(now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
                    .replace('+00:00', 'Z'))
    (out / 'sample.json').write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8')
    return manifest


# ---------------------------------------------------------------- outcome rules ------------------

def price_outcome(claimed: str | None, listed: str | None, changed_after_run: bool) -> str:
    """'match', 'drift' or 'wrong price'. A different price is drift only when the page or catalogue history
    shows a change after the scout read its evidence; otherwise it is the scout's error. A claimed amount the
    page never shows (``listed`` None while the page is up) is a wrong price."""
    if claimed is None:
        return 'match' if listed is None else 'wrong price'
    if listed is None:
        return 'wrong price'
    if Decimal(claimed) == Decimal(listed):
        return 'match'
    return 'drift' if changed_after_run else 'wrong price'


def primary_outcome(*, page_gone: bool, wrong_variant: bool, price: str, wrong_stock: bool,
                    wrong_condition: bool) -> str:
    """One category per offer, in this precedence; every flag is still reported. Drift is not an error."""
    if page_gone:
        return 'page gone'
    if wrong_variant:
        return 'wrong variant'
    if price == 'wrong price':
        return 'wrong price'
    if wrong_stock:
        return 'wrong stock'
    if wrong_condition:
        return 'wrong condition'
    return 'correct'


# ---------------------------------------------------------------- statistics ---------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k successes of n (95% with z = 1.96)."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    denom = 1 + z * z / n
    return (max(0.0, (centre - spread) / denom), min(1.0, (centre + spread) / denom))


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value on the discordant pairs: b = design PASS and baseline not,
    c = baseline PASS and design not. Binomial(b + c, 0.5), doubled and capped at 1."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired_bootstrap(design: list[bool], baseline: list[bool], *, seed: int = SEED,
                     reps: int = BOOTSTRAP_REPS) -> tuple[float, float, float]:
    """PASS-rate difference (design minus baseline) over the same requests, with a 95% percentile
    interval from resampling requests with replacement."""
    if len(design) != len(baseline) or not design:
        raise ValueError('paired lists of the same non-zero length are needed')
    n = len(design)
    rng = random.Random(seed)
    diffs = []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(design[i] - baseline[i] for i in idx) / n)
    diffs.sort()
    point = sum(d - b for d, b in zip(design, baseline)) / n
    return point, diffs[int(0.025 * reps)], diffs[int(0.975 * reps) - 1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    d = sub.add_parser('draw', help='draw the sample and write the checklist')
    d.add_argument('--records', required=True)
    d.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    done = manual_done()
    if done < len(REQUEST_IDS):
        print(f'refusing: the #382 manual baseline has {done} of 20 records; finish it first, so the searcher '
              'stays blind to the answers', file=sys.stderr)
        return 2
    records = Path(args.records)
    if not records.exists():
        print(f'refusing: {records} does not exist; the #289 records must be committed first', file=sys.stderr)
        return 2
    manifest = write_sample(records, Path(args.out))
    print(json.dumps(dict(seed=manifest['seed'], records_sha256=manifest['records_sha256'],
                          frame=manifest['frame'], drawn=manifest['drawn'])))
    return 0


if __name__ == '__main__':
    sys.exit(main())
