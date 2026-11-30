# Manual baseline (#382): protocol, Amendment 1, "known shops"

Pre-registered protocol for the human arm of the baseline comparison (criterion 4, part of #378). It
measures what a buyer in Lebanon gets today by doing what they usually do: checking the few shops they
know, for about a minute each. It runs on the same holdout-20 requests that TechScout answered in #289,
and the answers are captured and graded blind like the #307 competitor arms.

## Amendment history

- **Original protocol, 30 Nov 2026**: a 10-minute open search with Google and any shop. Merged in #417,
  commit `eb1e96b8b13ad52196b33d20080963a097e30b39`, SHA-256 of this file
  `c6c3aecc02b9ac167767a17ffcb6c756f3130a49ff766f0ce6de89ffa31b1bed` (posted on #382).
- **Amendment 1, 30 Nov 2026, before any search was made**: replaced by the "known shops" protocol
  below. No request had been shown and no capture or run log existed. Hasan decided it on 30 Nov, in his
  words: "if I was looking, for example, for an iPhone, I would check the ones that come to my head,
  like Class, like iStyle, like maybe Abd Tahan. That's it, and I would spend like not more than a minute
  per shop." The open search was dropped because it does not reflect how buyers here actually shop; see
  section 3. The merge commit and SHA-256 of this version are posted on #382 as "Amendment 1".

Nothing below changes after the shop list is recorded. A later change would be a new dated amendment
here and on #382, and would apply only to requests not yet shown.

Written without opening the eval-20 or holdout-20 expectations, any #289 run output, any #307 or
rules-baseline answer, or any grade.

## 1. Searcher

**Hasan.** He has not opened the eval-20 or holdout-20 expectations files (`*-expectations.json`)
and has not seen any #289 answer (run reports, `var/scout-eval/289/`, `acceptance/scout/eval-289/runs/`,
grades). Until his 20th record is saved he does not open:

- any #289 run output, run record, summary or console log;
- the #307 competitor captures (`acceptance/scout/eval-289/competitors/`) or the #383 rules-baseline
  answers, which also answer these requests;
- any expectations file, grade or grading output;
- PRs, issue comments or team-channel messages that report #289, #307 or #383 answers or results.

He knows the request texts (they are in the repository) and has not searched for any of them before.
The same person also does the #384 live check, after this baseline is finished; see section 9.

## 2. The shop list, made first

Before the first request is shown, the helper asks him to list, **from habit and before seeing anything**,
the shops he would check for each category:

- phones
- laptops
- tablets
- monitors
- headphones and earbuds

He types shop names as they come to mind, without looking anything up. The helper records the list
with its UTC time as the first line of `run-log.jsonl` (`shop_list`, version 1). Once saved it is never
edited. An amendment (for example a shop he forgot) is a new dated version with its reason
(`manual_baseline.py amend-shops --reason "..."`), applies only to requests started after it, and is
reported with the results.

## 3. Why "known shops"

- **It is how buyers shop.** A buyer looking for a phone checks the two or three shops that come to mind,
  for about a minute each, and buys from the cheapest of those (Hasan's stated habit above; the
  workflow in [user and workflow](../../docs/grading/user-and-workflow.md), #380). A 10-minute open
  search across Google and every shop is more effort than a buyer makes, so it would measure a
  diligent researcher, not today's practice.
- **It is the alternative TechScout claims to beat.** #380's price-spread evidence shows that the
  cheapest shop is usually not one of the large shops a buyer checks first: across 441 products listed
  by two or more shops, the cheapest was not one of the three largest shops in 66% of cases, with a
  median gap of USD 24 between the dearest and the cheapest shop (USD 85 for phones). A baseline of
  habitual shops tests that claim directly.
- **Assistants are covered elsewhere.** ChatGPT and Claude with web search, and One Souq, are the #307
  arms. This arm is the human without them.

## 4. Requests, order and time

All 20 holdout-20 requests, **H01-H20** (`acceptance/scout/requests/holdout-10.json` and
`holdout-10b.json`), each once, in this fixed order (unchanged from the original protocol):

| Position | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Request | H20 | H07 | H18 | H04 | H14 | H17 | H15 | H12 | H03 | H16 |

| Position | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 |
|---|---|---|---|---|---|---|---|---|---|---|
| Request | H10 | H06 | H01 | H13 | H19 | H08 | H11 | H05 | H09 | H02 |

The order is `random.Random(382).shuffle(["H01", ..., "H20"])` (seed **382**, Python 3), computed by
`order()` in [`manual_baseline.py`](../manual_baseline.py) and pinned by its test.

For each request the helper shows the request text exactly as written (including Arabic and Arabizi)
and the listed shops for the request's category (from the request file's `category`; `audio` is
headphones and earbuds). He checks **only those shops, about 1 minute per shop**. The timer warns at
every minute and stops at a **hard cap of 4:00 per request**, whatever he has. Writing the record
afterwards is not timed. The searcher is not told which requests are clarify cases. If he decides
that a request cannot be answered without more information, he may record the question he would ask
instead of an offer; he gets no answer to it, as TechScout and the #307 arms get none.

## 5. Allowed and not allowed

Allowed:

- the listed shops' own websites, including their site search;
- the listed shops' public social pages (Instagram, Facebook), read as a visitor.

Not allowed:

- Google or any other search engine, Google Shopping, One Souq or any price-comparison site;
- any shop that is not on the list for that category;
- TechScout, and any AI assistant or AI tool;
- asking a shop or anyone else by message, call, WhatsApp or comment;
- signing in to any shop or social account.

The helper accepts only listed shops as shops checked and as the offer's shop. A breach (for example a
search engine opened by accident) is written in that request's notes, and the request is kept, not
redone.

## 6. Stopping rule

Stop when the listed shops are checked, or at the 4:00 cap. Choose the **best matching offer** among
them (the lowest-priced listing of the exact product, in the condition the buyer asked for, in stock),
or record "not found" with its reason, or the question he would ask. Prices are compared as listed,
before VAT and delivery ([buyer product contract](../../docs/buyer-product-contract.md)).

## 7. What is recorded per request

The helper asks for each field and refuses an incomplete record.

| Field | Content |
|---|---|
| `category`, `shop_list_version` | the request's category and the shop-list version in force when it started |
| `started_at`, `ended_at` | UTC, ISO 8601, taken by the helper |
| `minutes_used` | from the two times, two decimals; `over_budget` when over 4:00 |
| `shops_checked` | the listed shops actually checked |
| `pages_visited`, `shop_urls` | count of pages opened, and the URLs of the pages that mattered (the chosen one is always included) |
| `outcome` | `offer`, `none` (not found) or `question` |
| offer | shop (one of those checked), product title as listed, URL, listed price (plain amount, Decimal, never 0) and currency (USD or LBP), stock wording as written, condition wording as written (`not stated` when the page says nothing), one line on why this offer, and whether the shop is Lebanese (yes, no, unclear) |
| `reason` | for `none`: why, in one line to the buyer |
| `question` | for `question`: the question to the buyer |
| `notes` | free text: what failed, breaches; never shown to graders |
| `hours_after_runs_started`, `within_window` | time since the #289 runs started (30 Nov 14:00 UTC), and whether it is inside the 48-hour window |
| `interrupted` | true if the helper stopped between showing the request and saving it |

If the helper is interrupted after a request is shown, running it again does **not** show that
request with a new timer: it asks for the record of what was found, with the original start time,
marked `interrupted`. A request is never searched twice.

## 8. When, capture and grading

All 20 requests are finished within 48 hours of the #289 runs, by **2 December 2026, 14:00 UTC**,
planned for the morning of 1 December. The gap to each request's #289 run is computed in the results
from the committed run records' `catalog.at` time, after the baseline is finished. A request finished
after the window is kept and flagged.

Each answer is written by [`eval/manual_baseline.py`](../manual_baseline.py) as an A1 capture (the
#328 / #309 format, [competitor runbook](../competitors/README.md)) at
`acceptance/scout/eval-289/manual/<request id>-manual-search.json`, with `system` `manual-search`.
The capture's reply is a fixed wording built from the record:

```text
Best offer found: <title> at <shop>, <currency> <price> (listed price, before VAT and delivery).
Stock on the shop page: <stock wording>.
Condition on the shop page: <condition wording>.
Why this one: <one line>
Link: <url>
```

or `No suitable offer found. <reason>`, or the question. The capture's fact check is the searcher's own
reading of the chosen page at `ended_at`. The shop list, times, shops checked, pages and notes go only to
`acceptance/scout/eval-289/manual/run-log.jsonl`, which is never passed to the graders.

Grading is blind, with the same rubric (v2), graders, tie-break and settings as TechScout and #307
(`eval/grade_blind.py`, which loads these captures through `load_captures` and removes the arm name). If
the #289 pool has already been graded when this arm is ready, this arm is graded as its own pool with
identical settings, and the results say so. The results table (#382) gives, next to A, C and the #307
arms: PASS, PARTIAL, FAIL, misleading, lowest correct price found, minutes per request, and shops checked
per request.

## 9. Equal access and limitations

| | Manual, known shops | TechScout (#289) |
|---|---|---|
| Shops | a handful from habit per category, listed before the first request | the 41 live shops in `config/scout-shops.json` (trial and disabled shops left out) |
| Search | the listed shops' own sites | the pinned catalogue snapshot and live shop search |
| Social and messaging | the listed shops' public social pages | none |
| Not allowed | search engines, other shops, AI tools, messaging, sign-in | messaging shops, sign-in |
| Time | about 1 minute a shop, hard cap 4 minutes per request | 120 seconds per request |
| Clarifying answers | none | none |
| Prior knowledge | a person's habits and knowledge of Lebanese shops | none beyond its prompt and directory |

Hasan's habitual shops may include shops outside TechScout's directory. For example, Class Cellulars is
in the directory but disabled, so TechScout does not search it. That is allowed: it is part of what a
buyer does today. Whether each offer's shop is in TechScout's live directory is recorded per request in
the results. TechScout searches 41 shops; the human checks a handful, with sources the scout does not
use (social pages) and knowledge of which shops to trust.

**Limitations.**
- One searcher, so the arm reflects one person's habits and is not a population estimate.
- He is a team member who knows the project and the shops, which may favour the baseline.
- The same person does the #384 live check afterwards.
- Prices drift after the #289 runs, so a different price a day later is not proof that either side was
  wrong; the results note the gap.
- The original protocol was replaced on the day it was registered, before any search. Both versions
  and their hashes are on #382.

## 10. How to run it

From the repository root of a checkout of current main:

```powershell
<python> eval/manual_baseline.py next
```

The first `next` asks for the shop list. Then repeat `next` until it says all 20 are done (`status`
shows progress), and check:

```powershell
<python> eval/manual_baseline.py validate
```

The captures and `run-log.jsonl` are committed on a branch and merged through a PR linked to #382.
