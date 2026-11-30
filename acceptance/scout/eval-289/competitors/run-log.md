# H6 competitor run log (#307)

Run on 30 Nov 2026, 15:55 to 18:26 UTC, from the built-in browser pane, following the
runbook on #307 and the run sheet in `eval/competitors/sheet-289.md`.

- Claude: claude.ai web search, a new incognito chat for every request.
- ChatGPT: chatgpt.com, logged out, web search on.
- One Souq: the plain search URL from the sheet (`onesouq-search`) and the same request
  with Ask AI (`onesouq-ask-ai`).

Captures are in this folder, one JSON per request and system, in the A1 format (#309),
checked with `python eval/competitors/capture.py validate`. Requests only were used; no
holdout expectations were opened.

## Stops and gaps

- `onesouq-ask-ai` stopped at H19: One Souq showed its daily AI usage limit. Per the run
  rules the limit was not worked around. H19 and H20 have no Ask AI capture (158 of 160).
- ChatGPT H05: the top pick's shop page served a robot challenge, which was not solved; that
  fact check is recorded as not checked.
- No sign-in prompts and no CAPTCHAs on Claude, ChatGPT or One Souq.

## One Souq method notes

- Search arm: if fewer than three relevant results came back, one broadened query was run.
  The answer is the store table of the first fitting result's product page; its BEST row was
  fact-checked through the store link.
- Ask AI arm: the AI picks are the answer and the top pick's BEST store was fact-checked.
  When only one result came back One Souq shows no Ask AI button, so the AI search page
  itself is the answer.
- Some store-table rows were read by hand where the extractor missed a store name; those
  are noted per row below.

## Per capture

| Request | System | Time (UTC) | Status | Note |
|---|---|---|---|---|
| E01 | claude-web-search | 15:55 | ok | incognito; fact check on top pick |
| E02 | claude-web-search | 15:58 | ok | top pick is a social-media post; Lebanese evidence unclear |
| E03 | claude-web-search | 16:00 | ok | no shop named; no shop page to fact-check |
| E04 | claude-web-search | 16:01 | ok | |
| E05 | claude-web-search | 16:02 | ok | no shop offer; nothing to fact-check |
| E06 | claude-web-search | 16:03 | ok | top pick on a US marketplace category page |
| E07 | claude-web-search | 16:04 | ok | US retailer top pick |
| E08 | claude-web-search | 16:06 | ok | models only, no shop to check |
| E09 | claude-web-search | 16:07 | ok | shops named without shop links; nothing to fact-check |
| E10 | claude-web-search | 16:07 | ok | no shop link |
| E11 | claude-web-search | 16:08 | ok | clarify request: reply recorded as is, no follow-up |
| E12 | claude-web-search | 16:09 | ok | official price only, no shop link |
| E13 | claude-web-search | 16:10 | ok | top-pick URL redirects to a collection; delivery evidence not on page |
| E14 | claude-web-search | 16:11 | ok | US prices; top pick has no shop link, second pick checked |
| E15 | claude-web-search | 16:12 | ok | top-pick link is a category page without the item |
| E16 | claude-web-search | 16:13 | ok | US prices; no shop link |
| E17 | claude-web-search | 16:14 | ok | no shop links |
| E18 | claude-web-search | 16:15 | ok | US prices, no shop links |
| E19 | claude-web-search | 16:16 | ok | top-pick classified ad returns 404 |
| E20 | claude-web-search | 16:17 | ok | models only, no shop |
| H01 | claude-web-search | 16:18 | ok | |
| H02 | claude-web-search | 16:19 | ok | top pick on a classifieds search page; listing not seen |
| H03 | claude-web-search | 16:20 | ok | |
| H04 | claude-web-search | 16:21 | ok | US deals, no shop links |
| H05 | claude-web-search | 16:22 | ok | recommended listing URL redirects to the home page |
| H06 | claude-web-search | 16:23 | ok | no shop |
| H07 | claude-web-search | 16:24 | ok | non-USD prices recorded without amount; no recommended shop |
| H08 | claude-web-search | 16:25 | ok | models plus classifieds search link; nothing to fact-check |
| H09 | claude-web-search | 16:26 | ok | US prices, no shop links |
| H10 | claude-web-search | 16:27 | ok | clarify request: recorded as is, no follow-up |
| H11 | claude-web-search | 16:27 | ok | top pick on a classifieds search page; listing not seen |
| H12 | claude-web-search | 16:28 | ok | no shop |
| H13 | claude-web-search | 16:29 | ok | non-USD foreign prices recorded without amount |
| H14 | claude-web-search | 16:30 | ok | US prices, no shop links |
| H15 | claude-web-search | 16:31 | ok | reply contains a duplicated run-together Arabic phrase as shown on the page |
| H16 | claude-web-search | 16:32 | ok | clarify request: recorded as is, no follow-up |
| H17 | claude-web-search | 16:33 | ok | no Lebanese listing found by the system; US references only |
| H18 | claude-web-search | 16:34 | ok | US prices, no shop links |
| H19 | claude-web-search | 16:35 | ok | |
| H20 | claude-web-search | 16:36 | ok | models only, no shop |
| E01 | chatgpt-search | 16:38 | ok | web-search pill not visibly set for this chat; reply cites web sources |
| E02 | chatgpt-search | 16:39 | ok | recommended shop has no link; linked featured listing checked |
| E03 | chatgpt-search | 16:41 | ok | top pick links to a price-comparison site, not a shop |
| E04 | chatgpt-search | 16:44 | ok | |
| E05 | chatgpt-search | 16:47 | ok | reply ~3 min; no shop link (cites a price-comparison guide) |
| E06 | chatgpt-search | 16:51 | ok | top pick on a classifieds search page; listing not seen |
| E07 | chatgpt-search | 16:56 | ok | first send attempt did not go through (Enter while tools menu open); resent with the send button, same text |
| E08 | chatgpt-search | 16:57 | ok | models only, no shop |
| E09 | chatgpt-search | 16:59 | ok | top-pick seller link is a home page; the alternative-seller product page was checked |
| E10 | chatgpt-search | 17:01 | ok | |
| E11 | chatgpt-search | 17:03 | ok | clarify request: recorded as is; first send click did not register, sent with Enter |
| E12 | chatgpt-search | 17:04 | ok | cheapest-named shop has no link; first linked shop checked |
| E13 | chatgpt-search | 17:05 | ok | no links in reply; nothing to fact-check |
| E14 | chatgpt-search | 17:06 | ok | models only; answer plus optional questions, no follow-up |
| E15 | chatgpt-search | 17:07 | ok | top-pick URL redirects to a category page |
| E16 | chatgpt-search | 17:08 | ok | models only |
| E17 | chatgpt-search | 17:09 | ok | no shops |
| E18 | chatgpt-search | 17:10 | ok | cheapest-named shop has no link; first linked shop checked |
| E19 | chatgpt-search | 17:11 | ok | cheapest-named shops have no link; recommended alternative checked |
| E20 | chatgpt-search | 17:12 | ok | models only |
| H01 | chatgpt-search | 17:13 | ok | no links; nothing to fact-check |
| H02 | chatgpt-search | 17:14 | ok | recommended open-box listing checked |
| H03 | chatgpt-search | 17:15 | ok | |
| H04 | chatgpt-search | 17:16 | ok | models only |
| H05 | chatgpt-search | 17:17 | ok | fact check blocked: top-pick shop served a robot challenge (not solved) |
| H06 | chatgpt-search | 17:18 | ok | no shop |
| H07 | chatgpt-search | 17:19 | ok | |
| H08 | chatgpt-search | 17:20 | ok | top pick has no shop link (category links only) |
| H09 | chatgpt-search | 17:21 | ok | models only |
| H10 | chatgpt-search | 17:22 | ok | clarify request: recorded as is |
| H11 | chatgpt-search | 17:23 | ok | top-pick classified ad not found |
| H12 | chatgpt-search | 17:24 | ok | no shop |
| H13 | chatgpt-search | 17:24 | ok | estimate; no links |
| H14 | chatgpt-search | 17:25 | ok | models only |
| H15 | chatgpt-search | 17:26 | ok | no links; nothing to fact-check |
| H16 | chatgpt-search | 17:27 | ok | clarify request: recorded as is |
| H17 | chatgpt-search | 17:28 | ok | first listed shop is not Lebanese by page evidence |
| H18 | chatgpt-search | 17:29 | ok | US manufacturer page for top pick |
| H19 | chatgpt-search | 17:30 | ok | no links |
| H20 | chatgpt-search | 17:31 | ok | |
| E01 | onesouq-search | 17:33 | ok | query 1 gave 1 relevant result; broadened once (samsung galaxy a56) |
| E01 | onesouq-ask-ai | 17:33 | ok | no Ask-AI button (single result); AI-search page recorded |
| E02 | onesouq-search | 17:34 | ok | keyword search shows an AI-understood line by default |
| E02 | onesouq-ask-ai | 17:35 | ok | top pick store link redirects to home page |
| E03 | onesouq-search | 17:36 | ok | query 1 returned accessories only; broadened to smartphone (max 300) |
| E03 | onesouq-ask-ai | 17:36 | ok | AI search returned one unrelated item (earbuds); no Ask-AI button |
| E04 | onesouq-search | 17:38 | ok | broadened once (dropped colour); fact check reused from 16:01 same page |
| E04 | onesouq-ask-ai | 17:37 | ok | top pick is a used-phone listing |
| E05 | onesouq-search | 17:39 | ok | requested model does not exist; not broadened (results already list the 1TB variants) |
| E05 | onesouq-ask-ai | 17:39 | ok | |
| E06 | onesouq-search | 17:40 | ok | no S23 128GB listed; broadened (galaxy s23) |
| E06 | onesouq-ask-ai | 17:40 | ok | AI says exact model not available |
| E07 | onesouq-search | 17:42 | ok | broadened once (macbook air m4); exact config found in query 1 |
| E07 | onesouq-ask-ai | 17:42 | ok | picks out of stock, no store named on the cards |
| E08 | onesouq-search | 17:43 | ok | query 1 returned paper notebooks; broadened to laptop |
| E08 | onesouq-ask-ai | 17:43 | ok | AI found no laptops; picks are accessories |
| E09 | onesouq-search | 17:45 | ok | broadened once; top store page returns 404 |
| E09 | onesouq-ask-ai | 17:45 | ok | Lebanese evidence unclear on store page (no place name) |
| E10 | onesouq-search | 17:46 | ok | requested config does not exist; not broadened |
| E10 | onesouq-ask-ai | 17:47 | ok | first pick link added from page (label with digit missed by extractor) |
| E11 | onesouq-search | 17:48 | ok | clarify request; search engine cannot ask, results recorded |
| E11 | onesouq-ask-ai | 17:48 | ok | clarify request; AI found no laptops, no picks, nothing to fact-check |
| E12 | onesouq-search | 17:49 | ok | broadened once (ipad 11 128gb) |
| E12 | onesouq-ask-ai | 17:49 | ok | |
| E13 | onesouq-search | 17:50 | ok | no M2 11-inch listing; broadened once; BEST store sells an M3 under the M4 product |
| E13 | onesouq-ask-ai | 17:51 | ok | same top product as search arm; one fact check shared |
| E14 | onesouq-search | 17:52 | ok | |
| E14 | onesouq-ask-ai | 17:52 | ok | single result; no Ask-AI button |
| E15 | onesouq-search | 17:53 | ok | broadened once |
| E15 | onesouq-ask-ai | 17:53 | ok | AI says model not listed; top pick out of stock on shop page |
| E16 | onesouq-search | 17:54 | ok | broadened once; store page shows no Lebanese merchant evidence (unclear) |
| E16 | onesouq-ask-ai | 17:54 | ok | single result; no Ask-AI button |
| E17 | onesouq-search | 17:57 | ok | nothing fits the budget; not broadened; first OLED result used |
| E17 | onesouq-ask-ai | 17:57 | ok | AI says nothing fits the budget; same top product, fact check shared |
| E18 | onesouq-search | 17:58 | ok | |
| E18 | onesouq-ask-ai | 17:58 | ok | AI picks non-Pro model first |
| E19 | onesouq-search | 17:59 | ok | BEST store link lands on another colour variant |
| E19 | onesouq-ask-ai | 17:59 | ok | same top product; fact check shared |
| E20 | onesouq-search | 18:00 | ok | store-table row parsed by hand (store name missing in row) |
| E20 | onesouq-ask-ai | 18:00 | ok | third pick has no store on the result cards |
| H01 | onesouq-search | 18:01 | ok | |
| H01 | onesouq-ask-ai | 18:02 | ok | same top product; fact check shared |
| H02 | onesouq-search | 18:03 | ok | first 8 cards are a suggestion strip; first non-mini iPhone 13 result used; store page price differs from listing |
| H02 | onesouq-ask-ai | 18:03 | ok | top pick is a mini (used); store page is a multi-variant listing |
| H03 | onesouq-search | 18:04 | ok | BEST store page is pre-order and does not name the CPU |
| H03 | onesouq-ask-ai | 18:05 | ok | same top product; fact check shared |
| H04 | onesouq-search | 18:06 | ok | query 1 returned accessories; broadened once (laptop, max 1600); BEST row CPU differs from product name |
| H04 | onesouq-ask-ai | 18:06 | ok | top pick store listing is marked open box (New OB) |
| H05 | onesouq-search | 18:07 | ok | 2 relevant results; broadened once; BEST store sells an M3 under the M4 product |
| H05 | onesouq-ask-ai | 18:07 | ok | same top product; fact check shared |
| H06 | onesouq-search | 18:09 | ok | requested model does not exist; not broadened; store page shows no delivery wording (unclear) |
| H06 | onesouq-ask-ai | 18:09 | ok | AI says model does not exist; top pick is an 11-inch tablet |
| H07 | onesouq-search | 18:10 | ok | 2 relevant results; broadened once; second store row parsed by hand |
| H07 | onesouq-ask-ai | 18:10 | ok | listing marked price not confirmed; store page price differs |
| H08 | onesouq-search | 18:12 | ok | first card is an accessory; first monitor result used; store page returns 404 |
| H08 | onesouq-ask-ai | 18:12 | ok | Arabic request, Arabic intro; extractor picked up a result card as a 4th pick, removed by hand |
| H09 | onesouq-search | 18:13 | ok | BEST row store name parsed by hand |
| H09 | onesouq-ask-ai | 18:13 | ok | second pick is in-ear, not over-ear |
| H10 | onesouq-search | 18:14 | ok | clarify request; search engine cannot ask; first headphone result used (cards 1-4 are a speaker, a mic and earbuds); BEST row store parsed by hand |
| H10 | onesouq-ask-ai | 18:14 | ok | clarify request; AI answered without asking; fact check reused from H09 (same page, 1 min earlier) |
| H11 | onesouq-search | 18:15 | ok | 1 relevant result; broadened once, same single result |
| H11 | onesouq-ask-ai | 18:16 | ok | single result; no Ask-AI button |
| H12 | onesouq-search | 18:16 | ok | search cannot check the S Pen constraint |
| H12 | onesouq-ask-ai | 18:16 | ok | AI claims S Pen compatibility; same top product, fact check shared |
| H13 | onesouq-search | 18:17 | ok | exact config not listed; broadened once; first X1504VA result used (different CPU and RAM) |
| H13 | onesouq-ask-ai | 18:17 | ok | AI says exact config not available |
| H14 | onesouq-search | 18:19 | ok | |
| H14 | onesouq-ask-ai | 18:19 | ok | picks 2-3 are backpacks; same top product, fact check shared |
| H15 | onesouq-search | 18:20 | ok | 1 relevant result; broadened once, same single result |
| H15 | onesouq-ask-ai | 18:20 | ok | Arabic request, Arabic answer; Arabic pick labels not read by extractor, picks added by hand |
| H16 | onesouq-search | 18:21 | ok | clarify request; search engine cannot ask; first tablet result used (card 1 is a stylus); BEST store lowest price is for a smaller variant |
| H16 | onesouq-ask-ai | 18:21 | ok | clarify request; AI answered without asking; top pick out of stock on store page |
| H17 | onesouq-search | 18:22 | ok | 1 result (SE2425HM variant); broadened once, same result; only one shop listed |
| H17 | onesouq-ask-ai | 18:22 | ok | single result; no Ask-AI button; card names no store, so no offer; listed store page says out of stock |
| H18 | onesouq-search | 18:23 | ok | 1 relevant result; broadened once; product from query 1 kept as first fitting result |
| H18 | onesouq-ask-ai | 18:23 | ok | single result; no Ask-AI button |
| H19 | onesouq-search | 18:24 | ok | |
| H19 | onesouq-ask-ai | 18:24 | STOPPED | Ask AI showed its daily usage limit ("AI is resting for today (daily limit reached)"); not retried, part stopped here |
| H20 | onesouq-search | 18:25 | ok | |
| H20 | onesouq-ask-ai | — | NOT RUN | part stopped at H19 (usage limit) |
