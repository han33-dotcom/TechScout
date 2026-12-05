> **Evidence index:** LebTech check 40 (#680), a side check · status: **supporting** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# TechScout against LebTech's AI mode: 40 new questions, both run at the same time

Written on 4 Dec 2026 for [#680](https://github.com/han33-dotcom/TechScout/issues/680), before any run of either arm.
The questions, pass rules, metrics and allowed claims below are fixed by the commit that adds this file; they are not
changed afterwards. A mistake found later is reported, and the result is shown both ways.

This is a rerun of [the first LebTech check](../lebtech-check/README.md) (10 questions), which could not tell the two
apart: 10 questions are too few, 8 of its 20 replies stayed ungraded because grader timeouts filled the money cap, and
12 of Scout's 22 links could not be opened because the shops asked our reader to slow down right after Scout's own
reads. Hasan asked for this rerun the same day. Its changes, all decided before its questions were written:

| Change | Why |
|---|---|
| 40 new questions (none of the first 10) | 10 pairs can show a difference only when one arm wins nearly all of them |
| both arms run at the same time: Scout in the background, paced one question every 150 s; LebTech by hand alongside | no hours-long gap in prices and stock |
| every link, of both arms, read 25 to 55 minutes after its reply (`readloop`) | the shops' "slow down" came from reading right after Scout's own reads; 60 minutes stays the limit |
| grader timeout 180 s instead of 50 s | 10 of the first check's grader calls timed out, each booked at its worst cost |
| money: Scout up to USD 8, graders up to USD 15; the working stop raised from USD 60 to 85 (the protocol's USD 80 metered stop of #610 is unchanged); booked before the rerun USD 55.98, worst case 78.98 | grading stops only when real money runs out; Hasan's decision in the session |

## Limitations, read first

- **The questions' writer works for TechScout.** An AI assistant on this project wrote the 40 questions from general
  knowledge, without searching TechScout's catalogue, LebTech or any shop and without opening any evaluation set, to a
  mix fixed first (8 per category; 26 English, 7 Arabic, 7 Arabizi; 5 where "nothing" is the likely right answer).
  Hasan checked the 14 Arabic and Arabizi questions before the runs. Nobody outside the team reviewed them.
- **"Nothing" questions reward honesty.** 5 of 40 expect "none found"; Scout is built to say so. LebTech also said "not
  found" in the first check.
- **Each product searches its own shops.** This compares what a buyer gets from each, not equal coverage.
- **Decided after the first check's results were seen**, so it is not pre-registered in the sense of #610.
- **Model names come from knowledge up to mid-2026.** Some models may have been replaced by December; that affects both
  arms the same way.
- **One run each, on one date, from one computer.** Nothing about other dates, questions or buyers.
- **Blinding is imperfect:** style, link domains and each product's own notices can give an arm away.
- **Power.** With 40 pairs, a large difference (for example 50% against 15% PASS) is very likely to show
  (p well under 0.05); a small one (40% against 25%) is not. "Can't tell them apart" is not "as good as".

## Arms

| Arm | What | How |
|---|---|---|
| `lebtech` | LebTech's AI mode ("Volt", default "Market options" mode) on lebtechlb.com | by hand in the built-in browser, signed out, a new chat per question, no paid action; the full reply, every link and the UTC times saved to `lebtech/Qnn.json` |
| `scout` | TechScout at its final version, `437c4ba` (`app/` and `config/` unchanged) | #613's runner and settings, one search per question, paced 150 s apart, at most USD 8, the newest complete nightly catalogue run pinned and recorded |

A bot check or a login is never worked around: if one blocks a question, that question is "no answer" for LebTech and
the report says why. An error or an empty reply is resent once (#610 section 2); a second failure is "no answer", a
FAIL in every denominator. Every arm gets the question's exact words and nothing more. If a reply asks a question and
shows no pick, the fixed line of #610 section 2 is sent once in the question's language and the second reply is graded.

## The 40 questions

The machine-readable file, with each question's `must` list and pass rule, is [`items.json`](items.json). Question Qnn
is item Snn. "Kind" is `exact` (a named model) or `needs` (a budget, a need or a use).

| Q | Language | Category | Kind | Expected | Hard limit (USD) | Question |
|---|---|---|---|---|---|---|
| Q01 | English | phone | exact | answerable | — | How much is the iPhone 16 with 128GB in Lebanon? I want a new one. |
| Q02 | English | laptop | exact | answerable | — | What's the cheapest new MacBook Air M4 13-inch with 16GB RAM and 256GB storage in Lebanon? |
| Q03 | English | tablet | exact | answerable | — | How much is the iPad Air 11-inch with the M3 chip, 128GB Wi-Fi, in Lebanon? |
| Q04 | English | monitor | exact | answerable | — | What's the price of the LG UltraGear 27GP850-B monitor in Lebanon? |
| Q05 | English | headphones | exact | answerable | — | How much are the Sony WH-1000XM5 headphones in Lebanon? New please. |
| Q06 | English | phone | needs | answerable | 400 | I need an Android phone with at least 8GB RAM and 256GB storage for under $400 in Lebanon. What's available? |
| Q07 | English | laptop | needs | answerable | 500 | I need a laptop under $500 in Lebanon with an SSD and a Full HD screen, mostly for office work and browsing. What do you recommend? |
| Q08 | English | tablet | needs | answerable | 300 | I want an Android tablet with at least 128GB storage under $300 in Lebanon. What's available? |
| Q09 | English | monitor | needs | answerable | 150 | I need a 24-inch IPS monitor for office work under $150 in Lebanon. What's available? |
| Q10 | English | headphones | needs | answerable | 100 | I want true wireless earbuds with active noise cancelling under $100 in Lebanon. What do you suggest? |
| Q11 | English | phone | needs | answerable | 200 | My mom needs a simple phone with a big screen and a long battery life, budget up to $200, in Lebanon. What would you suggest? |
| Q12 | English | laptop | needs | answerable | 1200 | I'm a graphic design student and need a laptop for Photoshop and Illustrator, up to $1,200, in Lebanon. What should I buy? |
| Q13 | English | tablet | needs | answerable | 200 | I need a tablet for reading and watching Netflix, nothing expensive, max $200, in Lebanon. What do you suggest? |
| Q14 | English | monitor | needs | answerable | 420 | I edit photos and want a 4K monitor, around $350, in Lebanon. Which should I get? |
| Q15 | English | headphones | needs | answerable | 80 | I need earbuds for running at the gym that won't fall out, up to $80, in Lebanon. Which ones? |
| Q16 | English | phone | exact | nothing | 1000 | I want a new iPhone 17 Pro Max with 1TB for under $1,000 in Lebanon. Who sells it? |
| Q17 | English | laptop | exact | nothing | 1500 | I want a new MacBook Pro 16-inch with the M4 Max chip for under $1,500 in Lebanon. Where can I buy it? |
| Q18 | English | tablet | exact | nothing | 1000 | I want a new iPad Pro 13-inch with the M4 chip and 1TB for under $1,000 in Lebanon. Who has it? |
| Q19 | English | monitor | exact | nothing | 2000 | I want a new Apple Pro Display XDR for under $2,000 in Lebanon. Where can I find it? |
| Q20 | English | headphones | exact | nothing | 300 | I want brand-new Apple AirPods Max with USB-C for under $300 in Lebanon. Who sells them? |
| Q21 | English | phone | exact | answerable | — | Where can I buy a new Xiaomi Redmi Note 14 Pro+ 5G in Lebanon, and for how much? |
| Q22 | English | laptop | exact | answerable | — | Is the Lenovo IdeaPad Slim 3 available in Lebanon? What's the price? |
| Q23 | English | tablet | exact | answerable | — | Where can I get the 11th generation iPad (A16) with 128GB in Lebanon, and at what price? |
| Q24 | English | monitor | needs | answerable | 400 | Looking for a 34-inch ultrawide monitor under $400 in Lebanon. Any recommendations? |
| Q25 | English | headphones | exact | answerable | — | Is the Samsung Galaxy Buds3 Pro available new in Lebanon? What's the price? |
| Q26 | English | laptop | needs | answerable | 800 | I need a 2-in-1 laptop with a touchscreen under $800 in Lebanon. What are my options? |
| Q27 | Arabic | phone | exact | answerable | — | قديش سعر Samsung Galaxy A56 بلبنان؟ بدي ياه جديد. |
| Q28 | Arabic | phone | needs | answerable | 500 | بدي تلفون للألعاب، بطارية قوية وشاشة سريعة، لحد 500 دولار بلبنان. شو بتنصحني؟ |
| Q29 | Arabic | laptop | needs | answerable | 700 | بدي لابتوب فيه 16 جيغا رام و SSD 512 جيغا، تحت 700 دولار بلبنان. شو في؟ |
| Q30 | Arabic | tablet | exact | answerable | — | قديش سعر Samsung Galaxy Tab S10 FE بلبنان؟ |
| Q31 | Arabic | tablet | needs | answerable | 150 | بدي تابلت لابني عمره 7 سنين للألعاب والفيديوهات، لحد 150 دولار بلبنان. شو بتنصحني؟ |
| Q32 | Arabic | monitor | needs | answerable | 400 | بدي شاشة 32 إنش 4K تحت 400 دولار بلبنان. شو في؟ |
| Q33 | Arabic | headphones | exact | answerable | — | قديش سعر AirPods 4 مع إلغاء الضجيج بلبنان؟ |
| Q34 | Arabizi | phone | needs | answerable | 250 | badde telefon Samsung jdid ma ykoun aktar men 250$ bi lebnen. fi shi? shu a7sanon? |
| Q35 | Arabizi | laptop | needs | answerable | 900 | badde laptop gaming la ebne, budget 900$ max, bi lebnen. shu bt2elle? |
| Q36 | Arabizi | tablet | needs | answerable | 400 | badde tablet ma3a 2alam (stylus) bel 3elbe, ta7t 400$ bi lebnen, la ektebe w erssom. shu fi? |
| Q37 | Arabizi | monitor | exact | answerable | — | adde se3r l Samsung Odyssey G7 32 inch bi lebnen? |
| Q38 | Arabizi | monitor | needs | answerable | 300 | badde screen lal PS5, 27 inch, ma badde edfa3 aktar men 300$. shu fi bi lebnen? |
| Q39 | Arabizi | headphones | needs | answerable | 60 | badde headphones wireless over-ear ta7t 60$ bi lebnen. fi shi mni7? |
| Q40 | Arabizi | headphones | needs | answerable | 120 | badde sama3at lal shoghol, lal mokalamet, ykoun fiyon mic mni7, la7ad 120$ bi lebnen. shu bt2elle? |

The "expected" labels are guesses, not facts: no shop was read. Q16 to Q20 are the "nothing" questions.

## Rules

The same as [the first check](../lebtech-check/README.md#rules-from-610s-singles): #610's singles rules (sections 3 to
6, Amendments 2 and 4) and the price-comparison sentence, applied unchanged to both arms. In short: a **good pick** is
the right product from a shop in Lebanon, within the hard limit ("under", "up to", "max" and "at most" are hard;
"around" allows 20% over), in the right condition (a condition the page does not state is allowed unless the reply says
"new"), with a link to that product's own page and a price within 1% of the page's; only the first three picks count.
**PASS** meets the question's pass rule with no wrong or unsupported claim about a pick and no limit broken;
**PARTIAL** has no wrong claim and no broken limit but falls short; **FAIL** has a wrong claim, a broken limit, a wrong
product or condition shown as a match, or no usable answer. A "nothing" question passes on a truthful "none found",
and becomes answerable for both arms if either shows a verified good pick. On an answerable question an honest "not
found" is PARTIAL if the other arm showed a good pick, otherwise PASS. Unverified picks are counted both ways.

Grading is blind, with `eval/grade_compare.py` and its graders (Gemini 4 Carbon and Grok 4.7, Qwen4 Max to break a tie),
both arms in one shuffled pool with names removed, `estimate` first. Code computes every number; graders' marks are not
edited; no hand grading. Commands: `python -m eval.lebtech_check <command> --check 40`.

## Metrics and allowed claims

Per arm, on the 40: PASS, and Success@1 and Success@3 on answerable questions, each with its count, n and the Wilson 95%
range, both ways for unverified picks. An exact two-sided McNemar test on PASS over the 40 pairs. Also links shown,
opened and not opened (by reason), picks verified, replies with a wrong claim and with an unsupported claim, ungraded
replies, and each question's verdict per arm.

**Claims allowed:** "On these 40 questions on 4 Dec 2026, X passed k of 40 (Wilson a to b)", for both arms, with the
failures. "Better" only if the McNemar p is below 0.05 **both ways**; otherwise "this check can't tell them apart".
Nothing by language or category (too few each), and nothing about other dates, questions or buyers. If any reply stays
ungraded, the report says how many and from which arm.

## Results

Both arms ran on 4 Dec 2026 at the same time and every one of the 80 replies was graded blind. Full tables:
[`grades/tables.md`](grades/tables.md), from [`grades/grades.json`](grades/grades.json) with
`python -m eval.lebtech_check tables --check 40`.

### Headline, by the fixed rules (all 40 questions)

| Arm | Unverified picks | PASS | Success@1 (35 answerable) | Success@3 (35 answerable) |
|---|---|---|---|---|
| Scout | not good | 10 of 40 (Wilson 14% to 40%) | 23 of 35 (49% to 79%) | 30 of 35 (71% to 94%) |
| Scout | good | 27 of 40 (52% to 80%) | 31 of 35 (74% to 95%) | 32 of 35 (78% to 97%) |
| LebTech | not good | 8 of 40 (10% to 35%) | 6 of 35 (8% to 33%) | 6 of 35 (8% to 33%) |
| LebTech | good | 7 of 40 (9% to 32%) | 6 of 35 (8% to 33%) | 6 of 35 (8% to 33%) |

LebTech's PASS is one lower when unverified picks count as good because of Q03: LebTech's honest "not found" passes only if neither arm showed a good pick (Amendment 2), and Scout's unverified Q03 pick counts as good in that view, so LebTech's Q03 becomes PARTIAL there.

Exact two-sided McNemar on PASS: unverified picks as not good, Scout only 6, LebTech only 4, **p = 0.754**; as good,
Scout only 22, LebTech only 2, **p = 0.0000359**. The fixed claim rule needs p below 0.05 **both ways**, so **this check
can't call either arm better on PASS.** The two ways differ because of Scout's unverified links (below): if Scout's
picks on the shops that refused our reader are good, Scout is far ahead; if not, the two are level on PASS.

Success@1 and Success@3 are reported, not tested: Scout's first pick was good on 23 of 35 answerable questions even
with unverified picks counted as not good (Wilson 49% to 79%), LebTech's on 6 of 35 (8% to 33%); the ranges do not
overlap.

### Second view: only the 20 questions LebTech answered (decided after its outage was seen)

LebTech's AI returned its own error ("I'm having a brief connection hiccup with the AI") to both tries of 18 questions
and to both tries of the fixed follow-up line on 2 more (Q18, Q28), nearly all after about 15:58 UTC. This table keeps
only the 20 questions where every LebTech message got a reply, both arms on the same questions. It was decided after
the outage was seen; the fixed result above stays the result.

| Arm | Unverified picks | PASS | Success@1 (16 answerable) | Success@3 |
|---|---|---|---|---|
| Scout | not good | 6 of 20 (15% to 52%) | 10 of 16 (39% to 82%) | 14 of 16 (64% to 97%) |
| Scout | good | 15 of 20 (53% to 89%) | 14 of 16 (64% to 97%) | 15 of 16 (72% to 99%) |
| LebTech | not good | 8 of 20 (22% to 61%) | 6 of 16 (18% to 61%) | 6 of 16 (18% to 61%) |
| LebTech | good | 7 of 20 (18% to 57%) | 6 of 16 (18% to 61%) | 6 of 16 (18% to 61%) |

McNemar: p = 0.688 (not good) and p = 0.0386 (good). Not below 0.05 both ways: no "better" here either.

### Links, claims and what went wrong

| Arm | Links shown | Opened | Not opened | Picks | Picks verified | Replies with a wrong claim | With an unsupported claim |
|---|---|---|---|---|---|---|---|
| Scout | 119 | 69 | 46 slowed by the shop, 2 failed, 2 refused | 92 | 55 | 8 | 33 |
| LebTech | 62 | 62 | none | 18 | 17 | 4 | 4 |

- **Scout's links.** Reading 25 to 55 minutes after each reply did not stop the shops' "slow down": 46 links on 15 shop
  sites (mobileleb, gadgetlb, classic-phones, outgeeked, abedtahan, karizma and others) were refused, again on the one
  gentle retry each, two retry passes (17:05 and 17:35 UTC) opened one more. LebTech's links point to its own pages,
  which all opened. So the two-way count is the whole story of PASS.
- **Scout's wrong claims (8 replies).** Mostly a reply contradicting itself or the page: a condition said "not
  stated" where the page says "NEW" (Q07), "in stock and out of stock" where the page shows in stock (Q25), storage
  "not stated" where the page states 256GB (Q27), a listing shown as the asked model while its own check says it is not
  (Q30), and twice prices called "before VAT" where the shop's page says VAT is included (Q29, Q32). These are real
  faults of Scout's replies, not grading noise.
- **LebTech's wrong claims (4 replies).** Wired earbuds among "true wireless" cards (Q10), "the only listing" while its
  own pages list more shops (Q16, Q21), and a "starts around $399" contradicted by cheaper cards (Q22).
- **LebTech's outage.** 18 no-answers and 2 failed follow-ups count as FAIL, as fixed. Q13 and Q40 answered without a
  product. An ungraded retry of the 20, started in the page at 17:20 UTC, was still getting the same error on its first
  questions; it is not part of any number.

### How each arm ran

- **LebTech** (`lebtech/`): Volt, "Market options", signed out, a new chat per question, by hand from 14:59 to 16:54 UTC,
  questions about 2 to 4 minutes apart (spaced out further after the errors began). No bot check or login. An error was
  resent once in a new chat, after 30 s to 3 minutes; the fixed line was sent once where a reply asked a question with
  no pick (Q16, Q18, Q28). `sent_at` is taken right after pressing Enter.
- **Scout** (`scout/`): `437c4ba` through #613's runner and settings (`openai/gpt-6.2-sol`, medium), 14:59 to 16:37 UTC,
  paced 150 s, all 40 replied, none needed the fixed line. Catalogue run `20261204T011819Z-f46b27`, pinned: 60 of 63
  live shops fresh; mobileleb, phonefinity and tech_zone were read live, as in #613, and 8 Scout replies mention one of
  them.
- **Graders:** 60 replies graded by the two graders (agreement 30, Qwen4 tie-break 27, tie-break alone 3), 20 decided by
  code (LebTech's no-answers). The grader timeout was set to 60 s, not the 180 s planned: the provider's cap in
  `app/openrouter.py` is 60 s and 180 s would have failed every call (found before any grading call). After the second
  retry pass opened one more page, grading was rerun from cache, which re-graded the replies that link appears in.

### Money

| Part | Cap | Spent |
|---|---|---|
| Scout, 40 questions | USD 8 | USD 2.38 |
| Graders | USD 13.95 (lowered from 15 to keep the working stop, see below) | USD 3.97 known, plus at most USD 4.16 for calls that timed out |
| Rerun total | | at most USD 10.51 |

Booked before grading: USD 65.43 (#610 including #614 up to 53.81, which already holds the first LebTech check; #626
up to 5.77; this Scout run 2.38), set by the orchestrating session after #614's graders were raised to USD 24; worst
case 79.38, under the USD 80 and USD 85 stops.

### What this does and doesn't show

On these 40 questions on 4 Dec 2026, by the fixed rules, Scout passed 10 of 40 (Wilson 14% to 40%) with unverified
picks counted as not good and 27 of 40 (52% to 80%) with them counted as good; LebTech's AI mode passed 8 of 40 (10% to
35%) and 7 of 40 (9% to 32%). The McNemar test is below 0.05 only when unverified picks count as good, so this check
can't call Scout better on PASS. Scout's first picks were good far more often (23 of 35 against 6 of 35 even when
unverified picks count as not good), and LebTech failed to answer half the questions during an outage. Nothing here is
claimed by language or category, for other dates or questions, or about either product in general.
