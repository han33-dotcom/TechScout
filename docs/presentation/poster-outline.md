> Written for the 5 Dec 2026 defense, before the final results. The final results and argument are in the [report](../report.md).

# Poster outline

**Status: outline ([#397]).** The same story as the [talk](talk-outline.md) and the
[report](../report.md), readable in two minutes from a metre away. Portrait, five bands top to bottom.
Every number cites a committed file at the submission tag `TODO(#394)`.

## Title band

- **TechScout: an agent that finds the exact electronics variant at the lowest verified price from
  Lebanese sellers**
- Hasan, Ahmad, Mohammad · EECE 503P · Application path
- QR code to [`GRADING.md`](../../GRADING.md) on the tag `TODO(#394)`

## 1. Problem (top left)

- The buyer and the task, in one sentence.
- Today: shop sites, Instagram, WhatsApp; minutes per search and what was missed `TODO(#380)`.
- One chart: price spread for products sold by two or more shops, per category, from the pinned
  catalogue snapshot `TODO(#380)`.
- Cost of a wrong answer: overpay, wrong variant, used sold as new, seller that does not serve Lebanon
  ([threshold §3](../grading/acceptance-threshold.md#3-consequences-of-an-incorrect-or-incomplete-result)).

## 2. Design (top right)

- Diagram: buyer text → model turn → tools (`search`, `open`, `read`, `shop_info`) → observations with
  URL, UTC time and SHA-256 → code verifier → offer cards ([scout design](../scout-agent.md#how-it-works)).
- Three boxes: the model proposes; code decides what is true; people admit shops, lock evaluations and buy.
- Daily catalogue of about 35 reviewed shops, searched first, then live pages for every claim.

## 3. Results against baselines (centre, largest)

- Bar chart: holdout-20 PASS rate with Wilson 95% intervals for Scout Loop (design A) 17/20 (0.64-0.95) and Scout Orchestrator (design C)
  15/20 (0.53-0.89), One Souq search 3/20, One Souq Ask AI 3/18, ChatGPT 2/20, Claude 2/20, rules-only
  0/20 ([tables](../../acceptance/scout/eval-289/grades/tables.md#holdout-20-fresh-the-headline)). Which
  design is shown as TechScout: Scout Loop and Scout Orchestrator within the grader margin on holdout-20; second pass pending
  ([#308](https://github.com/han33-dotcom/TechScout/issues/308)). `TODO(#308)`.
- Misleading answers per arm: Scout Loop 1, Scout Orchestrator 2; baselines 13-18, as upper bounds (their dossiers carry less
  evidence).
- Threshold in one line: both designs miss threshold rule T1 (zero misleading); T2-T4 `TODO(#381 part 2)`.
- Cost per successful task and median seconds `TODO(#388)`; run cost over 40 requests Scout Loop USD 3.59,
  Scout Orchestrator USD 2.03.
- Footnote: blind grading by two model families with a tie-break, all arms in one shuffled pool; holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289))
  verdict agreement 85.9% (kappa 0.704)
  ([agreement](../../acceptance/scout/eval-289/grades/README.md#grader-agreement-g1-vs-g2-before-the-tie-break-277-answers-graded-by-both)).
  eval-20 contaminated, not judged. A manual-search arm ([#382](https://github.com/han33-dotcom/TechScout/issues/382)) was dropped before any search.

## 4. Failure Matrix highlight and security result (lower half)

- Failure Matrix: 12 realistic failures, each tested end to end offline; the highlight is the provider
  timing out after pages were read, with every model call booked once and no zero amount shown
  ([Failure Matrix](../failure-matrix.md)).
- A fault found from a trace: USD 5.19 laptop verified before [#283](https://github.com/han33-dotcom/TechScout/issues/283), flagged after
  ([replay](../grading/traces.md#results-committed-in-replay-387)).
- Security: injected page text and private addresses stay blocked, legitimate shops still work
  ([threat model](../threat-model.md#threats-controls-tests-and-residual-risk),
  [`tests/test_security_threats.py`](../../tests/test_security_threats.py)); residual risk: page text can
  still steer the model's plan and plain recommendation wording ([R1](../threat-model.md#residual-risks)).

## 5. How to reproduce (bottom band)

- QR code to `GRADING.md`.
- Offline, no keys: `python -m unittest discover -s tests -v`; the main tables replay `TODO(#394)`.
- Hosted TechScout page URL `TODO(#396)`.
- Limits in one line: social-media-only sellers, no voice or photo, prices before VAT and delivery, n = 20.

## Production

- [ ] Size and print shop `TODO`
- [ ] Charts generated from committed files by a script, not drawn by hand `TODO`
- [ ] Proofread by all three members `TODO`

[#397]: https://github.com/han33-dotcom/TechScout/issues/397
