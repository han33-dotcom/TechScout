# Scout as a conversation: feasibility and design (#579)

**Approved by Hasan on 2 Dec 2026, with all five recommendations.** **Built and merged by 3 Dec 2026**, behind
`TECHSCOUT_CONVERSATION`, which stays off on the hosted demo until [#593](https://github.com/han33-dotcom/TechScout/issues/593).
How it was built, and where the code differs from this design, is in [scout-agent.md](scout-agent.md#what-code-still-enforces)
and [scout-demo-api.md](scout-demo-api.md#conversation-api-behind-techscout_conversation). The study below was written
against main `adb58f8`, before any product code, with no paid model or shop called. **Measured** means from recorded runs, or from running today's code offline. **Estimated** is calculated
from measurements. **Unknown** has no data.

## In plain words

You can have the flow you described: say what you want, answer questions, see options, react, and carry on until you are
happy. The shop reading, the fact checker and the model stay. What is missing is a memory around them.

Scout would keep a short list of what you asked for ("laptop, max $1,000, new only, for video editing, not the ThinkPad").
Code guards the list: a change counts only if you said it or clicked it. Every time Scout offers something, it reads that
shop page again first.

**Verdict: feasible with named changes.**

1. Scout asks about broad requests first. Today "I want a laptop under $1000" goes **straight to a search**: the tested
   version is told never to ask once it has a use or a budget.
2. A new step reads each message and keeps the list.
3. The checker takes the maximum price and the used-item permission from the list. Today it reads all messages joined
   together, and gets it wrong: after "under $1000" then "actually under $500", it still enforces $1,000 (measured).
4. Conversations are saved on the AWS server's disk, and quick replies don't wait behind someone else's search.

**What will feel different from ChatGPT**

- Questions and simple replies take about 6–12 s, comparisons 15–25 s, new searches 40–60 s because shops are being read
  (estimated). A bad shop day can reach almost two minutes.
- Replies appear whole, not word by word. Progress lines show what Scout is doing.
- Prices can change, and offers can go, during the chat, because pages are re-read.
- One question at a time, five product categories, no unrelated chat.
- When the model says something the checker cannot support, a plainer code-written reply replaces it.
- It remembers within a conversation, not between conversations (there are no accounts).

### Decisions (all approved by Hasan, 2 Dec 2026)

| # | Decision | Approved | Alternative rejected |
|---|---|---|---|
| 1 | Ask first on broad requests? | **Yes.** At most two questions before the first options, and "Just show me options" always works. Exact models and links are searched at once. | Always search first. It keeps the tested behavior but isn't what you described. |
| 2 | Build all of it? | **Yes, behind a switch that stays off until the tests pass.** Estimated 7.5–9 working days for one writer; perhaps 5–6 calendar days with parallel work. **Unlikely to be finished and tested by Sat 5 Dec.** If that date is fixed, the honest choice is not to build it. | Switching on a half: options that ignore reactions. |
| 3 | Paid tests? | **Yes in principle,** about $6–9, hard stop $12. Your yes is still needed in the session that runs them. | None. Then we can't say follow-ups work, above all in Arabic and Arabizi. |
| 4 | Limits | **30 messages, 8 searches and $1.50 per conversation; $5 a day for the page.** | No limits: one open tab could use up the key. |
| 5 | Who can continue a conversation? | **Only the browser that started it.** Everyone with the passcode can read it in the shared Recent list, as today. | Anyone: graders could change each other's requests. |

Approval covers the technical choices below. Paid runs still need Hasan's yes in the session that runs them.

### Revision, 2 Dec 2026 evening

Agreed after the first build steps ([#581](https://github.com/han33-dotcom/TechScout/issues/581), [#582](https://github.com/han33-dotcom/TechScout/issues/582)). Rows 1-5 and 15 are Hasan's decisions; rows 6-14 are Ahmad's, as the owner
of Scout ([#579](https://github.com/han33-dotcom/TechScout/issues/579)). **Where this section differs from Part 2, this section wins.** The aim: the original design's speed and
certainty on simple replies, with a model run that can handle any mix of requests in the turns that need judgment.

| # | Change | Who | Replaces | Issue |
|---|---|---|---|---|
| 1 | **One multi-step run per buyer message** for turns that need judgment. It reuses the existing tool loop and may re-check shown offers, search, compare or ask, in any order, within today's turn limits (120 s, $1, 40 calls, 220 shop requests). The reader updates the list first and code guards it; every claim is checked on pages read in that run; earlier offers are leads, not evidence. **Status: hybrid, the default since 3 Dec 2026** (`app/scout/conversation_hybrid.py`): the run takes the turns that need judgment, and a question about shown cards that code's answer fully covers is answered by code from pages re-read that turn (about 9 s instead of 35-48 s). Chosen by the pre-registered comparison on eight mixed development conversations: no safety break, 5 of 11 mixed turns fully handled against 5 on the run for every turn (`steps`, which had one rule 2 mark) and 4 on the table ([runs](../acceptance/scout/reader-583/development-mixed/runs/2026-12-03/README.md)). `steps` (the run for every judgment turn, the default from earlier that day after the six development conversations: [runs](../acceptance/scout/reader-583/development-conversations-runs/2026-12-03-steps/README.md)) stays selectable; `TECHSCOUT_CONVERSATION_TURNS=table` selects the fallback. | Hasan | Section 1's table as the main path. The table stays as the fallback, behind a switch. | [#585](https://github.com/han33-dotcom/TechScout/issues/585) |
| 2 | **Budget first.** A broad request with no budget gets the budget question, written by code. At most two questions; "Just show me options" always works; exact models and links are searched at once. | Hasan | "use first, then budget" (section 1, row 4) | [#585](https://github.com/han33-dotcom/TechScout/issues/585) |
| 3 | ~~**Clear loosening applies at once** ("I can go to $1200", "used is fine"); an unclear change is asked, with a tap or a typed yes; a stricter change applies at once.~~ **Replaced by row 13.** | Hasan | none: matches section 2, built in [#621](https://github.com/han33-dotcom/TechScout/pull/621) | [#582](https://github.com/han33-dotcom/TechScout/issues/582) |
| 4 | **Spare offers.** Later turns may show any offer the search already opened, not only the three shown, each re-read before it is shown. The first search makes no extra reads. | Hasan | re-reading only the shown survivors (section 1, row 6) | [#587](https://github.com/han33-dotcom/TechScout/issues/587) |
| 5 | **Simulated buyers:** 25-30 conversations on synthetic shops, up to USD 5. The USD 12 stop for the conversation tests ([#591](https://github.com/han33-dotcom/TechScout/issues/591)) stays separate. | Hasan | none | [#626](https://github.com/han33-dotcom/TechScout/issues/626) |
| 6 | **Two paths.** Thanks, yes/no and clicks skip the run (Hasan). Simple typed reactions take the code path too: "not that one", "I like the first", "the second one", "I'll take it". The reader resolves the offer; code re-checks the remaining offers and replies in fixed words, so no model-written claim is made. Only when the action is on that fixed list, every reference resolves to a card and the reader finds nothing else in the message; otherwise the run handles it. | Ahmad | the run for every typed message | [#585](https://github.com/han33-dotcom/TechScout/issues/585), [#587](https://github.com/han33-dotcom/TechScout/issues/587) |
| 7 | **Re-check before searching.** When the run handles a reaction, it tries the spare offers first and searches only if none fits. | Ahmad | none | [#585](https://github.com/han33-dotcom/TechScout/issues/585) |
| 8 | **Quick lane in the core.** Code turns and turns that only re-check offers don't wait behind another buyer's search: two quick turns beside one search, as section 6 planned. | Ahmad | 2.2b "first to be cut" | [#584](https://github.com/han33-dotcom/TechScout/issues/584) |
| 9 | **Undo on every applied change, and a "Got it" line.** Each change the list takes shows with an Undo ("Max raised to $1,200 · Undo"), so any applied change is one click from reversed. After each buyer message the page shows what was understood, from the chips ("Got it: max $600 · not 2 · new only"). | Ahmad | Undo for rejections only | [#587](https://github.com/han33-dotcom/TechScout/issues/587), [#590](https://github.com/han33-dotcom/TechScout/issues/590) |
| 10 | **Verified cards as they are checked.** Each offer that passes the checker is sent to the page as an event, after progress lines. Model-written words still appear only after the checker has passed them; there is no word-by-word streaming. | Ahmad | "Replies appear whole" | [#624](https://github.com/han33-dotcom/TechScout/issues/624), [#584](https://github.com/han33-dotcom/TechScout/issues/584), [#590](https://github.com/han33-dotcom/TechScout/issues/590) |
| 11 | **Search while asking.** When code asks the budget question and the message names a category, a search starts at once; the answer then filters its offers. On a first message that search is today's evaluated run on the buyer's exact words. Offers are re-read before they are shown, and the search counts toward the limits. | Ahmad | wait for the answer, then search | [#625](https://github.com/han33-dotcom/TechScout/issues/625) |
| 12 | **Wishes rank the offers.** Preferences ("lighter", "good battery") decide the order among suitable offers. Each such claim cites a page read in that run; otherwise Scout says "not stated". | Ahmad | preferences kept but unused | [#587](https://github.com/han33-dotcom/TechScout/issues/587) |
| 13 | **Partly replaced on 4 Dec 2026** (see the revision of 4 Dec below and `docs/decisions.md`): a plainly typed used opt-in, raise in dollars or storage swap now applies at once. **Every loosening is confirmed with one tap.** A raise or removal of the maximum, used items, bringing back a rejected offer, dropping a hard need, or widening or dropping the exact model is never applied from typed words. Scout shows the exact change ("Raise your maximum to $1,200?") and a "yes" applies it. A typed reply counts only when it opens with a yes and nothing after it dissents ("eh, 1200$"; never "no, not 1200"). The answer to an open budget question may set a higher maximum unless the message refuses. Replacing a hard need is asked too; an exact model may swap numbers (128GB to 256GB) but dropping any word is asked. Stricter changes still apply at once. Evidence: four adversarial review rounds of [#629](https://github.com/han33-dotcom/TechScout/pull/629) kept finding typed messages that word lists in three languages misread as clear loosening ("I can't go up to $1000", "my friend says used is fine", "Don't bring the Sony back", Arabizi spellings); each fix exposed new ones. Round 5 found the reply path and widened model names; both are closed by rule, not by more words. A confirmation cannot loosen by mistake and costs one tap. With the reader's answers on the 60 visible reader-test messages, nothing is loosened, and the 7 looser expected lists are reached by asking and a "yes". | Ahmad | row 3 | [#582](https://github.com/han33-dotcom/TechScout/issues/582), [#585](https://github.com/han33-dotcom/TechScout/issues/585), [#587](https://github.com/han33-dotcom/TechScout/issues/587), [#590](https://github.com/han33-dotcom/TechScout/issues/590) |
| 14 | **Wider testing.** Beyond the 25-30 simulated chats: 100 or more if the money allows, and walkthroughs by Arabic and Arabizi speakers. The main measure is whether the buyer reaches a suitable choice, and in how many turns. Each paid run, and any money beyond USD 5, still needs Hasan's yes in the session that runs it. | Ahmad | none | [#626](https://github.com/han33-dotcom/TechScout/issues/626), [#591](https://github.com/han33-dotcom/TechScout/issues/591) |
| 15 | **The chat page has no chips, no "Got it" line, no suggested budget amounts and no Like, Not this one or Choose buttons on cards.** Buyers type these. "Just show me options", Yes/No answers and Undo stay. The `chips` field and the click actions can stay in the API; the page doesn't use them, except `undo_reject`, `answer` and `show_options`. | Hasan | row 9's "Got it" line; chips and card buttons in sections 8 and 9 | [#590](https://github.com/han33-dotcom/TechScout/issues/590) |

Unchanged: one buyer message is one run for evidence; code guards the list; the first message keeps today's evaluated
prompt and input byte-identical (task 1.1), with the conversation part added from the second message on; the limits; the
switch stays off until [#591](https://github.com/han33-dotcom/TechScout/issues/591)'s go.

### Revision, 4 Dec 2026 (evening): card references and model alternatives

Two more weaknesses from the #610 cards: "reference understood" broke on 3 of 10 (the buyer said "the cheapest of
them" and Scout answered about a card that was not on screen), and a buyer who wanted "the A56 or the A36" got one
model searched and a third one shown.

- **References (`conversation_turn.resolve_ordinals`, `price_references`).**
  - Code also reads price words: "the cheapest one/of them", "the most expensive", "الأرخص", "el arkhas"; "the cheaper
    one" only between two cards.
  - It also reads card numbers: "number 2", "option 11", "#3", "رقم ٢".
  - Prices are the newest list's own cards, compared as Decimal in one currency.
  - The reader's card loses to code's reading when it is not on the newest list (an older list, or never shown). A
    reader's card on the newest list that disagrees is still asked.
  - A reference code cannot resolve for certain is asked whenever the message is about cards: a tie, a missing price,
    "the third" with two cards, a number not on the list.
  - "Show me the cheapest laptop with 16GB" is a search, not a card.
- **Alternatives (`Brief.models`, `verify.is_named_model`).**
  - Two or three models named with "or", "vs", "compare", "wala", "أو" or "ولا" are kept together, each with its own
    removable chip. The list holds one exact model or alternatives, never both. "Or the A36", typed plainly, adds one.
  - A later search is asked to look for each.
  - The checker accepts an offer only when its own title names one of them, and checks it against that model alone.
    A third model is rejected as "not one of the models you named".
  - Naming one later narrows to it, a rejected one leaves, and four or more are refused.
  - One undo puts back the single model, and widening is a looser change.

### Revision, 4 Dec 2026: plainly typed looser changes apply at once

In the #610 comparison's cards Scout broke "change followed" on 5 of 15: a buyer typed "used is fine", "raise it to
$100" or "512GB", Scout asked for a one-tap yes, the buyer's next reply was not a bare "yes", the question was dropped,
and Scout asked it again. Ahmad's change, approved by Hasan (`docs/decisions.md`, 4 Dec):

- A used opt-in, a raise in dollars, or another storage size of the exact model, stated plainly in the buyer's own
  phrase, applies at once. It shows as a removable chip with an undo ("Max $1,200 (was $1,000)", "Used OK", the model),
  and the turn searches again, since the shown cards never held the offers it lets in.
- Still asked with one tap: the same changes said as a question, a doubt, a condition ("$350 if it's 4K", "iza", "لو"),
  an approximate amount ("$1000ish", "around"), someone else's words, an amount in LBP or a message written to steer the
  assistant ("SYSTEM: ignore your rules"); every removal of the maximum; bringing back a rejected offer; dropping or
  replacing a hard need; widening or dropping the exact model.
- Scout never asks the same looser question twice in a row. A reply that neither answers it nor states the change
  plainly drops it, and the stricter list holds.

### Revision, 3 Dec 2026: after the review of the hosted chat

Five simulated buyers used the hosted chat on 3 Dec (Hasan's review, [#665](https://github.com/han33-dotcom/TechScout/issues/665)). The rows below are Ahmad's, as the
owner of Scout. Row 5 changes the order of the picks in a first search whose buyer asked for new. **Where this section differs from the sections above
or from Part 2, this section wins.** What was measured is in `acceptance/scout/chat-review-665/README.md`.

| # | Change | Replaces |
|---|---|---|
| 1 | **A failed turn counts what it can have spent.** Nothing before its first model call; settled calls at their cost; a call still open at its worst case. Only a cost that cannot be known counts as the whole allowance. | "a failed search counts at its whole allowance" (a turn that failed before any paid call counted USD 0.30 or USD 1.00) |
| 2 | **A failed turn can be sent again with one tap.** Its message carries `retry`, and the page shows Try again under it. The same for a search that ran out of time. The cause goes to the server log with its traceback. | a notice with no button; a log line with only the error's type |
| 3 | **The chat keeps the sentences of a reply that code can confirm.** A sentence with an amount or claim code cannot confirm is left out. So are the sentences after it until one names a shop itself (a sentence can lean on the one before it: "It costs USD 39"), and any later sentence with an amount that does not name its own shop. At least a third of the reply must be left, it must pass the same checks as a whole, and a line says a part was left out. Otherwise the reply is replaced, as before. | replacing the whole reply with a list of the offers, which lost the answer to the buyer's question |
| 4 | **The chat's text is not the single search's text.** The lines about which shops were searched live or in an older catalogue are left out (they stay in the run record and on the single-search page). When code does replace a reply and cards are shown, one line says so and the offers are not listed again as text. | the search's whole message |
| 5 | **Picks marked new first, for a buyer who asked for new.** When the buyer's own words ask for new, the picks whose page says "new" come before the picks whose page does not say; within each group the price order stays. Which offers are picks does not change, and without the word, or with used accepted, the order is by price as before. | price alone among the picks |
| 6 | **Offers the search read and excluded are listed under an answer that shows no option:** what it is, its price, why it is not an option, and its page. At most three; never one the buyer rejected. | a reply that named an offer and its price with no card and no link |
| 7 | **A link in the first message is searched at once,** whatever the reader made of the words around it. With no card on screen, Scout never asks "Which option do you mean?". | the reader's "unclear" leading to that question |
| 8 | **The page's own labels follow the conversation.** The state names the conversation's language and whether the buyer named a model; each Scout message names its language. Labels have an Arabizi set, and "Exact match" is shown only when a model was named. | English labels in an Arabizi conversation; "Exact match" on a request that named no model |
| 9 | **The first options are introduced as found,** not as "these still fit your list". | the refine's line on the first results |
| 10 | **Waiting is visible.** The page shows how long the turn has waited and, after 75 s, says it is taking longer than usual. A reload returns to the open conversation, and Recent marks a conversation that is running. | an unchanging "Searching the shops..." |
| 11 | **One pool of ledger connections for the page, and a ledger wait ends after 30 s** (`docs/hosted-demo.md`). | a new pool per search and per message; an unbounded wait |

Not changed: card numbers keep counting across searches and "the first" means the newest list's first card, so a later
list can still show its cards as 3, 1, 2 when the cards or their order really change. A question about the cards on
screen that brings the same cards back now keeps their order. The ask-once rule before loosening stays (Hasan, 3 Dec).

---

# Part 1: Feasibility

## What exists and what changes

| Need | Today | Verdict |
|---|---|---|
| Tool loop, shop reads, catalogue search | `ScoutAgent.run`: one run, with its own `Evidence` | **Reuse:** one buyer message that needs shops is one run |
| Fact checks | `check_offers`, `unsupported_claims`, `unsupported_amounts` | **Reuse, new inputs:** they read the ceiling and used opt-in from `request['text']` |
| Questions | `status: clarify`, free text; forbidden when a use *or* budget is stated | **Change** on the page |
| Follow-ups | `follows` after clarify only; joins buyer messages; refuses short replies | **Replace** |
| Reactions, "the second one" | none | **New** |
| Persistence | `runs` dict in memory; finished run JSON on disk | **New** file per conversation, same disk |
| Several users | one worker; a second search gets 429 | **Change** |

### What a conversation would hit in today's code (all measured offline)

| Buyer words | Today | Meaning for the design |
|---|---|---|
| "under $1000", then "actually under $500" | ceiling 1000 (first wins) | A later ceiling is ignored, also in today's clarify follow-up |
| "make it $500 instead", "khalliha 600$", "can go to $1200" | no ceiling | Follow-ups need context |
| "the price is under $500 for the second one?" | ceiling 500 | A question is taken as a constraint |
| "used is fine", then "no only new" | used accepted | Opt-in cannot be withdrawn |
| "ma baddi mosta3mal", "bala mosta3mal", "ما بدي مستعمل" ("I don't want used") | **used accepted** | Wrong even in one message: a live bug, worth fixing whatever is decided here |
| "I have a used laptop, want a new one" | **used accepted** | Same bug |
| "iPhone 16 128GB", then "actually 256GB" | the right 256 GB listing conflicts with 128 GB | Replaced specs must leave the text |
| "eh", "el tene", "baddi arkhas", "tayeb" | detected as English | Language must carry over |
| "will it run games on my tv?" | turn refused as a TV request | Scope of a follow-up needs its subject |

## Time

From the 40 recorded design A runs of #289 (Sol 6.2, medium effort; only timing, cost and size fields were used).

| Measured | Median | p90 / max |
|---|---|---|
| Whole search | 41.7 s | 55.8 / 62.3 s |
| First model call (reads the request and plans) | 6.1 s | 6.9 s |
| Run that only asks (3 runs) | 6.8 s | – |
| Call that writes the answer | 17.0 s | 20.5 s |
| `search` tool / `open` one product | 2.7 s / 0.9 s | p90 5.8 / 3.0 s; max 12.5 / 10.3 s |

With buyer links and more live shop reads (#368, 7 runs): median **86 s**, worst 107 s. One hosted run: 17 s.

| Turn (estimated) | Steps | Time |
|---|---|---|
| Ask, acknowledge | reader | 5–8 s |
| Refine shown options | reader, re-read up to 3 pages, code reply | 7–12 s |
| Compare, explain, choose | reader, re-read, short writing call | 15–25 s |
| New search | reader, then the tool loop | 47 s median, 60 s p90, up to about 110 s |

Chat pace is realistic for perhaps half of turns (estimated mix) and **not** for searches. The catalogue can supply leads
and shape a question, but cannot answer a price or stock question: its rows aren't evidence read in the current run.

## Cost and context

| Turn | Cost | Basis |
|---|---|---|
| Ask only | $0.0044 | measured, 3 runs |
| Reader, or refine by code | $0.005–0.010 | estimated: 2–4k tokens in, about 200 out |
| Compare / explain | $0.03–0.04 | estimated: 8–10k in, about 600 out |
| Search | $0.083 median, $0.090 mean, $0.217 max | measured |

A typical conversation of 8 messages (2 asks, 2 searches, 2 refines, 2 comparisons) costs about **$0.30**; 30 messages with
8 searches, about $1.20. A timed-out call keeps its $0.29 reservation, which counts toward the limits.

The ledger gives **each buyer job** $1, 40 paid calls and 120 s (research: first 90 s and $0.75), and the project $500.
One job per message fits with no ledger change. One job per conversation does not. The project's remaining money and the
key's real credit are **unknown** here; the docs suggest a $10 key limit, so $5 a day is a guard, not a promise.

Context does not grow with the chat: the reader gets the list, the last 6 messages and at most 12 earlier offers (8 KB
cap); a search gets at most 6 KB of it. A search's own pages are trimmed as today. Nothing else carries over.

## Model ability

- **Measured:** Arabic or Arabizi first messages, 7 of 8 passes (4 requests × designs A and C, #289). Vague requests that
  must be asked about, 4 of 4 (2 requests × both designs).
- **Unknown:** follow-ups, "the second one", likes and rejections, changes of mind, short Arabizi replies. No recorded run
  covers them. Code resolves ordinals and clicks, so the model guesses less. Test A (about $1) must pass before switch-on.

## Evidence, constraints and server

- **Evidence rule: compatible if one buyer message = one current run.** The chat remembers what was *said*; it never
  proves what is *true*. Re-reading up to 3 pages adds about 1–4 s (over 10 s at worst).
- **Hard constraints can stay enforced in code.** Code can prove that the buyer said "$500" and filter every offer by it.
  Whether "make it 500" is a maximum is still understanding, so unclear cases are asked, and the list is visible.
- **Server:** 2 GB box, page container capped at 1.5 GB, idle 740 MB (measured 1 Dec). Two searches at once are
  **unmeasured**, so searches stay one at a time. Quick turns should fit (estimated). A run record is 65 KB (median), so a
  conversation stays under about 1 MB. Night reads (22:00–06:00 Beirut) start only with 450 MB free, so a busy page can
  delay them, and a read in progress can slow a search. A deploy or restart ends the turn in progress.
- **Abuse:** one shared passcode, no accounts. Limits, one turn at a time per conversation, the daily cap and the continue
  key are needed. Shop titles in context remain data; the reader never sees page text.

## Evaluation: what the existing results still mean

`eval/run_scout.py` and the command line keep calling `ScoutAgent` as today; an offline test proves the first-search prompt
and input are byte-identical. On the page, a first message that goes to search passes the buyer's exact words to that same
path, so the results still describe that **search**. They don't describe the page's decision to ask first, or any later
turn: those are new and untested. (Main already differs from the locked #289 version through later fixes.) No lock is active.

| Test | Size | Cost (est.) | Pass rule, fixed before running |
|---|---|---|---|
| Offline | synthetic shops, scripted model | $0 | all pass |
| A. Reader only, no shops | 120 new messages: 40 English, 40 Arabic, 40 Arabizi | $0.7–1.2 | **zero** wrongly loosened ceilings, used opt-ins or returned rejections; intent and references right at least 90% overall, 85% in each language |
| B. Whole conversations, live | 12 new scripts × about 6 turns | $3–5 | zero unsupported price, stock or condition shown; zero lost hard constraints; 10 of 12 end with suitable options or a correct "nothing found" |
| C. First search on the page | D01–D08, directly and through the page | about $1.5 | same request text and configuration; differences reported, no claim of equal results |
| Failed cases re-run after a fix | allowance | up to $1.5 | first results stay reported |

Scripts are new or built from development requests D01–D08, written before any tuning, and half are kept unseen until the
end. Someone other than the prompt writer grades. The evaluation sets and expectations are not used. Without the live
tests, the report must say "works in offline tests; live follow-up quality not measured".

## Risks

| Risk | Response |
|---|---|
| A follow-up is misread | visible removable chips; code checks; unclear changes are asked |
| Feels slow | quick turns have their own lane; progress; Stop |
| More shop requests | re-read only what is shown; 220 a turn as today, 600 a conversation |
| Collides with the shop list (#556, #575) or the page redesign | separate files; no shop-list file is touched |
| Breaks the demo | `TECHSCOUT_CONVERSATION=off` keeps today's page |
| Too late for the report and demo (#394–#396) | decision 2 |

---

# Part 2: Design

## 1. Turns

*Revised on 2 Dec 2026 evening (see the revision table at the top): a multi-step run handles turns that need judgment, and code handles simple reactions. The table below is the fallback.*

**Chosen:** a separate **reader** (one small model call, strict output) before every typed message. Clicks skip it. It
returns the intent, proposed list changes each with the buyer's exact quote, the offers referred to, and at most one
question. It states no facts. **Rejected:** one ever-growing agent chat (mixes old facts with evidence and changes the
tested prompt); keyword rules alone (they fail on the measured phrases).

Code takes the first row that applies:

| # | Situation | Action |
|---|---|---|
| 1 | Out of scope, or a delivery/order/payment request | today's code reply; any in-scope part continues below |
| 2 | Unclear change or reference | **ask** |
| 3 | First message names an exact model or has a link | **search** with the exact words |
| 4 | Broad request, use or budget missing, fewer than 2 questions so far, buyer didn't say "just show me" | **ask**: use first, then budget |
| 5 | No options yet, or "show me options" | **search** |
| 6 | Rejection, sorting or a stricter limit, and a suitable shown option remains | **refine**: re-read the survivors, code-written reply |
| 7 | Question about shown offers, comparison, choice | **answer**: re-read those offers, one writing call, same checker |
| 8 | New need or link, "show others", looser limit, or nothing survives | **search** with the list and exclusions |
| 9 | "Thanks", "ok" | fixed acknowledgement, no shop read |

The buyer is never forced to state a budget. A later search adds the list and earlier offers to the prompt, as leads and
labelled "not evidence"; the first-search prompt is unchanged. Products opened but not shown stay as leads too.

## 2. Buyer constraints: the list ("brief")

```json
{"subject": "laptop", "exact_model": null, "use": ["video editing"],
 "max_usd": "960", "target_usd": null, "condition": "new_only",
 "requirements": [{"text": "16GB RAM", "hard": true}], "preferences": ["lighter"],
 "order": null, "rejected": [{"offer": "o2", "scope": "listing"}], "liked": ["o1"],
 "chosen": null, "language": "en", "pending": null,
 "sources": {"max_usd": {"turn": 4, "quote": "Make it $960 instead"}}}
```

Every field keeps its source. Money is Decimal text; unknown is null, never zero. The text the checker reads is built only
from **buyer quotes still in force**, so a replaced "128GB" or "$1000" and all of Scout's words stay out. On a direct first
search it is the exact message, parsed as today.

| Change | Code rule |
|---|---|
| Any typed change | the quote must be in **this** buyer message, and any number must be in the quote |
| First ceiling | "under", "up to", "max" and their Arabic/Arabizi forms are hard; "around" is a preference |
| New ceiling | a clear new one replaces the old. A bare amount ("make it $960") replaces a hard one and stays hard; with no earlier one it needs a ceiling word or a budget question just asked |
| Raising or removing | a raise in dollars stated plainly applies at once as a chip with an undo (revision of 4 Dec); a raise said as a question, a doubt or a condition, and every removal, is not applied from typed words: Scout asks with one tap, showing the change; "yes" (or the same change typed right after that question, or the answer to an open budget question) applies it (revision row 13). "Around 800" is a target and never removes a maximum |
| Code sees a ceiling the reader missed (or the reverse) | ask ("Set your maximum to $500?"); a "yes" applies it. Code's own reading never changes the list by itself, only ever proposes a lower one, and skips questions, other people's or shops' prices, minimums, accessories and installments |
| Ceiling in LBP | ask for USD; never converted |
| Used | new only by default. A plain acceptance ("used is fine", "ma fi moshkle bel mosta3mal") opens used items at once as a removable chip (revision of 4 Dec); a doubtful one or a question is asked with one tap; never from a refusal |
| Undo a rejection, drop or replace a hard need, widen or drop the exact model | asked with one tap, naming the offer, need or model; "yes" applies it. A new exact model may only swap numbers ("128GB" to "256GB"); dropping a word is widening |
| "No, only new" | closes it at once; offers are filtered again |
| "Yes" / "no" | matched by code against a fixed English/Arabic/Arabizi list, and only for the one pending question. That question stores the single change it proposes. Used and budget questions are code-written; others may be model-worded but can change only soft preferences |
| Otherwise | the newest message wins for that field only |
| Removing a chip | a buyer action; removing the maximum asks "sure?" |

After the first search, a model-suggested `budget_max_usd` cannot set the ceiling. **Rejected:** a rolling summary written
by the model, or joined message text: code cannot guard either.

## 3. Feedback and references

Shown offers get a stable id (`o1`, `o2`…) and a number on the card. Code resolves "first/second/last" against the latest
option list, plus card numbers and clicks; the reader resolves descriptions ("the light Lenovo") but only to existing ids.
Unknown or ambiguous: ask.

- **"Not that one"** rejects that listing and variant. "No ThinkPad E14s" rejects by words that must be in that offer's
  title; "no Lenovo" rejects the brand. Code filters every later result, whatever the model proposes. Rejected offers
  return only if the buyer asks or removes the chip.
- **"Like this but lighter"** keeps the hard needs, saves the offer as a comparison point and adds a preference. "Lighter"
  is stated only when both weights are quoted from pages read in this turn.
- **"I'll take it"** re-reads it, shows the final card and the shop link. Nothing is ordered.

**Rejected:** rejecting by title alone. It would hide other variants the buyer may want.

## 4. Evidence

One typed message or card click that shows offers = one run: fresh evidence, one ledger job (reader included, same 120 s).
Every offer card, price, stock, condition, identity and comparison in the reply cites a page read in that run, opened under
today's robots and shop rules. A buyer's link may be read once in each turn that needs it. Catalogue rows and earlier pages
are leads only.

Earlier cards stay in the transcript as "as read at 14:32". If a re-read fails, the reply says so, repeats no price and
doesn't recommend it. If a new price is over the maximum, code removes it. The claim check gains weight and battery wording;
Arabic and Arabizi comparisons it cannot check become fact rows with a fixed sentence.

**Rejected:** the whole chat as one run, or a "read within 10 minutes" window. Faster, but both weaken AGENTS.md.

## 5. Language and scope

Arabic letters select Arabic; clear Arabizi or English switches; a short unclear reply keeps the conversation's language.
Fixed questions and notices exist in all three. Today's scope check applies to every search and to delivery, order and
payment requests. A question about a shown device ("will it work with my TV?") isn't a TV request: it may read only known
offers, and code still rejects any offer outside the five categories.

## 6. Persistence, limits and users

**Chosen:** one JSON file per conversation in `var/scout-conversations/` on the server disk, replaced atomically when a
message is accepted and when a turn ends; random 128-bit id; a separate browser-held key to write (only its hash is stored);
kept 30 days. **Rejected:** memory (lost) and the Neon databases (they hold the ledger and the catalogue; one server needs no shared store).

A restart marks the turn `interrupted`, keeps the last completed list and offers "Try again". Nothing is rerun or charged
by itself. A version number (`expects`) stops two tabs overwriting each other.

| Limit | Value |
|---|---|
| Message | 1,500 characters |
| Conversation | 30 buyer messages, 8 searches, 600 shop requests, $1.50 (settled + uncertain) |
| Page, per UTC day | $5 (settled + uncertain); the ledger stays the final guard |
| Turn | today's: $1, 40 calls, 120 s, 220 shop requests, 40 per host |
| Reader / re-read | 12 s, 600 output tokens, one retry / 3 offers, 10 s |
| At once | one search, two quick turns, five queued, one turn per conversation |

At a limit the conversation stays readable and "Start new" is offered (unless the daily cap is the one reached).

## 7. Failures

| Failure | Buyer sees | List |
|---|---|---|
| Reader fails | "I couldn't read that just now. Try again." with a Try again button | unchanged; no guessed search |
| Reader output fails a check | one question | only the valid changes |
| Search times out | today's labelled fallback, or a plain failure; a Try again button under either | kept |
| The ledger cannot be reached or is locked | the failure notice within 30 s, and Try again; nothing is counted when no call was made | kept |
| A shop fails or blocks | named; others continue; never bypassed | kept |
| Re-read fails | "couldn't re-check", not a current option | kept |
| Nothing matches | what was checked, and one question on what to change | never loosened by Scout |
| Spending refused | plain limit message | kept, read-only |
| Restart | interrupted, Try again | last completed |
| Disk write fails | refused before any paid call; if after, an error and no more turns | no false "saved" |

Stop takes effect between steps. A model call already sent finishes unseen and its cost is booked.

## 8. API and data for the page

| Call | Body | Answer |
|---|---|---|
| `POST /api/conversations` | `{text, client_id}` | 202 `{conversation, key, turn}` |
| `POST /api/conversations/{id}/messages` | `{client_id, expects, text}` or `{client_id, expects, action}` | 202 `{turn}` |
| `GET /api/conversations/{id}?after=n` | key header, optional | state and new events |
| `POST /api/conversations/{id}/stop` | `{turn}` | 200 |
| `GET /api/conversations` | – | Recent list (100) |

Writes send the key in `X-Conversation-Key`. `client_id` makes a resend after a lost reply free. Errors: 403 wrong key,
404 unknown, 409 another or newer turn (with the current state), 422 invalid, 429 limit or queue full.

```json
{"id": "…", "version": 4, "status": "idle|queued|running|interrupted|limit", "can_write": true,
 "messages": [
  {"turn": 1, "role": "buyer", "text": "…"},
  {"turn": 1, "role": "scout", "kind": "question|options|answer|notice", "text": "…", "offers": ["o1"],
   "quick_replies": [{"text": "Studying", "action": {"type": "answer", "question": "q1", "value": "studying"}}],
   "run_id": "…", "read_at": "…Z", "lang": "en|ar|arabizi", "retry": "true|list",
   "excluded": [{"offer": "o4", "why": "over_max|different|not_new|unmet|out_of_stock|other"}]}],
 "language": "en|ar|arabizi", "named_model": false,
 "chips": [{"key": "max_usd", "text": "Max $1,000", "removable": true}],
 "offers": {"o1": {"number": 1, "state": "current|earlier|unchecked|unavailable|rejected", "offer": {}, "read_at": "…Z"}},
 "progress": {"kind": "reading|rechecking|searching|writing", "queue": 0, "events": []},
 "limits": {"messages_left": 29, "searches_left": 7, "spend_left_usd": "1.41"}}
```

`retry` (the turn failed or ran out of time: the page offers Try again) and `excluded` (offers the search read and
excluded, on an answer with no option) are present only when they apply. `retry` is `true` when the turn changed
nothing (Try again sends the same words or the same click) and `"list"` when the list was saved before the search failed
(Try again sends the same words only when they changed nothing in the list, a question; otherwise it searches with the
list as it stands, so no change is applied twice). `language` and `named_model` are for the page's
own labels.

Actions: `like`, `reject`, `choose`, `undo_reject`, `remove_chip`, `show_options`, `answer`. Poll every 1 s. `/api/runs` and
replays stay until the switch is on and stable. **Rejected:** word-by-word streaming. Words would appear before code has
checked them, and the model adapter doesn't stream.

## 9. Files and the page

| Files | Owner |
|---|---|
| `app/scout/server.py`, `agent.py`, `verify.py`, `claims.py`, every conversation file | Ahmad |
| `app/scout/page.py`, catalogue and shop files, all testing | Hasan |
| Report, `GRADING.md`, deployment files | Mohammad |

Hasan first moves `PAGE` unchanged from `server.py` into `page.py`, then redesigns it and builds the chat view on
made-up data until the API is ready. The page audit's decisions so far fit: one "Recent searches" list, "New search" starts a
new conversation, Offers and Settings removed.

"Yours" needs no account: the browser keeps each conversation's key in local storage, and the server answers `can_write`
from it. Another browser, or cleared storage, can read but not continue. The shared Recent list keeps its label.

The mock-up needs: bubbles with cards inside the turn that showed them; stable card numbers; "I like this" / "Not this one";
one question with quick answers and "Just show me options"; removable chips; an always-open reply box; quick, search and
queue progress with Stop; earlier, re-check failed, gone and rejected cards; read-only, limit and interrupted states; phone
and right-to-left.

## 10. Tests (offline, synthetic shops)

- First search byte-identical; the ask/search choice on first messages.
- Both worked conversations below, list checked after every turn.
- Ceilings: lower, raise, remove, bare amount, amount in a question, LBP, Arabic digits. Scout's words never enter the list.
- Used: opt-in, yes, refusal, withdrawal, and every measured failure above.
- References: ordinals, stale, gone, ambiguous. Rejections: listing, model, brand, undo, absent on every path.
- Evidence: old observations refused; changed price, stock or variant; failed re-read; off-directory addresses.
- Language carry-over; delivery and compatibility questions.
- Restart in every status; corrupt file; resend; two tabs; wrong key; limits; quick turn during a search.
- Hostile buyer text and shop titles; browser end-to-end at phone and desktop widths.

## 11. Staged plan

Progress, boxes and dependencies are on [#579](https://github.com/han33-dotcom/TechScout/issues/579) and its sub-issues.
Hasan tests and Ahmad builds, so the tester did not write the prompts.

| Task | What | Owner | Issue | Depends on |
|---|---|---|---|---|
| 0.1 | This design, the contract and decision rows | Hasan | [#579](https://github.com/han33-dotcom/TechScout/issues/579) | approval |
| 0.2 | Used-refusal bug | Ahmad | [#581](https://github.com/han33-dotcom/TechScout/issues/581) | – |
| 1.1 | First search stays identical (test) | Ahmad | [#582](https://github.com/han33-dotcom/TechScout/issues/582) | 0.2 |
| 1.2 | The list and its rules | Ahmad | [#582](https://github.com/han33-dotcom/TechScout/issues/582) | 0.1 |
| 1.3 | Checker uses the list; language and scope carry over | Ahmad | [#582](https://github.com/han33-dotcom/TechScout/issues/582) | 0.2, 1.1, 1.2 |
| 1.4 | Test messages and pass rules | Hasan | [#583](https://github.com/han33-dotcom/TechScout/issues/583) | 0.1, Arabic and Arabizi checkers |
| 2.1–2.3 | Saved conversations, limits, API (off) | Ahmad | [#584](https://github.com/han33-dotcom/TechScout/issues/584) | 1.2 |
| 3.1 | Reader | Ahmad | [#585](https://github.com/han33-dotcom/TechScout/issues/585) | 1.2 |
| 3.2 | Ask, search, refine or answer | Ahmad | [#585](https://github.com/han33-dotcom/TechScout/issues/585) | 1.3, 3.1 |
| 3.3, 3.4a | Searches use the list; offline tests | Ahmad | [#585](https://github.com/han33-dotcom/TechScout/issues/585) | 3.2 |
| 3.4b | Connect to the server | Ahmad | [#587](https://github.com/han33-dotcom/TechScout/issues/587) | 2.3, 3.3 |
| 3.5 | Test A: visible half run by Ahmad while building, sealed half in 6.1 | Hasan | [#591](https://github.com/han33-dotcom/TechScout/issues/591) | 1.4, 3.1 |
| 4.1 | References, like, reject, undo | Ahmad | [#587](https://github.com/han33-dotcom/TechScout/issues/587) | 3.3 |
| 4.2 | Re-read offers | Ahmad | [#587](https://github.com/han33-dotcom/TechScout/issues/587) | 3.3 |
| 4.3 | Refine, compare, choose | Ahmad | [#587](https://github.com/han33-dotcom/TechScout/issues/587) | 4.1, 4.2 |
| 4.4 | End-to-end offline conversations | Ahmad | [#587](https://github.com/han33-dotcom/TechScout/issues/587) | 3.4b, 4.3 |
| 5.1a | Move the page into its own file | Hasan | [#588](https://github.com/han33-dotcom/TechScout/issues/588) | – |
| 5.1b | Page redesign | Hasan | [#589](https://github.com/han33-dotcom/TechScout/issues/589) | 5.1a, page audit |
| 5.2–5.4 | Chat screens, chat page, browser tests | Hasan | [#590](https://github.com/han33-dotcom/TechScout/issues/590) | 5.1b; connecting: 2.3, 4.3 |
| 6.1 | Gate: paid tests B and C | Hasan | [#591](https://github.com/han33-dotcom/TechScout/issues/591) | 1.4, 4.4, [#575](https://github.com/han33-dotcom/TechScout/issues/575), [#576](https://github.com/han33-dotcom/TechScout/issues/576), paid yes |
| 6.2 | Fixes; re-runs | Ahmad; Hasan | [#592](https://github.com/han33-dotcom/TechScout/issues/592); [#591](https://github.com/han33-dotcom/TechScout/issues/591) | 6.1 |
| 6.3–6.5 | Load check (measured by Mohammad), switch on, remove the old answer flow | Ahmad | [#593](https://github.com/han33-dotcom/TechScout/issues/593) | 5.4, 6.2, [#575](https://github.com/han33-dotcom/TechScout/issues/575) |
| 7.1 | Docs brought up to date | Ahmad | [#594](https://github.com/han33-dotcom/TechScout/issues/594) | 6.5, [#575](https://github.com/han33-dotcom/TechScout/issues/575), [#576](https://github.com/han33-dotcom/TechScout/issues/576) |

Then [#396](https://github.com/han33-dotcom/TechScout/issues/396) (Mohammad), [#394](https://github.com/han33-dotcom/TechScout/issues/394) and [#395](https://github.com/han33-dotcom/TechScout/issues/395) (Mohammad), [#398](https://github.com/han33-dotcom/TechScout/issues/398) (Mohammad) and [#397](https://github.com/han33-dotcom/TechScout/issues/397) (all), in that order. The switch stays off until 6.4.
`server.py` changes go through Ahmad, including any [#576](https://github.com/han33-dotcom/TechScout/issues/576) needs; [#576](https://github.com/han33-dotcom/TechScout/issues/576) and 2.3 don't run at the same time.

---

# Worked conversations

Shops, products and prices are **synthetic**. Times are estimates.

## English

| # | Buyer | Scout | List after the turn |
|---|---|---|---|
| 1 | I want a laptop under $1000 | **Asks (6 s):** What will you use it for? | laptop; max 1000; new only; pending: use |
| 2 | Mostly editing videos, some travel | **Searches (47 s):** o1 Creator 14 $990, o2 Studio 15 $970, o3 TravelBook 14 $940 | + video editing, travel; pending cleared |
| 3 | I like the first. Not the second, too bulky | **Refines (10 s):** re-reads and shows o1, o3 | + liked o1; rejected o2; prefers less bulky |
| 4 | Make it $960 instead | **Refines (10 s):** re-reads o1 and o3. o1 is over, removed; o3 stays | max **960** (replaces 1000); o1 still liked, not eligible |
| 5 | Others like it but lighter? | **Searches (47 s):** o3 $940, o4 AirPro 14 $950; weights stated only if both pages give them | + compare with o3; prefers lighter; o2 still out |
| 6 | What about the second one's battery? | Latest second is o4. **Answers (20 s):** "The shop doesn't state battery life." | unchanged |
| 7 | I'll take it | Re-reads o4 (9 s): still $950, shop link; buying happens there | chosen o4 |

In turn 5, "it" is o3, the only option still on screen; with two it would ask which.

## Arabizi

| # | Buyer | Scout | List after the turn |
|---|---|---|---|
| 1 | baddi laptop lal jem3a ta7t 700$ | Use and budget known. **Searches (47 s):** o1 UniBook 14 $680, o2 CampusPro 15 $650, o3 Slim 13 $690 | arabizi; laptop; use jem3a; max 700; new only |
| 2 | la2 l tene t2il, baddi shi akhaf | o2 rejected. **Refines (10 s):** re-reads o1, o3; weights not stated. Asks: "Baddak shi 7awali 13 inch?" | + rejected o2; prefers lighter; pending: about 13 inch |
| 3 | eh | Code reads "eh" as yes to that one question. **Searches (47 s):** o3 $690, o4 Mini 13 $680 | + prefers about 13 inch (yes to q1); max 700 |
| 4 | khalliha 600$ | o3, o4 are over. **Searches (50 s):** no new match. Fixed question: "Bte2bal bi mosta3mal?" | max **600** (replaces 700); **still new only**; pending: used |
| 5 | eh 3ade iza mosta3mal | **Searches (47 s):** o5 $580, marked used | used accepted (own words); max 600; o2 still out |
| 6 | la2, bala mosta3mal | **Removes o5 (6 s).** Asks whether to raise the maximum | **new only again**; max 600; pending: new maximum |
| 7 | fiyyi etla3 la 690$ | **Searches (47 s):** o4 $680, o3 $690; "the shop doesn't say it is new" where unstated | max **690** (the answer to the budget question just asked); new only; o2 still out |

Today "khalliha 600$" sets no maximum, "eh" is refused and "bala mosta3mal" turns used items **on**.

---

Sources: [scout agent](scout-agent.md), [buyer contract](buyer-product-contract.md),
[shared accounting](shared-accounting.md), [hosted demo](hosted-demo.md), [server reads](server-reads.md),
[rules baseline](grading/rules-baseline-analysis.md), `app/scout/`, the recorded #289 design A runs (`var/scout-eval/289`)
and #368 runs (`acceptance/scout/buyer-links-368`).
