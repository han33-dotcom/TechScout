# TechScout

**A shopping assistant that finds electronics at Lebanese shops, and checks every price before it shows one.**

[![CI](https://github.com/han33-dotcom/TechScout/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/han33-dotcom/TechScout/actions/workflows/ci.yml)

Say what you want in English, Arabic or Arabizi. TechScout searches a catalogue of local shops, opens their product
pages and answers with a few offers, each with the shop's price and a link to the listing.

![A buyer asks for noise-cancelling headphones under $150. TechScout answers with three offers and their shop prices.](docs/img/readme/first-answer.png)

*A real conversation recorded on 5 December 2026, shown in the product's own page. Prices are from that day.*

## The problem

Lebanon has no price comparison service that covers its electronics shops, so buyers check them one by one. In our
catalogue of 47 shops, 438 products were sold by two or more, and for 66% of those the cheapest shop was not one of the
three largest. The cheapest listing is also often a trap: a different storage size, a used unit or an old price.

Asking a general AI assistant doesn't solve this. In our final test, GPT and Claude models made a wrong claim on 8 to 20
of 30 requests.

## How it works

**The model proposes; code decides what is true.** The model runs the conversation, searches and drafts an answer. Code
then checks the draft against the shop pages opened in that same turn.

```mermaid
flowchart LR
    buyer(["Buyer's message"]) --> model["Model<br/>keeps the buyer's list,<br/>searches, opens pages,<br/>drafts an answer"]
    model <--> data["Shop catalogue<br/>and live shop pages"]
    model --> check{"Code checks<br/>the draft"}
    check -->|"passes"| cards(["Offers with<br/>price and link"])
    check -->|"problem found:<br/>fix it (3 tries)"| model
    check -->|"still wrong"| drop["Drop the offer"] --> cards
```

- **Prices** must match the shop's page within 1%, and stay under the buyer's stated maximum.
- **Quotes** must really be on the page. "New" and "in stock" need evidence there too.
- **Unknown is said out loud.** If a shop doesn't state the condition, the card says so.
- **Money is guarded.** Every paid model call is reserved in a spending ledger first, with limits per conversation and
  per day. If the ledger can't be reached, the call isn't made.
- **Shops are read politely:** their `robots.txt`, a slow pace and a request limit for each shop.

Buyers can change their mind. Here the buyer rules out a brand, then lowers the budget:

![The buyer says "Not JBL please", then lowers the maximum to $120. The answers follow both changes.](docs/img/readme/follow-up.png)

And this is one of the offline tests, where a shop's page has lost its price but the model still claims one
(output shortened, run on the first engine):

```text
$ python eval/reproduce.py --failure
Failure Matrix row F5: shop page changed, no price on it; the model claims USD 45.00
offers shown: 0
warnings: The model summary mentioned amounts that were not verified: USD 45.00
buyer sees:
  No suitable offer could be confirmed at the shops checked.
```

## Results

We compared the final engine with five other assistants on 30 new requests, kept sealed until the run. Two AI graders
scored the answers without knowing which assistant wrote them, with a third as tie-break.

| Assistant | Safe answers | Complete answers | Requests with a wrong claim |
| --- | ---: | ---: | ---: |
| **TechScout** | **28 of 30** | **15 of 30** | **1** |
| GPT-6.2 Sol, the same model on its own | 20 | 7 | 8 |
| GPT-6.1 Terra | 17 | 5 | 13 |
| GPT-6 Luna | 17 | 7 | 13 |
| Claude Fable 5.2 | 9 | 1 | 20 |
| LebTech Volt, a local shopping assistant | 5 | 3 | 1 |

*Safe* means the right product, within budget, in the right condition, at the page's price and with a working link.
*Complete* also means that nothing the buyer asked for was missing. LebTech's site returned errors on 22 of the 30
requests, so its row says little about its quality.

**What didn't work, and what we can't claim:**

- **More complete answers aren't proven.** TechScout is clearly safer than the same model on its own. On complete
  answers, the difference could be luck.
- **Our first engine missed its own bar.** Scout passed 17 of 20 new requests against 3 for the best alternative, but we
  had said in advance that it must give no misleading answer, and it gave one. Later it could not be shown to beat
  ChatGPT or Claude. Studying those failures led to the final engine.
- **The exact variant isn't checked by code** in the final engine, so buyers should still open the link.
- **The samples are small**, and prices change daily.

Read more: [final report](docs/report.md) · [all evaluations](acceptance/scout/README.md) ·
[how the design changed](docs/design-history.md)

## What's inside

| Folder | What it holds |
| --- | --- |
| [`app/agentic`](app/agentic/README.md) | The final engine: the model's loop, its tools and the checker |
| [`app/scout`](app/scout) | The web page, shop reader, catalogue, shop admission and the first engine |
| `app` (other files), [`migrations`](migrations) | Spending ledger, model calls and storage |
| [`tests`](tests) | About 2,600 offline tests on made-up shops |
| [`acceptance`](acceptance/scout/README.md), [`eval`](eval/README.md) | Evaluation requests, records and grades, and the scripts behind them |
| [`docs`](docs/README.md) | Design, security, failure handling and [how it was deployed](docs/deployment.md) |

**Built with** Python, FastAPI, Pydantic, SQLAlchemy, Postgres, Docker, AWS, GitHub Actions and a Cloudflare Worker.
The page is plain HTML and JavaScript.

## Run the tests

You need Python 3.11, and no keys or accounts:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests     # about 10 minutes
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
