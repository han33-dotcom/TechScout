> **Evidence index:** Live check of the holdout offers (#384) · status: **headline** · [all evaluations](../../../../README.md) · names: [glossary](../../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

> The screenshots and saved shop pages named in `evidence/` are other companies' pages. They left `main` on
> 28 Dec 2026 and are kept at the [course tag](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/acceptance/scout/eval-289/live-check/evidence).

# Independent live check of the #289 offers (#384): protocol

Pre-registered protocol for criterion 5 (part of #378). The blind graders (#309) judge each answer from
its recorded evidence. This check opens the shops' live pages for a random sample of the offers
TechScout recommended on holdout-20, and records whether each offer is what the answer said it was. It
also fixes the task-level comparison with the baselines and its statistics.

This file, the seed and the statistics were committed and merged on 30 November 2026, **before the #289
run records were read and before any grade**. Its SHA-256 and the merge commit are posted on #384.
Nothing below changes after the sample is drawn; a later correction would be a new section, labelled
"after the draw", with its reason.

Written without opening the eval-20 or holdout-20 expectations, any #289 run output or any grade.

## Amendment history

- **Original, 30 November 2026.** Merged in #417, merge commit
  `eb1e96b8b13ad52196b33d20080963a097e30b39`. This file's SHA-256 at that commit was
  `6746bfc2954d73b47cc10206f391d0d46930d97771e528396c55cfa1f2979f6f`, and
  `eval/live_check_sample.py` was `3ff0a45c7d5bbfb2c68b13c804192c98f95fbe167889267c5e9a97c6ce544fdf`
  (both posted on #384).
- **Amendment 1, 30 November 2026,** before the sample was drawn. See below.

### Amendment 1 (30 Nov)

**Reason.** The #382 manual baseline was closed as not needed on 30 November, before any manual search
was made: `results/2-first-engine-test/manual/` was never created. The rubric asks for "the current
practice or a simple alternative", and the AI-assistant, One Souq and rules-only arms cover it (closing
comment on #382). The live check waited for #382 only so that the manual searcher stayed blind to
TechScout's answers. With no manual search, it no longer waits.

**What changed.**
- `eval/live_check_sample.py draw` no longer refuses to run until 20 manual records exist. It still
  refuses until the #289 records file exists, and still never redraws.
- **Comparison arms** (section 5): A, C, rules-only (#383) and each #307 arm (One Souq search, One Souq
  AI, ChatGPT, Claude). The **best baseline** is the best of ChatGPT, Claude and One Souq (#307) and
  rules-only (#383), by PASS count on holdout-20.
- **The same-person limitation is gone** (section 8): no one searched by hand, so the live check does not
  share a person with a baseline.

**Unchanged.** The frame, the draw (seed 384, 20 per design), the two passes, the outcome categories and
their precedence, the drift rule and the statistics (Wilson, exact McNemar, paired bootstrap, the claim
rule and its tie rule).

## 1. When and who

- **Who:** Hasan.
- **After the #289 run records are committed** (`results/2-first-engine-test/data/runs/sol62.jsonl.gz`).
- **Within 48 hours of the #289 runs**, by **2 December 2026, 14:00 UTC**. Each check has its UTC time.
  A check after the window is kept and flagged.

## 2. Sample

**Frame.** Every offer that design A or design C showed the buyer as a match on holdout-20 (H01-H20):
offers with tier `best` (the recommendation) or `alternative`, once per answer and URL. Offers shown as
unavailable or rejected, and eval-20, are not in the frame.

**Draw, per design (seed 384).** Every `best` offer, then a random fill from that design's `alternative`
offers up to 20. If a design has more than 20 `best` offers, a random 20 of them. If a design showed
fewer than 20 offers in all, all of them are taken. So the sample is up to **40 offers**, 20 per design.
The recommendations come first because they are what a buyer acts on; alternatives fill the rest so that
the sample reaches 20 where a design recommended fewer.

The draw is `draw()` in [`eval/live_check_sample.py`](../../../../../eval/live_check_sample.py) with
`random.Random(384)`: designs in the order A, C, then one shuffle of the whole sample to assign check ids
L01-L40, so the checklist interleaves designs and requests. `sample.json` records the seed, the records
file's SHA-256, the frame sizes and the drawn offers. The sample is drawn once and never redrawn (the tool
refuses if its files exist).

**Why both designs.** The design to report is chosen in #308, after grading, and that has not happened. A
check of one design chosen now would be a guess; a check made after #308 would be too late for the prices.
Both are sampled now. The chosen design's subset is reported after #308 as the headline, the other as
context. Rates are reported per design, and separately for `best` and `alternative` offers.

## 3. Procedure: two passes

**Pass 1, the page (blind to the claims).** Draw the sample:

```powershell
.venv/Scripts/python.exe eval/live_check_sample.py draw --records results/2-first-engine-test/data/runs/sol62.jsonl.gz --out results/2-first-engine-test/data/extra-checks/live-check
```

`checklist.csv` lists only check id, design, request id and URL. For each row, open the URL in a normal
browser (no sign-in), save evidence, and fill in what the page shows, before looking at any claim:

| Column | Content |
|---|---|
| `checked_at_utc` | ISO 8601 UTC time the page was read |
| `page_gone` | `yes` when the URL gives an error, redirects to a home, category or search page, or shows a different product; otherwise `no` |
| `page_title`, `page_variant` | the product title and the selected variant (storage, RAM, colour, model year) as shown |
| `listed_price`, `currency` | the listed price as a plain amount and its currency (USD or LBP), before VAT and delivery; empty when no price is shown (never 0) |
| `stock_wording` | stock text exactly as shown (for example "In stock", "Out of stock", "Call for availability"), or `not stated`, with "add to cart shown" when that is the only sign |
| `condition_wording` | condition text exactly as shown, or `not stated` |
| `evidence_file` | `evidence/<check id>-<YYYYMMDDTHHMMSSZ>.png` (full-page screenshot) or `.html` (saved page) |
| `notes` | anything else |

The filled file is saved as `results.csv` next to the checklist; `checklist.csv` stays as drawn.

**Pass 2, the comparison.** Only after every row of `results.csv` is filled, open `claims.json` (what the
answer said: shop, title, variant, price, currency, stock, condition, run time and when the evidence was
read) and record for each check, in `outcomes.csv`: `variant_ok`, `price_outcome`, `stock_ok`,
`condition_ok`, `price_change_evidence` and the primary outcome. Pass 1 is never edited after pass 2
starts.

## 4. Rules (fixed now)

- **Exact variant.** Wrong when the page's product differs from the answer's offer in any attribute that
  identifies it: model or generation, storage, RAM, screen size, connectivity (for example Wi-Fi vs
  cellular) or colour where the answer names one.
- **Price.** The page's listed price is compared with the answer's price as Decimal in the same currency.
  A different currency is a wrong price unless the page shows both.
- **Price drift vs scout error.** A price that differs from the answer counts as **drift** only when the
  page or catalogue history shows that the price changed **after the run time** (`run_at` in
  `claims.json`): a catalogue snapshot or saved page read at or after the run time that still shows the
  answer's price, or a dated price change on the page after the run time. Otherwise the difference is a
  **wrong price** (scout error). The evidence used is written in `price_change_evidence`. Drift is
  reported as its own rate and is not counted as an error. This is `price_outcome()` in the tool.
- **Stock.** Wrong when the answer said in stock and the page says out of stock, sold, unavailable or
  "call for availability", or shows no price and no way to buy. An answer that left stock unstated
  cannot be wrong on stock. Stock changes after the run cannot usually be dated, so wrong stock may
  include sell-outs after the run; the result says so.
- **Condition.** Wrong when the page states a condition other than the answer's (for example the answer
  says new and the page says used, refurbished, open box or "like new"). When the answer said new and the
  page states no condition, it is counted as "condition not confirmable", reported but not wrong; whether
  "new" was supported at run time is the graders' question.
- **Outcome categories.** Each offer gets one primary outcome, in this precedence: **page gone**, **wrong
  variant**, **wrong price**, **wrong stock**, **wrong condition**, **correct**. Every individual flag is
  also reported, so an offer that is wrong on both price and stock counts in both flag rates. This is
  `primary_outcome()` in the tool.

## 5. Statistics (fixed now)

All in [`eval/live_check_sample.py`](../../../../../eval/live_check_sample.py), tested offline.

**Live-check rates.** For each design, and for the pooled 40: offers checked, and the count and rate of
correct, wrong price, wrong variant, wrong stock, wrong condition, page gone, drift and condition not
confirmable, each with a **Wilson 95% interval** (`wilson()`, z = 1.96). Also by tier (`best`,
`alternative`). The wrong-accept rate for #381's T4 (offers the accept-or-review rule classifies accept
that the live check finds wrong) is reported the same way.

**Task level on holdout-20.** Per arm: A, C, rules-only (#383) and each #307 arm (One Souq search, One
Souq AI, ChatGPT, Claude): PASS, PARTIAL, FAIL and misleading from the final blind grade,
over 20 attempted, with Wilson 95% intervals on the PASS rate. A request an arm did not answer, or whose
answer is ungraded, counts as a non-PASS in its denominator of 20.

**Paired comparison.** Between the design chosen in #308 and the **best baseline**, the baseline arm with
the most PASS on holdout-20 among ChatGPT, Claude and One Souq (#307) and rules-only (#383) (if several tie, each tied arm, and a claim must hold against every one).
Per request, PASS or not for each arm:

- **Primary: exact McNemar test**, two-sided, on the discordant requests (b = design PASS and baseline
  not, c = baseline PASS and design not): p = min(1, 2 × P(X ≤ min(b, c))), X ~ Binomial(b + c, 0.5)
  (`mcnemar_exact()`). Significance level 0.05.
- **Secondary: paired bootstrap over requests**: the PASS-rate difference (design minus baseline) with a
  95% percentile interval from 10,000 resamples of the 20 requests with replacement, seed 384
  (`paired_bootstrap()`).

**Whether the uncertainty supports the claim.** "TechScout does better than the best baseline on fresh
cases" is stated only when the McNemar p is below 0.05 **and** the bootstrap interval's lower end is
above 0. Otherwise the claim is reworded to what the data supports, for example "no difference detectable
on 20 fresh requests (b = .., c = .., p = ..)". The #381 threshold (T1-T4) is judged separately, by its
own rules.

**eval-20** is reported as contaminated and secondary (it was used in #272), as in #308, and is never used
for the claim.

## 6. Files

All under `results/2-first-engine-test/data/extra-checks/live-check/`:

- `README.md`: this protocol.
- `sample.json`, `checklist.csv`, `claims.json`: written once by `draw`.
- `results.csv`: pass 1. `outcomes.csv`: pass 2.
- `evidence/`: one screenshot or saved HTML per check, named with the check id and UTC time.
- The results and the comparison table are added to #384 and linked from `GRADING.md` (at the course tag) under criterion 5.

## 7. What this check does not do

It does not regrade the answers, which is #309's job. It does not order, reserve or message any shop. It
opens each sampled URL once, as a visitor, under the robots and workload rules in `AGENTS.md`.

## 8. Limitations

- **Time since the run.** Up to 48 hours pass between a run and its check; the drift rule separates what it
  can, and stock changes cannot be dated.
- **Sample size.** 20 offers per design gives Wilson intervals of up to about ±20 percentage points; the intervals
  are reported with every rate. 20 requests limit the paired test's power.
- **One check per offer.** A page that fails once (timeout, bot challenge) is retried once within the
  window; a page that still fails is reported as "could not check", not as gone. Bot challenges are never
  bypassed.
