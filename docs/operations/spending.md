# Spending: the shared ledger and the model calls

Every paid model call, paid search and catalogue page read had to be booked in one shared ledger before it was sent. If the
ledger couldn't be reached, or a limit was used up, nothing was sent. The code is
[`ledger.py`](../../app/spending/ledger.py). TechScout is shut down, so this page describes how it worked.

## Why a ledger

Three people, their laptops, the hosted page and several scheduled jobs all spent from one budget. A limit inside each
program would not have helped: two programs can each stay under their own limit and still overspend together. So one
Postgres database held the budget for all of them.

## One paid call, step by step

1. **Reserve.** The program asks for the most the call could cost. The ledger checks every limit that applies and holds the
   whole amount, in one locked transaction, so two programs can't both take the last dollar.
2. **Mark as sent,** just before the request goes out. Only a call that was never sent can be released for free.
3. **Settle.** When the real cost is known, the difference is given back.
4. **If the cost is unknown** (a timeout, a crash, a lost reply), the whole hold stays spent. The ledger would rather stop
   too early than too late.
5. **If a call costs more than its hold,** the ledger records it and blocks all further spending until a person looks.

Amounts are exact decimals, never floats, and an unknown cost is never counted as zero.

**What it cost us.** The cautious rule has a price. While we prepared the final evaluation, the ledger counted about USD 50
of holds for work that really cost at most USD 22.51. It then refused a call, and on 4 December the project's limit was
raised from USD 500 to USD 700
([decision log](../decisions.md)).

## The limits

| What | Limit |
| --- | --- |
| The whole project | USD 700; background jobs can't use the last dollar |
| Repair agent and other maintenance | USD 3 and 30 paid calls a day; USD 0.50 for one repair |
| Shop discovery | USD 1 and 100 searches a week, and 600 page reads |
| Nightly catalogue | Page reads only, never paid; the daily cap is worked out from the shops' own ceilings |
| First reads of new shops | 40,000 page reads a week |
| One shop, over all catalogue and background jobs | 45 requests a minute, 2 at once |

The page added its own limits on top, in [`chat.py`](../../app/web/chat.py): USD 1.50 and 30 messages for a conversation, and
USD 5 a day by default.

**One gap:** the shop pages the engine opened while answering a buyer were not booked in the ledger. They had their own
limits in the [page reader](../../app/reading/safe_web.py).

## Calling a model

Models were called through OpenRouter, which can pass one request to many companies. That is handy, but it can change the
price, the model or who sees the data without notice. So each request was pinned:

- **One model, one provider, no silent fallback.** Providers that keep data for training were refused.
- **The repair agent and the evaluation's graders** used one shared client, [`openrouter.py`](../../app/spending/openrouter.py).
  It is off unless a settings file turns it on, and it needs known prices before it sends anything. If another model
  answers, the reply is thrown away and its cost still counted.
- **The engine** sent its own pinned requests ([`turns.py`](../../app/engine/turns.py)) and held the cost of each one in the
  same ledger.
- **The key** was read from the environment, sent only to OpenRouter's own addresses, and never written to a log or a
  ledger record.

## During an evaluation

A lock in the catalogue database froze the data being tested. While it was on, no catalogue refresh or publish could run
and the shop list could not change ([`store.py`](../../app/catalogue/store.py), `eval-lock`).

## More detail

The full manuals are at the `v1.0-course` tag:
[shared ledger](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/shared-accounting.md) and
[OpenRouter settings](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/openrouter.md). They use the older
file names.
