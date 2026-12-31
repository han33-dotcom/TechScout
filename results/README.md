# Results: what was tested, and what came out

Everything asked, answered and graded while building TechScout, a shopping assistant for electronics in Lebanon.

**The quickest way in: [the 30 final questions](5-final-evaluation/questions/README.md).** Open any question to see what the
buyer asked, what six assistants answered, and why each got its grade.

## In five answers

| Question | Short answer |
| --- | --- |
| **What was tested?** | Can an assistant find the right product in a Lebanese shop, within the budget, without saying anything false? |
| **Against whom?** | GPT and Claude models with web search, ChatGPT and Claude, two Lebanese comparison sites with their own assistants (LebTech and One Souq), and a simple search with no AI model |
| **On what?** | Questions a buyer in Lebanon would ask about phones, laptops, tablets, monitors and headphones, in English, Arabic and Arabizi: single questions and five-message conversations |
| **How was it graded?** | From the second test on, two AI graders checked each answer against the shops' pages without knowing who wrote it, and a third decided when they disagreed. Their [instructions](grading-guides/README.md) are here |
| **What came out?** | On the final 30 questions, TechScout was safe on 28, more often than each of the other five. It wasn't shown to give *more complete* answers than the same model on its own |

**Safe** means no wrong claim and none of the buyer's limits broken, or an honest "I found nothing". A safe answer
can still leave something out, or say something that no page proves. **Complete** means the buyer also got everything they
asked for.

## The five tests, in order

Each one led to the next. They all have the same pages: a one-page summary, the results, the questions with every grade, the
method, and `data` for everything raw.

| | Question it answered | Result | What we did next |
| --- | --- | --- | --- |
| [**1. Choosing a design**](1-choosing-a-design/README.md)<br>28-29 November | Which of three designs works best? | The one where the model decides each step: 16 of 20 complete, against 11 and 5 | Kept the best two |
| [**2. The first engine's test**](2-first-engine-test/README.md)<br>30 November | Does it work on new questions, and is it better than what buyers use today? | 17 of 20 complete, against 3 or fewer for everyone else. But one answer was misleading, and our own rule allowed none | Fixed what the test found |
| [**3. Cost and speed**](3-cost-and-speed/README.md)<br>30 November to 1 December | What does an answer cost, and is more time worth it? | About USD 0.10 for each complete answer. More time didn't clearly help | Kept a limit of two minutes |
| [**4. Against ChatGPT and Claude**](4-against-chatgpt-and-claude/README.md)<br>3-4 December | Is it better than general assistants, and than its own model used alone? | **No.** The test couldn't tell them apart, and our own rules had caused most of our mistakes | Built a new engine |
| [**5. The final evaluation**](5-final-evaluation/README.md)<br>5 December | Is the new engine better? | Safe on 28 of 30 questions, against 21 for the same model alone and 17 or fewer for the others | Used it as the final version |

## What else is here

| Where | What it holds |
| --- | --- |
| [`questions`](questions/README.md) | The questions of tests 1 to 3, and what a right answer needed |
| [`grading-guides`](grading-guides/README.md) | The graders' instructions, word for word |
| [Every folder in detail](every-folder.md) | For checking a specific claim: each folder, its result and its status |

**Three things to keep in mind**
- **These are small tests on particular days.** Prices and stock change, and 20 or 30 questions give wide ranges.
- **The graders were AI models.** How often they agreed is given with each result.
- **Older files use working names.** "Scout" is the first engine and "the experiment" is the final one. The
  [glossary](../docs/glossary.md) has the rest.

You can [rebuild every table](../docs/evaluation/reproduce.md) on your own computer, without any keys. The
[report](../docs/evaluation/report.md) says what we conclude from all this.
