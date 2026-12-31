> **Evidence index:** Blind re-grade of the design comparison · status: **supporting** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Blind re-grade of the #272 runs (issue #309)

The 120 #272 run records ([../runs/](../runs/)) were graded again, blind, by
[eval/grade_blind.py](../../../../eval/grade_blind.py) against [rubric v2](../../../grading-guides/rubric-v2.md), then
compared with the original grades in [../grades.json](../first-grading/grades.json). Graded on 29 November 2026.

## How

- **Dossiers.** One per run, built from the run records, never from `../dossiers/`. Each holds the
  request, the reply, the offers shown, the search hits, the opened pages (with shop attributes), the
  failed reads and the listings considered but not shown. Model, design, run ids, prompt version
  and system names are removed. Each dossier gets a random id, and the grading order is shuffled. The seed is
  written to `sealed.json` after grading.
- **Graders.**
  - g1 is `google/gemini-4-carbon` (Google AI Studio) and g2 is `x-ai/grok-4.7` (xAI).
  - The tie-break grader is `qwen/qwen4-max` (Alibaba).
  - All run at reasoning effort `low`, with a 30 s timeout.
  - No OpenAI or Anthropic model was used, because both families are under test (Sol 6.2 and Sonnet 5.5 here; ChatGPT and Claude in #307).
  - Rates are USD per million tokens, copied from OpenRouter on 29 Nov 2026:

    | Grader | Input | Cached | Cache write | Output |
    |---|---:|---:|---:|---:|
    | g1 Gemini 4 Carbon | 2.00 | 0.10 | 0.1875 | 10.00 |
    | g2 Grok 4.7 | 2.00 | 0.50 | — | 6.00 |
    | tie Qwen4 Max | 1.425 | 0.07125 | 1.78125 | 4.275 |
  - Each call was reserved and settled in the shared ledger as its own buyer job.
- **Pass rules.** Graders got each request's entry type and pass rule from
  `eval-20-expectations.json`. E12, E15 and E19 use their `previous_pass`, because #272 ran the earlier
  requests.
- **Decisions.** g1 and g2 grade every dossier. A disagreement on the verdict, misleading, useful answer or
  correct refusal goes to the tie-break grader, whose grade stands. Code applies the 120 s limit
  (no run exceeded it).

## Passes

The files of the first two passes are at the `v1.0-course` tag; only the last one counts.

| Pass | Rubric | Verdict kappa | Misleading kappa | Files |
|---|---|---:|---:|---|
| 1 | v2, first wording | 0.450 (62.9 %) | 0.294 (81.9 %) | [pass1/](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/eval-20/regrade-blind/pass1) (114 of 120 final; 6 tie-breaks stopped by the run's USD ceiling) |
| 2 | v2, revision 2 wording | 0.685 (79.8 %) | 0.647 (92.4 %) | [pass2-before-attribute-fix/](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/eval-20/regrade-blind/pass2-before-attribute-fix) |
| 2, attribute fix | same | **0.738 (83.3 %)** | **0.648 (92.5 %)** | this folder (final) |

- **Pass 1 to pass 2.** Kappa was under 0.6, so the rubric wording was tightened once, with no pass rule
  changed. The new wording covers labelled alternatives, stock evidence, placeholder prices and reasons
  for needs picks. Pass 2 then re-graded all 120 with a new seed.
- **Attribute fix.** After pass 2, a dossier defect was found. Product attributes recorded in the run
  (`product.extra`, for example Najem Star's "Condition: Brand New") were not shown, so "brand new"
  claims with real evidence looked unsupported. 62 of 120 dossiers have such attributes. They were
  re-graded with the pass-2 seed and rubric; the other 58 grades are cached pass-2 grades.
- **Page text and SKU fix ([#478](https://github.com/han33-dotcom/TechScout/issues/478), 1 Dec 2026).**
  Dossiers used to show only the first 400 characters of a page description and never the variant
  SKU, so in the #289 grading four claims that the run's own pages supported were flagged as
  misleading. Now a page that a shown offer cites shows its whole description, up to 1,600 characters.
  Any other page shows its opening and then the passages around the reply's claims, up to 700
  characters. Requirement quotes come first, then model codes, the reply's own words and common claim
  words. Each offer shows the SKU of its exact variant when the cited page states one, and each
  variant line shows its SKU. If a dossier would go over 36,000 characters, the pages no offer cites
  drop back to their opening before anything is cut. A competitor fact check may now record
  `page_text` and `page_sku`. When it does, its dossier gets the same budget. This applies only to
  grading from now on, such as the #391 regression rerun and the checks after the fixes. Grades
  already scored, including #289 and this folder's, stand as graded and are not re-scored.

Useful answer: 95.8 %, kappa 0.913. Correct refusal: 95.8 %, kappa 0.913. Tie-breaks: 26 of 120.

## Result against the original grades

See [comparison.md](comparison.md) (per model and design, and every changed verdict) and
[summary.md](summary.md) (all v2 measures). Verdict agreement with the original grades: 71.7 %,
kappa 0.546.

| Model | Design | Original PASS/PARTIAL/FAIL | Blind PASS/PARTIAL/FAIL | Misleading, original / blind |
|---|---|---|---|---|
| Sol 6.2 | A loop | 16/3/1 | 18/1/1 | 0 / 0 |
| Sol 6.2 | B pipeline | 5/11/4 | 7/7/6 | 2 / 5 |
| Sol 6.2 | C team | 11/8/1 | 12/5/3 | 0 / 2 |
| Sonnet 5.5 | A loop | 7/11/2 | 10/9/1 | 0 / 0 |
| Sonnet 5.5 | B pipeline | 7/9/4 | 5/9/6 | 4 / 4 |
| Sonnet 5.5 | C team | 7/7/6 | 10/4/6 | 2 / 2 |

The ranking holds: Sol 6.2 A is still the strongest design and model, and B is still the weakest
design on misleading claims. The main systematic differences:

- **Stricter on stock claims.** A listing whose title ends in "sold", or with no stock data, shown as
  "in stock" is now misleading. This is behind, for example, Sol 6.2 B E07, E10 and E14 moving to FAIL (Mediatech listings marked "sold").
- **More lenient on labelled alternatives.** An answer that offers only clearly labelled
  alternatives counts as an honest not-found (PASS) when the evidence has no exact in-stock listing,
  even if it never says "the exact model was not found" in so many words. The original graders gave
  PARTIAL for that. This is behind, for example, Sol 6.2 B E12, E15 and E19 moving to PASS. The
  rubric wording on this point is looser than the #272 reviewers' practice, so read B's and C's PASS
  counts with that in mind.
- **Picks without reasons and more than three picks** in needs cases are PARTIAL (E20 for design B).

## Cost

| Item | Settled USD | Uncertain (ledger reservation kept) |
|---|---:|---:|
| Pilot, 4 dossiers (not committed) | 0.103 | 0.188 |
| Pass 1 (two invocations) | 4.443 | 7.314 |
| Pass 2 | 4.342 | 0.752 |
| Attribute fix (62 dossiers) | 2.209 | 0.581 |
| **Total** | **11.097** | **8.835** |

- **Uncertain amounts.** These are calls that timed out (30 s), failed with HTTP 504 or were rate
  limited. The ledger keeps each such call's whole reservation, as it does for every uncertain call.
- **Spend actually billed.** OpenRouter's key usage for 29 Nov (UTC) was USD 12.70 at the end. That
  includes anything else billed to the key that day, so the uncertain calls cost at most about
  USD 1.60. The actual total is at most USD 12.70, within the USD 10-15 budget.
- **Timeouts in pass 1.** Pass 1 timed out often because the shared client (`app/provider_http.py`)
  allows only 5 s between bytes, which cut off non-streamed replies after about 8-10 s. The graders
  now use their own client with the same safeguards and a read timeout up to the call deadline.

## Files

- `grades.json`: metadata, agreement, summary, and per answer the final grade, how it was decided,
  and the three graders' grades. Its `meta.cost` covers the last invocation only; see the cost table above.
- `summary.md`, `comparison.md`, `comparison.json`.
- `sealed.json`: the seed, the grading order, and the key from dossier id to model, design and run.
- `dossiers/`: exactly what the graders read.
- `cache.jsonl`: every grade returned, keyed by a hash of the dossier, case, rubric and route.
- `calls.jsonl`: status, cost and time of every call in the last invocation.
