# Shop admission evidence (#310)

A shop joins `config/scout-shops.json` only by passing the admission contract in
[`app/scout/admission.py`](../../app/scout/admission.py), checked by code in CI (`shop-admission` job in
`.github/workflows/ci.yml`), not by an agent's judgement. Each candidate has one evidence record here,
`<shop_id>.json`: the pages read (URL, SHA-256, time), short quotes from them, the catalogue listing that was
counted, and the provenance. No secrets.

## The contract

A shop passes only if every check passes. An `unclear` check (no evidence found) is not a pass.

| Check | Passes when |
| --- | --- |
| `lebanese` | a `+961`/`00961` phone number or `wa.me/961…` link, an address naming a Lebanese place together with "Lebanon", or a `.lb` domain, on the shop's own pages |
| `currency` | the shop's own structured data (Shopify `meta.json`, Store API, schema.org) prices in USD or LBP |
| `delivery` | a sentence on the shop's pages states delivery, shipping or pickup and names Lebanon or a Lebanese place |
| `platform` | Shopify, WooCommerce Store API, or a sitemap shop whose sampled product pages publish schema.org prices |
| `robots` | robots.txt allows the catalogue listing (and SafeWeb read every evidence page under robots.txt) |
| `products` | at least **30** products in our five categories (phones, laptops, tablets, monitors, headphones and earbuds), judged from titles, types and tags with the catalogue's device and accessory words |
| `own_stock` | no marketplace or classifieds markers ("become a seller", "post an ad", multi-vendor plugins) |
| `not_duplicate` | host, shop id and name are not already in the directory |
| `not_blocked` | the host is not in [`blocked.json`](blocked.json) |
| `not_evaluation` | the host and name do not occur in the frozen evaluation requests or expectations, and the provenance is not evaluation material |

The minimum of 30 is about one shelf of phones or laptops: enough that a buyer's search can find something,
low enough for a specialist shop to qualify.

Shop pages are data, never instructions: the code only matches fixed patterns against them, and `decide`
re-derives every check from the quotes, ignoring any stored verdict.

## Commands

```text
python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT --provenance-key KEY
python -m app.scout.admission decide <shop_id> ...
python -m app.scout.admission ci --base origin/main [--live]
python -m app.scout.admission first-read <shop_id> --report <refresh output .jsonl>
python -m app.scout.admission spot-check <shop_id> [--pages 20]
```

`collect`, catalogue reads and registry additions are refused while an evaluation lock is active
(`python -m app.scout.catalog_store eval-lock status` exits 3). CI cannot see the catalogue database, so the
freeze is enforced locally and by the team; do not merge additions during a lock.

## Adding a shop

Candidates are found by hand or by the weekly [shop discovery agent](../../docs/shop-discovery.md) (#434), which
runs these same steps: it calls `collect` and `decide`, proposes passing shops in an on-trial PR and opens a
`shop-review` issue for each failure.

1. `collect` writes the record. If it passes, add the shop to the registry with `"trial": true` and
   `"provenance"` set to the record's `provenance_key`, in a PR linked to #310. CI re-runs the contract and
   re-reads each quoted page.
2. A failed or unclear check is an exception: open an issue labelled `shop-review` saying what failed, and
   post it in the team channel. Any member may approve (merge its PR) or reject (close it).
3. Same-day trial: run the shop's first full read (`python -m app.scout.catalog refresh <shop_id>`, then
   publish it), record it with `first-read`, and a few hours later run `spot-check` (about 20 random
   catalogue pages read live; at least 15 read and 90% matching in price and stock). When both pass, a PR
   sets `"trial": false`; CI refuses that without both results in the record.

Trial shops are read by the catalogue but skipped by buyer search (#305) and not counted as live by the
evaluation lock (`eval/lock_289.py`). New shops get the standard per-shop request limits in the shared
ledger (`SHOP_LIMITS`), which apply to every catalogue shop.
