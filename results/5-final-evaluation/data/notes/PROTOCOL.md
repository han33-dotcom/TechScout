# Agentic experiment, stage 1: protocol fixed before any question is written

Written on 4 Dec 2026 at Hasan's request, before the questions exist and before any run. The experiment is in
[`experiments/agentic`](../../../../app/engine/README.md). Rules change only by a dated amendment made before
the runs.

## Question

Does a free agent, whose output is checked by code, give buyers better answers than Scout and than Claude Fable 5.2
on new requests that nobody involved in the design has read?

## Arms

| Arm | What | Settings |
|---|---|---|
| `agentic` | The experiment | Code frozen at `3609862` (nothing under `experiments/agentic` changes); `openai/gpt-6.2-sol` medium; 120 s per message |
| `scout` | TechScout | Ahmad's merged commit, pinned and recorded before the first run; the #613 runner and settings; 120 s per message |
| `claude_strongest` | Claude Code, `claude-fable-5-2` at high effort | The #613 runner (`eval/cli_runs_613.py`) and isolation; Hasan's plan; 10 minutes per reply |

- **No control is run.** "Adds value beyond its model" is not tested, and the report says so.
- **No arm is dropped, added or swapped** after any answer is seen.

## Questions

- **15 items in the #610 format** (`issue: "agentic-1"`, checked by `eval/comparison_610.validate`):
  - 9 singles: 5 English, 2 Arabic, 2 Arabizi.
  - 6 buyer cards of 5 turns: 4 English, 1 Arabic, 1 Arabizi.
  - All five categories appear in the singles and in the cards.
  - The singles include one "nothing suitable" and one out-of-scope item; the cards include one "nothing suitable".
- **Written by a separate assistant session** that starts fresh in an empty folder outside the repository, with only
  [the writer's brief](writer-brief.md). It reads no repository file, issue, result or evaluation set, looks up no shop,
  and doesn't search the web.
- **Hasan reviews the items before they are sealed,** in that session, for clarity, language and fairness. He doesn't
  change them toward or against any arm. Every change is recorded there with its reason, and the report gives the
  count. Hasan has read the #614 results, so his review is not blind to the design; the report says so.
- **Sealing:** the file is saved to `Documents/techscout-sealed/agentic-1/`. Its SHA-256 is recorded here by a
  dated amendment before any run. The session that built the experiment doesn't read the items before the runs end.

## Running

- **Each item is run by all three arms within the same 60 minutes.** Where that fails, the gap is reported.
- **The buyer:** the same scripted buyer and rules as #613 for every arm. Cards get five turns; a single gets the
  fixed follow-up line once if the reply only asks.
- **Failures:** an error or an empty reply is resent once. A second failure is "no answer": a FAIL.
- **Links:** every link shown is read with `eval.grade_links read` within 60 minutes of its reply, and slowed links
  are read once more. Nobody opens a link by hand.

## Grading and reporting

- **Graders:** `eval.grade_compare` with the #614 graders (Gemini 4 Carbon, Grok 4.7, Qwen4 Max tie-break), the same
  rubric and the 60 s client of #614. Dossiers are blind and shuffled.
- **Both ways:** unverified picks counted as not good and as good. Every pick-based number is shown both ways.
- **Reported:** strict PASS, PARTIAL and FAIL per arm; the safety-only count (Amendment 9 of #610); Success@1 and
  Precision@3; wrong and unsupported claims; times; no-answers. Singles and cards are reported separately, item by
  item, and every failure is listed.
- **No claim from stage 1.** Rates may be shown with Wilson ranges for completeness, but nothing is called better,
  worse or "as good as".

## Stage 2, decided now

- **Stage 1 is promising** when, with unverified picks counted as not good:
  - the experiment's strict PASS exceeds each other arm's by at least 3 items, and
  - it has no more items with a wrong claim than either other arm.

  Anything else ends the experiment at stage 1.
- **If promising:**
  - A new sealed set is written blind by a new writer session under the same brief.
  - Its size is chosen from stage 1's discordant pairs to give 80% power for the stage-1 difference, at most 60
    items, and recorded by an amendment before it is written.
  - The three arms run it in the same way.
- **The claim test uses stage 2 alone:** the exact two-sided McNemar on strict PASS with Holm over the two
  comparisons (experiment against Scout, experiment against Claude), plus the paired bootstrap (10,000 resamples, seed
  384). "Better than" needs Holm's p below 0.05 and the bootstrap's lower bound above 0, both ways of counting, as #610
  section 8 requires.

## Money

- **Stage 1 metered spending:** at most USD 10 (the experiment, Scout and the graders). Claude uses Hasan's plan.
- **Each paid step** (the runs, the grading) needs Hasan's yes in the session that runs it.
- **The whole experiment** stays within the USD 25 Hasan set on 4 Dec, development included (USD 1.28 so far).

## Limits stated with the results

- 15 items, one run each.
- The writer is an assistant session, and Hasan's review was not blind to the design.
- Scout's version is newer than #614's.
- LebTech is one of the experiment's sources, so no fair comparison with LebTech afterwards.
- Claude runs in Claude Code, not on claude.ai.
- Nothing is claimed about other dates, models, shops or buyers.

## Amendment 1 (proposed 4 Dec 2026 by Mohammad, before any question or run): a fourth arm, `scout_restructure`

Takes effect only if Hasan accepts it before the items are sealed and before any run; otherwise this section is
withdrawn and the three arms above stand unchanged.

| Arm | What | Settings |
|---|---|---|
| `scout_restructure` | Scout with the restructure: one fact reader, not-new offers removed before writing, the reply written after the check | `app/` and `config/` exactly at `1a898c0` (main `b1801f2`, which is the `scout` arm's commit, plus the restructure); the `scout` arm's runner, settings and limits, plus `TECHSCOUT_SCOUT_COMPOSE=on`; 120 s per message |

- **Same everything else.** Same items, scripted buyer, catalogue run, shop directory export, link reading, graders
  and rubric as the other arms; each item run by all four arms within the same 60 minutes.
- **Where it runs.** From this arm's branch (`mohamad/agentic-restructure-arm`), whose `app/` is `1a898c0`. The
  `agentic` and `scout` arms do not run from it: `experiments/agentic` imports Scout's search and page reader, and the
  `scout` arm is pinned to `b1801f2`, so this branch's `app/` must not be merged into the experiment branch.
- **Question it answers.** Whether the restructure gives better answers than Scout at `b1801f2`, at no more than 10%
  more time per message. Like the rest of stage 1, it is reported item by item with no "better" claim; the stage 2
  rule for the experiment is unchanged.
- **Reported beside the other arms:** strict PASS, PARTIAL and FAIL, the safety-only count, Success@1 and
  Precision@3, wrong and unsupported claims, times per message and no-answers.
- **Money.** A fourth arm costs about as much as the `scout` arm. Whether the stage 1 cap of USD 10 is raised for it,
  or the arm is dropped to stay under it, is Hasan's decision before any run. Each paid step still needs his yes.

## Amendment 2 (4 Dec 2026, decided by Hasan, before any run and before any answer was seen)

- **Amendment 1 is accepted.** It said "before the items are sealed". The 15 items were in fact final before it was
  accepted, but nothing had run, no answer existed, and Mohammad had not seen the items. The rule that matters, "no
  arm is added after any answer is seen", holds.
- **The control is added as a fifth arm:** `control`, the #611 harness (`eval/control_611.py`): `openai/gpt-6.2-sol` at
  medium effort with OpenRouter's web search and the one fixed line, no TechScout. "No control is run" above is
  replaced. With it, each arm can be compared with the same model under plain web search.
- **The five arms:**

| Arm | Code | Notes |
|---|---|---|
| `agentic` | `experiments/agentic` at `3609862` | Imports Scout's search and reader from its own checkout, which is older than #689: it does not get #689's used-condition reading. This is kept as frozen and stated in the report |
| `scout` | `app/` and `config/` at `b1801f2` (main after #689) | Run locally at that commit; the deployment is not waited for |
| `scout_restructure` | `app/` and `config/` at `1a898c0`, `TECHSCOUT_SCOUT_COMPOSE=on` | As Amendment 1 |
| `claude_strongest` | Claude Code, `claude-fable-5-2`, high | As above |
| `control` | `eval/control_611.py` | As above |

- **Running:** each arm runs from its own checkout at its pinned commit, with the shared runners of this branch for
  the buyer, transcripts and links. Each item is run by all five arms within the same 60 minutes; the arms may run
  side by side.
- **Grading:** all 75 transcripts are graded in one blind, shuffled pool.
- **The sealed items:** `Documents/techscout-sealed/agentic-1/items.json`, SHA-256
  `7976b4ce0130d77d56e426ba6c523afb0006ff39d2079bd4eece4444328bc730`. They were written by an isolated assistant
  session under [the brief](writer-brief.md) and reviewed by Hasan with no changes. Neither the session that built the
  experiment nor Mohammad nor Ahmad has seen them.
- **Money:** the stage 1 cap rises from USD 10 to USD 20 (the experiment, both Scout arms, the control and the
  graders). The whole experiment stays within USD 25, development included (USD 1.28). Each paid step still needs
  Hasan's yes.
- **Stage 2's rule** is still about the `agentic` arm, compared now with `scout`, `scout_restructure` and
  `claude_strongest`. The control is reported beside them. Any stage 2 test would correct over every comparison it
  makes, and would be recorded by an amendment before stage 2 items are written.

## Amendment 3 (4 Dec 2026, decided by Hasan, before any run): a quick direction check first

To choose a design direction tonight, a quick check runs before stage 1. Stage 1 above is unchanged and runs after.

- **Items:** the #610 "same four", drawn with seed 610 before any #610 run: singles S07, S08, S15, S19 and cards
  C06, C09, C10, C14, from the #610 sealed file (SHA-256 `bbec3d8b…2642`). The new 15 items stay unseen for stage 1.
- **Arms:** `agentic` (`3609862`), `scout` (`app/` at `b1801f2`) and `scout_restructure` (`app/` at `1a898c0`,
  `TECHSCOUT_SCOUT_COMPOSE=on`). Each runs once, as in stage 1, side by side.
- **Baseline:** the #614 grades of Scout `437c4ba`, the control, ChatGPT and Claude on the same items, as they stand.
- **Grading:** the 24 new transcripts in one blind pool with the #614 graders, rubric, client and both ways of
  counting. The #614 grades are not re-graded.
- **What it is:**
  - a guide for choosing a direction, never a claim;
  - all three new designs were made after the #610 failures were read (the experiment from this session's analysis,
    `b1801f2` from #689, `1a898c0` after the #610 grades), so these items favour each of them;
  - the baseline ran one to two days earlier.

  The report states all of this.
- **Money:** at most USD 5 for the quick check. Stage 1 keeps its USD 20 cap. The whole experiment may reach USD 27
  (Hasan, 4 Dec), development included.

**Amendment 3, money corrected (4 Dec 2026, Hasan, before the quick check ran):**
- The quick check may spend at most USD 7.00: runs USD 4.50 (`agentic` 1.00, each Scout arm 1.75) and grading
  USD 2.50.
- Stage 1's cap becomes USD 18.70, so the experiment stays within USD 27 (development 1.28, plus 7.00, plus 18.70).
- **Corrected again (Hasan, before either Scout arm sent anything):** the Scout runner sets aside USD 2.50 of an
  item's worst case before starting it, so each Scout arm gets USD 2.60. The quick check's worst case is USD 8.70, and
  stage 1's cap becomes USD 17.00 (1.28 + 8.70 + 17.00 = 26.98).
- **Corrected a third time (Hasan, after S07 and S08 of each arm, before any other item):** the caps hold room for one
  worst-case step (a web search's USD 1 hold, a Scout item's USD 2.50), so they are headroom, not expected spending.
  The experiment resumes with USD 2.00. Each Scout arm runs the six remaining items in a new folder with USD 4.10;
  S07 and S08 are kept from the first folders. Stage 1's cap is set after the quick check from its actual spending,
  so the whole experiment stays within USD 27.

## Amendment 4 (4 Dec 2026, decided by Hasan, before any stage 1 run): the experiment arm is re-frozen with general fixes

- **The `agentic` arm for stage 1 is `experiments/agentic` at `865ce0b`.** It replaces `3609862` and adds general output
  rules made after the quick check: condition evidence from the product's own data, a pick's condition matching the
  message, set-aside products, links and exact amounts in the message, numbers with units from opened pages, Arabic and
  Arabizi condition words, and the runner's money check. [README](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/experiments/agentic/README.md#general-fixes-after-the-quick-check-4-dec-2026-before-stage-1).
- **How generality was kept:** the rules come from AGENTS.md's evidence rules, not from the failing items. A leak check
  found no quick-check item, shop or product in the code or tests after two traces were removed. Tests use invented
  products. The quick-check items were not rerun or re-scored after the fixes.
- **Development rerun on the made-up items only:** 9 of 9 messages answered, 8 of 9 drafts passed the checks on the
  first try, USD 0.21. Development total USD 1.49.
- The quick check's results stay as they were, a "before" picture of `3609862`. The fixes were shaped by those items,
  so stage 1's unseen items are their test.
- Nothing under `experiments/agentic` changes before stage 1 ends.

## Amendment 5 (5 Dec 2026, decided by Hasan, before any stage 1 run): the experiment re-frozen with seven design improvements

- **The `agentic` arm for stage 1 is `experiments/agentic` at `2cba8ba`.** It replaces `865ce0b` and adds seven
  general improvements: checked alternatives, a memory of every offer shown, 2–3 options, search by kind of request,
  `open_pages`, checked "cheapest" claims, and checker hints. They are described in the
  [README](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/experiments/agentic/README.md#design-improvements-5-dec-2026-before-stage-1). They were made
  under the same rules as Amendment 4: no quick-check items, invented tests, a clean leak check, and no quick-check
  rerun.
- **Development, made-up items only:** three new items were written for situations the first four did not cover
  (nothing fits; a rejection, "the cheapest" and a raised budget; used allowed then refused). All 19 messages of the 7
  items were answered, none forced, nothing dropped, USD 0.92. Development total: USD 2.41.
- **Money:** stage 1's cap is now USD 17.63 (27 − 2.41 − 6.96), unless Hasan raises the whole experiment's limit.
- Nothing under `experiments/agentic` changes before stage 1 ends.

## Amendment 6 (5 Dec 2026, decided by Hasan, before any stage 1 run and before any stage 1 answer exists)

**The arms are replaced.** Stage 1 compares the experiment with the most common accessible models and with LebTech:

| Arm | What | How |
|---|---|---|
| `agentic` | The experiment, `experiments/agentic` at `c900517` (this branch; nothing under it changes before stage 1 ends) | Our runner, `openai/gpt-6.2-sol` medium, 120 s per message, answer forced at 75 s |
| `claude_strongest` | Claude Fable 5.2, high effort | Claude Code on Hasan's plan, the #613 runner and isolation |
| `codex_sol` | GPT-6.2 Sol, high effort (the experiment's own model, so it also stands in for the dropped control) | Codex on Hasan's plan, the #613 runner and isolation |
| `codex_terra` | GPT-6.1 Terra, high effort | Codex, as above |
| `codex_luna` | GPT-6 Luna, high effort | Codex, as above |
| `lebtech` | LebTech's AI mode on lebtechlb.com, signed out | In the browser, each item in a new chat, with the same scripted buyer's lines typed in, and the replies, links and UTC times saved |

- **Dropped:** `scout` (`b1801f2`), `scout_restructure` (`1a898c0`, Amendment 1) and `control` (Amendment 2). Nothing
  had run.
- **Fairness, stated in the report:** the experiment uses LebTech's data as one of its sources, so `agentic` against
  `lebtech` is not independent.
- **Evidence for every arm's links:** read with `eval.grade_links read --gentle --browser --product-data` within 60
  minutes of each reply. The browser read is one calm headless-browser visit to a page that was slowed, timed out or
  empty; robots.txt is checked first and it stops at any login, refusal or bot check. The slowed-link retry runs later
  in the hour. On the development links, the browser opened 7 of the 8 pages our reader could not.
- **Grading:** all 90 transcripts in one blind, shuffled pool, with the #614 graders and rubric, both ways of counting,
  strict and safety-only.
- **Stage 2's trigger:** the experiment beats every other arm's strict PASS by at least 3 items, with no more
  wrong-claim items than any of them. Stage 2's test would correct (Holm) over its five comparisons.
- **Last development check of `c900517`, made-up C01 only:** five turns of at most 37 s (the same card had a 112 s
  turn before), every pick from a reviewed shop, USD 0.11. Development total: USD 3.77.
- **Money:** metered spending is the experiment and the graders. Stage 1's cap is USD 16.27, so the whole experiment
  stays within USD 27 (development 3.77, quick check 6.96). Codex and Claude run on Hasan's plans, which he checked;
  LebTech is free.

## Amendment 7 (5 Dec 2026, decided by Hasan after stage 1's results, before any stage 2 item exists)

**Stage 1's departures, recorded:**
- **Card format.** The writer brief asked for each card's changes "with the turn each happens in", and the writer wrote
  them as `{turn, change}`. The item validator accepted only plain text, so grading first refused the cards. The
  validator now accepts both. The sealed file and its SHA-256 are unchanged.
- **LebTech.** A fault in our own browser driver, not LebTech, caused 39 of LebTech's 62 failed sends: after a failed
  first message, the resend opened a second browser in the same thread. 31 of LebTech's 40 turns got no answer, so its
  stage 1 numbers measure our harness. The driver is fixed (`bf6da22`).
- **Grading limits.** Claude Fable's cards C01, C02 and C05 were too long for the graders at 60 s. They were graded with
  a 75 s limit (the longest the ledger allows a grading call) and up to 12,000 output tokens for the tie-break. C02
  could not get a tie-break after five tries. Both main graders failed it, so FAIL stands.
- **Links.** 4 links stayed unread because their sites' robots.txt could not be read. Their picks count as unverified.

**Stage 2, decided now:**
- **Size: 30 new items**, 18 singles (10 English, 4 Arabic, 4 Arabizi) and 12 five-turn cards (8, 2, 2), written blind
  by a new writer session under [the stage 2 brief](writer-brief-2.md) and reviewed by Hasan. The set is sealed in
  `Documents/techscout-sealed/agentic-2/`, and its SHA-256 is recorded here before any run.
  - The size is chosen for time, not for power. From stage 1's pattern, the chance that each comparison confirms a
    difference is about 70% against Claude, 14% against GPT-6.2 Sol, 28% against GPT-6.1 Terra, 47% against GPT-6 Luna
    and near 100% against LebTech.
  - A comparison that does not confirm a difference is not evidence that there is none.
- **Arms:** the same six, at the same settings. The experiment's code is unchanged since `c900517`. LebTech runs with
  the fixed driver.
- **Measure: safe, PASS or PARTIAL** (#610, Amendment 9), with unverified picks counted both ways. It replaces strict
  PASS as stage 2's claim measure. Hasan chose this after seeing stage 1's results, and before any stage 2 item
  exists.
- **The test:** for each of the five comparisons (the experiment against each other arm), the exact two-sided McNemar
  test, with Holm over the five. The paired bootstrap uses 10,000 resamples and seed 384.
  - "Better than" a given arm needs Holm's p below 0.05 and the bootstrap's lower bound above 0, both ways of counting.
- **Running:** as stage 1. Each item's six arms start together. Two items may run at the same time.
- **Grading:** the #614 graders and rubric, as stage 1, one blind pool.
  - A dossier that times out at 60 s is retried with a 75 s limit and up to 12,000 output tokens.
  - If the tie-break still fails and the two main graders agree on the verdict, that verdict stands.
- **Money:** at most USD 30 of metered spending for stage 2, the experiment and the graders.
- **The sealed stage 2 items** (recorded 5 Dec 2026, before any stage 2 run):
  `Documents/techscout-sealed/agentic-2/items.json`, SHA-256
  `7098e3204cde8fbc7a3c84e53772a8cf0857de20fb97febd30a80267e2b8c62c`. They were written by an isolated assistant
  session under the stage 2 brief and reviewed by Hasan with no changes. Neither the session that built the
  experiment nor Mohammad nor Ahmad has seen them.
- **Stage 2's results and departures** (recorded after grading, 5 Dec 2026):
  [stage-2/RESULTS.md](../stage-2/RESULTS.md) and [stage-2/README.md](../stage-2/README.md).
