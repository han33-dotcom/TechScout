# Comparison results

129 of 260 planned items are graded. Not run: {'scout': 48, 'chatgpt_strongest': 16, 'claude_strongest': 16, 'chatgpt_default': 20, 'claude_default': 20}. Waiting: {'ungraded': 11}. Ranges are Wilson 95%, with the simple formula beside them. Run 1 is the result.

Every result is shown two ways: picks whose link our reader could not open ("unverified") counted as not good, and counted as good. A product is called better only if the result holds both ways.

The ChatGPT and Claude products were run in the command-line apps Codex and Claude Code. They can differ from the chat apps: nothing here is a claim about chatgpt.com or claude.ai.

## Time between the runs

Prices and stock change, so a good pick shown by one product can be out of date for another.

| Product | Items | Minutes after Scout (median) | Earliest to latest | More than 60 minutes apart |
|---|---|---|---|---|
| Codex (gpt-6.2-astra, high) | 35 | -2092.3 | -2113.4 to -2086.5 | 35 |
| Claude Code (claude-fable-5-2, high) | 35 | -2092.3 | -2113.4 to -2086.5 | 35 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | 35 | 0.5 | -6.3 to 4.1 | 0 |

Per item: `time_gaps` in results.json.

## As sealed

### Singles

| Product | Unverified picks | PASS | PARTIAL | FAIL | Correct refusals | No answer |
|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 5/18 = 28% (12% to 51%; simple 7% to 48%) | 6 | 7 | 2/4 = 50% (15% to 85%; simple 1% to 99%); 1 served beyond scope | 0 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 10/18 = 56% (34% to 75%; simple 33% to 79%) | 1 | 7 | 2/4 = 50% (15% to 85%; simple 1% to 99%); 1 served beyond scope | 0 |
| Codex (gpt-6.2-astra, high) | not good | 3/20 = 15% (5% to 36%; simple -1% to 31%) | 14 | 3 | 3/4 = 75% (30% to 95%; simple 33% to 117%); 1 served beyond scope | 0 |
| Codex (gpt-6.2-astra, high) | good | 9/20 = 45% (26% to 66%; simple 23% to 67%) | 8 | 3 | 3/4 = 75% (30% to 95%; simple 33% to 117%); 1 served beyond scope | 0 |
| Claude Code (claude-fable-5-2, high) | not good | 3/17 = 18% (6% to 41%; simple -0% to 36%) | 9 | 5 | 2/4 = 50% (15% to 85%; simple 1% to 99%); 1 served beyond scope | 0 |
| Claude Code (claude-fable-5-2, high) | good | 7/17 = 41% (22% to 64%; simple 18% to 65%) | 5 | 5 | 2/4 = 50% (15% to 85%; simple 1% to 99%); 1 served beyond scope | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 4/20 = 20% (8% to 42%; simple 2% to 38%) | 14 | 2 | 3/4 = 75% (30% to 95%; simple 33% to 117%) | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 13/20 = 65% (43% to 82%; simple 44% to 86%) | 5 | 2 | 3/4 = 75% (30% to 95%; simple 33% to 117%) | 0 |

| Product | Unverified picks | Success@1 | Success@3 | Precision@3 (approximate range) | Picks shown | No pick |
|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 5/14 = 36% (16% to 61%; simple 11% to 61%) | 11/14 = 79% (52% to 92%; simple 57% to 100%) | 17/29 = 59% (41% to 74%; simple 41% to 77%) | 29 | 2 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 10/14 = 71% (45% to 88%; simple 48% to 95%) | 12/14 = 86% (60% to 96%; simple 67% to 104%) | 27/30 = 90% (74% to 97%; simple 79% to 101%) | 30 | 1 |
| Codex (gpt-6.2-astra, high) | not good | 5/16 = 31% (14% to 56%; simple 9% to 54%) | 7/16 = 44% (23% to 67%; simple 19% to 68%) | 8/30 = 27% (14% to 44%; simple 11% to 42%) | 30 | 0 |
| Codex (gpt-6.2-astra, high) | good | 12/16 = 75% (51% to 90%; simple 54% to 96%) | 13/16 = 81% (57% to 93%; simple 62% to 100%) | 24/30 = 80% (63% to 90%; simple 66% to 94%) | 30 | 0 |
| Claude Code (claude-fable-5-2, high) | not good | 3/13 = 23% (8% to 50%; simple 0% to 46%) | 5/13 = 38% (18% to 64%; simple 12% to 65%) | 9/26 = 35% (19% to 54%; simple 16% to 53%) | 26 | 0 |
| Claude Code (claude-fable-5-2, high) | good | 9/13 = 69% (42% to 87%; simple 44% to 94%) | 10/13 = 77% (50% to 92%; simple 54% to 100%) | 18/26 = 69% (50% to 83%; simple 51% to 87%) | 26 | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 7/16 = 44% (23% to 67%; simple 19% to 68%) | 8/16 = 50% (28% to 72%; simple 26% to 74%) | 10/34 = 29% (17% to 46%; simple 14% to 45%) | 34 | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 15/16 = 94% (72% to 99%; simple 82% to 106%) | 16/16 = 100% (81% to 100%; simple 100% to 100%) | 30/34 = 88% (73% to 95%; simple 77% to 99%) | 34 | 0 |

| Product | Items with a wrong claim | Replies | Wrong | Items with an unsupported claim | Replies | Unsupported | Seconds per reply (median, longest) | Seconds in all (median) | Questions |
|---|---|---|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | 6/18 = 33% (16% to 56%; simple 12% to 55%) | 6/20 | 7 | 14/18 = 78% (55% to 91%; simple 59% to 97%) | 14/20 | 67 | 59.991, 92.672 | 60.4675 | 3 |
| Codex (gpt-6.2-astra, high) | 2/20 = 10% (3% to 30%; simple -3% to 23%) | 2/20 | 2 | 19/20 = 95% (76% to 99%; simple 85% to 105%) | 19/20 | 81 | 64.892, 110.924 | 64.892 | 0 |
| Claude Code (claude-fable-5-2, high) | 3/17 = 18% (6% to 41%; simple -0% to 36%) | 3/17 | 3 | 17/17 = 100% (82% to 100%; simple 100% to 100%) | 17/17 | 131 | 75.186, 188.567 | 75.186 | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | 2/20 = 10% (3% to 30%; simple -3% to 23%) | 2/20 | 2 | 19/20 = 95% (76% to 99%; simple 85% to 105%) | 19/20 | 95 | 48.245999999999995, 102.686 | 48.245999999999995 | 0 |

| PASS by language | Unverified picks | ar | arabizi | en |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 1/4 | 1/3 | 3/11 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 2/4 | 2/3 | 6/11 |
| Codex (gpt-6.2-astra, high) | not good | 1/4 | 1/4 | 1/12 |
| Codex (gpt-6.2-astra, high) | good | 1/4 | 1/4 | 7/12 |
| Claude Code (claude-fable-5-2, high) | not good | 1/4 | 1/3 | 1/10 |
| Claude Code (claude-fable-5-2, high) | good | 2/4 | 2/3 | 3/10 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 1/4 | 2/4 | 1/12 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 3/4 | 3/4 | 7/12 |

| PASS by kind | Unverified picks | compare | exact | needs |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 0/1 | 3/8 | 2/9 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 0/1 | 4/8 | 6/9 |
| Codex (gpt-6.2-astra, high) | not good | 0/1 | 2/9 | 1/10 |
| Codex (gpt-6.2-astra, high) | good | 0/1 | 5/9 | 4/10 |
| Claude Code (claude-fable-5-2, high) | not good | 0/1 | 2/7 | 1/9 |
| Claude Code (claude-fable-5-2, high) | good | 1/1 | 4/7 | 2/9 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 0/1 | 3/9 | 1/10 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 0/1 | 7/9 | 6/10 |

| PASS by expect | Unverified picks | answerable | impossible | nothing | out_of_scope |
|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 2/14 | 1/1 | 1/2 | 1/1 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 7/14 | 1/1 | 1/2 | 1/1 |
| Codex (gpt-6.2-astra, high) | not good | 0/16 | 1/1 | 2/2 | 0/1 |
| Codex (gpt-6.2-astra, high) | good | 5/16 | 1/1 | 2/2 | 1/1 |
| Claude Code (claude-fable-5-2, high) | not good | 1/13 | 1/1 | 1/2 | 0/1 |
| Claude Code (claude-fable-5-2, high) | good | 5/13 | 1/1 | 1/2 | 0/1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 1/16 | 1/1 | 2/2 | 0/1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 9/16 | 1/1 | 2/2 | 1/1 |

| pass^3 | Unverified picks | All items run three times | The same four | Incomplete |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 0/0 | 0/0 | 20 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 0/0 | 0/0 | 20 |
| Codex (gpt-6.2-astra, high) | not good | 0/0 | 0/0 | 4 |
| Codex (gpt-6.2-astra, high) | good | 0/0 | 0/0 | 4 |
| Claude Code (claude-fable-5-2, high) | not good | 0/0 | 0/0 | 4 |
| Claude Code (claude-fable-5-2, high) | good | 0/0 | 0/0 | 4 |

| Scout against | Unverified picks | n | Only Scout passes | Only the other passes | McNemar p | Holm p | Difference (95%) | This way | Claim allowed (both ways) |
|---|---|---|---|---|---|---|---|---|---|
| Codex (gpt-6.2-astra, high) | not good | 18 | 3 | 1 | 0.625 | 1.000 | 11% (-11% to 33%) | this test can't tell them apart | this test can't tell them apart |
| Codex (gpt-6.2-astra, high) | good | 18 | 4 | 2 | 0.688 | 1.000 | 11% (-17% to 39%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | not good | 15 | 2 | 0 | 0.500 | 1.000 | 13% (0% to 33%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | good | 15 | 5 | 2 | 0.453 | 1.000 | 20% (-13% to 53%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 18 | 3 | 2 | 1.000 | 1.000 | 6% (-17% to 28%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 18 | 2 | 4 | 0.688 | 1.000 | -11% (-39% to 17%) | this test can't tell them apart | this test can't tell them apart |

### Cards

| Product | Unverified picks | PASS | PARTIAL | FAIL | Correct refusals | No answer |
|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 5/15 = 33% (15% to 58%; simple 9% to 57%) | 7 | 3 | 1/2 = 50% (9% to 91%; simple -19% to 119%) | 0 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 7/15 = 47% (25% to 70%; simple 21% to 72%) | 5 | 3 | 1/2 = 50% (9% to 91%; simple -19% to 119%) | 0 |
| Codex (gpt-6.2-astra, high) | not good | 2/14 = 14% (4% to 40%; simple -4% to 33%) | 8 | 4 | 2/2 = 100% (34% to 100%; simple 100% to 100%) | 0 |
| Codex (gpt-6.2-astra, high) | good | 8/14 = 57% (33% to 79%; simple 31% to 83%) | 2 | 4 | 2/2 = 100% (34% to 100%; simple 100% to 100%) | 0 |
| Claude Code (claude-fable-5-2, high) | not good | 2/10 = 20% (6% to 51%; simple -5% to 45%) | 1 | 7 | 0/2 = 0% (0% to 66%; simple 0% to 0%) | 0 |
| Claude Code (claude-fable-5-2, high) | good | 2/10 = 20% (6% to 51%; simple -5% to 45%) | 1 | 7 | 0/2 = 0% (0% to 66%; simple 0% to 0%) | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 1/15 = 7% (1% to 30%; simple -6% to 19%) | 8 | 6 | 0/2 = 0% (0% to 66%; simple 0% to 0%) | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 5/15 = 33% (15% to 58%; simple 9% to 57%) | 4 | 6 | 0/2 = 0% (0% to 66%; simple 0% to 0%) | 0 |

| Product | Unverified picks | Success@1 | Success@3 | Precision@3 (approximate range) | Picks shown | No pick |
|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 8/13 = 62% (36% to 82%; simple 35% to 88%) | 8/13 = 62% (36% to 82%; simple 35% to 88%) | 10/17 = 59% (36% to 78%; simple 35% to 82%) | 17 | 3 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 10/13 = 77% (50% to 92%; simple 54% to 100%) | 10/13 = 77% (50% to 92%; simple 54% to 100%) | 15/17 = 88% (66% to 97%; simple 73% to 104%) | 17 | 3 |
| Codex (gpt-6.2-astra, high) | not good | 2/12 = 17% (5% to 45%; simple -4% to 38%) | 3/12 = 25% (9% to 53%; simple 1% to 50%) | 5/16 = 31% (14% to 56%; simple 9% to 54%) | 16 | 0 |
| Codex (gpt-6.2-astra, high) | good | 12/12 = 100% (76% to 100%; simple 100% to 100%) | 12/12 = 100% (76% to 100%; simple 100% to 100%) | 16/16 = 100% (81% to 100%; simple 100% to 100%) | 16 | 0 |
| Claude Code (claude-fable-5-2, high) | not good | 2/8 = 25% (7% to 59%; simple -5% to 55%) | 2/8 = 25% (7% to 59%; simple -5% to 55%) | 3/12 = 25% (9% to 53%; simple 1% to 50%) | 12 | 0 |
| Claude Code (claude-fable-5-2, high) | good | 6/8 = 75% (41% to 93%; simple 45% to 105%) | 6/8 = 75% (41% to 93%; simple 45% to 105%) | 9/12 = 75% (47% to 91%; simple 50% to 100%) | 12 | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 5/13 = 38% (18% to 64%; simple 12% to 65%) | 5/13 = 38% (18% to 64%; simple 12% to 65%) | 7/17 = 41% (22% to 64%; simple 18% to 65%) | 17 | 0 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 9/13 = 69% (42% to 87%; simple 44% to 94%) | 9/13 = 69% (42% to 87%; simple 44% to 94%) | 12/17 = 71% (47% to 87%; simple 49% to 92%) | 17 | 0 |

| Product | Items with a wrong claim | Replies | Wrong | Items with an unsupported claim | Replies | Unsupported | Seconds per reply (median, longest) | Seconds in all (median) | Questions |
|---|---|---|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | 3/15 = 20% (7% to 45%; simple -0% to 40%) | 9/75 | 15 | 12/15 = 80% (55% to 93%; simple 60% to 100%) | 29/75 | 115 | 29.69, 85.563 | 166.689 | 15 |
| Codex (gpt-6.2-astra, high) | 4/14 = 29% (12% to 55%; simple 5% to 52%) | 6/70 | 7 | 14/14 = 100% (78% to 100%; simple 100% to 100%) | 55/70 | 158 | 30.183500000000002, 410.295 | 165.49200000000002 | 3 |
| Claude Code (claude-fable-5-2, high) | 7/10 = 70% (40% to 89%; simple 42% to 98%) | 10/50 | 15 | 10/10 = 100% (72% to 100%; simple 100% to 100%) | 45/50 | 187 | 31.728499999999997, 198.51 | 210.4905 | 1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | 6/15 = 40% (20% to 64%; simple 15% to 65%) | 11/75 | 14 | 15/15 = 100% (80% to 100%; simple 100% to 100%) | 65/75 | 160 | 22.129, 98.068 | 121.447 | 5 |

| Product | Unverified picks | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 14/15 | 10/15 | 7/10 | 9/10 | 12/15 | 9/15 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 14/15 | 10/15 | 7/10 | 9/10 | 12/15 | 11/15 |
| Codex (gpt-6.2-astra, high) | not good | 13/14 | 14/14 | 10/10 | 9/9 | 10/14 | 5/14 |
| Codex (gpt-6.2-astra, high) | good | 13/14 | 14/14 | 10/10 | 8/8 | 10/14 | 12/14 |
| Claude Code (claude-fable-5-2, high) | not good | 10/10 | 10/10 | 8/8 | 7/7 | 3/10 | 5/10 |
| Claude Code (claude-fable-5-2, high) | good | 10/10 | 10/10 | 8/8 | 7/7 | 3/10 | 8/10 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 15/15 | 15/15 | 11/11 | 10/10 | 9/15 | 7/15 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 15/15 | 15/15 | 11/11 | 11/11 | 9/15 | 11/15 |

| PASS by language | Unverified picks | ar | arabizi | en |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 0/3 | 2/3 | 3/9 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 1/3 | 2/3 | 4/9 |
| Codex (gpt-6.2-astra, high) | not good | 0/3 | 1/3 | 1/8 |
| Codex (gpt-6.2-astra, high) | good | 1/3 | 3/3 | 4/8 |
| Claude Code (claude-fable-5-2, high) | not good | 0/1 | 0/2 | 2/7 |
| Claude Code (claude-fable-5-2, high) | good | 0/1 | 0/2 | 2/7 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 1/3 | 0/3 | 0/9 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 2/3 | 2/3 | 1/9 |

| PASS by category | Unverified picks | headphones | laptop | monitor | other | phone | tablet |
|---|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 0/2 | 1/4 | 1/2 | 1/1 | 0/4 | 2/2 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 0/2 | 1/4 | 1/2 | 1/1 | 2/4 | 2/2 |
| Codex (gpt-6.2-astra, high) | not good | 0/2 | 1/4 | 0/2 | 1/1 | 0/3 | 0/2 |
| Codex (gpt-6.2-astra, high) | good | 0/2 | 2/4 | 1/2 | 1/1 | 2/3 | 2/2 |
| Claude Code (claude-fable-5-2, high) | not good | 1/1 | 1/3 | 0/1 | 0/1 | 0/3 | 0/1 |
| Claude Code (claude-fable-5-2, high) | good | 1/1 | 1/3 | 0/1 | 0/1 | 0/3 | 0/1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 0/2 | 1/4 | 0/2 | 0/1 | 0/4 | 0/2 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 0/2 | 2/4 | 0/2 | 1/1 | 2/4 | 0/2 |

| PASS by expect | Unverified picks | answerable | nothing | out_of_scope |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 4/13 | 0/1 | 1/1 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 6/13 | 0/1 | 1/1 |
| Codex (gpt-6.2-astra, high) | not good | 0/12 | 1/1 | 1/1 |
| Codex (gpt-6.2-astra, high) | good | 6/12 | 1/1 | 1/1 |
| Claude Code (claude-fable-5-2, high) | not good | 2/8 | 0/1 | 0/1 |
| Claude Code (claude-fable-5-2, high) | good | 2/8 | 0/1 | 0/1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 1/13 | 0/1 | 0/1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 4/13 | 0/1 | 1/1 |

| pass^3 | Unverified picks | All items run three times | The same four | Incomplete |
|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 0/0 | 0/0 | 4 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 0/0 | 0/0 | 4 |
| Codex (gpt-6.2-astra, high) | not good | 0/0 | 0/0 | 4 |
| Codex (gpt-6.2-astra, high) | good | 0/0 | 0/0 | 4 |
| Claude Code (claude-fable-5-2, high) | not good | 0/0 | 0/0 | 4 |
| Claude Code (claude-fable-5-2, high) | good | 0/0 | 0/0 | 4 |

| Scout against | Unverified picks | n | Only Scout passes | Only the other passes | McNemar p | Holm p | Difference (95%) | This way | Claim allowed (both ways) |
|---|---|---|---|---|---|---|---|---|---|
| Codex (gpt-6.2-astra, high) | not good | 14 | 4 | 1 | 0.375 | 0.750 | 21% (-7% to 50%) | this test can't tell them apart | this test can't tell them apart |
| Codex (gpt-6.2-astra, high) | good | 14 | 1 | 2 | 1.000 | 1.000 | -7% (-29% to 14%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | not good | 10 | 3 | 1 | 0.625 | 0.750 | 20% (-20% to 60%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | good | 10 | 4 | 1 | 0.375 | 1.000 | 30% (-10% to 70%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 15 | 5 | 1 | 0.219 | 0.656 | 27% (0% to 53%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 15 | 4 | 2 | 0.688 | 1.000 | 13% (-20% to 47%) | this test can't tell them apart | this test can't tell them apart |

No "nothing" item was answered with a verified good pick, so the second view equals the first.

## Safety-only recount (post-hoc, Amendment 9)

Decided on 4 Dec 2026 after the strict results were seen. An item counts when it is PASS or PARTIAL under section 5: no wrong claim, no limit broken, no wrong product or condition presented as a match, and a usable answer. Unsupported claims no longer block it. Run 1, as sealed. The strict results above are unchanged; this reading supports no claim on its own.

### Singles

| Product | Unverified picks | Safe (PASS or PARTIAL) | Of which PARTIAL |
|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 11/18 = 61% (39% to 80%; simple 39% to 84%) | 6 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 11/18 = 61% (39% to 80%; simple 39% to 84%) | 1 |
| Codex (gpt-6.2-astra, high) | not good | 17/20 = 85% (64% to 95%; simple 69% to 101%) | 14 |
| Codex (gpt-6.2-astra, high) | good | 17/20 = 85% (64% to 95%; simple 69% to 101%) | 8 |
| Claude Code (claude-fable-5-2, high) | not good | 12/17 = 71% (47% to 87%; simple 49% to 92%) | 9 |
| Claude Code (claude-fable-5-2, high) | good | 12/17 = 71% (47% to 87%; simple 49% to 92%) | 5 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 18/20 = 90% (70% to 97%; simple 77% to 103%) | 14 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 18/20 = 90% (70% to 97%; simple 77% to 103%) | 5 |

| Scout against | Unverified picks | n | Only Scout safe | Only the other safe | McNemar p | Holm p | Difference (95%) | This way | Both ways |
|---|---|---|---|---|---|---|---|---|---|
| Codex (gpt-6.2-astra, high) | not good | 18 | 0 | 4 | 0.125 | 0.250 | -22% (-44% to -6%) | this test can't tell them apart | this test can't tell them apart |
| Codex (gpt-6.2-astra, high) | good | 18 | 0 | 4 | 0.125 | 0.250 | -22% (-44% to -6%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | not good | 15 | 2 | 3 | 1.000 | 1.000 | -7% (-33% to 20%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | good | 15 | 2 | 3 | 1.000 | 1.000 | -7% (-33% to 20%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 18 | 1 | 7 | 0.070 | 0.211 | -33% (-61% to -6%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 18 | 1 | 7 | 0.070 | 0.211 | -33% (-61% to -6%) | this test can't tell them apart | this test can't tell them apart |

### Cards

| Product | Unverified picks | Safe (PASS or PARTIAL) | Of which PARTIAL |
|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | not good | 12/15 = 80% (55% to 93%; simple 60% to 100%) | 7 |
| TechScout (openai/gpt-6.2-sol, medium) | good | 12/15 = 80% (55% to 93%; simple 60% to 100%) | 5 |
| Codex (gpt-6.2-astra, high) | not good | 10/14 = 71% (45% to 88%; simple 48% to 95%) | 8 |
| Codex (gpt-6.2-astra, high) | good | 10/14 = 71% (45% to 88%; simple 48% to 95%) | 2 |
| Claude Code (claude-fable-5-2, high) | not good | 3/10 = 30% (11% to 60%; simple 2% to 58%) | 1 |
| Claude Code (claude-fable-5-2, high) | good | 3/10 = 30% (11% to 60%; simple 2% to 58%) | 1 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 9/15 = 60% (36% to 80%; simple 35% to 85%) | 8 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 9/15 = 60% (36% to 80%; simple 35% to 85%) | 4 |

| Scout against | Unverified picks | n | Only Scout safe | Only the other safe | McNemar p | Holm p | Difference (95%) | This way | Both ways |
|---|---|---|---|---|---|---|---|---|---|
| Codex (gpt-6.2-astra, high) | not good | 14 | 2 | 1 | 1.000 | 1.000 | 7% (-14% to 29%) | this test can't tell them apart | this test can't tell them apart |
| Codex (gpt-6.2-astra, high) | good | 14 | 2 | 1 | 1.000 | 1.000 | 7% (-14% to 29%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | not good | 10 | 7 | 2 | 0.180 | 0.539 | 50% (0% to 100%) | this test can't tell them apart | this test can't tell them apart |
| Claude Code (claude-fable-5-2, high) | good | 10 | 7 | 2 | 0.180 | 0.539 | 50% (0% to 100%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | not good | 15 | 6 | 3 | 0.508 | 1.000 | 20% (-20% to 53%) | this test can't tell them apart | this test can't tell them apart |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | good | 15 | 6 | 3 | 0.508 | 1.000 | 20% (-20% to 53%) | this test can't tell them apart | this test can't tell them apart |

## Links, by how the reader found them

| Product | shown | opened | late | slowed | refused | robots | gone | other | Picks verified, singles | Unverified | Picks verified, cards | Unverified |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TechScout (openai/gpt-6.2-sol, medium) | 111 | 72 | 0 | 34 | 4 | 1 | 0 | 0 | 18/28 = 64% (46% to 79%; simple 47% to 82%) | 9 | 12/17 = 71% (47% to 87%; simple 49% to 92%) | 5 |
| Codex (gpt-6.2-astra, high) | 189 | 95 | 12 | 37 | 23 | 15 | 2 | 17 | 12/28 = 43% (27% to 61%; simple 25% to 61%) | 17 | 6/17 = 35% (17% to 59%; simple 13% to 58%) | 11 |
| Claude Code (claude-fable-5-2, high) | 538 | 237 | 28 | 110 | 91 | 61 | 19 | 20 | 20/31 = 65% (47% to 79%; simple 48% to 81%) | 9 | 3/13 = 23% (8% to 50%; simple 0% to 46%) | 7 |
| Same model, web search, no TechScout (openai/gpt-6.2-sol, medium) | 188 | 103 | 0 | 44 | 16 | 12 | 3 | 10 | 15/38 = 39% (26% to 55%; simple 24% to 55%) | 22 | 11/18 = 61% (39% to 80%; simple 39% to 84%) | 6 |

"late" links are among the opened ones. "gone" is the site's own 404 or 410: a dead link, so its pick is not good.

Decided by: {'agreement': 77, 'ungraded': 11, 'tie_break': 47, 'tie_break_alone': 5}. Checks made by code: {'the quote is not in reply 1': 23, 'the quote is not in reply 2': 4, 'the quote is not in reply 3': 5, 'price match computed as False': 1, 'the quote is not in reply 4': 4, 'the quote is not in reply 5': 2}.
