# Q&A preparation

**Status: skeleton ([#397]).** The likely challenges listed in #397, plus a few the evidence invites.
Each answer is short enough to say in 30 seconds and names the file to show if pressed. `TODO(#issue)`
marks an answer that waits on results. Who answers is a suggestion.

| # | Challenge | Short answer | Evidence to show | Who |
| --- | --- | --- | --- | --- |
| 1 | **Why trust LLM graders?** | They grade blind: answers are anonymised and shuffled, two graders from different model families grade each one and a third breaks ties. On the 120 #272 answers they agreed on 83.3% of verdicts (kappa 0.738) and 92.5% on misleading (kappa 0.648). The misleading flag, which gates the threshold, is also checked by code-level evidence and the live check. Agreement with a person `TODO(#308)` | [blind summary](../../acceptance/scout/eval-20/regrade-blind/summary.md#agreement-between-g1-and-g2-120-answers-graded-by-both); [`eval/grade_blind.py`](../../eval/grade_blind.py); live check `TODO(#384)` | Ahmad |
| 2 | **Why is holdout-20 fresh?** | It was written before any code change after #272 ([#302]), never run before the #289 lock, and its expectations stay unread until all 80 runs finish. The lock pins code, prompts, shops and the catalogue run; the eval-lock guard refuses catalogue refreshes; the admission contract refuses shops named in evaluation material. eval-20 is the contaminated one, and we say so | [#289 runbook](../../acceptance/scout/eval-289/README.md); [Methods](../report.md#methods); `tests/test_shop_admission.py` `test_duplicates_blocked_hosts_and_evaluation_names_fail`; run lock `TODO(#308)` | Hasan |
| 3 | **Why prices before VAT and delivery?** | Lebanese shops publish VAT and delivery as shop-wide prose, if at all, so a delivered total almost never had evidence: the earlier design required it and produced one verified delivered total ever. Listed prices are what every shop publishes, so they can be compared honestly; every answer says the price is before VAT and delivery | [scout design: why](../scout-agent.md#why-what-was-stopping-useful-answers) (cause 4); [buyer product contract v2](../buyer-product-contract.md) | Hasan |
| 4 | **What if a shop lies on its page?** | We bind claims to what the shop published, not to the truth of the shop: an answer says "listed price", "in stock online", "new (stated by shop)". Code catches the lies it can see: placeholder and outlier prices are never confirmed (#283), an unstated condition is a caveat, and page text cannot change prices or instructions. Admission requires Lebanese merchant evidence and its own stock. A shop that lies consistently on its own page would fool us, as it would fool a buyer | [Failure Matrix F9](../failure-matrix.md#the-matrix); [replay](../grading/traces.md#results-committed-in-replay-387); [admission contract](../../config/shop-admission/README.md#the-contract); `TODO(#390)` residual risk | Hasan |
| 5 | **Why A or C?** | `TODO(#308)`: the holdout-20 result, cost and latency of each, and the decision rule. If they are within the grader agreement margin, the cheaper one wins. On #272 (contaminated) Sol 6.2 A had 16 PASS for USD 2.58 and C 11 PASS for USD 0.65 | [#272 totals](../../acceptance/scout/eval-20/results.md#totals); `TODO(#308, #388)` | Hasan |
| 6 | **What does it cost at scale?** | `TODO(#388)`: USD per PASS with failed runs counted, and the main cost driver. Shop reads cost nothing: they use the shops' public data and the daily catalogue, within per-shop workload limits. Model spend dominates; on #272 a run cost about USD 0.03 (C) to 0.13 (A) on Sol 6.2. At scale the limit is shop politeness, not money, which is why search is catalogue-first | [#272 totals](../../acceptance/scout/eval-20/results.md#totals); [catalogue-first search](../scout-agent.md#how-it-works); `TODO(#388)` | Ahmad |
| 7 | **What did the manual baseline have that the scout did not?** | `TODO(#382)`: Instagram and WhatsApp sellers, phoning a shop, judgement about a seller's reputation. And the reverse: the scout reads about 35 shops in a minute | `TODO(#382)` `eval/manual-baseline/README.md` (equal-access check) | Mohammad |
| 8 | Why not voice or photo input? | Dictation already exists on the phone keyboard, and Lebanese Arabic mixed with French and English is hard for speech recognition, so a wrong transcript becomes a confident wrong search. A photo cannot show storage, RAM, region or model suffix | recorded on [#308] | Mohammad |
| 9 | 20 requests is small. Is the result real? | We report Wilson 95% intervals and a paired test, and the threshold compares our lower bound with the baseline's point rate, so we must win in the pessimistic reading. `TODO(#384)`: whether it does | [threshold §4](../grading/acceptance-threshold.md#4-threshold-fixed-now); `TODO(#384)` | Hasan |
| 10 | Did you fit the threshold to the results? | No: it was committed and hashed before any #289 grade was read; the hash and time are on #381 | [acceptance threshold](../grading/acceptance-threshold.md); [#381] | Hasan |
| 11 | Show me a failure. | IT Promax's USD 5.19 laptop, verified as confirmed in #272; the trace lines; the fix; the replay before and after. For #289: `TODO(#391)` | [traces](../grading/traces.md#locating-the-fault-from-the-trace) | Hasan |
| 12 | What happens when a shop or the model is down? | The Failure Matrix: 12 failures tested end to end, including the provider timing out after pages were read, with every call booked once and an honest partial answer | [Failure Matrix](../failure-matrix.md) | Ahmad |
| 13 | Can a page hijack the agent? | Shop text is data: it cannot change a verified price or claim, and the scout reads only directory hosts on public addresses by GET. It can still steer the model's search plan `TODO(#390)` | `tests/test_scout_pipeline.py` `test_shop_text_cannot_change_price_or_instructions`; `TODO(#390)` | Ahmad |
| 14 | Why an agent at all, not a price-comparison site? | Rules failed on vague needs, Arabizi and variant judgement (B11); the rules-only baseline measures it `TODO(#383)`. One Souq is a marketplace answer, compared in #307 `TODO(#307)` | [scout design: why](../scout-agent.md#why-what-was-stopping-useful-answers); `TODO(#383, #307)` | Ahmad |
| 15 | How would we rerun your result without your keys? | Start at `GRADING.md`; the main tables replay offline with tolerance 0 `TODO(#394)`; the tests and the #387 replay need no keys | [`GRADING.md`](../../GRADING.md#what-runs-offline-and-what-needs-credentials); `TODO(#394)` | Mohammad |

## Mock-question log (rehearsals)

| Rehearsal | Question asked | Answer given | Gap found | Fix |
| --- | --- | --- | --- | --- |
| 1 | TODO | TODO | TODO | TODO |
| 2 | TODO | TODO | TODO | TODO |

[#302]: https://github.com/han33-dotcom/TechScout/issues/302
[#308]: https://github.com/han33-dotcom/TechScout/issues/308
[#381]: https://github.com/han33-dotcom/TechScout/issues/381
[#397]: https://github.com/han33-dotcom/TechScout/issues/397
