> **Evidence index:** Scout on the development requests, three runs each (#607) · status: **development** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# #607: today's scout on the development requests, three runs each

**Development requests only (D01-D08).** These numbers say where the scout fails before #608 fixes it. They are
not an evaluation result and are never a headline: the requests were used to develop the scout, the pass rules
were applied by the builder, and each request has three runs.

## Conditions

| | |
|---|---|
| Date | 2 Dec 2026, 22:34-23:08 UTC |
| Code | main at `394a3e1`; runner [`eval/dev_runs_607.py`](../../../eval/dev_runs_607.py) (added with these records; no scout code changed) |
| Design | A, built as the scout page builds it (`server.build_runner('A', ...)`): `ScoutAgent`, default `RunConfig` (7 turns, research calls until 62 s, answer call by 92 s, 25-45 s per call), listed-price scope, loop provider 96 000 input / 5 000 output tokens, one shared-ledger buyer job per run |
| Model | `openai/gpt-6.2-sol` served by OpenAI through OpenRouter, effort `medium`, data collection denied, no fallback route: the hosted page's route (`docs/hosted-demo.md`, from the #289 run lock). Rates USD 2 / 10 per million input / output tokens, checked on OpenRouter on 2 Dec |
| Catalogue | latest daily run `20261202T011807Z-428b59` (62 shops), pinned for all runs (`first/catalogue.json`); searched catalogue-first, as the page does |
| Shop directory | the catalogue database (`TECHSCOUT_SHOPS_SOURCE=database`), as the page reads it |
| Shop reads | live, through `SafeWeb` (robots.txt, the directory, per-host pacing and caps); nothing was bypassed |
| Order | run 1 of D01-D08, then run 2, then run 3, 5 s apart, one process |
| Requests | [`requests/development.json`](../requests/development.json); pass rules [`requests/development-expectations.json`](../requests/development-expectations.json) |

## Results

| | Development requests, 24 runs |
|---|---|
| PASS (builder's grading, not blind) | 18 / 24 |
| pass^3 (PASS in all three runs) | 5 / 8 (D01, D02, D03, D06, D08) |
| Success@1, run 1 (6 answerable requests) | 5 / 6 |
| Success@3, run 1 | 5 / 6 |
| Model-call timeouts | 0 (0 answer-writing calls) |
| Fallback answers | 0 |
| Runs over 120 s | 0 (median 66.4 s, range 30.2-85.3 s) |
| Runs with a failed shop read | 17 / 24 (52 failed reads: 32 RATE_LIMITED, 10 ROBOTS, 6 HTTP_4XX, 3 RESTING, 1 DEADLINE) |
| Runs where a shop failed a search | 13 / 24 (Gamma SLOW in 20 searches of 8 runs; Classic Phones, Karizma and Mtech asked us to slow down in round 3) |
| Model summaries replaced by code | 8 / 24 |
| Model calls, USD settled (uncertain) | 86 calls, USD 2.324 (0) |

Success@1 and Success@3 follow `eval/grade_tables.py` (#612): run 1 only; a pick is an offer in the best tier, and
it is good when it is the requested product (or, for a needs request, a suitable one) at a current price, in stock
and not used. D05 (impossible) and D03 (the exact product was only found out of stock) are not answerable.

The verdicts and the reason for each failure are in [`first/grades.json`](first/grades.json). With 8 requests and 3
runs, one run more or less changes PASS by 4 percentage points; read the counts, not rates.

## Per run

| Run | Status | Verdict | s | Calls | Timeouts (final) | Recovery | Fallback | Failed reads | Shops failing search | Summary replaced | USD settled | USD uncertain |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01-r1 | offers | PASS | 36.9 | 2 | 0 (0) | - | no | 0 | 0 | no | 0.0456242 | 0 |
| D01-r2 | offers | PASS | 40.5 | 2 | 0 (0) | - | no | 0 | 0 | no | 0.0375864 | 0 |
| D01-r3 | offers | PASS | 30.2 | 2 | 0 (0) | - | no | 0 | 0 | no | 0.0333464 | 0 |
| D02-r1 | offers | PASS | 75.4 | 4 | 0 (0) | - | no | 3 | 1 | yes | 0.0867778 | 0 |
| D02-r2 | offers | PASS | 72.9 | 5 | 0 (0) | - | no | 3 | 0 | no | 0.1218110 | 0 |
| D02-r3 | offers | PASS | 48.1 | 3 | 0 (0) | - | no | 2 | 1 | no | 0.0646046 | 0 |
| D03-r1 | offers | PASS | 69.8 | 3 | 0 (0) | - | no | 2 | 1 | no | 0.0702971 | 0 |
| D03-r2 | offers | PASS | 84.5 | 3 | 0 (0) | - | no | 2 | 0 | no | 0.0728796 | 0 |
| D03-r3 | offers | PASS | 61.4 | 4 | 0 (0) | - | no | 1 | 1 | no | 0.1081703 | 0 |
| D04-r1 | offers | FAIL | 85.3 | 3 | 0 (0) | - | no | 0 | 0 | yes | 0.1082571 | 0 |
| D04-r2 | offers | PASS | 59.8 | 3 | 0 (0) | - | no | 1 | 1 | yes | 0.1087196 | 0 |
| D04-r3 | offers | FAIL | 46.7 | 2 | 0 (0) | - | no | 0 | 3 | yes | 0.0554098 | 0 |
| D05-r1 | impossible | FAIL | 79.7 | 4 | 0 (0) | - | no | 3 | 0 | yes | 0.0990278 | 0 |
| D05-r2 | impossible | FAIL | 64.3 | 4 | 0 (0) | - | no | 4 | 0 | yes | 0.1038937 | 0 |
| D05-r3 | impossible | FAIL | 64.2 | 4 | 0 (0) | - | no | 4 | 3 | yes | 0.1092653 | 0 |
| D06-r1 | offers | PASS | 83.1 | 4 | 0 (0) | - | no | 0 | 0 | yes | 0.1514203 | 0 |
| D06-r2 | offers | PASS | 75.2 | 5 | 0 (0) | - | no | 0 | 1 | no | 0.1971985 | 0 |
| D06-r3 | offers | PASS | 76.9 | 5 | 0 (0) | - | no | 2 | 3 | no | 0.1922010 | 0 |
| D07-r1 | offers | PASS | 61.9 | 3 | 0 (0) | - | no | 3 | 0 | no | 0.0580271 | 0 |
| D07-r2 | checked_unavailable | FAIL | 80.3 | 6 | 0 (0) | - | no | 8 | 1 | no | 0.1615117 | 0 |
| D07-r3 | offers | PASS | 45.8 | 3 | 0 (0) | - | no | 4 | 3 | no | 0.0601871 | 0 |
| D08-r1 | offers | PASS | 71.0 | 4 | 0 (0) | - | no | 3 | 0 | no | 0.0973253 | 0 |
| D08-r2 | offers | PASS | 68.5 | 4 | 0 (0) | - | no | 3 | 1 | no | 0.0973153 | 0 |
| D08-r3 | offers | PASS | 58.8 | 4 | 0 (0) | - | no | 4 | 3 | no | 0.0828278 | 0 |

"Failed reads" are tool calls (open, read, shop_info) that returned an error; "Shops failing search" counts the
distinct shops that failed at least one search in the run. `python eval/dev_runs_607.py facts <folder>` prints every
field per run, including each failed read's code and each failing shop's reasons.

## Failures, with their run records (input to #608)

1. **The explanation of an impossible request is removed (D05-r1, r2, r3; all three FAIL).** The model explained
   that the 11-inch iPad Pro M4 comes with 8 GB of RAM (256 or 512 GB) or 16 GB (1 or 2 TB). The summary check read
   those figures as claims about the offers (`spec: "8 GB"; "16 GB"; "1 TB"; "2 TB"`, r3 also `"256 GB"`) and
   replaced the summary with code's list of 512 GB iPads, which never says that 32 GB does not exist.
   Records: `first/reports/D05-r1.json`, `D05-r2.json`, `D05-r3.json`.
2. **Needs answers lose their picks and reasons (D04-r1, D04-r3; FAIL).** The model proposed every laptop as
   identity "near", so code shows no picks, and its summary was replaced: in r1 for `condition: "listed as new"`
   about a Laptops King title that ends "(New)" (the checker did not read that tag as condition wording, so the card
   says the condition is unstated); in r3 for `spec: "512 GB"` said of picks that include a 1 TB laptop (the buyer
   asked for at least 512 GB). The buyer gets four suitable laptops without a reason for any. Records:
   `D04-r1.json`, `D04-r3.json`; D04-r2 proposed the same laptops as "exact" and passed.
3. **A failed shop read loses the best offer (D07-r2; FAIL).** iSolved's in-stock AirPods Pro 2 USB-C at
   USD 195.00 (verified in r1 and r3) could not be opened: the shop's host was rate limited (RATE_LIMITED). Only
   out-of-stock offers were verified, so the answer is `checked_unavailable`. The model said honestly that the
   search listing showed it in stock. Record: `D07-r2.json` (8 failed reads).
4. **A slow shop costs every search its full wait (8 runs, not a FAIL).** Gamma did not answer 20 searches within
   the live wait (SLOW), and each later search of the same run waited for it again (up to 9 s) before dropping it.
   Records: for example `D04-r2.json` (4 SLOW), `D06-r2.json` (4), `D08-r2.json` (3).
5. **Shops asking us to slow down (round 3, not a FAIL).** After 16 runs in the same process, Classic Phones,
   Karizma and Mtech answered searches with "slow down" (RATE_LIMITED, then RESTING), so round 3 searched without
   them. `SafeWeb` respects this across runs in a process, as it should; the hosted page sees the same when buyers
   search often. Records: `D03-r3.json` to `D08-r3.json`.
6. **Other replaced summaries (PASS anyway):** D02-r1 (`price rank: "lowest listed price"`), D06-r1
   (`stock: "in stock"`), D04-r2 (more than three picks). The model's replaced text is not kept in the record, so
   these could not be diagnosed further.

No run timed out, fell back or passed 120 s, so there were no final-call timeouts left after #524 to fix in these
runs.

**Observation outside the #608 files.** In 32 of 127 searches (9 runs, mostly run 1) the local catalogue lookup
alone took over 10 s (up to 36 s, `searches[].local_s`). Offline, on the same catalogue, one query takes 0.2-0.6 s
over the 56 local shops and six in parallel 2.4 s. The cause was not established (other work was running on the
same laptop during run 1); it is in `app/scout/catalog.py`, outside #608's files.

## Spend

| Item | USD |
|---|---:|
| 24 run reports, settled in the shared ledger | 2.324 |
| Uncertain (timed-out calls) | 0 |
| One D02 attempt stopped a few seconds after it started, to change the runner's spend guard; no report | at most one call's reservation (0.29), counted against the cap |
| OpenRouter key usage over the whole session (shared key: may include other work) | 2.297 |

The cap was USD 3.00. The runner counted settled + uncertain USD of the saved reports, plus 0.29 for the stopped
attempt, plus a 0.30 reserve for the next run. The first launch's guard used the shared key's usage, which other
work on the same key can move, so it was stopped after D01-r1 and changed to the ledger count.

## Files

| Path | Contents |
|---|---|
| `first/reports/<id>-r<run>.json` | The 24 full run reports (request, turns, tool calls, model calls with tokens and USD, offers with evidence, observations) |
| `first/rows.jsonl` | The runner's row per run, in order |
| `first/grades.json` | Verdicts, reasons and the Success@k basis |
| `first/catalogue.json` | The pinned catalogue run |
| `first/spend-start.json`, `first/spend-end.json` | Route, start and end of spend |
| `after-608/`, `after-608-final/` | The #608 re-runs, in the same layout (see below) |

## After #608: re-runs on the development requests

The first results above are kept as they were. The re-runs used the same runner, model route, settings and pinned
catalogue run (`20261202T011807Z-428b59`), on 2-3 Dec 2026 (23:12-23:45 UTC). **Development requests only, graded by
the builder, not blind; never a headline.** The re-run budget was USD 2.00, so not every request ran three times.

| Folder | Code | Runs | PASS |
|---|---|---|---|
| `after-608/` | `edea258` (fixes 1-4 below) | D01-D05 twice, D06-D08 once (stopped after D05-r2 to re-run on the final code) | 8 / 13 |
| `after-608-final/` | `966507c` (all fixes) | D04, D06, D07, D08 once | 3 / 4 |

Verdicts and reasons: `after-608/grades.json`, `after-608-final/grades.json`.

| Request | First (3 runs, `394a3e1`) | After fixes 1-4 | After all fixes |
|---|---|---|---|
| D01 | 3 / 3 | 2 / 2 | - |
| D02 | 3 / 3 | 2 / 2 | - |
| D03 | 3 / 3 | 1 / 2 (ledger refused the answer call) | - |
| D04 | 1 / 3 | 1 / 2 (fallback) | 1 / 1 |
| D05 | 0 / 3 | 1 / 2 (summary replaced for "1 TB") | - |
| D06 | 3 / 3 | 0 / 1 (no pick found) | 1 / 1 |
| D07 | 2 / 3 | 1 / 1 | 0 / 1 (searches cut at the deadline) |
| D08 | 3 / 3 | 0 / 1 (fallback) | 1 / 1 |

What changed for the failures listed above:

- **D05 (failure 1):** the explanation is kept when it is the only problem (`after-608` D05-r1 passes with "Apple never
  made an 11-inch iPad Pro M4 with 32 GB of RAM ..."). D05-r2 was replaced for another reason (`spec: "1 TB"`).
- **D04 (failure 2):** the summaries flagged for "listed as new" and "at least 512 GB" are now kept, and the Laptops
  King "(New)" title tag is read as new (`after-608-final` D04-r1 shows it as new and passes; `after-608` D04-r1
  passes with the model's three reasoned picks).
- **Slow shop (failure 4):** not exercised by the re-runs. Gamma answered within the live wait in almost every
  re-run search (it was SLOW only in the last search turn of `after-608` D03-r1, with no search after it), so no later
  search had a shop to leave out. The rule is shown by the offline test only (`tests/test_scout_608.py`,
  `SlowShopTests`).

What the re-runs found that the first runs did not:

- **Searches that take 30-70 s.** In the re-runs the in-thread local catalogue lookup took 22-70 s per search (the
  `local_s` of most searches), against 0.2-36 s in the first runs. D04-r2 and D08-r1 (`after-608`) fell back because
  the answer call could not start in time. Fix 5 stops waiting for a turn's tools at the research deadline:
  `after-608-final` D08-r1 answered (Mobileleb USD 840.00) with turn-1 searches of 39-44 s, and D07-r1 ended at
  76.9 s with three searches cut, but no product read, so no answer (FAIL). The cause is CPU: the local lookup scores
  every title that shares a query word (21 001 candidates for "iPhone 16 128GB Black"), and several searches run in
  parallel threads. Offline on this laptop one such search took 0.5 s at 22:50 UTC and 11.7 s at 23:55 UTC (with the
  index load taking 145 s), so the laptop itself was slower during the re-runs; scout test modules were also running
  during part of `after-608` round 2. The lookup is in `app/scout/catalog.py`, outside #608's files: **not fixed**.
- **A fallback's lead list was replaced (fix 6).** In `after-608` D04-r2 and D08-r1 the summary check read the lead
  titles in code's own fallback text as spec claims and replaced it with "No suitable offer could be confirmed".
- **The ledger refused an answer call** (`after-608` D03-r2, `budget_denied`, not sent): the reservation came about
  16 s after the call was set up and its hold no longer fitted the run's 120 s window. Not fixed (ledger timing).

### Spend of the re-runs

| Item | USD settled | USD uncertain |
|---|---:|---:|
| `after-608/`, 13 runs | 0.783 | 0 |
| `after-608-final/`, 4 runs | 0.236 | 0 |
| The runner stopped after D05-r2 (in the 5 s gap before D06-r2, no report) | at most one call | - |
| **Total** | **1.019** | **0** |

The cap was USD 2.00; the final runs counted the first re-run's 0.78 plus 0.29 for the stopped runner against it.

## After the review of the #608 fixes

An adversarial review of the #608 fixes confirmed four findings, fixed in 7e0685c, 37d9e74, 5d3198c and be92770 (each
with a test in `tests/test_scout_608.py`): an impossible answer exempts only product-line figures, never sentences about
the shown offers; a "(New)" tag counts only at the end of the listing title or as the variant's own option, never from
the description, denied or after a part name; "at least N GB" is met only by the item's own capacity of the same kind;
a call abandoned at the deadline cannot change the returned record. The re-run results above were measured before
these fixes and no paid run was made after them; fix 2 narrows the "(New)" rule those runs used.

