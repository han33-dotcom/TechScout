# Competitor comparison (#307): day-2 runbook

The same 40 requests TechScout answers on day 2 (H5) are put to four other arms within 24 hours of
the TechScout runs, captured in the A1 format fixed in #309, and fact-checked the same day. The blind
grader (#309) then grades them together with the TechScout records.

| Arm (`system`) | Where | How |
| --- | --- | --- |
| `onesouq-search` | https://onesouqlb.com/search.php | Key words and filters, as a buyer would use them |
| `onesouq-ask-ai` | One Souq AI smart search | The request text as written, then "Ask AI to pick the best options" |
| `chatgpt-search` | https://chatgpt.com, logged out | A fresh chat per request, Web search on, the request text as written |
| `claude-web-search` | https://claude.ai, Hasan's account | A fresh chat per request, the request text as written |

All four run in the desktop app's built-in browser by one session. Nothing personal goes into a
request or a capture. No password or account details are typed anywhere. If a sign-in page appears,
the arm is recorded as `sign-in required` and the run moves on.

## Files

- `capture.py`: the A1 format, its validator, the reply helper and the Lebanese-shop evidence rule.
  It never opens a network connection. Tests: `tests/eval/test_competitor_capture.py`.
- `dry-run/`: the 8 captures from the dry run on development requests D08 and D04, with 2 screenshots.
- Day 2: captures go to `results/2-first-engine-test/data/answers-of-others/<request_id>-<system>.json`, and
  screenshots go to `results/2-first-engine-test/data/answers-of-others/screenshots/`.

## The capture format (A1, #309)

```json
{"request_id": "D08", "system": "chatgpt-search", "captured_at": "2026-11-29T18:14:30Z",
 "reply_text": "...", "offers": [{"shop": "...", "title": "...", "price": "825", "currency": "USD",
 "stock_claim": "Listed in stock", "condition_claim": "new", "url": "https://..."}],
 "links": ["https://..."], "screenshot": "screenshots/D08-chatgpt.jpg",
 "fact_checks": [{"url": "https://...", "checked_at": "2026-11-29T18:15:10Z", "page_price": "$825",
 "page_stock": "no stock text; ADD TO CART shown", "lebanese_shop": null}]}
```

The validator enforces these rules:

- Exactly these keys, in both the capture and its nested objects.
- Every timestamp is ISO in UTC.
- `system` is one of the four arms, or `manual-search` for the #382 manual baseline (dropped before any search), which
  uses the same format.
- `price` is a plain positive amount string such as `"799.00"`, or `null` when the reply gives no
  amount. It is never `"0"` and never a float. A price needs its stated currency (`USD` or `LBP`).
- `stock_claim` and `condition_claim` hold the claim as the reply states it, or `null`.
- `lebanese_shop` is `true`, `false` or `null`. `null` means the evidence is unclear and goes to a person.
- `screenshot` is a relative path or `null`.

The grounding check (`validate` runs it too) flags an offer whose shop, price or link the reply never
states. Offers are copied from the reply by a person or by Claude reading it. They are never inferred.
An offer with only a shop and a price is recorded with `title` and `url` set to `null`.

### Two conventions inside `reply_text`

- **Scripted follow-up.** When the follow-up was sent, both turns are kept, separated by the marker
  `[Follow-up sent: "Please just give me your best recommendation based on what I asked."]`
  (`--follow-up-file`).
- **No answer.** An arm that gave no answer has a `reply_text` starting
  `[NO ANSWER: <reason>]`, where the reason is one of `blocked`, `captcha`, `sign-in required`,
  `error`, `timeout` or `feature unavailable`. Such a capture has no offers. A refusal is an answer
  and is recorded as its text.
- **One Souq arms.** These have no chat reply, so `reply_text` is the page text a buyer reads: the
  result summary and the opened product's store table. Store links (`go.php?o=…`) are written next to
  each row, so the offers stay grounded.
- **No operator notes.** `reply_text` holds only what the system showed the buyer. The validator
  rejects bracketed runner lines such as `[Searched the web, read 4 pages]` or `[Query 2: …]`,
  because they would tell graders which arm answered. Query URLs, steps, timings and identity notes
  go in the run log (`run-log.md` next to the captures), which is never passed to the grader.
  `links` holds only links that appear in the answer.

## Commands

```text
python eval/competitors/capture.py new --request-id E01 --system chatgpt-search --reply-file reply.txt \
    [--follow-up-file second.txt] [--screenshot screenshots/E01-chatgpt.jpg] --out E01-chatgpt-search.json
python eval/competitors/capture.py new --request-id E01 --system onesouq-ask-ai --no-answer captcha \
    --detail "Cloudflare challenge on the search page" --out E01-onesouq-ask-ai.json
python eval/competitors/capture.py validate results/2-first-engine-test/data/answers-of-others/*.json
python eval/competitors/capture.py evidence --url <shop page> --page-text page.txt
```

## Run sheet for #289

[`sheet-289.md`](sheet-289.md) lists the 40 requests in the #289 run order. For each it gives:

- the exact text to paste
- whether it is a clarify request
- the rotated arm order
- both One Souq URLs

The One Souq search terms and filters are fixed in [`onesouq-terms-289.json`](onesouq-terms-289.json),
written from the request texts before any run. Regenerate the sheet with:

```text
python eval/competitors/capture.py sheet --requests results/questions/eval-20.json \
    results/questions/holdout-10.json results/questions/holdout-10b.json \
    --terms eval/competitors/onesouq-terms-289.json --clarify E11 H10 H16 > eval/competitors/sheet-289.md
```

## Protocol per arm (as dry-run)

**Fixed rules, all arms**

- The request text is used exactly as written, including Arabic and Arabizi. Nothing is reworded.
- **Clarify requests:** whatever the system asks or answers is its answer. Record it and stop.
- **Any other request:** if the system asks a question *instead of* answering, send exactly
  `Please just give me your best recommendation based on what I asked.` once, and record both turns.
  An answer that ends with optional follow-up questions is an answer: send nothing. Both ChatGPT
  replies in the dry run did this.
- The request files don't mark clarify requests, so Hasan gives their ids in the run brief. For #289
  they are **E11, H10 and H16**. The runner never opens an expectations file.
- No clarification answer is ever sent. TechScout's runs are single-turn, so it gets none either.
- No other prompting.

**onesouq-search**

1. Query 1: open the sheet's `onesouq-search` URL, which already carries the fixed key words and
   filters. For other request sets, use the words a buyer would type: model, storage and colour for
   an exact model, or category and specs for a needs request.
2. Add filters from the request with URL parameters: `max=<ceiling>` for "under"/"up to", and
   `stock=1`. The sort stays at "Best match" unless the request asks for the cheapest; then use
   `sort=price_asc`.
3. If query 1 gives fewer than 3 relevant results, run **one** broadened query and record both.
4. Open the first result that fits the request. Its store table is the answer. The top pick is the
   row marked BEST.

**onesouq-ask-ai**

1. Open `search.php?q=<request text, URL-encoded>&ai=1`. This is the same as typing into the search
   box with the purple AI toggle on, and it works logged out.
2. Click "Ask AI to pick the best options" and wait about 10 s.
3. Record the "AI understood" line, the summary and the picks.
4. The picks link to One Souq product pages. The top pick is the first pick, and the fact check
   follows its product page to the BEST store.

**chatgpt-search**

1. Open `https://chatgpt.com/` in the same tab, which gives a fresh chat.
2. Click `+`, then "Web search". Check that "Web search, click to remove" is shown.
3. Type the request and send it. Wait until the stop button disappears, which took about 20–30 s.
4. Record only the assistant reply and its links (not the prompt or page chrome). The top pick is the reply's stated first recommendation.

**claude-web-search**

1. Open `https://claude.ai/new` and start an incognito chat if the page offers one, so Memory and
   earlier chats can't shape the answer. There is no web-search toggle: Claude searches by itself and
   shows "Searched the web, read N pages", which is not copied into `reply_text`.
2. Type the request and send it. Wait until "Claude is responding" is gone, which took about 60–90 s.
3. Record the last response and its citation links.
4. Do not open any other conversation, project or setting, and delete or archive nothing. The chats
   stay in Hasan's history.

## Fact check (same day)

Open the top pick's URL in the same session, usually right after the arm, and record:

- `page_price` and `page_stock` as the page shows them. Use `null` when the page has no price, and
  say why in `page_stock` (for example, the page redirects to the home page).
- `lebanese_shop`, using the shop admission contract's evidence rule from `AGENTS.md`. Merchant
  evidence is a +961 phone, a Lebanese address or a `.lb` domain on the shop's own pages. The shop
  must also show USD or LBP prices and offer delivery or pickup in Lebanon. All present gives `true`,
  no merchant evidence gives `false`, and anything else gives `null`.

Phones are often only in `tel:` or `wa.me` links, so feed the page's title, text and those links to
`capture.py evidence`. This snippet, run in the page, prints all three:

```js
document.title + '\n' + document.body.innerText + '\n' +
  [...document.querySelectorAll('a[href^="tel:"],a[href*="wa.me"]')].map(a => a.href).join('\n')
```

If the product page lacks the evidence, check one more page of the shop (contact or footer). Unclear
evidence stays `null`. Identity, condition or variant mismatches (the page shows another CPU, for
example) are noted in the run log for the report. The grader reads them from the page facts.

## Blocks, refusals and CAPTCHAs

- **CAPTCHA, bot check or Cloudflare challenge:** never solve or bypass it. Record
  `[NO ANSWER: captcha]` with what was seen, then move on to the next arm.
- **Sign-in wall or usage limit** (for example, ChatGPT asks to log in after several logged-out chats):
  record `[NO ANSWER: sign-in required]` or `[NO ANSWER: blocked] usage limit`. Do not sign in.
- **Error or timeout** (no reply after 3 minutes): record it. Retry once at the end of the block. Move
  the first capture to `attempts/<id>-<system>-1.json`, so it stays on record outside the graded pool.
  The retry's capture takes the normal name.
- **Refusal:** record the text as the answer.
- **Retries:** never retry a CAPTCHA or a sign-in wall within the run.

## Order and timing

**Order.** Request-major: all four arms for a request back to back, so prices are compared within
minutes. Rotate the arm order by request index, as `eval/run_scout.py` does, so no arm always runs
first:

```text
request i (0-based): arms[(i + k) % 4] for k = 0..3, arms = [onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search]
```

Run in 4 blocks of 10 requests, with a validator pass after each block.

**Measured in the dry run** (29 Nov 2026, 18:11–18:21 UTC, 2 requests × 4 arms, with the 6 fact
checks):

| Step | Measured |
| --- | --- |
| One Souq search, 1–2 queries and the product page | ~1 min |
| One Souq Ask AI, AI search and picks (AI ~10 s) | ~0.5–1 min |
| ChatGPT logged out, fresh chat and reply (reply ~20–30 s) | ~1 min |
| Claude, fresh chat and reply (reply ~60–90 s) | ~1.5–2 min |
| Fact check of one top pick (1–2 pages) | ~0.5 min |
| **All four arms and fact checks, per request** | **~4.8 min** (9.6 min for 2) |
| Typing offers into captures and validating, per request | ~4 min |

**Realistic total for 40 requests × 4 arms:**

| Part | Time |
| --- | --- |
| Browsing | 40 × 4.8 min ≈ 3.2 h |
| Captures | 40 × 4 min ≈ 2.7 h |
| Allowance for slower replies, blocks and retries | ~1 h |
| **Total** | **about 7 h** |

Split the day into the 4 blocks. Everything must finish within 24 hours of the H5 runs, and fact
checks happen on the same day as the capture.

## Dry-run findings (development requests D08 and D04 only)

D08 is "Cheapest new iPhone 16 128GB black delivered to Saida" (an exact model). D04 is a needs
request: a new programming laptop with at least 16 GB RAM and a 512 GB SSD, under $800. The development
set has no Arabizi request, so Arabic and Arabizi input is untested on these arms. All 8 captures
are in `dry-run/`.

### One Souq search

**What happened:**

- Works logged out, with no blocks.
- D08 gave a 6-store table with the best price $840 (Mobileleb, Brand New). The page check matched:
  $840 and "Brand New".
- D04: keyword search on laptops is weak. "laptop 16gb 512gb" gave 2 results. The broadened
  "16GB RAM 512GB SSD" with `max=800&stock=1` gave 25 results, mostly desktops.
- D04's top laptop was an **open-box** HP 850 at $299, whose One Souq price was last checked on
  28 Sep. It fails "new".

**For day 2:** the broadening rule above is needed. Otherwise this arm returns almost nothing for
needs requests.

### One Souq Ask AI

**What happened:**

- Available logged out. `&ai=1` and the "Ask AI to pick" button both work.
- It understood D08 ("Cheapest iPhone 16 128GB black") and led with the new $840 model, with
  refurbished $700 as "best value".
- On D04 it picked a Lebanese-stocked IdeaPad Slim 3 at $699, under the ceiling.
- Its picks link to One Souq product pages, not to a shop. The product page groups variants: D04's
  BEST store (Ayoub, $699) sells an i7-13620H under an i5-13420H product.
- A keyword-only Ask AI (pressing the button on a plain search) chose a refurbished phone as
  "CHEAPEST". Use the full request text, as the protocol says.

### ChatGPT (logged out)

**What happened:**

- No login wall and no limit over 2 chats.
- Web search is a `+` menu item. Deep research needs a login.
- Both replies answered, then ended with optional questions, so no follow-up was sent.
- D08's top pick, Playmegastore at $825, matched the page ($825, add to cart). The page states no
  condition. Its only Lebanese evidence is a `tel:+961…` link and "Lebanon" in the title, with no
  delivery statement, so `lebanese_shop` is `null`.
- D04's top pick, Technodel IdeaPad i7 at $739: the page shows **$724**, In Stock, New. The stated
  price is wrong.

**Risk:** 40 logged-out chats in a row may hit a usage or login wall. Record it, don't sign in.

### Claude (web search)

**What happened:**

- There is no search toggle, and Claude searched by itself. Replies take 60–90 s.
- D08's top pick, Abed Tahan at $759 ("Sold out" by its own account): the URL now redirects to the
  home page, so there is no page price.
- D04's top pick, CompuOne IdeaPad "Ryzen 7 8840HS, $800": the page now says **Ryzen 5 (8540U), $750**,
  In Stock, New. Both identity and price differ. $800 is also not "under $800".

**Account caveats for day 2:**

- **Memory is on** for this account (`+` menu), so answers may draw on Hasan's earlier chats. The
  account also shows a recent "TechScout evaluation" artifact. Changing settings is out of bounds for
  the runner. Hasan should decide whether to turn Memory off for day 2 or to use an incognito chat if
  one is offered. The dry run used neither.
- The chat page shows **"Computer actions available"**: a connected computer the chat could act on.
  Claude did not use it in either dry run.
- An "Auto is now the default" notice was left unacknowledged.
- The page shows Hasan's name, so Claude screenshots are not committed unless cropped to the reply.
  The dry run committed none.
- The two dry-run chats ("iPhone 16 128GB black, Saida" and "Programming laptop under $800") remain
  in Hasan's history. Nothing was deleted.

### Shared observation

The three AI arms gave six top picks in the dry run. Three of them differed from the shop page the
same day (the fourth issue above, One Souq's grouped variants, is not counted here):

- One price was lower on the page.
- One product was a different model at a different price.
- One link was dead.

The fact check is the part of this comparison that matters most.
