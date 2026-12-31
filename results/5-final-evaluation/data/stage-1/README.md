> **Evidence index:** Agentic engine evaluation, stage 1 · status: **supporting** · [all evaluations](../../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Agentic experiment, stage 1: how the run is carried out

How [Amendment 6](../notes/PROTOCOL.md) is put into practice. Nothing here changes a rule. Written on 5 Dec 2026 before any
stage 1 run and before any stage 1 answer exists.

## The six arms

| Arm | Runner | Settings |
|---|---|---|
| `agentic` | `experiments.agentic.run`, one folder per item | Code unchanged since `c900517` (only its README changed); `openai/gpt-6.2-sol` medium; catalogue run `20261204T011819Z-f46b27`, as in development and the quick check |
| `claude_strongest` | `eval.cli_runs_613 --sha256` | Claude Code, `claude-fable-5-2`, high; the #613 isolation and homes (`C:\compare613`) |
| `codex_sol` | as above | Codex, `gpt-6.2-sol`, high |
| `codex_terra` | as above | Codex, `gpt-6.1-terra`, high |
| `codex_luna` | as above | Codex, `gpt-6-luna`, high |
| `lebtech` | as above, sender `eval/lebtech_chat.py` | LebTech's Volt advisor on lebtechlb.com, signed out, default mode ("Market options") |

All arms get the same scripted buyer (`cli_runs_613.judge`), 10 minutes per message for the apps and LebTech, 120 s
for the experiment (its own frozen limit), and one resend after an error or an empty reply.

## LebTech is typed by code, not by a person

Amendment 6 says LebTech is run "in the browser". A person or this session typing the lines would read the sealed
items, so code does it: one headless Chromium page per item, opened fresh, kept open across its turns.

- **What is clicked:** only the advisor's button and Send. Suggestion chips and "Show more" are left alone, because
  the scripted buyer only types.
- **The reply recorded** is what the buyer sees for that turn, in order: Volt's text, its buttons as `[label]`, and
  each card as one line (title and specs, price, shop) with its link. Cards link to LebTech's own product pages
  (`lebtechlb.com/product/...`), and those links are what the reader opens. Volt's JSON answer is kept beside it.
- **Rules:** robots.txt is read first. A bot check, a login or a refusal stops the run. When Volt answers with its own
  error ("a brief connection hiccup"), that is a failed send. It is sent again once, at once, as for every arm.
- **Checked on made-up items:** development S01 and C01 (5 Dec). Replies took 4 to 17 s. One C01 turn got Volt's
  error twice and became "no answer" under the rule.

## The coordinator: `eval/agentic_stage1.py`

- **Order:** items run one at a time, in the file's order. For each item, the experiment and the other five arms start
  together. `status` reports each item's span from first message to last reply, and flags any item over 60 minutes.
- **Links:** every 10 minutes while an item runs, and once it ends, answered turns are exported. Their links are then
  read: `eval.grade_links read --gentle --product-data`, then `--browser`, then `--retry-slowed --product-data`.
- **Money:** the experiment's metered spending is limited over all items by `--agentic-usd`. Each item's run gets
  what is left.
- **Stops:** if any runner stops (a setup fault, paid credits in use, robots or a bot check), the run stops after
  that item so a person can look.
- **Output:** the coordinator prints item IDs, codes and times only. Nobody reads the items or the replies before the
  runs end.
- **The free dry run** (`dry`) uses fake ChatGPT, Claude and experiment replies with the real LebTech advisor and link
  reader, on made-up development items only.

Run records: [`records/agentic/`](records/agentic/) holds the Agentic engine's runner records for each item, added 5 Dec 2026 from the run folder.
