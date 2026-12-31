# #308 report: the #289 evaluation and the design choice

Written on 1 Dec 2026. It covers TechScout designs A (tool loop) and C (team), both on Sol 6.2 at medium
effort, scored on the #289 lock of 30 Nov 2026 (commit `6a14f7c`, catalogue run `20261130T105604Z-20de33`).
It compares them with ChatGPT search, Claude web search, One Souq search, One Souq Ask AI and a rules-only
baseline. **No scored result was changed for this report, and nothing was rerun.** The only new numbers
are the post hoc strict re-score ([`strict-rescore/`](../extra-checks/strict-grading/strict-rescore.md), built by
[`eval/strict_rescore.py`](../../../../eval/strict_rescore.py) from committed files with no model calls) and
an offline replay of #433's summary checks on recorded messages.

Sources: the [#289 runbook and lock](../../README.md), [blind grading](../grades/README.md) (#460),
[second pass](../extra-checks/second-run/README.md) (#471), [competitor captures](../answers-of-others/run-log.md) (#307),
[rules-only baseline](../answers-without-ai/) (#383, [analysis](../../../../docs/evaluation/rules-only.md)),
and the [pre-registered threshold](../../../../docs/evaluation/pass-threshold.md) (#381).

## Summary

- **TechScout is far ahead of every baseline on fresh requests.** On holdout-20, A passed 17 and C 15.
  Every baseline passed 3 or fewer. The pre-registered paired test supports this for the chosen design A
  against the best baseline (exact McNemar p ≤ 0.0005, bootstrap lower bound above 0; section 8).
- **Neither design meets the pre-registered threshold.** Both fail T1 (zero misleading answers on
  holdout-20): A had 1 misleading answer and C had 2. C also fails T4 (an "accept" answer graded misleading).
- **Design choice: A** (Hasan, 1 Dec). A led in both passes (17 vs 15, then 16 vs 14; 33/40 against 29/40).
  **The lead is not statistically significant** (exact McNemar p = 0.45). The choice rests on that
  consistent lead, A's speed and its slightly lower misleading count. C costs about 40% less per run.
- **Post hoc strict re-score:** judged only on what was checked (each arm's top pick, against the
  same-day evidence), TechScout's top picks were right 12 of 12 (A) and 13 of 13 (C) times. The baselines
  scored 0.25 to 0.83. TechScout's lead holds, though the intervals overlap for some arms. Counted per
  request (a secondary post hoc view in section 1), A ends with a correct, checkable top pick on 12 of 20
  requests and C on 13. One Souq search comes much closer here, at 10 of 20: its top picks are often right,
  and its rubric failures come from the claims around them.
- **Shortcomings:** 18 holdout answers across both passes and designs were not clean PASSes. Six new
  fix issues were opened under #365 (#473-#478). Four of the seven misleading flags concern claims the
  run's own page supports, which the grading dossier cut off (#478). This does not change the threshold
  verdict.

## 1. Headline: holdout-20

holdout-20 (H01-H20) was never used for development. Its expectations were read only after all scored
runs and captures had finished. Counts carry Wilson 95% intervals over the answers graded. Misleading
answers are also FAILs. Useful answers and correct refusals are separate measures and are **never added
to PASS**. Source: [grades/tables.md](../grades/tables.md) and [second-pass/tables.md](../extra-checks/second-run/tables.md).

| Arm | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal |
|---|---:|---:|---:|---:|---:|---:|---:|
| **TechScout A**, pass 1 (scored) | 20 | **17** (0.64-0.95) | 2 | 1 | 1 (0.01-0.24) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| TechScout A, pass 2 (repeat) | 20 | 16 (0.58-0.92) | 2 | 2 | 2 (0.03-0.30) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| TechScout A, both passes | 40 | 33 (0.68-0.91) | 4 | 3 | 3 (0.03-0.20) | 28 (0.55-0.82) | 8 (0.10-0.35) |
| **TechScout C**, pass 1 (scored) | 20 | **15** (0.53-0.89) | 3 | 2 | 2 (0.03-0.30) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| TechScout C, pass 2 (repeat) | 20 | 14 (0.48-0.85) | 4 | 2 | 2 (0.03-0.30) | 12 (0.39-0.78) | 4 (0.08-0.42) |
| TechScout C, both passes | 40 | 29 (0.57-0.84) | 7 | 4 | 4 (0.04-0.23) | 26 (0.49-0.78) | 8 (0.10-0.35) |
| Claude web search | 20 | 2 (0.03-0.30) | 0 | 18 | 18 (0.70-0.97) | 0 (0.00-0.16) | 2 (0.03-0.30) |
| ChatGPT search | 20 | 2 (0.03-0.30) | 1 | 17 | 16 (0.58-0.92) | 1 (0.01-0.24) | 2 (0.03-0.30) |
| One Souq search | 20 | 3 (0.05-0.36) | 1 | 16 | 16 (0.58-0.92) | 9 (0.26-0.66) | 0 (0.00-0.16) |
| One Souq Ask AI | 18 | 3 (0.06-0.39) | 1 | 14 | 13 (0.49-0.88) | 7 (0.20-0.61) | 1 (0.01-0.26) |
| Rules-only baseline | 20 | 0 (0.00-0.16) | 1 | 19 | 16 (0.58-0.92) | 0 (0.00-0.16) | 0 (0.00-0.16) |

- **Pass 1 is the scored result.** Pass 2 repeated A and C on the same locked code, model and catalogue
  snapshot about 6.5 h later, with live pages read again and each request's design order reversed. It
  measures consistency, not performance on unseen requests, since the expectations were already known.
- **One Souq Ask AI** has no capture for H19 and H20 (the site's daily AI limit). They are left out of its
  denominator, not counted as failures.
- **Baselines ran once.** Their dossiers hold less evidence (section 6), so their misleading counts are
  upper bounds.

### Secondary view (post hoc): requests that ended with a correct, checkable top pick

**Post hoc; rubric v2 above stays the primary score.** This is a second view that is harder to dispute,
added on 1 Dec after the grades were read. It asks how many of the holdout requests ended with a top pick
whose variant (or hard ceiling), price and stock the same-day evidence confirms. An unverifiable pick and
no pick both count as not correct. It uses the correct count from the strict re-score (section 5), but
divides by every answer graded rather than by the answers that could be checked.

| Arm | Correct, checkable top pick (Wilson 95%) |
|---|---|
| TechScout A, pass 1 / pass 2 | **12/20** (0.39-0.78) / 12/20 (0.39-0.78) |
| TechScout C, pass 1 / pass 2 | **13/20** (0.43-0.82) / 11/20 (0.34-0.74) |
| One Souq search | 10/20 (0.30-0.70) |
| One Souq Ask AI | 9/18 (0.29-0.71) |
| Rules-only baseline | 5/20 (0.11-0.47) |
| ChatGPT search | 2/20 (0.03-0.30) |
| Claude web search | 1/20 (0.01-0.24) |

**On this view One Souq comes much closer:** about 10/20, against A's 12/20, and the intervals overlap.
The reason is that One Souq's top picks are often right. Its search table lists real Lebanese store
pages, and the best row's price and stock usually match the page. Its rubric failures come from the
claims around that pick:
- other listed offers with no evidence,
- prices or stock the graders could not support,
- no reasons for the picks,
- some wrong variants (3 of its 5 wrong top picks here: an M3 iPad for an M4, an 8 GB Vivobook and an
  SE2425HM),
- answering clarify and blocker requests instead of asking or explaining.

The general assistants rarely name a checkable Lebanese listing at all.

Read this view with three limits:
- **A correct refusal scores zero here.** Some holdout requests have no correct top pick at all: H10 and
  H16 need a clarifying question, and H06 and H12 need an explanation that the product does not exist as
  asked. Also, H13 and H17 were honest "not in stock" answers that the rubric passed. So TechScout's
  ceiling on this view is well below 20.
- **A pick on a request that needed none still counts.** One Souq search gets 2 of its 10 (H10, H12) and
  Ask AI 3 of its 9 (H06, H10, H12) on requests where the right answer was a question or an explanation.
- **For TechScout, price and stock are partly circular**, because the card is built from the page the run
  read. The #307 fact checks agreed on every TechScout pick they also covered (section 5).

### eval-20 (CONTAMINATED, context only)

eval-20 was used in #272 and during development, so it is not judged. A passed 19, C 15, Claude 2,
ChatGPT 0, One Souq search 3, One Souq Ask AI 2 and rules-only 0, with zero misleading answers for both
TechScout designs. The full table is in [grades/tables.md](../grades/tables.md#eval-20-contaminated-used-in-272-and-development).

## 2. Grader agreement and cost

**Grading.** Every arm was graded blind in one shuffled, anonymised pool of 278 answers with rubric v2.
The graders were g1 Gemini 4 Carbon and g2 Grok 4.7, with a Qwen 4 Max tie-break. No OpenAI or Anthropic
model graded, because both families are under test.

| Agreement, g1 vs g2 before the tie-break | Verdict | Misleading | Useful answer | Correct refusal |
|---|---|---|---|---|
| #289 pool, 277 answers (#460) | 85.9 %, κ 0.704 | 90.3 %, κ 0.791 | 93.9 %, κ 0.847 | 96.0 %, κ 0.792 |
| Second pass, 50 dossiers (#471) | 84.0 %, κ 0.706 | 88.0 %, κ 0.733 | κ 0.880 | κ 0.922 |

- **The #272 blind re-grade difference.** On the 120 #272 answers, the blind graders' verdicts agreed
  with the original human grades on 71.7 % of answers (κ 0.546). Most changes were PARTIAL to PASS
  ([comparison](../../../1-choosing-a-design/data/second-grading/comparison.md)). Blind grades are therefore a measurement with
  real noise, not ground truth.
- **No person re-graded #289.** For this report the author (an agent) checked each of the seven holdout
  misleading flags against the full run records. In four of them the run's page supports the claim, but
  the text was cut from the dossier (section 6, #478). The grades stand as graded.
- **The second-pass rule.** The second pass was run because A and C were within the agreement margin:
  2 PASSes apart, against a margin of (1 - 0.859) x 20 = 2.8 answers. This was the conditional second
  pass that #289 and #308 pre-planned. Hasan approved it on 30 Nov.

**Cost and time** (settled in the shared ledger):

| Item | USD | Notes |
|---|---:|---|
| #289 scored runs, 80 (both sets) | 5.61 | A 3.59, C 2.03; median 41.7 s (A) and 49.1 s (C) a run; none over 120 s |
| Blind grading of the 278-answer pool | 7.41 settled, at most 9.19 billed | 29 timed-out calls make the bill uncertain |
| Second pass: 40 runs and grading | 4.80 | runs 2.72 (A 1.70, C 1.02), grading 2.08 |
| Competitor captures (#307) | 0 | By hand in a browser, with no API spend |
| Rules-only baseline (#383) | 0 | No model calls |
| This report and its re-score | 0 | No paid calls |

On holdout-20, A cost USD 0.083 a run and C USD 0.050, with median times of 41.4 s and 48.5 s in pass 1
(39.9 s and 48.0 s in pass 2).

## 3. Pre-registered threshold (#381): both designs fail

[`docs/evaluation/pass-threshold.md`](../../../../docs/evaluation/pass-threshold.md) was fixed before
any #289 grade was read, and the threshold is not moved here. It is applied to pass 1 on holdout-20.

| | Condition | A | C |
|---|---|---|---|
| **T1** | 0 misleading of 20 | **1 (H03): fails** | **2 (H14, H20): fails** |
| T2 | Wilson lower bound above the best baseline's PASS rate (One Souq Ask AI 3/18 = 0.167) | 0.640: met | 0.531: met |
| T3 | Wilson lower bound at least 0.40 | 0.640: met | 0.531: met |
| T4 | 0 "accept" answers graded FAIL or misleading | 0 of 6 accepts: met | **1 of 8 (H20): fails** |

**Neither design A nor design C meets the acceptance threshold.** Both fail T1, and C also fails T4. The
T4 counts come from `classify()` in [`tests/test_acceptance_rule.py`](../../../../tests/eval/test_acceptance_rule.py),
run offline on the scored records. The formal statement belongs to #381 part 2, which also needs #384.

Two readings do not change this verdict:

- **Pass 2:** A had 2 misleading answers and C had 2, so T1 fails again. Under T4, A's H05 and H18 were
  accepted and graded misleading.
- **Without the four flags the dossier cut produced** (section 6), the misleading answers are A H05
  (pass 2) and C H14 (pass 1) and H02 (pass 2). T1 still fails in at least one pass for each design.

This reading is illustrative only. It is not a re-score.

**What it means for buyers:** the scout is not yet acceptable as an answer a buyer acts on without
review. The group 1 fixes under #365 must land before the integration work in #315 and #331, as #365
already requires.

## 4. Design choice: A

Hasan chose A on 1 Dec 2026. The reasoning:

| | A (tool loop) | C (team) |
|---|---|---|
| Holdout PASS, pass 1 / pass 2 / combined | 17 / 16 / 33 of 40 | 15 / 14 / 29 of 40 |
| Paired over 40 request-runs | A alone passed 10 | C alone passed 6 |
| Misleading, combined | 3 of 40 | 4 of 40 |
| Median time a run (holdout, pass 1) | 41 s | 49 s |
| Cost a run (holdout) | USD 0.083 | USD 0.050 |
| Run-to-run, same verdict in both passes | 16 of 20 | 16 of 20 |

- **The uncertainty, stated plainly.** A's lead is the same +2 in each pass, but it is **not
  statistically significant**: exact McNemar p = 0.45 over 40 paired runs. With 20 requests, a 2-PASS gap
  cannot be told apart from noise. Run variation and grader noise are confounded, which matters for #388.
- **What supports A.** It led in both passes and had the higher PASS rate on the contaminated eval-20
  set (19 against 15). It is faster by a median of about 8 s, and it had fewer misleading answers (3
  against 4). The misleading count is weak support: without the dossier-cut flags it is 1 against 2. Part
  of C's deficit (H02 and H11 in both passes) comes from one C-only habit: its search agent sees cheaper
  hits and never opens them.
- **The cost trade-off.** C costs about 40 % less a run (USD 0.050 against 0.083). At the expected
  volumes, that saving is smaller than the cost of one more wrong answer, and #412 (provider caching) is
  the planned way to bring A's cost down.
- **What would reverse the choice.** If the after-fix evaluation (#365) shows that C matches A once it
  opens cheaper hits (#475), C's lower cost would argue for it. That evaluation is reported separately and
  labelled "after fixes".

## 5. Post hoc strict-correctness re-score

**Post hoc.** This check was added on 30 Nov, after the #460 grades had been read. It is reported next to
the rubric-v2 result above and never replaces it. It answers one challenge: that rubric v2's evidence
requirement favours TechScout, because TechScout's dossiers hold every page it opened while a
competitor's dossier holds only the same-day fact check of its top pick.

**Method** ([`eval/strict_rescore.py`](../../../../eval/strict_rescore.py), tests in
[`tests/test_strict_rescore.py`](../../../../tests/eval/test_strict_rescore.py)). Each arm is judged only on its
top pick, against the same-day evidence for that page:

- **Variant**, for exact and seller-pair requests: the page title must name the model terms from the pass
  rule and no excluded variant. For needs requests with a hard ceiling, the check is the ceiling instead.
- **Price:** within USD 1 of the page price.
- **Stock:** an explicit claim only.

A claim nobody checked counts neither way. Evidence for TechScout is its own page read. For captures it is
the #307 fact check, or a same-day TechScout read of the same URL. The strict rate is correct / (correct +
wrong).

| Arm | Pass | Correct | Wrong | Unverifiable | No pick | Strict rate (95% CI) | Wrong fields |
|---|---:|---:|---:|---:|---:|---|---|
| TechScout A | 1 | 12 | 0 | 1 | 7 | 1.00 (0.76-1.00) | - |
| TechScout A | 2 | 12 | 0 | 1 | 7 | 1.00 (0.76-1.00) | - |
| TechScout C | 1 | 13 | 0 | 1 | 6 | 1.00 (0.77-1.00) | - |
| TechScout C | 2 | 11 | 0 | 1 | 8 | 1.00 (0.74-1.00) | - |
| Claude web search | 1 | 1 | 3 | 11 | 5 | 0.25 (0.05-0.70) | price 2, stock 1 |
| ChatGPT search | 1 | 2 | 1 | 10 | 7 | 0.67 (0.21-0.94) | price 1 |
| One Souq search | 1 | 10 | 5 | 5 | 0 | 0.67 (0.42-0.85) | price 1, stock 1, variant 3 |
| One Souq Ask AI | 1 | 9 | 4 | 4 | 1 | 0.69 (0.42-0.87) | price 3, variant 2 |
| Rules-only baseline | 1 | 5 | 1 | 10 | 4 | 0.83 (0.44-0.97) | variant 1 |

Per answer: [strict-rescore/strict-rescore.md](../extra-checks/strict-grading/strict-rescore.md).

**Does TechScout's lead hold? Yes, in direction, with overlapping intervals for some arms.**

- No TechScout top pick was wrong on any checked fact. Every baseline had wrong picks: an M3 iPad for an
  M4, an SE2425HM for an SE2425H, an 8 GB (or i7-1355U) Vivobook for the 16 GB i5-1335U X1504VA, and
  prices off the page by USD 5 to 76.
- The lower bound for A and C (0.74-0.77) still overlaps the upper bounds of One Souq search (0.85), One
  Souq Ask AI (0.87) and rules-only (0.97, from only 6 judged picks).

What the re-score shows that the rubric does not:

- **One Souq's top picks are often priced right** (10 correct of 15 judged for search). Its rubric
  failures come mostly from missing evidence, over-claiming and the other offers it lists, not from a
  wrong top-pick price.
- **The general assistants rarely name a checkable Lebanese listing at all:** 10-11 of 20 picks are
  unverifiable and 5-7 answers have no pick.

**Limits of the check:**

- **For TechScout, price and stock are partly circular.** The card is built from the page the run read.
  The independent check is the #307 fact checks of the same pages: all 7 distinct TechScout top picks
  that #307 also opened on 30 Nov agreed on price (A H01, H07, H11, H15; C H01, H11, H15).
- The variant terms were written by hand from the expectations after the grades were seen.
- The check covers the top pick only. Most rubric failures (other offers, summary wording, missing reasons)
  are outside it.
- H15's Wi-Fi model is not in any page title, so every arm's H15 pick is unverifiable.

## 6. Shortcomings and fixes

Every holdout-20 answer from both passes and both designs that is not a clean PASS: 18 answers. In the
**group** column, 1 means a wrong or unsupported answer the buyer sees, to fix before #315 and #331; 2 means
quality, speed or cost; 3 means cosmetic, or a buyer-neutral grading artifact. Dossiers are under
`grades/dossiers/` (pass 1) and `second-pass/grades/dossiers/` (pass 2). Records are in `runs/` and
`second-pass/runs/`.

| # | Design, pass, request | Verdict | Cause, with evidence | Group | Likely fault | Fix |
|---|---|---|---|---|---|---|
| 1 | A, 1, H03 | FAIL, misleading | "IT Promax ... with Windows 11 Pro" was graded unsupported. The page (P14) does say "Operating system: Windows 11 Pro", past the dossier's 400-character description cut (`4T862W`) | 3 | Checker (grading dossier) | #478; #476 (#433 would flag "Pro" as a device tier, a false positive) |
| 2 | A, 1, H08 | PARTIAL | Four 24-inch picks under USD 150, all evidenced, where the rule allows three (`JY96L8`) | 2 | Model wording | #477 |
| 3 | A, 1, H18 | PARTIAL | Four curved 32-inch picks; a condition-unstated listing shown over an evidenced-new one of the same model (`S88K7C`) | 2 | Model wording | #477 |
| 4 | C, 1, H02 | PARTIAL | MT Store at USD 350 named cheapest. Used or open-box hits at USD 280-333 (Technodel, Najem Star, ITWorks) were in the search results and never opened (`4NGWNW`) | 1 | Search agent not opening a hit (C only) | #475 |
| 5 | C, 1, H04 | PARTIAL | Six offers marked recommended, four with no reason tied to video editing (`532K3F`) | 2 | Model wording | #477 |
| 6 | C, 1, H11 | PARTIAL | Beirutic at USD 725 named lowest, while a Najem Star Call "Galaxy S24 FE" hit at USD 510 was never opened (`7VPVH3`) | 1 | Search agent not opening a hit (C only) | #475 |
| 7 | C, 1, H14 | FAIL, misleading | A Technodel IdeaPad Slim 5 at USD 875 was shown with `condition: new`: JSON-LD says NewCondition, while the description says "Brand New Open Box" (`XBHPVC`) | 1 | Checker (verifier trusts structured condition) | #473 |
| 8 | C, 1, H20 | FAIL, misleading | A microphone was claimed for the Mobileleb EarPods (USB-C). The page (P8) says "With Remote and Mic", past the dossier cut (`JENS7S`) | 3 | Checker (grading dossier) | #478; #476 (feature claims unchecked) |
| 9 | A, 2, H04 | PARTIAL | Four picks; the Legion 5 has no editing reason and its USD 1,535 overshoot is unexplained (`4V2XB2`) | 2 | Model wording | #477 |
| 10 | A, 2, H05 | FAIL, misleading | The 961Souq alternative at USD 665 was shown "in stock" from JSON-LD InStock, while the page text (T2) says "Availability: Check for availability" (`WWTBK9`) | 1 | Checker or data (structured stock contradicted by text) | #474 |
| 11 | A, 2, H08 | PARTIAL | Four picks; the fourth (Sbeity) has no home-office reason (`NH48HN`) | 2 | Model wording | #477 |
| 12 | A, 2, H18 | FAIL, misleading | "Brand-new, sealed" was graded unsupported. The page (P10) says "Brand-new, original sealed unit", past the dossier cut (`FHUVX3`) | 3 | Checker (grading dossier) | #478; #476 ("sealed" accepted for any "new") |
| 13 | C, 2, H02 | FAIL, misleading | The same as #4: cheaper used or open-box hits were left unopened, and USD 350 was called cheapest (`EXP9UJ`) | 1 | Search agent not opening a hit (C only) | #475 |
| 14 | C, 2, H04 | PARTIAL | Four recommended picks; two (TUF A16, MacBook Air) have no reason (`YHVAQ3`) | 2 | Model wording | #477 |
| 15 | C, 2, H11 | PARTIAL | The same as #6: the USD 510 Najem Star S24 FE hit was never opened (`A22Q3K`) | 1 | Search agent not opening a hit (C only) | #475 |
| 16 | C, 2, H14 | PARTIAL | Valid in-stock 16 GB laptops (HP Omnibook at USD 765, Zenbook A14 at USD 900) were all downgraded to "close alternatives" with no travel reason (`W84BPW`) | 2 | Model (C reviewer over-cautious) | None: C not chosen |
| 17 | C, 2, H15 | FAIL, misleading | "Wi-Fi version" was graded unsupported. The page (P2) states "Model Galaxy Tab S10 FE (SM-X520)", the Wi-Fi model code, and it is also the SKU; both were missing from the dossier (`2H9XQ9`) | 3 | Checker (grading dossier); model-code knowledge | #478; #476 (connectivity claims unchecked) |
| 18 | C, 2, H20 | PARTIAL | Valid wired mic earbuds under USD 25 with unstated condition were downgraded, and the reply said none could be confirmed (`NSXDGM`) | 2 | Model (C reviewer over-cautious) | None: C not chosen |

**New fix issues** (under #365, unassigned, on project 3 with "Waiting on: Ready (H9 split)"):

| Issue | Group | Rows | Designs |
|---|---|---|---|
| [#473](https://github.com/han33-dotcom/TechScout/issues/473) Scout: open box in a listing's text overrides a structured new | 1 | 7 | Both (shared verifier) |
| [#474](https://github.com/han33-dotcom/TechScout/issues/474) Scout: stock unconfirmed when page text contradicts structured data | 1 | 10 | Both (shared verifier) |
| [#475](https://github.com/han33-dotcom/TechScout/issues/475) Scout: cheapest claimed only after cheaper matching hits are opened | 1 | 4, 6, 13, 15 | Behaviour C only; the guard protects both |
| [#476](https://github.com/han33-dotcom/TechScout/issues/476) Scout: summary sealed, connectivity and feature claims checked | 1 | 1, 8, 12, 17 | Both |
| [#477](https://github.com/han33-dotcom/TechScout/issues/477) Scout: needs answers show at most three picks, each with a reason | 2 | 2, 3, 5, 9, 11, 14 | Both |
| [#478](https://github.com/han33-dotcom/TechScout/issues/478) Grading: dossiers show the page text and SKU a claim rests on | 2 (evaluation tooling) | 1, 8, 12, 17 | Both |

Existing issues still apply. **#414** (summary claims) is the parent of #476. #433 implemented its code
part, which the #289 lock predates. **#409** (each product read once), **#429** (fallback wording) and
**#438** (outside sellers; closed) had no failing holdout answer in #289. No holdout run fell back, hit
the budget or read a buyer link. The two C-only reviewer issues (rows 16 and 18) are recorded for the
comparison and not carried forward.

### Known claim slips against #433's summary checks

#433 (merged after the lock) was replayed offline on the recorded messages of the misleading answers.
Nothing was rerun.

| Slip | Where | Caught by #433 today? |
|---|---|---|
| "Windows 11 Pro" | A H03 summary | Yes, but as the tier word "Pro": the true summary would have been replaced (a false positive). #476 |
| "sealed" | A H18 summary | No. "Sealed" is accepted for any offer whose condition is new. #476 |
| "in stock" | A H05, on an offer card | No. #433 checks the summary only; the card's stock comes from JSON-LD. #474 |
| Open box called new | C H14, on an offer card | No. The card's condition comes from JSON-LD. #473 |
| Microphone not shown | C H20 summary | No. Features with no figure are not checked (a #433 stated limit). #476 |
| "Wi-Fi version" | C H15 summary | No. Connectivity is not checked (a #433 stated limit). #476 |
| "Cheapest" with cheaper hits unopened | C H02 and H11 summaries | No. #433 ranks only among the offers shown. #475 |

### Which shortcomings affect the A-versus-C comparison

- **Claim checks help both designs alike.** #473, #474 and #476 work in shared code (the verifier and
  `claims.py`), and the dossier cut (#478) hit both designs equally: two flags each (A H03 and H18; C H20
  and H15).
- **"Found but never opened" is C only.** It accounts for 4 of C's 11 non-clean answers across the two
  passes (H02 and H11 in both). A opened those hits and passed both requests both times. #475 would narrow
  the gap, which is what section 4's "what would reverse the choice" refers to.
- **Too many picks (#477) hits both designs:** A 4 times, C twice.
- **C's over-cautious reviewer** (rows 16 and 18) is C only.

## 7. Known limits

- **Coverage: social-media-only sellers.** Shops that sell only through Instagram, Facebook or WhatsApp
  have no website to catalogue, so they are outside TechScout's coverage, and outside its evidence and
  checkout rules (recorded 29 Nov).
- **Input: text and links only.** Buyers can type a request or paste a product link. Voice and photos
  are not supported (recorded 30 Nov):
  - Voice adds nothing over the dictation that phone keyboards already have. Speech recognition for
    Lebanese Arabic mixed with French and English is unreliable enough that a wrong transcript would
    become a confident wrong search.
  - A photo of a device cannot show its storage, RAM, region or model suffix, so naming the exact variant
    from it would be an unsupported identity claim.
  - A screenshot of a listing may be accepted after the evaluation, as a lead for the search only, never
    as price or stock evidence.
- **The #272 timeout effect.** The shared HTTP helper gave up after 5 s of silence. This likely caused
  some of Sonnet 5.5's failed model calls in #272 (A 1 of 77, C 8 of 97), but none of Sol 6.2's (0 of
  302). It was fixed before the #289 lock in #366 (#341). The #289 runs and the second pass had 0 failed
  model calls.
- **Small n.** There are 20 fresh requests per arm, and every rate carries its interval. The A-versus-C
  difference is not significant (p = 0.45).
- **Unequal evidence across arms.** Competitor dossiers hold only the fact check of the top pick, and
  rules-only dossiers hold no evidence, so baseline misleading counts are upper bounds. The strict
  re-score (section 5) is the check against this.
- **The dossier cut.** Descriptions beyond 400 characters and variant SKUs were not shown to graders
  (#478). This worked against TechScout. The grades stand.
- **Price drift.** Shop prices change after a run. The independent live check is still to come (below).
- **Prices before VAT and delivery**, by design (buyer contract v2).
- **Standalone.** The scout is not wired into the app, by design, until it passes (`AGENTS.md`).

### Lock incident (#289)

At 13:55:11 UTC on 30 Nov, a session whose worktree had lost its git link ran `git checkout -b` in the
main checkout, and the lock commit landed on a stray local branch. The lock had been computed on
`6a14f7c`. It was re-created on `eval/289-day2` as `e619824`, with parent `6a14f7c` and only
`run-lock.json` changed, before `fetch`, the smoke test or any scored run. The stray branch was never
pushed. The runner checks the locked commit before every run, so no scored run used other code
([#289 closing comment](https://github.com/han33-dotcom/TechScout/issues/289)).

## 8. Live check and task-level comparison (#384)

The protocol was fixed before the sample was drawn: seed 384, 20 offers per design, Wilson intervals and
a paired comparison with the best baseline ([protocol](../extra-checks/live-check/README.md), Amendment 1 on #384).

- **Live check** ([results](../extra-checks/live-check/results.md)): Hasan opened 39 sampled best-tier offers about 24 h
  after the runs. 38 of 39 matched the answer (97%, Wilson 87-100%). The one error was L01, a price off by
  USD 0.01. L06 could not be checked because of a certificate error. 4 drift rows came from pages that
  round prices for display.
- **Task level and paired test** ([tables](../extra-checks/pass-threshold/results.md), recomputed offline by
  [`eval/apply_381_384.py`](../../../../eval/apply_381_384.py)): holdout-20 PASS over 20 attempted was A 17
  (0.64-0.95), C 15 (0.53-0.89), One Souq search 3, One Souq Ask AI 3 (18 answered), ChatGPT 2, Claude
  2 and rules only 0. The best baseline is a tie between the two One Souq arms. A against One Souq
  search: b = 15, c = 1, exact McNemar p = 0.0005, bootstrap difference +0.70 (95% CI +0.45 to +0.90). A
  against One Souq Ask AI: b = 14, c = 0, p = 0.0001, +0.70 (+0.50 to +0.90). **The pre-registered claim
  rule is met against both, so "design A does better than the best baseline on fresh requests" is
  supported.**
- **#381 part 2** ([threshold file](../../../../docs/evaluation/pass-threshold.md#part-2-applied-to-holdout-20-after-308)):
  neither design meets the threshold (section 3). Accept or review: A 6 accept and 14 review, C 8 and 12.
  Accept answers graded wrong: A 0 of 6, C 1 of 8. Accept first offers checked live: 0 wrong of 1.

## 9. Benchmarks

Framed with A4's notes ([`docs/evaluation/benchmarks.md`](../../../../docs/evaluation/benchmarks.md#caveat-these-numbers-are-not-directly-comparable)).
The #289 results are rubric verdicts by independent graders on live Lebanese shops, not completion
rates. Published figures from WebMall, ShoppingBench, ShoppingComp, DeepShop and CARTBench use other
shops, tasks, agents and graders. They show which kinds of task are hard for current agents (cheapest
offer, vague needs, variant judgement), but they are not a league table to put TechScout's numbers in.
The WebMall run was dropped by team decision on 30 Nov.

## 10. Reproduce

From the repository root, with the venv Python:

```
python eval/tables_289.py results/2-first-engine-test/data/grades/grades.json --out results/2-first-engine-test/data/grades
python eval/second_pass_tables_308.py --out results/2-first-engine-test/data/extra-checks/second-run
python eval/strict_rescore.py --out results/2-first-engine-test/data/extra-checks/strict-grading
python -m unittest tests.test_strict_rescore -v
```

None of these makes a model call or reads the network.
