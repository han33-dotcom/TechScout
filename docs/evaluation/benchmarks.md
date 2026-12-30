# Shopping-agent benchmarks and TechScout

What published tests of shopping assistants measure, why we didn't run TechScout on any of them, and what we borrowed
([#312](https://github.com/han33-dotcom/TechScout/issues/312)). The figures were read in the papers on 29 and 30 November
2026, unless a row says otherwise. The full notes, with every table, are in the
[longer version](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/benchmarks.md) at the `v1.0-course` tag.

**In short**
- We found no benchmark that tests our problem: finding real offers in Lebanese shops, often for requests in Arabic or
  Arabizi, and checking each price, stock and condition against the shop's page.
- TechScout has no score on any public benchmark. We compared it with other assistants on our own requests instead.
- We took methods from them, not numbers.

**Terms.** *Precision* is the share of returned items that are correct, *recall* the share of correct items that were
returned, and *F1* balances the two. An *LLM judge* is a language model that grades answers against a checklist.

## The five closest benchmarks

| Benchmark | Shops | Tasks | Grading | Headline result |
| --- | --- | --- | --- | --- |
| [WebMall](https://arxiv.org/abs/2508.13024) | 4 simulated WooCommerce shops, offline | 91 tasks in 11 categories | Exact match of the set of offer links | Best agent completes under 65% of cheapest and vague searches (v3, Table 3) |
| [ShoppingBench](https://arxiv.org/abs/2508.04266) | Simulated, over 2.5 million Lazada products | 3,310 instructions, 900 of them for testing | Rules | GPT-4.1 succeeds on 48.2% (Table 1) |
| [ShoppingComp](https://arxiv.org/abs/2511.22978) | The real web | 145 instances, 3 kinds of task | Expert answer lists and an LLM judge | GPT-5.2 reaches 17.76% F1, human experts 30.02% (Table 2, Section 6) |
| [DeepShop](https://arxiv.org/abs/2506.02839) | Live websites, Amazon implied | 600 queries, 3 levels of difficulty | LLM judge for each attribute, filter and sort | Best agent succeeds on 32% (Table 2) |
| [CARTBench](https://arxiv.org/abs/2611.05862) | None: fixed product records | 169 cases, 1,328 criteria | LLM judge, every label reviewed by an expert | 3 of 10 models pass 90% on the core criteria, none passes 45% on excellence (Table 2) |

What each one says about a tool like ours:

- **WebMall** is the nearest to our task: comparing offers across several shops, on the same platform as many of our shops.
  Its hard parts are ours too: finding the cheapest offer, judging vague needs, and returning every relevant offer
  without extras.
- **ShoppingBench** gets harder with budgets and with several items from one shop. We test budgets, but not baskets or
  vouchers, which need a checkout.
- **ShoppingComp** finds that models return many products and filter them badly. That is the failure our code checker
  is there to stop. It also hides a hazard in some requests, which ours don't.
- **DeepShop** finds that agents fail at a website's filters and sorting. TechScout avoids most of this: it reads the
  shops' data, and code compares the prices.
- **CARTBench** finds that the most common failures are claims the evidence doesn't support, "this will suit you"
  leaps, and unknowns treated as settled. Our rules answer the first and the last: a claim needs support from a page
  opened in that turn, and an unstated condition stays "not stated".

## Other benchmarks we checked

| Benchmark | What it tests | What we noted |
| --- | --- | --- |
| [WebShop](https://arxiv.org/abs/2207.01206) | Buying a described product in a 2022 copy of Amazon | Any product that meets the request counts as right, as in our grading |
| [WebArena](https://arxiv.org/abs/2307.13854) | Long tasks on self-hosted sites, some of them impossible | Told that some tasks may be impossible, GPT-4 wrongly gave up on 54.9% of the feasible ones (Section 5.1): saying "not available" too easily also fails buyers |
| [Online-Mind2Web](https://arxiv.org/abs/2504.01382) | 300 tasks on 136 live websites, judged by people | Easy tasks inflate scores: a simple agent using only Google Search solves 51% of WebVoyager's (Section 2.1) |
| [τ-bench](https://arxiv.org/abs/2406.12045) and [τ²-bench](https://arxiv.org/abs/2506.07982) | Customer service on orders, with a simulated customer | One pass proves little: gpt-4o passes 61.2% of retail tasks once, but under 25% in all of 8 tries (Table 2, Figure 4) |
| [EComAgentBench](https://arxiv.org/abs/2606.17698) | Shopping when some needs come out only if the agent asks | The closest test of asking the buyer a question; the best model reaches 57.1% (Table 3) |
| [Shopping Reasoning Bench](https://arxiv.org/abs/2606.12608) | Shopping advice from the model's own web search | Separates required criteria from optional ones |
| [AgenticShop](https://arxiv.org/abs/2602.12315) | Personalised picks on the open web | Shows the judge's agreement with people next to people's agreement with each other |
| [BabelArena](https://arxiv.org/abs/2609.23490) | Agent tasks in 23 languages, Arabic included | Product searches in low-resource languages came back empty 53.7-68.7% of the time, in English 6.1-17.1% (Table 11); no Arabic shopping result is given |
| [VisualWebArena](https://arxiv.org/abs/2401.13649), [Mind2Web](https://arxiv.org/abs/2306.06070), [WebVoyager](https://arxiv.org/abs/2401.13919), [Shopping MMLU](https://arxiv.org/abs/2410.20745) | Image tasks, single clicks, browsing global sites, and a bare model's shopping knowledge | Too far from our task to use |

**Arabic.** We found no shopping benchmark with Arabic results, and none in Arabizi. A 2025 survey of over 40 Arabic
benchmarks ([arXiv 2510.13430](https://arxiv.org/abs/2510.13430)) lists none on shopping or product search. A second search
on 1 December, from public pages only, found one Arabic
[product-search contest](https://www.kaggle.com/competitions/presto-ai-arabic-e-commerce-search-retrieval-challenge/overview).
It ranks a fixed catalogue; it does not find or check live offers.

**Checking offers.** WebMall's cheapest-offer tasks are the only price comparison we found. No benchmark we found checks
that an offer is real and current, or checks price, stock and condition against pages read in the same run.

## Decision: no public benchmark run

Decided by the team on 1 December 2026.

- **None tests our problem.** They use global or simulated stores, and many expect an agent that clicks through a site or
  fills a cart. A score would mostly show what those stores sell.
- **WebMall was the only one we could have run,** and we built and tested an adapter for it. Only 14 of its 67 offer
  tasks are in our five product categories, so one task would move the result by about 7 points. We never ran it. The
  adapter is at the [`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course/eval/webmall) tag.
- **ShoppingComp's data and judge are public, but only 13 of its 145 tasks are in our categories.** Its expert lists hold
  global products, so a correct "no Lebanese shop has it" would score zero.
- **We already had a direct comparison.** TechScout was graded blind against other assistants on the same requests,
  which answers whether it beats what a buyer could use today ([evidence index](../../acceptance/scout/README.md)).

## What we borrowed

- **Judge agreement next to the scores:** how often the graders agreed is reported with the results.
- **Repeated runs:** three repeats at each time limit, and a second pass over the holdout requests, to see whether a good
  answer comes back.
- **Requests with no right offer:** some ask for something that doesn't exist or that TechScout doesn't cover.
- **Checks for each constraint:** the graders judge the product and variant, the budget, the condition and each claim
  separately.

## How our first 40 requests compare

These are the design-comparison and holdout requests (eval-20 and holdout-20).

| | eval-20 | holdout-20 | Total |
| --- | --- | --- | --- |
| Phone / laptop / tablet / monitor / audio | 6 / 5 / 3 / 3 / 3 | 4 / 4 / 4 / 4 / 4 | 10 / 9 / 7 / 7 / 7 |
| English / Arabic script / Arabizi | 18 / 1 / 1 | 16 / 2 / 2 | 34 / 3 / 3 |
| Contains an amount of money | 7 | 6 | 13 |

**Covered well:** the price of an exact variant, the same variant across shops, "help me choose" under a budget, and
honest refusals of impossible requests.

**Missing from these 40:** requests with several items, product links, substitutes for a discontinued model, accessories
that fit a named device, sorting by anything but price, changes of mind over several messages, and hidden hazards. Only 6
of the 40 are in Arabic or Arabizi. The later sealed sets added conversations of several messages; we never wrote
requests with hidden hazards.

## Caveat: these numbers are not directly comparable

Each benchmark has its own shops, tasks, agents and graders. Ours are graders' verdicts (PASS, PARTIAL, FAIL) on live
Lebanese shops, not completion rates. The published figures show which kinds of task are hard for current agents, and
where TechScout is built differently. They are not a league table, and no figure on this page should be set beside one of
ours.
