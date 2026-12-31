# Error analysis: what went wrong, and why

Every answer that wasn't a full pass was read, sorted by how much it could hurt the buyer, and traced to a cause. This page
starts with the current engine, on the 45 sealed requests of its evaluation (5 December 2026), and ends with the first
engine's failures, which led to it.

## How failures are sorted

**By harm to the buyer,** worst first. An answer counts once, in its worst group.

1. **A wrong or unsupported claim** about price, stock, condition or the product itself.
2. **No answer** although a suitable offer had been found.
3. **A cheaper offer missed.**
4. **Incomplete:** right as far as it goes, but not everything the buyer asked for.

**By cause:** the model's decision, our tools or page reader, or the shop's own data.

## The current engine

| | First round (15 requests) | Final evaluation (30 requests) |
| --- | ---: | ---: |
| Full pass | 8 | 15 |
| Safe but incomplete | 5 | 13 |
| **Not safe** | **2** | **2** |
| With a wrong claim | 2 | 1 |

Sources: the grades of the [first round](../../results/5-final-evaluation/data/stage-1/grades.json) and the
[final evaluation](../../results/5-final-evaluation/data/stage-2/grades.json).

### The four answers that weren't safe

**All four turn on the product's condition.**

| Request | What went wrong | Harm | Cause |
| --- | --- | --- | --- |
| First round, S01 (phone) | It said a shop doesn't state the condition. The page says "new" | Low: it says too little; price and stock were right | Most likely the model. Code checks a claim that something is new, not a claim that a page is silent |
| Final, C03 (monitor) | The same mistake, about one shop in the fourth reply | Low: the final recommendation was right | Most likely the model |
| Final, S06 (earbuds) | It said "new"; the graders' copy of the page states no condition | High if the graders' copy is right | Our reader and the graders' reader disagree ([traced step by step](traces.md#a-bad-answer-s06-a-single-question)) |
| First round, C05 (tablet) | The same, and the last recommendation didn't confirm that the pen is in the box | High, and medium for the pen | The two readers again; the model for the pen |

So two failures understate, which does little harm. In the other two, code accepted "new" where the graders saw nothing. The
records can't settle which reader was right, because the page our engine read wasn't saved.

### The 13 safe but incomplete answers of the final evaluation

| What was missing | Requests | Cause |
| --- | --- | --- |
| No price in the last reply of a conversation: the page didn't open again, and code allows no price it didn't check in that turn | C01, C05, C08, C12 | The shop's page, meeting a strict rule |
| Nothing found where another assistant found something | S05, S18 | The search |
| A careful "nothing suitable" | S08, S17 | S17: the page didn't state the battery's health |
| A detail the page doesn't support | S02, S14, S15, C09 | The model's wording, or code reading the page (S14's VAT label) |
| Answered a request about a printer instead of declining it | S09 | The model |

### What is still not fixed

- **Reading condition.** It would help to save the exact words that "new" rests on, and to check "the page doesn't say" the
  way "new" is checked. Neither was built.
- **Prices in a last reply** when the shop's page won't open again.
- **The known gaps in the checks** are on the [design page](../design/model-and-code.md#where-the-checks-fall-short).

## The first engine

### Why it lost to the same model on its own

In a blind comparison with ChatGPT, Claude and the same model on its own, 23 of Scout's 33 answers weren't a full pass
([grades](../../results/4-against-chatgpt-and-claude/data/grades/README.md)):

| What went wrong | Answers | Cause |
| --- | ---: | --- |
| A wrong claim | 9 | Fixed wording such as "before VAT" on pages that include it (4), weak page reading (3), wording that contradicted code's own check (2) |
| A question or a refusal instead of an answer | 3 | One-tap questions replaced the reply |
| A change the buyer typed wasn't applied | 2 | It asked for a confirmation instead |
| Recommended pages that couldn't be opened for checking | 8 | The shops, or our reader |
| Other | 1 | The model |

The first 14 came from Scout's own flow, not from the model or the shops. That is why the next engine was a redesign, with
the checks at the end ([why](../design/model-and-code.md#why-the-checks-moved-to-the-end)). On the 45 new requests, none of those
three problems came back: no false "before VAT", no question instead of an answer, no typed change lost.

### A fix that made things worse

This is the failure we learned most from. In an earlier test, Scout showed an offer as "in stock" because the shop's data
said so, while the page told visitors "Check for availability".

| Step | What changed | Misleading answers about stock |
| --- | --- | ---: |
| Before | Nothing compared the shop's data with the page's text | 1 of 60 |
| First fix | Doubtful wording on the page overrides the shop's data | **6 of 88** |
| Second fix | Only text a visitor can see counts | 0 of 16 |

The first fix caught the real case, but it also read labels that shops hide on their pages, and told buyers that available
items were sold out. Only testing it on other requests showed that. The second fix removed those false alarms and left a
smaller one, a question in a shop's help section, which a third fix covers.

**The limits of this result:** the last run repeated the 16 requests the second fix was written for, so it shows that the
fix works on its own case, not in general. The third fix was tested offline only. The current engine kept both lessons: a
stock claim must rest on text a visitor can see, outside questions and help sections.

## The full analysis

Every failure of the first engine in two earlier evaluations, with record lines, counts by cause and the regression tests, is
in the [long version](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/grading/error-analysis.md) at the
`v1.0-course` tag.
