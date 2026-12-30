# #308 second pass: TechScout A and C on holdout-20, pass 1 against pass 2

Pass 1 is the scored #289 run (graded in #460). Pass 2 is a **repeat run on the same locked code, model and catalogue snapshot some hours later, with live shop pages read again**: it measures consistency, not a fresh blind test. Counts with Wilson 95% intervals. Misleading answers are also FAILs. Useful answers and correct refusals are separate measures.

## Verdicts per design and pass

| Design | Pass | Graded | PASS | PARTIAL | FAIL | Misleading | Useful answer | Correct refusal |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A | 1 (#289) | 20 | 17 (0.64-0.95) | 2 (0.03-0.30) | 1 (0.01-0.24) | 1 (0.01-0.24) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| A | 2 (repeat) | 20 | 16 (0.58-0.92) | 2 (0.03-0.30) | 2 (0.03-0.30) | 2 (0.03-0.30) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| A | **both (40 runs)** | 40 | 33 (0.68-0.91) | 4 (0.04-0.23) | 3 (0.03-0.20) | 3 (0.03-0.20) | 28 (0.55-0.82) | 8 (0.10-0.35) |
| C | 1 (#289) | 20 | 15 (0.53-0.89) | 3 (0.05-0.36) | 2 (0.03-0.30) | 2 (0.03-0.30) | 14 (0.48-0.85) | 4 (0.08-0.42) |
| C | 2 (repeat) | 20 | 14 (0.48-0.85) | 4 (0.08-0.42) | 2 (0.03-0.30) | 2 (0.03-0.30) | 12 (0.39-0.78) | 4 (0.08-0.42) |
| C | **both (40 runs)** | 40 | 29 (0.57-0.84) | 7 (0.09-0.32) | 4 (0.04-0.23) | 4 (0.04-0.23) | 26 (0.49-0.78) | 8 (0.10-0.35) |

## Per-request agreement between the passes

| Design | Requests graded in both | Same verdict | Same PASS / not PASS | Changed |
|---|---:|---:|---:|---|
| A | 20 | 16 | 17 | H03 FAIL -> PASS, H04 PASS -> PARTIAL, H05 PASS -> FAIL, H18 PARTIAL -> FAIL |
| C | 20 | 16 | 19 | H02 PARTIAL -> FAIL, H14 FAIL -> PARTIAL, H15 PASS -> FAIL, H20 FAIL -> PARTIAL |

## Paired A against C (PASS or not, same request and pass)

| Pairs | Count | Both PASS | Neither | A only | C only | A - C | Exact McNemar p (two-sided) |
|---|---:|---:|---:|---:|---:|---:|---:|
| pass 1 | 20 | 12 | 0 | 5 | 3 | +2 | 0.7266 |
| pass 2 | 20 | 11 | 1 | 5 | 3 | +2 | 0.7266 |
| both passes | 40 | 23 | 1 | 10 | 6 | +4 | 0.4545 |

A only: H02 (pass 1), H04 (pass 1), H11 (pass 1), H14 (pass 1), H20 (pass 1), H02 (pass 2), H11 (pass 2), H14 (pass 2), H15 (pass 2), H20 (pass 2). C only: H03 (pass 1), H08 (pass 1), H18 (pass 1), H05 (pass 2), H08 (pass 2), H18 (pass 2).

## Cost and latency per pass (scout runs; settled in the shared ledger)

| Design | Pass | Runs | USD | USD per run | Mean s | Median s | Max s | Statuses |
|---|---|---:|---:|---:|---:|---:|---:|---|
| A | 1 | 20 | 1.66 | 0.0829 | 38.9 | 41.4 | 62.3 | checked_unavailable 3, clarify 2, impossible 2, offers 13 |
| A | 2 | 20 | 1.70 | 0.0850 | 38.9 | 39.9 | 64.9 | checked_unavailable 2, clarify 2, impossible 2, offers 14 |
| C | 1 | 20 | 1.00 | 0.0500 | 45.0 | 48.5 | 54.6 | checked_unavailable 1, clarify 2, impossible 2, offers 15 |
| C | 2 | 20 | 1.02 | 0.0510 | 45.0 | 48.0 | 60.8 | checked_unavailable 2, clarify 2, impossible 2, offers 14 |

## A's lead

PASS difference A - C: pass 1 +2, pass 2 +2, both passes +4 of 40. In pass 2 the lead **holds**.
