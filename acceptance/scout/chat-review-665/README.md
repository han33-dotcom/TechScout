> **Evidence index:** Review of the hosted chat, 3 Dec (#665) · status: **development** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Review of the hosted chat, 3 Dec 2026: causes, fixes and replays (#665)

Five simulated buyers used the hosted chat on 3 Dec 2026, 15:44 to 15:57 UTC (code `0704265`, conversation on, appended
messages on). Hasan's review listed nine findings and seven smaller ones. This folder records what caused each one, what
was changed, and what the same five conversations did on a real model before and after the changes.

The five conversations are made up for that review. They are development requests: none is from an evaluation set or
from the sealed comparison requests ([#610](https://github.com/han33-dotcom/TechScout/issues/610)).

| File | What |
|---|---|
| `conversations.json` | The five conversations, as typed on the hosted page |
| `before/`, `after/`, `after-2/`, `after-3/`, `after-4/` | Each conversation's replay record (gzip): Scout's messages, the plan, the reader's output, the search's run record, ledger connections after each turn. `after-2` is a second run of two conversations; `after-3` and `after-4` were made during and after the review's fixes |
| `summary.json` | The figures below, per conversation and turn |
| `eval/chat_replay_665.py` | The replay tool (paid and live; tests in `tests/test_chat_replay_665.py`) |

## What caused each finding

Causes 1, 2 and 4 were read from the shared ledger and the session log of 3 Dec, and reproduced where the note says so.
The hosted server's own log was not read (no AWS access from Ahmad's laptop).

| # | Finding | Cause | How it was established |
|---|---|---|---|
| 1 | Two turns in a row failed at once (15:56:34 and 15:57:15 UTC) | **The page ran out of ledger connections.** `ledger_budget` built a new connection pool for every search and every buyer message, and a dropped pool keeps its connections open until Python's cycle collector runs. The hosted page's ledger login allows 10 connections. | The ledger has no job for either failed step (the search of the first, the reader of the second), so both failed while opening their ledger job, before any model call. A test that opened four ledgers as the page did (used by 1, 6, 1 and 6 threads, the cycle collector off) left 12 connections open, and 0 after a forced collection. In the "before" replay, with the collector on, the process held 1, 1, 2, 4 and 6 after its first five turns. The login's limit of 10 is in the database's role settings. The exact error text is in the server log, which was not read. |
| 2 | A failed turn counted its whole hold (USD 1.00, then USD 0.30) | By design: an unknown cost counted as the whole allowance. Both failures had spent nothing in the search (the first: USD 0.0025 for its reader call). | The ledger's attempts of the two conversations. |
| 3 | Follow-up questions got a list of offers instead of an answer | **Code replaced the model's whole reply** when one phrase in it could not be confirmed, and the replacement is a list of the offers. | Replayed: in the "before" run 3 of 7 search replies were replaced, for "$5.82" (a correct difference between a price and the buyer's budget), a screen size and the word "FE". In the "after" run the reply to the same earbuds question was objected to for one sentence ("brand new") and kept the rest. |
| 4 | A search waited 4 min 18 s and then said it could not finish in time | **A whole-ledger read from Ahmad's laptop held the ledger's lock.** `Ledger.snapshot()` locks the ledger's header row while it downloads every entry (175,471 rows, 152 MB). It started at 15:49:44 UTC and was stopped at 15:54:54; the search's ledger job, asked for at 15:50:37, was opened at 15:54:55.9. | The session's command log and the job's `started` time in the ledger. |
| 5 | The reply's pick and card 1 disagreed | Code orders cards by price within a tier; the model picked the offer marked new, the cheaper card 1 did not state its condition. | The stored conversation and `verify.check_offers`. |
| 6 | "TechScout doesn't cover desktop computers and PC parts" on a laptop request | "graphics card" and "GPU" were strong words for the desktops label in `scope.py`, as the review suspected. | Reproduced offline. |
| 7 | A reply named an offer and its price with no card or link | The search had read the offer and excluded it (another model); excluded offers were never shown. | The stored conversation: the offer is there with tier `rejected`. |
| 8 | The reply repeats the cards | Partly the replacement list of finding 3; partly the model's own summary of a first search. | Replays. |
| 9 | Internal wording ("Searched live: no fresh catalogue for ...", "assistant's note, not a checked fact") | Code's coverage lines, written for the team, and the replacement list of finding 3. | Code. |

Found while replaying, not in the review: **a first message that is a link with a question** ("is this a good price?
<link>") was read as unclear and answered "Which option do you mean? Tap it or tell me its number." with no option on
screen. On the hosted page this message failed earlier, for cause 1.

## What was changed

| Finding | Change | Where |
|---|---|---|
| 1 | One pool of ledger connections for the process; a refused connection is tried once more; the cause of a failed turn is logged with its traceback | `app/scout/__main__.py`, `conversation_turn.py`, `conversation_api.py` |
| 2 | A failed turn counts what it can have spent: nothing before its first model call, settled calls at their cost, an open call at its worst case; unknown stays the whole allowance | `conversation_turn.py` (`failed_spend`, `TurnStopped`) |
| 3 | In the chat, a reply keeps the sentences code can confirm and says a part was left out (rules under "Found in review"); how far a price lies from the buyer's own figure is a confirmed amount when a whole word says which way, in three languages; the later-turn prompt asks for the answer first | `agent.py` (`salvaged`, `unsupported_amounts`, `STEPS_NOTE`) |
| 4 | A ledger wait ends after 30 s; the page shows how long a turn has waited, says when it is slow, and offers Try again after a failure or a timeout; `docs/hosted-demo.md` says never to read the whole ledger while the page is in use | `__main__.py`, `page.py`, `conversation_turn.py`, `conversation_api.py` |
| 5 | When the buyer's own words ask for new, the picks whose page says new come before the picks whose page does not say; which offers are picks does not change | `verify.py` (`stated_new_first`), `agent.py` |
| 6 | A graphics card counts as a PC part only when the request names no covered device | `scope.py` |
| 7 | Offers the search read and excluded are listed under an answer with no option, with why and a link | `conversation_turn.py` (`excluded_cards`), `page.py` |
| 8 | When code replaces a reply and cards are shown, the offers are not listed again as text. A first search's own summary still describes its picks: its prompt is the evaluated one and was not changed | `agent.py`, `conversation_turn.py` (`chat_text`) |
| 9 | The chat leaves out the coverage lines (the run record and the single-search page keep them) | `conversation_turn.py` (`chat_text`) |
| smaller | "Here is what I found" for the first options; "Exact match" only when a model was named; Arabizi labels; a reload returns to the conversation; Recent marks a running conversation; a question that brings the same cards back keeps their order; an earlier option that a later search excluded is no longer headed "Your link" | `conversation_turn.py`, `conversation_steps.py`, `conversation_api.py`, `page.py` |
| found here | A link in the first message is searched at once | `conversation_turn.py` |

Not changed: card numbers keep counting across searches, so a list whose cards really change can still read 3, 1, 2;
and the ask-once rule before loosening (Hasan, 3 Dec).
`Ledger.snapshot()` itself still locks: the rule is in the runbook, and the page now fails fast instead of waiting.

## Replays: the same five conversations before and after

All on Ahmad's laptop through `create_app(conversations=True)`, `openai/gpt-6.2-sol` at medium effort, the hybrid turn
mode, `TECHSCOUT_SCOUT_MESSAGES=append`, live shops, 3 Dec 2026. "Before" is `main` at `0704265`; "after" is this
branch. One run each, so a difference in what the shops or the model answered is not separated from the changes; the
rows that follow from code alone say so.

| Turn | Buyer's message | Before (`0704265`) | After |
|---|---|---|---|
| rima 2 | Just show me options (the search ran while Scout asked the budget) | "These still fit your list. I re-checked them at 18:55." | "Here is what I found. I checked each one at 20:05." |
| rima 3 | which one wont fall out when i run? n why is the 12 dollar one last | Answered. In this run the reply passed the checks; on the hosted page the same question got the replacement list. | Answered. The checks objected to one sentence (for "brand new"); it was left out, the rest was kept, and a line says a part was left out. |
| abukarim 1 | The Arabizi first message, "ya3ne 150 dollar" | Replaced by the list ("A7san el khiyarat ... Lesh: assistant's note, not a checked fact"), because the reply said "$5.82" over the budget. Two coverage lines. | The model's own Arabizi reply, which says "$5.82" over the budget. No coverage lines. |
| abukarim 2 | shu ya3ne condition not stated? w ayya wa7ad btensa7ne ekhod | Replaced by the list again (the checks objected to "$5.82" and to "7 inch"; the reply itself was not kept). Neither question answered. | Both answered: it names card 1 and why, and explains that "Condition not stated" means the shop did not say whether the phone is new. |
| jad 1 | Samsung Galaxy S25 256GB, max $650 | No option. The text names the S25 at $850 and the FE at $640, with nothing to open. | The same kind of answer, with the three excluded offers listed under it, each with why and a link. |
| jad 3 | Yes (used is fine, max $600) | "No suitable offer could be confirmed at the shops checked." The reply was replaced for the word "FE". | An answer that says what was found; one sentence left out; one excluded offer listed. |
| maya 1 | The laptop request with "an RTX graphics card" | The pick and card 1 agree in this run. Ends with the wrong "desktop computers and PC parts" notice and the coverage lines. | The pick is card 1, the offer marked new. No scope notice, no coverage lines. |
| maya 2 | you said your pick is the ThinkPad but number 1 is the HP, which is it? ... | Answered. (On the hosted page this turn failed at once: cause 1.) | First run: a model call's ledger step ran out of time and the search ended with its fallback, now with Try again. Second run: answered. |
| nour 1 | is this a good price? + a Classic Phones link | "Which option do you mean? Tap it or tell me its number." | Searched. The link's page could not be read; three comparable offers with prices are shown. |

| | Before | After | After, second run (jad and maya, final code) |
|---|---|---|---|
| Replies written by a search | 7 | 8 | 4 |
| Replaced by the list of offers | 3 | 0 | 0 |
| Shortened (a sentence left out, the rest kept) | not possible | 2 | 1 |
| Ended with the search's fallback | 0 | 1 | 0 |
| Ledger connections held by the process after each turn | 1, 1, 2, 4, 6, then the counter's own connection dropped | 1 after every turn | 1 after every turn |
| Counted against the conversations' limits | USD 0.49 | USD 0.89 | USD 0.35 |

The "after" total is higher because of holds, not searches: one model call (USD 0.29) and one reader call (USD 0.14)
timed out at their ledger step and count at their worst case. Both replays after the changes ran while a catalogue
catch-up run (started 17:31 UTC) was booking its reads in the ledger: the ledger steps around each model call took a
median of 3.6 s before it started and 6.0 s and 10.8 s during it, from the laptop. Timed alone afterwards, opening a
ledger job took 1.9 to 2.6 s with a new pool per job and 0.5 to 0.9 s with the shared pool, so the change itself makes
these steps shorter.

The second run's first turn took 319 s: the laptop fetched the catalogue that run had just published. Its reply
showed one card without a price, because the shop's page could not be read; that behaviour is not new.

The second run's process (the whole page in one Python process on Windows, two conversations, the cold catalogue
fetch) peaked at 860 MB; the two later runs at 846 and 806 MB. The hosted container's own figure is `GET /api/health`
after the deploy.

The "after" runs were made with a plain new-first order in the checker, which the review replaced (below). For the
laptop request the final rule gives the same first card: the offer marked new is the only pick, and the cheaper one of
unstated condition is a close alternative.

## Chat with appended messages on a real model

Both replays ran with appended messages, as the hosted page does. Cache figures are from the ledger's record of each
model call (`provider_usage.tokens.cached_tokens`).

| | Before | After | After, second run |
|---|---|---|---|
| Model calls in searches | 20 | 21 | 11 |
| Later calls (the second call of a search and on) | 13 | 13 | 7 |
| Input of the later calls read from the cache | 49.2% | 49.5% | 45.2% |
| Later calls that read all of the call before them | 11 of 13 | 11 of 13 | 6 of 7 |

So the reuse measured on single searches ([caching-412](../caching-412/README.md)) also happens in conversations: in
a first search, in a later search with the list, and in the multi-step run of a follow-up. A later call that did not
read all of the call before it had shortened an earlier turn to fit the size allowance (the laptop search's third and
fourth calls in the "before" run) or was the one-message recovery call after a timeout. No reply was lost to appended
messages: no call failed for its input, and the one fallback in these replays is the ledger wait above.

## Found in review, before anything was pushed

An independent review tried to break the change. It demonstrated six problems and several smaller ones; all were fixed
before the first commit, and each has a test in `tests/test_scout_chat_review_665.py` or `tests/test_scout_chat_page.py`.

| Found | Fix |
|---|---|
| A shortened reply moved a price to another shop: with "Alpha Shop lists the black pair. Beta Store's pair is brand new. It costs USD 39.00.", leaving out the second sentence left USD 39.00 reading as Alpha Shop's (it is Beta Store's). A second round found the same through "Alpha Shop's costs more. It costs USD 30.00." | After a sentence is left out, the following ones are left out until one names a shop itself, and any later sentence with an amount must name its own shop. At least a third of the reply must be left. Of the review's ten cases, nine are replaced whole, as before the change; in the tenth nothing leans on the sentence left out. |
| A plain "new first" sort in the checker changed which offers are the three picks: for "around $1000", offers at USD 900 and 950 of unstated condition were demoted below picks at USD 1300 and up. | The checker's order is as it was. Only when the buyer's own words ask for new are the picks marked new put first, and the set of picks does not change. |
| Invented amounts passed as "differences" from the buyer's figure ("less" inside "wireless"; "USD 50 under your budget" for a card that is over it). | The rule between two cards is as it was evaluated. The new rule for the buyer's figure needs a whole word that says the right way. |
| A reader call that raised after it was sent counted as USD 0. | The reader's ledger holds are followed as a search's are. |
| The waiting clock of a second turn started where the first one stopped. | Each turn has its own start. |
| An excluded used pair was listed as "a different model". | Facts from the page come first (not new, over the maximum, out of stock); nothing is listed after a fallback, where no model reviewed the listings. |
| Smaller: Try again could apply a change twice; the link rule skipped the reader's currency question; a coverage line could be cut out of a model sentence; excluded offers were not drawn beside the buyer's own link; a lock timeout was waited for twice and the retry replaced the pool; design C's budget still made a pool per search. | Each fixed. The lock timeout is now 30 s. |

The review confirmed that a failed turn is never counted for less than it spent, that the shared pool is safe across
the page's lanes, that excluded offers never include a buyer's rejection or an outside seller's listing, and that every
server text reaches the page through `textContent` or `link()`.

The "after" and "after, second run" replays above were made before the review. `after-3/` and `after-4/` are replays
of two conversations each, made during and after its fixes:

| Run | Conversation, turn | What happened |
|---|---|---|
| after-3 (the first tightened rule: at least half must be left) | rima 3 | The reader read the question as unclear this time and Scout asked what to change; no search. |
| after-3 | jad 3 | The reply was objected to for "FE"; under the half rule too little was left, and it was replaced by "No suitable offer could be confirmed at the shops checked.", with the excluded offer listed under it. |
| after-4 (the final code) | abukarim 2 | Shortened: the recommendation and its reason are kept. Two sentences were left out: the one with "$5.82 zeyde" (a spelling of "more" the rule did not know; it knows it now) and the explanation of "Condition not stated" that followed it. |
| after-4 | jad 1 | No option; three excluded offers listed: a different model, over the maximum, over the maximum. |
| after-4 | jad 3 | Shortened: what was found is kept, three sentences left out, one excluded offer listed as over the maximum. |

In `after-3` and `after-4` every later model call read all of the call before it from the cache (7 of 7 and 8 of 8;
63.1% and 60.6% of the later calls' input), and the process held one ledger connection after every turn.

## What is not shown

- Nothing here ran on the hosted server. The connection limit was not hit on purpose there, and the server log of the
  two failures was not read.
- One replay before and four small ones after, each a single run: how often a reply is shortened or replaced is not
  measured, and the last fixes (the spelling of "more", the picks' order, the thresholds) were run on two conversations
  only.
- The page changes were tested in Node with a simulated document (`tests/test_scout_chat_page.py`) and looked at once
  in a desktop browser at phone width, on a local page showing the replayed conversations (Arabizi labels, the excluded
  rows, Try again on the timed-out turn, the reload). Not on a real phone, and not while a search was running.
- The Arabizi labels were written in Ahmad's session and need a Lebanese reader's review.
- The order of the picks (finding 5) changes for every search whose request says "new". No evaluation request was run
  with it.

## Spend

Five replays, 3 Dec 2026, 16:55 to 19:08 UTC, on Ahmad's ledger login: about **USD 1.75 settled** in the ledger for the
model calls, and **USD 0.57 held** for three calls whose cost the ledger could not confirm (the model call and the two
reader calls that ran out of time at their ledger step). At most USD 2.32. The conversations' own limits counted
USD 2.16 (0.49 before; 0.89, 0.35, 0.22 and 0.22 after). The hosted page's day limit was not used. Eight more ledger
jobs named `diag-665-*` reserved USD 0.01 each and released it unsent (the timing above).

Run on Ahmad's instruction in the session, to verify the review as its message asked. Hasan's yes in the session, which
the conversation plan asks for before paid runs, was not asked for.

To repeat: `python -m eval.chat_replay_665 --inference <inference.json> --out <folder> --show-flagged` (about USD 0.50
for the five conversations; it stops before a conversation that could pass `--cap`).
