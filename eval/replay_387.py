"""Replay a recorded checker decision offline against any commit of the scout (issue #387).

Two steps:

    # 1. Build a fixture from a committed run record: the request, the product pages the run read
    #    (as recorded: title, variants, prices, stock, condition, description) and the model's claims.
    python eval/replay_387.py fixture acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09 \
        -o tests/fixtures/replay_387/sol62-B-E09.json

    # 2. Replay it: a synthetic shop serves each recorded product as a schema.org JSON-LD page, the
    #    scout's own HTML reader (`product_from_html`, through `SafeWeb` with robots rules) reads it into
    #    evidence, and the recorded claims go through the scout's code checker (`check_offers`).
    python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <checkout of a commit>

``--code`` is the directory whose ``app/scout`` is imported, so the same fixture can be replayed against
an old commit in a temporary ``git worktree``. Everything is offline: the synthetic shop is an
``httpx2.MockTransport`` on ``*.replay.test`` hosts, no retailer is contacted, no model is called (the
model's decisions are taken from the record), and no key is needed.

The replay reproduces the checker step, not the whole run: search, lead choice and the model's own
judgement are fixed by the record. That is the step where #283 changed behaviour.
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_IP = '93.184.216.34'   # any public address: SafeWeb refuses private ones; nothing is resolved for real
FIXTURE_VERSION = 1


# ---- 1. fixture from a run record ------------------------------------------------------------
def _load_row(path: Path, arm: str, request_id: str) -> dict:
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8') as fh:
        for line in fh:
            row = json.loads(line)
            if row.get('arm') == arm and row.get('id') == request_id:
                return row
    raise LookupError(f'no record for design {arm} and request {request_id} in {path}')


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _request_kind(rec: dict) -> str:
    for stage in rec.get('turns') or []:
        if stage.get('stage') == 'plan' and stage.get('kind'):
            return stage['kind']
    raise ValueError('the record has no plan stage with a request kind; pass --kind')


def build_fixture(runs: Path, arm: str, request_id: str, kind: str | None = None) -> dict:
    row = _load_row(runs, arm, request_id)
    rec = row['record']
    products = [
        dict(obs=o['obs'], shop_id=o['shop_id'], shop=o['product']['shop'], url=o['url'],
             observed_at=o['observed_at'], sha256=o['sha256'], title=o['product']['title'],
             vendor=o['product'].get('vendor'), condition=o['product'].get('condition'),
             source=o['product'].get('source'), description=o['product'].get('description') or '',
             variants=[{k: v.get(k) for k in ('variant_id', 'title', 'price', 'currency', 'available', 'stock_text',
                                               'sku', 'condition')} for v in o['product']['variants']])
        for o in rec['observations'] if o.get('kind') == 'product' and o.get('product')]
    return dict(
        fixture_version=FIXTURE_VERSION,
        source=dict(file=_relative(runs), model=row.get('model'), arm=arm, id=request_id, run_id=rec.get('run_id'),
                    prompt_version=rec.get('prompt_version')),
        request=rec['request'],
        request_kind=kind or _request_kind(rec),
        proposed=rec.get('proposed') or [],
        products=products,
        recorded=dict(status=rec.get('status'), message=rec.get('message'),
                      offers=[{k: o.get(k) for k in ('tier', 'shop', 'price', 'currency', 'identity', 'condition',
                                                     'complete', 'gaps')} for o in rec.get('offers') or []]),
    )


# ---- 2. replay -------------------------------------------------------------------------------
def _jsonld_page(product: dict) -> str:
    """One product page as the shop could have published it, from the recorded product data."""
    offers = []
    for v in product['variants']:
        offer = {'@type': 'Offer', 'price': v['price'], 'priceCurrency': v['currency']}
        if v.get('available') is True:
            offer['availability'] = 'https://schema.org/InStock'
        elif v.get('available') is False:
            offer['availability'] = 'https://schema.org/OutOfStock'
        if v.get('condition'):
            offer['itemCondition'] = f'https://schema.org/{v["condition"]}'
        if v.get('variant_id') and not str(v['variant_id']).startswith('offer-'):
            offer['sku'] = v['variant_id']
        offers.append(offer)
    item = {'@context': 'https://schema.org', '@type': 'Product', 'name': product['variants'][0]['title'],
            'description': product['description'], 'offers': offers if len(offers) > 1 else offers[0]}
    if product.get('vendor'):
        item['brand'] = {'@type': 'Brand', 'name': product['vendor']}
    if product.get('condition') and len(product['variants']) == 1 and not product['variants'][0].get('condition'):
        item['itemCondition'] = f'https://schema.org/{product["condition"]}'
    title = product['title'].replace('&', '&amp;').replace('<', '&lt;')
    return (f'<!doctype html><html><head><title>{title}</title>'
            f'<script type="application/ld+json">{json.dumps(item, ensure_ascii=False)}</script>'
            f'</head><body><h1>{title}</h1></body></html>')


def _synthetic_url(product: dict) -> str:
    parts = urlsplit(product['url'])
    return f'https://{product["shop_id"].replace("_", "-")}.replay.test{parts.path or "/"}' + (
        f'?{parts.query}' if parts.query else '')


def _commit(code: Path) -> str:
    try:
        return subprocess.run(['git', '-C', str(code), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def replay(fixture: dict, code: Path) -> dict:
    """Run the fixture through the scout checker imported from ``code``. Returns a JSON-ready result."""
    sys.path.insert(0, str(code))
    import httpx2
    from app.scout.evidence import Evidence, product_text
    from app.scout.shops import Shop
    from app.scout.storefronts import product_from_html
    from app.scout.verify import Final, check_offers
    from app.scout.web import SafeWeb
    import app.scout.verify as verify_module

    loaded_from = Path(verify_module.__file__).resolve()
    if code.resolve() not in loaded_from.parents:
        raise RuntimeError(f'app.scout was imported from {loaded_from}, not from {code}')

    pages = {}
    shops = {}
    for product in fixture['products']:
        url = _synthetic_url(product)
        pages[url] = _jsonld_page(product)
        host = urlsplit(url).netloc
        shops.setdefault(product['shop_id'], Shop(product['shop_id'], product['shop'], f'https://{host}',
                                                  platform='html', country='LB', currency='USD',
                                                  provenance='replay #387 (synthetic)'))

    def handler(request):
        if request.url.path == '/robots.txt':
            return httpx2.Response(200, text='User-agent: *\nAllow: /\n', headers={'content-type': 'text/plain'})
        key = f'https://{request.url.host}{request.url.path}' + (f'?{request.url.query.decode()}'
                                                                   if request.url.query else '')
        if key in pages:
            return httpx2.Response(200, text=pages[key], headers={'content-type': 'text/html; charset=utf-8'})
        return httpx2.Response(404, text='not found')

    observed_at = datetime.fromisoformat(fixture['products'][0]['observed_at']) if fixture['products'] else None
    web = SafeWeb(transport=httpx2.MockTransport(handler), resolver=lambda host, port: [PUBLIC_IP],
                  sleep=lambda s: None, min_interval_s=0, wall_clock=lambda: observed_at)
    evidence = Evidence()
    ids, read = {}, []
    for product in fixture['products']:
        url = _synthetic_url(product)
        page = web.get(url, accept='html')
        parsed, _ = product_from_html(page, shops[product['shop_id']])
        if parsed is None:
            raise RuntimeError(f'the scout reader found no product on the synthetic page for {product["obs"]}')
        obs = evidence.add('P', kind='product', url=parsed.url, shop_id=parsed.shop_id, observed_at=page.observed_at,
                           sha256=page.sha256, text=product_text(parsed), product=parsed)
        ids[product['obs']] = (obs.obs_id, {v['variant_id']: pv.variant_id
                                            for v, pv in zip(product['variants'], parsed.variants)})
        read.append(dict(recorded_obs=product['obs'], replay_obs=obs.obs_id, url=url,
                         price=[str(v.price) for v in parsed.variants], recorded_price=[v['price'] for v in product['variants']]))

    def obs_of(recorded):
        return ids.get(recorded, (None, {}))[0] if recorded else None

    claims, skipped = [], []
    for p in fixture['proposed']:
        identity = p.get('identity') or p.get('match')
        if identity == 'different':
            # As the pipeline's own _check does: a "different product" verdict is not sent to the checker.
            skipped.append(f'{p["obs"]}: judged a different product')
            continue
        obs_id, variant_map = ids.get(p['obs'], (p['obs'], {}))
        variant_id = p.get('variant_id') or ''
        claims.append(dict(
            obs=obs_id, variant_id=variant_map.get(variant_id, variant_id),
            identity=identity, identity_reason=p.get('identity_reason') or p.get('reason') or '',
            condition=p.get('condition') or 'unknown', condition_quote=p.get('condition_quote'),
            condition_obs=obs_of(p.get('condition_obs')),
            requirements=[dict(requirement=r['requirement'], status=r['status'], evidence_obs=obs_of(r.get('evidence_obs')),
                               quote=r.get('quote')) for r in p.get('requirements') or []],
            delivery_obs=None, delivery_quote=None, delivery_fee_usd=None, free_delivery_over_usd=None,
            vat_quote=None, price_quote=p.get('price_quote')))
    final = Final.model_validate(dict(status='offers', request_kind=fixture['request_kind'], message='replay',
                                      offers=claims, question=None, budget_max_usd=None))
    request = {k: v for k, v in fixture['request'].items() if k in ('text', 'category', 'mode', 'destination')}
    checked = check_offers(final, evidence, shops, request)
    offers = [dict(tier=o.tier, shop=o.shop, price=None if o.price is None else str(o.price), currency=o.currency,
                   identity=o.identity, condition=o.condition, complete=o.complete, gaps=list(o.gaps))
              for o in checked]
    return dict(
        replay_of=fixture['source'],
        checker_commit=_commit(code),
        checker_module=str(loaded_from.relative_to(code.resolve())).replace('\\', '/'),
        request=fixture['request'], request_kind=fixture['request_kind'],
        pages_read=read,
        claims_not_checked=skipped,
        offers=offers,
        verified=[f'{o["shop"]} {o["currency"]} {o["price"]}' for o in offers if o['tier'] == 'best' and o['complete']],
        recorded_verified=[f'{o["shop"]} {o["currency"]} {o["price"]}' for o in fixture['recorded']['offers']
                           if o['tier'] == 'best' and o['complete']],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    fx = sub.add_parser('fixture', help='build a replay fixture from a run record')
    fx.add_argument('runs', type=Path)
    fx.add_argument('arm')
    fx.add_argument('id')
    fx.add_argument('--kind', choices=('exact', 'needs', 'link'), help='request kind, if the record has no plan stage')
    fx.add_argument('-o', '--out', type=Path, required=True)
    rn = sub.add_parser('run', help='replay a fixture through the checker of a checkout')
    rn.add_argument('fixture', type=Path)
    rn.add_argument('--code', type=Path, default=ROOT, help='checkout whose app/scout is used (default: this one)')
    rn.add_argument('-o', '--out', type=Path, help='write the result JSON here as well as to stdout')
    args = parser.parse_args(argv)

    if args.command == 'fixture':
        data = build_fixture(args.runs, args.arm, args.id, args.kind)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'wrote {args.out} ({len(data["products"])} product pages, {len(data["proposed"])} claims)')
        return 0
    fixture = json.loads(args.fixture.read_text(encoding='utf-8'))
    result = replay(fixture, args.code)
    text = json.dumps(result, ensure_ascii=False, indent=1) + '\n'
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding='utf-8')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
