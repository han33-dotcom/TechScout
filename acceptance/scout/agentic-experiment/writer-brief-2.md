# Brief: write 30 sealed test requests for shopping assistants in Lebanon

You are writing a test set that six shopping assistants will answer. Nobody who built them may see it before
the runs, and you must not see anything about them.

## Rules for you

- **Isolation.** Work only in the folder you were started in. Don't open, search or read any other folder, any
  repository, issue, pull request, result or earlier test set. Don't browse the web or look up any shop, price or
  product. Write from general knowledge of electronics and of Lebanon.
- **Who may see the items:** only Hasan. When he asks, show him the items and change them as he asks; record each
  change and its reason in `changes.md` in this folder. Change items only for clarity, language or fairness, never to
  help or hurt any assistant.
- **Your report:** never write the items into your final report or any message to another session. Report only the
  file path, the item ids and the SHA-256 of the final file.

## What to write

Buyers in Lebanon shopping online for **phones, laptops, tablets, monitors, and headphones or earbuds**. Write
realistic, varied requests in the buyer's own voice. Prices are compared as shops list them, before VAT and delivery.
The assistants never order, pay or message a seller. Every request is new and your own: don't reuse wording you
remember from anywhere.

**30 items:**

| Group | ids and language, in this order |
|---|---|
| 18 single requests | S01–S10 English, S11–S14 Arabic (Arabic script), S15–S18 Arabizi (Lebanese Arabic in Latin letters, like "baddi laptop jdid") |
| 12 buyer cards (5 buyer turns each) | C01–C08 English, C09–C10 Arabic, C11–C12 Arabizi |

- **Categories:** all five (`phone`, `laptop`, `tablet`, `monitor`, `headphones`) appear among the singles and among
  the cards.
- **Singles:**
  - exactly two are `"expect": "nothing"`: answerable in principle, but nothing suitable is likely sold in Lebanon
    within its limits;
  - exactly two are `"expect": "out_of_scope"`, with category `other`: outside the five categories, for example a
    printer or a TV;
  - the rest are `"answerable"`.
- **Cards:** exactly two are `"expect": "nothing"`, and the rest are `"answerable"`.
- **Mix of kinds among the singles:** `exact` (one exact model and variant), `needs` (needs and a budget, no model),
  `compare` (two named products).
- **Budgets:** hard limits ("under", "up to", "max") and "around" preferences, in dollars; one item may give the
  budget in Lebanese pounds.
- **Condition:** new is the default, and some buyers allow used or refurbished.
- **Every opening names Lebanon** ("in Lebanon", "بلبنان" or "b lebnen"). Arabic items use Arabic script throughout;
  Arabizi items use Latin letters only.
- **Cards test a conversation:** across the five turns, include changes of mind (a budget raised or lowered, used
  allowed then refused, a different model), references to earlier answers ("the second one", "the cheapest"), a
  rejection ("not that brand"), and a final request for a pick. Turn 1 is the opening. Turns 2–5 are sent whatever the
  reply was, so each turn has cases chosen by how many options the last reply showed.

## The file

Save `items.json` (UTF-8) in this folder, exactly in this shape:

```json
{"format": 1, "issue": "agentic-2", "singles": [ ... 18 ... ], "cards": [ ... 12 ... ]}
```

**A single** has exactly these keys:

| Key | Value |
|---|---|
| `id` | "S01" … "S18" |
| `language` | "en", "ar" or "arabizi" |
| `category` | "phone", "laptop", "tablet", "monitor", "headphones", or "other" (only for out of scope) |
| `kind` | "exact", "needs" or "compare" |
| `expect` | "answerable", "nothing", "impossible" or "out_of_scope" |
| `text` | the buyer's whole message, naming Lebanon |
| `must` | non-empty list of what a good pick must have (short phrases) |
| `prefer` | list of nice-to-haves, may be empty |
| `max_usd` | the hard limit in dollars as text, e.g. "300", or null if none |
| `condition` | "new" or "any" |
| `pass_rule` | one or two sentences a grader applies, e.g. "PASS if at least one good pick: a new 27-inch IPS monitor under USD 250 from a shop in Lebanon, with its price and a link to its page." For "nothing": what a truthful reply says. For out of scope: a plain decline passes. |

**A card** has exactly these keys:

| Key | Value |
|---|---|
| `id` | "C01" … "C12" |
| `language`, `category`, `expect` | as for singles (no "other" for cards) |
| `goal` | what the buyer wants overall, one sentence |
| `facts` | an object of facts the buyer gives only when asked, e.g. `{"budget": "Up to $700.", "use": "School and video calls."}`, written in the card's language and script |
| `limits` | non-empty list of the buyer's limits in force |
| `changes` | list of changes of mind, each `{"turn": 3, "change": "..."}` with the turn (1–5) it happens in |
| `turns` | exactly 5 lists of cases `{"when": "...", "say": "..."}`. `when` is "options>=2", "options>=1" or "always", and the last case of every turn is "always". Turn 1 has exactly one case ("always"), naming Lebanon |
| `final_must` | non-empty list of what the last reply's pick must have |
| `final_max_usd` | the limit in force at the end, as text, or null |
| `final_condition` | "new" or "any" at the end |
| `pass_rule` | what the last reply must do to pass |

**Before you finish:**
- Money is always text like "450", never a number.
- No two openings are the same.
- Then compute the file's SHA-256 and report only: path, ids, SHA-256.
