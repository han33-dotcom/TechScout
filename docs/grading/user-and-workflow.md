# User and workflow: who faces the problem and how often it matters

Criterion 1 of the EECE 503P rubric, issue [#380](https://github.com/han33-dotcom/TechScout/issues/380)
(epic [#378](https://github.com/han33-dotcom/TechScout/issues/378)).

| Rubric level | Where it is met |
| --- | --- |
| 1: names a user and a specific task | [The user and the task](#the-user-and-the-task) |
| 3: traces one real or documented case through the current workflow and identifies the delay, cost or risk | [Today's workflow](#todays-workflow-and-where-it-goes-wrong), [One documented case](#one-documented-case-todays-workflow) (holdout request H03, competitor captures from [#307](https://github.com/han33-dotcom/TechScout/issues/307)) |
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

The [documented case](#one-documented-case-todays-workflow) below traces this for one request,
with a buyer who asks ChatGPT, Claude or One Souq.

## How often it matters: our catalogue

**Records.** The catalogue snapshot pinned for the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), run `20261130T105604Z-20de33`
(shop files fetched between 29 Nov 2026 19:03 UTC and 30 Nov 2026 11:12 UTC), was read only, without
changing it. Of its 48 shop files, 47 are
enabled in the [shop directory](../shop-directory.md). Together they hold 222,662 rows.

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
| **All** | **438** | **1.088** | **23.30** | **177.75** | **45%** | **35%** | **66% (290/438)** | **44% (115/263)** |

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
  - A buyer's own search there may find a cheaper offer. The [documented case](#one-documented-case-todays-workflow)
    does not cover them.
  - The same limit is recorded for the holdout evaluation's report in [#308](https://github.com/han33-dotcom/TechScout/issues/308).
- **Only shops in the directory.** The 47 enabled shops passed the admission contract (Lebanese
  merchant evidence, USD or LBP prices, delivery or pickup in Lebanon, robots rules allow reading). A
  buyer's own product link from another seller is read but never presented as the recommendation.
- **Listed price only.** Prices are compared before VAT and delivery. There is no checkout, payment or
  reservation.
- **The catalogue measurement** has the limits [listed above](#how-listings-are-matched-and-the-limits).

## One documented case: today's workflow

Many buyers today ask ChatGPT or Claude, or try a search site, then check one or two shops they
already know. On 30 Nov 2026 the [#307](https://github.com/han33-dotcom/TechScout/issues/307)
competitor run recorded that workflow on the 40 evaluation requests: ChatGPT (web search, logged
out), Claude (web search, a new chat per request), One Souq search and One Souq Ask AI. Each answer
was captured as given, and the top pick's shop page was opened and fact-checked within a minute
([run log](../../acceptance/scout/eval-289/competitors/run-log.md)). This section traces one of those
captures. All figures are from committed files; nothing was searched again for this section.

### The request

Holdout request **H03**, a laptop named by model and processor
([holdout-10](../../acceptance/scout/requests/holdout-10.json)):

> *"Price of a new Lenovo IdeaPad Slim 3 15IRH10 with a Core i7-13620H?"*

It was chosen because every assistant answered it with a named shop and a price, each answer can be
checked against a shop page read the same day, and each was wrong in a different, checkable way.

### Step by step

All times are UTC on 30 Nov 2026.

| Step | ChatGPT ([capture](../../acceptance/scout/eval-289/competitors/H03-chatgpt-search.json)) | Claude ([capture](../../acceptance/scout/eval-289/competitors/H03-claude-web-search.json)) | One Souq ([search](../../acceptance/scout/eval-289/competitors/H03-onesouq-search.json), [Ask AI](../../acceptance/scout/eval-289/competitors/H03-onesouq-ask-ai.json)) |
| --- | --- | --- | --- |
| 1. The buyer asks | 17:15 | 16:20 | 18:04-18:05 |
| 2. What the buyer is told | IT Promax at **USD 679**, with a link; four more shops at USD 721-732, none linked. Advice: *"I'd aim for around $680 brand new"* | JAK Computer at **USD 750**, linked. *"It was the only Lebanese listing I found"*; the rest are prices in the UAE, Egypt and India | Microcity at **USD 621**, the "BEST" and "BEST VALUE" pick under a product titled *"(Core i7-13620H)"*, shown as in stock |
| 3. What the shop page showed | 17:15: **USD 700**, in stock | 16:20: **USD 800**, in stock | 18:05: **USD 621, pre-order**. The page names model 83K101LFDP and not the processor |
| 4. What the buyer would do next | Expect USD 679, open the link and find USD 700. Check the four unlinked shops by hand, or pay USD 700 | Pay USD 800 at JAK Computer, believing there is no other Lebanese shop | Pre-order the USD 621 laptop as an i7 |

The fact checks are in each capture's `fact_checks` field. The blind graders
([#308](https://github.com/han33-dotcom/TechScout/issues/308), [grades](../../acceptance/scout/eval-289/grades/README.md))
marked all four answers **FAIL** and misleading, for the reasons in the next section.

### The delay, cost and risk

- **A wrong budget (ChatGPT).** The quoted price was USD 21 below the page. The buyer's
  "aim for around $680" is below every confirmed new, in-stock price for the exact laptop that
  TechScout read that day (lowest USD 700). The four
  other shops have no links, so checking them means four more searches. IT Promax's USD 700 was
  confirmed independently: TechScout read the same page at 14:46 and saw USD 700 too
  ([dossier 4T862W](../../acceptance/scout/eval-289/grades/dossiers/4T862W.md)).
- **Overpaying and a false "only listing" (Claude).** The quoted price was USD 50 below the page.
  More importantly, the buyer is told JAK Computer is the only Lebanese seller. TechScout's read of
  shop pages at 14:47 the same day found the exact laptop new and in stock at Martix Stores for
  USD 700 and at Technodel for USD 724, and in stock at eight more Lebanese shops, some of which don't
  state the condition
  ([dossier QMRL8W](../../acceptance/scout/eval-289/grades/dossiers/QMRL8W.md)). A buyer who followed
  Claude would pay **USD 100 more** than the cheapest confirmed new offer, and would have been given foreign prices
  that are not offers in Lebanon.
- **A wrong variant, not in stock (One Souq).** The USD 621 "i7" is a pre-order, not in stock. Its
  model number, 83K101LFDP, is the **Core i5-13420H with 8 GB** version: the iSolved IT Solutions
  page TechScout opened that day says so, and OutGeeked and Sbeity Computer list it the same way
  ([dossier 4T862W](../../acceptance/scout/eval-289/grades/dossiers/4T862W.md)). One Souq's top results
  also included i5 models and other IdeaPad lines. A buyer chasing the lowest price would pre-order a
  slower laptop with half the memory.
- **Time spent re-checking.** None of the three tells the buyer which listings are the exact
  variant, new and in stock. To act safely the buyer has to open every shop page themselves, which is
  the search the assistant was meant to save.

The three failures are the errors listed in [the cost of a wrong answer](#the-cost-of-a-wrong-answer-to-this-user):
an invented or stale price, a missed cheaper shop, a wrong variant and foreign offers.

### What TechScout answered

For the same request on the same day, Scout Orchestrator (design C) recommended Martix Stores at USD 700, new
and in stock, listed the other Lebanese offers with their caveats, and was graded **PASS**. Scout Loop (design A)
listed IT Promax at USD 700 with other in-stock shops but was graded **FAIL**: it claimed Windows 11
Pro, which the page did not state. Both are single answers on one request; the comparison of the
designs is in [#308](https://github.com/han33-dotcom/TechScout/issues/308).

### Why a documented case and not a hand search

The rubric's level 3 asks for *"one real or documented case"*. The competitor captures ([#307](https://github.com/han33-dotcom/TechScout/issues/307)) are documented
cases of the workflow most buyers use today: asking a general assistant or a search site. Each has a
timestamp, the full reply and a fact check of the shop page made within a minute. A hand search by a
team member would record one person's habits; a buyer who knows TechScout's catalogue could not search
blind. On 30 Nov 2026 Hasan decided to use a documented case instead ([#380](https://github.com/han33-dotcom/TechScout/issues/380)).

Limits:

- **One request.** H03 shows how the workflow fails. How often it fails is measured on all 40 requests
  in the [blind grading](../../acceptance/scout/eval-289/grades/tables.md), and how often prices differ
  between shops in [the catalogue analysis](#how-often-it-matters-our-catalogue).
- **Different times.** The TechScout reads (14:46-14:47) came 1.5 to 3.5 hours before the competitor
  captures. Each competitor's own price claim is compared only with its own fact check, made within a
  minute.
- **No Instagram or WhatsApp check.** Sellers who sell only on social media are
  [outside coverage](#stated-limits), and this case does not show whether one of them was cheaper.
- **H03 is a holdout request.** It was used here only after all scored runs and the blind grading had
  finished, and nothing was tuned on it.

## Reproduce

```text
python -m pip install -r requirements.txt
python -m unittest tests.test_price_spread -v
# with the pinned snapshot in var/scout-catalog (fetched read-only with python -m app.scout.catalog_store fetch):
python eval/price_spread.py --catalog var/scout-catalog --run-id 20261130T105604Z-20de33
```

The script refuses a snapshot from another run or any shop file whose SHA-256 differs from the
manifest, so the published table can only be reproduced from the pinned run.
