> Written for the 5 Dec 2026 defense, before the final results. The final results and argument are in the [report](../report.md).

# Individual defense briefs

**Status: skeleton ([#397]).** Each member is scored on their own contribution, their command of one
technical decision, and their ability to defend evidence and limitations (10 points each). Each brief
has the same four parts. Hasan's is pre-filled from his issues and PRs for him to correct. Ahmad's and
Mohammad's are for them to write: the contribution lists come from GitHub, and the decisions are
**suggestions** drawn from their work. Pick one, or replace it.

Keep each brief short enough to say in two minutes. Every claim links to a file, PR or run record.

---

## Hasan (`han33-dotcom`)

### Contribution

- The scout's evaluation: the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) on 20 requests, three designs and two models, 120 runs (PR [#280]), the
  fixes it found (#281-[#288](https://github.com/han33-dotcom/TechScout/issues/288), PRs [#290]-[#297]), full run records committed ([#301], PR [#316]),
  holdout-20 written before any code change ([#302], PR [#317]), the lock and runner of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) (PRs [#327],
  [#371], [#373]), competitor prep ([#307], PRs [#328], [#370]), and the graded report [#308] `TODO`.
- The daily seller catalogue: readers for every shop ([#303], PR [#321]), store, nightly job and health
  checks ([#304], PR [#319]), catalogue-first search ([#305], PR [#333]), ledger bookings,
  save-as-it-goes and the eval-window guard ([#324], PR [#330]).
- The shop admission contract checked by code in CI ([#310], PRs [#323], [#334]).
- Grading evidence: [`GRADING.md`](../../GRADING.md) ([#379]), acceptance threshold ([#381]), traces and
  replay ([#387]), Failure Matrix ([#389]).
- Full list: [report: team effort](../report.md#hasan-han33-dotcom). Hours `TODO(Hasan)`.

### The decision I defend: verification stays in code ("the model proposes; code decides")

- **Decision.** The model plans, reads and judges matches, but whether a price, stock, condition or
  identity claim is shown as verified is decided by `check_offers` in
  [`app/scout/verify.py`](../../app/scout/verify.py), against observations read in the run.
- **Why.** Before the scout, the evidence rules were not what killed answers; reach and rigid parsing
  were, and the rules produced zero misleading claims
  ([scout design: why](../scout-agent.md#why-what-was-stopping-useful-answers)). So agency went to
  perception and search, and the money and evidence rules stayed in code.
- **Evidence it was right, and where it was wrong.** The trace of E09 in the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) shows the code checker was
  the last gate, and it passed a USD 5.19 laptop because it had no believability test
  ([locating the fault](../grading/traces.md#locating-the-fault-from-the-trace)). Because the gate is
  code, the fix ([#283](https://github.com/han33-dotcom/TechScout/issues/283)) is a rule plus a regression test, and the replay shows the same input verified
  at `1ca209d` and flagged at `2450561`
  ([replay results](../grading/traces.md#results-committed-in-replay-387)). Failure Matrix F3, F5 and
  F7b show invented observations, prices and quotes dropped ([matrix](../failure-matrix.md#the-matrix)).
- **Alternative considered.** Letting a verifier model approve offers (the verifier of Scout Pipeline, design B) cost
  2 misleading answers on GPT-6.2 Sol in the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) ([totals](../../acceptance/scout/eval-20/results.md#totals)).

### What would change my conclusion

- A misleading answer on holdout-20 whose false claim passed `check_offers`. Misleading answers were
  observed (Scout Loop (design A) H03; Scout Orchestrator (design C) H14, H20); whether their claims passed the checker is `TODO(#308)`. If so: the checker
  would have a second hole like [#283](https://github.com/han33-dotcom/TechScout/issues/283), and "code decides" would not be enough on its own.
- The rules-only baseline within about 20 points of the scout (not observed: 0 PASS of 20 on holdout-20,
  against 15 and 17): the value would be the
  catalogue, not the agent.

---

## Ahmad (`Ahmad860187`)

### Contribution (from GitHub; hours `TODO(Ahmad)`)

- **Conversation search ([#579](https://github.com/han33-dotcom/TechScout/issues/579)), as Scout's owner:** the buyer's list guarded by code and the checker reading it
  ([#629](https://github.com/han33-dotcom/TechScout/pull/629)); the reader, one strict model call per message, 60/60 on the visible reader-test half with nothing
  loosened ([#634](https://github.com/han33-dotcom/TechScout/pull/634)); saved conversations ([#635](https://github.com/han33-dotcom/TechScout/pull/635)) and their API with limits and a quick lane
  ([#639](https://github.com/han33-dotcom/TechScout/pull/639), [#641](https://github.com/han33-dotcom/TechScout/pull/641)); the turns: ask or search with the list, rejected offers never come back
  ([#636](https://github.com/han33-dotcom/TechScout/pull/636)); re-reading cards before they are shown again ([#642](https://github.com/han33-dotcom/TechScout/pull/642)); answers about shown offers without a
  search, Undo on every change, search while asking, both worked conversations end to end ([#645](https://github.com/han33-dotcom/TechScout/pull/645)); cards sent as
  they are checked and the multi-step run ([#647](https://github.com/han33-dotcom/TechScout/pull/647)); the live development conversations and their fixes ([#592](https://github.com/han33-dotcom/TechScout/issues/592)).
- **Today's scout measured and fixed:** D01-D08 three times ([#607](https://github.com/han33-dotcom/TechScout/issues/607)) and six fixes for what that found ([#608](https://github.com/han33-dotcom/TechScout/issues/608)), in
  [#646](https://github.com/han33-dotcom/TechScout/pull/646) ([records](../../acceptance/scout/development-607/README.md)).
- **Engineering practice:** every part above got an adversarial review before merging: probe scripts written to break
  each rule, and an independent re-run of each finding to rule out false alarms; every confirmed finding was fixed with a
  regression test.
- First scout agent: fast shop reads, agent loop and checked offers (PR [#269]); the Scout Pipeline buyer flow
  and the four-design comparison (PR [#278],
  [results](../../acceptance/scout/flow-comparison/results.md)).
- Catalogue repair agent ([#311], PRs [#344], [#360], [#399]; [doc](../catalog-repair.md)).
- Benchmark review and the WebMall adapter ([#312], PR [#343]; [doc](../benchmarks.md)).
- UI stopgap and two-turn TechScout page ([#313], PR [#342]).
- Blind grading ([#309], PR [#332]): planned on your track in [#299]; the PR was opened from
  Hasan's account, so state your part `TODO(Ahmad)`.
- Open: threat model [#390], engineering bonus [#393].
- Earlier pipeline: safe source gate, OpenRouter adapter, held-out protocol, accounts, delivery quotes
  ([report: team effort](../report.md#ahmad-ahmad860187)). Hours `TODO(Ahmad)`.

### The decision I defend: code guards the buyer's list, and every loosening is confirmed with one tap

- **Decision.** In a conversation, a model (the reader) only proposes changes to the buyer's list, each with the buyer's
  exact words; code applies them ([`app/scout/conversation.py`](../../app/scout/conversation.py)). A stricter change
  (a lower maximum, new only, a rejection, a hard need) applies at once. A looser one (raising or removing the maximum,
  used items, bringing back a rejected offer, dropping or replacing a need, widening the model) is never applied from
  typed words: Scout shows the exact change and a "yes" applies it ([decision log](../decisions.md), design revision
  row 13). The first search stays byte-identical to the evaluated one (pinned prompt hash).
- **Why.** The first plan applied "clear" loosening at once, judged by word lists in English, Arabic and Arabizi. Five
  adversarial review rounds of [#629](https://github.com/han33-dotcom/TechScout/pull/629) kept finding typed messages misread as clear loosening ("I can't go up to
  $1000", "my friend says used is fine", "Don't bring the Sony back", "no, not 1200" right after the question); each
  fix exposed new ones. A confirmation cannot loosen by mistake and costs one tap. A lost limit is the danger, so a
  stricter change never waits.
- **Evidence.** The reader's paid development run on the visible half: 60/60, nothing loosened, USD 0.10
  ([development runs](../../acceptance/scout/reader-583/development-runs.md)). The six live development conversations:
  zero lost limits, zero rejected offers shown again and zero unread facts in every turn; 5 of 6 ended well on the
  first run, 6 of 6 after fixes ([#592](https://github.com/han33-dotcom/TechScout/issues/592),
  [records](../../acceptance/scout/reader-583/development-conversations-runs/2026-12-03/README.md)). These are
  development results, not the sealed test.

### What would change my conclusion

Buyers in the gate's conversations ([#591](https://github.com/han33-dotcom/TechScout/issues/591)) or the simulated-buyer chats ([#626](https://github.com/han33-dotcom/TechScout/issues/626)) giving up or repeating themselves after
confirmation taps, so that the tap costs more conversations than misread loosening would. The measure: conversations
with two or more confirmations that end without a choice, against those that a misread loosening would have spoiled.

### Other decisions I can also defend

1. **The repair agent proposes, a person merges.** It opens a pull request with an offline fixture test
   for a small change to one shop entry, or posts a diagnosis, and never merges
   ([catalogue repair](../catalog-repair.md)). Then it learned not to disable a shop that refuses only
   GitHub's servers (PR [#360], [shops that refuse only GitHub](../catalog-repair.md#shops-that-refuse-only-github))
   and to skip alerts caused by the ledger's catalogue allowance (PR [#399]). Evidence: the alerts it
   handled and the PRs it opened `TODO(Ahmad)`.
2. **Blind grading with two model families and a tie-break.** Agreement on the 120 answers of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)): verdict
   83.3% (kappa 0.738), misleading 92.5% (kappa 0.648)
   ([summary](../../acceptance/scout/eval-20/regrade-blind/summary.md#agreement-between-g1-and-g2-120-answers-graded-by-both)).
   Defend why kappa 0.6 was the bar and what the blind re-grade changed against the original grades of the design comparison.
3. **Why we did not run WebMall or ShoppingComp as our main benchmark.** The verdict and the caveat in
   [benchmarks](../benchmarks.md#caveat-these-numbers-are-not-directly-comparable), and how our 40
   requests map onto their categories ([mapping](../benchmarks.md#how-our-40-requests-map-onto-these-benchmarks)).
4. **Scout Loop against Scout Pipeline and Scout Orchestrator** (PRs [#269], [#278]): the four-design comparison on 16
   requests and what the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) confirmed.

---

## Mohammad (`MohamadNasrallah`)

### Contribution (from GitHub, to confirm and complete)

- Frontend branding and responsive design: brand tokens, system dark mode, compass logo, persistent
  appearance preference, mobile navigation and iPhone safe areas ([#314], PR [#322]).
- Backend, storage and the reproducible development environment (PR [#3]).
- Open: scout screens in his design [#315], cloud deployment [#331], live demo and grader access [#396].
- Design work done outside the repository (mock-ups, user testing) `TODO(Mohammad)`.
- Hours `TODO(Mohammad)` ([report: team effort](../report.md#mohammad-mohamadnasrallah)).

### The decision I defend `TODO(Mohammad)`: pick one

Suggested options:

1. **How the answer shows what is verified and what is not.** The badges and gaps the buyer sees ("Fully
   checked", "Exact match", "New (stated by shop)", the "not confirmed" list) are the fields the
   accept-or-review rule reads
   ([rule](../grading/acceptance-threshold.md#5-accept-or-review-rule-fields-the-buyer-sees)). Defend the
   layout choice that makes a "review" answer look different from an "accept" one. Evidence: screenshots
   `TODO(#315, #396)`.
2. **Mobile first.** Many buyers in Lebanon shop from a phone; the safe-area and touch-control work in
   PR [#322]. Evidence: before and after screenshots, and a phone run of a development request `TODO`.
3. **The deployment and its spend cap.** A hosted build on its own model key with a per-request and
   total cap, so a grader cannot run up costs ([#396], [#331]). Evidence: the cap configuration and a
   request refused at the cap `TODO(#331)`.

### What would change my conclusion `TODO(Mohammad)`

Suggestions: buyers acting on a "review" answer as if it were verified in a hallway test; the hosted
build failing the 120 s window more often than the local one `TODO(#396)`.

[#3]: https://github.com/han33-dotcom/TechScout/pull/3
[#269]: https://github.com/han33-dotcom/TechScout/pull/269
[#278]: https://github.com/han33-dotcom/TechScout/pull/278
[#280]: https://github.com/han33-dotcom/TechScout/pull/280
[#290]: https://github.com/han33-dotcom/TechScout/pull/290
[#297]: https://github.com/han33-dotcom/TechScout/pull/297
[#299]: https://github.com/han33-dotcom/TechScout/issues/299
[#301]: https://github.com/han33-dotcom/TechScout/issues/301
[#302]: https://github.com/han33-dotcom/TechScout/issues/302
[#303]: https://github.com/han33-dotcom/TechScout/issues/303
[#304]: https://github.com/han33-dotcom/TechScout/issues/304
[#305]: https://github.com/han33-dotcom/TechScout/issues/305
[#307]: https://github.com/han33-dotcom/TechScout/issues/307
[#308]: https://github.com/han33-dotcom/TechScout/issues/308
[#309]: https://github.com/han33-dotcom/TechScout/issues/309
[#310]: https://github.com/han33-dotcom/TechScout/issues/310
[#311]: https://github.com/han33-dotcom/TechScout/issues/311
[#312]: https://github.com/han33-dotcom/TechScout/issues/312
[#313]: https://github.com/han33-dotcom/TechScout/issues/313
[#314]: https://github.com/han33-dotcom/TechScout/issues/314
[#315]: https://github.com/han33-dotcom/TechScout/issues/315
[#316]: https://github.com/han33-dotcom/TechScout/pull/316
[#317]: https://github.com/han33-dotcom/TechScout/pull/317
[#319]: https://github.com/han33-dotcom/TechScout/pull/319
[#321]: https://github.com/han33-dotcom/TechScout/pull/321
[#322]: https://github.com/han33-dotcom/TechScout/pull/322
[#323]: https://github.com/han33-dotcom/TechScout/pull/323
[#324]: https://github.com/han33-dotcom/TechScout/issues/324
[#327]: https://github.com/han33-dotcom/TechScout/pull/327
[#328]: https://github.com/han33-dotcom/TechScout/pull/328
[#330]: https://github.com/han33-dotcom/TechScout/pull/330
[#331]: https://github.com/han33-dotcom/TechScout/issues/331
[#332]: https://github.com/han33-dotcom/TechScout/pull/332
[#333]: https://github.com/han33-dotcom/TechScout/pull/333
[#334]: https://github.com/han33-dotcom/TechScout/pull/334
[#342]: https://github.com/han33-dotcom/TechScout/pull/342
[#343]: https://github.com/han33-dotcom/TechScout/pull/343
[#344]: https://github.com/han33-dotcom/TechScout/pull/344
[#360]: https://github.com/han33-dotcom/TechScout/pull/360
[#370]: https://github.com/han33-dotcom/TechScout/pull/370
[#371]: https://github.com/han33-dotcom/TechScout/pull/371
[#373]: https://github.com/han33-dotcom/TechScout/pull/373
[#379]: https://github.com/han33-dotcom/TechScout/issues/379
[#381]: https://github.com/han33-dotcom/TechScout/issues/381
[#387]: https://github.com/han33-dotcom/TechScout/issues/387
[#389]: https://github.com/han33-dotcom/TechScout/issues/389
[#390]: https://github.com/han33-dotcom/TechScout/issues/390
[#393]: https://github.com/han33-dotcom/TechScout/issues/393
[#396]: https://github.com/han33-dotcom/TechScout/issues/396
[#397]: https://github.com/han33-dotcom/TechScout/issues/397
[#399]: https://github.com/han33-dotcom/TechScout/pull/399
