"""Compare live-first and catalogue-first scout runs request by request (the final check on #305).

    python eval/compare_305.py var/scout-eval/305/live var/scout-eval/305/catalogue [--out compare.json]

Each folder holds the reports ``eval/run_scout.py`` writes (``<id>.json``, or ``<arm>/<id>.json``). For every
request it compares, between the two runs:

* shops: shops with a search lead, and shops with an offer shown to the buyer (best or alternative);
* products: the product URLs of the offers shown, and of the search leads;
* what the catalogue-first run had no fresh catalogue for (``searched_live``) and its catalogue run id.

"Lost" is what live-first found and catalogue-first did not. Model runs vary, so a loss in shown offers is
read together with the search leads: a product that catalogue-first never found as a lead is a search loss;
one it found but did not show is a judgement difference. Prints one JSON line per request and a total.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys


def reports(folder: Path) -> dict[str, dict]:
    out = {}
    for path in sorted(Path(folder).rglob('*.json')):
        if path.name == 'summary.json':
            continue
        try:
            rec = json.loads(path.read_text(encoding='utf-8'))
        except ValueError:
            continue
        if isinstance(rec, dict) and isinstance(rec.get('request'), dict) and rec['request'].get('id'):
            key = rec['request']['id'] + (f"/{rec['arm']}" if rec.get('arm') else '')
            out[key] = rec
    return out


def url_key(url: str) -> str:
    """One key per product page: without query, fragment, trailing slash, scheme or ``www.`` (a shop's live
    search can answer with ``www.`` while its catalogue rows have none)."""
    key = (url or '').split('?')[0].split('#')[0].rstrip('/').lower()
    return re.sub(r'^https?://(www\.)?', '', key)


def found(rec: dict) -> dict:
    shown = [o for o in rec.get('offers') or [] if o.get('tier') in ('best', 'alternative')]
    leads = [h for s in rec.get('searches') or [] for h in s.get('top') or []]
    live = sorted({k for s in rec.get('searches') or [] for k in (s.get('searched_live') or {})})
    catalog = rec.get('catalog') or {}
    return dict(status=rec.get('status'),
                offer_shops={o.get('shop_id') for o in shown if o.get('shop_id')},
                offer_products={url_key(o.get('url')) for o in shown if o.get('url')},
                lead_shops={h.get('shop') for h in leads if h.get('shop')},
                lead_products={url_key(h.get('url')) for h in leads if h.get('url')},
                searched_live=live, catalog_run=catalog.get('run_id'),
                shop_requests=rec.get('retailer_requests'), seconds=rec.get('seconds'))


def compare(live: dict, cat: dict) -> dict:
    a, b = found(live), found(cat)
    row = dict(status=[a['status'], b['status']], seconds=[a['seconds'], b['seconds']],
               shop_requests=[a['shop_requests'], b['shop_requests']], catalog_run=b['catalog_run'],
               searched_live=b['searched_live'])
    for key in ('offer_shops', 'offer_products', 'lead_shops', 'lead_products'):
        row[key] = [len(a[key]), len(b[key])]
        row['lost_' + key] = sorted(a[key] - b[key])
        row['gained_' + key] = len(b[key] - a[key])
    # A shown product catalogue-first lost that it never even found as a lead is a search loss.
    row['search_lost_products'] = sorted((a['offer_products'] - b['offer_products']) - b['lead_products'])
    return row


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('live_first')
    p.add_argument('catalogue_first')
    p.add_argument('--out')
    args = p.parse_args(argv)
    live, cat = reports(Path(args.live_first)), reports(Path(args.catalogue_first))
    rows = []
    for key in sorted(set(live) | set(cat)):
        if key not in live or key not in cat:
            rows.append(dict(id=key, missing='live-first' if key not in live else 'catalogue-first'))
        else:
            rows.append(dict(id=key, **compare(live[key], cat[key])))
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    both = [r for r in rows if 'missing' not in r]
    total = dict(requests=len(both), missing=len(rows) - len(both),
                 **{f'lost_{k}': sum(len(r[f'lost_{k}']) for r in both)
                    for k in ('offer_shops', 'offer_products', 'lead_shops', 'lead_products')},
                 search_lost_products=sum(len(r['search_lost_products']) for r in both),
                 shop_requests=[sum(r['shop_requests'][0] or 0 for r in both),
                                sum(r['shop_requests'][1] or 0 for r in both)])
    print(json.dumps(dict(total=total), ensure_ascii=False), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(dict(rows=rows, total=total), ensure_ascii=False, indent=1),
                                  encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
