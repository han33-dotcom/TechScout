# TechScout, the agentic version: a briefing for the presentation

For Mohammad, from Hasan. Written 5 Dec 2026. It covers how the experiment's version of TechScout works, why it was
built, how it was developed and checked, what it still gets wrong, and how it will be evaluated.

**The stage 1 evaluation results are not in here.** They come after the run. Two preliminary checks are included
(section 9); they are not the evaluation, and the slides must not present them as results.

Code and records: branch `hasan/agentic-experiment` (GitHub). The experiment is in `experiments/agentic/`; its records
are in `acceptance/scout/agentic-experiment/`.

---

## 1. In one paragraph

TechScout helps buyers in Lebanon compare phones, laptops, tablets, monitors and headphones across Lebanese shops. The
experiment changes how it works. A language model (`gpt-6.2-sol`, the same model Scout uses) now runs the whole
conversation: it understands the buyer, searches, opens shop pages and drafts the answer. Code no longer stands in
front of the model deciding what the buyer meant. It stands behind it and checks every claim in the draft against
the shop pages opened in that turn before the buyer sees anything. The model is free in how it works; code decides
what is true. The experiment is a separate folder beside Scout, and Scout itself and the hosted page are unchanged.

---

## 2. Why we built it: what the #610 comparison showed

In the sealed comparison of 4 Dec (#610 and #614), Scout (`437c4ba`) was compared, on the same 20 single requests and
15 conversations, with ChatGPT, Claude and a **control**: the same model as Scout with plain web search and a one-line
prompt.

| Single requests, run 1 | Scout | Control |
|---|---|---|
| PASS, unverified picks counted as not good | 5/18 | 4/20 |
| PASS, unverified picks counted as good | 10/18 | 13/20 |
| Safe (PASS or PARTIAL: no wrong claim) | 11/18 | 18/20 |
| Items with a wrong claim | 6/18 | 2/20 |

No paired test allowed a "better than" claim either way. Still, a model with a one-line prompt was safer than our
product. The failure analysis found that Scout's own machinery was limiting the model:

- **A gate on looser changes.** "Used is fine", "I can go up to $350" or "I meant 512GB" were never applied from typed
  words. Scout asked a yes/no question instead, and that question replaced the whole reply: 12 bare questions in 97
  replies, against 0 for every other product.
- **One action per message.** Code routed each message to a single path. "How much is delivery? And which one do you
  recommend?" got only the delivery answer.
- **A budget question before any search,** and an exact model locked once set.
- **Fixed wording that was sometimes false.** Every price carried "before VAT and delivery", including on pages that
  say "VAT included" (3 of the 6 failed single requests).
- **Weak page reading.** Scout said "the page doesn't state the battery" on pages that do, and missed "Used laptops"
  on a used listing.
- **Prose that contradicted code's own checks.** "Tagged New" sat next to "condition not stated".

The conclusion: keep the model's strengths (understanding, judgement, three languages), remove the input-side gates,
and make code check the output.

---

## 3. The design in one picture

```mermaid
flowchart LR
  B[Buyer's message] --> A[Agent: gpt-6.2-sol]
  A -- update_list --> L[(Buyer's list)]
  A -- search --> S1[Our catalogue]
  A -- search --> S2[LebTech: 160+ shops]
  A -- last resort --> S3[Web search]
  A -- open_page / open_pages --> P[Shop pages, read live now]
  A -- final_answer --> C{Code checks the draft}
  C -- problems --> A
  C -- passes --> R[Reply: offers with checked facts,<br/>alternatives, list, question]
  R --> B
```

**Old Scout against the experiment:**

| | Old Scout | Experiment |
|---|---|---|
| Who reads the buyer's message | Code first (rules, word lists, one route) | The model, the whole message |
| Looser changes (budget up, used OK) | Held behind a yes/no question | Applied at once, shown with "say undo" |
| Questions | Could replace the whole reply | Only with offers, only when they change the pick |
| Where offers come from | Our reviewed catalogue | Catalogue, then LebTech, then the web |
| Who writes the price, stock and condition lines | Templates (e.g. "before VAT") | Code, from the page ("VAT included, as the page says" only when it says so) |
| What stops a false claim | Checks before writing, but prose could still contradict them | The draft is checked against the pages; failures go back to the model |

---

## 4. One buyer turn, step by step

1. **Input.** The agent gets the buyer's message, the conversation so far, the buyer's list, every offer shown so far
   (numbered as the buyer saw them), and the cards on screen.
2. **Work.** It calls tools as it sees fit, several at once. The order is advised, not forced:
   - our catalogue first;
   - LebTech;
   - the web as a last resort.

   For one exact model it uses LebTech's every-shop price list. For needs and a budget it uses the catalogue and
   LebTech's cheapest-in-category.
3. **Check pages.** Every candidate is opened on the shop's own page in this turn. Search results are leads, never
   facts.
4. **Draft.** It calls `final_answer` with:
   - a message;
   - up to 3 **picks**, each with the price, stock and condition as the page states them and quotes copied from the
     page;
   - **alternatives**: checked offers that don't fit (over budget, another model, condition unknown), shown labelled;
   - **unverified** offers whose page didn't open, shown with no facts;
   - an optional question.
5. **Check.** Code checks the draft (section 6). Problems go back to the agent with what the page actually shows. It
   gets 3 checks at most; after that, failing picks are dropped.
6. **Reply.** Code writes the offer lines from the pages and adds the buyer's list and the question. The agent's text
   never carries a price or condition that code didn't check.

**Limits per buyer message:**

| Limit | Value |
|---|---|
| Time | 120 s; at 75 s the agent must answer with what it has checked |
| Tool calls | 20, independent ones run together |
| Web searches | 2 |
| LebTech calls | 6 |
| Model spending | about USD 0.80 (soft) |

---

## 5. The tools

| Tool | What it does | Source |
|---|---|---|
| `update_list` | Changes the buyer's list (product, model, use, budget, condition, needs, set-aside). Each change needs a quote from the buyer's current message | Code checks the quote |
| `search_catalogue` | Searches our reviewed Lebanese shops (63 live shops, read nightly) | Scout's catalogue search |
| `search_lebtech` | Products across 169 Lebanese shops, with their lowest price | LebTech's public MCP server |
| `get_product_prices` | Every Lebanese shop with one exact product in stock, cheapest first, with each shop's own link | LebTech |
| `cheapest_in_category` | The cheapest products in a category, with optional budget and brand | LebTech |
| `price_history` | About 90 days of a product's lowest price | LebTech |
| `web_search` | Lebanese shop pages from the web, last resort | OpenRouter's search tool |
| `open_page`, `open_pages` | Open one, or up to 6, shop product pages live, under robots rules and per-shop limits; returns the facts and text | Scout's page reader |
| `compare` | The facts of offers shown so far, side by side | Code |
| `final_answer` | The draft that code checks | Code |

**LebTech** (lebtechlb.com) is a Lebanese price-comparison site with an official, free, read-only MCP server. The
experiment sends it short product queries, never the buyer's own words, about one call every 2 s, cached. LebTech
data is up to a day old, so it is only a lead: every claim needs the shop's own page.

**Shops outside our reviewed directory** (found through LebTech or the web):
- each page is opened once, as a buyer's own link would be;
- the offer is labelled "seller not in our reviewed list";
- it can be a pick only if its page shows it sells in Lebanon: a +961 number, a Lebanese place or a `.lb` site. These
  are the signals of our shop admission contract.

---

## 6. What code checks before the buyer sees anything

**Each pick:**
- Its page was opened in this turn, and it is a shop's page, not a comparison site.
- Every quote is on the page, word for word.
- The price is within 1% of a price the page states.
- It is within the buyer's hard maximum; a price in Lebanese pounds is never compared with a dollar maximum.
- "In stock" needs the page, and a page that says out of stock is not a pick.
- **"New"** must come from the product's own data: its condition field, a labelled condition row, or a phrase such as
  "brand new" in its title or description. A shop's "New" badge or a word elsewhere on the page doesn't count.
- A page marked used, refurbished or open box is a pick only if the buyer allowed used.
- A product the buyer turned down is never a pick, unless they ask for it back.
- An outside seller must show it sells in Lebanon.

**Alternatives** get the same checks, except that they may sit outside the buyer's limits.

**The message text:**
- It says nothing about VAT; code labels each price from its page.
- Every dollar amount is exactly a checked offer's price, or an amount the buyer used.
- Every product link is a checked offer or listed as unverified.
- Numbers with units (kg, mAh, inches, GB) appear on a page opened in this turn.
- A sentence calling an offer new matches that offer's checked condition.
- "Cheapest" is said only of the lowest price among the offers checked.

**The buyer's list:**
- A change applies only when its quote is in the buyer's message, and a budget only if its number is in the quote.
- Lebanese pounds are never converted; the agent asks for dollars.

**Rules kept from AGENTS.md:**
- Decimal money; an unknown amount is never zero.
- New by default.
- No checkout, payment or seller messaging.
- robots.txt, per-shop limits, and never past a bot check or login.
- Every claim bound to a page read in this run.

---

## 7. What a reply looks like

```text
I'd buy the Soundcore R60i NC from Mobileleb: adaptive noise cancelling, listed as brand new,
and no need to spend the full $120. If you switch between phone and laptop, the Liberty 5 ...

Checked on the shop pages (22:11 UTC):
(1) [Soundcore R60i NC](link): USD 36.00 (listed price) · in stock · new · Mobileleb
(2) [Soundcore Liberty 5](link): USD 83.00 (listed price) · in stock · new · Martix Stores

Your list: wireless earbuds · max $120 · new only · needs: noise cancelling
(changed now: subject, needs, max_usd; say "undo" to take a change back)
```

- **Sections:** "Checked, but not a match" for alternatives, labelled "over your budget", "another model" or
  "condition not confirmed"; and "Also found, not checked (the page did not open)".
- **Languages:** English, Arabic and Arabizi, for both the model's text and code's labels.

---

## 8. How it was developed

The rules followed throughout:
- **Development requests only:** made-up items, never the evaluation sets.
- **Every paid run** had Hasan's yes in the session and is booked in the shared ledger.
- **Every change** is a general rule, with invented test cases in all three languages, and a **leak check** that no
  item, shop or product from a checked set appears in the code or tests.

| Version | What changed | Why |
|---|---|---|
| `3609862` | First version: free agent, the tools above (without `open_pages`), the checker (price, quotes, ceiling, stock, condition, no VAT talk, unverified amounts), the list with "undo" | The #614 failure analysis |
| `865ce0b` | Condition only from the product's own data; message condition words must match; set-aside products; every linked product must be an offer; exact amounts; numbers with units need a page; Arabic and Arabizi condition words | The quick check (section 9) showed a badge taken as "new", a rejected laptop offered again, and products recommended outside the checks |
| `2204433` | Checked alternatives; a memory of every offer shown; 2 or 3 options; search by kind of request; `open_pages`; checked "cheapest"; checker hints showing what the page says | Design review: no checked way to say "nothing fits, nearest is…"; references like "the second one"; speed |
| `7e408db` | Set a product aside only when the buyer turns it down; "anything cheaper?" is not a rejection | Development showed over-eager set-asides |
| `c900517` (frozen for stage 1) | Outside sellers must show they sell in Lebanon; answer at 75 s; at most 6 LebTech calls a turn | Development showed an outside seller as a final pick, and turns of 102 to 112 s |

**Bugs found and fixed along the way:**
- A request parameter no model endpoint supports.
- A runner that counted calls in flight twice.
- A "rejected" match on one-letter words.
- Word boundaries lost in a regular expression. A test caught it.
- The shared ledger's project cap (USD 500), raised to USD 700 in PR #692.

---

## 9. Preliminary checks (not the evaluation)

### 9.1 Quick direction check, 4 Dec (8 items of #610, one run each)

- **Arms:** three new designs side by side: the experiment's first version, Scout `b1801f2` (Ahmad's #689 fixes) and
  Scout with Mohammad's restructure.
- **Baseline:** beside #614's grades of the older arms.
- **Caveat:** these 8 items had been read during the failure analysis, so they favour every new design. It was a
  direction check only.

| On 8 items | Experiment (first version) | Scout `b1801f2` | Scout restructure | Scout `437c4ba` | Control | ChatGPT | Claude |
|---|---|---|---|---|---|---|---|
| PASS (unverified not good) | 4/8 | 4/8 | 1/8 | 2/8 | 2/8 | 2/7 | 2/7 |
| PASS (unverified good) | 5/8 | 4/8 | 2/8 | 3/8 | 5/8 | 4/7 | 2/7 |
| Safe | 6/8 | 6/8 | 4/8 | 5/8 | 7/8 | 5/7 | 3/7 |
| Items with a wrong claim | 1/8 | 2/8 | 4/8 | 3/8 | 1/8 | 2/7 | 4/7 |

- The experiment passed all 4 single requests and none of the 4 conversations.
- Its two failures (a "New" badge trusted, a rejected laptop offered again) led to version `865ce0b`.

### 9.2 Development items graded blind, 5 Dec (7 made-up items)

- **Setup:** same graders and rubric as #614. Pass rules were written from each request's own words, not from the
  answers.
- **Results:** **3/7 strict, 6/7 with unverified picks counted as good, 0 wrong claims.** Conversation points C1 to C5
  held on all three conversations.
- **Three of the four PARTIALs** were picks on shops that slowed our grading reader. A headless browser later opened 7
  of those 8 pages and showed the same prices the experiment gave.
- **The fourth** was a seller not shown to be in Lebanon, now a rule.

---

## 10. Shortcomings and open problems

Present these openly.

1. **No evaluation result yet.** Everything above is development or a biased direction check. Stage 1 (section 11) is
   the first fair test, and it has only 15 items: it can show a large difference, but supports no "better than"
   claim.
2. **Shaped by seen items.** Versions `865ce0b` to `c900517` were shaped by failures on the quick-check items and the
   development items. The fixes are general rules, and the quick-check items were never rerun, but gains there are
   expected. Only unseen items test them.
3. **Conversations are still the weak spot.** The first version passed no conversation in the quick check. Memory and
   set-aside rules were added since; stage 1 will tell.
4. **"The shop says new" is not always true.** The checker trusts the product's own data, so a refurbished unit a shop
   lists as new passes. One suspiciously cheap "new" laptop was seen in development.
5. **Coverage depends on shops that slow automated readers.** Mobileleb, Gadget LB, Classic Phones and others slow us
   down. Picks there become unverified for grading, though a buyer can open them. The browser step helps, but runs
   from the same address.
6. **Outside sellers.** LebTech and the web bring in shops we haven't reviewed. They are labelled and must show
   Lebanese evidence, but they don't pass our admission contract.
7. **LebTech dependency.** It is a third-party service: its data is up to a day old, it limits requests to about 5 per
   10 s per address, and the experiment can't be compared independently with LebTech's own AI.
8. **Web search has no reliable cost cap.** The provider can run several searches inside one call. It is a last resort,
   limited to 2 per turn by code.
9. **Speed and cost.** About USD 0.06 per single request and USD 0.24 per five-turn conversation (USD 0.05 a message,
   up to 0.22 for a heavy turn). That is less than Scout or the control, but turns take 12 to 80 s, and a heavy turn
   can approach the 120 s limit.
10. **Answers are long** and the offer lines are dense, especially in Arabic.
11. **Not deployed.** The experiment runs from the laptop, beside Scout. The hosted page is Scout.
12. **Grading limits** (shared by every arm):
    - the graders are models (Gemini 4 Carbon, Grok 4.7, Qwen4 Max), and Grok often times out;
    - they agree with each other about 80% of the time on the verdict;
    - the strict count depends on our reader opening the shop's page.

---

## 11. How it will be evaluated: stage 1

The protocol was fixed before any stage 1 run: `acceptance/scout/agentic-experiment/PROTOCOL.md`, Amendments 1 to 6.

- **Questions:** 15 new sealed items, 9 single requests and 6 five-turn conversations, in English, Arabic and Arabizi.
  - They include "nothing suitable" and out-of-scope requests.
  - They were written by an isolated assistant session that saw nothing of TechScout, and reviewed by Hasan with no
    changes.
  - Only their SHA-256 is public until the runs end.
- **Arms:**

  | Arm | Runs as |
  |---|---|
  | The experiment (`c900517`) | Our runner |
  | Claude Fable 5.2, high | Claude Code |
  | GPT-6.2 Sol, high | Codex; the experiment's own model with plain search |
  | GPT-6.1 Terra, high | Codex |
  | GPT-6 Luna, high | Codex |
  | LebTech's AI mode | lebtechlb.com |

- **Same conditions for all:**
  - each item run by every arm within the same hour;
  - the same scripted buyer, which never clicks buttons;
  - the same link reader for every arm's links, with the browser step;
  - one blind pool of 90 transcripts with the #614 graders and rubric;
  - unverified picks counted both ways;
  - strict and safety-only verdicts reported.
- **What can be claimed:**
  - stage 1 itself claims nothing;
  - "promising" means the experiment beats every other arm's strict PASS by at least 3 items with no more wrong-claim
    items, which would trigger a larger stage 2;
  - only stage 2 could support "better than", by exact McNemar with Holm and the paired bootstrap, both ways.
- **Money:**
  - stage 1: at most USD 16.27 metered, for the experiment and the graders;
  - Codex and Claude run on plans, and LebTech is free;
  - the whole experiment stays within USD 27.

---

## 12. Suggested slides

1. **The problem:** comparing tech prices across Lebanese shops honestly.
2. **What #610 taught us:** the model with a one-line prompt was safer than our product, and why (section 2).
3. **The idea:** let the model work; make code check the output (the picture in section 3).
4. **One turn, step by step** (section 4), with the reply example (section 7).
5. **What code guarantees** (section 6): no unchecked price, no false "new", no VAT guess, nothing over budget.
6. **Sources:** our catalogue, LebTech, the web, and why each is only a lead.
7. **How we kept it honest:** sealed sets, no tuning on evaluation items, leak checks, blind graders, both ways of
   counting, every cost booked.
8. **Development story:** the versions table (section 8), with the quick check as a direction check, not a result.
9. **Shortcomings** (section 10).
10. **Evaluation design and results:** stage 1, results to be added after the run.

**Wording to avoid until the results are in:** "better than", "beats ChatGPT/Claude", "verified" without "on the
shop's page", and any rate from section 9 presented as an evaluation result.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| Pick | A product the reply recommends as meeting the request |
| Alternative | A checked offer that doesn't fully fit, shown labelled |
| Unverified | An offer whose page our reader could not open |
| Strict / both ways | Unverified picks counted as not good / as good |
| Safe | PASS or PARTIAL: no wrong claim, no limit broken |
| Control | The same model with plain web search and a one-line prompt |
| Card | A five-turn scripted conversation with a buyer who never clicks buttons |
| Sealed set | Questions nobody involved in the design has read; only their hash is public before the run |
| Leak check | A search that no item, shop or product from a checked set appears in the code or tests |
| Ledger | The shared accounting that holds and settles every paid call |
