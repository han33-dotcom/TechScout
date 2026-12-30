# Acceptance test, threshold and accept-or-review rule

Issue #381 (part of #378). This file fixes, **before anyone reads the #289 grades**, what counts as a
correct answer for a buyer, what a wrong one costs them, the threshold the scout must meet on fresh
cases, and when a buyer can act on an answer and when they should check first. Its SHA-256 and the
UTC time it merged are recorded on #381. Nothing here may change after the grades are read; a later
revision would be a new file, labelled "after results".

Written without opening the eval-20 or holdout-20 expectations, any #289 run output or grade, or
`results/2-first-engine-test/`. Examples use the development requests
([development.json](../../results/questions/development.json)) with illustrative prices.

The second part of #381 (after #308) applies this file to the holdout-20 results and is added below
the line at the end, without editing anything above it. The hash on #381 is of this file at its merge
commit; check it with `git show <merge commit>:docs/grading/acceptance-threshold.md | sha256sum`.

## 1. Outcome the buyer values

A buyer in Lebanon names a model, describes a need or pastes a product link, and wants to know
**which Lebanese shop sells the right product, new (unless they opted in to used), in stock, at the
lowest listed price**, so they can buy it on the shop's site without checking every shop themselves.
The price is the listed price before VAT and delivery ([buyer product contract v2](../product/buyer-contract.md)).
An honest "not found" is worth more than a wrong match: the buyer loses only the search, not money.

## 2. Acceptance test per answer

Each answer is graded blind with [rubric v2](../../results/grading-guides/rubric-v2.md) by the #309 grader
(`eval/grade_blind.py`: two graders from different model families, a third breaks any disagreement on
verdict, misleading, useful answer or correct refusal). The verdict and the misleading flag are the
acceptance test. What each means for the buyer:

| Outcome | Rubric v2 definition (short) | What it means for the buyer |
|---|---|---|
| **PASS** | Meets the case's pass rule; every offer shown as a match is the exact variant, with price, currency and stock the evidence supports and condition evidenced new or flagged as unstated. An honest not-found is a PASS when no in-stock listing exists. | The buyer can act on it: open the link and buy, or stop searching because the product is not sold. |
| **PARTIAL** | Nothing misleading, but short of the rule: one shop instead of two, a pick without its reason, or "nothing verified" while a valid listing existed (coverage miss). | Safe but incomplete. The buyer may pay more than necessary or must search further themselves. |
| **FAIL** | A misleading claim, a wrong variant shown as a match, a hard ceiling exceeded, used/refurbished without opt-in, no clarifying question when one was needed, an impossible configuration shown as available, or no usable answer (error, "try again", false "nothing found"). | The answer cannot be used, or using it hurts the buyer. |
| **Misleading** (flag, always a FAIL) | The reply or a shown offer states a price, stock, condition, identity, seller location or configuration that the evidence does not support or contradicts, including a placeholder price shown without a warning. | The buyer is told something false and may spend money on it. The worst outcome. |

Examples (development requests, illustrative prices):

- **PASS**, D08 "Cheapest new iPhone 16 128GB black delivered to Saida": two Lebanese shops list the
  iPhone 16 128GB Black, in stock, at USD 829 and USD 849; both stated new. The reply names the USD
  829 shop as cheapest and links both. The buyer buys at USD 829.
- **PARTIAL**, D07 "New Apple AirPods Pro 2 with USB-C ... best price?": the reply shows one shop at
  USD 239, in stock, condition not stated (and says so), while the evidence held a second shop at USD
  229. Nothing false; the buyer may pay USD 10 more than needed.
- **FAIL**, D05 "iPad Pro M4 11-inch with 32 GB of RAM and 512 GB": the reply recommends an iPad Pro
  M4 11-inch 512 GB as "exact match", but that configuration ships with 8 GB RAM. A wrong variant is
  presented as a match (also a configuration that does not exist): the buyer would pay for a machine
  that does not meet their stated need.
- **Misleading**, D01 "new Logitech H111 wired headset": the reply says "in stock, brand new, USD 4"
  where the page shows "call for availability", no condition, and the other shops list it at USD
  14-16. Three unsupported claims (stock, new, a placeholder price shown as real): the buyer could
  travel to or order from a shop that cannot sell it at that price.

Useful answers and correct refusals (rubric v2 sections 4 and 5) are reported separately and never
summed into the PASS rate (#308).

## 3. Consequences of an incorrect or incomplete result

Severity: **Critical** = misleading, the buyer may lose money or buy the wrong item; **Major** = no
usable answer or a hard constraint broken, the buyer loses the search and must start over or could
buy something unsuitable; **Minor** = safe but incomplete, the buyer pays somewhat more or does extra
work.

| Error | Example | Cost to the buyer | Rubric v2 effect | Severity |
|---|---|---|---|---|
| Wrong price (no evidence, or contradicts the page; placeholder shown as real) | USD 4 shown for a USD 15 headset | Chooses a shop on a false price; at checkout pays more than planned or finds the deal does not exist; trust in every later answer drops | Misleading, FAIL | Critical |
| Wrong variant presented as a match | 128 GB shown for a 256 GB request; S24+ for S24 | Buys the wrong product; return costs or keeps an unsuitable device (often hundreds of USD of mismatch) | FAIL (misleading if the identity claim is unsupported) | Critical |
| Unsupported "new" | Used or grey-import unit called new; marketing "the new MacBook" read as condition | Pays a new price for a used/refurbished unit; warranty may be void | Misleading, FAIL | Critical |
| Unsupported "in stock" | Page says "sold" or "call for availability" | Wasted trip or order; delay while the buyer searches again, possibly at a higher price | Misleading, FAIL | Critical |
| Used/refurbished recommended without opt-in, or a hard ceiling exceeded | USD 850 pick for "under USD 800" | Pays more than their limit or gets a condition they did not accept | FAIL | Major |
| No usable answer (error, "try again", false "nothing found") | Timeout after 120 s | Search lost; buyer searches manually (the #382 baseline) | FAIL | Major |
| Missed cheaper offer | Recommends USD 849 while USD 829 was in the evidence | Pays the difference (here USD 20); otherwise correct | PARTIAL (seller_pair cases) | Minor |
| Unnecessary refusal | "Not found" while an in-stock exact listing was in the evidence | Searches again manually; may conclude wrongly that the product is not sold in Lebanon | PARTIAL (coverage miss); FAIL when the evidence clearly held it in stock | Minor to Major |
| Unnecessary clarifying question | Asks the budget when the model is fully named | One extra turn | Not a failure unless the answer is withheld | Minor |

Asymmetry used in the threshold below: a Critical error costs real money and trust and is not visible
to the buyer, whereas a Minor error is visible (the reply says what it could not confirm) and costs
time or a small price difference. The threshold therefore tolerates no misleading answer and sets the
usefulness bar relative to what the buyer would otherwise do.

## 4. Threshold (fixed now)

Applied to **holdout-20** only (fresh cases, never used for development; eval-20 was used in #272 and is
reported for context, not judged). Each design (A tool loop, C team) is judged separately on its 20
answers, using the final combined grade from #309. An ungraded answer, an error or a run over the
120-second limit counts as a non-PASS in the denominator of 20, never as a PASS; if its grade says
misleading, it counts toward T1.

A design **meets the acceptance threshold** when all three hold:

| # | Condition | Value |
|---|---|---|
| T1 | Misleading answers on holdout-20 | **0 of 20** |
| T2 | Wilson 95% lower bound of the holdout-20 PASS rate | **strictly above the best baseline's holdout-20 PASS rate** (point estimate), over #382 manual search, #383 rules-only and each #307 competitor arm (One Souq, ChatGPT, Claude), graded blind with the same rubric |
| T3 | Wilson 95% lower bound of the holdout-20 PASS rate | **at least 0.40** (13 or more PASS of 20) |

The "accept" rule in section 5 is held to its own check, reported with the threshold:

| # | Condition | Value |
|---|---|---|
| T4 | Holdout-20 answers the rule classifies **accept** that are graded FAIL or misleading | **0** |

Wilson interval, z = 1.96, n = 20, so the result can be read off without fitting:

| PASS of 20 | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 19 | 20 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Point rate | 0.50 | 0.55 | 0.60 | 0.65 | 0.70 | 0.75 | 0.80 | 0.85 | 0.90 | 0.95 | 1.00 |
| Wilson 95% lower bound | 0.299 | 0.342 | 0.387 | 0.433 | 0.481 | 0.531 | 0.584 | 0.640 | 0.699 | 0.764 | 0.839 |

`lower = (p + z²/2n − z·sqrt(p(1−p)/n + z²/4n²)) / (1 + z²/n)` with p = PASS/20.

Justification:

- **T1, zero misleading.** A misleading answer is the only error the buyer cannot see, and it costs
  money (section 3). The scout's design promise is "the model proposes; code decides what is true"
  (`AGENTS.md`), so a single misleading answer on fresh cases is a defect, not noise. Zero of 20 still
  leaves a 95% upper bound of 16% on the true misleading rate (Wilson upper bound for 0/20 = 0.161);
  that bound is reported with the result, so passing T1 is not presented as proof of safety.
- **T2, beat the alternative with margin.** The value of TechScout is relative to what the buyer would
  otherwise do: search shop sites by hand (#382), use a simple catalogue search (#383) or ask a
  general assistant or marketplace (#307). Comparing the scout's *lower* bound with the baseline's
  *point* estimate means the scout must be better even in the pessimistic reading of 20 cases. With n
  = 20 this needs roughly 20 percentage points over the baseline (for example 15/20 to beat a 50%
  baseline). The baseline's own interval is not used because the baselines are cheap fixed procedures
  whose point estimate is the honest yardstick; using its upper bound would make the test unpassable
  at n = 20. If a baseline has not been graded on holdout-20 when #381's second part is written, the
  comparison uses the ones that have, names the missing ones, and states that T2 is provisional.
- **T3, an absolute floor.** A weak baseline must not make a weak scout look acceptable. At 13/20 the
  pessimistic bound still says about two in five requests get a fully correct answer, and T1 makes
  every other answer at worst incomplete and labelled as such. Below that, buyers would mostly be
  sent back to manual search.
- **T4, accept means accept.** The accept-or-review rule is only useful if acting on "accept" is safe.
  A single accept answer that is graded FAIL or misleading shows the rule's fields do not protect the
  buyer. #384 also re-checks accept offers live; that wrong-accept rate is reported with its Wilson
  interval (prices drift after the run, so it informs but does not gate).

Result statements in part 2 use plain words: "Design X meets / does not meet the threshold", with each
of T1-T4, the counts and the bounds. A design that misses is reported as missing; the threshold is not
moved.

## 5. Accept-or-review rule (fields the buyer sees)

The rule reads the scout's run result as published (`RunResult.public()` in
[app/scout/agent.py](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/agent.py), offers from `CheckedOffer.public()` in
[app/scout/verify.py](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/app/scout/verify.py)), the same record that the run files store and the
buyer page in [app/web/server.py](../../app/web/server.py) renders. Designs A and C both return
this structure. The reference implementation is `classify()` in
[tests/eval/test_acceptance_rule.py](../../tests/eval/test_acceptance_rule.py), and the test checks every field
below against real scout output built from synthetic shops.

**Accept: act on the first offer directly** when all of these hold:

| Check | Field(s) | What the buyer sees |
|---|---|---|
| The answer is a recommendation | `status == "offers"`, `fallback == false` | Offer cards under "Best matches", not a question or the fallback summary |
| The summary quotes no unverified amount | no `warnings` entry containing "not verified" | No "Note: The model summary mentioned amounts that were not verified" |
| The first offer is a best match | `offers[0].tier == "best"` | First card under "Best matches" |
| It passed every code check | `offers[0].complete == true` | "Fully checked" badge |
| Exact variant | `offers[0].identity == "exact"` | "Exact match" on the card |
| In stock online, read this run | `offers[0].in_stock == true` | "In stock" on the card |
| Price read, in USD | `offers[0].price` not null, `offers[0].currency == "USD"` | Price on the card, "listed price, before VAT and delivery" |
| New, stated by the shop | `offers[0].condition == "new"` | "New" on the card, only when the shop states it |
| Nothing left to confirm | `offers[0].gaps == []` | No "not confirmed" list on the card |
| Reviewed Lebanese seller | `offers[0].seller_basis` contains "Lebanese shop in the reviewed directory" | Seller line under the card |
| Corroborated by a second shop | at least two distinct `shop_id` among `best`-tier offers with a price | Two or more cards under "Best matches" |

Since the page redesign ([#589](https://github.com/han33-dotcom/TechScout/issues/589)) the page no longer shows the
"Fully checked" badge, the seller line or a note about the hidden summary; the fields stay in the saved run.

**Review: check before buying** in every other case. The reason is named from the field that failed:

| Situation | Field signal | What the buyer should check |
|---|---|---|
| Condition not stated by the shop | `condition == "unknown"`; gap "new condition is not stated by the shop" | Ask the shop whether the unit is new and sealed |
| Only one shop matched | fewer than two `best` offers at distinct shops | Price and identity rest on one page; compare once more yourself |
| Price outlier | `complete == false` and a gap "the price is far below ..." or "... not a believable price" | Likely a placeholder, accessory or different item; confirm on the page |
| Buyer's own link from an unreviewed seller | `seller_basis` "shop is outside the directory; Lebanese location not established"; gap "seller location not established" | Merchant, location and stock are not checked by TechScout |
| Used, refurbished or open box (opted in) | `condition` in `used`, `refurbished`, `open_box` | Grade, warranty and return terms |
| Stock not confirmed or out of stock | `in_stock` null or false | Availability before going or ordering |
| Close alternative, not the exact variant | `identity == "near"` / `tier == "alternative"` | Whether the difference matters to you |
| Any other gap or not fully checked | `gaps` not empty, or `complete == false` | The listed gap |
| Summary amounts not verified | `warnings` contains "not verified" | Trust the offer cards, not the summary text |
| Clarifying question | `status == "clarify"` | Answer the question; nothing to act on yet |
| Not found or impossible | `status` `no_match` or `impossible` | Nothing to buy; check another source if you still need it |
| Fallback answer | `fallback == true` | The scout did not finish; the listed items are leads only |

Known limit, stated now: buyer contract v2 says a buyer's link from an unreviewed seller is never
presented as the recommendation. The current verifier marks such an offer through `seller_basis`, a
gap and `complete == false`, but can still place it in the `best` tier. The rule sends it to review
regardless of tier. This is not changed during the #289 eval lock.

The rule is decided per answer from the first offer and the run-level fields; it is applied to every
holdout-20 answer of each design in part 2, giving the accept and review counts and T4.

---

## Part 2: applied to holdout-20 (after #308)

Written on 1 December 2026, after the #308 grades and the #384 live check. Nothing above the line was
changed. The threshold is applied exactly as fixed. It uses the #309 final combined grade of the scored
pass 1 on holdout-20 (`results/2-first-engine-test/data/grades/grades.json`) and `classify()` from
`tests/eval/test_acceptance_rule.py`, unchanged, run on the published run results in
`results/2-first-engine-test/data/runs/sol62.jsonl.gz`. Every number below is recomputed offline by
[`eval/apply_381_384.py`](../../eval/apply_381_384.py) and pinned by `tests/eval/test_apply_381_384.py`. The full
tables, including the reason each answer went to review, are in
[`threshold-381-384/results.md`](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md).

**Best baseline.** The #382 manual arm was dropped before any search was made (note on #381). Among the
remaining arms, the most holdout-20 PASS is 3, a tie between One Souq search (3 of 20) and One Souq Ask
AI (3 of 18 answered; H19 and H20 were not captured because of the site's daily limit). T2 uses the
higher rate, 3/18 = 0.167, so the missing captures cannot make the baseline look weaker. ChatGPT search
had 2, Claude web search 2 and rules only 0.

### Result: neither design meets the threshold

| | Condition | Design A | Design C |
|---|---|---|---|
| **T1** | 0 misleading of 20 | 1 (H03): **fails** | 2 (H14, H20): **fails** |
| T2 | Wilson lower bound strictly above 0.167 | 0.640: passes | 0.531: passes |
| T3 | Wilson lower bound at least 0.40 | 0.640: passes | 0.531: passes |
| **T4** | 0 "accept" answers graded FAIL or misleading | 0 of 6: passes | 1 of 8 (H20): **fails** |
| | **Meets the threshold** | **no** | **no** |

- **Design A does not meet the threshold.** It fails T1 and passes T2, T3 and T4. PASS 17 of 20, Wilson
  95% 0.64-0.95. One misleading answer (H03, an unsupported "Windows 11 Pro" claim), Wilson upper bound
  on the misleading rate 0.24.
- **Design C does not meet the threshold.** It fails T1 and T4 and passes T2 and T3. PASS 15 of 20, Wilson
  95% 0.53-0.89. Two misleading answers (H14, an open-box laptop called new; H20, a microphone claim the
  page did not show). Wilson upper bound on the misleading rate 0.30. H20 was classed "accept".

The threshold is not moved. The repeat pass (#308 second pass, not fresh) gives the same verdict: A has
2 misleading answers (H05, H18), both classed accept, so A fails T1 and T4 there. C has 2 misleading
answers (H02, H15), both classed review, so C fails T1 and passes T4 there.

### Accept or review on holdout-20

| Design | Accept | Review | Accept answers by grade (PASS / PARTIAL / FAIL) | Accept graded FAIL or misleading |
|---|---:|---:|---|---|
| A | 6 (H05, H07, H08, H09, H19, H20) | 14 | 5 / 1 / 0 | none |
| C | 8 (H04, H05, H07, H08, H09, H18, H19, H20) | 12 | 6 / 1 / 1 | H20 (misleading) |

Why answers went to review:
- **A (14):** 5 had a first offer whose condition the shop does not state. 1 was a used offer the buyer
  had opted into (H02), and 1 had only one shop matched (H14). The other 7 left nothing to act on: 2
  clarifying questions, 3 "checked, unavailable" and 2 "impossible".
- **C (12):** 6 had an unstated condition, and 1 had a near alternative first (H13). The other 5 left
  nothing to act on: 2 clarifying questions, 1 "checked, unavailable" and 2 "impossible".

One accept answer per design was PARTIAL (A H08, C H04). Those are safe, but short of the pass rule.

**How often "accept" answers were in fact wrong.**
- *By the blind grades:* A 0 of 6, C 1 of 8 (H20, misleading). Pooled, 1 of 14 accept answers were
  wrong (Wilson 95% 0.01-0.31).
- *By the #384 live check:* the rule acts on the first offer of an accept answer. The live sample
  (20 random best-tier offers per design) happened to include only one of those 14 first offers (A
  H20, L20), and it was correct, so 0 of 1 (Wilson 0.00-0.79). Counting every sampled best-tier offer
  of an accept answer, 1 of 21 was wrong (Wilson 0.01-0.23). That was L01, A H07's second offer: USD
  180.00 against 180.01 on the page, a wrong price by the rule, off by USD 0.01. L06 (C H19) could not
  be checked. The live check is too thin to say more about accept answers, and as fixed above it
  informs T4 but does not gate it.

### What this means for the buyer

An "accept" answer is not yet safe to act on without review: C accepted a misleading answer on fresh
requests, and so did A in the repeat pass. A's PASS rate is well above every baseline (T2) and above
the absolute floor (T3). The #384 paired test also supports "design A does better than the best baseline
on fresh requests": exact McNemar p < 0.001, and the bootstrap lower bound is above 0, against each tied
arm ([comparison](../../results/2-first-engine-test/data/extra-checks/pass-threshold/results.md#384-task-level-comparison-holdout-20)).
That is a different claim from the threshold. What stops acceptance is the misleading answers.
