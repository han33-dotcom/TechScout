# Test 4: how it was done

## Fixed before the test

- **The 35 questions** were sealed: only their fingerprint was published before the run
  ([file](data/manifest.json)). They were kept from those who were changing Scout.
- **The rules** for running, grading and what we could claim ([original](data/notes/PROTOCOL.md)). They were changed nine
  times, each time with a date and a reason. The first seven changes came before Scout ran.
- **What a right answer needed,** for each question.

## The questions

| | Single questions | Conversations |
| --- | ---: | ---: |
| How many | 20 | 15, of five messages |
| English / Arabic / Arabizi | 12 / 4 / 4 | 9 / 3 / 3 |
| Can be answered | 16 | 13 |
| Nothing fits, or it doesn't exist | 3 | 1 |
| Outside what Scout covers | 1 | 1 |

An AI assistant wrote them, without looking at any shop or at Scout. Hasan checked the Arabic and Arabizi ones and changed
none.

## Who answered, and how

| Assistant | Model | How it was used |
| --- | --- | --- |
| **Scout** | GPT-6.2 Sol, medium effort | Our first engine, on Hasan's computer |
| **ChatGPT** | GPT-6.2 Astra, high effort | In Codex, with web search |
| **Claude** | Claude Fable 5.2, high effort | In Claude Code, with web search |
| **Same model on its own** | GPT-6.2 Sol, medium effort | With web search and one line of instructions |

- **The buyer was a script.** It sent everyone the same messages by the same rules, and answered questions from a fixed list.
- **Each question started fresh,** with no memory of earlier ones.
- **ChatGPT and Claude** answered on 2-3 December, and Scout and the same model on its own on 4 December.

## How it was graded

- **Each link was opened** by our reader, usually within an hour of the reply, so that graders could compare the answer with the page.
- **Two AI graders** (Gemini 4 Carbon and Grok 4.7) graded each answer without knowing who wrote it. **A third** (Qwen4 Max)
  decided when they disagreed. None is made by OpenAI or Anthropic, because their models were being tested.
- Their [instructions](../grading-guides/rubric-comparison.md) were fixed before.
- Before the tie-break, the two agreed on 80% of the grades.

## What didn't go to plan

- **Many pages couldn't be opened** by our reader. So every result is given both ways, a rule we added before any grading.
- **Money ran short.** The answers of two more assistants (ChatGPT and Claude at their default settings) and all repeated answers
  were collected but never graded.
- **11 answers have no final grade,** because the graders kept running out of time. Eight are Claude's, whose conversations
  were the longest. That can make its numbers better or worse than they should be.
- **Scout ran a day and a half later** than ChatGPT and Claude, and had been changed in between. The changes came from other,
  made-up questions.
- **A check by a person was prepared but never done.**

## What it cost

| | USD |
| --- | ---: |
| Everything booked before grading: the runs, and two other checks under the same limit | 31.30 |
| Grading | 22.51 at most |

ChatGPT and Claude ran on paid plans, so their cost isn't included.

## The original notes

These are the original documents: the [rules](data/notes/PROTOCOL.md) with every change, and the
[grading report](data/grades/README.md).

[Summary](README.md) · [Results](results.md) · [Questions](questions.md)
