# Prompt caching in the scout (#412)

Issue #412 asked four things: how much of each role's input the provider already serves from its prompt cache, a
prompt order that puts fixed text first, a check that the fixed text is long enough to be cached, and before and
after figures on development requests. Design A (the tool loop) was changed and measured.

Design C stays on main and in the demo, but A was chosen in #308. That report names #412 as the planned way to cut
A's cost, and C-only work is not planned (#475 was closed as not planned). No C role's fixed text reaches the
route's 1,024-token minimum (section 3), so reordering C's prompts could not change what is cached. C is therefore
reported from the #289 records only (eval-20 and holdout-20, not development requests). It was not reordered or
re-run. For C, the issue's task 2 (reorder) and its first acceptance criterion (before and after figures per role
from development requests) are **not done**: C has before figures from the #289 records and no after figures.

## Summary

- **How the route caches.** Sol 6.2 (`openai/gpt-6.2-sol`, served by OpenAI through OpenRouter) caches a prompt
  prefix only up to the end of a message, and only from 1,024 tokens. Prices per million tokens: reading from the
  cache USD 0.10, plain input USD 2.00, **writing** to the cache USD 2.50 (1.25 times the input price). Every call
  writes its prompt through the end of its last message, whether or not anything reads it later.
- **Before (#289 records).** Every one of A's 128 calls read exactly the same 2,557 tokens from the cache: the
  system prompt and output schema. Nothing of the user message was ever reused. A's whole run state
  (request, directory, limits, turns, `now`) is one user message, which changes at its end on every call, so the
  previous call's copy is never matched.
  - A: 21.8% of input tokens were read from the cache and 78.2% were written to it. The reads saved USD 0.622,
    and the writes cost USD 0.588 more than plain input. Net, caching saved A USD 0.034 over 40 runs, about 1% of
    its USD 3.59.
  - C read nothing in 291 calls, because no C role's fixed text reaches 1,024 tokens. 87.4% of its input was still
    written to the cache, so caching cost C USD 0.198 over 40 runs (9.8% of its USD 2.03).
- **The change.** A's user message now puts `directory` and `limits`, the same in every run, before `request`.
  `turns` still grows at the end and `now` is last. No word changed. `PROMPT_VERSION` was `scout-5` when measured and is `scout-6` on main: #368 (buyer links) also took `scout-5`, so the merge renumbered this change.
- **After, on the 8 development requests.** The reorder changed nothing measurable, as the cache rule predicts.
  - In both versions every call read exactly 2,670 tokens from the cache (the system prompt and schema on main),
    except two that read nothing: the first call of the session, when the cache was cold, and one recovery call at
    `low` effort. The directory and limits, now ahead of the request, were never read, because they sit inside
    the user message.
  - Cached share of input: 23.3% before, 22.3% after. First call of a run: 66.1-66.5% in both, apart from the cold
    one. Later calls: 11.6-30.6%, the same 2,670 tokens out of a growing prompt.
  - Settled USD per run: 0.0832 before and 0.0903 after (mean). Time to the first completed model call: 13.4 s and
    13.3 s. Time to the final answer: 61.6 s and 69.0 s. These differences come from how many turns and searches
    each run took, one timeout and live shop search, not from caching. The after runs D05, D06 and D07 also hit
    the 220-request run cap, and no before run did; that is part of why those runs differ. With one run per
    request, whether the reorder changed the model's path cannot be told apart from run-to-run variation.
- **What would cut cost** (not done here; it changes how the run state is sent, so it needs a team decision):
  - Send the run state as appended messages, or mark explicit cache breakpoints, so that each call reads the
    previous call's prompt from the cache. Estimated from the #289 records, that would have saved up to USD 1.51 of
    A's USD 3.59 (42%). This is an upper bound, not a measurement.
  - Separately, stop writing what is never read. That would save the write premium: USD 0.59 for A and USD 0.20 for
    C over the 40 #289 runs each.

## Follow-up, 3 Dec: appended messages are built, off by default, not measured

The first item of "What would cut cost" is now in the code behind a switch: `TECHSCOUT_SCOUT_MESSAGES=append`
(`RunConfig.append_messages`, `eval/run_scout.py --messages`). Unset, the scout sends the one message measured above.

- **What it sends.** The first call is the same request as before, to the byte. Each later call sends every earlier
  user message unchanged and adds one with the new turn and its own `now`. The earlier `now` blocks stay in place:
  the route matches a cached prompt only up to the end of a whole earlier message, so a `now` that was replaced would
  break the match again. The words are the same as in the single message.
- **What is shown offline** (`tests/test_scout_append_messages.py`, synthetic shops, scripted model, the real adapter
  over a fake wire): each call's request starts with the previous call's whole request; a retry, a shortened turn and
  the short answer call after a timeout keep to the rules in [the design note](../../../docs/scout-agent.md); with the
  switch off, the request and the run record are unchanged.
- **What is not shown.** No live run has been made with it. The cache counts, the cost and whether a real model
  answers as well with several messages as with one are all unmeasured. The 42% above stays an upper-bound estimate.
- **Why the real saving will be lower in long runs.** `_shrink` is unchanged. When a run reaches its size allowance
  (66,895 bytes at the loop's 96,000-byte limit) it shortens old turns, oldest first, in up to three steps each. A
  shortened turn's message changes, so the call that follows reuses the cache only up to the message before it, and
  several calls in a row can each find an earlier message changed. The estimate ignores this (section 5). The prompt
  also never explains `now`, so nothing but its position tells the model that the last of several `now` blocks is
  the current one; watch `must_finish_now` turns in the comparison.
- **How to measure it** (paid, development requests only; each request runs both ways back to back, the first one
  alternating, as in section 4):

  ```text
  python eval/run_scout.py acceptance/scout/requests/development.json --out var/scout-eval/append-412 --messages single append --gap 10
  python eval/cache_share_412.py fetch --records var/scout-eval/append-412/single var/scout-eval/append-412/append --out var/scout-eval/append-412/ledger.json.gz
  python eval/cache_share_412.py report --calls --records single=var/scout-eval/append-412/single append=var/scout-eval/append-412/append --ledger var/scout-eval/append-412/ledger.json.gz
  ```

  What to look for: in the `append` runs, a call after the first should read about the previous call's whole input
  from the cache (today it reads 2,670 tokens). The report's `prefix_lost` counts the later calls that did not: every
  one today. With `append` it should count only calls that follow a shortening, and the short answer call after a
  timeout. Compare status, offers, turns and time as well as cost.
- **Conversations** (the six development conversations of 3 Dec,
  [`run-1`](../reader-583/development-conversations-runs/2026-12-03/run-1/)): the 12 searches with a recorded spend
  settled USD 1.152 and the 30 reader calls USD 0.096, so searches are 92% of that settled spend. Every search and multi-step run
  of a conversation is a run of the same loop, so the switch covers them with no other change. The reader already
  reads 74.8% of its input from the cache (its 2,366-token prompt and schema, in 29 of 30 calls; the first found the
  cache cold). The rest of its input is the list, the cards and the last messages, which change with every message,
  so there is nothing more to reuse there. (Sums of `reader.calls[].usage.attempts[].tokens` and
  `search.spend.settled_usd` over the six files.)

## Acceptance criteria of #412

- **Before and after figures per role, from development requests:** met for design A's loop (section 4). Not met
  for C's roles, which have before figures from the #289 evaluation records only and no after figures.
- **Answers unchanged in the offline tests; the only prompt change is order:** met. The full suite passed apart
  from the known Windows timing flake in `test_provider_http`, which passed when re-run. A new test checks the
  order, and first calls had the same input token count before and after.
- **The ledger's reservation ceiling (`_bound`) stays conservative:** met; it is unchanged (section 2).
- **No caching of answers, prices, stock or plans across runs:** met; this change adds no cache (section 2).

## How the route caches

From OpenAI's prompt-caching guide (GPT-5.6 and later) and OpenRouter's prompt-caching page, read on 1 Dec:

- The minimum cacheable prefix is 1,024 tokens. Cached counts are exact, not rounded to 128-token steps.
- In the default (implicit) mode, OpenAI "places a breakpoint at the end of the latest eligible message".
  Eligible messages are user messages and the initial developer (system) block. A later request can match the end
  of the developer block or one of its earlier message endings, never a point inside a message.
- Cache writes cost 1.25 times the input price (30-minute lifetime). OpenRouter's public price list for the
  route on 1 Dec matches the #289 lock: input 2.00, cache read 0.10, cache write 2.50 and output 10.00 USD per
  million tokens.
- An explicit mode exists (`prompt_cache_options`, with breakpoints on chosen content blocks). Text after the last
  breakpoint is then billed at the plain input price, with no write charge. Whether OpenRouter's
  chat-completions endpoint passes explicit breakpoints through was not checked.

The records agree with this. For all 419 #289 calls and all 53 development calls with known usage, the settled
cost equals the plain, read and written tokens at those rates (`estimate_matches` in `summary.json`). The first
call of the first #289 run read 2,557 tokens and wrote 1,237: only 3 of its 3,797 input tokens were neither.

## 1. Before: the #289 records

80 scored runs: eval-20 and holdout-20, 40 each for A and C, Sol 6.2 at medium effort, prompts `scout-4` and
`scout-pipeline-4`. The run records keep input and output tokens per call. The read and written counts come from
the shared ledger's record of each attempt, read once with `eval/cache_share_412.py fetch` into
[`ledger-289.json.gz`](ledger-289.json.gz). Every model call was joined to its ledger attempt (419 of 419), and
every call's usage is known.

| Role | Calls | Input tokens | Read from cache | Written to cache | Cached share | Written share | Settled USD | Read saving | Write premium | Net saving |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A loop, all calls | 128 | 1,503,449 | 327,296 | 1,175,769 | 21.8% | 78.2% | 3.5879 | 0.6219 | 0.5879 | **0.0340** |
| A loop, first call of a run | 40 | 151,971 | 102,280 | 49,571 | 67.3% | 32.6% | 0.1949 | 0.1943 | 0.0248 | 0.1695 |
| A loop, later calls | 88 | 1,351,478 | 225,016 | 1,126,198 | 16.6% | 83.3% | 3.3930 | 0.4275 | 0.5631 | -0.1356 |
| C, all roles | 291 | 453,890 | 0 | 396,875 | 0.0% | 87.4% | 2.0263 | 0 | 0.1984 | **-0.1984** |
| C orchestrator: plan | 40 | 32,399 | 0 | 0 | 0.0% | 0.0% | 0.1254 | 0 | 0 | 0 |
| C orchestrator: review (writes the answer) | 37 | 44,823 | 0 | 36,605 | 0.0% | 81.7% | 0.1705 | 0 | 0.0183 | -0.0183 |
| C search_agent (queries and pick) | 74 | 104,116 | 0 | 89,084 | 0.0% | 85.6% | 0.3238 | 0 | 0.0445 | -0.0445 |
| C verifier | 140 | 272,552 | 0 | 271,186 | 0.0% | 99.5% | 1.4066 | 0 | 0.1356 | -0.1356 |

How to read the money columns (all USD):
- Read saving = read tokens x (2.00 - 0.10) per million.
- Write premium = written tokens x (2.50 - 2.00) per million.
- Net saving = read saving - write premium, against sending every input token at the plain price.

The issue's role list names a `planner` and a `writer`. In C the orchestrator plans, and its review call writes
the buyer's answer. The `planner` role belongs to design B, which was not in #289.

Per run (40 runs each, mean / median):

| Design | Settled USD | Cached share | Net saving USD |
|---|---|---|---|
| A | 0.0897 / 0.0831 | 26.5% / 23.1% | 0.0008 / 0.0021 |
| C | 0.0507 / 0.0551 | 0% / 0% | -0.0050 / -0.0053 |

Each run's figures are in [`summary.json`](summary.json) (`eval_289.runs`).

**Where A's prefix is lost.** All 88 of A's later calls read only the 2,557-token system block (`prefix_lost`: a
later call that read fewer tokens than the previous call's input less 128). Between two calls the user message
keeps its first part (request, directory, limits and the earlier turns). It changes only where the new turn and
the new `now` block begin. A match can only end at a message end, though, so none of that first part is reused.

**The prompt text changed after #289 without a version change.** #477 (`254a409`) added lines to the loop's
system prompt after the #289 lock and kept `PROMPT_VERSION = 'scout-4'`. The system block is 2,557 tokens in the
#289 records and 2,670 tokens on main (measured below). This change bumped the version to `scout-5` when measured (`scout-6` on main after merging #368).

## 2. The change (design A only)

- `app/scout/agent.py`: the user message's keys are now `directory`, `limits`, `request`, `turns`, then `now`
  (added per call). Before, they were `request`, `directory`, `limits`, `turns`, `now`. The system prompt was
  already fully fixed. No word of the prompt or the data changed: the first call of each development request had
  the same input token count before and after (for example 4,036 and 4,036 on D01).
  `tests/test_scout.py::AgentLoopTests::test_user_message_puts_fixed_content_first` checks the order, and that
  the text up to `request` is the same in every call of every run.
- `PROMPT_VERSION` went from `scout-4` to `scout-5` when measured; on main it is `scout-6` (after #368's `scout-5`), also in the two sample responses in `docs/scout-demo-api.md`.
- `docs/scout-agent.md`: one paragraph on the order rule.
- **`_shrink` was not changed.**
  - It trims the oldest turns first when the payload passes its byte allowance. A trimmed turn keeps its trimmed
    form in later calls (trimming the same text again gives the same text). So a trim changes the prefix once, at
    the oldest trimmed turn.
  - Today that costs nothing, since nothing after the system prompt is reused.
  - If the run state is ever split into messages, trimming the newest turns first would keep more prefix. It
    would also hide the newest results from the model, which could change answers. That is not clearly safe, so
    it was left as it is.
  - The recovery call after a timeout (#519) also rewrites `limits` and trims harder. It runs at `low` effort,
    and in the one development timeout it read nothing from the cache (0 of 15,621 tokens): a call at another
    reasoning effort does not share the cache.
- **`_bound` in `app/openrouter.py` is unchanged.** It still reserves the whole input allowance at the dearest of
  the input, cached and cache-write rates (USD 2.50 per million). It stays a ceiling whatever the cache does.
- **This change adds no cache across runs.** The only cache it measures is the provider's prompt cache, which
  reuses identical leading prompt text. The existing daily seller catalogue (#303/#305, `var/scout-catalog/`)
  does keep priced rows between runs and supplies search hits as leads. Every offer's price and stock state shown
  to the buyer still comes from a page read in the current run, and no answer or plan is reused.

## 3. Is the fixed text long enough to be cached?

`python eval/cache_share_412.py prefix` estimates each role's fixed leading text: the system prompt plus the output
schema, and for A also the user message's fixed keys. `tiktoken` is not installed in the project environment, so
the script uses characters / 4. The measured column is what calls read from the cache, from the ledger.

| Role | Fixed part | Characters | Tokens, chars/4 | Tokens, measured | At least 1,024 |
|---|---|---:|---:|---:|---|
| A loop | system prompt + schema | 11,374 | 2,844 | **2,670** read by every call but two (2,557 in #289) | yes |
| A loop | system prompt + schema + directory and limits | 15,098 | 3,775 | about 3,960 (derived, see below), never read | yes, but not at a message end |
| C orchestrator: plan | system prompt + schema | 3,258 | 815 | under 810 (the whole plan call averaged 810) | no |
| C orchestrator: review | system prompt + schema | 2,659 | 665 | 0 read in 37 calls | no |
| C search_agent: queries | system prompt + schema | 1,212 | 303 | 0 read in 74 calls (both stages) | no |
| C search_agent: pick | system prompt + schema | 1,018 | 255 | | no |
| C verifier | system prompt + schema | 3,512 | 878 | 0 read in 140 calls | no |

- **A meets the minimum** with its system prompt and schema alone. The characters / 4 rule overstates that
  English text by about 6%, and understates the JSON directory. A first call's whole input was 4,036 tokens, of
  which 2,670 were the system block, so the directory and limits are about 1,290 tokens. That leaves roughly 80
  tokens for the request, the empty turns and `now`. After the reorder, the fixed text therefore runs to about
  3,960 tokens, but everything after the system block sits inside the one user message, where the route cannot
  end a match.
- **No C role meets it.** Every C role's system prompt and schema is under 1,024 tokens, which is why C read
  nothing in #289. C's longer calls (most verifier, search and review calls) were still written whole to the
  cache, at the write price, and never read.

## 4. After: development requests, before vs after

**Method.**
- Requests: D01-D08 in `acceptance/scout/requests/development.json`. No expectations file was read, and no
  evaluation or holdout request was run.
- Versions: before = main at `5b130fd` (`scout-4`); after = this branch's change at `1631efa` (`scout-5`). Each
  ran from its own clean export of its commit (`git archive`), with the same `eval/run_scout.py`.
- Design A only (`--arm A`, listed-price scope, default `RunConfig`: 7 turns, 62 s / 92 s windows).
- Route: the #289 settings exactly. That is `openai/gpt-6.2-sol` at OpenAI through OpenRouter, effort `medium`,
  the locked rates, data collection `deny` and no fallback. It was given through `TECHSCOUT_INFERENCE_CONFIG` as
  a copy of the #289 settings. This laptop's `var/inference.json` (which names `gpt-6.1-sol` at `low` effort) was
  neither used nor changed.
- Order: one pass, interleaved per request, with the first version alternating (D01 before then after, D02 after
  then before, and so on), 10 s apart, on 1 Dec from 17:51 to 18:11 UTC.
  - Why interleaved: both versions send the same system prompt, so they share one provider cache. Running them
    side by side gives both the same cache warmth and the same shop conditions.
  - The very first call (before, D01) found the cache cold and read nothing. That costs the before column USD
    0.006 once.
- Search: `TECHSCOUT_CATALOG_URL` is not set on this laptop, so there was no catalogue snapshot (`catalog.snapshot`:
  failed, "no local catalogue"). Every search asked the same 44 shops:
  - The 30 with a live search (Shopify and WooCommerce) were searched live. One of them, beirutic, was refused by
    its robots.txt in every search.
  - The 14 `html` shops, which are searched only from the catalogue, returned nothing (NO_INDEX) in every search
    of both versions: as_store, compuline, expert_mobile, itpromax, itworks, lebanon_stores, martix, microcity,
    mt_store_xiaomi, primeleb, safa, souq_961, technodel and zaytoun.
  - The after runs D05, D06 and D07 used the run's whole allowance of 220 retailer requests (SafeWeb `run_cap`),
    so some of their later searches lost most live shops (RUN_CAP: 63, 100 and 16 shop failures). No before run
    reached the cap.

  This limits coverage and can change answers and turn counts, not only time. It does not change the cache
  counts.
- Ledger: one shared-ledger buyer job per run. The read and written counts were fetched afterwards into
  [`ledger-dev.json.gz`](ledger-dev.json.gz).

**Per version.**

| Version | Calls | Input tokens | Read | Written | Cached share | Settled USD | Uncertain USD | Net saving USD | Append estimate USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Before, all calls | 26 | 286,594 | 66,750 | 219,766 | 23.3% | 0.6655 | 0 | 0.0169 | 0.2825 |
| Before, first call | 8 | 32,266 | 18,690 | 13,552 | 57.9% | 0.0477 | 0 | 0.0287 | n/a |
| Before, later calls | 18 | 254,328 | 48,060 | 206,214 | 18.9% | 0.6177 | 0 | -0.0118 | 0.2825 |
| After, all calls | 28 (1 unknown) | 311,876 | 69,420 | 242,375 | 22.3% | 0.7226 | 0.29 | 0.0107 | 0.2763 |
| After, first call | 8 | 32,266 | 21,360 | 10,882 | 66.2% | 0.0421 | 0 | 0.0351 | n/a |
| After, later calls | 20 (1 unknown) | 279,610 | 48,060 | 231,493 | 17.2% | 0.6805 | 0.29 | -0.0244 | 0.2763 |

The one unknown call timed out (after, D04, turn 3). Its tokens are unknown and left out of the token columns,
never counted as zero. The ledger keeps its USD 0.29 reservation as uncertain spend. The before first-call share
is lower only because of the cold first call. Apart from that call, every first call in both versions read
66.1-66.5%.

The append estimate (section 5) covers only calls after a run's first call, so it is n/a (not applicable) for
first calls. In the after version it covers 18 of its 20 later calls: the timed-out call and the recovery call
after it have unknown inputs, so the estimate leaves them out.

**Per run.** Seconds are from the run's start. "First call" is the end of the first completed model call and
"final" is the end of the call that wrote the answer.

| Request | Status (before / after) | Calls | Cached share | Settled USD | First call s | Final s |
|---|---|---|---|---|---|---|
| D01 | offers / offers | 2 / 2 | 20.9% / 35.7% | 0.0336 / 0.0326 | 12.7 / 16.2 | 35.6 / 40.5 |
| D02 | offers / offers | 3 / 3 | 34.3% / 29.2% | 0.0525 / 0.0613 | 9.5 / 14.4 | 51.0 / 53.1 |
| D03 | no_match / no_match | 3 / 3 | 25.3% / 26.6% | 0.0662 / 0.0638 | 15.7 / 9.8 | 57.9 / 56.9 |
| D04 | offers / offers | 3 / 4 | 18.9% / 13.7% | 0.1061 / 0.1006 (+0.29 uncertain) | 22.1 / 14.0 | 75.0 / 92.8 |
| D05 | impossible / impossible | 3 / 4 | 24.1% / 20.9% | 0.0804 / 0.1206 | 10.8 / 17.2 | 58.2 / 81.7 |
| D06 | offers / offers | 5 / 4 | 18.6% / 17.4% | 0.1676 / 0.1460 | 12.1 / 11.5 | 85.4 / 73.2 |
| D07 | offers / offers | 4 / 5 | 26.4% / 23.1% | 0.0860 / 0.1267 | 12.0 / 11.7 | 68.1 / 86.4 |
| D08 | offers / offers | 3 / 3 | 25.9% / 26.7% | 0.0731 / 0.0711 | 11.9 / 11.3 | 61.2 / 67.4 |
| **Mean** | | 3.3 / 3.5 | 24.3% / 24.2% | 0.0832 / 0.0903 | 13.4 / 13.3 | 61.6 / 69.0 |
| **Median** | | | 24.7% / 24.8% | 0.0767 / 0.0858 | 12.0 / 12.8 | 59.7 / 70.3 |

The after version took one more turn on D05 and D07 and one fewer on D06. On D04 one of its calls timed out and
was followed by a recovery call. Calls that took the same path cost about the same (for example D07's first three
calls, or D03 and D08). The cost and time differences follow the number of turns and searches, which vary from
run to run: searches per run before and after were 6 and 10 on D05, 7 and 11 on D06, and 6 and 8 on D07, and only
the after runs D05, D06 and D07 reached the 220-request run cap. They are not an effect of caching: every
medium-effort call in both versions read the same 2,670 tokens, except the cold first one. With one run per
request, the data cannot show whether the reorder changed the model's path.

**Per call.** Read and written tokens, from the ledger.

| Request | Call | Before: input | read | written | cached share | USD | After: input | read | written | cached share | USD |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|
| D01 | 1 | 4,036 | 0 | 4,033 | 0.0% | 0.0112 (cold) | 4,036 | 2,670 | 1,363 | 66.2% | 0.0050 |
|  | 2 | 8,736 | 2,670 | 6,063 | 30.6% | 0.0224 | 10,926 | 2,670 | 8,253 | 24.4% | 0.0276 |
| D02 | 1 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0049 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0050 |
|  | 2 | 8,866 | 2,670 | 6,193 | 30.1% | 0.0180 | 10,256 | 2,670 | 7,583 | 26.0% | 0.0225 |
|  | 3 | 10,459 | 2,670 | 7,786 | 25.5% | 0.0297 | 13,125 | 2,670 | 10,452 | 20.3% | 0.0338 |
| D03 | 1 | 4,034 | 2,670 | 1,361 | 66.2% | 0.0051 | 4,034 | 2,670 | 1,361 | 66.2% | 0.0051 |
|  | 2 | 11,647 | 2,670 | 8,974 | 22.9% | 0.0244 | 10,717 | 2,670 | 8,044 | 24.9% | 0.0221 |
|  | 3 | 15,938 | 2,670 | 13,265 | 16.8% | 0.0366 | 15,411 | 2,670 | 12,738 | 17.3% | 0.0367 |
| D04 | 1 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0056 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0059 |
|  | 2 | 19,048 | 2,670 | 16,375 | 14.0% | 0.0456 | 19,396 | 2,670 | 16,723 | 13.8% | 0.0462 |
|  | 3 | 19,269 | 2,670 | 16,596 | 13.9% | 0.0548 | timeout | unknown | unknown | unknown | unknown (0.29 held) |
|  | 4 |  |  |  |  |  | 15,621 | 0 | 15,618 | 0.0% | 0.0486 (recovery, low effort) |
| D05 | 1 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0054 | 4,040 | 2,670 | 1,367 | 66.1% | 0.0055 |
|  | 2 | 12,838 | 2,670 | 10,165 | 20.8% | 0.0278 | 12,909 | 2,670 | 10,236 | 20.7% | 0.0279 |
|  | 3 | 16,423 | 2,670 | 13,750 | 16.3% | 0.0472 | 14,325 | 2,670 | 11,652 | 18.6% | 0.0320 |
|  | 4 |  |  |  |  |  | 19,800 | 2,670 | 17,127 | 13.5% | 0.0552 |
| D06 | 1 | 4,016 | 2,670 | 1,343 | 66.5% | 0.0054 | 4,016 | 2,670 | 1,343 | 66.5% | 0.0054 |
|  | 2 | 12,188 | 2,670 | 9,515 | 21.9% | 0.0270 | 12,785 | 2,670 | 10,112 | 20.9% | 0.0283 |
|  | 3 | 17,338 | 2,670 | 14,665 | 15.4% | 0.0391 | 21,549 | 2,670 | 18,876 | 12.4% | 0.0496 |
|  | 4 | 18,423 | 2,670 | 15,750 | 14.5% | 0.0424 | 23,004 | 2,670 | 20,331 | 11.6% | 0.0627 |
|  | 5 | 19,915 | 2,670 | 17,242 | 13.4% | 0.0537 |  |  |  |  |  |
| D07 | 1 | 4,033 | 2,670 | 1,360 | 66.2% | 0.0051 | 4,033 | 2,670 | 1,360 | 66.2% | 0.0052 |
|  | 2 | 10,307 | 2,670 | 7,634 | 25.9% | 0.0216 | 10,303 | 2,670 | 7,630 | 25.9% | 0.0224 |
|  | 3 | 11,753 | 2,670 | 9,080 | 22.7% | 0.0247 | 11,754 | 2,670 | 9,081 | 22.7% | 0.0250 |
|  | 4 | 14,318 | 2,670 | 11,645 | 18.6% | 0.0345 | 15,718 | 2,670 | 13,045 | 17.0% | 0.0351 |
|  | 5 |  |  |  |  |  | 16,019 | 2,670 | 13,346 | 16.7% | 0.0390 |
| D08 | 1 | 4,027 | 2,670 | 1,354 | 66.3% | 0.0050 | 4,027 | 2,670 | 1,354 | 66.3% | 0.0051 |
|  | 2 | 12,237 | 2,670 | 9,564 | 21.8% | 0.0258 | 11,761 | 2,670 | 9,088 | 22.7% | 0.0247 |
|  | 3 | 14,625 | 2,670 | 11,952 | 18.3% | 0.0423 | 14,231 | 2,670 | 11,558 | 18.8% | 0.0413 |

In every later call, the part of the user message the previous call had already sent was written to the cache
again at USD 2.50 per million instead of read at USD 0.10. With appended messages, most of it would be read.

## 5. What was not measured

- Design C was not reordered or re-run: A was chosen (#308), and no C role's fixed text reaches 1,024 tokens
  (section 3). Its figures are the #289 records only, so C has no before and after figures from development
  requests.
- The 8 development requests ran once per version. That is enough to see the cache counts, which are exact.
  It is not enough to separate small cost or time differences from run-to-run variation: live shop search and the
  model's own path (number of turns, answer length) vary between runs.
- The appended-messages saving (USD 1.51 over the 40 #289 A runs, USD 0.28 over 8 development runs) is an estimate
  from token counts, not a measured run. It assumes each later call reads the previous call's whole prompt less 64
  tokens of `now` block and message framing, and it ignores turns that `_shrink` rewrites. It is an upper bound.
- Explicit cache breakpoints and switching cache writes off were not tried.
- The provider's cache state outside these runs cannot be seen. The first development call found nothing cached:
  the system prompt had changed since #289, and the cache lives about 30 minutes.
- One call timed out after 29.4 s although its limit was 45 s (after, D04, turn 3). That was not investigated
  here. Its reservation is counted as uncertain spend.

## Spend

The 16 development runs settled USD 1.3880 (before 0.6655, after 0.7226). One timed-out call holds USD 0.29 as
uncertain spend in the ledger, so the ledger's total is USD 1.6780, under the USD 3.00 cap for this issue. The
real charge for the timed-out call is unknown and at most the reservation. No run was repeated. Reading the
#289 and development ledger records cost nothing.

## Files and how to reproduce

- [`eval/cache_share_412.py`](../../../eval/cache_share_412.py) has three commands:
  - `fetch`: a read-only ledger extract;
  - `report`: offline tables and JSON;
  - `prefix`: the fixed-text sizes.

  It is tested offline in `tests/test_cache_share_412.py`.
- [`ledger-289.json.gz`](ledger-289.json.gz) and [`ledger-dev.json.gz`](ledger-dev.json.gz): each run's model
  attempts from the ledger, with token counts, cost, status and rates only.
- [`runs/before.jsonl.gz`](runs/before.jsonl.gz) and [`runs/after.jsonl.gz`](runs/after.jsonl.gz): the 16
  development run records. They were scanned for secret values and patterns before writing.
- [`summary.json`](summary.json): the per-role groups and per-run rows for #289, and the groups, runs, calls and
  pairs for the development runs.

```text
python eval/cache_share_412.py report --records 289=acceptance/scout/eval-289/runs/sol62.jsonl.gz --ledger acceptance/scout/caching-412/ledger-289.json.gz
python eval/cache_share_412.py report --calls --records before=acceptance/scout/caching-412/runs/before.jsonl.gz after=acceptance/scout/caching-412/runs/after.jsonl.gz --ledger acceptance/scout/caching-412/ledger-dev.json.gz
python eval/cache_share_412.py prefix
```
