# Talk outline (10 minutes, Saturday 5 December)

**Status: outline ([#397]).** Ten minutes for the team, then up to five minutes of questions. The order
follows #397 and the grading slides' "first ten minutes" (who needs this, what to try, where it fails),
the same story as the [report](../report.md) and [`GRADING.md`](../../GRADING.md#first-ten-minutes).
Every number on a slide comes from a committed file at the submission tag `TODO(#394)`; placeholders
are `TODO(#issue)` until #308 and the [G] tasks land.

Speakers are a suggestion: each member presents the part they will defend, so the professor hears
each person on their own work. Confirm in rehearsal.

| # | Time | Section | Speaker | Slide content | Evidence behind it |
| --- | --- | --- | --- | --- | --- |
| 1 | 0:00-1:15 | **Who needs this** | Hasan | The buyer in Lebanon, the task (exact variant, lowest listed price, a seller that serves Lebanon), today's practice (shop sites, Instagram, WhatsApp) with its minutes and missed offers, the price spread for one product, the cost of a wrong answer, and the decision TechScout changes | `TODO(#380)` `docs/grading/user-and-workflow.md`; [acceptance threshold §3](../grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result) |
| 2 | 1:15-3:15 | **One representative case, live** | Mohammad | A development request run on the hosted build; its baseline (what manual search or rules-only gave on the same kind of request); expected final state (offer cards, listed price before VAT and delivery, "Fully checked", link to the exact listing). Fallback: the recorded video at its timestamp, then the offline replay labelled as a replay | `TODO(#396)` `docs/demo.md` (URL, three ready inputs, video timestamps); baseline `TODO(#382, #383)` |
| 3 | 3:15-4:30 | **The agentic boundary** | Ahmad | One diagram: the model plans, searches, opens and judges; code verifies every price, stock, condition and identity claim against a page read in the run; people admit shops (CI contract), lock evaluations and buy. Why rules alone failed (B11 iPad) and the simpler pipeline B that lost on the same 20 requests | [scout design](../scout-agent.md#how-it-works); [#272 totals](../../acceptance/scout/eval-20/results.md#totals); `TODO(#385)` `docs/grading/agentic-design.md` |
| 4 | 4:30-6:00 | **Headline result with uncertainty** | Hasan | holdout-20 PASS rate of the chosen design with its Wilson 95% interval, next to manual search, rules-only, One Souq, ChatGPT and Claude; misleading count; threshold verdict T1-T4 in plain words; blind grading and grader agreement in one line | `TODO(#308, #384, #381 part 2)`; [threshold](../grading/acceptance-threshold.md#4-threshold-fixed-now) |
| 5 | 6:00-7:15 | **Where it fails** | Hasan | The difficult case: IT Promax listed a laptop at USD 5.19 and the #272 pipeline called it confirmed. The trace lines that show it, the fix (#283), and the replay: verified before, flagged after. Then the #289 failure groups in one bar | [traces: locating the fault](../grading/traces.md#locating-the-fault-from-the-trace); [replay results](../grading/traces.md#results-committed-in-replay-387); `TODO(#391)` |
| 6 | 7:15-8:15 | **Cost per successful task and failure handling** | Ahmad | USD per PASS with failed runs counted, median and p90 seconds, the limiting condition varied and where it changes A or C. One Failure Matrix row: the provider times out after pages were read, and the ledger still books each call once | `TODO(#388)`; [Failure Matrix V1](../failure-matrix.md#harder-variation-1-the-provider-times-out-after-partial-success) |
| 7 | 8:15-9:15 | **Limitations and security** | Mohammad | Social-media-only sellers, no voice or photo input, prices before VAT and delivery, eval-20 contaminated, price drift, grader error, n = 20. Security result: injected page text and private addresses stay blocked | [report: limitations](../report.md#limitations-and-scope); `TODO(#390)` |
| 8 | 9:15-10:00 | **What would change our conclusion, and how to check us** | Hasan | Two observations that would change the conclusion; "start at `GRADING.md`" with the QR code; offline replay command | [report: what would change](../report.md#what-would-change-our-conclusion); `TODO(#394)` `REPRODUCE.md` |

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
