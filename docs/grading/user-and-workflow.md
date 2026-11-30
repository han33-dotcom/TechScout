# User and workflow: who faces the problem and how often it matters

Criterion 1 of the EECE 503P rubric, issue [#380](https://github.com/han33-dotcom/TechScout/issues/380)
(epic [#378](https://github.com/han33-dotcom/TechScout/issues/378)).

| Rubric level | Where it is met |
| --- | --- |
| 1: names a user and a specific task | [The user and the task](#the-user-and-the-task) |
| 3: traces one real or documented case through the current workflow and identifies the delay, cost or risk | [Today's workflow](#todays-workflow-and-where-it-goes-wrong), [One real case](#one-real-case-todays-workflow) (**to be filled in by hand, see the template**) |
| 5: uses representative records, observations or published evidence to establish who faces the problem and how often it matters | [How often it matters: our catalogue](#how-often-it-matters-our-catalogue), [Published evidence](#published-evidence) |

## The user and the task

**User.** A buyer in Lebanon who wants to buy a phone, laptop, tablet, monitor, or headphones or
earbuds from a Lebanese seller, and pays in US dollars.

**Task.** Find the **exact variant** they want (model, storage and RAM, size, chip, cellular or Wi-Fi,
SIM and region version), **new** unless they accept used, at the **lowest listed price** from a seller
that serves Lebanon. The buyer then buys on that seller's own site. Prices are compared as listed,
before VAT and delivery ([buyer product contract v2](../buyer-product-contract.md)).

The buyer can name a model ("iPhone 16 128GB black"), paste a product link, or describe a need ("a
laptop for programming, 16 GB RAM, under $800"). Development request
[D08](../../acceptance/scout/requests/development.json) is a typical case of the first kind:
*"Cheapest new iPhone 16 128GB black"*.

## Today's workflow and where it goes wrong

Lebanon has no price-comparison service that covers its electronics shops and is kept up to date.
A buyer today:

1. searches Google, or opens the sites of the few shops they already know;
2. opens each shop's product page and reads the price, the storage and whether it is in stock. Many
   shops list one price for a product with several storage options, so the buyer has to pick the variant
   before seeing its price;
3. checks Instagram pages or sends WhatsApp messages to sellers who post "DM for price";
4. compares the prices in their head or in notes, and buys from the cheapest shop they found.

Where it costs the buyer:

- **Time.** The snapshot below has 47 shops that sell our five categories. A product is listed by a
  median of 2 to 3 of them, and up to 16. The buyer doesn't know in advance which shops have it.
- **Money.** The cheapest shop is usually not one of the large shops a buyer checks first. Among
  phones listed by two or more shops, the median gap between the dearest and the cheapest shop is
  USD 85 (see below).
- **Risk.** The cheapest-looking listing is often a different item: another storage size, a US eSIM-only
  or UK version, an "activated" or open-box unit, or the lowest of several variants. A buyer comparing
  quickly takes it for a bargain on the item they wanted.

The [one real case](#one-real-case-todays-workflow) below measures this for one request, by hand.

## How often it matters: our catalogue

**Records.** The catalogue snapshot pinned for the #289 evaluation, run `20261130T105604Z-20de33`
(shop files fetched between 29 Nov 2026 19:03 UTC and 30 Nov 2026 11:12 UTC), was read only, without
changing it. Of its 48 shop files, 47 are
enabled in [`config/scout-shops.json`](../../config/scout-shops.json). Together they hold 222,662 rows.

**Command** (committed output: [`price-spread/20261130T105604Z-20de33.md`](price-spread/20261130T105604Z-20de33.md),
[JSON](price-spread/20261130T105604Z-20de33.json)):

```text
python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33 \
    --json docs/grading/price-spread/20261130T105604Z-20de33.json
```

The script ([`eval/price_spread.py`](../../eval/price_spread.py), tests in
[`tests/test_price_spread.py`](../../tests/test_price_spread.py)) checks the snapshot's run ID and each
file's SHA-256 against `_snapshot.json`. All money is `Decimal`. It makes no network or model calls.

**Results.** These cover products that two or more shops list new and in stock, with the strict matching
described below. Each shop counts once per product, at its lowest price.

| Category | Products in 2+ shops | Median max/min | Median USD gap | p90 USD gap | Gap of 10% or more | Gap of USD 50 or more | Cheapest shop not one of the 3 largest | ... when one of the 3 largest lists the product |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phone | 64 | 1.078 | 85.00 | 220.00 | 36% | 59% | 84% (54/64) | 68% (21/31) |
| Laptop | 102 | 1.058 | 50.00 | 247.50 | 36% | 53% | 60% (61/102) | 32% (19/60) |
| Tablet | 25 | 1.043 | 19.00 | 209.52 | 24% | 24% | 80% (20/25) | 75% (15/20) |
| Monitor | 176 | 1.092 | 19.00 | 100.00 | 48% | 26% | 57% (100/176) | 32% (35/111) |
| Headphones and earbuds | 71 | 1.165 | 11.00 | 71.66 | 69% | 17% | 77% (55/71) | 61% (25/41) |
| **All** | **441** | **1.087** | **23.99** | **177.75** | **45%** | **36%** | **66% (293/441)** | **44% (115/263)** |

"The 3 largest shops" are the three with the most matchable listings in the snapshot: 961Souq (351),
Technodel (248) and ITWorks (182). The output also gives the result against each category's own three
largest shops; overall it is the same 66%.

**What this shows.**

- **The problem is common.** For about two products in three (62%), the shops' prices differ by 5% or
  more. For almost half (45%), they differ by 10% or more.
- **It matters most for expensive items.** For phones and laptops, the gap is USD 50 or more for more
  than half of the products. At p90 it is USD 220 for phones and USD 248 for laptops.
- **Checking the big shops is not enough.** Even when one of the three largest shops lists the product,
  the cheapest offer is elsewhere 44% of the time. Usually it is at a smaller shop that a buyer is less
  likely to know. The 66% figure is higher because many products aren't listed by any of the three.
- **Representative records.** The committed output lists the three products at the median gap of each
  category, with every shop's price, so the matching can be checked by hand. One example: the iPhone 17
  Pro 256GB was USD 1,350 at 961Souq, USD 1,400 at MT Store, USD 1,415 at Abed Tahan and USD 1,435 at
  IT Promax.

### How listings are matched, and the limits

Matching is strict on purpose. A missed pair only makes the sample smaller, while a wrong pair would
invent a price gap.

- **Kept listings.** A kept listing comes from an enabled shop and has a USD price. It is shown in stock,
  falls in our five categories (the scout's own rule, plus words for parts, accessories and copies) and
  is new or doesn't state its condition. Any used, refurbished, open-box or "activated" wording in the
  title, condition or variant names drops it, as does a price below the scout's floor for the category.
- **Identity key.**
  - The lines buyers name most (iPhone, Galaxy S/A/Z, Pixel, iPad, Galaxy Tab, MacBook, AirPods, Galaxy
    Buds) get a family key. It holds the generation, tier (Pro, Max, Plus, Ultra, FE, e), every GB/TB
    figure, the size and chip, cellular or Wi-Fi, and region or SIM words (UK, US, eSIM, dual SIM).
  - Other listings are keyed by the manufacturer part number in the title (`83K100E9AX`, `WH-1000XM6`,
    `LS27CG552EMXUE`), after excluding processor, GPU, memory, resolution and chassis tokens.
  - A phone, tablet or MacBook without storage in its title gets no key. Neither does a listing whose
    variant names give another storage size, because its price may belong to a different variant.
- **Outliers.** Prices that are probably a different item, a deposit or a bundle are set aside with the
  scout's own rule (`app.scout.verify`): under half or over twice the median of the other shops, or under
  30% of the only other shop. This set aside 15 prices.
- **Precision check.** A random sample of 40 matched products (seed 380) was read by hand. 39 were the
  same product. One merged an MSI PRO MP245PG monitor with its E14 revision. The sample was drawn just
  before two last changes (keeping single-SIM wording apart, dropping all-in-one desktops), which can
  only remove matches. Checking the widest gaps
  first removed three faults from an earlier version, where processor names and Lenovo chassis codes
  joined different laptops and "iPhone 17 E" was matched with the iPhone 17.

**Limits.**

- **Coverage.** Only 2,778 of the snapshot's listings could be keyed. Most mid-range Android phones
  (Redmi, Honor, Infinix and others) are missing because their titles carry neither a part number nor a
  storage pattern the key trusts. The results describe flagship families and products with part numbers.
- **Not every gap is overpaying.**
  - Part of a gap can be a real difference: official warranty against parallel import, one year against
    two, and accessories in the box.
  - A shop may show a VAT-inclusive price, and the catalogue can't tell.
  - Some extremes look like shop errors. Technodel listed the iPhone 17 256GB at USD 683 while four
    shops listed it at USD 1,070 to 1,269. This is why the table reports medians and percentiles.
- **One day only.** This is one snapshot on one day. "How often" means the share of products at that
  moment, not how often a buyer meets the problem over time.
  - 19 of the 47 shops were not completely read in this run (`fresh: false` in the manifest), so some of
    their listings are missing.
- **Shop size.** Shop size counts matchable listings in this snapshot, not sales.
  - Two shops, Dr PC and Gamma, share 60 matched products and have the same price on 37 of them, so they
    may be related. They are counted as separate shops.
- **Stock and price.** Stock and price are the shops' own structured data at read time. They were not
  re-checked page by page as the scout does when it answers.

## Published evidence

Accessed 30 Nov 2026. The first four were opened and checked. The last is only indicative.

1. **World Bank, "Lebanon: Normalization of Crisis is No Road to Stabilization"** (press release for
   the Spring 2023 Lebanon Economic Monitor), 16 May 2023,
   <https://www.worldbank.org/en/news/press-release/2023/05/16/lebanon-normalization-of-crisis-is-no-road-to-stabilization>.
   It estimates Lebanon's dollarized cash economy at about USD 9.9 billion, 45.7% of GDP in 2022. It says
   the economy moved to cash dollars because people lost trust in the banks and the lira, and that this
   increases informality. *Supports:* prices and payments in Lebanon are in cash dollars, so a buyer
   compares shops' USD prices directly. It also explains why so much selling happens off the record.
2. **The National, "Dollars or pounds? Lebanon's supermarkets begin pricing goods in dollars"**,
   1 Mar 2023,
   <https://www.thenationalnews.com/mena/lebanon/2023/03/01/dollars-or-pounds-lebanons-supermarkets-begin-pricing-goods-in-dollars>.
   It reports that, under a Ministry of Economy measure, supermarkets began pricing imported goods in USD
   on 1 Mar 2023, with the exchange rate posted for buyers who pay in lira. *Supports:* USD shelf prices
   are now officially accepted. *Caveat:* the article covers supermarkets, not electronics shops. All
   222,662 rows of our snapshot are priced in USD.
3. **ILO, "Lebanon and the ILO release up-to-date data on national labour market"**, 12 May 2022,
   <https://www.ilo.org/resource/news/lebanon-and-ilo-release-date-data-national-labour-market>.
   It reports that informal employment is over 60% of total employment, from the January 2022 Labour
   Force Survey of the Central Administration of Statistics. *Supports:* informal sellers, including
   those who sell only through Instagram or WhatsApp, are a large part of trade in Lebanon. This is the
   [stated limit](#stated-limits) of our coverage.
4. **US International Trade Administration, "Lebanon - Selling Factors and Techniques"** (Country
   Commercial Guide), updated 23 Feb 2026,
   <https://www.trade.gov/country-commercial-guides/lebanon-selling-factors-techniques>. It says the
   Ministry of Economy's price-control centre surveys supermarket prices every two months. *Supports:*
   the official price surveys cover supermarkets, so nothing official tracks electronics prices across
   shops.
5. **AUB Olayan School of Business, data-visualization course project, "The Extreme Price Variation of
   Basic Food Commodities Across Markets in Lebanon"**, 30 Nov 2022,
   <https://sites.aub.edu.lb/datavisualization/?p=7291>. It found that the same staple product varied
   widely in price between regions in 2022, for example 95% for wheat flour between Mount Lebanon and
   Baalbek-Hermel. *Indicative only:* it is a student project about food, not peer-reviewed. It is
   consistent with our electronics result that the same product has very different prices in Lebanon.

We found no peer-reviewed study of electronics price dispersion in Lebanon. The catalogue analysis
above is our own measurement of it.

## The cost of a wrong answer to this user

Each of these is an error the scout's [code verifier](../scout-agent.md) is built to catch. Each has
an example of the trap in the snapshot.

| Wrong answer | What it costs the buyer | Example of the trap in the snapshot |
| --- | --- | --- |
| **Overpaying** (missing the cheaper shop) | The gap above: a median of USD 85 on a phone and USD 50 on a laptop; USD 220-248 at p90 | Galaxy Z Fold7 256GB: USD 1,385 at Najem Star, USD 1,800 at 961Souq |
| **Wrong variant or region** | A phone that only takes eSIM, a UK or US model with a different warranty, or the wrong storage or RAM. The buyer can't use it as intended, or has to pay again to swap it | iPhone 16 Pro Max at MT Store: "e-sim 256GB" for USD 990, while other new 256GB listings cost USD 1,315-1,400. Many listings show one price for several storage options, the cheapest one |
| **Used sold as new** | A lower resale value, a shorter or no warranty, and a battery already worn | 1,067 in-category listings were dropped for used, refurbished, open-box or "activated" wording. Najem Star lists "iPhone 16 Pro Max 256GB **Active**" next to the new unit |
| **A seller that does not serve Lebanon** | No delivery, or import costs and no local warranty | LebTech, a comparison site that links out to other shops, was removed from the shop directory because its prices are not its own offers ([#348](https://github.com/han33-dotcom/TechScout/issues/348)). Prices on foreign sites are not offers in Lebanon |
| **An unknown shown as a fact** | The buyer acts on a price or stock level that nobody checked | The scout reports gaps such as "price not read" or "condition not stated" instead of guessing ([`AGENTS.md`](../../AGENTS.md#product-and-evidence-rules)) |

For this user, a wrong answer means money spent on the wrong device, which is often hard to return, or
a price higher than they needed to pay.

## Stated limits

- **Social-media-only sellers are outside coverage.**
  - Many Lebanese sellers trade only through Instagram, Facebook or WhatsApp. They have no website with
    product pages, structured prices or robots rules, so TechScout can't catalogue them. They are also
    outside its evidence rules: no price read from the shop's own page, and no seller identity it can
    check.
  - The buyer's own hand search may find a cheaper offer there. The [real case](#one-real-case-todays-workflow)
    records whether it did.
  - The same limit is recorded for the #289 report in [#308](https://github.com/han33-dotcom/TechScout/issues/308).
- **Only shops in the directory.** The 47 enabled shops passed the admission contract (Lebanese
  merchant evidence, USD or LBP prices, delivery or pickup in Lebanon, robots rules allow reading). A
  buyer's own product link from another seller is read but never presented as the recommendation.
- **Listed price only.** Prices are compared before VAT and delivery. There is no checkout, payment or
  reservation.
- **The catalogue measurement** has the limits [listed above](#how-listings-are-matched-and-the-limits).

## One real case: today's workflow

> **Status: TO BE FILLED IN by Hasan (by hand).** Nothing below is invented. Until a team member does the
> search and fills in this section, level 3 of the criterion rests on the documented workflow above, not
> on an observed case.

### Instructions

1. **Pick the request.** Use development request **D08**, *"Cheapest new iPhone 16 128GB black"*
   ([development requests](../../acceptance/scout/requests/development.json)). Ignore its delivery
   wording, since prices are compared before delivery. If the iPhone 16 is no longer sold, use **D07**
   (AirPods Pro 2 with USB-C). **Never** use a request from eval-20, holdout-10, holdout-10b or holdout-20.
2. **Search blind.** Do not open the scout's D08 run report or this snapshot's listings for the product
   until you have finished.
3. **Search the way a buyer would.** Use Google, shop sites you know, Instagram pages and WhatsApp.
   Stop when you would really buy. Keep a timer running.
4. **Note each step as you go,** with the UTC time (Beirut time minus 2 hours in winter). Write the time
   as `2026-12-01T09:14Z`.
5. **Record no personal data.** Name shops, never their staff. Write down no phone numbers, chat
   contents, account names or customer names. If you keep screenshots, crop them to the product, price
   and page address, and blur anything personal. Save them as
   `docs/grading/user-case/<UTC time>-<shop>.png`.
6. **Afterwards, find what you missed.** Run the command below and fill in "What was missed". If you
   searched on a day other than 30 Nov 2026, say so, because prices change.

   ```text
   python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33 --show "iPhone 16 128GB"
   ```

   On the pinned snapshot this lists 3 shops with the storage in the listing title: Mobileleb USD 840,
   961Souq USD 850 and Beirutic USD 920. Shops that list storage only as an option are left out (iStore
   Plus does this for the iPhone 16 Pro and Pro Max), so a shop missing from the list may still sell it.
7. **Commit** the filled-in section (and any screenshots) in a PR linked to #380.

### Template

**Request:** D08 (or D07) · **Searcher:** team member (role only) · **Device used:** phone / laptop
**Started:** `____-__-__T__:__Z` · **Finished:** `____-__-__T__:__Z` · **Total minutes:** __

| # | UTC time | Channel (Google, shop site, Instagram, WhatsApp, Facebook, other) | Shop or site | What was listed (exact title, storage, colour, condition, SIM or region) | Price (USD, as listed) | In stock? (as stated) | Notes (no personal data) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | | | | | | | |
| 2 | | | | | | | |
| 3 | | | | | | | |
| 4 | | | | | | | |
| 5 | | | | | | | |
| 6 | | | | | | | |

**Summary**

- Sites checked: __ (of which shop websites: __, Instagram pages: __, WhatsApp chats: __)
- Prices seen for the exact variant: lowest USD ____ at ____, highest USD ____ at ____
- Price finally chosen: USD ____ at ____, because ____
- Listings that looked cheaper but were a different item (variant, region, used or open box, other):
  ____
- What was missed (from the `--show` command, the same day if possible): shops listing it that you did
  not check: ____. Cheapest of those: USD ____ at ____. Difference from your choice: USD ____
- Delay, cost or risk you met: ____ (for example: minutes spent, a "DM for price" with no reply, an
  unclear storage option, a listing that did not say new or used)

## Reproduce

```text
python -m pip install -r requirements.txt
python -m unittest tests.test_price_spread -v
# with the pinned snapshot in var/scout-catalog (fetched read-only with python -m app.scout.catalog_store fetch):
python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33
```

The script refuses a snapshot from another run or any shop file whose SHA-256 differs from the
manifest, so the published table can only be reproduced from the pinned run.
