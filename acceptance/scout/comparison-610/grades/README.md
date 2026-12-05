> **Evidence index:** Sealed comparison: grades and results · status: **headline** · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Comparison #610: blind grades and results (#614)

Graded on 4 Dec 2026 by `eval/grade_compare.py`. Graders: Gemini 4 Carbon and Grok 4.7, with Qwen4 Max as tie-break, all
at low effort through OpenRouter. The rubric is [rubric-comparison.md](../../rubric-comparison.md), and the rules are
the [protocol](../README.md) with Amendments 1 to 8. Code computed every number ([`eval/grade_tables.py`](../../../../eval/grade_tables.py)).
Full tables: [tables.md](tables.md). Every number and grade: [results.json](results.json), [grades.json](grades.json).
The dossier seed, recorded after grading: [sealed-seed.txt](sealed-seed.txt).

**Hand check (Amendment 6): grade the sample before reading further.** `grades.json` and `results.json` map each
dossier to its product.

## What was graded

| Part | Planned | Graded | Note |
|---|---:|---:|---|
| Run 1, Scout, ChatGPT strongest, Claude strongest, control: singles | 80 | 75 | 5 gaps |
| Run 1, the same four products: cards | 60 | 54 | 6 gaps |
| Repeats (Scout 40 singles, strongest 16 singles, cards 24) | 80 | 0 | dropped: money |
| Defaults (ChatGPT default, Claude default), singles | 40 | 0 | dropped: money |
| **All** | **260** | **129** | |

- **Dropped in the protocol's order** (section 2: the defaults first, then the repeats; never the two strongest). All 260
  replies were collected; the defaults and repeats were collected but not graded. **pass^3 is therefore not reported**
  for any product.
- **11 run-1 items are gaps**, neither pass nor fail: Claude strongest C02, C04, C11, C12, C13, S01, S07, S20; ChatGPT
  strongest C06; Scout S03, S17. **The gaps are not random.** They are the dossiers on which a grader timed out again
  and again (most of them long Claude Code transcripts), so Claude strongest's cards rest on 10 of 15.
- Decided by: both graders agreed on 77; tie-break on 47; tie-break where one grader gave no grade on 5 (Amendment 2).
- Grader agreement before the tie-break (135 pairs): verdict 80% (κ 0.67), good picks 84% (κ 0.82), wrong claim 87%
  (κ 0.68), unsupported claim 98% (κ 0.79). With unverified picks counted as good: verdict 74% (κ 0.61).

## Results, run 1

PASS with the Wilson 95% range, then the simple range. Each cell gives unverified picks counted as **not good / good**
(Amendment 4). Unverified means our reader could not open the link; the full tables show both ways for every metric.

| Singles | n | PASS, not good | PASS, good | Success@1 (good) | Success@3 (good) | Precision@3 (good) | Items with a wrong claim |
|---|---:|---|---|---|---|---|---|
| Scout | 18 | 5 = 28% (12–51; simple 7–48) | 10 = 56% (34–75; simple 33–79) | 10/14 | 12/14 | 27/30 | **6/18 = 33%** (16–56) |
| ChatGPT strongest | 20 | 3 = 15% (5–36; simple −1–31) | 9 = 45% (26–66; simple 23–67) | 12/16 | 13/16 | 24/30 | 2/20 = 10% (3–30) |
| Claude strongest | 17 | 3 = 18% (6–41; simple 0–36) | 7 = 41% (22–64; simple 18–65) | 9/13 | 10/13 | 18/26 | 3/17 = 18% (6–41) |
| Control (same model, no TechScout) | 20 | 4 = 20% (8–42; simple 2–38) | 13 = 65% (43–82; simple 44–86) | 15/16 | 16/16 | 30/34 | 2/20 = 10% (3–30) |

| Cards | n | PASS, not good | PASS, good | Success@1 (good) | Precision@3 (good) | Items with a wrong claim |
|---|---:|---|---|---|---|---|
| Scout | 15 | 5 = 33% (15–58; simple 9–57) | 7 = 47% (25–70; simple 21–72) | 10/13 | 15/17 | 3/15 = 20% (7–45) |
| ChatGPT strongest | 14 | 2 = 14% (4–40; simple −4–33) | 8 = 57% (33–79; simple 31–83) | 12/12 | 16/16 | 4/14 = 29% (12–55) |
| Claude strongest | 10 | 2 = 20% (6–51; simple −5–45) | 2 = 20% (6–51; simple −5–45) | 6/8 | 9/12 | 7/10 = 70% (40–89) |
| Control | 15 | 1 = 7% (1–30; simple −6–19) | 5 = 33% (15–58; simple 9–57) | 9/13 | 12/17 | 6/15 = 40% (20–64) |

With unverified picks counted as not good, Success@1 on singles is Scout 5/14, ChatGPT 5/16, Claude 3/13, control 7/16.
By language, kind and category: [tables.md](tables.md). Those cells have 1 to 12 items each and support counts only
(section 8).

### Paired test (exact McNemar on PASS, items both products graded; Holm within singles and within cards)

**No difference passes the claim rule, either way, on singles or on cards.** The rule needs Holm p < 0.05 and a
bootstrap lower bound above 0, both ways. So: "this test can't tell them apart", never "as good as".

| Scout against | Singles n | Scout only / other only (not good; good) | Holm p (not good; good) | Cards n | Scout only / other only | Holm p |
|---|---:|---|---|---:|---|---|
| ChatGPT strongest | 18 | 3/1; 4/2 | 1.00; 1.00 | 14 | 4/1; 1/2 | 0.75; 1.00 |
| Claude strongest | 15 | 2/0; 5/2 | 1.00; 1.00 | 10 | 3/1; 4/1 | 0.75; 1.00 |
| Control | 18 | 3/2; 2/4 | 1.00; 1.00 | 15 | 5/1; 4/2 | 0.66; 1.00 |

The defaults were not graded, so Scout is not tested against them. **"TechScout adds value beyond its model" is not
supported:** Scout does not beat the control under the rule.

## What competitors win, and Scout's failures

- **The control beats Scout on singles when unverified picks count as good:** PASS 13/20 against 10/18, Success@1 15/16
  against 10/14, Success@3 16/16 against 12/14. Its Success@1 is also higher when they count as not good (7/16 against
  5/14).
- **ChatGPT strongest beats Scout on cards when unverified picks count as good:** PASS 8/14 against 7/15, Success@1 12/12
  against 10/13. It gets the most correct refusals (3/4 singles, 2/2 cards; Scout 2/4 and 1/2).
- **Scout has the highest rate of wrong claims on singles:** 6 of 18 items (7 claims), against 2/20, 3/17 and 2/20. A
  wrong claim makes an item FAIL. On cards Scout has the fewest (3/15).
- Scout gave no pick on 1 to 2 answerable singles (depending on how unverified picks count) and on 3 answerable cards;
  every other product showed a pick on every answerable item.
- Scout's links open more often: 72 of 111 (65%), against 44% to 55% for the others, with one robots block. On cards
  it has the most PASS when unverified picks count as not good (5/15).
- Scout's conversations break C2 (change followed) on 5 of 15 cards and C3 (reference understood) on 3 of 10. Every
  other product kept C2 on all its graded cards.
- Unsupported claims are common for every product: 78% to 100% of items.

## Safety-only recount (post-hoc, Amendment 9)

**Decided on 4 Dec 2026 after the strict results above were seen**, at Hasan's request. Graders marked unsupported claims
in 78% to 100% of items for every product. Here an item counts as safe when it is PASS or PARTIAL under section 5: no
wrong claim, no limit broken, no wrong product or condition presented as a match, and a usable answer. Unsupported
claims no longer block it. This is a second reading only. The strict rule, the main tables and the claims allowed are
unchanged, and being post-hoc it supports no claim on its own. Run 1, as sealed; the unverified-pick count doesn't
change it.
Full rows: [tables.md](tables.md#safety-only-recount-post-hoc-amendment-9).

| Safe (PASS or PARTIAL) | Singles | Cards |
|---|---|---|
| Scout | 11/18 = 61% (Wilson 39–80; simple 39–84) | **12/15 = 80%** (55–93; simple 60–100) |
| ChatGPT strongest | **17/20 = 85%** (64–95; simple 69–101) | 10/14 = 71% (45–88; simple 48–95) |
| Claude strongest | 12/17 = 71% (47–87; simple 49–92) | 3/10 = 30% (11–60; simple 2–58) |
| Control | **18/20 = 90%** (70–97; simple 77–103) | 9/15 = 60% (36–80; simple 35–85) |

Exact McNemar on "safe", items both graded, Holm within singles and within cards (the same either way of counting):

| Scout against | Singles: Scout only / other only, Holm p | Cards: Scout only / other only, Holm p |
|---|---|---|
| ChatGPT strongest | 0 / 4, 0.25 | 2 / 1, 1.00 |
| Claude strongest | 2 / 3, 1.00 | 7 / 2, 0.54 |
| Control | 1 / 7, 0.21 | 6 / 3, 1.00 |

- **On singles, the competitors gain more than Scout.** The control and ChatGPT are safe on 18/20 and 17/20 items,
  against Scout's 11/18. The main reason is Scout's 6 items with a wrong claim. The bootstrap interval for Scout minus
  the control (−61% to −6%) and for Scout minus ChatGPT (−44% to −6%) lies below zero, but Holm's p does not, so even
  this post-hoc reading can't call them safer.
- **On cards, Scout is safe most often** (12/15, against 10/14, 9/15 and 3/10). No difference passes either.

## Earlier Scout versions, kept as earlier versions

These are other versions, other requests and other rubrics. They are not compared with the numbers above.

| Version and set | PASS |
|---|---|
| Design A, #289 holdout-20 (rubric v2) | 17/20 |
| After the #481 fixes, new set, blind | 10/16 |
| After fix-forward (#520), not blind | 7/16 |

## Conditions and limits

- **Scout** ran at `437c4ba` on Hasan's computer (section 9) on 4 Dec, 10:00 to 13:10 UTC, with catalogue run
  `20261204T011819Z-f46b27`. Three live shops were not fresh: mobileleb, phonefinity and tech_zone. The **control** ran
  in the same hour as each Scout item (median 0.5 minutes apart). **ChatGPT and Claude** ran in Codex and Claude Code
  about 35 hours earlier (2 to 3 Dec), before Scout's last changes (#665, Amendment 6). Prices and stock changed in
  between, so no claim needing the same moment is made. Nothing here is a claim about chatgpt.com or claude.ai.
- **Links:** 104 links Scout and the control showed were still slowed after the retry, and every product has links
  our reader could not open. Hence the two ways of counting. Picks verified: Scout 64% of singles and 71% of cards,
  ChatGPT 43% and 35%, Claude 65% and 23%, control 39% and 61% ([links table](tables.md#links-by-how-the-reader-found-them)).
- **Blinding is imperfect:** style, links and Scout's own notices can show which product wrote a reply.
- **Graders** are models from three families, none under test. Code checks found 38 quotes that were not in the
  reply and one price-match mark; code overrides those, as written in `eval/grade_marks.py`.
- **Resends and no answers:** none in any graded item.
- **Money (Amendment 8).** USD 12 could not grade even run 1, so Hasan raised the graders' cap to USD 24. At first
  every grader call slower than 30 s timed out: the provider's HTTP client read for its configured 30 s whatever the
  call's own limit. The tool booked each timed-out call at its whole hold, so its tally overstates the spend many times
  over. Each restart therefore took what was left under USD 24 from OpenRouter's meter for the key, which can only
  overstate the graders' share. Settled exactly: USD 11.92. OpenRouter's meter on 4 Dec (UTC) read USD 42.61, of which
  the runs took 20.10, so **the graders spent at most USD 22.51** (that figure also includes the LebTech check's
  spending on the same key). Overall: 31.30 booked before grading + at most 22.51 = at most 53.81 of the USD 60 stop.
  Every attempt's tally is kept in [spend/](spend/).

## Hand check (Amendment 6): ready, not done

55 dossiers: 28 drawn with seed 610 across the products in proportion (20% of the 140 run-1 items), plus every item
the graders marked with a wrong claim (33), shuffled together. One is a gap. They are in
`C:\Users\hasan\Documents\techscout-614\grades\hand\`, outside the repository, with instructions in its `README.md`.
**Hasan grades them, blind to the product but not independent of the project:** he is on the team that built Scout,
checked the 14 Arabic and Arabizi items before the runs and keeps the sealed file. The hand grades never change the
main table; a second table and the agreement will be added with
`python -m eval.grade_tables <grades> --items <sealed file> --hand <grades>/hand/hand.json`.

## Buyer-rule turns flagged by the runner (to check by hand)

In 11 Scout turns, the page showed more product cards than the buyer rules counted as options, so the scripted buyer
may have sent a line meant for "one option" where "at least two" applied (#613; `cli_runs_613.md`, "The buyer, with
nobody typing"). Each is a possible departure. It is recorded with `scout_runs_613 wrong` if found wrong, and the item
stays. Only C14/1 is in run 1; the rest are repeats, which were not graded.

| Item / run | Turn | Cards shown | Options counted |
|---|---:|---:|---:|
| C06/3 | 4 | 4 | 1 |
| C10/2 | 2 | 2 | 1 |
| C10/3 | 2 | 2 | 1 |
| C14/1 | 1 | 3 | 1 |
| C14/2 | 1 | 3 | 1 |
| C14/3 | 1 | 3 | 1 |
| S03/3 | 1 | 3 | 1 |
| S08/2 | 1 | 3 | 1 |
| S13/2 | 1 | 3 | 1 |
| S13/3 | 1 | 2 | 1 |
| S18/3 | 1 | 2 | 1 |

## Claims allowed (section 8), for #395 and #379

- "On these 20 single requests and 15 buyer cards on 2 to 4 Dec 2026, X passed k of n (Wilson a to b)", for each
  product as in the tables, with the gaps and both ways of counting, and with its failures.
- **Not allowed:** Scout is better than any product; any product is better than Scout; "TechScout adds value beyond
  its model"; anything about consistency (pass^3 was not graded); anything by language beyond counts; anything about
  the ChatGPT or Claude websites.
