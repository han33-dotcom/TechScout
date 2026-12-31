# TechScout

**A shopping assistant that finds electronics at Lebanese shops, and checks every price before it shows one.**

[![CI](https://github.com/han33-dotcom/TechScout/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/han33-dotcom/TechScout/actions/workflows/ci.yml)

Say what you want in English, Arabic or Arabizi. TechScout searches a catalogue of local shops, opens their product
pages and answers with a few offers, each with the shop's price and a link to the listing.

![A buyer asks for noise-cancelling headphones under $150. TechScout answers with three offers and their shop prices.](docs/img/readme/first-answer.png)

*A real conversation recorded on 5 December 2026, shown in the product's own page, where the assistant is still called
Scout, after our first engine. Prices are from that day.*

## The problem

The same product can cost very different amounts from one Lebanese shop to the next, and the cheapest is often a shop
people don't know. In our price study of 47 shops, 438 products were sold by two or more of them, and for 66% of those
the cheapest shop was not one of the three largest. The lowest price can also be a trap: a different storage size, a
used unit or an old price.

Buyers already have some help, and we tested TechScout against it:

- **[LebTech](https://lebtechlb.com)** is the closest competitor. It compares prices across more than 160 Lebanese shops
  and has its own AI assistant, Volt.
- **General AI assistants** can search the web, but the GPT and Claude models we tested made a wrong claim on 7 to 20 of
  30 requests.

TechScout's answer is to check every offer against the shop's own page before the buyer sees it.

## How it works

TechScout's final version is an **agentic engine**: the model decides what to search, which pages to open and what to
recommend. **The model proposes; code decides what is true.** Before anything is shown, code checks the draft against the
shop pages opened for that message.

```mermaid
flowchart TB
    buyer(["Buyer's message"]) --> model["<b>AI model</b><br/>updates the buyer's list,<br/>chooses its next step"]
    model <-->|"find leads"| leads["Our catalogue of 59 shops,<br/>LebTech's public price data,<br/>web search as a last resort"]
    model <-->|"open pages"| pages["The shops' own<br/>product pages"]
    model -->|"draft answer"| check{"<b>Code</b> checks it<br/>against those pages"}
    check -->|"problems found<br/>(up to 3 checks)"| model
    check -->|"passed"| cards(["Offers with price and link"])
    check -->|"still wrong"| drop["Offer dropped"]
```

- **Prices** come from the shop's page. The model's price must be within 1% of it, and then code shows the page's own
  price and compares that with the buyer's maximum.
- **Quotes** must really be on the page. "New" and "in stock" need evidence there too.
- **Unknown is said out loud.** If a shop doesn't state the condition, the card says so.
- **Money is guarded.** Every paid model call is reserved in a spending ledger first, with limits per conversation and
  per day. If the ledger can't be reached, the call isn't made.
- **Shops are read politely:** their `robots.txt`, a slow pace and a request limit for each shop.

Buyers can change their mind. Here the buyer rules out a brand, then lowers the budget:

![The buyer says "Not JBL please", then lowers the maximum to $120. The answers follow both changes.](docs/img/readme/follow-up.png)

Here is the check at work, on a made-up shop. A price list says $300, but the shop's page says $395. The model drafts an
answer with $300, and code sends it back (output shortened):

```text
accepted: false
- pick 1: USD 300 is not a price this page states for the product (within 1%). The page states: USD 395
- message: '$300' is not the price of a pick you checked (or an amount the buyer used); make that
  product a pick or leave the amount out
Fix these and call final_answer again (2 checks left).
```

The buyer only ever sees $395. If the model never corrects it, the offer is dropped.

## Results

On 5 December 2026 we compared TechScout with five other assistants on 30 new requests, kept sealed until the run. Two AI graders
scored the answers without knowing which assistant wrote them, with a third as tie-break.

| Assistant | Safe answers | Complete answers | Requests with a wrong claim |
| --- | ---: | ---: | ---: |
| **TechScout** | **28 of 30** | **15 of 30** | **1** |
| GPT-6.2 Sol, the same model on its own | 21 | 7 | 7 |
| GPT-6.1 Terra | 17 | 5 | 13 |
| GPT-6 Luna | 17 | 7 | 13 |
| Claude Fable 5.2 | 9 | 1 | 20 |
| Volt, LebTech's assistant | 5 | 3 | 1 |

*Safe* means no wrong claim and none of the buyer's limits broken, or an honest "I found nothing". A safe answer can still
leave something out, or say something that no page proves. *Complete* also means that the buyer got everything they asked for.

One grade was corrected on 31 December 2026: a price from GPT-6.2 Sol had been marked wrong although our own rules count it
as right ([what changed](results/5-final-evaluation/data/stage-2/RESULTS.md#correction-31-december-2026)).

**About LebTech:** TechScout did better than Volt here, but read that result with care. Volt returned its own errors and
didn't fully answer 22 of the 30 requests, and TechScout uses LebTech's public price data as one of its sources.

**What didn't work, and what we can't claim:**

- **More complete answers aren't proven.** By the test we fixed before the run, TechScout was safer than all five. On complete
  answers, its lead over the same model on its own could be luck.
- **Our first engine, Scout, missed its own bar.** It passed 17 of 20 new requests against 3 for the best alternative, but we
  had said in advance that it must give no misleading answer, and it gave one. Later it could not be shown to beat
  ChatGPT or Claude. Studying those failures led to the final engine.
- **The exact variant isn't checked by code** in the final engine, so buyers should still open the link.
- **The samples are small**, and prices change daily.

**[See the 30 questions and every answer](results/5-final-evaluation/questions/README.md)** · [all five tests](results/README.md) ·
[final report](docs/evaluation/report.md) ·
[how the design changed](docs/design/history.md)

## What's inside

| Folder | What it holds |
| --- | --- |
| [`app/engine`](app/engine/README.md) | The final engine: the model's loop, its tools and the checker |
| [`app/web`](app/web) | The page, the chat, sign-in and the team console |
| [`app/reading`](app/reading) | Reading shop pages safely, and each shop platform |
| [`app/catalogue`](app/catalogue) | The daily catalogue: refresh, storage, search and repair |
| [`app/shops`](app/shops) | The shop list, and how a shop joins it |
| [`app/spending`](app/spending) | The spending ledger and the model calls it pays for |
| [`tests`](tests) | About 1,480 offline tests on made-up shops, in the same folders as `app` |
| [`results`](results/README.md) | What was asked, answered and graded in every evaluation |
| [`eval`](eval/README.md) | The scripts that ran and graded them |
| [`ops`](ops), [`config`](config) | Scripts for the server and the daily timer, and settings files |
| [`docs`](docs/README.md) | Design, security, failure handling and [how it was deployed](docs/operations/deployment.md) |

**Built with** Python, FastAPI, Pydantic, SQLAlchemy, Postgres, Docker, AWS, GitHub Actions and a Cloudflare Worker.
The page is plain HTML and JavaScript.

## Run the tests

You need Python 3.11, and no keys or accounts:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -t .     # a few minutes
python eval/reproduce.py                 # rebuilds the result tables and compares them with the saved ones
```

Live searches also need a model key, a spending ledger and the shop catalogue, which is a private database
([settings](.env.example)).

## Status

TechScout was a three-person university project, finished in December 2026. It ran as a hosted page for the course and
is now shut down. The version we submitted is at the
[`v1.0-course`](https://github.com/han33-dotcom/TechScout/tree/v1.0-course) tag.

We used AI coding assistants during development; the team directed the work, reviewed it and is responsible for it.

[MIT licence](LICENSE)
