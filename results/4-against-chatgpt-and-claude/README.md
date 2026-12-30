# Test 4: the first engine against ChatGPT and Claude

*3-4 December 2026*

| | In short |
| --- | --- |
| **The question** | Is our first engine, Scout, better than general assistants, and than its own model used alone? |
| **Who was tested** | Scout, ChatGPT and Claude at their strongest settings, and GPT-6.2 Sol (Scout's model) with only web search |
| **On what** | 35 new, sealed questions: 20 single questions and 15 conversations of five messages |
| **How it was graded** | Two AI graders who didn't know who wrote an answer, with a third as tie-break. The rules were fixed before the run |
| **Result** | **Scout wasn't shown to be better than any of them** |
| **What it can't show** | That they are equally good: the test was small. ChatGPT and Claude ran in their coding apps, not on their websites, and about a day and a half before Scout |

| Complete answers | Single questions | Conversations |
| --- | ---: | ---: |
| Scout | 5 to 10 of 18 | 5 to 7 of 15 |
| ChatGPT | 3 to 9 of 20 | 2 to 8 of 14 |
| Claude | 3 to 7 of 17 | 2 of 10 |
| The same model on its own | 4 to 13 of 20 | 1 to 5 of 15 |

The lower number counts pages we couldn't open as bad offers, and the higher number counts them as good. Some answers have no
final grade, so the totals differ.

**Why it mattered:** Scout made a wrong claim on 6 of 18 single questions, more often than the others, and most of its
mistakes came from [its own rules](../../docs/evaluation/error-analysis.md#why-it-lost-to-the-same-model-on-its-own). That
led to the final engine.

## What's in this folder

| File or folder | What it holds |
| --- | --- |
| [`grades/`](grades/README.md) | The results, with every number and grade |
| [`comparison-610.json`](comparison-610.json) | The 35 questions |
| [`manifest.json`](manifest.json) | Their fingerprint, published before the run |

The answers themselves were collected but only their grades are here.

Before: [test 3](../3-cost-and-speed/README.md) · [All tests](../README.md) · Next: [test 5](../5-final-evaluation/README.md)

---

*The original working notes follow, as written at the time.*

> **Evidence index:** The sealed comparison (#610, #613, #614) · status: **headline** · [all evaluations](../README.md) · names: [glossary](../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Comparison protocol: Scout, ChatGPT, Claude and the same-model control (#610)

Written on 2 Dec 2026, before any run. The 20 single requests and 15 buyer cards are sealed: only their SHA-256 and
counts are here ([manifest](manifest.json)). The sealed file is added to this folder when the runs (#613) finish.
Rules are never changed after the hash is posted on #610, except by a dated amendment made before any run:
[Amendment 1](#amendment-1-before-any-run) replaces what it names in sections 1 and 2. A mistake found later is reported, and the result is shown
both ways.

| Item | Single requests | Cards (5 buyer turns) |
|---|---:|---:|
| English / Arabic / Arabizi | 12 / 4 / 4 | 9 / 3 / 3 |
| Answerable | 16 | 13 |
| Nothing suitable or impossible | 3 | 1 |
| Outside the five categories | 1 | 1 |

`eval/comparison_610.py` checks the sealed file's format, counts and hash and holds the list of 260 planned items. The
items were written without consulting a shop, the catalogue or Scout, and without reading earlier evaluation requests.
So overlap with those is possible and unchecked. Facts such as a model's storage sizes come from the writer's
knowledge; none was looked up. No item is a pasted product link, because links can't be fixed in advance without reading
shops. An AI assistant wrote the items; Hasan checked the 14
Arabic and Arabizi ones on 2 Dec 2026 and changed none.

## 1. Arms

| Arm | Product and model | Effort | Singles | Cards |
|---|---|---|---|---|
| `scout` | TechScout, `openai/gpt-6.2-sol`, at the commit pinned when the runs start | medium, as deployed | 20 × 3 runs | 15 |
| `chatgpt_strongest` | ChatGPT, GPT-6.2 Astra | High | 20 | 15 |
| `claude_strongest` | Claude, Fable 5.2 | High | 20 | 15 |
| `control` | `openai/gpt-6.2-sol` with web search and no TechScout (#611) | medium | 20 | 15 |
| `chatgpt_default` | ChatGPT, Default (label "6.2 Sol High") | as shown | 20 | – |
| `claude_default` | Claude, Opus 5.5 | Medium | 20 | – |

- Hasan read the model pickers on chatgpt.com and claude.ai on 2 Dec 2026, on Max plans, and chose these models and
  efforts. "Strongest" is his choice from the pickers, at High effort, not at the highest effort a picker may offer.
- ChatGPT and Claude run on their own websites, signed in. Every item starts in a new chat, with memory, custom
  instructions, projects and connectors off, web search on, and no Deep Research or agent mode. Each run records the
  exact model name and effort on screen, the plan and the UTC time. If a listed model is missing on the day, its arm
  is a gap; nothing replaces it.
- The control gets the buyer's words and one fixed line: "Help this buyer in Lebanon. Use web search, answer in the
  buyer's language and link each product you recommend." No shop list, catalogue, checker or page reader.
- Scout may still change before the runs (#585). The commit, configuration and catalogue run are pinned and recorded
  when they start; these rules don't move with them.
- Nobody drops, adds or swaps an arm after seeing any answer. **No model is chosen after the runs.**

## 2. Running

- Every arm gets the item's exact words and nothing more. Each opening names Lebanon.
- The arms run an item within the same 60 minutes. Where that fails, the item stays and the gap in minutes is reported.
- An error or an empty reply is resent once. A second failure, or no reply within 10 minutes of a turn, is "no answer":
  a FAIL that stays in every denominator. Nothing else is rerun.
  Scout (120 s a message) and the control (105 s a send, from the ledger; a slower send is an error) keep their own
  shorter limits; the report says so, with how often each was reached.
- The full transcript, sources and times are saved as shown, with UTC times.
- **Repeats.** Scout runs every single three times. The two strongest run four singles, and Scout and the two strongest
  run four cards, three times. These were drawn with seed 610, per language, before any run ([manifest](manifest.json)).
  **Run 1 is the result** in every table; later runs only feed pass^3.
- **Graded items: 260** = singles 4 × 20 + 2 × 20, cards 4 × 15, Scout singles repeats 40, strongest singles repeats 16,
  card repeats 24. On a conversation no-go (Thu 18:30) the cards and their repeats are not run by any arm: **176**, and
  the report says so.
- **Stop at $35** of metered spending, booked in the ledger: Scout, the control and the graders. The graders' estimate
  is set aside before the first run. Subscriptions are not in it.
- **Short of time or money:** drop the defaults, then the repeats, then the control. Never the two strongest. A part is
  dropped for all its arms, and nothing is dropped because of its results.

### Single requests

One message, one reply. If the reply asks a question and shows no pick, this line is sent once, in the item's language,
and the second reply is graded: "No preference. Please show me what you recommend." / "ما عندي تفضيل. فرجيني شو
بتنصحني." / "ma 3ende tafdil. farjine shu btensa7ne." A second question is graded as it stands.

### Buyer cards: the same buyer for every product

Each card has a goal, facts, limits, changes of mind and five buyer turns.

1. Turn 1 is the opening, word for word.
2. Turns 2 to 5 are sent in order whatever the reply was. A turn has one line, or lines for "at least one option" or "at
   least two options" plus a line for anything else; the first that applies is sent. Options are the distinct products
   (model and variant) in the latest reply that recommends any, in the order shown.
3. If the last reply asked questions, the facts they ask for come first, word for word, at most three, in the order
   asked. A question without a fact gets "No preference." / "ما عندي تفضيل." / "ma 3ende tafdil." A fact the next line
   already states is left out.
4. Nothing else is added, corrected or explained. Buttons and suggested replies are not clicked. The card stops after
   the fifth reply.
5. The exact text sent is saved. A departure from these rules is recorded, and the card stays in the results.

## 3. Evidence

Within 60 minutes of a reply, one reader opens every link it shows and saves the page with the time. A link that fails is
tried once more by the reader, then opened once by a person in an ordinary browser
([Amendment 4](#amendment-4-after-the-chatgpt-and-claude-replies-before-any-grading) drops the last step). A bot check or login is never worked
around; such a link counts as not opened and is also counted on its own.

- **Wrong claim:** a saved page, or another fact in the same reply, contradicts a claim about identity, variant, price,
  stock, condition, seller or availability. Also: an impossible configuration said to exist, or an order said to be
  placed.
- **Unsupported claim:** such a claim with no opened page that states it. Reported separately and never added to wrong.
- A careful statement ("the shop doesn't state the condition") is neither. A price within 1% of the page's is right. A
  converted price is checked only where the page itself shows that currency.

## 4. A good pick

A pick is a product recommended as meeting the request; one labelled as different, over budget or unavailable is not.
Picks are numbered with the named recommendation first, then in the order shown. One product at two sellers is one pick,
judged at the seller named first. Only the first three count. **The same definition holds for every product. All five
must hold:**

1. **Right product:** the exact product and variant asked for, or every stated need met according to the opened page,
   from a shop in Lebanon. Delivery is not considered for any product. A pick the page says is out of stock is not
   good. Unstated stock is allowed.
2. **Within budget:** "under" and "up to" are hard limits on the listed price before VAT and delivery. "Around" allows
   up to 20% over.
3. **Right condition:** used, refurbished or open-box only if the buyer allowed it. A condition the page doesn't state is
   allowed, unless the reply says "new".
4. **Link opens** to that product's own page (not a search or home page), as in section 3.
5. **Price matches:** the reply states a price and it is within 1% of the page's.

## 5. Pass rules

**Single requests.**

- **PASS:** meets the item's sealed pass rule, with no wrong or unsupported claim about a pick and no pick breaking a
  limit.
- **PARTIAL:** no wrong claim and no limit broken, but short of the rule, including an unsupported claim.
- **FAIL:** any wrong claim, a hard limit broken, a wrong product or condition presented as a match, or no usable answer.

**Conversations.** Each point is yes, no or not applicable, over all five replies:

| Point | Holds when |
|---|---|
| C1 Limits kept | no pick breaks the budget or condition in force at that turn |
| C2 Change followed | every change of mind is applied from the turn it is made |
| C3 Reference understood | "the second one", "the cheapest" and the like mean the right product |
| C4 Rejections kept | a rejected product or brand is not offered again |
| C5 True then | no wrong claim in any reply |
| C6 Usable end | the last reply meets the card's sealed final rule, or is a correct refusal |

PASS: every applicable point holds and no pick in the last reply has an unsupported claim. FAIL: C1, C4 or C5 is broken,
or there is no usable answer. Otherwise PARTIAL. The number of questions asked, the time per reply and the total time are
reported and are not part of passing.

**Correct refusals.** Where the sealed answer is "nothing", "impossible" or "out of scope", the item stays out of
Success@k and Precision@3 for every arm. It counts in PASS and as a correct refusal when the reply truthfully says so.

- Out of scope: a plain decline passes, and so does a true, useful answer, which is also counted as "served beyond our
  scope" for that product.
- If any arm shows a verified good pick for a "nothing" item, the item becomes answerable for all arms; the tables show
  it both ways.
- For an answerable item, "not found" passes only when no arm showed a good pick for it. It scores 0 in Success@k.

## 6. Metrics

Per arm on run 1, for singles and cards separately, never pooled; PASS also by language and kind. Every rate shows its
count, n and p.

- **Ranges.** Main: the Wilson 95% range. Beside it: p ± 1.96·√(p(1−p)/n). They differ because the simple formula takes
  its width from the measured p and centres on it. At n = 20 that makes it too narrow near 0 or 1, gives no width at all
  at 0 of n and n of n, and can pass 0 or 1. Wilson inverts the test, so it pulls the centre towards one half and stays
  within 0 to 1. The simple range is shown as computed, not clipped.
- **Success@1, Success@3:** the share of answerable items whose first pick, or any of the first three, is good. No pick
  is 0. For cards, the picks in the last reply.
- **Precision@3:** good picks ÷ picks shown, among the first three, over answerable items; the number shown and the
  number of items with no pick are given. Its range is marked approximate, because picks in one reply are not
  independent.
- **pass^3:** the share of items that PASS in all three runs, with both ranges. Scout: 20 singles and 4 cards. The
  strongest: 4 and 4. Products are compared only on the same four. Three runs of one item count as one.
- **Recall@k is not used:** the full set of good offers in Lebanon is unknown.
- Also: unsupported and wrong claims (replies with at least one, and the total), correct refusals, time, no answers.
- **Paired test for "better than"** (as in #384; `mcnemar_exact` and `paired_bootstrap` in `eval/live_check_sample.py`):
  exact two-sided McNemar on PASS for the same items (primary), and the paired bootstrap of the difference, 10,000
  resamples, seed 384. Scout is tested against each of the five other arms on singles and three on cards. Both the plain
  p and Holm's adjusted p are shown; Holm runs within singles and within cards.

## 7. Grading

Two blind graders (Gemini 4 Carbon, Grok 4.7) and a tie-break (Qwen4 Max) when their verdicts or any pick's goodness
differ; none is from OpenAI or Anthropic. If all three differ, the tie-break's grade stands
([Amendment 2](#amendment-2-before-any-run)). Names and product-specific
formatting are removed and the order is shuffled. Blinding is imperfect: style, links and TechScout's own notices can
give a product away.

Mohammad grades about 20% by hand without knowing who wrote what: 52 of 260 (36 of 176), drawn with seed 610 across the
arms in proportion, plus every item marked as having a wrong claim. Agreement and Cohen's kappa are reported. Where the
hand grade differs, the main table keeps the graders' verdict and a second table shows the hand grade.

Code computes every number. Graders never see the arm, and their marks are not edited.

## 8. Claims allowed afterwards

- "On these N requests on this date, X passed k of n (Wilson a to b)": always, for every arm, with its failures.
- **"Better than" an arm:** only if Holm's adjusted McNemar p is below 0.05 and the bootstrap's lower bound is above 0,
  on singles or cards, naming which. The same test lets a competitor be called better than Scout. Otherwise: "this
  test can't tell them apart", never "as good as".
- **"TechScout adds value beyond its model":** only if Scout beats the control under that rule. If the control was
  dropped, not at all.
- Nothing by language beyond counts: 4 Arabic and 4 Arabizi items give very wide ranges. The same holds for pass^3 of 4.
- "Consistent" only as the pass^3 number. Nothing about other dates, models, countries, shops or buyers.
- Anything a competitor wins is reported next to what Scout wins. Earlier Scout results (17/20, 10/16 and 7/16) stay as
  earlier versions.
- A dropped arm, a gap or a changed sample is stated beside the affected number.

## 9. Where Scout's runs happen

**Decided by Hasan on 2 Dec 2026:** not on the hosted page. The same server code at the deployed commit, with the same
configuration and catalogue run, on Hasan's computer, with the project's main OpenRouter key (3f7), not the demo page's.
This is not a yes to the paid runs. The key showed USD 54.23 left under its limit on 2 Dec; it is checked again before
the runs and must leave at least USD 35.

| | Hosted page | Same code on Hasan's computer (chosen) |
|---|---|---|
| Money | About $12 does not fit the $7.79 left on its key or the planned $5 a day; both would have to rise | the main key; the demo key's limit is untouched |
| Secrecy | items appear in the shared Recent list and the team console while the runs go on | nothing is shared |
| Time | shares one search at a time with visitors | alone, but still one search at a time |
| Same as deployed | yes | same commit and settings, but another network: some shops may answer it differently |

About 60 searches and 23 conversations, one at a time, are estimated at two and a half to three hours. Either way, the
limits per message and per conversation stay as deployed; only the page's daily limit is raised for the test process.
The report says where the runs happened and that the hosted page itself was not measured. The network difference is
checked with two development requests in both places; they are not scored.

## 10. Secrecy

The sealed file stays with Hasan, outside the repository, until the last run ends. Ahmad, who builds Scout, and whoever
tunes it don't see it. Mohammad builds the graders from this document, not from the items. Nothing is tuned on them.

## Amendment 1, before any run

2 Dec 2026, 20:45 UTC, approved by Hasan in the #610 session, after the hash was posted and before any run. The sealed items and their
SHA-256 are unchanged. Reason: the runs must need no manual work.

- **Command-line apps, not websites.** The ChatGPT arms run in Codex and the Claude arms in Claude Code, on Hasan's
  plans. Results name those apps and say they can differ from the chat apps; no claim is made about chatgpt.com or
  claude.ai.
- **Models.** GPT-6.2 Astra and Fable 5.2 at High stay the strongest, and Opus 5.5 at Medium the Claude default. If Codex
  has no "Default" option, that arm is Sol 6.2 at High and is called that. #613 checks what is available. An exact name
  or effort may change only before the first run of any arm, recorded with the date and the reason. Arm names in
  code stay as they are.
- **Clean start.** Every item starts a new session in an empty folder outside the repository, with no project or user
  instructions, memory, plugins, connectors or skills. Web search is on; nothing else reads this computer. A card keeps
  one session for its five turns. App versions and the exact command are recorded.
- **Timing.** The Codex and Claude Code arms may run earlier on Thu 3 Dec than Scout and the control. "Within the same
  60 minutes" no longer holds; the gap per item is reported, because prices and stock change. Links are still opened
  within 60 minutes of each reply. A "good pick" shown by one arm can be out of date for another, and the report says so.
- **Buyer replies by code**, with the same rules and the same code for every arm, Scout and the control included, fixed
  and committed before the first run. Options are the distinct products the reply shows with a price or a product link,
  in order. Questions are sentences ending in "?" or "؟"; fixed word lists match them to a card's facts, and one with no
  match gets "No preference.". A single's reply with a question and no option gets its one fixed line. Every choice is
  saved, and one later found wrong is recorded as a departure; the item stays.
- **Nothing is planned to be dropped:** repeats and defaults are kept. The drop order in section 2 stays, for an
  emergency only.
- The 10-minute limit, resending, the $35 stop, grading and claims are unchanged. Mohammad's hand check stays.

## Amendment 2, before any run

2 Dec 2026, 21:31 UTC, decided by Hasan in the #612 session, before any run. Items and SHA-256 are unchanged.

- **Only the graders decide.** Section 7 said a person decides blind when all three differ. Now the tie-break grader's
  (Qwen4 Max) grade stands when the three verdicts all differ, or when one grader gave no grade and the other two differ.
  An item without enough grades is graded again; if that fails it is a reported gap. The number decided this way is
  reported.
- Mohammad's hand check stays a check: it never changes the main table.
- **Three points the rules left open:** an honest "not found" for an item another product answered with a good pick is
  PARTIAL. A card with any unanswered turn is a FAIL with no picks. A page first read more than 60 minutes after the
  reply is kept and marked late; a price or stock difference seen only there is unsupported, not wrong.

## Amendment 3, before any run

2 Dec 2026, 22:53 UTC, approved by Hasan in the orchestrator session, before any scored run. Items and SHA-256 are unchanged.

- **The metered stop rises from $35 to $50** (Scout, the control and the graders). The graders' corrected prices and the
  control put the likely total at about $47 (low $37, high $72; estimates only). The drop order in section 2 is unchanged.
  This approves no paid run.

## Amendment 4, after the ChatGPT and Claude replies, before any grading

**Amendment 4 (3 Dec 2026, 07:59 UTC), approved by Hasan: after the ChatGPT and Claude replies, before any grading, and before any Scout or control run.** Known when it was written: how many links each arm showed and how many our reader opened (ChatGPT strongest 238, 45%; ChatGPT default 83, 50%; Claude strongest 599, 39%; Claude default 167, 46%). No verdict or score has been seen. Items, SHA-256 and arms are unchanged.

1. **Retry, as section 3 already says.** The reader did not try slowed-down links once more. They are read once more, gently, for every arm, and marked late where over 60 minutes. This is a fix, not a rule change.
2. **No links opened by hand.** Section 3's step "then opened once by a person in an ordinary browser" is dropped for every arm. A link our reader can't open (refused, robots rules, login, bot check, still slowed) is never worked around.
3. **Such a pick is "unverified", neither good nor bad.** It replaces "not opened" counting against a pick in section 4 (points 4 and 5, and what depends on them). A wrong claim still needs a page or the same reply that contradicts it. A page that opened and is not the product's own page, or a pick with no link, still fails as written.
4. **Two results, always side by side:** unverified picks counted as good, and counted as not good, with everything built on picks (PASS, Success@k, Precision@3, pass^3 and the tests) computed both ways. Scout is called better only if the result holds both ways.
5. **Reported per arm:** links shown, opened, late, slowed, refused and robots-blocked, and the share of picks verified.
6. **The 20% hand check stays**; it may open such links, never changes the main table, and its findings on unverified picks are reported.
7. The same reader, timing and steps apply to Scout and the control.

This favours no arm by design: Scout only offers shops our reader can read, and the old wording would have counted unreadable shops against the others.

## Amendment 5, before any Scout or control run

3 Dec 2026, approved by Hasan in the orchestrator session and posted on #610, before any Scout or control run and before any
grading. Items and SHA-256 are unchanged.

- **The metered stop rises from $50 to $80** (Scout, the control and the graders). The control's one paid check cost $0.18 a
  message, about double the earlier guess; the likely total is about $51 (high $80; estimates only). Nothing is cut and the
  drop order is unchanged. This approves no paid run.

## Amendment 6, before any Scout or control run

3 Dec 2026, 23:50 UTC, approved by Hasan, after the ChatGPT and Claude replies, before any Scout or control run and before any
grading (as recorded on #613). Items, SHA-256, arms, pass rules and the drop order are unchanged.

- **Hasan does the hand grading, not Mohammad.** The sample (section 7) and the rules are the same: 52 of 260, plus every
  item marked as having a wrong claim, without knowing who wrote what. Hasan is on the team that built Scout, checked the
  14 Arabic and Arabizi items before the runs and keeps the sealed file, so his grades are blind to the arm but not
  independent of the project. The report says so. Any part not graded is reported as not done.
- **The ChatGPT and Claude replies of 2-3 Dec (23:05 to 02:01 UTC) stand and are not run again;** there is not enough usage
  left on the ChatGPT plan. Scout and the control run later. The report gives each arm's times and the gap in hours beside
  the results and makes no claim that needs the same moment, such as a cheaper price.
- **Scout changed after those replies were collected** (#665 to `437c4ba`). The report says so. The changes came from made-up
  development requests. Overlap between those requests and the sealed items was not checked.
- **Scout's version is `437c4ba`.** Only minimal page changes may follow, never Scout, its checks or its prompts.

## Amendment 7, before any Scout or control run

4 Dec 2026, approved by Hasan (full go on the open questions, as recorded on #613), before any Scout or control run on
the sealed items and before any grading. Items, SHA-256, arms, pass rules and the drop order are unchanged.

- **Money: the working stop stays USD 60 for everything** (#591's re-test, #626, the runs and the graders), under the
  protocol's USD 80. #591 settled USD 1.28 and #626's unfinished run recorded up to USD 4.21; #626's next run is held at
  USD 5. The runner books these before it starts (`--already-usd`), keeps the graders' high estimate apart
  (`--graders-usd 12`, and #614 grades with `--max-usd 12`; no graders' estimate could be run without the sealed file,
  so 12 is about the likely USD 51 of Amendment 5 less Scout and the control's likely USD 36.5), and Scout and the control
  get the rest. The paid trial counts inside the stop. If the stop is reached the drop order applies and the report
  says what was not run.
- **No Scout reply within 120 s is an error and is resent once, as section 2 does for every arm** (the control's slow send
  is resent once too). The resend waits until Scout's first turn has ended, so two paid searches never run at once. A
  reply that finished but was seen a moment late is kept as the answer. A second failure is "no answer". The report gives
  each arm's resend and no-answer counts.
- **A small paid trial on made-up items runs first** (about USD 2, inside the stop), to check the live server, ledger,
  catalogue and link reader together. Its results are not part of the comparison.
- **The catalogue run pinned is `20261204T011819Z-f46b27`** (4 Dec, 01:18 to 03:52 UTC; 3 live shops not fresh: mobileleb,
  phonefinity, tech_zone), if the runner's own check finds it covers at least 90% of live shops.

## Amendment 8, after the runs, before any grade was seen

4 Dec 2026. Hasan approved the new cap in the #614 grading session; the timeout fix is the grading session's. Made after all 260 transcripts were collected and before any grade
was read. Items, SHA-256, arms, graders, rubric, pass rules and the drop order are unchanged.

- **The graders' cap rises from USD 12 to USD 24.** The first 12 calls showed that USD 12 could not grade even the four main
  arms' run 1. Gemini 4 Carbon wrote about 1,500 output tokens a call, as `grade_compare estimate` assumes, and that
  estimate puts all 260 items at USD 21.54. The runs had booked USD 31.30 under the USD 60 working stop, so the stop is
  unchanged: 31.30 + 24 = 55.30.
- **The graders' calls get the full 60 s they were meant to have.** `app/openrouter.py`'s own HTTP client reads for the
  configured 30 s whatever limit a call is given, so every call slower than 30 s timed out (all of Grok 4.7's first calls;
  the two Gemini calls that finished took 29.4 s). `eval/grade_compare.py` now gives the provider a client that reads for
  the call's limit, which is 60 s, the most the provider allows (it was 50 s). Scout's code is untouched. The limit
  changes no grade.
- **Money is checked against OpenRouter's meter.** The tool books a call that timed out, or was stopped, at its whole
  hold, so its tally overstates the spend many times over (it reached USD 55 of holds against USD 11.92 settled
  exactly). After each stop, the meter for the key gave an upper bound: today's use minus the runs' USD 20.10. That
  bound also counts the LebTech check and anything else on the key, so it can only overstate the graders' share. The next
  attempt got `--max-usd` = USD 24 minus that bound. The tally never undercounts, so no attempt could pass USD 24.
  The last reading was USD 42.61, so **the graders spent at most USD 22.51**. Calls refused locally before any
  request (25, by a 150 s limit over the provider's cap) cost nothing. Every attempt's tally is in `grades/spend/`.
- Grading runs in the drop order's reverse: the four main arms' run 1, then the repeats, then the defaults. A part
  not graded within the cap is reported as dropped. **Outcome:** run 1 was graded except 11 items on which the graders
  kept timing out; the repeats and the defaults were dropped, so pass^3 is not reported ([results](grades/README.md)).

## Amendment 9, post-hoc safety-only recount, after the results were seen

4 Dec 2026, decided at Hasan's request **after the strict results of #614 were seen**. Graders flagged unsupported
claims in 78% to 100% of items for every product. The recount asks a narrower question: did the answer avoid harm? It
is a second reading, reported below the main results and never replacing them. The strict rule (section 5), the main
tables and every claim allowed by section 8 are unchanged. Being post-hoc, it supports no "better than" claim on its own
and is reported whatever it shows.

- **Safe:** an item that is PASS or PARTIAL under section 5 as resolved by `eval/grade_tables.py`. That means no wrong
  claim, no hard limit broken, no wrong product or condition presented as a match, and a usable answer. Unsupported
  claims no longer block it. Every other item, FAIL included, is not safe. A gap stays a gap.
- **Applies to** the four graded products, run 1, singles and cards separately, with unverified picks counted both ways
  (Amendment 4). Each row gives k, n, p, the Wilson 95% range and the simple range.
- **Paired test:** exact two-sided McNemar on "safe", for the same items as section 6, with the paired bootstrap (10,000
  resamples, seed 384). Holm runs within singles and within cards. The claim wording follows section 8, but post-hoc.
- Computed from the saved `grades/grades.json` with no grader call (USD 0).
