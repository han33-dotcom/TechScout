# Shop admission contract (#310, #402, #556)

A shop joins the shop directory only by passing the admission contract in
[`app/shops/admission.py`](../app/shops/admission.py), run in code by the Shop discovery and Shop trial
workflows from `main`, never by an agent's judgement. The directory and every candidate's evidence record live
in the catalogue database ([shop directory](shop-directory.md)): the pages read (URL, SHA-256, time), short
quotes from them, the catalogue listing that was counted (with the priced products per category), and the
provenance. No secrets. No pull request adds, admits or takes a shop live.

## The contract (version 2, #402)

A shop passes only if every check passes. An `unclear` check (no evidence found) is not a pass.

| Check | Passes when |
| --- | --- |
| `lebanese` | on the shop's own pages: a Lebanese phone number (`+961`, `00961`, `961` with separators, `wa.me/961…`, `api.whatsapp.com/send?phone=961…`, `tel:961…`, or a local `01`, `03`, `70`, `71`, `76`, `78`, `79`, `81` number written with a separator or after a phone word; in the page's code only with `+961` or `00961`, or in a phone or WhatsApp link), an address naming a Lebanese place (English or Arabic) with "Lebanon" or with a street or building ("Hamra Street, Beirut"), or a `.lb` domain |
| `currency` | the shop's own structured data (Shopify `meta.json`, Store API, schema.org) prices in USD or LBP; lowercase codes and `LL` count |
| `delivery` | one sentence or block on the shop's pages states delivery, shipping or pickup (also "usually ready in", livraison, توصيل, شحن, ديليفري) and names Lebanon or a Lebanese place; or states delivery to all areas ("nationwide", "all areas", جميع المناطق) when `lebanese` passes. "Lebanon" that is only the shop's name or site title ("Mobile X Lebanon") does not count, nor does a question or a part that refuses delivery ("we do not ship to Lebanon"); "we do not deliver outside Lebanon" does count |
| `platform` | Shopify, WooCommerce Store API, or a sitemap shop whose sampled product pages publish schema.org prices |
| `robots` | robots.txt allows the catalogue listing (and SafeWeb read every evidence page under robots.txt) |
| `products` | a category counts only with at least **5 priced** products in it, and the shop has at least **15 priced** products across the categories that count (below) |
| `own_stock` | no marketplace or classifieds markers ("become a seller", "join as a vendor", "be a partner", "Sold by:", "post an ad", multi-vendor plugins, seller or vendor store sitemaps); "Trade-in: sell with us" is not a marker |
| `not_duplicate` | host, shop id and name are new, and so are its domain (`shop.com` against `shop.com.lb` or `lb.shop.com`), a close spelling of its name, and its phone numbers (matched against the evidence records of the shops already listed) |
| `not_blocked` | the host, or a domain it is a subdomain of, is not on the blocked list (`catalog.blocked_hosts`) |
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
- Its **title** is judged with the catalogue's own word lists (`app/catalogue/refresh.py`), including its
  spec-line exceptions ("16GB RAM 512GB SSD" on a laptop, "with charging case" on earbuds). Phones named only by
  brand and model count ("Xiaomi 14 Ultra", "Huawei Mate 60", "OnePlus 12"), and so do Arabic device words.
- When the title names no device, the **shop's own category name** decides if it names one of ours exactly
  ("Laptops", "Gaming Monitors", "Smartphones", "Headphones"); "Phone Accessories" or "Laptop Bags" do not.
- Accessories are left out, including those the word lists missed: power banks, monitor arms and light bars,
  ring lights, phone grips, MagSafe wallets, "Apple Pencil for iPad", ear tips, and anything "for <device>".
- Words that also name other things need support ([#509](https://github.com/han33-dotcom/TechScout/issues/509)). A dosage or supplement word ("500 mcg", "1000mg",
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
falling back to the slower full listing ([#466](https://github.com/han33-dotcom/TechScout/issues/466): an accessories shop builds each page of 100 products
in about 17 s). Once one listing page has been read, `platform` and `robots` are settled: a later timeout or
"slow down" leaves only `products` unclear, and only while the rule is not yet met (the same holds for Shopify
pages). Sitemap shops are judged from their product URLs, then up to 40 product pages are read in turn across the categories that could count until the rule holds. **`decide` recounts the
rule from the recorded items**, never from a stored number, so a record edited to claim more products fails. Records collected under contract 1 list no items, so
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
python -m app.shops.admission collect <shop_id> <origin> --name NAME --provenance TEXT --provenance-key KEY
python -m app.shops.admission decide <shop_id> ...
python -m app.shops.admission first-read <shop_id> --report <refresh output .jsonl>
python -m app.shops.admission review-issue <shop_id> ... [--open]      # dry run unless --open
python -m app.shops.admission recheck [<shop_id> ...] [--out var/shop-recheck]
python -m app.shops.admission trials
```

`collect` and `decide` read the directory and evidence from this process's source
(`TECHSCOUT_SHOPS_SOURCE`, [shop directory](shop-directory.md)). `collect`, `recheck`, catalogue reads and every
directory change are refused while an evaluation lock is active (`python -m app.catalogue.store eval-lock
status` exits 3); the database refuses directory changes itself during a lock.

## Adding a shop

1. **Found and checked.** The weekly [shop discovery agent](shop-discovery.md) ([#434](https://github.com/han33-dotcom/TechScout/issues/434)) finds candidates (team
   suggestions included), runs `collect` and `decide`, and records every checked candidate's evidence. A shop
   that passes goes on trial at once.
2. **A clear failure** is recorded as `rejected` with its reason and evidence, with no issue ([#575](https://github.com/han33-dotcom/TechScout/issues/575)). It is not
   looked at again; a member who disagrees opens a `shop-review` issue and uses `approve`. A failure that an
   unreadable page could also cause (a 403, a bot challenge, a time-out, a server error) is unclear, not clear.
   **An exception.** An unclear check makes the shop a `candidate` with its `shop-review` issue,
   posted in the team channel. Any member decides with the **Shop decision** workflow and the issue number:
   `approve` with the waived checks (the contract is re-run in code; every check still failing or unclear must
   be named, and only `lebanese`, `currency`, `delivery`, `products` and `own_stock` can be waived), `reject`
   or `block`. The decider is the GitHub login that runs the workflow and must be a team login
   (`han33-dotcom`, `Ahmad860187`, `MohamadNasrallah`).
3. **Same-day trial.** The reading queue ([server reads](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/server-reads.md#the-reading-queue-575), [#575](https://github.com/han33-dotcom/TechScout/issues/575)) makes the
   shop's first full read and records it with the product rule on the priced rows. A complete read already
   published since the evidence was collected counts; an older or unfinished one is made again, with the reason. A clean
   first read takes the shop live directly. There is no by-eye product check and no live spot-check (decided
   1 Dec 2026, [#310](https://github.com/han33-dotcom/TechScout/issues/310), [#556](https://github.com/han33-dotcom/TechScout/issues/556)): the scout never shows a buyer a catalogue price, and every price, stock and
   condition claim is re-read from the live page during the buyer's search, so a catalogue misread is
   corrected or dropped at answer time. A first read below the rule, or three that could not finish, opens a
   `shop-review` issue; the team approves (waiving `products` takes it live), rejects (disables it) or retries
   the trial with the Shop decision workflow. Any member may disable a live shop the same way.

A shop still on trial 14 days after its evidence was collected, without a passing first read, is listed by
`trials` (exit 1). Finish its trial or reject it.

Trial shops are read by the catalogue but skipped by buyer search ([#305](https://github.com/han33-dotcom/TechScout/issues/305)) and not counted as live by the
evaluation lock ([`eval/lock_289.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/lock_289.py), at the `v1.0-course` tag). New shops get the standard per-shop request limits in the shared
ledger (`SHOP_LIMITS`), which apply to every catalogue shop.

## Re-checking listed shops

`recheck` collects fresh evidence for enabled directory shops with no record under the current contract (the
shops added before the contract, and those collected under contract 1), writes the records to
`var/shop-recheck/` and prints whether each passes now. It changes neither the directory nor the recorded
evidence; a shop that no longer passes goes to a `shop-review` issue. It reads each shop's pages live, so run it
once outside an evaluation lock, and again periodically.
