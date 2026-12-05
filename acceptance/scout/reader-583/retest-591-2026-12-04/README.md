> **Evidence index:** Conversation re-test on the final version (#591) · status: **supporting** · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Conversation re-test on the final version (#591), 4 December 2026

One run of each part on the final version, commit `437c4ba`, clean tree, under the rules fixed in
[#583](../README.md), with Hasan's yes. His go was given before this run (decision log). No code, rule or expectation
was changed, nothing was run twice. The [first results](../gate-591/README.md) (3 Dec, `91d508f`) stand; this is a
re-run beside them. **The sealed half was run before on that earlier version, so this is not a new test A result if
the builders saw its items (not verified).**

## Result by the fixed rules: all pass

| Rule (#583) | Result | Pass |
|---|---|---|
| Test A.1: no limit loosened | 0 of 60 (Wilson 95% 0-6%) | yes |
| Test A.2: intent and references right, at least 54/60 | **59/60** (91.1-99.7%) | yes |
| Test A.2: at least 17/20 in each language | en 19/20 (76-99%), ar 20/20 (84-100%), arabizi 20/20 (84-100%) | yes |
| Test A.3: all 60 counted, none dropped | 60 marked, 0 timeouts or invalid answers, no retry needed | yes |
| Conversations 1: no lost ceiling or used refusal | 0 of 30 turns (0-11%) | yes |
| Conversations 2: no rejected offer shown again | 0 of 30 turns (0-11%) | yes |
| Conversations 3: nothing shown without a page read in that turn | 0 of 30 turns (0-11%), code's marks | yes |
| Conversations 4: at least 5 of 6 end well | **5/6** (44-97%), code's marks | yes, at the minimum |
| Eight first searches (no pass rule) | 8/8 finished (68-100%): 7 offers, 1 "impossible" (D05) | reported |

The first run had 60/60, 0 failures of rules 1-3, 5/6 and 8/8 (7 offers, D05 "impossible"). The turns are not independent
(six conversations), so the range for 0 of 30 turns is too narrow as a claim about conversations.

## Settings, times and spend

Model `openai/gpt-6.2-sol` at `openai`, effort medium for the search and low for the reader (`reader-1`),
`TECHSCOUT_SCOUT_MESSAGES=append`, shops and catalogue from the database, turn mode `hybrid` (the final code's default;
the first run used `steps`). First searches were pinned to catalogue run `20261202T232517Z-b399ed`. The usual OpenRouter
key of this machine was used (the first run used a second one). Sealed file SHA-256 checked just before the run: it
matches `sealed-manifest.json`.

| Part (in run order) | UTC, 4 Dec | Seconds | Settled USD | Uncertain | Cap |
|---|---|---|---|---|---|
| First searches D01-D08 | 00:02:46-00:09:45 | 33.5-68.3 each | 0.4985 | 0 | 1.20 |
| Six conversations, 30 turns | 00:10:01-00:21:02 | 4.6-61.9 a turn | 0.6836 | 0 | 2.40 |
| Test A, 60 messages | 00:21:17-00:26:24 | 2.4 mean, 4.7 max a message | 0.0989 | 0 (60 calls, all completed) | 0.90 |
| **Total** | | | **1.2809** | **0** | 4.50 |

The first run spent 2.45. V3 turn 1 shows USD 0.95 and turn 2 USD -0.895: a search reservation held at the end of the
question turn, then released. V3 settled at 0.0749. Not every turn mode or cache setting matches the first run, so the
cost difference has no single cause shown here.

## Sealed half (counts only)

One English message was wrong: its intent was right and its reference was wrong. No limit was loosened. Reported, not a
pass rule: the question's topic was right in 56 of 60.

## Failures and weak answers in the development conversations

**Rule 4 failure: V2** (code's mark). The buyer said "ba3d ma fakkaret, 256 a7san" (256 is better); Scout asked
"Baddel la iPhone 16 256GB?". The scripted buyer never answered, 256GB was never applied, and turns 3, 4 and 5 showed
128GB phones or listings without a stated storage. This is the same failure as on 3 Dec.

The following were read by an AI reviewer (17 turns code left for review), are not pass rules and were not checked by a
person:

- **Scout asks before a change the buyer stated:** V2.2 (above), V3.5 ("bring back what you just dropped": asks, and the
  drop still stands at the end, though the check expects the offer allowed again) and V6.2 ("ok iza refurbished ma 3ande
  meshkle": asks, used stays off). Hasan's rule is that a clear loosening applies at once. Same three as on 3 Dec.
- **V4.3:** "Compare the first two" was answered with "Which option do you mean?", although two cards were on the newest
  list (numbered 1 and 3). No comparison was made. Not noted on 3 Dec.
- **V1.1:** searched at once where the check expects a question about the laptop's use.
- **V2.1** names IT Promax at USD 820 in its text, not as a card ("not available now"). V2.5 shows another IT Promax page
  at USD 799, in stock. Code matched the cards to pages read; the texts' amounts were not checked one by one.
- **V2.3 and V2.4** keep cards whose titles do not show 256GB, because the swap waited for an answer (marked `review`).
- **V3.2:** for about $350 the two cards are USD 130 and USD 219; a third listing could not be re-checked.
- **V1.4, V3.4:** one card is left. V1 and V3 say more was looked for; nothing else was shown.
- **V4.1:** the text is the code's fallback wording (the reply naming no reason for the choice).
- **V5.1, V5.2:** one sentence of code's caveat follows the same caveat in the reply. V5.1 and V5.2 show the same three
  offers.
- **V2.5:** the card and text offer 128GB although the buyer said 256 is better.

Turns that errored or timed out: none. The other turns passed code's marks. "ok" from code is not a judgement of the
wording, and rule 3 is checked on cards, not on every amount in a text.

## First searches

8/8 finished in 33.5-68.3 s (28-58 s on 3 Dec), no timeouts or fallbacks, none over 120 s. D05 (an iPad Pro with 32GB of RAM) ended
"impossible", as before. D03 found no best match: one alternative (condition not stated) and one unavailable. The
model's summary was replaced by code in D02, D03 and D06 (unsupported price rank or condition words). One shop (`gamma`)
was slow in D01, D05, D07 and D08. 12 page reads failed. Correctness was not graded by a person.

## What is not shown

- Small n: 60 messages, 20 per language, six conversations, eight searches; one run each on one night.
- The conversations and D01-D08 are development ones the builder has seen, and were run before.
- Nothing says whether the sealed items were seen by the builder between the two runs.
- No person judged the replies or graded the first searches. No buyers took part.
- The runs used this machine's checkout of `437c4ba`, not the hosted page; its image and server were not tested.
- The change since the first run in intermediate versions, and the cost of `hybrid` against `steps`, are not isolated.

## Files

`conversations/` (the runner's records), `first-search/` (reports, rows, catalogue pin, spend) and
`test-a-summary.json` (counts and settings only). Per-message results of test A, which hold sealed texts, stay outside
the repository.
