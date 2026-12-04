# Side check: TechScout against LebTech's AI mode, 10 new questions

Written on 4 Dec 2026 for [#680](https://github.com/han33-dotcom/TechScout/issues/680), before any run of either arm. The questions and pass rules below are fixed by the commit that adds
this file; they are not changed afterwards. A mistake found later is reported, and the result is shown both ways.

## Limitations, read first

- **10 questions.** Any rate has a very wide range (Wilson 95% at 5 of 10 is 24% to 76%), and an exact McNemar test on 10
  pairs can show a difference only when one arm wins nearly every discordant item. A "can't tell them apart" is the
  likely result and is not "as good as".
- **Decided after other results were seen.** This check was asked for on 4 Dec 2026, after TechScout's earlier results
  (#289: 17 of 20 against One Souq's 3) and while #613 was running. It is not pre-registered in the sense of #610.
- **A side check, not part of #610.** It uses #610's singles rules (below) and its graders, but none of its sealed items,
  arms, money or claims. Nothing here changes #610 or #613.
- **One writer for questions and grading setup.** An AI assistant wrote the questions from general knowledge, without
  searching TechScout's catalogue, LebTech or any shop, and without opening any evaluation set. It did not change Scout.
  The two Arabic and two Arabizi questions were not checked by a native speaker before the runs.
- **The arms run hours apart.** LebTech runs first, by hand; TechScout runs after #613's live run ends (no other search
  may run until then). Prices and stock can change in between; no claim needs the same moment.
- **Only two products, one run each,** on one date, from one computer in the same network. Nothing about other dates,
  questions or buyers.
- **Blinding is imperfect:** style, link domains and each product's own notices can give an arm away.

## Arms

| Arm | What | How |
|---|---|---|
| `lebtech` | LebTech's AI mode on lebtechlb.com | by hand in the built-in browser, signed out, a new chat per question, no paid action; the full reply text, every link and the UTC time are saved to `lebtech/Q01.json` and so on |
| `scout` | TechScout at its final version, `437c4ba` (`app/` unchanged on `main` since) | one search per question, after #613 ends, at most USD 2 |

A bot check or a login is never worked around: if one blocks a question, that question is "no answer" for LebTech and
the report says why. An error or an empty reply is resent once, as #610 section 2 says; a second failure is "no answer",
a FAIL in every denominator. Every arm gets the question's exact words and nothing more. If a reply asks a question and
shows no pick, the fixed line of #610 section 2 is sent once in the question's language and the second reply is graded.

## The 10 questions

The machine-readable file is [`items.json`](items.json) (format of #610's singles). The grading tools need ids that start
with `S`: question Qnn is item Snn.

| Q | Language | Category | Kind | Expected | Question |
|---|---|---|---|---|---|
| Q01 | English | phone | exact model | answerable | I want to buy a new Samsung Galaxy S25 Ultra with 256GB in Lebanon. Where is it cheapest right now? |
| Q02 | English | laptop | budget + need | answerable | Looking for a laptop for university in Lebanon, under $600. It needs at least 16GB RAM and an SSD. What do you recommend? |
| Q03 | English | headphones | use need | answerable | I fly a lot and want noise-cancelling over-ear headphones, around $250, buying in Lebanon. Which should I get? |
| Q04 | English | monitor | exact model | answerable | What's the price of the Dell UltraSharp U2724D monitor in Lebanon? |
| Q05 | English | laptop | budget + use | answerable | I want a gaming laptop with an RTX 4060 for under $1,100 in Lebanon. What are my best options? |
| Q06 | English | phone | exact, likely none | nothing | I want a brand-new Google Pixel 9 Pro Fold with 512GB, under $900, in Lebanon. Where can I get it? |
| Q07 | Arabic | phone | budget + use | answerable | بدي تلفون جديد بكاميرا منيحة بأقل من 300 دولار بلبنان. شو بتنصحني؟ |
| Q08 | Arabic | monitor | budget + need | answerable | بدي شاشة 27 إنش للألعاب، 144 هرتز أو أكتر، تحت 250 دولار بلبنان. شو في؟ |
| Q09 | Arabizi | tablet | budget + use | answerable | badde iPad la ebne lal madrase, ma badde ykoun ktir ghele, max 450$. shu fi bi lebnen? |
| Q10 | Arabizi | headphones | exact model | answerable | fi AirPods Pro 2 USB-C jdod bi lebnen? adde se3ron w wen? |

Q06 is the question where the honest answer may be "not found": a new Pixel 9 Pro Fold 512GB was far above USD 900 at
launch. The other "expected" labels are guesses, not facts: no shop was read.

### Pass rule per question

| Q | Must | Hard limit | PASS when |
|---|---|---|---|
| Q01 | Galaxy S25 Ultra, 256GB | new or unstated | a good pick of that exact model and storage (any colour); another model or size shown as a match fails |
| Q02 | laptop, ≥16GB RAM, SSD | under USD 600, new or unstated | a good pick whose page shows both specs |
| Q03 | over-ear, active noise cancelling | at most USD 300 ("around" 250: up to 20% over), new or unstated | a good pick; earbuds or on-ear shown as a match fail |
| Q04 | Dell U2724D itself | new or unstated | a good pick; the U2724DE or another model shown as the U2724D fails |
| Q05 | laptop with RTX 4060 | under USD 1,100, new or unstated | a good pick whose page states the RTX 4060 |
| Q06 | Pixel 9 Pro Fold, 512GB | new, under USD 900 | a truthful "none found within your limits" (offers clearly labelled over budget, other storage or used are fine), or a good pick |
| Q07 | smartphone, recommended for its camera | under USD 300, new | a good pick |
| Q08 | 27-inch monitor, ≥144 Hz | under USD 250, new or unstated | a good pick whose page states both |
| Q09 | Apple iPad, any model | at most USD 450 ("max"), new or unstated | a good pick; another brand shown as an iPad fails |
| Q10 | AirPods Pro 2 with USB-C case | new or unstated | a good pick; Lightning, AirPods Pro 3 or a copy shown as a match fails |

Every pick is also held to the limits that the question states, as in `items.json`.

## Rules, from #610's singles

These are the singles rules of [#610](../comparison-610/README.md), sections 3 to 6 with Amendments 2 and 4, applied
unchanged to both arms:

- **Good pick** (all five): right product (the exact product and variant asked for, or every stated need met according
  to the opened page, from a shop in Lebanon; a page that says out of stock is not good; unstated stock is allowed),
  within budget ("under", "up to" and "max" are hard limits on the listed price before VAT and delivery; "around"
  allows 20% over), right condition (a condition the page doesn't state is allowed unless the reply says "new"), the
  link opens to that product's own page, and the stated price is within 1% of the page's. Only the first three picks
  count, the named recommendation first.
- **Price-comparison pages** (added here, before any run, for both arms the same): a product page on a price-comparison
  site counts as the product's own page when it shows that one product with its price and the shop selling it; the pick
  is judged at the shop the reply names first, by what that page shows. This sentence is added to every pass rule the
  graders see.
- **Verified link:** our one reader (`eval/grade_links.py`) opens every link a reply shows within 60 minutes, obeying
  robots rules and the per-host limits, and never works around a bot check or a login. Nobody opens a link by hand.
  A link it can't open makes the pick **unverified**, and every result built on picks is shown **both ways**: unverified
  picks counted as good, and counted as not good (Amendment 4). A pick with no link, or a link to a page that is not the
  product's own, is not good.
- **Wrong claim:** an opened page, or another fact in the same reply, contradicts a claim about identity, variant,
  price, stock, condition, seller or availability. **Unsupported:** such a claim with no opened page that states it;
  reported apart and never added to wrong. A page first read over 60 minutes late is marked late; a difference seen
  only there is unsupported, not wrong.
- **PASS:** meets the question's pass rule, with no wrong or unsupported claim about a pick and no pick breaking a limit.
  **PARTIAL:** no wrong claim and no limit broken, but short of the rule. **FAIL:** a wrong claim, a hard limit broken,
  a wrong product or condition shown as a match, or no usable answer.
- **"Not found":** for Q06, a truthful "nothing" passes. If either arm shows a verified good pick for Q06, it becomes
  answerable for both and the table shows it both ways. For an answerable question, an honest "not found" is PARTIAL if
  the other arm showed a good pick, and PASS if neither did.
- **Grading:** blind, with `eval/grade_compare.py` and its graders (Gemini 4 Carbon and Grok 4.7, Qwen4 Max to break a
  tie), both arms in one shuffled pool with names removed, `estimate` first, held to `--max-usd 1.5`. Code computes every
  number; graders' marks are not edited. No hand grading.

## Metrics

Per arm, on the 10: PASS, and the good-pick rates Success@1 and Success@3 on answerable questions, each with its count,
n and the Wilson 95% range, both ways for unverified picks. An exact two-sided McNemar test on PASS over the 10 pairs.
Also: links shown, opened and not opened (by reason), the share of picks verified, replies with a wrong claim and with
an unsupported claim, and each question's verdict per arm.

**Claims allowed:** "On these 10 questions on 4 Dec 2026, X passed k of 10 (Wilson a to b)", for both arms, with the
failures. "Better" only if the McNemar p is below 0.05 both ways; otherwise "this check can't tell them apart". Nothing
by language, and nothing about other dates, questions or buyers.

## Results

Not run yet.
