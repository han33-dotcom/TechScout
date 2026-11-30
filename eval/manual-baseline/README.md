# Manual-search baseline (#382): protocol

Pre-registered protocol for the human arm of the baseline comparison (criterion 4, part of #378). It
measures what a buyer in Lebanon gets today by searching by hand, on the same holdout-20 requests that
TechScout answered in #289, under a fixed time budget, captured and graded blind like the #307
competitor arms.

This file was committed and merged on 30 November 2026, **before the first manual search**. Its
SHA-256 and the merge commit are posted on #382. Nothing below changes after the first search; a
later correction would be a new section, labelled "after the first search", with its reason.

Written without opening the eval-20 or holdout-20 expectations, any #289 run output or any grade.

## 1. Searcher

**Hasan.** He has not opened the eval-20 or holdout-20 expectations files (`*-expectations.json`)
and has not seen any #289 answer (run reports, `var/scout-eval/289/`, `acceptance/scout/eval-289/runs/`,
grades). Until his 20th record is saved he does not open:

- any #289 run output, run record, summary or console log;
- the #307 competitor captures (`acceptance/scout/eval-289/competitors/`), which also answer these
  requests;
- any expectations file, grade or grading output;
- PRs, issue comments or team-channel messages that report #289 or #307 answers or results.

He knows the request texts (they are in the repository) and has not searched for any of them before.
The same person also does the #384 live check, after this baseline is finished; see the limitation in
section 9.

## 2. Requests and order

All 20 holdout-20 requests, **H01-H20** (`acceptance/scout/requests/holdout-10.json` and
`holdout-10b.json`), each once, in this fixed order:

| Position | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Request | H20 | H07 | H18 | H04 | H14 | H17 | H15 | H12 | H03 | H16 |

| Position | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 |
|---|---|---|---|---|---|---|---|---|---|---|
| Request | H10 | H06 | H01 | H13 | H19 | H08 | H11 | H05 | H09 | H02 |

The order is `random.Random(382).shuffle(["H01", ..., "H20"])` (seed **382**, Python 3), computed by
`order()` in [`manual_baseline.py`](../manual_baseline.py) and pinned by its test. A random order
spreads fatigue and learning (later searches benefit from shops found earlier) across the two holdout
halves instead of loading them onto H11-H20.

The request text is used exactly as written, including Arabic and Arabizi. The searcher is not told
which requests are clarify cases. If he decides that a request cannot be answered without more
information, he may record the question he would ask instead of an offer (outcome "question"); he
gets no answer to it, as TechScout and the #307 arms get none.

## 3. Time budget: 10 minutes per request, hard stop at 10:00

The timer starts when the helper shows the request and stops when he presses Enter. At 10:00 he stops
searching, whatever he has. Writing the record afterwards is not timed.

Why 10 minutes:

- **A realistic buyer effort.** Comparing a phone or laptop across Lebanese shops means opening a
  search engine, then 3-6 shop sites or pages, finding the exact variant on each and reading price,
  stock and condition. At about 1.5-2 minutes a shop, that is 6-10 minutes. A buyer who spends much
  longer is doing research, not a quick comparison, and the buyer contract promises an answer to a
  quick question.
- **The scout's own budget times a human factor.** TechScout must answer within the 120-second buyer
  window ([scout design](../../docs/scout-agent.md)). Ten minutes is five times that, which allows for
  a person's typing, reading and page loads; it is generous to the human, so a TechScout advantage is
  not an artefact of starving the baseline.
- **Feasible within the price window.** 20 requests at up to 10 minutes plus recording fit in one
  morning, inside the 48-hour window in section 7.

## 4. Allowed and not allowed

Allowed:

- Google (or another general web search engine), its normal results and its shopping results;
- shop websites: the Lebanese shops in `config/scout-shops.json` and any other shop he finds;
- shops' public social pages (Instagram, Facebook), read as a visitor.

Not allowed:

- TechScout, in any form;
- any AI assistant or AI answer, including AI overviews and "AI mode" in search results: scroll past
  them without reading, or hide them (for Google, the "Web" results filter normally hides them);
- One Souq's AI smart search (One Souq's ordinary search, as a shop-finder, is allowed);
- asking a shop or anyone else by message, call, WhatsApp or comment;
- signing in to any shop or social account to see a price.

A breach (for example an AI overview read by accident) is written in that request's notes, and the
request is kept, not redone.

## 5. Stopping rule

Stop when **either** the 10:00 is up, **or** he is confident he has the best offer he will find (the
lowest-priced listing of the exact product, in the condition the buyer asked for, in stock at a
Lebanese shop) or that there is none. He then chooses **one** offer, or records "no suitable offer
found" with its reason, or the question he would ask. Prices are compared as listed, before VAT and
delivery ([buyer product contract](../../docs/buyer-product-contract.md)).

## 6. What is recorded per request

The helper asks for each field and refuses an incomplete record.

| Field | Content |
|---|---|
| `started_at`, `ended_at` | UTC, ISO 8601, taken by the helper |
| `minutes_used` | from the two times, two decimals; `over_budget` when over 10:00 |
| `pages_visited` | count of pages opened, search result pages included |
| `shop_urls` | the URLs of shop pages checked (the chosen one is always included) |
| `outcome` | `offer`, `none` (no suitable offer found) or `question` |
| offer | shop, product title as listed, URL, listed price (plain amount, Decimal, never 0) and currency (USD or LBP), stock wording as written, condition wording as written (`not stated` when the page says nothing), one line on why this offer, and whether the shop is Lebanese (yes, no, unclear) |
| `reason` | for `none`: why, in one line to the buyer |
| `question` | for `question`: the question to the buyer |
| `notes` | free text: queries used, shops that failed, breaches; never shown to graders |
| `hours_after_runs_started`, `within_window` | time since the #289 runs started (30 Nov 14:00 UTC), and whether it is inside the 48-hour window |
| `interrupted` | true if the helper stopped between showing the request and saving it |

If the helper is interrupted after a request is shown, running it again does **not** show that
request with a new timer: it asks for the record of what was found, with the original start time,
marked `interrupted`. A request is never searched twice.

## 7. When

All 20 requests are finished within 48 hours of the #289 runs, by **2 December 2026, 14:00 UTC**,
planned for the morning of 1 December. The gap to the #289 runs is recorded per request
(`hours_after_runs_started`, from the start of the runs). The exact gap per request, to the time
TechScout answered that request, is computed in the results from the committed run records' `catalog.at`
time, after the baseline is finished. A request finished after the window is kept and flagged.

## 8. Capture and grading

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
reading of the chosen page at `ended_at` (the #307 fact checks were the runner's same-day reading). Times,
pages, URLs checked and notes go only to `acceptance/scout/eval-289/manual/run-log.jsonl`, which is never
passed to the graders, like the #307 run log.

Grading is blind, with the same rubric (v2), graders, tie-break and settings as TechScout and #307
(`eval/grade_blind.py`, which loads these captures through `load_captures` and removes the arm name). If
the #289 pool has already been graded when this arm is ready, this arm is graded as its own pool with
identical settings, and the results say so. The results table (#382) gives, next to A, C and the #307
arms: PASS, PARTIAL, FAIL, misleading, lowest correct price found, and minutes per request.

## 9. Equal access

| | Manual searcher | TechScout (#289) |
|---|---|---|
| Shops | any shop he finds, including those in `config/scout-shops.json` | only the shop directory (live shops), plus a buyer's link |
| Search | Google, its shopping results, shop site search | the pinned catalogue snapshot and live shop search |
| Social and messaging | public Instagram and Facebook pages | none |
| Not allowed | AI assistants and overviews, messaging shops, sign-in | messaging shops, sign-in |
| Time | 10 minutes per request | 120 seconds per request |
| Clarifying answers | none | none |
| Prior knowledge | a person's general knowledge of Lebanese shops and products | none beyond its prompt and directory |

The human has more sources (any shop, social pages, Google Shopping) and five times the time; the scout
reads more pages per minute and is bound to evidence. A shop the human finds outside the directory is
allowed: it shows what the directory misses. Neither side gets answers to clarifying questions.

**Limitations.** One searcher, so the arm reflects one person's skill and is not a population estimate.
He is a team member who knows the project and the shops, which probably favours the baseline. The same
person does the #384 live check afterwards. Prices drift after the #289 runs, so a cheaper price found
by hand a day later is not proof that the scout missed it; the results note the gap.

## 10. How to run it

From the repository root, on current main:

```powershell
.venv/Scripts/python.exe eval/manual_baseline.py next
```

Repeat `next` until it says all 20 are done (`status` shows progress), then check and commit:

```powershell
.venv/Scripts/python.exe eval/manual_baseline.py validate
```

The captures and `run-log.jsonl` are committed on a branch and merged through a PR linked to #382.
