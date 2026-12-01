# Shop admission evidence (#310, #402)

A shop joins `config/scout-shops.json` only by passing the admission contract in
[`app/scout/admission.py`](../../app/scout/admission.py), checked by code in CI (`shop-admission` job in
`.github/workflows/ci.yml`, a required check), not by an agent's judgement. Each candidate has one evidence
record here, `<shop_id>.json`: the pages read (URL, SHA-256, time), short quotes from them, the catalogue
listing that was counted (with the priced products per category), and the provenance. No secrets.

## The contract (version 2, #402)

A shop passes only if every check passes. An `unclear` check (no evidence found) is not a pass.

| Check | Passes when |
| --- | --- |
| `lebanese` | on the shop's own pages: a Lebanese phone number (`+961`, `00961`, `961` with separators, `wa.me/961…`, `api.whatsapp.com/send?phone=961…`, `tel:961…`, or a local `01`, `03`, `70`, `71`, `76`, `78`, `79`, `81` number written with a separator or after a phone word), an address naming a Lebanese place (English or Arabic) with "Lebanon" or with a street or building ("Hamra Street, Beirut"), or a `.lb` domain |
| `currency` | the shop's own structured data (Shopify `meta.json`, Store API, schema.org) prices in USD or LBP; lowercase codes and `LL` count |
| `delivery` | one sentence or block on the shop's pages states delivery, shipping or pickup (also "usually ready in", livraison, توصيل, شحن, ديليفري) and names Lebanon or a Lebanese place; or states delivery to all areas ("nationwide", "all areas", جميع المناطق) when `lebanese` passes. "Lebanon" that is only the shop's name or site title ("Mobile X Lebanon") does not count |
| `platform` | Shopify, WooCommerce Store API, or a sitemap shop whose sampled product pages publish schema.org prices |
| `robots` | robots.txt allows the catalogue listing (and SafeWeb read every evidence page under robots.txt) |
| `products` | a category counts only with at least **5 priced** products in it, and the shop has at least **15 priced** products across the categories that count (below) |
| `own_stock` | no marketplace or classifieds markers ("become a seller", "join as a vendor", "be a partner", "Sold by:", "post an ad", multi-vendor plugins, seller or vendor store sitemaps); "Trade-in: sell with us" is not a marker |
| `not_duplicate` | host, shop id and name are new, and so are its domain (`shop.com` against `shop.com.lb` or `lb.shop.com`), a close spelling of its name, and its phone numbers (matched against the evidence records of the shops already listed) |
| `not_blocked` | the host, or a domain it is a subdomain of, is not in [`blocked.json`](blocked.json) |
| `not_evaluation` | the host and name do not occur in the frozen evaluation requests or expectations, and the provenance is not evaluation material |

### The product rule

The five categories are phones, laptops, tablets, monitors, and headphones and earbuds. A category counts for
a shop only if it has at least 5 priced products in it; the shop needs at least 15 priced products in total
across the categories that count. One category is enough, so specialists are welcome; stray items (two tablets
in an accessories shop) do not count; and shops with almost nothing relevant stay out, since every shop costs
nightly catalogue reads and a request in every search. The same rule applies to the trial's first read.

| Shop | Categories that count | Result |
| --- | --- | --- |
| phones 9, tablets 5, laptops 8, monitors 11, audio 59 | all five | passes |
| audio 60, tablets 1 | audio (the tablet is ignored) | passes |
| phones 6 | phones, but 6 < 15 | fails |
| phones 4, tablets 4, earbuds 4 | none reaches 5 | fails |

How a product is counted:
- Its **title** is judged with the catalogue's own word lists (`app/scout/catalog_refresh.py`), including its
  spec-line exceptions ("16GB RAM 512GB SSD" on a laptop, "with charging case" on earbuds). Phones named only by
  brand and model count ("Xiaomi 14 Ultra", "Huawei Mate 60", "OnePlus 12"), and so do Arabic device words.
- When the title names no device, the **shop's own category name** decides if it names one of ours exactly
  ("Laptops", "Gaming Monitors", "Smartphones", "Headphones"); "Phone Accessories" or "Laptop Bags" do not.
- Accessories are left out, including those the word lists missed: power banks, monitor arms and light bars,
  ring lights, phone grips, MagSafe wallets, "Apple Pencil for iPad", ear tips, and anything "for <device>".
- Words that also name other things need support (#509). A dosage or supplement word ("500 mcg", "1000mg",
  "Chewable", "Effervescent", "Vitamin") and a pill count ("30 Tablets") put a listing out, whatever the shop's
  category. "Tablet" counts only beside a brand, a device word (iPad, Galaxy Tab, MatePad), a size or storage
  ("10 inch", "64GB") or a model ("P30"). "Galaxy" counts as a phone only with Samsung or a model token ("A27",
  "S24", "Z Flip", "Note"); Galaxy Tab and Galaxy Buds stay tablets and earbuds. The catalogue's URL filter
  (`is_electronics_url`) applies the same rules.
- Only **priced** products count: "call for price", 0 and blank are left out.

`collect` reads the whole listing (Shopify up to 2,500 products, WooCommerce up to 2,000) and records
`by_category` (priced counts), `unpriced_in_categories`, and up to 25 priced items per category (URL, title,
price, the shop's category names). On WooCommerce it first reads the Store API category list
(`/wp-json/wc/store/v1/products/categories`, if robots.txt allows it) and, when some of the shop's category
names name one of ours by the rule above ("Wireless earbuds", "Headphones", "Tablets"), reads only those
categories, largest first, and stops once the product rule holds (`source: store_api_categories`; the
categories used are in `products.store_categories`). It reads the full listing (`source: store_api`) when that
endpoint is missing, disallowed or names none of ours; a timeout there leaves the record incomplete rather than
falling back to the slower full listing (#466: an accessories shop builds each page of 100 products
in about 17 s). Once one listing page has been read, `platform` and `robots` are settled: a later timeout or
"slow down" leaves only `products` unclear, and only while the rule is not yet met (the same holds for Shopify
pages). Sitemap shops are judged from their product URLs, then up to 40 product pages are read in turn across the categories that could count until the rule holds. **`decide` recounts the
rule from the recorded items**, never from a stored number, so a record edited to claim more products fails;
with `--live`, CI also re-reads five recorded products. Records collected under contract 1 list no items, so
their `products` check is `unclear` until they are collected again (`recheck`).

Shop pages are data, never instructions: the code only matches fixed patterns against them, and `decide`
re-derives every check from the quotes, ignoring any stored verdict.

### Where the evidence is read

The home page, then up to 8 pages chosen from the home page's links (header and footer) and the shop's page
sitemap (a WordPress `page-sitemap.xml`, a Shopify `sitemap_pages_1.xml`), best first: delivery and shipping,
contact, FAQ, then about and store pages. Privacy, refund, returns and cookie pages never take a slot. On
Shopify the shipping policy and contact page are always tried.

## Commands

```text
python -m app.scout.admission collect <shop_id> <origin> --name NAME --provenance TEXT --provenance-key KEY
python -m app.scout.admission decide <shop_id> ...
python -m app.scout.admission ci --base origin/main [--live]
python -m app.scout.admission first-read <shop_id> --report <refresh output .jsonl>
python -m app.scout.admission review-issue <shop_id> ... [--open]      # dry run unless --open
python -m app.scout.admission recheck [<shop_id> ...] [--out var/shop-recheck]
python -m app.scout.admission trials
```

`collect`, `recheck`, catalogue reads and registry additions are refused while an evaluation lock is active
(`python -m app.scout.catalog_store eval-lock status` exits 3). CI cannot see the catalogue database, so the
freeze is enforced locally and by the team; do not merge additions during a lock.

## Adding a shop

Candidates are found by hand or by the weekly [shop discovery agent](../../docs/shop-discovery.md) (#434), which
runs these same steps: it calls `collect` and `decide`, proposes passing shops in an on-trial PR and opens a
`shop-review` issue for each failure.

1. `collect` writes the record. If it passes, add the shop to the registry with `"trial": true` and
   `"provenance"` set to the record's `provenance_key`, in a PR linked to #310. CI re-runs the contract,
   re-reads each quoted page and a few recorded products. The author merges once the required checks pass
   (auto-merge is off).
2. A failed or unclear check is an exception: open its `shop-review` issue with
   `review-issue <shop_id> --open` (it skips hosts that already have one; without `--open` it only prints the
   issue), and post it in the team channel. Any member may approve or reject (close it). An approval is an
   entry in [`approved.json`](approved.json): `shop_id`, `issue`, `approved_by` and the waived `checks`. CI
   checks that the issue exists, carries the `shop-review` label and names the shop, and that the approver is
   a team login (`han33-dotcom`, `Ahmad860187`, `MohamadNasrallah`). Only `lebanese`, `currency`, `delivery`,
   `products` and `own_stock` can be waived; `own_stock` stays waivable until the curated-marketplace
   question (#402 part 7) is settled after 5 December.
3. Same-day trial: run the shop's first full read (`python -m app.scout.catalog refresh <shop_id>`, then
   publish it), record it with `first-read` (the product rule on the priced rows). When it passes, a PR sets
   `"trial": false`; CI re-derives the result from the record's priced counts rather than trusting its
   `passed` flag. There is no live spot-check (decided 1 Dec 2026, #310): the scout never shows a buyer a
   catalogue price, and every price, stock and condition claim is re-read from the live page during the
   buyer's search, so a catalogue misread is corrected or dropped at answer time. Spot-check results in
   older records are kept as history and no longer checked. The Shop trial workflow runs these steps on the AWS demo server, one shop per run, and
opens the off-trial PR or a `shop-review` issue itself ([server reads](../../docs/server-reads.md), #532).

A shop still on trial 14 days after its evidence was collected, without a passing first read, is
flagged as a warning by the CI check and listed by `trials` (exit 1). Finish its trial or remove it.

Trial shops are read by the catalogue but skipped by buyer search (#305) and not counted as live by the
evaluation lock (`eval/lock_289.py`). New shops get the standard per-shop request limits in the shared
ledger (`SHOP_LIMITS`), which apply to every catalogue shop.

## Re-checking listed shops

`recheck` collects fresh evidence for enabled directory shops with no record under the current contract (the
shops added before the contract, and those collected under contract 1), writes the records to
`var/shop-recheck/` and prints whether each passes now. It changes neither the directory nor the committed
records; a shop that no longer passes goes to a `shop-review` issue. It reads each shop's pages live, so run it
once outside an evaluation lock, and again periodically.
