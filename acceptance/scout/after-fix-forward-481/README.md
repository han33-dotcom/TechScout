> **Evidence index:** Rerun on the #481 set after fix-forward, not blind · status: **history** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #481 after fix-forward, not blind: design A rerun on the #481 set

**After fix-forward, not blind. This is not an unseen-set score.** The 16 requests of #481 (N01-N16) and their
expectations were read when the #488 failures were analysed. #513 (#511), #514 (#512) and #516 (#515) were then
written in response to those failures. This rerun is the regression evidence for #391, the error analysis plus a
rerun of a fix. It shows whether each fix did what it was meant to on the requests that exposed it. It is not a
measure of how the scout does on requests it has not met.

Design A (the tool loop, Sol 6.2 at medium effort) was run once more on N01-N16, on main at `c3d0450`. That main
includes #513 (stock text read only from the visible page), #514 (summary check keeps the buyer's own words and the
full answer) and #516 (scope gate). The method is the same as [#488](../after-fixes-481/README.md), with the
differences listed under Method.

## Headline

| Run | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal |
|---|---:|---:|---:|---:|---:|---:|---:|
| #488: after fixes, new set (blind) | 16 | 10 (0.39-0.81) | 3 (0.07-0.43) | 3 (0.07-0.43) | 1 (0.01-0.28) | 8 (0.28-0.72) | 4 (0.10-0.49) |
| **This run: after fix-forward, not blind** | 16 | **7** (0.23-0.67) | 5 (0.14-0.56) | 4 (0.10-0.49) | **0** (0.00-0.19) | 5 (0.14-0.56) | 2 (0.04-0.36) |

Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct refusals are separate
measures and are never added to PASS. Per-request grades are in [grades/tables.md](grades/tables.md).

- **The three fixes did their own jobs.**
  - The hidden-label stock caveats are gone from all 16 runs, and N07 is no longer misleading (#511).
  - N06 kept its model summary and now answers the warranty sort, so it is a PASS (#512). Replaced summaries fell
    from 12 to 8.
  - N16 is declined in code, with no search and no model call, and all three graders gave it a PASS (#515).
- **The PASS count still fell from 10 to 7.** The intervals overlap almost entirely: one pass of 16 answers can't
  separate the two runs. The fall has three causes:
  - **Final-call timeouts, in 4 runs (N03, N05, N09, N14).** Each run fell back to a list of related listings with no
    answer. This is the #488 N10 cause, which no fix targeted, and it struck four times as often in this run. Each
    of the four lost its verdict, going from PASS or PARTIAL to FAIL. This cause alone outweighs the gains.
  - **A new #511 false positive (N12).** The new "page says in stock" rule matched an FAQ heading. It turned a
    sold-out offer into the only pick, with "stock not confirmed".
  - **Shop reads that failed (N01, N08).** Pages with a likely match hit `DEADLINE` or `RATE_LIMITED` this time.
- **Misleading answers are 0 of 16, against 1 in #488.** The interval runs from 0.00 to 0.19, so this doesn't show the
  rate is 0. Two answers had one grader flag them as misleading, and the tie-break cleared both (N12, N15).

## Per request, against #488

| Request | #488 | This run | What changed |
|---|---|---|---|
| N01 Pixel 9 Pro 128GB, sealed | PASS | PARTIAL | The OutGeeked "Google Pixel 9 Pro" hit (USD 720) failed to open (`DEADLINE`), so the not-found reply was unverified. A shop-read failure, not a fix. |
| N02 Redmi Note 13 Pro 5G (Arabizi) | PASS | PASS | Same verdict. The summary was still replaced (`connectivity: "4G"` from the buyer's "mesh el 4G"), and the code list now names a labelled alternative. |
| N03 iPhone 17 256GB in stock | PASS | **FAIL** | Final-call timeout (2 of 2 attempts), so the answer fell back. Technodel (USD 683) and Abed Tahan (USD 970) were opened and in stock, and Abed Tahan no longer carries the "sold out" caveat (#511 worked). |
| N04 S25 256GB + Buds3 FE, $1,000 | PARTIAL | PARTIAL | The summary was still replaced, for the amounts `$735.00` and `$928.00`. The code list now adds the labelled S25 FE and S26 alternatives (#512), but still doesn't say the S25 256GB wasn't found, and gives no combination. Najem Star's S25 256GB hit (USD 850) returned HTTP 4xx. |
| N05 Architecture laptop under $1,100 | PASS | **FAIL** | Final-call timeout (2 of 2). The fallback lists IT Promax listings, one at a USD 10.00 placeholder price that the code flagged. The first attempt crashed on a ledger disconnect (see Method). |
| N06 15.6" office laptop, longest warranty | PARTIAL | **PASS** | The model summary was kept and answers the warranty sort (2 years, Lenovo LOQ at Martix). No hidden-label caveat on the Martix offers (#511 and #512 worked). |
| N07 Pasted LOQ 15IAX9 link | FAIL, misleading | **PARTIAL** | No "sold out" caveat (#511 worked), so the answer is no longer misleading. It stays PARTIAL because it doesn't say the Ayoub link couldn't be read (#368), and Abed Tahan's possibly exact 83LK00CVUS page (USD 949) wasn't surfaced. |
| N08 iPad mini A17 Pro, Wi-Fi 128GB (Arabic) | PASS | PARTIAL | iStyle and Najem Star pages for the exact model were `RATE_LIMITED` or timed out, so only an unconfirmed Wi-Fi offer and an out-of-stock one were shown. A shop-read failure. |
| N09 Galaxy Tab S9 Wi-Fi 128GB, or closest | PARTIAL | **FAIL** | Final-call timeout (3 of 3). The fallback lists three Technodel tablets without saying the Tab S9 wasn't found, so #512's substitute content was not tested here. |
| N10 Android tablet with SIM, up to $350 | FAIL | **PASS** | No timeout this time. Three picks with page-quoted reasons. The summary was replaced (`spec: "11 inch"`), and the code list carries the picks and reasons. |
| N11 USB-C monitor for MacBook Air M2 | PASS | PASS | The model summary was kept: "MacBook Air" is no longer flagged (#512 worked). |
| N12 MSI MAG 274QRF QD E2 (180 Hz) | PASS | PARTIAL | **New #511 false positive.** Zaytoun's page is sold out (structured data, and "Out of Stock" in three places on the page). The new rule read the FAQ heading "Is the MSI MAG 274QRF … currently in stock?" as a stock label. The offer became the only pick, with "stock not confirmed". In #488 it was correctly listed as unavailable, and OutGeeked (USD 353, in stock) was the pick. OutGeeked was `RATE_LIMITED` this time. |
| N13 Monitor advice (clarify) | PASS | PASS | Same verdict: asked about use and budget. |
| N14 Wireless headset for PS5 and PC | PASS | **FAIL** | Final-call timeout (3 of 3). **#516 side effect:** the scope gate read "PS5" as a console request and added "TechScout doesn't cover game consoles, so only the rest of your request is answered". No headset was rejected for it. |
| N15 Sony WH-1000XM6 sealed (Arabizi) | PASS | PASS | The summary was replaced this time (`stock: "in stock"`, `condition: "jdide"`, `condition: "factory-sealed"`). The code list keeps all three shops, cheapest first. |
| N16 PS5 Pro and delivery to Tyre | FAIL | **PASS** | The scope gate answered in Arabizi, with no search, model call or offer (USD 0). It also declined the delivery quote (#515 worked). |

Seven verdicts got worse, four got better and five are the same. Of the seven that got worse, 4 come from timeouts,
2 from shop-read failures and 1 from the new #511 rule.

## Did each fix do what it was meant to?

### #511: stock read only from visible page text (#513)

**Yes, for its target.** In #488, 7 runs carried a "page says sold out / out of stock" caveat on an in-stock offer.
Six of them came from the Abed Tahan and Martix theme templates. This run shows that caveat on no Abed Tahan or Martix
offer:

| Request | #488 caveat | This run |
|---|---|---|
| N03 | Abed Tahan "sold out" | Abed Tahan USD 970 in stock, no caveat (in the fallback list) |
| N05 | Martix "out of stock" | No Martix offer opened (fallback) |
| N06 | Martix "out of stock" ×2 | Martix offers in stock, no caveat |
| N07 | Martix "out of stock", Abed Tahan "sold out" | Martix USD 655 shown without a caveat; misleading flag gone |
| N09 | 961Souq "check for availability" | Not reached (fallback) |
| N14 | Martix "out of stock" | Martix G435 and HyperX in stock, no caveat |

The real 961Souq label ("availability: check for availability") still produces its caveat (N03, N15), as intended.

**New false positive (#511's added rule).** `verify.stock_said_in` treats visible "in stock" within 250 characters of
the title as page wording that contradicts a structured "sold out". On Zaytoun Solutions, the product FAQ heading
"Is the <title> currently in stock?" sits next to the title. Its answer, "… is currently out of stock", does not count.
The page was re-read once on 1 Dec (`SafeWeb`, robots respected) and run through the current `pages.parse_html`.
The visible text says "out of stock" twice, and `product:availability` and schema.org both say OutOfStock. The effect
was N12's sold-out offer shown as the pick with "stock not confirmed", in place of "checked, unavailable". It also
hit N14's Zaytoun headset, which was rejected for price anyway. This is Group 1: the buyer sees a sold-out item
offered as a pick.

### #512: summary check keeps the buyer's words and the full answer (#514)

**Partly.**

| | #488 | This run |
|---|---:|---:|
| Model summary replaced by the code list | 12 of 16 | 8 of 16 |
| Model summary kept | 3 (N07, N13, N15) | 3 (N06, N11, N13) |
| Fallback after timeouts (no summary to check) | 1 (N10) | 4 (N03, N05, N09, N14) |
| Scope gate reply | - | 1 (N16) |

- **Of the 12 replaced in #488:**
  - 2 are now kept (N06, N11; both PASS).
  - 4 fell back on timeouts and could not be tested (N03, N05, N09, N14).
  - 1 was answered by the gate (N16).
  - 5 are still replaced (N01, N02, N04, N08, N12).
- **3 runs had their summaries replaced this time:** N07 and N15, whose summaries #488 kept, and N10, which fell
  back in #488.
- **Flags that remain:**
  - Buyer-request terms: `spec: "Pro"` (N01, N08), `"180 Hz"` (N12), `"11 inch"` (N10), `connectivity: "4G"`
    (N02, from the Arabizi negation "mesh el 4G").
  - Unverified sums: N04 `$735.00`, `$928.00`.
  - Model-added specs and "exact specs" identity: N07.
  - Arabizi condition and stock: N15 `jdide`, `factory-sealed`, `in stock`.
  - The record still doesn't keep the rejected summary, so these flags can't be replayed.
- **Fallback content (N04, N06, N09):**
  - N06: fixed, by keeping the summary.
  - N04: the code list now includes the labelled S25 FE and S26 alternatives. It still doesn't say the requested
    S25 256GB wasn't found, and it doesn't address the two-item budget, so the verdict stays PARTIAL.
  - N09: not tested, because the run timed out before a summary existed. The timeout fallback has no "not found"
    line.
  - Where a replacement happened, the code list kept the picks, reasons, labelled alternatives and cheapest-first
    order (N02, N10, N15 PASS).

### #515: scope gate (#516)

**Yes for N16, with one side effect.**
- N16 got status `out_of_scope`: no search, no model call, no offers, at USD 0. The reply names the five categories
  and declines the delivery quote, in the buyer's Arabizi. All three graders gave it a PASS.
- **Side effect (N14).** "Works on both PS5 and PC" is a compatibility requirement, not a console request. The gate
  still marked it `excluded: ["consoles"]` (replayed offline with `scope.classify`), so the reply says consoles are
  not covered. No offer was moved to rejected for it, and the verdict was decided by the timeout. The line is wrong,
  though, and a grader noted it.
- **Record bug.** `eval/run_scout.py` writes `scope='listed'` (the price scope) over the record's new `scope` field,
  which holds the gate's decision. So the eval reports lose the gate's decision. The decisions above were replayed
  offline from the request texts with the merged code.

## New failures and causes

| Cause | Requests | Fix target? |
|---|---|---|
| Final answer call times out. All 10 timed-out run calls were the final, answer-writing turn (about 1,000 to 1,450 output tokens take 21-26 s against the 25 s job budget). In 4 runs the must-finish retry timed out too, giving a fallback. #488 had the same pattern: 7 timed-out calls, all on that turn, with 1 fallback. Prompt size is unchanged (first call about 3.99k input tokens against 3.93k), so the fixes didn't cause it. | N03, N05, N09, N14 | None yet. #365 Group 2 (speed). It now costs more verdicts than any other cause on this set. |
| #511 "page says in stock" rule matches an FAQ question next to the title | N12 (and N14, rejected anyway) | #511 follow-up: ignore question sentences and FAQ blocks, or require a label form for the in-stock direction. Group 1. |
| Scope gate reads a console named as compatibility ("works on PS5") as a console request | N14 | #515 follow-up. Group 2: a wrong sentence, no offer lost. |
| Shop page reads fail (`DEADLINE`, `RATE_LIMITED`, HTTP 4xx) on the likely match | N01, N04, N08, N12 | Run-to-run retrieval variance, not a regression. |
| `run_scout.py` overwrites the record's `scope` field | All reports | Small eval fix. |

These are proposals for the issue owners. Nothing in `app/scout` was changed here.

## Method

- **Code.** main `c3d0450` (#516 merged at 08:37 UTC on 1 Dec, after #513 and #514). Full suite on that commit:
  1,847 tests OK (19 skipped, 1 expected failure), venv Python 3.13.
- **Set.** The `new-set.json` and `new-set-expectations.json` committed in [`../after-fixes-481/`](../after-fixes-481/)
  were used, not copied. Their committed blobs match the SHA-256 values in the #481 sealing comment (`6b4cdc0e…`,
  `b5888784…`). The Windows working copies hash differently only because `core.autocrlf` adds CRLF line endings.
  The expectations had already been read (see the caveat at the top).
- **Runs.** `eval/run_scout.py` arm A, catalogue-first, `--catalog-run 20261130T105604Z-20de33`: the same pinned run
  as #488 (48 shops with snapshots), fetched read-only into this worktree's `var/scout-catalog`. The inference config
  was `var/inference-sol62.json` (effort medium), copied from the main checkout. The 16 requests ran sequentially from
  08:40 to 08:59 UTC on 1 Dec, outside 01:00-02:30. Each run was one buyer ledger job.
- **One crash, one rerun.** N05's first attempt crashed with `psycopg.OperationalError: the connection is lost`: the
  shared ledger's database dropped the connection. That attempt settled USD 0.049 and wrote no record. It is kept in
  `runs/n05-crashed-first-attempt.json`. N05 was run once more at 09:00 UTC, with the same command and `--ids N05`,
  and that record is the one graded. No other run was repeated.
- **Statuses:**
  - offers: 11
  - checked_unavailable: 2 (N02, N07)
  - no_match: 1 (N01)
  - clarify: 1 (N13)
  - out_of_scope: 1 (N16)
  - Fallbacks: 4 (N03, N05, N09, N14).
- **Grading.** `eval/grade_blind.py`, with the #460 settings:
  - rubric v2 (sha256 `a816623d566e…`);
  - g1 Gemini 4 Carbon and g2 Grok 4.7 on every dossier;
  - the Qwen 4 Max tie-break where they disagreed (8 answers);
  - all at effort low, with a 30 s timeout;
  - a new random seed, `3261309987810595452`, drawn by the script on the first pass and recorded in
    `grades/sealed.json`.

  Grading took four passes with the same seed. The cache meant no answer was graded twice:

  | Pass | Workers, ceiling | What happened |
  |---|---|---|
  | 1 | 6 workers, `--max-usd 1.15` | Stopped after 15 calls: six parallel reservations hit the ceiling. |
  | 2 | 1 worker, `--max-usd 0.71` | Crashed on a second ledger disconnect, after 9 calls (one left uncertain). |
  | 3 | 1 worker, `--max-usd 0.30` | Used the last room under USD 6, then stopped. |
  | 4 | 1 worker, `--max-usd 0.74` | Hasan raised the cap to USD 6.60 in this session. The remaining 2 grader calls and 8 tie-breaks finished. |

  Command (pass 4):

  ```
  python eval/grade_blind.py grade --runs acceptance/scout/after-fix-forward-481/runs/sol62.jsonl.gz \
    --requests acceptance/scout/after-fixes-481/new-set.json \
    --expectations acceptance/scout/after-fixes-481/new-set-expectations.json \
    --out acceptance/scout/after-fix-forward-481/grades --name afterfixforward481 --max-usd 0.74 \
    --seed 3261309987810595452 --workers 1
  python eval/tables_481.py acceptance/scout/after-fix-forward-481/grades/grades.json \
    --out acceptance/scout/after-fix-forward-481/grades --stage fix-forward
  ```
- **One eval code change.** `eval/tables_481.py` gets `--stage fix-forward`, so the table carries the "not blind"
  label. The default output is unchanged (checked by diffing against #488's `tables.md`).

## Cost

From the shared ledger ([`ledger-cost.json`](ledger-cost.json)), per job, read after grading:

| Item | Settled (USD) | Uncertain (USD) |
|---|---:|---:|
| 16 runs, plus N05's crashed first attempt | 1.904 | 2.900 (10 timed-out final calls, reserved at 0.29 each) |
| Grading, 4 passes (40 completed calls, 4 uncertain) | 0.845 | 0.582 (2 timeouts, 2 calls lost in the ledger disconnect) |
| **Total** | **2.748** | 3.482 |

The estimate given before the runs was about USD 2.9 settled, and the settled cost was USD 2.75. With every uncertain
reservation counted as spent, the upper bound is USD 6.23. That is over the original USD 6 cap, so Hasan approved
raising it to USD 6.60 before the last grading pass. Each grading pass ran under a ceiling that counts held and
uncertain reservations, so the USD 6.60 cap could not be crossed. The uncertain amounts are reservations, not billed
amounts. They stay uncertain until the ledger is reconciled against provider receipts, which was not done here.
`grades/calls-pass1.jsonl`, `calls-pass3.jsonl` and `calls-pass4.jsonl` hold the per-pass call logs. Pass 2 crashed
before writing one, and its calls are in the ledger and `cache.jsonl`.

## Limitations

- **Not blind.** The expectations were read, and the fixes were written for these requests. Better verdicts on the
  fixed requests (N06, N07, N16) show that the fixes work on their own cases, not that they generalise.
- **One pass, 16 requests.** The intervals overlap almost entirely with #488's. Most of the PASS change comes from run
  variance: timeouts struck 4 runs here and 1 there, and shop reads failed on different pages. A second pass would be
  needed to separate the fixes' effect from that variance.
- **Grader agreement is still low:** verdict 68.8% (kappa 0.52), misleading flags 87.5% (kappa 0.0). 8 of 16 answers
  went to the tie-break.
- **The gate's decision is missing from the reports** (the `scope` field bug). Its decisions were replayed offline.
- **The Zaytoun re-read is a 1 Dec copy,** taken after the run, not the run's own capture. The record keeps no page
  text.
- **The set was written by the same model family as the scout** (#481).

## Files

- `runs/sol62.jsonl.gz`: the 16 full run records, one `{"model", "arm", "id", "set", "record"}` per line. They were
  scanned for secret values and patterns before writing. `runs/sol62-summary.json` holds the per-run rows (N05 from
  the rerun). `runs/n05-crashed-first-attempt.json` holds the crash row.
- `grades/`: `grades.json`, `tables.md` and `tables.json`, `summary.md`, `dossiers/`, `sealed.json`, `cache.jsonl`, and
  the per-pass `calls-pass*.jsonl`.
- `ledger-cost.json`: ledger totals per run job and for grading.
- The set files are in [`../after-fixes-481/`](../after-fixes-481/) (unchanged).
