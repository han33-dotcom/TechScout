# Agentic experiment, stage 1: protocol fixed before any question is written

Written on 4 Dec 2026 at Hasan's request, before the questions exist and before any run. The experiment is in
[`experiments/agentic`](../../../experiments/agentic/README.md). Rules change only by a dated amendment made before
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
