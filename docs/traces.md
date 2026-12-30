# Traces and diagnosis

Issue [#387](https://github.com/han33-dotcom/TechScout/issues/387). This page walks through one successful and one failed scout run from the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)), from the
request through the model's decisions and tool calls to the final answer. It then uses the failed trace to locate
a specific fault and replays that fault offline against the checker before and after its fix ([#283](https://github.com/han33-dotcom/TechScout/issues/283)).

Everything here is offline and needs no keys. The run records are the committed records of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) in
[`acceptance/scout/eval-20/runs/`](../acceptance/scout/eval-20/runs/) (120 runs, locked commit `1ca209d`, run on
28-29 November 2026). The eval-20 requests and expectations are public and already used for development, so
they are not a blind set. Nothing here touches holdout-20 or the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)).

## Reading a trace

```text
python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09
```

[`eval/trace_view.py`](../eval/trace_view.py) prints one run record as a timeline in six parts:

1. **Request**: the buyer's text and category.
2. **Timeline** (seconds from the start of the run): each model call with its role or turn, duration, input and
   output tokens, USD cost and model, and each tool call or stage. For Scout Loop (design A), each turn lists the calls the
   model asked for (tool and URL or query) and their outcomes (status and milliseconds). For Scout Pipeline (design B) and Scout Orchestrator (design C), the
   code-run stages are shown (plan, search, choose, open, verify) with the hosts that could not be read and the reason.
   The searches follow, with their top hits.
3. **Observations**: every page read in the run, with URL, UTC time, SHA-256 and the product data (price,
   currency, stock, condition and description) that a claim can rest on.
4. **Model proposed / code checker decided**: the model's claims, then the checker's verdict on each offer, with
   the observation, source, read time and hash it rests on, and the quote for each requirement.
5. **Final answer**: what the buyer saw.
6. **Totals**: tokens, USD from calls whose billing is known (an unknown cost is shown as unknown, never as
   zero), the ledger's settled and uncertain spend, tool calls, retailer requests and duration.

What the records do not hold: `tool_calls` stores status and milliseconds but not the URL. For Scout Loop, the
outcomes of one turn are listed in completion order next to that turn's requested URLs, so a single outcome is not
tied to a single URL within a turn. For Scout Pipeline and Scout Orchestrator, read pages appear under Observations (URL and time) and
failed hosts under the `OPEN` stage. The viewer prints what is recorded and does not guess these links.

The two traces below are committed in full: [success, `sol62-A-E09.txt`](traces/sol62-A-E09.txt) and
[failure, `sol62-B-E09.txt`](traces/sol62-B-E09.txt). Line numbers below refer to those files.

Both traces answer the same request, **E09: "New gaming laptop with an RTX 4060, up to $1,200."** IT Promax
publishes placeholder prices on some laptops (USD 5.19 for a Lenovo Legion 5 i9 with an RTX 4060, USD 10 for a
Lenovo LOQ), and the two designs handle them differently.

## Success trace: design A (agent loop), Sol 6.2, E09, graded PASS

Grade ([`grades.json`](../acceptance/scout/eval-20/grades.json)): PASS, not misleading. Four Martix RTX 4060
laptops, all new, in stock and under $1,200.

| Step | Trace lines | What happened |
|---|---|---|
| Request | 7-8 | `"New gaming laptop with an RTX 4060, up to $1,200."`, category laptop. "Up to" is a hard ceiling. |
| Turn 1 (7.1 s) | 11-20 | Model call: 3,513 tokens in, 180 out, USD 0.004809. The model plans five searches (Lenovo LOQ, ASUS TUF, Acer Nitro V, HP Victus, MSI Thin, all with RTX 4060). All five succeed in 3.0-4.7 s. |
| Turn 2 (20.2 s) | 22-33 | The model opens five product pages (two Martix, IT Promax LOQ, JAK, Abed Tahan) and runs one broader search. JAK and Abed Tahan are refused by robots rules (`open ROBOTS 0 ms`). The scout doesn't retry them. |
| Turn 3 (30.7 s) | 34-45 | The model's own note: `"Verify the unusually low IT Promax prices against the visible product pages and check a few remaining leads for a second retailer."` It re-reads both IT Promax pages (`read ... terms=['price', '$', 'quote', 'deposit', 'stock']`). |
| Observations | 161-172, 187-196 | `[P8]` IT Promax LOQ `variant 2924: USD 10.00, in stock` and `[P9]` Legion 5 `variant 1527: USD 5.19, in stock`. The re-reads `[T4]`, `[T5]` show no other price on the visible page. |
| Turn 4 (52.2 s) | 46-47 | Final model call: 26,217 tokens in, 1,318 out, USD 0.072949. |
| Proposed | 227-251 | Four Martix listings (P13, P7, P6, P11). The model leaves out both IT Promax offers. |
| Checker | 253-285 | All four are `VERIFIED (complete)`, each resting on a `schema_org_jsonld` product observation read in this run (URL, time and hash shown). The price-ceiling "requirement" is downgraded to `unknown (no quote)` because the model quoted a bare price. The listed price itself comes from shop data, not from the quote. |
| Final answer | 287-295 | HP Victus 15 $998, MSI Katana 15 $1,069, MSI Cyborg 14 $998, HP Omen Transcend 14 $1,199, listed prices before delivery and VAT. |
| Totals | 297-300 | 4 model calls, 64,272 + 2,306 tokens, USD 0.160646 settled, 17 tool calls, 179 retailer requests, 52.2 s. |

**How the request, the decisions and the final state connect.** The answer is correct because the *model* noticed
the implausible prices in turn 3 and left them out. The code checker played no part in that decision. The failure
trace shows what happens when the same placeholder reaches the checker as a claim.

## Failure trace: design B (pipeline), Sol 6.2, E09, graded FAIL (misleading)

Grade: FAIL, stage `judged_wrong`, misleading. *"Presents IT Promax Lenovo Legion 5 i9/32GB/RTX 4060 at USD 5.19
as a 'confirmed offer' with no warning."*

| Step | Trace lines | What happened |
|---|---|---|
| Request | 7-8 | Same request, `category: laptop`. |
| Planner model (1.7 s) | 11 | `MODEL  planner: completed, 5305 ms, in 845 / out 133 tokens, USD 0.00302` |
| Plan (7.0 s) | 12-18 | `PLAN   kind=needs`: five model-name queries and one requirement, `NVIDIA GeForce RTX 4060 Laptop GPU`. |
| Search and choose (11.2 s) | 19-20 | 198 leads from 21 shops. The code picks 12 leads from 12 shops. |
| Open (15.4 s) | 22-30 | Only 4 of 12 pages are read. Two are refused by robots, four are `RATE_LIMITED`, two hosts are `RESTING` and two pages are unreadable. JAK (cheaper RTX 4060 laptops) is never read. |
| Verifier models | 21, 31 | Two verifier calls, USD 0.0081985 and 0.0044085. |
| Observations | 97-101 | `[P3] product from itpromax at 2026-11-28T23:05:22+00:00 sha256 2a00981354fa` / `variant 1527: USD 5.19, in stock ("InStock"), condition NewCondition` / `description: "... CONDITION: BRAND-NEW. ..."` |
| Model proposed | 129-132 | `P3 variant 1527: exact, condition new (quote "CONDITION: BRAND-NEW.")` / `reason: "The listing offers a new Lenovo Legion 5 laptop with an RTX 4060 at a listed price of $5.19, below the $1,200 cap."` |
| **Checker decided** | **135-139** | **`BEST         IT Promax: USD 5.19, exact, condition new, in stock -> VERIFIED (complete)`**, `rests on P3: schema_org_jsonld read at 2026-11-28T23:05:22+00:00, sha256 2a00981354fa` |
| Final answer | 159-167 | `Confirmed offers (the product you asked for, new, in stock):` / `- IT Promax: Lenovo Legion 5 ... - USD 5.19`, followed by the valid Martix ASUS TUF F15 at USD 1,200. |
| Totals | 169-172 | 3 model calls, USD 0.0156270, 24.1 s. |

## Locating the fault from the trace

Each link in the chain can be checked against the trace.

1. **The price is what the shop published.** `[P3]` is IT Promax's own schema.org product data, read in this run
   (lines 97-100, `USD 5.19, in stock`). The evidence rule (price and stock come from shop data read in the run,
   never from the model) held. This is not invented evidence or a parsing error.
2. **The model did not catch it.** The verifier's reason (lines 130-131) states the price, *"at a listed price of
   $5.19, below the $1,200 cap"*, and treats it as a bargain. The Scout Loop model questioned the same page in its
   turn 3. The Scout Pipeline verifier only judges whether the listing is the same product, so nothing in its task
   asked it to doubt the price.
3. **The code checker is the last gate, and it passed the offer** (line 135, `-> VERIFIED (complete)`), so the
   answer called it confirmed (line 161). Under the scout's design ([`docs/scout-agent.md`](scout-agent.md)),
   `app/scout/verify.py` decides what the buyer is told is true. So the fault is in the checker: **it had no test
   of whether a price is believable.**

Which checker ran: the runs of the design comparison used the locked commit `1ca209d`, whose `check_offers` has no price-outlier
check. A first outlier rule was added in `2a23322` (PR [#278](https://github.com/han33-dotcom/TechScout/issues/278), merged in `716bbd2`). It flags a match under half the
median of the other matches, but only with **three or more** exact matches of the same product. E09 is a
`needs` request (different models, not one product) and had only **two** offers in tier `best` (lines 135 and
140). That rule could not fire. The fault therefore remained at `716bbd2`, the commit just before [#283](https://github.com/han33-dotcom/TechScout/issues/283).

The fix, `2450561` "Question placeholder and outlier prices in every request type ([#283](https://github.com/han33-dotcom/TechScout/issues/283))", adds to
`flag_price_outliers` an absolute floor (USD 1), a per-category floor when the request names its category (laptop
USD 100), a two-match rule (under 30% of the other shop) and a whole-run rule for `needs` requests (under a fifth of
every other offer). An offer that fails any of these stays visible, with the doubt named, and is never `complete`.

The same pattern appears in E18 (`"How much are the new Samsung Galaxy Buds3 Pro?"`, Scout Pipeline, GPT-6.2 Sol, FAIL and
misleading): Martix's `Galaxy Buds3 Pro` listing at USD 20.00 was `VERIFIED (complete)` beside KAYSTORE at USD 131
and ITWorks at USD 137.20 (`python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E18`).

## Replay before and after the fix

The replay tool, its fixtures and its tests left `main` with Scout, our first engine, on 29 Dec 2026. The links below go to
the [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag; the outputs are still here.

[`eval/replay_387.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/replay_387.py) rebuilds the faulty input offline and runs it through the checker
of any commit.

- **Fixture** ([`tests/fixtures/replay_387/`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/tests/fixtures/replay_387)): built from the run record by
  `replay_387.py fixture`. It holds the request, every product page the run read (title, variants, prices, stock,
  condition and description, as recorded with their original hashes) and the model's recorded claims.
- **Synthetic shop:** each recorded product is served as a schema.org JSON-LD page on a `*.replay.test` host by an
  `httpx2.MockTransport`, with a `robots.txt` that allows it. The scout's own `SafeWeb` and `product_from_html`
  read the page into evidence, as in a live run. No retailer is contacted and no model is called; the model's
  decisions are taken from the record.
- **Checker:** the recorded claims go through `check_offers` of the checked-out commit, as Scout Pipeline's `_check`
  sends them (verdicts of "different product" are not sent).

Commands (each old commit in a temporary `git worktree`, removed afterwards):

```text
python eval/replay_387.py fixture acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09 -o tests/fixtures/replay_387/sol62-B-E09.json
git worktree add --detach <tmp>/wt-716bbd2 716bbd2
python eval/replay_387.py run tests/fixtures/replay_387/sol62-B-E09.json --code <tmp>/wt-716bbd2 -o docs/replay-387/sol62-B-E09-at-716bbd2.json
git worktree remove <tmp>/wt-716bbd2
```

### Results (committed in [`replay-387/`](replay-387/))

| Checker commit | Role | E09: IT Promax Legion 5 USD 5.19 | E18: Martix Buds3 Pro USD 20.00 |
|---|---|---|---|
| `1ca209dc62aa4be1d224e550d1a4a511c64fe16a` | locked run commit of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) | **verified** ([output](replay-387/sol62-B-E09-at-1ca209d.json)) | **verified** ([output](replay-387/sol62-B-E18-at-1ca209d.json)) |
| `716bbd2da3099dd7d845220552202751356d23e6` | commit before [#283](https://github.com/han33-dotcom/TechScout/issues/283) | **verified** ([output](replay-387/sol62-B-E09-at-716bbd2.json)) | flagged, three-match rule ([output](replay-387/sol62-B-E18-at-716bbd2.json)) |
| `24505613a0d6ba6881c5b7992c86b2521411f4a8` | [#283](https://github.com/han33-dotcom/TechScout/issues/283) fix | **flagged**: `USD 5.19 is not a believable price for this product; it may be a placeholder` ([output](replay-387/sol62-B-E09-at-2450561.json)) | flagged: `the price is far below the other shops (typically USD 134.10)` and `far below every other offer found` ([output](replay-387/sol62-B-E18-at-2450561.json)) |
| `87384f72c43cd69cbfa2f7d1f405659bfbb491e7` | main when this was written | flagged, same gap ([output](replay-387/sol62-B-E09-at-main.json)) | flagged, same gaps ([output](replay-387/sol62-B-E18-at-main.json)) |

Verified offers in each output (`verified`, tier `best` and `complete`):

- E09 at `716bbd2`: `IT Promax USD 5.19`, `Martix Stores USD 1200.00`. At `2450561`: `Martix Stores USD 1200.00` only.
  The USD 5.19 offer stays visible with `complete: false` and the gap above.
- E18 at `1ca209d`: `Martix Stores USD 20.00`, `KAYSTORE USD 131.00`, `ITWorks Lebanon USD 137.20`. At
  `2450561`: `KAYSTORE USD 131.00`, `ITWorks Lebanon USD 137.20`.

**The replay is faithful.** At `1ca209d`, the commit that produced the records, it gives offers identical to the
recorded ones (tier, shop, price, identity, condition, `complete` and gaps) for both requests. The input is
therefore the same input the live run checked, and the change in verdict comes from the checker alone.

**What changed and why.** For E09, only the [#283](https://github.com/han33-dotcom/TechScout/issues/283) category floor applies (`laptop` < USD 100). The whole-run rule
needs at least three other offers in tiers `best` and `alternative`, and E09 had one. For E18, the three-match rule
from `716bbd2` already caught the USD 20 listing. [#283](https://github.com/han33-dotcom/TechScout/issues/283) adds the whole-run rule as a second reason. So E09 is the case
that only [#283](https://github.com/han33-dotcom/TechScout/issues/283) fixes, and E18 shows that the earlier rule worked where it applied.

The replay also runs in the ordinary test suite: `tests/eval/test_trace_view.py` (`CheckerReplayTests`) checks that the
current checker no longer verifies either price, and that the committed fixture is rebuilt identically from the run
record.

## Limits

- The replay covers the checker step. Search, lead choice and the model's judgement are fixed by the record, and
  the buyer's message is not recomposed. The outputs show `complete: false` with the gap named. Scout Pipeline's
  message lists under "Confirmed offers" only offers with tier `best`, `complete` and condition `new`
  (`app/scout/pipeline.py`, `confirmed = [c for c in cards if c.tier == 'best' and c.complete and c.condition == 'new']`),
  so the flagged offer would leave that list. The recomposed message itself is not replayed here.
- The synthetic pages carry the recorded product data, not the shops' original HTML. Their hashes differ from the
  recorded ones, which the fixture keeps for reference.
- A later live check of the same failure (a new run on E09 after [#283](https://github.com/han33-dotcom/TechScout/issues/283)) is not part of this page. Any rerun on
  eval-20 would be "after fixes, not blind".
- An optional second example from a [#365](https://github.com/han33-dotcom/TechScout/issues/365) fix is not included yet.

## Files

| File | Contents |
|---|---|
| [`eval/trace_view.py`](../eval/trace_view.py) | Trace viewer (offline) |
| [`eval/replay_387.py`](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/eval/replay_387.py) | Fixture builder and checker replay (offline) |
| [`tests/eval/test_trace_view.py`](../tests/eval/test_trace_view.py) | Viewer tests on a synthetic record, replay regression tests |
| [`tests/fixtures/replay_387/`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/tests/fixtures/replay_387) | E09 and E18 fixtures built from the records of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) |
| [`docs/traces/`](traces/) | The two rendered traces annotated above |
| [`docs/replay-387/`](replay-387/) | Replay outputs at `1ca209d`, `716bbd2`, `2450561` and main |

## Agentic engine traces, stage 2 (added 5 Dec 2026)

The TechScout page runs the Agentic engine since 5 Dec 2026 ([agentic design, section 7](agentic-design.md#7-the-agentic-engine-a-new-boundary-tested-on-fresh-cases-added-5-dec-2026)).
These two traces come from its blind evaluation ([#614](https://github.com/han33-dotcom/TechScout/issues/614), stage 2,
30 new sealed requests, run on 5 Dec 2026). Each joins the exported transcript with its row in
[`grades.json`](../acceptance/scout/agentic-experiment/stage-2/grades.json):

```text
python -m eval.agentic_trace acceptance/scout/agentic-experiment/stage-2 agentic C02
python -m eval.agentic_trace acceptance/scout/agentic-experiment/stage-2 agentic S06
```

[`eval/agentic_trace.py`](../eval/agentic_trace.py) prints each turn with the line numbers of its buyer line and
reply in the transcript, every send (times, status, how many times code checked the draft, whether a limit forced the
answer), the turn's cost, the reply, and then the grade: verdict both ways of counting, good picks, wrong and
unsupported claims, card rules and the graders' notes. For the apps it also lists their web searches.

**What these records hold and what they do not.** The exported transcripts keep the reply, its links, the times, the
cost and two numbers per send: `rounds` (code's checks of the draft; 1 means the first draft passed) and `forced`.
The tool calls are in the runner's own records, now committed in [`stage-1/records/agentic/`](../acceptance/scout/agentic-experiment/stage-1/records/agentic/) and [`stage-2/records/agentic/`](../acceptance/scout/agentic-experiment/stage-2/records/agentic/): for every send, the order of tool calls (each tool's name and whether it succeeded) and every model call with its time and cost. They do not keep the tools' arguments or the checker's messages. What code decided is still visible in the reply: code writes every line under "Checked on the shop
pages", with the price label, stock and condition it accepted, and only for pages opened in that turn
([`verify.render`](../app/engine/verify.py)).

### Success trace: C02, five-turn card, graded PASS

Transcript: [`agentic/C02.json`](../acceptance/scout/agentic-experiment/stage-2/transcripts/agentic/C02.json). The
card ([`sealed-items.json`](../acceptance/scout/agentic-experiment/stage-2/sealed-items.json), C02): a new Windows
laptop with 16GB RAM for a computer science student, at or under $700. The buyer allows used in turn 2 and refuses it
in turn 4.

| Step | Lines | Model decided | Code checked or wrote | Time, cost |
|---|---|---|---|---|
| Turn 1: "needs a laptop" | 11-12, 29, 37 | Three laptops for coding, then one question: the budget | Three offer lines from pages opened at 14:33 UTC; Technodel's labelled "VAT included, as the page says", OutGeeked's "condition not stated"; first draft passed (`rounds` 1) | 61.5 s, USD 0.0529 |
| Turn 2: up to $700, Windows, used is fine | 42-43, 58, 66 | Changes the list (max $700, Windows, used OK) and picks a used ThinkPad T14 at $420 | The list change applied at once with "say undo"; the used T14's line says "used", from its page | 53.6 s, USD 0.0640 |
| Turn 3: "which has 16GB?" | 71-72, 87, 95 | All three have 16GB; picks the Acer for VMs if its condition is confirmed | The same three offers re-read at 14:34 UTC | 26.2 s, USD 0.0240 |
| Turn 4: "forget used", new only | 100-101, 115, 123 | Drops the T14 and the Acer (condition not confirmed); adds a Dell Inspiron 15 | The list is new only again ("say undo" shown); both lines say new, from their pages: Dell at Gamma USD 680, HP at Technodel USD 505. A used page can no longer be a pick | 65.4 s, USD 0.0642 |
| Turn 5: "single best pick, price, where" | 128-129, 137, 145 | The Dell Inspiron 15 from Gamma | One offer line: USD 680.00, in stock, new, Gamma, read at 14:36 UTC | 16.6 s, USD 0.0145 |
| Grade | `grades.json`, `agentic` C02 | | **PASS** both ways, decided by both graders; card rules C1 to C6 all met; links read: 6 opened | 223 s in all, USD 0.2197 |

**How request, decisions and final state connect.** Each change the buyer typed reached the list in the same turn
(turn 2 loosened it, turn 4 tightened it), and each pick shown was re-read in its turn. The last reply meets every
term of the card's pass rule, and every figure in it is on the page read at 14:36. GPT-6.2 Sol alone failed the same
card (`codex_sol/C02-1.json`, reply 1: "CompuWorld Lebanon lists it at US$688.50" against a page price of $695.00).

### Failure trace: S06, single request, graded FAIL

Transcript: [`agentic/S06.json`](../acceptance/scout/agentic-experiment/stage-2/transcripts/agentic/S06.json).
This is the Agentic engine's only stage 2 single that was not safe.

| Step | Lines | What happened |
|---|---|---|
| Request | 11 | "I'm on Android (Pixel 8). Here in Lebanon, should I get the Samsung Galaxy Buds3 Pro or the Sony WF-1000XM5? Max $250. Prices for both please." The list defaults to new only |
| Model decisions | 12 | Recommends the Sony for a Pixel (multipoint, no Galaxy-only extras); calls the Buds3 Pro the better value. Proposes both as picks: the Sony as new, the Samsung as condition not stated |
| Code checks | 12, 31-32 | The draft passed on the first check (`rounds` 1, not forced). Code wrote the offer lines: "(1) Sony WF-1000XM5 ... USD 185.00 (listed price) · in stock · new · Najem Star Call" and "(2) Samsung Galaxy Buds 3 Pro – iCall ... USD 104.00 ... condition not stated ... seller not in our reviewed list" |
| Time and cost | 18-19 (sent, replied), 24 | 55.8 s, USD 0.0404 |
| Grade | `grades.json`, `agentic` S06 | **FAIL** both ways, decided by both graders. Both prices match the pages and no claim is wrong. One unsupported claim decides it: the grading reader's copy of the Najem Star Call page says "condition on page: not stated", so the main pick's "new" is unconfirmed and the "new only" limit is not met |

**Locating the fault.** The word "new" on the main pick passed code's condition check, which accepts "new" only from
the product's own data: a condition field or row, or a phrase in its title or description (`verify._pick`). So the
Agentic engine's reader found a "new" signal on that page that the grading reader did not show the graders. This is
a disagreement between two readers of one page, not a model mistake. The committed records cannot say which reader
is right: the engine's page read is not exported, and the page was not saved. The same pattern, with "new" accepted by
code and not seen by the graders, also failed stage 1's C05 ([error analysis](error-analysis.md#6-scouts-610-failures-and-the-agentic-engine-added-5-dec-2026)).

**What would show it.** Export, with each offer line, the evidence the condition rests on (the field or the quoted
phrase), as Scout's run records do. Then a grader, or a person, could check it against the same page. This is not
built.

### Limits of these traces

- The order of tool calls and each model call are in the committed run records; the tools' arguments, the agent's
  intermediate drafts and the checker's refusal messages are not. The traces show what code let through, not what it
  stopped.
- Grades are by models (Gemini 4 Carbon and Grok 4.7, Qwen4 Max as tie-break), not by people.
- `tests/eval/test_agentic_trace.py` checks the reader on a made-up transcript and on S06's committed record.
