# #384 live check: results

Sample drawn with seed 384 from the #289 holdout-20 records (`sample.json`, records sha256 `be4fe299…`): 20 best-tier offers from design A and 20 from design C. The sample was committed (`8ab0fcb`) before any page was opened.

- **Pass 1** (`results.csv`): Hasan opened each page in a normal browser on 1 Dec 2026, 15:00–15:21 UTC, without signing in or getting around any check. That is about 24 h after the runs (30 Nov 14:01–15:22 UTC), inside the 48 h window. Screenshots are in `evidence/`, named `<check id>-<UTC time>.png`. The fields were transcribed from the screenshots before `claims.json` was opened. Rows L05, L13 (which also serves L31) and L14 were recaptured scrolled down, so the stock and cart area is visible.
- **Pass 2** (`outcomes.csv`): rules of section 4, applied with `price_outcome()` and `primary_outcome()` from `eval/live_check_sample.py`.

## Outcomes

| | Checked | Correct | Wrong price | Wrong variant | Wrong stock | Wrong condition | Page gone | Price drift | "New" not confirmable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Design A | 20 | 19 (95%; Wilson 95% CI 76–99%) | 1 | 0 | 0 | 0 | 0 | 1 | 9 |
| Design C | 19 | 19 (100%; 83–100%) | 0 | 0 | 0 | 0 | 0 | 3 | 8 |
| Both | 39 | 38 (97%; 87–100%) | 1 | 0 | 0 | 0 | 0 | 4 | 17 |

L06 (store.as.com.lb, design C) **could not be checked**: Chrome showed a certificate error on the first try and on a retry, and it wasn't clicked through. It is left out of every rate. It is not counted as page gone.

## Notes on individual rows

- **L01, wrong price (A, Martix):** the answer said USD 180.00 and the page shows 180.01. The catalogue row behind the answer was read on 29 Nov, before the run, and has no later read, so under the rule this is a wrong price. The difference is USD 0.01.
- **L02, L22, L25 and L30 are drift, not errors:** 163.90 vs 164, 17.60 vs 18, 281.60 vs 282, and 208.68 vs 209. The catalogue run `20261201T011805Z-b8064f` read each row after the run (1 Dec) and still lists the answer's exact price from the shop's own product data. That is the evidence the rule names for drift. In practice these pages round prices to whole dollars for display, while TechScout reported the shop's exact amount. **This is not a real price change.**
- **L12 (open-box iPhone 13):** the answer's condition field is "used", because the scout's field holds only new, used or unknown. The page says "Open box condition". Hasan decided (1 Dec) to count this as consistent, since both are non-new.
- **Condition "new" not confirmable:** 17 of the 39 checked offers were claimed "new" on pages that don't state a condition. Under the rule these are reported but not counted as wrong. This supports the #289 graders' scrutiny of "new" claims and #473/#476.
- **Stock:** every sampled answer said in stock. No page said out of stock, sold or unavailable. Many pages show only an add-to-cart button with no stock wording. Stock changes after the run can't be dated.
- **Observed but not scored:**
  - Martix product pages name a third-party "Sold by" shop (L01, L11, L20). That bears on the directory's own-stock rule.
  - beytech's AirPods 4 title says "Active Voice Cancellation", where the description says noise cancellation (L33, L35). It matches the answer.

## Limits

- One check of 39 offers, so the intervals are wide.
- The page condition shows what the page says today.
- Prices are compared as shown, before VAT and delivery. Some pages show "tax included" or "HT", and they were recorded as shown.
