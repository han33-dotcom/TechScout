> Written for the 5 Dec 2026 defense, before the final results. The final results and argument are in the [report](../report.md).

# Talk outline (10 minutes, Saturday 5 December)

**Status: outline ([#397]).** Ten minutes for the team, then up to five minutes of questions. The order
follows [#397](https://github.com/han33-dotcom/TechScout/issues/397) and the grading slides' "first ten minutes" (who needs this, what to try, where it fails),
the same story as the [report](../report.md) and [`GRADING.md`](../../GRADING.md#first-ten-minutes).
Every number on a slide comes from a committed file at the submission tag `TODO(#394)`; placeholders
are `TODO(#issue)` until the design-choice report ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) and the [G] tasks land. The blind-grading results of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) ([#460]) are in.

Speakers are a suggestion: each member presents the part they will defend, so the professor hears
each person on their own work. Confirm in rehearsal.

| # | Time | Section | Speaker | Slide content | Evidence behind it |
| --- | --- | --- | --- | --- | --- |
| 1 | 0:00-1:15 | **Who needs this** | Hasan | The buyer in Lebanon, the task (exact variant, lowest listed price, a seller that serves Lebanon), today's practice (shop sites, Instagram, WhatsApp) with its minutes and missed offers, the price spread for one product, the cost of a wrong answer, and the decision TechScout changes | `TODO(#380)` `docs/grading/user-and-workflow.md`; [acceptance threshold §3](../grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result) |
| 2 | 1:15-3:15 | **One representative case, live** | Mohammad | A development request run on the hosted build; its baseline (what rules-only, One Souq, ChatGPT or Claude gave on the same kind of request); expected final state (offer cards, listed price before VAT and delivery, "Fully checked", link to the exact listing). Fallback: the recorded video at its timestamp, then the offline replay labelled as a replay | `TODO(#396)` `docs/demo.md` (URL, three ready inputs, video timestamps); baseline answers in [competitor captures](../../acceptance/scout/eval-289/competitors/run-log.md) ([#307](https://github.com/han33-dotcom/TechScout/issues/307)) and [rules-only captures](../../acceptance/scout/eval-289/rules-baseline/) ([#383](https://github.com/han33-dotcom/TechScout/issues/383)) |
| 3 | 3:15-4:30 | **The agentic boundary** | Ahmad | One diagram: the model plans, searches, opens and judges; code verifies every price, stock, condition and identity claim against a page read in the run; people admit shops (CI contract), lock evaluations and buy. Why rules alone failed (frozen-20 B11 iPad) and the simpler Scout Pipeline (design B) that lost on the same 20 requests | [scout design](../scout-agent.md#how-it-works); [design comparison (#272) totals](../../acceptance/scout/eval-20/results.md#totals); `TODO(#385)` `docs/grading/agentic-design.md` |
| 4 | 4:30-6:00 | **Headline result with uncertainty** | Hasan | holdout-20 PASS with Wilson 95% intervals (see [slide 4 numbers](#slide-4-numbers)): Scout Loop (design A) 17/20 (0.64-0.95), Scout Orchestrator (design C) 15/20 (0.53-0.89), against One Souq search 3/20, One Souq Ask AI 3/18, ChatGPT 2/20, Claude 2/20, rules only 0/20. Misleading: Scout Loop 1, Scout Orchestrator 2, so both miss threshold rule T1 (zero misleading). Scout Loop and Scout Orchestrator within the grader margin on holdout-20; second pass pending ([#308](https://github.com/han33-dotcom/TechScout/issues/308)). Design choice: `TODO(#308)`. Blind grading in one line: two graders, κ 0.70 on verdicts. Baseline caveat in one line | [per-arm tables](../../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline); [grading README](../../acceptance/scout/eval-289/grades/README.md); `TODO(#384, #381 part 2)`; [threshold](../grading/acceptance-threshold.md#4-threshold-fixed-now) |
| 5 | 6:00-7:15 | **Where it fails** | Hasan | The difficult case: IT Promax listed a laptop at USD 5.19 and Scout Pipeline in the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) called it confirmed. The trace lines that show it, the fix ([#283](https://github.com/han33-dotcom/TechScout/issues/283)), and the replay: verified before, flagged after. Then the failure groups of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) in one bar | [traces: locating the fault](../grading/traces.md#locating-the-fault-from-the-trace); [replay results](../grading/traces.md#results-committed-in-replay-387); `TODO(#391)` |
| 6 | 7:15-8:15 | **Cost per successful task and failure handling** | Ahmad | USD per PASS with failed runs counted, median and p90 seconds, the limiting condition varied and where it changes Scout Loop or Scout Orchestrator. One Failure Matrix row: the provider times out after pages were read, and the ledger still books each call once | `TODO(#388)`; [Failure Matrix V1](../failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success) |
| 7 | 8:15-9:15 | **Limitations and security** | Mohammad | Social-media-only sellers, no voice or photo input, prices before VAT and delivery, eval-20 contaminated, price drift, grader error, n = 20. Security result: injected page text and private addresses stay blocked, legitimate shops still work, and one residual risk in plain words (R1: page text can still steer the model's plan and plain recommendation wording, not a verified claim) | [report: limitations](../report.md#limitations-and-scope); [threat model](../threat-model.md#threats-controls-tests-and-residual-risk), [residual risks](../threat-model.md#residual-risks); [`tests/test_security_threats.py`](../../tests/test_security_threats.py) |
| 8 | 9:15-10:00 | **What would change our conclusion, and how to check us** | Hasan | Two observations that would change the conclusion; "start at `GRADING.md`" with the QR code; offline replay command | [report: what would change](../report.md#what-would-change-our-conclusion); `TODO(#394)` `REPRODUCE.md` |

## Slide 4 numbers

From the blind grading of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) ([#460], [tables](../../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline)).
holdout-20 is fresh and is the headline. eval-20 is **contaminated** (used in the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) and development) and
is not shown on the slide.

| Arm (holdout-20) | Graded | PASS (Wilson 95%) | PARTIAL | FAIL | Misleading |
| --- | ---: | --- | ---: | ---: | ---: |
| Scout Loop (A) | 20 | 17 (0.64-0.95) | 2 | 1 | 1 (H03) |
| Scout Orchestrator (C) | 20 | 15 (0.53-0.89) | 3 | 2 | 2 (H14, H20) |
| One Souq search | 20 | 3 (0.05-0.36) | 1 | 16 | 16 |
| One Souq Ask AI | 18 | 3 (0.06-0.39) | 1 | 14 | 13 |
| ChatGPT search | 20 | 2 (0.03-0.30) | 1 | 17 | 16 |
| Claude web search | 20 | 2 (0.03-0.30) | 0 | 18 | 18 |
| Rules only | 20 | 0 (0.00-0.16) | 1 | 19 | 16 |

- **Threshold.** Both designs miss threshold rule T1 (zero misleading of 20): Scout Loop H03 claimed "Windows 11 Pro" without
  page evidence, Scout Orchestrator H14 called an open-box laptop new, and Scout Orchestrator H20 claimed a microphone the page did not
  show. T2-T4: `TODO(#381 part 2)`.
- **Scout Loop versus Scout Orchestrator.** Scout Loop and Scout Orchestrator within the grader margin on holdout-20 (difference 2 PASS, margin 2.8); second
  pass pending ([#308](https://github.com/han33-dotcom/TechScout/issues/308)). Design choice: `TODO(#308)`.
- **Grading.** 278 answers in one shuffled pool, g1 Gemini and g2 Grok with a Qwen tie-break; verdict
  agreement 85.9% (κ 0.704), misleading 90.3% (κ 0.791). Grading cost USD 7.41 settled (at most 9.19).
- **Run cost.** 40 scored runs each: Scout Loop USD 3.59, median 41.7 s; Scout Orchestrator USD 2.03, median 49.1 s. USD per PASS:
  `TODO(#388)`.
- **Baseline caveat, said aloud.** Competitor dossiers carry only the top pick's fact check and the
  rules-only dossiers none, so their misleading counts are upper bounds; One Souq Ask AI reached its daily
  limit at H19 and H20. The PASS gap does not rest on that: their answers mostly fail for substantive
  reasons.
- **Dropped arm.** A manual-search baseline ([#382](https://github.com/han33-dotcom/TechScout/issues/382)) was dropped before any search was made
  ([reason](https://github.com/han33-dotcom/TechScout/issues/382#issuecomment-7284792778)).

## Timing rules

- Hard stop at 10:00. If the live demo is slow at 2:30, switch to the video without comment.
- Section 4 never runs short: the result and its interval are the core of the talk.
- One sentence per slide of spoken context; detail goes to Q&A and the report.

## Rehearsals ([#397] acceptance)

| # | Date (UTC) | Duration | Over-time sections | Mock questions asked | Changes made |
| --- | --- | --- | --- | --- | --- |
| 1 | TODO | TODO | TODO | TODO | TODO |
| 2 | TODO | TODO | TODO | TODO | TODO |

## Day before (Friday 4 December)

- [ ] Demo machine charged, browser pane and hosted URL open, model key spend cap checked `TODO(#396)`
- [ ] Network: venue Wi-Fi tested, phone hotspot as backup
- [ ] Video downloaded locally, timestamps noted
- [ ] Offline replay runs on the demo machine without a network:
      `python eval/trace_view.py acceptance/scout/eval-20/runs/sol62.jsonl.gz B E09`
- [ ] Poster printed (see [poster outline](poster-outline.md))

[#397]: https://github.com/han33-dotcom/TechScout/issues/397
[#460]: https://github.com/han33-dotcom/TechScout/pull/460
