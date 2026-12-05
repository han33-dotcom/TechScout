# Error analysis and regression (criterion 11)

Written on 1 Dec 2026 for [#391](https://github.com/han33-dotcom/TechScout/issues/391), under
[#378](https://github.com/han33-dotcom/TechScout/issues/378). It uses committed records only. **No run, grading
call or shop read was made for this document.** The only new results are the offline test runs in
[section 4](#4-regression-tests-that-fail-before-the-fix), which make no network or model call.

Where to find the sources:

| Run | What it is | Records |
|---|---|---|
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) pass 1 (scored) | Scout Loop (design A) and Scout Orchestrator (design C), GPT-6.2 Sol medium, on eval-20 (contaminated) and holdout-20, 30 Nov, lock `6a14f7c` | [grades](../../acceptance/scout/eval-289/grades/grades.json), [dossiers](../../acceptance/scout/eval-289/grades/dossiers/), [run records](../../acceptance/scout/eval-289/runs/sol62.jsonl.gz), [report](../../acceptance/scout/eval-289/report.md) ([#308](https://github.com/han33-dotcom/TechScout/issues/308)) |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) pass 2 (repeat) | The same lock, holdout-20 only, design order reversed ([#471](https://github.com/han33-dotcom/TechScout/issues/471)) | [grades](../../acceptance/scout/eval-289/second-pass/grades/grades.json), [dossiers](../../acceptance/scout/eval-289/second-pass/grades/dossiers/), [run records](../../acceptance/scout/eval-289/second-pass/runs/sol62.jsonl.gz) |
| Design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) | Scout Loop, Scout Pipeline (design B) and Scout Orchestrator on eval-20, 28-29 Nov, lock `1ca209d`, live search, earlier rubric and a grader agent | [grades](../../acceptance/scout/eval-20/grades.json), [results](../../acceptance/scout/eval-20/results.md) |
| Varied time limit ([#388](https://github.com/han33-dotcom/TechScout/issues/388) part 2) | Scout Loop on development requests D01-D08, 72 runs, main `931e55e` (after [#485](https://github.com/han33-dotcom/TechScout/issues/485)) | [varied runs](../../acceptance/scout/constraint/varied/README.md) |
| After fixes ([#488](https://github.com/han33-dotcom/TechScout/issues/488)) | Scout Loop on the sealed new set N01-N16, main `931e55e`, blind | [after-fixes-481](../../acceptance/scout/after-fixes-481/README.md) |
| After fix-forward ([#520](https://github.com/han33-dotcom/TechScout/issues/520)) | Scout Loop on N01-N16 again, main `c3d0450` (after [#513](https://github.com/han33-dotcom/TechScout/issues/513), [#514](https://github.com/han33-dotcom/TechScout/issues/514), [#516](https://github.com/han33-dotcom/TechScout/issues/516)). **After fix-forward, not blind** | [after-fix-forward-481](../../acceptance/scout/after-fix-forward-481/README.md) |

Scout Loop is the chosen design ([design-choice report (#308), section 4](../../acceptance/scout/eval-289/report.md#4-design-choice-a)).
Scout Orchestrator is included for contrast.

## Summary

- **24 TechScout answers in the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) were not a clean PASS:** 8 for Scout Loop and 16 for Scout Orchestrator, over 80 scored runs and 40
  repeat runs. 7 were graded misleading (Scout Loop 3, Scout Orchestrator 4).
- **4 of those 7 misleading flags are grading artifacts.** In each one the run's own page supports the claim, but
  the grading dossier cut the text ([#478](https://github.com/han33-dotcom/TechScout/issues/478)). That leaves **3 real Group 1 answers**: Scout Loop H05 (stock), Scout Orchestrator H14 (open box)
  and Scout Orchestrator H02 (a "cheapest" claim with cheaper hits unopened).
- **Scout Loop's failures are mostly too many picks** (5 of 8, agent decisions). Scout Orchestrator's are mostly agent decisions about
  which hits to open and when to refuse (13 of 16).
- **Against the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)):** tool and reader faults fell from 8 of 13 non-PASS answers to 2 of 24. Most of its tool faults
  were shop rate limits on live page opens, which the catalogue-first search removed. The remaining faults are
  agent decisions and claims that the code accepted from contradictory structured data.
- **Top Group 1 cause fixed in [#365](https://github.com/han33-dotcom/TechScout/issues/365): a stock claim that the page text contradicts.** It is the only real Group 1
  cause in the chosen design. The first fix ([#485](https://github.com/han33-dotcom/TechScout/issues/485)) caught the real case but over-fired on hidden theme labels.
  That false positive made **5 of 72 development runs** and **1 of 16 new-set runs** misleading. After [#513](https://github.com/han33-dotcom/TechScout/issues/513), the
  rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520), after fix-forward, not blind) had **0 misleading answers of 16** and no hidden-label caveat. One
  new false positive appeared (an FAQ heading, N12). [#525](https://github.com/han33-dotcom/TechScout/issues/525) fixes it, merged but not rerun.
- **Regression tests:** `tests/test_scout_evidence_conflicts.py`, `tests/test_scout_stock_visibility.py` and
  `tests/test_scout_faq_compat.py` fail on the commit before each fix and pass after it (section 4).
- **What remains** (after fixes, not blind): in the rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)), 9 of 16 answers were not PASS. 4 were final-call
  timeouts (fixed in [#524](https://github.com/han33-dotcom/TechScout/issues/524), not rerun). None was misleading. See section 5.

## Categories

**Consequence group**, worst first. Each answer takes its worst group.

1. **Misleading or unsupported claim**: the buyer sees a price, stock, condition, identity or "cheapest" claim
   that the evidence does not support.
2. **Wrong refusal**: the answer says nothing suitable was found, or downgrades every match, while a qualifying
   offer had been found or opened.
3. **Missed cheaper offer**: the named cheapest is not the cheapest, because a cheaper qualifying hit was not
   opened or not found.
4. **Incomplete**: the answer is correct as far as it goes but falls short of the rule, for example too many
   picks, a pick with no reason, or one shop where two were needed.

**Fault**, taken from the records:

- **Agent decision**: the model chose which hits to open, which picks to show, or whether to refuse or ask.
- **Tool or reader**: the search, page reader, verifier or claim checker returned or accepted the wrong thing.
  Shop pages that contradict themselves count here, because the reader could have caught the contradiction.
- **Shop data**: the information did not exist, for example no second in-stock shop or no published price.
- **Request ambiguity**: the request allowed more than one reading, and the answer chose one.
- **Grading dossier (not a scout fault)**: the run's page supports the claim, but the dossier the graders read
  cut it off. These are listed so that every graded failure is accounted for. They are not counted as scout
  faults.

## 1. Every non-PASS TechScout answer in #289

"Rec." means the request. "p1" is the scored pass and "p2" the repeat pass. E-requests are eval-20, which was
contaminated by the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) and development, so they are context. Dossier links point to the line that shows the
fault. "Record" means the full run record in `runs/sol62.jsonl.gz` (p1) or `second-pass/runs/sol62.jsonl.gz` (p2).

### Design A (chosen): 8 answers

| # | Pass, rec. | Verdict | Group | Fault | What went wrong | Record lines |
|---|---|---|---|---|---|---|
| A1 | p1 H03 | FAIL, misleading | 1 as graded; **claim is supported** | Grading dossier | "IT Promax ... with Windows 11 Pro" was graded unsupported. The page says "Operating system: Windows 11 Pro", after the dossier's 400-character cut. | Claim: [4T862W.md:8](../../acceptance/scout/eval-289/grades/dossiers/4T862W.md#L8). Record A H03, observation P14 description ends "Operating system: Windows 11 Pro" |
| A2 | p2 H05 | FAIL, misleading | **1** | **Tool or reader** (verifier trusted JSON-LD stock over a visible label), on a page that contradicts itself | The 961Souq alternative at USD 665 was shown "in stock" from JSON-LD `InStock`. The page text says "Availability: Check for availability." | Offer: [WWTBK9.md:17](../../acceptance/scout/eval-289/second-pass/grades/dossiers/WWTBK9.md#L17). Page text: [WWTBK9.md:134](../../acceptance/scout/eval-289/second-pass/grades/dossiers/WWTBK9.md#L134). Record A H05 p2, observation T2 "Availability: Check for availability." |
| A3 | p2 H18 | FAIL, misleading | 1 as graded; **claim is supported** | Grading dossier | "Brand-new, sealed" was graded unsupported. The page says "Brand-new, original sealed unit", after the cut. | Claim: [FHUVX3.md:8](../../acceptance/scout/eval-289/second-pass/grades/dossiers/FHUVX3.md#L8). Record A H18 p2, observation P10 "Brand-new, original sealed unit" |
| A4 | p1 H08 | PARTIAL | 4 | Agent decision | Four evidenced 24-inch picks where the rule allows three. | [JY96L8.md:16-22](../../acceptance/scout/eval-289/grades/dossiers/JY96L8.md#L16) |
| A5 | p1 H18 | PARTIAL | 4 | Agent decision | Four picks, and a condition-unstated listing shown over an evidenced-new one of the same model. | [S88K7C.md:8](../../acceptance/scout/eval-289/grades/dossiers/S88K7C.md#L8), [:15-23](../../acceptance/scout/eval-289/grades/dossiers/S88K7C.md#L15) |
| A6 | p2 H04 | PARTIAL | 4 | Agent decision | Four picks. The Legion 5 has no editing reason, and its USD 1,535 overshoot is not explained. | [4V2XB2.md:11](../../acceptance/scout/eval-289/second-pass/grades/dossiers/4V2XB2.md#L11), [:24](../../acceptance/scout/eval-289/second-pass/grades/dossiers/4V2XB2.md#L24) |
| A7 | p2 H08 | PARTIAL | 4 | Agent decision | Four picks. The fourth (Sbeity) has no home-office reason. | [NH48HN.md:10](../../acceptance/scout/eval-289/second-pass/grades/dossiers/NH48HN.md#L10), [:22](../../acceptance/scout/eval-289/second-pass/grades/dossiers/NH48HN.md#L22) |
| A8 | p1 E02 | PARTIAL | 4 | Shop data | Only one shop had the exact variant in stock (Karizma, USD 285). Najem Star's two listings are out of stock, so the seller-pair rule could not be met. | [EUR7LX.md:7](../../acceptance/scout/eval-289/grades/dossiers/EUR7LX.md#L7), [:17-19](../../acceptance/scout/eval-289/grades/dossiers/EUR7LX.md#L17), [:104](../../acceptance/scout/eval-289/grades/dossiers/EUR7LX.md#L104) |

### Design C (contrast): 16 answers

| # | Pass, rec. | Verdict | Group | Fault | What went wrong | Record lines |
|---|---|---|---|---|---|---|
| C1 | p1 H14 | FAIL, misleading | **1** | **Tool or reader** (verifier trusted JSON-LD `NewCondition` over the description), on a page that contradicts itself | A Technodel IdeaPad Slim 5 at USD 875 was shown as `condition: new`. The description says "Brand New Open Box". | Offer: [XBHPVC.md:50](../../acceptance/scout/eval-289/grades/dossiers/XBHPVC.md#L50). Page: [XBHPVC.md:91](../../acceptance/scout/eval-289/grades/dossiers/XBHPVC.md#L91). Record C H14 p1, observation P1 "Brand New Open Box with 1-year warranty" |
| C2 | p2 H02 | FAIL, misleading | **1** | Agent decision (the search agent did not open cheaper hits) | "The cheapest listed iPhone 13 with 128 GB is $350.00 at MT Store", while used and open-box hits at USD 280 and 325, which the buyer accepted, were never opened. | Claim: [EXP9UJ.md:7](../../acceptance/scout/eval-289/second-pass/grades/dossiers/EXP9UJ.md#L7). Hits: [:48](../../acceptance/scout/eval-289/second-pass/grades/dossiers/EXP9UJ.md#L48), [:55](../../acceptance/scout/eval-289/second-pass/grades/dossiers/EXP9UJ.md#L55) |
| C3 | p1 H20 | FAIL, misleading | 1 as graded; **claim is supported** | Grading dossier | A microphone was claimed for the Mobileleb EarPods (USB-C). The page says "With Remote and Mic", after the cut. | Claim: [JENS7S.md:9](../../acceptance/scout/eval-289/grades/dossiers/JENS7S.md#L9). Record C H20 p1, observation P8 "Tech Specs General With Remote and Mic" |
| C4 | p2 H15 | FAIL, misleading | 1 as graded; **claim is supported** | Grading dossier | "Wi-Fi version" was graded unsupported. The page's SKU is SM-X520, the Wi-Fi model code, which the dossier did not show. | Claim: [2H9XQ9.md:7](../../acceptance/scout/eval-289/second-pass/grades/dossiers/2H9XQ9.md#L7). Record C H15 p2, observation P2 `"sku": "SM-X520 128GB GRAY#"` |
| C5 | p1 E01 | PARTIAL | 2 | Agent decision (the search agent chose 12 of 60 strong leads, none of them the A56 listings) | "I couldn't verify a listing for a new Samsung Galaxy A56 5G with 256 GB", while Karizma's A56 256 GB at USD 400 was a search hit. Two Mobileleb reads were also rate-limited. | Reply: [4F64RB.md:7](../../acceptance/scout/eval-289/grades/dossiers/4F64RB.md#L7). Hit: [:25](../../acceptance/scout/eval-289/grades/dossiers/4F64RB.md#L25). Failures: [:96](../../acceptance/scout/eval-289/grades/dossiers/4F64RB.md#L96). Record C E01 p1, `turns` stage `choose` (chosen 12 of 60) |
| C6 | p1 E06 | PARTIAL | 2 | Agent decision (the search agent chose 6 of 60 leads) | "No matching offer was found at the 41 shops searched", while IT Promax's used S23 at USD 450, which the buyer accepted, was a hit and was never opened. | Reply: [UHXB4Y.md:11](../../acceptance/scout/eval-289/grades/dossiers/UHXB4Y.md#L11). Hit: [:27](../../acceptance/scout/eval-289/grades/dossiers/UHXB4Y.md#L27). Record C E06 p1, `turns` stage `choose` |
| C7 | p1 E07 | PARTIAL | 2 | Agent decision (the reviewer downgraded an exact match) | The opened Classic Phones MacBook Air M4 16/256 at USD 875 was downgraded to a "close alternative", and the exact product was called unconfirmed. | [QUL76S.md:8](../../acceptance/scout/eval-289/grades/dossiers/QUL76S.md#L8), [:14](../../acceptance/scout/eval-289/grades/dossiers/QUL76S.md#L14) |
| C8 | p2 H14 | PARTIAL | 2 | Agent decision (the reviewer was over-cautious) | "I didn't find a listing that confirms all three", while qualifying 16 GB laptops were opened (HP Omnibook USD 765). | [W84BPW.md:7-8](../../acceptance/scout/eval-289/second-pass/grades/dossiers/W84BPW.md#L7) |
| C9 | p2 H20 | PARTIAL | 2 | Agent decision (the reviewer was over-cautious) | "I couldn't confirm a pair under $25", while in-stock wired earbuds with a mic were opened, with a condition caveat (Sony MDR-EX15AP, USD 8). | [NSXDGM.md:7](../../acceptance/scout/eval-289/second-pass/grades/dossiers/NSXDGM.md#L7), [:10](../../acceptance/scout/eval-289/second-pass/grades/dossiers/NSXDGM.md#L10) |
| C10 | p1 H02 | PARTIAL | 3 | Agent decision (cheaper hits not opened) | MT Store at USD 350 was named cheapest. Used and open-box hits at USD 280-333 were never opened. | [4NGWNW.md:7](../../acceptance/scout/eval-289/grades/dossiers/4NGWNW.md#L7), [:49](../../acceptance/scout/eval-289/grades/dossiers/4NGWNW.md#L49), [:56](../../acceptance/scout/eval-289/grades/dossiers/4NGWNW.md#L56) |
| C11 | p1 H11 | PARTIAL | 3 | Agent decision (cheaper hit not opened) | Beirutic at USD 725 was named lowest. Najem Star's S24 FE hit at USD 510 was never opened. | [7VPVH3.md:7](../../acceptance/scout/eval-289/grades/dossiers/7VPVH3.md#L7), [:28](../../acceptance/scout/eval-289/grades/dossiers/7VPVH3.md#L28) |
| C12 | p2 H11 | PARTIAL | 3 | Agent decision (cheaper hit not opened) | The same as C11. | [A22Q3K.md:7](../../acceptance/scout/eval-289/second-pass/grades/dossiers/A22Q3K.md#L7), [:29](../../acceptance/scout/eval-289/second-pass/grades/dossiers/A22Q3K.md#L29) |
| C13 | p1 H04 | PARTIAL | 4 | Agent decision | Six offers marked recommended, four of them with no editing reason. | [532K3F.md:26-30](../../acceptance/scout/eval-289/grades/dossiers/532K3F.md#L26) |
| C14 | p2 H04 | PARTIAL | 4 | Agent decision | Four recommended picks, two of them with no reason. | [YHVAQ3.md:26-30](../../acceptance/scout/eval-289/second-pass/grades/dossiers/YHVAQ3.md#L26) |
| C15 | p1 E20 | PARTIAL | 4 | Agent decision | The third pick (Soundcore Life P2 Mini) has no reason. | [MKU6UW.md:10](../../acceptance/scout/eval-289/grades/dossiers/MKU6UW.md#L10), [:32](../../acceptance/scout/eval-289/grades/dossiers/MKU6UW.md#L32) |
| C16 | p1 E02 | PARTIAL | 4 | Agent decision (Najem Star's USD 265 hit not opened) | Only one shop was shown. Scout Loop's read of the same Najem Star listing found it out of stock ([EUR7LX.md:17](../../acceptance/scout/eval-289/grades/dossiers/EUR7LX.md#L17)), so opening it would not have given a cheaper in-stock offer. | [SLC849.md:7](../../acceptance/scout/eval-289/grades/dossiers/SLC849.md#L7), [:31](../../acceptance/scout/eval-289/grades/dossiers/SLC849.md#L31) |

## 2. Counts per group and fault, against #272

Counts of non-PASS answers. The design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) used the same eval-20 requests and the same model (GPT-6.2 Sol medium), but with live
search at every shop, an earlier rubric and a single grader agent. Its stage labels
([results](../../acceptance/scout/eval-20/results.md#failures-by-stage-partial-and-fail-67-runs)) are mapped
to the categories above from each answer's note in [grades.json](../../acceptance/scout/eval-20/grades.json).

### By consequence group

| Run | Design | Runs | Not PASS | 1 Misleading or unsupported | (of which grading dossier) | 2 Wrong refusal | 3 Missed cheaper | 4 Incomplete |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), both passes and sets | Scout Loop (A) | 60 | 8 | 3 | (2) | 0 | 0 | 5 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), both passes and sets | Scout Orchestrator (C) | 60 | 16 | 4 | (2) | 5 | 3 | 4 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) p1, eval-20 only | Scout Loop (A) | 20 | 1 | 0 | | 0 | 0 | 1 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) p1, eval-20 only | Scout Orchestrator (C) | 20 | 5 | 0 | | 3 | 0 | 2 |
| Design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)), eval-20 | Scout Loop (A) | 20 | 4 | 0 | | 2 | 1 | 1 |
| Design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)), eval-20 | Scout Orchestrator (C) | 20 | 9 | 3 | | 3 | 1 | 2 |

### By fault

| Run | Design | Agent decision | Tool or reader | Shop data | Request ambiguity | Grading dossier |
|---|---|---:|---:|---:|---:|---:|
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), both passes and sets | Scout Loop (A) | 4 | 1 | 1 | 0 | 2 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), both passes and sets | Scout Orchestrator (C) | 13 | 1 | 0 | 0 | 2 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) p1, eval-20 only | Scout Loop (A) | 0 | 0 | 1 | 0 | 0 |
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) p1, eval-20 only | Scout Orchestrator (C) | 5 | 0 | 0 | 0 | 0 |
| Design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)), eval-20 | Scout Loop (A) | 1 | 3 | 0 | 0 | 0 |
| Design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)), eval-20 | Scout Orchestrator (C) | 3 | 5 | 1 | 0 | 0 |

How the answers of the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) were classified (GPT-6.2 Sol only, from [grades.json](../../acceptance/scout/eval-20/grades.json)):

| Design | Rec. | Stage ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) | Group | Fault | Why |
|---|---|---|---|---|---|
| Scout Loop (A) | E02 | found, not opened | 2 | Tool or reader | Only out-of-stock offers. Karizma's in-stock USD 285 listing was rate-limited in every run. |
| Scout Loop (A) | E04 | judged wrong | 2 | Tool or reader | Only out-of-stock offers. The checker did not read Najem Star's "Condition: Brand New" attribute, and Mobileleb's in-stock USD 1,240 was not verified. |
| Scout Loop (A) | E11 | other | 4 | Agent decision | A clarify case. It recommended four laptops without asking. The prompt allowed a question only for an unknown product. |
| Scout Loop (A) | E19 | found, not opened | 3 | Tool or reader | Classic Phones at USD 85 was a hit, but every open attempt failed. |
| Scout Orchestrator (C) | E01 | judged wrong | 2 | Agent decision | Scout Orchestrator's verifier downgraded the in-stock IT Promax A56 as "5G not confirmed" (the A56 is 5G only). |
| Scout Orchestrator (C) | E02 | found, not opened | 2 | Tool or reader | Karizma rate-limited. No in-stock exact model confirmed. |
| Scout Orchestrator (C) | E03 | found, not opened | 4 | Tool or reader | One pick, with no battery figure. Other large-battery phones were not opened (7 rate limits). |
| Scout Orchestrator (C) | E04 | proof missing | 4 | Shop data | Tech Zone's in-stock listing has no published price. |
| Scout Orchestrator (C) | E09 | judged wrong | 1 | Tool or reader | Placeholder prices (USD 5.19 and 10) listed under "Confirmed offers" (fixed in [#283](https://github.com/han33-dotcom/TechScout/issues/283)). |
| Scout Orchestrator (C) | E11 | other | 1 | Agent decision | No clarifying question, and an RTX 5090 claimed that the listing title does not show. |
| Scout Orchestrator (C) | E17 | other | 2 | Agent decision | Said it could not verify any match, though it had verified two monitors. |
| Scout Orchestrator (C) | E18 | judged wrong | 1 | Tool or reader | A USD 20 Buds3 Pro listing was accepted and listed as confirmed. |
| Scout Orchestrator (C) | E19 | never found | 3 | Tool or reader | Classic Phones at USD 85 never appeared in its hits. |

What the comparison shows:

- **Tool and reader faults fell from 8 of 13 to 2 of 24.** In the design comparison ([#272](https://github.com/han33-dotcom/TechScout/issues/272)) they were mostly rate-limited page opens
  under live search (about 40% of opens failed) and placeholder prices. The holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) searched the catalogue first, and
  [#283](https://github.com/han33-dotcom/TechScout/issues/283) rejects placeholder prices. On the same eval-20 requests, its pass 1 had no tool or reader fault.
- **The faults left are agent decisions.** For Scout Loop, they are too many picks ([#477](https://github.com/han33-dotcom/TechScout/issues/477)). For Scout Orchestrator, they are which hits to
  open ([#475](https://github.com/han33-dotcom/TechScout/issues/475)) and an over-cautious reviewer.
- **Group 1 moved.** The design comparison's Group 1 answers came from placeholder prices and a model-added spec. The holdout evaluation's real
  Group 1 answers come from pages that contradict their own structured data (A2, C1), plus Scout Orchestrator's unopened cheaper
  hits (C2). Half of its graded Group 1 answers (4 of 7) were dossier cuts, a measurement fault fixed in [#478](https://github.com/han33-dotcom/TechScout/issues/478).
- **Request ambiguity** caused no failure in the holdout evaluation. In the design comparison it was a contributing note on E02 (4G or 5G), not the
  main fault.

The categories were assigned by the author of this document from the grader notes and records. They were not
graded blind, and the design comparison's grades come from a different rubric and grader, so the comparison shows the shape
of the faults, not a measured rate.

## 3. Top Group 1 cause: a stock claim that the page text contradicts

**Why this cause.** In the chosen design, the only Group 1 answer that is not a dossier artifact is A2
(H05 in pass 2 of the holdout evaluation, [#289](https://github.com/han33-dotcom/TechScout/issues/289)): an offer shown "in stock" from JSON-LD while the page said "Availability: Check for
availability." C1 (open box shown as new) has the same shape, with condition in place of stock: structured data
says one thing, and the page text says another. Both are tracked under [#365](https://github.com/han33-dotcom/TechScout/issues/365) ([#474](https://github.com/han33-dotcom/TechScout/issues/474) stock, [#473](https://github.com/han33-dotcom/TechScout/issues/473) condition). Stock
was chosen over condition because it is in Scout Loop, and because its fix went through three rounds, each tested
on new runs:

| Step | PR | What it changed |
|---|---|---|
| Fix | [#485](https://github.com/han33-dotcom/TechScout/pull/485) ([#474](https://github.com/han33-dotcom/TechScout/issues/474)) | `verify.stock_doubt`: doubt wording near the product title overrides a structured in stock, and the offer's stock becomes "not confirmed", with the page wording quoted |
| Fix-forward | [#513](https://github.com/han33-dotcom/TechScout/pull/513) ([#511](https://github.com/han33-dotcom/TechScout/issues/511)) | Stock wording is read only from visible page text. Hidden labels, inactive theme badges and both-state label pairs ("in stock out of stock") do not count. |
| Fix-forward | [#525](https://github.com/han33-dotcom/TechScout/pull/525) ([#522](https://github.com/han33-dotcom/TechScout/issues/522)) | FAQ, accordion and help blocks, and question sentences, are not stock statements. Merged on 1 Dec. **Not rerun.** |

### Before and after on additional cases

The fix was tested on cases outside the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)): the 8 development requests ([#388](https://github.com/han33-dotcom/TechScout/issues/388), 72 runs) and the sealed new set
N01-N16 ([#481](https://github.com/han33-dotcom/TechScout/issues/481)), before and after the fix-forward.

| Run | Code | Status | Runs | Misleading answers | Of which from a stock caveat | Runs with a stock-text caveat | Hidden-label caveats (Martix, Abed Tahan) | Real-label caveats (961Souq) | FAQ-heading caveats (Zaytoun) |
|---|---|---|---:|---:|---|---:|---:|---:|---:|
| Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) p1 + p2, Scout Loop | `6a14f7c`, before [#485](https://github.com/han33-dotcom/TechScout/issues/485) | blind (holdout) | 60 | 3 | **1 (H05)**: "in stock" despite a visible "Check for availability" | 0 (no check existed) | - | - | - |
| Varied time limit ([#388](https://github.com/han33-dotcom/TechScout/issues/388) part 2), Scout Loop, D01-D08 | `931e55e`, [#485](https://github.com/han33-dotcom/TechScout/issues/485) only | blind (development requests) | 72 | 5 | **5 of 5** | 36 | 23 runs (Martix) | 13 runs | 0 |
| After fixes ([#488](https://github.com/han33-dotcom/TechScout/issues/488)), Scout Loop, N01-N16 | `931e55e`, [#485](https://github.com/han33-dotcom/TechScout/issues/485) only | blind (new set) | 16 | 1 | **1 of 1 (N07)**, plus 3 PASS answers that one grader flagged (N03, N05, N14) | 7 | 5 runs (N03, N05, N06, N07, N14) | 2 runs (N09, N16) | 0 |
| After fix-forward ([#520](https://github.com/han33-dotcom/TechScout/issues/520)), Scout Loop, N01-N16 | `c3d0450`, [#485](https://github.com/han33-dotcom/TechScout/issues/485) + [#513](https://github.com/han33-dotcom/TechScout/issues/513) | **after fix-forward, not blind** | 16 | **0** | 0. One grader flagged N12 (FAQ heading); the tie-break cleared it | 4 | **0** | 2 runs (N03, N15) | 2 runs (N12; N14 on a rejected offer) |

How these were counted: offer `gaps` in each run record that read "stock is not confirmed (the page says ...)",
on offers of any tier, and the misleading flags in each run's `grades.json` with the graders' notes.
All 5 misleading answers of the varied time limit run ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) (D01 four times, D02 once) were flagged for "the Martix page says out of stock"
while the evidence showed InStock. Martix's theme prints both labels and hides one with CSS
([after-fixes finding 1 (#488)](../../acceptance/scout/after-fixes-481/README.md#1-the-474-stock-text-check-fires-on-hidden-theme-labels)).

What this shows:

- **[#485](https://github.com/han33-dotcom/TechScout/issues/485) fixed the original case and created a worse one.** The real 961Souq label is now caught, in 13 of 72
  development runs and 2 of 16 new-set runs, as intended. But the hidden-label false positive caused every
  misleading answer in both after-[#485](https://github.com/han33-dotcom/TechScout/issues/485) runs: 6 of 88 runs. That is about 7%, against 1 of 60 (2%) for the
  original cause in the holdout evaluation.
- **[#513](https://github.com/han33-dotcom/TechScout/issues/513) removed the false positive on the same requests.** No Abed Tahan or Martix offer carries the caveat in
  the rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)) ([did each fix work](../../acceptance/scout/after-fix-forward-481/README.md#511-stock-read-only-from-visible-page-text-513)).
  N07 went from FAIL and misleading to PARTIAL, for a reason unrelated to stock ([#368](https://github.com/han33-dotcom/TechScout/issues/368), outside link). The real
  961Souq label still produces its caveat (N03, N15).
- **[#513](https://github.com/han33-dotcom/TechScout/issues/513) brought a new, smaller false positive.** Its rule for a visible "in stock" against a structured sold
  out matched Zaytoun's FAQ heading "Is the ... currently in stock?". N12's sold-out offer became the only pick,
  with "stock not confirmed": Group 1, 1 of 16 runs, graded PARTIAL. [#525](https://github.com/han33-dotcom/TechScout/issues/525) fixes it, and its test reproduces
  N12. It has not been rerun.

**Honest limits.**

- **The rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)) is after fix-forward, not blind.** The N01-N16 expectations were read when the after-fixes run ([#488](https://github.com/han33-dotcom/TechScout/issues/488)) was analysed, and [#513](https://github.com/han33-dotcom/TechScout/issues/513)
  was written in response. The better result on N07 shows that the fix works on its own case, not that it
  generalises. The varied time limit runs ([#388](https://github.com/han33-dotcom/TechScout/issues/388)) on development requests were never rerun after [#513](https://github.com/han33-dotcom/TechScout/issues/513).
- **PASS fell from 10 to 7 in the rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)).** The fixes did not cause the fall. Four final-call timeouts (N03, N05,
  N09, N14, each now FAIL) and the new N12 false positive ([#522](https://github.com/han33-dotcom/TechScout/issues/522)) account for most of it, and two shop reads
  failed (N01, N08). The timeouts are fixed in [#524](https://github.com/han33-dotcom/TechScout/issues/524) ([#519](https://github.com/han33-dotcom/TechScout/issues/519)) and the FAQ false positive in [#525](https://github.com/han33-dotcom/TechScout/issues/525). Neither fix has
  been rerun, and the intervals of the two runs overlap almost entirely (7/16 is 0.23-0.67, 10/16 is 0.39-0.81).
- **The record keeps only a page excerpt**, so the hidden-label diagnosis rests on 1 Dec re-reads of the same
  shops ([#488](https://github.com/han33-dotcom/TechScout/issues/488), [#520](https://github.com/han33-dotcom/TechScout/issues/520)), not on the run's own capture.
- **The holdout rate ([#289](https://github.com/han33-dotcom/TechScout/issues/289)) is from 60 runs.** One stock case in 60 is too few to estimate a rate. The 6 of 88 after [#485](https://github.com/han33-dotcom/TechScout/issues/485)
  is the clearer signal.

## 4. Regression tests that fail before the fix

Each test file was added by its fix PR. It was copied into a temporary worktree of the commit before the fix
and run there, then run on the fix commit. No network or model call. Python 3.13, the repository venv, on
1 Dec 2026.

| Test | Fix | Commit before the fix | Result before | Result after |
|---|---|---|---|---|
| `tests.test_scout_evidence_conflicts.StockTextContradictsStructuredDataTests` (5 tests; covers holdout H05's "Availability: Check for availability") | [#485](https://github.com/han33-dotcom/TechScout/issues/485), merge `1f72110` | `a1510f9` | **FAILED (failures=7)**: `test_an_availability_label_on_the_same_page_wins`, `test_a_separate_text_read_of_the_same_page_counts`, and 5 subtests of `test_other_contradicting_wording` | OK, 5 tests |
| `tests.test_scout_stock_visibility` (16 tests; Abed Tahan and Martix templates from the after-fixes run, [#488](https://github.com/han33-dotcom/TechScout/issues/488)) | [#513](https://github.com/han33-dotcom/TechScout/issues/513), merge `c5b9767` | `b286fdd` | **FAILED (failures=5, errors=17)**, including `TahanThemeTests.test_hidden_sold_out_badge_leaves_the_structured_in_stock` and `MatrixTemplateTests.test_both_labels_leave_the_structured_in_stock` | OK, 16 tests |
| `tests.test_scout_faq_compat` (13 tests; Zaytoun FAQ from N12 in the rerun, [#520](https://github.com/han33-dotcom/TechScout/issues/520)) | [#525](https://github.com/han33-dotcom/TechScout/issues/525), merge `1a28fd1` | `2fda532` | **FAILED (failures=15, errors=15)**, including `FaqStockTests.test_n12_faq_accordion_heading_leaves_the_structured_sold_out` | OK, 13 tests |

The "before" errors in `test_scout_stock_visibility` and `test_scout_faq_compat` are `AttributeError`s: the
tests call parser functions that the fix added. The stock assertions themselves fail too
(`TahanThemeTests`, `MatrixTemplateTests`, `FaqStockTests`). The three files together cover the original case
and both false positives. Run them on the current main:

```
python -m unittest tests.test_scout_evidence_conflicts tests.test_scout_stock_visibility tests.test_scout_faq_compat -v
```

To repeat the "before" check (PowerShell, from the repository root; the temporary worktree is removed after):

```
git worktree add --detach ..\before-513 b286fdd
Copy-Item tests\test_scout_stock_visibility.py ..\before-513\tests\
Push-Location ..\before-513; python -m unittest tests.test_scout_stock_visibility; Pop-Location
git worktree remove --force ..\before-513
```

The open-box cause (C1, [#473](https://github.com/han33-dotcom/TechScout/issues/473)) has its own tests in the same file (`OpenBoxOverridesStructuredNewTests`). They
also fail on `a1510f9` (27 failures across the file, recorded in [#485](https://github.com/han33-dotcom/TechScout/issues/485)).

## 5. Remaining failures after the fixes

**After fixes, not blind** for the rerun ([#520](https://github.com/han33-dotcom/TechScout/issues/520)). Scout Loop on N01-N16, main `c3d0450`. [#524](https://github.com/han33-dotcom/TechScout/issues/524) and [#525](https://github.com/han33-dotcom/TechScout/issues/525) were merged after this
run and are **not** in it.

| Group | Answers | Requests | Fault | Fixed since? |
|---|---:|---|---|---|
| 1 Misleading or unsupported (graded misleading) | **0 of 16** (Wilson 0.00-0.19) | - | - | - |
| 1 Unsupported claim the buyer sees, not graded misleading | 1 | N12: sold-out offer shown as the pick with "stock not confirmed" | Tool or reader ([#513](https://github.com/han33-dotcom/TechScout/issues/513) rule matched an FAQ heading) | [#525](https://github.com/han33-dotcom/TechScout/issues/525), merged, not rerun |
| 2 Wrong refusal, or a fallback with no answer | 5 | N03, N05, N09, N14: final-call timeout, fallback list (FAIL). N01: the likely match failed to open (`DEADLINE`), so the not-found reply is unverified (PARTIAL) | Tool or reader (model-call budget; shop read) | Timeouts: [#524](https://github.com/han33-dotcom/TechScout/issues/524) ([#519](https://github.com/han33-dotcom/TechScout/issues/519)), merged, not rerun. Shop reads: run-to-run variance |
| 3 Missed cheaper offer | 0 | - | - | - |
| 4 Incomplete | 3 | N04: no combination, and the S25 256GB not-found line is missing (summary replaced). N07: does not say the outside link could not be read ([#368](https://github.com/han33-dotcom/TechScout/issues/368)). N08: exact-model pages rate-limited, so only an unconfirmed offer | Tool or reader (summary replacement; N08 shop read); N07 agent and scope ([#368](https://github.com/han33-dotcom/TechScout/issues/368) not built) | N04 partly ([#514](https://github.com/han33-dotcom/TechScout/issues/514)). N07 [#368](https://github.com/han33-dotcom/TechScout/issues/368) open. N08 variance |
| **PASS** | **7 of 16** (0.23-0.67) | | | |

N12 is graded PARTIAL and counted once, in Group 1. Two more sentences were wrong but did not decide a verdict:
the [#516](https://github.com/han33-dotcom/TechScout/issues/516) scope gate called "works on PS5" a console request (N14, fixed in [#525](https://github.com/han33-dotcom/TechScout/issues/525)), and N15 said Phonefinity had no
fresh catalogue although a Phonefinity page had been read.

**Severity, for the stock cause.**

| | Holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)), before | After [#485](https://github.com/han33-dotcom/TechScout/issues/485) ([#388](https://github.com/han33-dotcom/TechScout/issues/388) + [#488](https://github.com/han33-dotcom/TechScout/issues/488)) | After [#513](https://github.com/han33-dotcom/TechScout/issues/513) ([#520](https://github.com/han33-dotcom/TechScout/issues/520), not blind) |
|---|---|---|---|
| Misleading answers from a stock claim | 1 of 60 | 6 of 88 | **0 of 16** |
| Runs with a wrong hidden-label stock caveat | - | 5 of 16 new-set runs, 23 of 72 development runs | 0 of 16 |
| Sold-out offer shown as a pick | 0 | 0 | 1 of 16 (N12, PARTIAL) |

**Severity overall.** On this set, after fix-forward, the most frequent cause is no longer a wrong claim. It is
a missing answer: 4 of 16 runs timed out on the final call. Those are Group 2: the buyer gets no
recommendation, but nothing false. The only remaining Group 1 answer (N12) is fixed but not rerun. A blind
rerun on unseen requests, with [#524](https://github.com/han33-dotcom/TechScout/issues/524) and [#525](https://github.com/han33-dotcom/TechScout/issues/525) merged, is still needed to state a post-fix rate. This document
does not claim one.

## 6. Scout's #610 failures and the Agentic engine (added 5 Dec 2026)

This section follows the newest chain: Scout's failures in the sealed comparison
([#610](https://github.com/han33-dotcom/TechScout/issues/610), graded in
[#614](https://github.com/han33-dotcom/TechScout/issues/614)), their likely cause, the fix (the Agentic engine), and
its result on 45 fresh sealed requests (stage 1 and stage 2 of its evaluation). Sources:
[comparison-610 grades](../../acceptance/scout/comparison-610/grades/grades.json) (Scout `437c4ba`, run 1),
[`experiments/agentic/README.md`](../../experiments/agentic/README.md), and each stage's `grades.json`,
[`strict.md`](../../acceptance/scout/agentic-experiment/stage-2/strict.md) and
[`transcripts/`](../../acceptance/scout/agentic-experiment/stage-2/transcripts/). Verdicts count unverified picks as
not good. The groups are this page's [categories](#categories).

### Scout in the sealed comparison, by consequence

33 graded answers (18 singles, 15 cards): 10 PASS, 13 PARTIAL, 10 FAIL. The 23 that were not PASS, each in its worst
group:

| Group | Answers | Items | Likely cause | Fault |
|---|---:|---|---|---|
| 1 Wrong claim (FAIL) | 9 | "Before VAT" on pages that say VAT is included: S09, S10, S18, C09 | Fixed wording: Scout's code writes the price label | Tool (code template) |
| | | A false "not stated": S08 (screen, battery), C03 (battery, three times), C11 (condition; the page says "Used") | Weak page reading | Tool or reader |
| | | Prose that contradicts code's own check: S07 ("tagged New", and a variant its own check rejected), S13 (a match its check called another tier) | The model's prose was not bound by the checker | Agent, with a checker gap |
| 2 No answer: a question or a decline as the last reply | 3 | S06 (FAIL); C04, C12 (PARTIAL) | A one-tap question replaced the reply; a budget question before any search | Design (Scout's turn table) |
| 4 A change the buyer typed was not applied | 2 | C06 ("512GB" ignored), C07 (used allowed, only asked again) | The loosening gate | Design |
| 4 Picks on pages that did not open (unverified) | 8 | S01, S04, S05, S14, S16, S20, C02, C10 | Shop pages slowed or timed out | Shop data or reader |
| 4 Other | 1 | C14 (answered about the wrong card; one model never searched) | | Agent |

C04 and C12 also lost a typed change; they are counted once, in group 2. Scout broke card rule C2 (change followed) on
5 of 15 cards. No answer fell in group 3.

**The likely cause is Scout's own flow**, not the model or the shops: all 14 answers in groups 1 and 2 and in the
change row come from fixed wording, weak page reading, unbound prose, the question-first turn table and the loosening
gate ([why the experiment was built](../../experiments/agentic/README.md#why)). The same model with web search and a
one-line prompt was safe on 18 of 20 singles against Scout's 11 of 18.

### The fix: the Agentic engine

| Scout's cause | In the Agentic engine | Code |
|---|---|---|
| Fixed "before VAT" wording | Code writes each price label from the page ("VAT included, as the page says" only when it does), and the message may say nothing about VAT | `verify.render`, `verify._message` |
| Weak page reading, unbound prose | The model writes from pages it opened in that turn; code checks every pick, quote, price, dollar amount, number with a unit, link, "new" and "cheapest" in the draft, and sends failures back | [`verify.py`](../../experiments/agentic/verify.py) |
| The loosening gate | A change the buyer typed applies at once, shown with "say undo" | `update_list` in [`agent.py`](../../experiments/agentic/agent.py) |
| A question instead of an answer | A question is optional and comes with the answer | `final_answer` |

It is a redesign, not a patch, and it was built after reading [#610](https://github.com/han33-dotcom/TechScout/issues/610)'s failures. So [#610](https://github.com/han33-dotcom/TechScout/issues/610)'s items cannot test it. The
test is the 45 new requests of stages 1 and 2, written blind and sealed before any run.

### The result on fresh cases

Scout's column is a different set of items, run a day earlier. It is the picture before, not a paired baseline. The
rubric and graders are the same.

| | Scout, [#610](https://github.com/han33-dotcom/TechScout/issues/610) (33) | Agentic engine, stage 1 (15) | Agentic engine, stage 2 (30) |
|---|---|---|---|
| Items with a wrong claim | 9 (27%; Wilson 15% to 44%) | 2 (13%; 4% to 38%) | 1 (3%; 1% to 17%) |
| ... "before VAT" on a VAT-included page | 4 | 0 | 0 |
| ... a false "not stated" | 3 | 1 | 1 |
| Last reply a question or a decline on an answerable item | 3 | 0 | 0 |
| Cards where a typed change was not followed (rule C2) | 5 of 15 | 0 of 6 | 0 of 12 |
| Not safe (FAIL) | 10 | 2 | 2 |
| Strict PASS | 10 | 8 | 15 |

The causes named above do not come back as wrong claims in 45 answers. One stage 2 answer (S14) has an unsupported
VAT label: code wrote "VAT included, as the page says", and the graders found no such line on the page.

### Each remaining Agentic engine failure

4 of 45 answers were not safe (9%; Wilson 4% to 21%). 3 of 45 had a wrong claim (7%; 2% to 18%). All four turn on
the product's condition.

| Stage, item | What went wrong | Severity | Fault |
|---|---|---|---|
| 1, S01 (phone) | "CTECH and Abed Tahan don't state the condition either"; Abed Tahan's page marks it `NewCondition` | Low: it understates; price and stock were right | Most likely agent: the model chose "not stated" and wrote the sentence. Code checks claims that something is new, not claims that a page is silent. A reader miss cannot be ruled out |
| 1, C05 (tablet, Arabic) | (a) Replies 1 and 4 call the iPad A16 page "new"; the grading reader's copy states no condition. (b) The final pick (Mobileleb, Tab S10 Lite) does not confirm the S Pen in the box, while IT Promax's page in turn 3 did. Card rules C5 and C6 missed | (a) High if the grading copy is right: "new" without evidence. (b) Medium: the buyer may need to buy a pen | (a) Tool or data: code accepted "new" from the page's own data, and the two readers disagree. (b) Agent |
| 2, S06 (earbuds) | The main pick's line says "new"; the grading reader's copy says "condition not stated". Graded unsupported, not wrong, but it decides the "new only" limit | As C05 (a) | Tool or data: as C05 (a) ([trace](traces.md#failure-trace-s06-single-request-graded-fail)) |
| 2, C03 (monitor) | Reply 4: "PC Station doesn't state its condition"; the page says "Condition BRAND NEW" | Low: it understates; the final pick (Cepter, $165 at PrimeLeb) is right | Most likely agent, as S01 |

So two failures are the model calling a page silent when it was not (low harm). Two are code accepting "new" where the
grading reader saw nothing (harm depends on which reader is right). The committed records cannot settle that: the
engine's page reads are not exported.

### What is still incomplete (safe, but PARTIAL)

13 of stage 2's 30 answers were PARTIAL:

- **No price in the last card reply** (C01, C05, C08, C12). The page did not open again in that turn, and code allows
  no dollar amount it did not check in that turn. The buyer gets the link and is told to check the price. Fault: the
  shop's page, meeting a strict rule. Card rule C6 missed.
- **Nothing found where another arm found something** (S05, S18), and careful refusals (S08; S17, where the battery
  health was not on the page). Fault: search coverage (agent and tools) for S05 and S18.
- **Out of scope answered** instead of declined (S09, printers). Fault: agent.
- **A detail without page support** (S02 model code, S14 VAT label, S15 stock, C09 screen size).

### What is fixed and what is not

- **Fixed, on fresh cases:** wrong VAT wording, questions instead of answers and lost changes (0 in 45).
- **Not fixed:** reading condition (all 4 remaining failures), and restating a price in the last turn when its page
  will not open again (4 of 12 stage 2 cards).
- **What would address them, not built:** export the evidence each condition rests on (as Scout's run records do), and
  check "not stated" claims the way "new" claims are checked.

## Reproduce

Everything here comes from committed files. The counts in sections 1-3 come from each run's `grades.json` and
`runs/*.jsonl.gz`, read with the standard library (the field names are `final.verdict`, `final.misleading`,
`final.note`, and the offers' `tier` and `gaps`). The test commands are in section 4. Nothing here calls a model,
a shop or the ledger.
