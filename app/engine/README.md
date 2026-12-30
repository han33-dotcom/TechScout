# The Agentic engine

This is the engine behind the TechScout chat. It takes one message from a buyer and returns one reply. An AI model runs
the turn: it decides what to search, which shop pages to open and what to recommend. Code then checks what the model
wrote, and nothing reaches the buyer until that check is done.

| File | What it does |
| --- | --- |
| [`agent.py`](agent.py) | Runs the turn: the instructions to the model, its tools and the limits |
| [`verify.py`](verify.py) | Checks the draft against the shop pages and writes the final reply |
| [`listing.py`](listing.py) | Keeps the buyer's list: product, budget, condition, needs and rejected products |
| [`lebtech.py`](lebtech.py) | Asks [LebTech](https://lebtechlb.com)'s public service where a product is sold |

The page connects to it through [`engine/turns.py`](turns.py), which adds the spending ledger and draws
the offer cards. Reading shop pages comes from [`app/reading`](../reading) and searching the catalogue from [`app/catalogue`](../catalogue).

## One turn

1. The model gets the buyer's message, their list and the offers already shown.
2. It calls tools, several at once if it likes, until it is ready to answer.
3. It sends a draft: a message, the offers it recommends, near misses and an optional question.
4. Code checks the draft. If something is wrong, the model gets the exact problems and tries again.
5. After the third check, any offer that still fails is dropped, and a message that still fails is replaced with a plain
   one.

## The model's tools

| Tool | What it does |
| --- | --- |
| `update_list` | Changes the buyer's list, or undoes a change. It must quote the buyer's own words |
| `search_catalogue` | Searches our own catalogue of reviewed Lebanese shops |
| `search_lebtech`, `get_product_prices`, `cheapest_in_category`, `price_history` | Search LebTech's public price data |
| `web_search` | Searches the web, as a last resort |
| `open_page`, `open_pages` | Open one shop page, or up to six at once |
| `compare` | Puts offers side by side |
| `final_answer` | Sends the draft to be checked |

Search results are only leads. An offer can be shown only if the shop's own page was opened during the same turn.

## What code checks

- **Price:** it must be within 1% of a price on the page. The buyer then sees the page's own price.
- **Budget:** the page's price can't be over the buyer's maximum.
- **Quotes:** every quote must really be on that page.
- **Stock and condition:** "in stock" and "new" need evidence on the page, in text a visitor can see for stock. A used, refurbished or open-box item is
  recommended only if the buyer accepts one.
- **Rejected products:** something the buyer turned down isn't recommended again.
- **Shops:** a shop outside our reviewed list is never the recommendation. It can appear as a labelled near miss.
- **The message:** dollar amounts, specs, links, "new" and "cheapest" must match the checked offers and pages. It can't
  mention VAT; code labels each price from its page.

## Limits for one message

| | |
| --- | --- |
| Time | 120 seconds; at 75 the model must answer with what it has |
| Tool calls | 20, including at most 2 web searches and 6 LebTech calls |
| Checks | 3 |
| Spending | No new tool calls once about USD 0.80 is used |

## What it can't do

- **It doesn't confirm the exact variant.** Code checks that a price is on the page, not that it belongs to the storage
  size or colour the buyer asked for. The buyer should open the link before buying.
- **"Cheapest" means the cheapest offer it checked,** not the cheapest
  in Lebanon. The model is told to say so, but code can't catch every wording that claims more.
- **Prices are the shops' listed prices.** Delivery isn't checked, and VAT is mentioned only when the page says it's
  included.

## Why

Our first engine, Scout, wrapped the model in rules about what it could do: one action per message, fixed questions and a
confirmation before relaxing a limit. We compared it with the same model using only web search. Scout gave safer answers
in longer conversations (12 of 15 against 9 of 15) but worse ones to single questions (11 of 18 against 18 of 20), and
its failures traced back to those rules. This engine lets the model work freely and checks the result instead.

More: [design](../../docs/design/model-and-code.md) · [design history](../../docs/design/history.md) ·
[evaluation](../../acceptance/scout/agentic-experiment/stage-2/RESULTS.md) ·
[security](../../docs/design/security.md) · [tool details](../../docs/design/tools.md)
