# Demo: try TechScout on your own request

Issue [#396](https://github.com/han33-dotcom/TechScout/issues/396). This page is for the grader and for the team's
demo on 5 December 2026. It gives the hosted address, three ready inputs with the result to expect, one difficult
case traced from failure to fix, how to try a fresh request, and the fallbacks if live access fails.

## Access

- **Address:** **https://18-199-4-148.sslip.io** (runbook: [hosted demo](hosted-demo.md)).
- **Passcode:** given to the professor with the submission, not in the repository. The browser asks once; any user
  name works.
- **Design:** the page offers design A (the tool loop, the default) and design C (the team). The ready inputs below
  use design A.
- **Spend cap:** the demo has its own OpenRouter key with a USD 10 credit limit, and every model call is first
  reserved in the shared ledger, which refuses calls past its budget. A search costs about USD 0.04-0.10. A grader
  cannot run up costs beyond the key's limit.
- **One search at a time.** A second search waits for the first ("A search is already running"). A search takes
  about 15-60 s; the page shows live progress.
- Prices are **listed prices before VAT and delivery**, read from the shop's own page during the search.

## Three ready inputs and what to expect

Paste each into the request box and press Search. The observed column is the run on the hosted build on
1 December 2026 ([all runs](../acceptance/scout/fresh-396/summary.md)); shop prices and stock change, so a later run
can show different shops or prices, but not a different kind of result.

| # | Paste this | Expected final state | Observed on the hosted build, 1 Dec 2026 |
| --- | --- | --- | --- |
| 1 | `Sony WH-CH520 headphones under $50` (exact model) | Status `offers`: exact WH-CH520 listings at or under USD 50, new and in stock, each price read from the shop's page in this run | As expected: Classic Phones USD 31.00, Abed Tahan USD 39.00, Mobileleb USD 42.00, all complete. 40.6 s, USD 0.044 |
| 2 | `baddi laptop jdid lal jem3a, 16GB RAM, ma baddi edfa3 aktar men 700$` (needs-based, Arabizi) | Status `offers`: different laptop models with 16 GB RAM, none over USD 700 ("ma baddi edfa3 aktar men" is a hard ceiling), reply in Arabizi | Ceiling held and the reply was in Arabizi, but the final model call timed out (3 × 25 s), so the reply is the fallback: Abed Tahan USD 649, Technodel USD 685, Karizma USD 699 shown as related listings, not confirmed. 101.9 s, USD 0.049 |
| 3 | `I need a good phone` (clarifying question), then answer `For photos and WhatsApp, new, under $400` | First: status `clarify`, one question, no search. After the answer: phones at or under USD 400 | Question as expected: "What's your budget, and what matters most to you in a phone—camera, battery life, gaming, or everyday use?" (5.0 s). After the answer the final call timed out: fallback, Classic Phones Redmi Note 15 Pro 5G USD 395 as a related listing. 114.5 s, USD 0.093 |

Also ready: `Find me a new PS5` gives the honest refusal ("TechScout doesn't cover game consoles. It compares
phones, laptops, tablets, monitors, and headphones and earbuds from Lebanese shops.") in 0 s, with no search and no
cost.

**Known risk for the live demo.** On 1 December, 4 of the 10 hosted searches (rows 2 and 3 above, fresh cases 2
and 3 below) ended in the timeout fallback: the final model call hit the 25 s per-call limit three times. The buyer
still gets an honest answer (related listings, clearly not confirmed, no zero or invented price), but not a reasoned
recommendation. This is tracked in [#519](https://github.com/han33-dotcom/TechScout/issues/519). Exact-model
requests (row 1, fresh 1 and 5) finished normally. If a needs-based request falls back in the session, say so and
show the run file or the replay of a run that finished.

**What to check on any result.** Each offer card links to the shop's product page: open it and compare the
price and stock. An offer marked complete is the exact product, in stock, new (or condition not stated, which the
card says), with the price read in this run. Anything less is shown with the gap named, never as confirmed.

## A difficult case: a placeholder price (trace, outcome and recovery)

Shops sometimes publish placeholder prices. In the #272 evaluation, request E09 ("New gaming laptop with an RTX
4060, up to $1,200") met IT Promax's Lenovo Legion 5 listed at **USD 5.19**.

- **Trace** ([#387](https://github.com/han33-dotcom/TechScout/issues/387), [traces and diagnosis](grading/traces.md)):
  design A's model questioned the price and left it out ([success trace](grading/traces/sol62-A-E09.txt)). Design B's
  verifier accepted it and the code checker passed it, so the buyer saw "Confirmed offers: IT Promax ... USD 5.19"
  ([failure trace](grading/traces/sol62-B-E09.txt), lines 135-139 and 159-167).
- **Observed outcome:** graded FAIL, misleading. The fault was in the checker, which had no test of whether a price
  is believable ([locating the fault](grading/traces.md#locating-the-fault-from-the-trace)).
- **Recovery** ([#389](https://github.com/han33-dotcom/TechScout/issues/389), [failure matrix](failure-matrix.md) row
  F9): since #283 the checker keeps such an offer visible with the doubt named ("not a believable price; it may be a
  placeholder") and never marks it complete, so no reply calls it confirmed. Replayed offline against the checker
  before and after the fix ([results](grading/traces.md#results-committed-in-replay-387)):

  ```text
  python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09
  python -m unittest tests.test_trace_view -v
  ```

## Try a fresh request

Ask the way a buyer in Lebanon would, in English, Arabic or Arabizi:

- **Name a model** ("iPhone 16 128GB black, cheapest?") for an exact comparison across shops, or **describe the need**
  ("a laptop for university under $600") for different models that fit.
- **"Under" or "up to"** is a hard ceiling; **"around"** is a preference. Used, refurbished or open-box offers appear
  only if you say they are fine.
- You may **paste a product link**. A link to a shop outside the directory is read (that one page) and shown under
  its own heading as your listing from an unreviewed seller, never as the recommendation.
- The five categories are phones, laptops, tablets, monitors, and headphones and earbuds.

**What an honest refusal looks like.** TechScout says what it could not do instead of guessing:

| Situation | What the page shows |
| --- | --- |
| Product outside the five categories ("Find me a new PS5", a TV, a case or charger) | status `out_of_scope`: says it isn't covered and names the five categories. No search runs. |
| Too vague to search ("I need a good phone") | status `clarify`: one question about use and budget. Answer it in the box. |
| Nothing found that fits ("a new MacBook Pro M4 Max for under $500") | status `no_match`: what was checked, no offer cards, no invented price. |
| Found, but none in stock | status `checked_unavailable`: the listings, marked out of stock. |
| Delivery fees, ordering or payment | one sentence that this isn't done; the product part is still answered. |
| Model or provider failure, or the time limit | "The assistant could not finish its review in time. These related listings were read…": listings shown as related, never as confirmed matches. |

## Fresh-case check before the session

Five requests the team had not run before (not in any eval, holdout, development or robustness set) were run on
the hosted build so the team knows what a grader is likely to see. Command (asks for the passcode, never prints it):

```text
python eval/fresh_396.py
```

Results, 1 December 2026, design A ([summary with every reply](../acceptance/scout/fresh-396/summary.md), full run
files in [`runs/`](../acceptance/scout/fresh-396/runs/)):

| Fresh request | Result | Time, USD |
| --- | --- | --- |
| `New Samsung Galaxy A26 128GB, which shop is cheapest?` | `offers`: Classic Phones USD 247.00, complete | 57.6 s, 0.119 |
| `A 24 inch monitor for my son's homework, under $120` | fallback (final call timed out): Compuline Acer B246HL USD 70 as a related listing; two cheaper-than-ceiling monitors shown as out of stock; an MSI at USD 121 rejected (over the ceiling) | 100.7 s, 0.034 |
| `بدي آيباد A16 جديد ١٢٨ جيجا، وين أرخص سعر؟` (Arabic) | fallback (final call timed out), reply in Arabic: iPad A16 128GB at 961Souq USD 427 (stock not confirmed: the page says "check for availability"), Mediatech USD 435, Mobileleb USD 458, Macrotronics USD 480.70 as related listings | 99.2 s, 0.035 |
| `Honor Pad X9 for my mom to watch videos, around $180` | `checked_unavailable`: found at Najem Star Call for USD 165 but out of stock; the Honor Pad X8b at OutGeeked (USD 218) offered as the closest alternative with the difference named | 55.9 s, 0.132 |
| `Lenovo laptop for an engineering student, 16GB RAM, under $900` | `offers`: Technodel USD 685, Martix Stores USD 850, IT Promax USD 850, all complete | 44.1 s, 0.106 |

What a grader is likely to see: every reply stayed within the request's hard ceiling, no unknown price was shown as
zero, and unconfirmed stock or condition was named on the card. Three of five finished with a reasoned answer; two
(a needs-based request and the Arabic one) fell back after the final call timed out (#519). Every reply also lists
the shops that were searched live because their nightly catalogue was not fresh. The ten hosted searches cost
USD 0.62 in total.

## Screen recording (fallback)

A 3-5 minute recording of the same demo, for use if live access fails: <!-- RECORDING:LINK -->

| Time | Segment |
| --- | --- |
| 0:00 | The page, the passcode and the spend cap |
| 0:30 | Ready input 1: exact model, offer cards, opening a shop link to check the price |
| 1:30 | Ready input 2: Arabizi needs-based request under a hard ceiling |
| 2:30 | Ready input 3: the clarifying question, then the answer |
| 3:30 | Honest refusal (PS5) and the placeholder-price case |

The timestamps are the planned segments; they are updated to the recording's real times when it is added.

## Offline replay (fallback)

If the hosted page is down, the recorded hosted runs can be replayed on a laptop without internet or keys. The
page labels each one "Replay of saved run ... shop prices and stock may have changed since it ran".

```powershell
New-Item -ItemType Directory -Force var\scout-runs
Copy-Item acceptance\scout\fresh-396\replay\*.json var\scout-runs\
python -m app.scout.server
```

Open http://127.0.0.1:8010 and choose a run under "Replay a saved run". No search is started, so no key, ledger
or network is needed. To read one run in full (every tool call, page read and check), open its file in
[`acceptance/scout/fresh-396/runs/`](../acceptance/scout/fresh-396/runs/).
