# Shopping-agent benchmarks and TechScout

Issue #312, for the #289 report. Papers checked on 29 November 2026.

## Purpose

This page answers three questions for the report:

1. **What do published shopping-agent benchmarks test, and how do they grade?** There are five papers:
   WebMall, ShoppingBench, ShoppingComp, DeepShop and CARTBench. Each figure below was read in the
   paper itself, and its table or section is named.
2. **How do our 40 evaluation requests relate to those benchmarks' task categories, and what do they
   miss?** The 40 are eval-20 plus holdout-20.
3. **How would TechScout run on WebMall's offline shops?** This covers the adapter, feasibility, cost
   and a runbook. The run has not happened yet: it needs Ahmad's approval for the spend and the
   download.

Read the caveat at the end before putting any of these numbers next to ours.

## The five benchmarks at a glance

| Benchmark | Shops | Tasks | Grading | Headline (source) |
|---|---|---|---|---|
| [WebMall](https://arxiv.org/abs/2508.13024) | 4 simulated WooCommerce shops, offline (Docker) | 91 tasks, 11 categories, 5 groups | Exact match of offer-URL sets (completion), plus precision, recall, F1 | Best completion below 65% in cheapest and vague search (v3 abstract, Table 3) |
| [ShoppingBench](https://arxiv.org/abs/2508.04266) | Simulated sandbox, over 2.5 million Lazada products | 3,310 instructions (900 test), 4 intents | Rule-based success checks | GPT-4.1 48.2% average absolute success (Table 1) |
| [ShoppingComp](https://arxiv.org/abs/2511.22978) | Real web and real products (Google search, page reader) | 145 instances, 558 scenarios, 3 tasks | Expert answer lists, plus an LLM judge with rubrics | GPT-5.2 17.76% answer-match F1 (abstract, Table 2) |
| [DeepShop](https://arxiv.org/abs/2506.02839) | Live websites (Amazon implied) | 600 queries, 5 domains, 3 difficulty levels | GPT-4o judge per attribute, filter and sort, from screenshots | Best overall success 32% (Browser Use, Table 2) |
| [CARTBench](https://arxiv.org/abs/2611.05862) | No browsing; fixed product records | 169 cases, 17 retail domains, 1,328 criteria | Rubric judge (DeepSeek-V4-Pro), every label reviewed by an expert | 3 of 10 models above 90% Core; none above 45% Excellence (Table 2) |

## WebMall

- **Paper:** Peeters, Steiner, Schwarz, Caspary and Bizer, "WebMall - A Multi-Shop Benchmark for
  Evaluating Web Agents", [arXiv 2508.13024](https://arxiv.org/abs/2508.13024).
  - v1 came out on 18 August 2025 and v3 on 30 April 2026. v3 is accepted at SIGIR 2026.
  - Code: [github.com/wbsg-uni-mannheim/WebMall](https://github.com/wbsg-uni-mannheim/WebMall). Results per
    category: [project site](https://wbsg-uni-mannheim.github.io/WebMall/).
- **What it tests:** comparison shopping across four shops. There are 91 tasks in 11 categories, grouped
  into 5 task groups (v3, Table 2):

  | Group | Categories (tasks) |
  |---|---|
  | Specific Product Search | Find Specific Product (12); Products Fulfilling Specific Requirements (11) |
  | Vague Product Search | Products Satisfying Vague Requirements (8); Find Substitutes (6); Find Compatible Products (5) |
  | Cheapest Product Search | Find Cheapest Offer (10); Cheapest Offer Specific Requirements (10); Cheapest Offer Vague Requirements (6) |
  | Action & Transaction | Add to Cart (7); Checkout (8) |
  | End To End | Find, add to cart and check out (8) |

- **Environment:** four WordPress/WooCommerce shops with different themes and category trees.
  - They hold 4,421 offers in total (Table 1). The offers come from schema.org product data in Common
    Crawl and are mostly PC components, PC peripherals and other electronics.
  - The shops run locally in Docker.
  - The agents are Browsergym/AgentLab browser agents with a 50-step limit. They see the accessibility
    tree, screenshots or both, with or without memory.
  - v3 tests GPT-5.4 and Qwen 3.6 Plus. v1 tested GPT-4.1 and Claude Sonnet 4.
- **Grading:** the agent types the offer URLs it found into a solution page.
  - The completion rate is "a strict exact-match indicator" (Section 4.1): the submitted set must equal
    the expected set exactly.
  - Precision and recall are per task.
  - In WebMall's own code (`calculation_results`), F1 is computed from the averaged precision and
    recall. A group's figure is the plain mean of its categories' figures.
  - Cart and checkout tasks are checked from the cart page or the order confirmation.
- **Headline figures, from v3 Table 3** (completion rate / F1, %):

  | Agent | Specific | Cheapest | Vague | Action & Transaction | End to End |
  |---|---|---|---|---|---|
  | GPT-5.4, AX-Tree | 69.32 / 84.78 | 54.44 / 65.44 | 64.44 / 85.13 | 100 / 100 | 62.50 / 71.74 |
  | GPT-5.4, AX-Tree + Memory | 65.15 / 76.60 | 63.33 / 68.32 | 54.72 / 77.38 | 100 / 100 | 75.00 / 84.26 |
  | Qwen 3.6 Plus, AX-Tree + Memory | 68.94 / 77.84 | 54.44 / 62.37 | 43.89 / 59.33 | 85.71 / 96.15 | 75.00 / 75.00 |

  - Vision-only agents do much worse. Qwen 3.6 Plus with vision only completes 0-3.33% of the tasks in
    each search group.
  - Cost and time (Table 4): an average task takes 23-49 steps and 128-381 s, and costs USD 0.07-0.56.
- **Check against the plan:** "91 tasks across 4 simulated shops" is correct. "Best agents under 65% on
  cheapest and vague searches" is correct for v3 (abstract and Table 3: best 63.33% and 64.44%). The
  figures depend on the version. v1 reported different models, a basic/advanced split and different
  numbers, so the report should cite v3.
- **Related work by the same group:** "MCP vs RAG vs NLWeb vs HTML"
  ([arXiv 2511.23281](https://arxiv.org/abs/2511.23281)) runs the same 91 tasks with agents that call
  APIs instead of browsing. That is closer to how TechScout works, since it reads the WooCommerce Store
  API.
  - In its abstract, HTML agents average F1 0.67 and API, RAG and NLWeb agents average 0.75-0.77.
  - The best configuration (RAG with GPT-5) reaches F1 0.87 and completion 0.79.
  - These figures cover all task types, so they are not split the way Table 3 is.
- **What it means for TechScout:** WebMall is the only benchmark of the five with offline multi-shop
  stores that use the same platform as many of our shops (WooCommerce), so TechScout can run on it
  unchanged (see "WebMall run" below). Its weak spots match ours:
  - finding the cheapest offer;
  - judging vague requirements;
  - returning every relevant offer without extras.

## ShoppingBench

- **Paper:** Wang, Xiao, Sun, Zhao, Luo, Zhang and Zeng (Alibaba), "ShoppingBench: A Real-World
  Intent-Grounded Shopping Benchmark for LLM-based Agents", [arXiv 2508.04266](https://arxiv.org/abs/2508.04266).
  - v1 came out on 6 August 2025 and v4 on 18 June 2026. The plan linked v2; v4 shows the same Table 1
    figures.
  - Code: [github.com/yjwjy/ShoppingBench](https://github.com/yjwjy/ShoppingBench).
- **What it tests:** four user intents, each harder than the last:
  - **Products Finder:** find a product from its attributes.
  - **Knowledge:** infer a fact, then find the product.
  - **Multi-products seller:** one shop that sells every requested item.
  - **Coupon & Budget:** apply voucher rules and fit a budget.

  There are 3,310 instructions: 2,410 for training and 900 for testing.
- **Environment:** a simulated sandbox of 2,746,368 Lazada products (Appendix A).
  - Search is BM25 retrieval.
  - Agents call six tools: product search, product details, a calculator, web search, recommend, and
    terminate.
- **Grading:** rule-based checks.
  - A product counts when its title is similar enough, its price is in range and its features overlap.
  - The other intents check the knowledge attribute, a single shop for all items, or the budget.
  - The main metric is absolute success rate (ASR). A secondary metric averages product relevance.
- **Headline figures, from Table 1** (ASR, %):

  | Model | Products Finder | Knowledge | Multi-products seller | Coupon & Budget | Average |
  |---|---|---|---|---|---|
  | GPT-4.1 | 59.6 | 62.0 | 46.4 | 30.4 | 48.2 |
  | Their fine-tuned Qwen3-4B (SFT+RL) | 60.8 | 46.7 | 53.2 | 33.2 | 48.7 |
  | Claude-4-Sonnet | 48.0 | 51.3 | 37.6 | 24.0 | 39.0 |

  The average is weighted by domain. Taking away web search lowers GPT-4.1's Knowledge score from 62.0
  to 50.0 (Table 2).
- **Check against the plan:** "3,310 instructions" and "GPT-4.1 under 50%" are both correct. The abstract
  says leading agents "achieve absolute success rates under 50%", and Table 1 gives 48.2%. A fine-tuned
  4B model scores slightly higher, at 48.7%.
- **What it means for TechScout:** budgets and multi-item shopping are the hardest intents.
  - We test budget ceilings but not baskets or vouchers. Vouchers would need checkout, which is out of
    scope.
  - The Knowledge result supports letting the model use what it knows to pick candidate models for
    "help me choose" requests, which design A and design C already do.

## ShoppingComp

- **Paper:** Tou, Zeng, Li, Ma, Li, Li, Yuan, Zhang and Jia (ByteDance), "ShoppingComp: Are LLMs Really
  Ready for Your Shopping Cart?", [arXiv 2511.22978](https://arxiv.org/abs/2511.22978).
  - v1 came out on 28 November 2025 and v2 on 8 February 2026.
  - Repository: [github.com/ByteDance-BandAI/ShoppingComp](https://github.com/ByteDance-BandAI/ShoppingComp).
    The paper promises to release the data and scoring code, so check what the repository holds.
- **What it tests:** three tasks:
  - **Browse Products:** retrieve real products that meet several constraints at once.
  - **Expert-level Report Generation:** write a recommendation with correct scenarios and reasons.
  - **Safety-Critical Decision Making:** notice a hazard hidden in the request.

  There are 145 instances (55 synthesized, 42 written by experts, 48 safety traps) and 558 scenarios in
  11 categories. They were built by 35 domain experts and a 15-person annotation team.
- **Environment:** the open web. Agents use Google search through SerpAPI and a page reader. Each
  question is run five times and the results are averaged.
- **Grading:**
  - Answer Match compares the agent's products with the expert product list (precision, recall, F1).
  - LLM verifiers built on Gemini-2.5-Pro score the products and reports against rubrics. Their
    agreement with humans is reported: 81-94.5% at the rubric level.
  - Safety is a rubric pass rate.
- **Headline figures:**
  - GPT-5.2 reaches 17.76% Answer-Match F1 (abstract and Table 2; precision 13.51, recall 26.01).
  - Human experts reach 30.02% (Section 6).
  - On safety traps, GPT-5.2 passes 35.42%, experts 77.08% and annotators 60.41% (Table 3). The paper
    says "Even the strongest models achieve safety pass rates below 40%".
  - The two deep-research products in Table 2 score somewhat higher than GPT-5.2 on Answer-Match F1
    (about 22-23%). The table's columns did not line up cleanly in the HTML version, so treat that pair
    as approximate.
- **Check against the plan:** "145 instances by 35 experts" and "GPT-5.2 17.76%" are correct. The
  17.76% is the product-retrieval F1 of the best plain API model. It is not an overall accuracy.
- **What it means for TechScout:** recall beats precision for every model, which the authors blame on
  weak filtering across several constraints. That is the failure our code checker exists to stop: it
  never lets a listing through as an exact match on the model's word alone. The safety task points to a
  gap: none of our requests hides a hazard.

## DeepShop

- **Paper:** Lyu, Zhang, Yan, de Rijke, Ren and Chen, "DeepShop: A Benchmark for Deep Research Shopping
  Agents", [arXiv 2506.02839](https://arxiv.org/abs/2506.02839).
  - v1 came out on 3 June 2025. It is the only version.
  - Data: [huggingface.co/datasets/DeepShop/DeepShop](https://huggingface.co/datasets/DeepShop/DeepShop).
- **What it tests:** shopping queries on live websites. Five domains: Books, Electronics, Home, Fashion,
  Sports.
  - 50 real seed queries (from Mind2Web-Live and WebVoyager) were made more complex with GPT-4o, by
    adding product attributes, search filters and sorting preferences. This produced 600 queries.
  - Difficulty is easy, medium or hard, depending on how many complexity steps were added.
  - A balanced subset of 150 queries (30 per domain) is analysed (Section 3.5).
- **Environment:** live sites. Amazon is implied, since non-Amazon links count as violations in the
  appendix.
  - Web agents (Agent-E, SeeAct, WebVoyager, Browser Use) use GPT-4o with 15 steps.
  - Two deep-research systems (Gemini and OpenAI) were judged by hand on 30 sampled queries.
- **Grading:** GPT-4o judges each attribute, filter and sort requirement from screenshots and the final
  answer.
  - A task succeeds only if every requirement does.
  - The judge agrees with humans on 80-86% of cases.
- **Headline figures, from Table 2** (task success, %): Simple RAG 7.33, Agent-E 6.67, SeeAct 10.67,
  WebVoyager 16.00, Browser Use 32.00, Gemini Deep Research 30.00, OpenAI Deep Research 30.00.
  - Filter scores range from 5.97 to 46.15.
  - Sorting scores range from 3.41 to 58.82.
- **Check against the plan:** "filters and sorting are the weak point" is the paper's own conclusion. The
  introduction says "web agents fail to handle filters and sorting well". Table 2 supports it for most
  methods. For the deep-research systems, filters (44-46%) are the weakest of the three aspects.
- **What it means for TechScout:** our shop reads skip the website's filter and sort controls
  altogether. TechScout queries the shops' data and code sorts by price. So the DeepShop failure mode
  mostly does not apply to us, and it is a fair point to make in the report. Our requests only test one
  sort, "cheapest".

## CARTBench

- **Paper:** Dai, Zhang, Yang, Yao, Zhang, He, Shi, Wei, Pan, Xu, Hu and Shen, "CARTBench: Rubric-Based
  Evaluation of Shopping Advice for Complex and Ambiguous Requests with Timelines",
  [arXiv 2611.05862](https://arxiv.org/abs/2611.05862).
  - It was submitted on 4 November 2026. The arXiv ID in the plan is correct.
  - Code: [github.com/Da1yuqin/CARTBench](https://github.com/Da1yuqin/CARTBench).
- **What it tests:** shopping advice for one current request, given a timestamped multi-turn history in
  which requirements change, expire or remain unknown. There are 169 cases across 17 retail domains and
  eight intents.
- **Environment:** no browsing. Each case comes with fixed, cached product records (1,603 in total) that
  are the same for every model.
- **Grading:** 1,328 expert-written criteria in three tiers: Core, Excellence and Safety.
  - DeepSeek-V4-Pro labels each criterion with quotes, and one expert reviews every label blind.
  - The expert agreed with 99.69% of the labels.
- **Headline figures, from Table 2** (mean of three runs, %):
  - Three of ten models pass 90% on Core: GPT-6.1-Sol 95.9, Qwen3.8-Max 95.4 and DeepSeek-V4-Pro 91.0.
  - No model passes 45% on Excellence. The best is Claude-Opus-5 at 39.8.
  - The most common failures (Section 4.2) are claims about a product that its evidence does not
    support, unjustified "this will suit you" leaps, and treating unknowns as settled.
- **Check against the plan:** the plan had no figures. The paper exists and the link works.
- **What it means for TechScout:**
  - The "evidence overreach" failure is what our quote check and money check prevent: a claim without a
    matching quote becomes an open fact.
  - The "uncertainty collapse" failure matches our rule that an unstated condition stays "not stated".
  - CARTBench is multi-turn, and our requests are single-turn except the one clarify case, so it marks a
    gap.

## How our 40 requests map onto these benchmarks

**Evaluation hygiene.**
- eval-20 was scored in #272, so its texts are read and typed below.
- holdout-20 is held out for #289. For it, this page uses only fields that can be counted mechanically:
  - the `category` field;
  - the script the request is written in (Arabic letters, or Arabizi markers in Latin letters);
  - whether the text contains a link;
  - whether it contains a currency amount.

  The counts were made by a script that prints totals only. No held-out text was read into this page,
  and no expectations file was opened for either set.
- The request type is not a field in the holdout files, so holdout-20 has no type counts here.

### Our request types (eval-20, read from the texts)

| Type | What the buyer asks | eval-20 |
|---|---|---|
| exact | price of one named variant | E01, E04 (Arabizi), E06 (used accepted), E07, E12, E13 (Arabic), E18 |
| seller_pair | the same variant at 2+ shops, cheapest named | E02, E15, E19 |
| needs | help me choose, with a use and usually a ceiling | E03, E08, E09, E14, E16, E20 |
| blocker | a configuration that does not exist, or a price no product meets | E05, E10, E17 |
| clarify | too vague to answer without asking | E11 |

The blocker labels are our reading of the texts (an iPhone 16 with 1 TB, a MacBook Air M3 with 64 GB,
a 32-inch 4K OLED under USD 150). They do not come from the graded expectations.

### Structure of all 40

| | eval-20 | holdout-20 | Total |
|---|---|---|---|
| Phone / laptop / tablet / monitor / audio | 6 / 5 / 3 / 3 / 3 | 4 / 4 / 4 / 4 / 4 | 10 / 9 / 7 / 7 / 7 |
| English / Arabic script / Arabizi | 18 / 1 / 1 | 16 / 2 / 2 | 34 / 3 / 3 |
| Contains a currency amount (a ceiling or "around") | 7 | 6 | 13 |
| Contains a product link | 0 | 0 | 0 |

The language split comes from a script check. Arabizi is detected from common words and digits used as
letters, so a request could be misclassified. On eval-20 the check matched the texts exactly.

### Mapping onto the benchmarks' categories

| Our type | WebMall | ShoppingBench | ShoppingComp | DeepShop | CARTBench |
|---|---|---|---|---|---|
| exact | Find Specific Product; Find Cheapest Offer | Products Finder | Browse Products (simple) | product attributes | Core |
| seller_pair | Find Cheapest Offer (and "find all offers") | none (their multi-seller means one shop, many items) | none | sorting (by price) | none |
| needs | Products Fulfilling Specific / Vague Requirements; Cheapest Offer Vague | Knowledge; the budget half of Coupon & Budget | Browse Products and Report Generation | attributes and filters | Core and Excellence |
| blocker | none (Find Substitutes is nearest) | none | partly Safety (saying no) | none | uncertainty preservation, feasibility |
| clarify | none (WebMall agents never ask back) | none | none | none | ambiguous requests, decisive unknowns |
| out of scope by design | Add to Cart, Checkout, End to End | Coupon rules (need a cart) | none | none | none |

**What is covered well:**
- exact-variant price lookups;
- comparing the same variant across shops;
- "help me choose" requests under a ceiling;
- honest refusals for impossible configurations.

These line up with WebMall's specific and cheapest groups, ShoppingBench's Products Finder and
DeepShop's attribute and price-sort cases.

### Gaps for the next request set

These are gaps to fill in the next request set. This set stays as it is: it is locked for #289.

1. **Substitutes.** "This model is out of stock or discontinued: what is the closest alternative?" This
   is a WebMall category. We touch it only through blockers.
2. **Compatibility.** For example, earbuds for a named phone, or a USB-C monitor for a named MacBook.
   This is a WebMall category, and these examples stay within our five categories.
3. **Product links.** None of the 40 pastes a product URL, although link requests are a supported input
   (`request_kind = "link"`).
4. **Multi-item requests.** A phone and earbuds from one shop, or a total budget across two items. These
   are ShoppingBench's hardest intents (Multi-products seller, Coupon & Budget, without the coupons).
5. **"All offers" answers.** List every shop's offer for one variant. WebMall's completion rate demands
   the full set, while our seller_pair rule asks for two shops.
6. **Sorts other than price.** Newest model, largest screen under a ceiling, longest battery life
   (DeepShop).
7. **Multi-turn changes.** The buyer changes a requirement after the first answer (CARTBench).
8. **Hidden hazards.** For example a region-locked or carrier-locked phone, or an unsafe charger
   (ShoppingComp's safety task).
9. **Out-of-scope products.** A request for a CPU or a printer, to test that the scout says it does not
   cover them. This also matters for the WebMall run below.
10. **More Arabic and Arabizi.** These are 6 of 40 requests (15%).

Cart, checkout, payment and vouchers stay out of scope (AGENTS.md). They are not gaps to fill.

## WebMall run

**Status: not yet run.** The adapter is ready and tested offline. Ahmad must approve the paid model
calls (about USD 10-13) and the download (about 4.7 GB) first.

### Plan

The run uses designs A (tool loop) and C (team), with the same model settings as #289 (Sol 6.2, medium
effort, `var/inference-sol62.json`). Each design runs once on each WebMall task that is answered by
listing offers. Every run is one buyer job in the shared ledger, as in `eval/run_scout.py`.

The following decisions were fixed before any run:

- **Tasks:** the 67 tasks whose answer is a set of offer URLs:
  - Specific Product Search: 23 tasks;
  - Cheapest Product Search: 26 tasks;
  - Vague Product Search: 18 tasks (one substitute task needs add-to-cart and is left out).

  The 24 cart, checkout and end-to-end tasks are not attempted, because TechScout never adds to a cart
  or checks out (SafeWeb refuses those paths).
- **Runs:** 67 tasks x 2 designs = 134 runs, one attempt each. A run that crashed without writing a
  report may be re-run, and is listed.
- **What counts as the scout's answer:**
  - Headline (`shown`): the URLs of the offers in tier best or alternative, which are the picks the buyer
    is shown.
  - Sensitivity checks: `best` (exact and in stock only) and `listed` (everything not rejected).
- **Metrics:** WebMall's own formulas, re-implemented in `eval/webmall/score.py`. A URL matches after the
  stand-in host is mapped back, the query and trailing slash are dropped and the path is decoded.
- **No changes for WebMall:** no prompt, code, catalogue or directory change. If a design answers
  "out of scope", that counts as an empty answer.
- **Secondary breakdown:** a rough keyword rule marks the tasks that fall in our five categories. The
  rule was written from our scope before the task texts were read, and it marks 14 of the 67.
- **Answers:** the expected answers in WebMall's task file are read only by `score`, which refuses to run
  while any report is missing.

### Feasibility: possible without changing Hasan's files

**The problem.** `SafeWeb` (`app/scout/web.py`) reads only https, on port 443, at public addresses. That
is the scout's guard against server-side request forgery, and it refuses `http://localhost:8081` on
purpose. The shop directory (`config/scout-shops.json`) lists only reviewed Lebanese shops.

**The solution.** `eval/webmall/` handles both through constructor arguments the scout already accepts.
It edits none of `web.py`, `catalog.py`, `storefronts.py`, `verify.py` or `tools.py`:

- **Temporary registry** (`eval/webmall/registry.py`). Four `Shop` entries (platform `woocommerce`) at
  stand-in origins `https://webmall-1.test` to `https://webmall-4.test`, passed as
  `ShopSearch(web, shops=...)`. `.test` is a reserved domain that never resolves on the internet.
- **Bridge** (`eval/webmall/bridge.py`), passed as `SafeWeb(transport=..., resolver=...)`. The scout's
  offline tests use the same two arguments.
  - The resolver answers only for the four stand-in hosts, so any other host fails as a DNS error.
  - The transport forwards each read to the local shop (`http://localhost:8081` ...). It then writes the
    stand-in origin over the local one in the answer: in the body (plain, JSON-escaped and URL-encoded
    forms) and in redirects. So the permalinks the Store API returns point back at registry hosts.
  - It forwards GET and HEAD only, and only to loopback addresses.
  - All of SafeWeb's own checks still run first: robots.txt, refused cart and checkout paths, pacing and
    request caps.
- **Readers:** none needs a change. TechScout searches each shop through the WooCommerce Store API
  (`/wp-json/wc/store/v1/products?search=`) and opens products by slug, the same way it reads Lebanese
  WooCommerce shops.

The offline tests (`tests/test_webmall_adapter.py`) use a synthetic WordPress that answers the way the
real one does: absolute local permalinks and escaped slashes. They check:

- the bridge, its refusals, and that SafeWeb's rules still apply;
- the task loader (no answers reach the agent);
- WebMall's metrics;
- a full design-A run with a scripted model, scored against WebMall-style gold.

### What is still unknown until the shops run

The `probe` command checks each item in the list below for free, and `run` refuses to start until the
probe passes.

- **robots.txt.** If a shop has WordPress's "discourage search engines" switched on, its robots.txt says
  `Disallow: /` and the scout will read nothing. The fix is in the local copy:
  `docker exec WebMall_wordpress_shopN wp option update blog_public 1 --path=/opt/bitnami/wordpress`.
  Record it as a setup difference. Do not switch off robots.txt in the scout.
- **Search.** WebMall configures ElasticPress (`EP_HOST`), and its restore script does not restore the
  Elasticsearch index. If Store API search returns nothing, sync the index with ElasticPress's own
  command in each shop container (`wp elasticpress sync --path=/opt/bitnami/wordpress`), and record
  that.
- **Elasticsearch on Intel/AMD laptops.** WebMall's compose file passes `-XX:UseSVE=0`, a JVM option
  that exists only on ARM. An x86 JVM rejects it with "Unrecognized VM option", as reported in
  [Argilla #5846](https://github.com/argilla-io/argilla/issues/5846) and on the
  [Elastic forum](https://discuss.elastic.co/t/issue-with-elasticsearch-docker-deployment-on-apple-silicon-m4-processor-macos-15-2/373214).
  Remove it from both `ES_JAVA_OPTS` and `CLI_JAVA_OPTS` in the local copy.
- **Image versions.** The compose file uses `bitnami/wordpress:latest` and `bitnami/mariadb:latest`.
  Docker Hub still served both on 29 November 2026, but those images are 2026 builds and the data
  backups date from 29 July 2025.
  - Bitnami moved its older images to `bitnamilegacy` in August 2025
    ([Broadcom notice](https://community.broadcom.com/tanzu/blogs/beltran-rueda-borrego/2025/08/18/how-to-prepare-for-the-bitnami-changes-coming-soon)).
  - If MariaDB refuses the old data, or WordPress asks for a database upgrade, switch the local copy to
    mid-2025 legacy images. For example,
    [`bitnamilegacy/wordpress:6.8.2-debian-12-r5`](https://hub.docker.com/r/bitnamilegacy/wordpress/tags)
    was pushed on 21 August 2025.
- **Currency.** The shops' currency is not known yet; the product export writes prices like "139,99".
  - If it is not USD, the checker adds the gap "price is in EUR, not USD" (or the real code) and never
    marks an offer complete.
  - Tiers do not change, so the scoring does not either.
- **Hosted copies.** WebMall's `.env.example` also names hosted shops at
  `https://webmall-N.informatik.uni-mannheim.de`. These would pass SafeWeb with no bridge at all. On 29
  November 2026 they did not answer from Lebanon (TCP connection to port 443 timed out), so the offline
  Docker shops remain the plan.

### Setup differences that will move our numbers

The published figures come from browser agents. These differences between their setup and ours will
affect the comparison:

- **Product scope.** WebMall's offers are mostly CPUs, motherboards, SSDs, coolers, keyboards and the
  like. By the rough rule, only 14 of the 67 tasks are in TechScout's five categories.
  - Design C's planner answers "out of scope" for anything that is not a phone, laptop, tablet, monitor
    or headphones.
  - Design A's prompt names the same five categories.
  - So expect many empty answers, above all for C. They are scored as failures, as WebMall would score
    them.
- **At most 8 offers.** A final answer holds at most 8 offers (`Final.offers` in `app/scout/verify.py`).
  WebMall's task file shows that 5 of the 67 tasks expect more than 8 offer URLs, so those 5 cannot
  reach completion. Only the answer counts were looked at, not the answers themselves.
- **Time and steps.** The scout has a 120 s buyer window and at most 7 turns (design A). WebMall's agents
  had 50 steps, which took 128-381 s on average.
- **No solution page.** WebMall's agents type URLs into a page. The scout's answer is its checked offers,
  turned into a URL set by the rule fixed above.
- **The Lebanese framing.** The prompts talk about Lebanese shops and listed prices before VAT and
  delivery. The model sees the four WebMall shops as its directory.
- **One run, one model.** WebMall reports one run per configuration. So will we, with Sol 6.2.
- **Shared tasks.** The WebMall tasks have been public since 2025, so any model may have seen them. Our
  developers have not tuned anything on them.

### Requirements

| Item | Value | Source |
|---|---|---|
| Data download | 3.63 GB: four WordPress archives (847, 1,145, 850 and 688 MB) and four MariaDB archives (22, 27, 26 and 26 MB) | HTTP HEAD on `data.dws.informatik.uni-mannheim.de/webmall/backup/`, 29 Nov 2026 |
| Images | about 1.0 GB compressed: Elasticsearch 8.10.2 (651 MB), bitnami/wordpress (185 MB), bitnami/mariadb (114 MB), nginx (64 MB), busybox | Docker Hub tag metadata, amd64, 29 Nov 2026 |
| Containers | 10: 4 WordPress, 4 MariaDB, 1 Elasticsearch (512 MB heap), 1 nginx front page | `docker_all/docker-compose.yml` |
| Disk | about 10-12 GB free at peak; about 3.6 GB comes back once the archives are deleted after restore | estimate: archives + restored volumes (images in the uploads barely compress) + unpacked images |
| RAM | "at least 4GB" for the containers (WebMall README); 8 GB host minimum, 16 GB comfortable | README; estimate |
| Ports | 8081-8084 (shops), 8085 (front page in `.env.example`), 9200 (Elasticsearch); plain http on localhost | `.env.example`, compose file |
| OS | Linux shell scripts; Windows users are pointed to WSL | WebMall site |
| Task file | `task_sets.json` (Apache 2.0), about 200 KB, from WebMall's BrowserGym fork | GitHub |

**Ahmad's laptop** (checked on 29 November 2026):
- It has Docker Desktop and WSL 2 Ubuntu, 7.7 GB RAM and 20 GB free on C:.
- That is workable but tight. WSL's default memory limit (half the RAM, about 3.9 GB) is below WebMall's
  4 GB. Raise it to about 5 GB in `%UserProfile%\.wslconfig` and close other programs, or use a bigger
  machine.
- The paid part also needs the ledger settings and the OpenRouter key, which are set up on Hasan's PC.

### Cost and time estimate

- **Model spend:** Sol 6.2 at medium effort cost about USD 0.13 per design A run and USD 0.03 per design C
  run in #272. The #289 smoke tests gave USD 0.07-0.13 (A) and USD 0.05-0.06 (C).
  - For 67 tasks that is USD 6.7-12.7, most likely about USD 9-10, plus about USD 0.4 for the smoke test.
  - Out-of-scope answers end early, so they cost less.
  - Have at least USD 15 of credit, so that "insufficient credits" cannot stop the run halfway.
  - The ledger caps each run at USD 1, 40 calls and 120 s.
- **Shop reads:** free, all local.
- **Time:**
  - download: 20-60 min, depending on the line;
  - restore and checks: 30 min;
  - 134 runs at about 45-60 s each plus 10 s gaps: 2-2.5 h;
  - scoring and write-up: 1 h.

  That is about one working day, as Hasan estimated on 29 November.

### Runbook (after approval)

Don't run this during the #289 evaluation lock. First check that
`python -m app.scout.catalog_store eval-lock status` exits 0. The run uses the same ledger and the same
credits as #289.

1. **Get WebMall (in WSL Ubuntu), outside the TechScout repository:**
   ```bash
   git clone https://github.com/wbsg-uni-mannheim/WebMall.git ~/webmall && cd ~/webmall
   cp .env.example .env
   ```
   On an Intel or AMD machine, delete `-XX:UseSVE=0` from both Java option lines in
   `docker_all/docker-compose.yml`.
2. **Restore and start the shops.** This downloads 3.63 GB and pulls the images:
   ```bash
   cd docker_all && bash ./restore_all_and_deploy_local.sh
   ```
   Open `http://localhost:8081` to `8084` in a browser. If the URL fix ran before the containers were
   ready, run the four `fix_urls_deploy.sh` lines from the script again.
3. **Probe from the TechScout repository** (PowerShell, free):
   ```powershell
   .venv/Scripts/python.exe -m eval.webmall.run probe
   ```
   Every row must show `"ok": true`. If not, apply the robots.txt or search fix above and record it in
   this file.
4. **Get the task file.** Do not open it, because it contains the answers. Record its hash:
   ```powershell
   curl.exe -L --create-dirs -o var/webmall/task_sets.json https://raw.githubusercontent.com/wbsg-uni-mannheim/BrowserGym/main/browsergym/webmall/src/browsergym/webmall/task_sets.json
   Get-FileHash var/webmall/task_sets.json
   .venv/Scripts/python.exe -m eval.webmall.run plan --tasks var/webmall/task_sets.json
   ```
   `plan` should report 134 runs over 67 tasks, with 24 tasks not attempted.
5. **Smoke test, about USD 0.4.** Load the ledger settings first (`Use-TechScoutLive.ps1`), and use a
   separate folder so these runs are never scored:
   ```powershell
   $env:TECHSCOUT_INFERENCE_CONFIG = 'var/inference-sol62.json'
   .venv/Scripts/python.exe -m eval.webmall.run run --tasks var/webmall/task_sets.json --out var/webmall-smoke --ids Webmall_Find_Specific_Product_Task1 Webmall_Find_Cheapest_Offer_Task1
   ```
6. **Full run, 2-2.5 h.** Keep the machine awake. Re-running the same command resumes; a finished run is
   never repeated:
   ```powershell
   .venv/Scripts/python.exe -m eval.webmall.run run --tasks var/webmall/task_sets.json --out var/webmall 2>&1 | Tee-Object -FilePath var/webmall/console.log
   ```
7. **Score, only after all 134 reports exist:**
   ```powershell
   .venv/Scripts/python.exe -m eval.webmall.run score --tasks var/webmall/task_sets.json --out var/webmall
   .venv/Scripts/python.exe -m eval.webmall.run score --tasks var/webmall/task_sets.json --out var/webmall --rule best
   .venv/Scripts/python.exe -m eval.webmall.run score --tasks var/webmall/task_sets.json --out var/webmall --rule listed
   ```
8. **Record.** Copy `rows.jsonl` and the `score-*.json` files into `eval/webmall/results/`. Fill in the
   results table below with the failures and the setup changes made in steps 2-3, and update #312.
9. **Clean up:** `docker compose --env-file ../.env down -v` in `~/webmall/docker_all`, then delete the
   `backup/` folder (3.6 GB).

### Results

Not yet run. Cells are completion rate / F1 in %. TechScout covers the in-scope tasks only.

| Task group | TechScout A | TechScout C | GPT-5.4 AX-Tree | GPT-5.4 AX-Tree + Memory | Qwen 3.6 Plus AX-Tree + Memory |
|---|---|---|---|---|---|
| Specific Product Search (23) | - | - | 69.32 / 84.78 | 65.15 / 76.60 | 68.94 / 77.84 |
| Cheapest Product Search (26) | - | - | 54.44 / 65.44 | 63.33 / 68.32 | 54.44 / 62.37 |
| Vague Product Search (18 of 19) | - | - | 64.44 / 85.13 | 54.72 / 77.38 | 43.89 / 59.33 |

### Notes for Hasan's track

The run needs no change to Hasan's files. Three points are noted for his decision:

1. **An explicit evaluation option in SafeWeb (optional).** The bridge uses SafeWeb's `transport` and
   `resolver` arguments, which exist for tests. A named option would make the exception visible in
   `web.py` itself. For example, `SafeWeb(local_routes={'webmall-1.test': 'http://127.0.0.1:8081'})`,
   accepting only `.test` hosts mapped to loopback origins and logging each use. It is not needed for
   this run.
2. **Five-category scope in the prompts (not proposed).** The prompts in `app/scout/agent.py` and
   `app/scout/pipeline.py` keep the scout to five categories, and that will cost WebMall tasks. Widening
   it just for WebMall would test a different system, so this page reports it as a setup difference
   instead.
3. **The 8-offer limit (not proposed).** `Final.offers` (`max_length=8`, `app/scout/verify.py`) caps "find
   all offers" answers. It is reported, not changed.

## Caveat: these numbers are not directly comparable

Each benchmark uses different shops, tasks, agents and graders:

- WebMall uses exact URL-set matching on four synthetic shops.
- ShoppingBench uses rule checks in a sandbox.
- ShoppingComp uses expert lists and an LLM judge on the open web.
- DeepShop uses a GPT-4o judge on live sites.
- CARTBench uses a rubric judge with fixed product records.

Our #272 and #289 results are rubric verdicts (PASS, PARTIAL, FAIL, misleading) by independent graders
on live Lebanese shops. They are not completion rates. Even the planned WebMall run differs from the
published baselines in agent type, time limit, product scope, answer format and model.

So use the published figures to show what kind of task is hard for current agents, and where TechScout
is built differently: it reads shop data instead of browsing, and code checks every claim. Do not use
them for a league table.
