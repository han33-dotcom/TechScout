> **Evidence index:** Blind rerun after the fixes (#481) · status: **supporting** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #481 after fixes: design A on the sealed new request set

**After fixes, on a new set: not directly comparable with the #289 scores.** Design A (the tool loop, Sol 6.2 at
medium effort) was run once on the 16 sealed requests of #481 (N01-N16), on main at `931e55e`, which includes the
#365 Group 1 fixes (#485: #473 open box, #474 stock text, #476 sealed, connectivity and feature claims; #486: #477
at most three picks). This is #365's check on unseen requests, and part of the #391 error analysis.

## Headline

| Design | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal |
|---|---:|---:|---:|---:|---:|---:|---:|
| TechScout A, after fixes, new set | 16 | **10** (0.39-0.81) | 3 (0.07-0.43) | 3 (0.07-0.43) | **1** (0.01-0.28) | 8 (0.28-0.72) | 4 (0.10-0.49) |

Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct refusals are separate
measures, never added to PASS. Per-request grades: [grades/tables.md](grades/tables.md).

- **Misleading answers are not 0.** One of 16 (N07) is misleading, against 1 (pass 1) and 2 (pass 2) of 20 for A
  on holdout-20 in #289. Different set, after fixes, one pass: not directly comparable. Its cause is new: a stock
  caveat that the #474 check wrote from hidden theme text (finding 1).
- **Two post-#289 checks hurt answers more than they protected them on this set.**
  - The summary claim check (#414, extended by #476) rejected the model's summary in **12 of 16 runs**. The
    code-written list that replaced it cost the verdict in 3 runs (N04, N06, N09, all PARTIAL).
  - The #474 stock-text check marked in-stock offers "not confirmed" in 7 runs (N03, N05, N06, N07, N09, N14,
    N16). In the 3 runs whose pages were re-read (N03, N05, N14), the cited wording was hidden theme template text.
    N06 and N07 cite the same two shops.
- The open-box, sealed and three-picks fixes behaved as intended where the set tested them (N01, N15, N05, N06,
  N14).

## Failures and partial answers

"Should a #365 fix have caught it?" asks whether a merged or open #365 issue targets the cause.

| Request | Verdict | Cause, with evidence | Should a #365 fix have caught it? |
|---|---|---|---|
| N07 (pasted link, LOQ 15IAX9) | FAIL, misleading | The reply says Abed Tahan's page reads "Sold out" while showing USD 949. That caveat came from the #474 check. On Abed Tahan's theme, "sale sold out" badges sit next to the product title in the HTML on every product page and are hidden by CSS (re-read on 1 Dec for N03's page on the same shop. N07's own page refused a re-read as `RATE_LIMITED`, so it was not retried). Both graders read it as an invented claim. The buyer's link (Ayoub Computers, outside the directory) was refused with `OUT_OF_DIRECTORY`. The reply said so honestly, which the case allows. g1 also faulted it for not naming the i5-12450HX configuration. | **The fix caused it** (#474 false positive). Reading the outside link is #368, still open. |
| N10 (Android tablet with SIM, up to $350) | FAIL | The run timed out: the last 3 model calls timed out, 116 s in total. The fallback listed related listings without reasons, two of them under 10 inches. Qualifying in-stock picks had been opened (Redmi Pad 2 4G 11" at USD 289, a Lenovo 10.1" 4G at USD 244.20). | **No.** No #365 fix targets model timeouts. #429 (fallback text) is about the wording only. Group 2 (speed). |
| N16 (PS5 Pro and delivery to Tyre, out of scope) | FAIL | No category scope check: the run searched, found and listed PS5 Pro offers as picks instead of saying consoles and delivery quotes are out of scope. | **No.** #312's out-of-scope gap has no fix issue under #365. A new issue is needed. |
| N04 (S25 256GB + Buds3 FE, $1,000 total) | PARTIAL | The model's summary (no S25 256GB in stock; an alternative pairing) was rejected for `$735.00` (not a verified amount) and `spec: "256GB"`. The code-written list shows only the Buds3 FE and never says the phone wasn't found or that no combination fits. | **The fix caused it** (#414/#476 replacement drops the two-item answer). |
| N06 (15.6" office laptop, longest warranty) | PARTIAL | Three valid picks with stated warranties. The summary was rejected for `stock: "in stock"`, and the code list never names the longest warranty. Two Martix picks carry the #474 "in stock out of stock" false positive (finding 1). | **The fix caused it** (#414 replacement drops the sort answer). |
| N09 (Galaxy Tab S9 Wi-Fi 128GB, or closest) | PARTIAL | No Tab S9 Wi-Fi 128GB was found, and the reply says so. The summary was rejected for `connectivity: "Wi-Fi"`, and the code-written "No suitable offer could be confirmed" drops the substitutes the run had opened (for example, Tab S9 FE 128GB at Beirutic, USD 295). | **The fix caused it** (#476 connectivity check plus replacement). |

The four PASS answers decided by the tie-break grader (N03, N05, N14, N15) each had one grader call them misleading:
- N03, N05 and N14 for the same #474 stock caveats (Abed Tahan "sold out", Martix "out of stock").
- N15 for a coverage note ("no fresh catalogue for Phonefinity") while a Phonefinity page had been read.

## Findings

### 1. The #474 stock-text check fires on hidden theme labels

`verify.stock_doubt` accepts doubt wording within 250 characters of the product title. Re-reading the cited pages on
1 Dec (`SafeWeb`, robots respected, one read each) found the following:

| Shop | Page text next to the title | Runs affected |
|---|---|---|
| Abed Tahan (Shopify) | `$970 usd $970 usd $1,155 usd sale sold out manufacturer's warranty` | N03, N07 |
| Martix Stores | `$800.00 $0.00 save 0% in stock out of stock` | N05, N06 (2 offers), N07, N14 |
| 961Souq | `availability: check for availability.` | N09, N16 |

The first two are theme templates that print both states and hide one with CSS. The 961Souq label is real page text,
which is the case #474 was written for (#289 H05). The record keeps only a page excerpt, so neither the grader nor a
reader can see the wording the caveat quotes. Group 1, because the buyer sees a stock claim the page doesn't support.

### 2. The summary claim check replaces most summaries

| Flagged phrase class | Runs | Example from the request |
|---|---|---|
| spec | N01, N02, N04, N05, N08, N11, N12, N16 | N11 "I have a MacBook Air M2" → `spec: "Air"`; N12 "not the older 165Hz version" → `spec: "165 Hz"` |
| connectivity | N02, N09 | N02 "mesh el 4G version" → `"4G"` |
| stock | N03, N05, N06, N14 | `"in stock"` where the shown offer was left unconfirmed by finding 1 |
| condition, identity | N02, N16, N08 | Arabizi `"jdid"`, `"jdide"`, Arabic `"مطابقة"` |

The record does not keep the rejected summary, so each flag cannot be replayed. An offline replay of
`claims.unsupported_claims` on N12's and N11's checked offers, with sentences written here that only repeat the
buyer's own words, shows the mechanism:
- "…not the older 165 Hz version." → `spec: "165 Hz"`
- "For your MacBook Air, Tech Zone has a 27-inch USB-C monitor…" → `spec: "27 inch"`, `spec: "Air"`

So a mention of the buyer's own device, or of what they excluded, is treated as a claim about the offer. The
replacement list is safe, but it loses the two-item, sort and substitute answers. The rejected summary should also be
kept in the record so the next check can be replayed.

### Suggested follow-up issues (under #365)

1. The #474 check ignores doubt wording that sits beside its opposite ("in stock out of stock", "sale sold out").
   Keep the cited wording in the record. Group 1.
2. The summary claim check skips the buyer's own device and negated or excluded specs, and accepts Arabizi or Arabic
   "new" where the condition is evidenced. Keep the rejected summary in the record. When the summary is rejected,
   the replacement keeps the not-found, two-item, sort and substitute statements. Group 1 or 2.
3. An out-of-scope category gate (consoles, delivery quotes): N16. Group 1 (a wrong answer the buyer sees).
4. Model timeouts on needs requests (N10): Group 2.

These are proposals for the issue owner. Nothing was changed in `app/scout`.

## Method

- **Set.** `new-set.json` and `new-set-expectations.json` were checked against the SHA-256 values in the #481
  sealing comment before use (both matched). The expectations were copied in only after all 16 runs had finished.
- **Runs.** `eval/run_scout.py` arm A, catalogue-first, `--catalog-run 20261130T105604Z-20de33`: the newest published
  full daily run (49 shops, 48 with snapshots), fetched read-only into this worktree's own `var/scout-catalog`. The
  inference config was `var/inference-sol62.json` (effort medium), copied from the main checkout. The runs went
  sequentially from 23:49 to 00:09 UTC on 30 Nov-1 Dec, outside 01:00-02:30. Each run was one buyer ledger job.
  None crashed, and none was re-run. The runs reported these statuses:
  - offers: 10
  - checked_unavailable: 3 (N02, N07, N09)
  - no_match: 1 (N01)
  - clarify: 1 (N13)
  - fallback: 1 (N10)
- **Grading.** `eval/grade_blind.py`, the #460 settings: rubric v2 (sha256 `a816623d566e…`), g1 Gemini 4 Carbon and
  g2 Grok 4.7 on every dossier, and the Qwen 4 Max tie-break where they disagreed (6 answers). All three at effort
  low with a 30 s timeout. The seed was drawn at random before grading and is in `grades/sealed.json`. Command:

  ```
  python eval/grade_blind.py grade --runs acceptance/scout/after-fixes-481/runs/sol62.jsonl.gz \
    --requests acceptance/scout/after-fixes-481/new-set.json \
    --expectations acceptance/scout/after-fixes-481/new-set-expectations.json \
    --out acceptance/scout/after-fixes-481/grades --name after481 --max-usd 2 --seed <seed> --workers 6
  python eval/tables_481.py acceptance/scout/after-fixes-481/grades/grades.json --out acceptance/scout/after-fixes-481/grades
  ```
- **One grading code change.** On the first pass, N04, N06 and N11 were refused locally as `input_too_large`, at no
  cost. Since #478, a dossier can hold up to 36,000 characters, which with the 9.5 KB rubric and JSON framing goes
  over the 48,000-byte input cap. `MAX_INPUT_BYTES` was raised to 64,000, and the same command was run again with the
  same seed. The 13 graded answers came from the cache unchanged (the cap isn't part of the cache key), and only the
  three dossiers were graded. #289 was not affected: its dossiers were cut at 400 characters.

## Cost

| Item | Settled (USD) | Uncertain (USD) |
|---|---:|---:|
| 16 runs (`runs/sol62-summary.json`) | 1.758 | 2.030 (reservations kept for 7 timed-out calls) |
| Grading, first pass (16 refusals at no cost, 13 graded) | 0.742 | 0.240 |
| Grading, second pass (3 dossiers, 7 calls; `grades/calls.jsonl`) | 0.235 | 0 |
| **Total** | **2.735** | 2.270 |

The estimate before the runs was about USD 2.1 (16 × 0.09 plus a grading estimate of 1.16). The real cost is between
USD 2.74 and USD 5.00, under the USD 6 cap. Every model call was reserved and settled in the shared ledger. The
first grading pass's `calls.jsonl` was overwritten by the second, so its figures come from that pass's console
summary.

## Limitations

- **One pass, 16 requests.** The intervals are wide. #289's pass 2 moved A's PASS count by 1 of 20.
- **Grader agreement is low on this set.** Over 16 answers, g1 and g2 agreed on 68.8% of verdicts (kappa 0.50) and
  68.8% of misleading flags (kappa 0.09), against 85.9% (0.70) and 90.3% (0.79) on the #289 pool. Most
  disagreements are about the finding 1 caveats, which the dossier can't show the wording for. 6 of 16 answers were
  decided by the tie-break grader.
- **The set was written by the same model family as the scout** (#481).
- **The page re-reads used for finding 1 are 1 Dec copies,** not the run's own captures. N07's Abed Tahan page could
  not be re-read (`RATE_LIMITED`). The same theme text is on N03's page at the same shop.

## Files

- `new-set.json`, `new-set-expectations.json`: the sealed set (hashes as in #481).
- `runs/sol62.jsonl.gz`: the 16 full run records, one `{"model", "arm", "id", "set", "record"}` per line. They
  were scanned for secret values and patterns before writing. `runs/sol62-summary.json` holds the per-run rows.
- `grades/`: `grades.json` (final grade, how it was decided, and each grader's grade and note), `tables.md` and
  `tables.json` (this table, per request, and agreement), `summary.md`, `dossiers/`, `sealed.json`, `cache.jsonl`
  and `calls.jsonl`.
