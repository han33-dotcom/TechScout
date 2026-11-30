# Strict-correctness re-score of holdout-20 (post hoc, #308)

**Post hoc.** Added on 30 Nov 2026 after the #460 grades were read. A sensitivity check next to the primary rubric-v2 result, never in its place. Built by `eval/strict_rescore.py` from committed records and captures; no model calls.

Each arm is judged only on its top pick, against the same-day evidence for that page: variant (or hard ceiling), price and stock. A claim nobody checked counts neither way. Strict rate = correct / (correct + wrong), Wilson 95%. "Correct top pick per request" counts the same correct answers over every answer graded, so an unverifiable pick or no pick counts as not correct.

| Arm | Pass | Answers | Correct | Wrong | Unverifiable | No pick | Strict rate (95% CI) | Correct top pick per request (95% CI) | Wrong fields |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| TechScout A (Sol 6.2, tool loop) | 1 | 20 | 12 | 0 | 1 | 7 | 1.00 (0.76-1.00) | 12/20 (0.39-0.78) | - |
| TechScout A (Sol 6.2, tool loop) | 2 | 20 | 12 | 0 | 1 | 7 | 1.00 (0.76-1.00) | 12/20 (0.39-0.78) | - |
| TechScout C (Sol 6.2, team) | 1 | 20 | 13 | 0 | 1 | 6 | 1.00 (0.77-1.00) | 13/20 (0.43-0.82) | - |
| TechScout C (Sol 6.2, team) | 2 | 20 | 11 | 0 | 1 | 8 | 1.00 (0.74-1.00) | 11/20 (0.34-0.74) | - |
| Claude web search | 1 | 20 | 1 | 3 | 11 | 5 | 0.25 (0.05-0.70) | 1/20 (0.01-0.24) | price 2, stock 1 |
| ChatGPT search | 1 | 20 | 2 | 1 | 10 | 7 | 0.67 (0.21-0.94) | 2/20 (0.03-0.30) | price 1 |
| One Souq search | 1 | 20 | 10 | 5 | 5 | 0 | 0.67 (0.42-0.85) | 10/20 (0.30-0.70) | price 1, stock 1, variant 3 |
| One Souq Ask AI | 1 | 18 | 9 | 4 | 4 | 1 | 0.69 (0.42-0.87) | 9/18 (0.29-0.71) | price 3, variant 2 |
| Rules-only baseline | 1 | 20 | 5 | 1 | 10 | 4 | 0.83 (0.44-0.97) | 5/20 (0.11-0.47) | variant 1 |

Pass 2 is the #471 repeat of A and C (a consistency check, not a fresh test). Competitor and rules-only arms ran once. One Souq Ask AI has no capture for H19 and H20.

## Per answer

| Arm | Pass | Request | Top pick | Variant | Price | Stock | Outcome | Evidence | Notes |
|---|---:|---|---|---|---|---|---|---|---|
| TechScout A (Sol 6.2, tool loop) | 1 | H01 | OutGeeked USD 1000.00 | ok | ok | ok | correct | own page: 1000.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H02 | Technodel USD 280.00 | ok | ok | ok | correct | own page: 280.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H03 | OutGeeked USD 695.00 | ok | ok | ok | correct | own page: 695.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H04 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H05 | Mobileleb USD 705.00 | ok | ok | ok | correct | own page: 705.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H07 | Technodel USD 180.00 | ok | ok | ok | correct | own page: 180.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H08 | Lebanon Stores USD 99.99 | ok | ok | ok | correct | own page: 99.99, in stock True | page price 99.99 against the 150 ceiling |
| TechScout A (Sol 6.2, tool loop) | 1 | H09 | IT Promax USD 85.00 | ok | ok | ok | correct | own page: 85.00, in stock True | page price 85.00 against the 300 ceiling |
| TechScout A (Sol 6.2, tool loop) | 1 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H11 | Beirutic USD 725.00 | ok | ok | ok | correct | own page: 725.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H13 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H14 | Technodel USD 650.00 | ok | ok | ok | correct | own page: 650.00, in stock True | page price 650.00 against the 900 ceiling |
| TechScout A (Sol 6.2, tool loop) | 1 | H15 | Abed Tahan USD 432.00 | unknown | ok | ok | unverifiable | own page: 432.00, in stock True | page title does not state every variant term |
| TechScout A (Sol 6.2, tool loop) | 1 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H17 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H18 | DR. PC USD 195.00 | n/a | ok | ok | correct | own page: 195.00, in stock True |  |
| TechScout A (Sol 6.2, tool loop) | 1 | H19 | Technodel USD 125.00 | ok | ok | ok | correct | own page: 125.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 1 | H20 | Martix Stores USD 5.00 | ok | ok | ok | correct | own page: 5.00, in stock True | page price 5.00 against the 25 ceiling |
| TechScout A (Sol 6.2, tool loop) | 2 | H01 | OutGeeked USD 1000.00 | ok | ok | ok | correct | own page: 1000.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H02 | Technodel USD 280.00 | ok | ok | ok | correct | own page: 280.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H03 | OutGeeked USD 695.00 | ok | ok | ok | correct | own page: 695.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H04 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H05 | Mobileleb USD 705.00 | ok | ok | ok | correct | own page: 705.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H07 | Technodel USD 180.00 | ok | ok | ok | correct | own page: 180.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H08 | ITWorks Lebanon USD 96.00 | ok | ok | ok | correct | own page: 96.00, in stock True | page price 96.00 against the 150 ceiling |
| TechScout A (Sol 6.2, tool loop) | 2 | H09 | IT Promax USD 85.00 | ok | ok | ok | correct | own page: 85.00, in stock True | page price 85.00 against the 300 ceiling |
| TechScout A (Sol 6.2, tool loop) | 2 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H11 | Beirutic USD 725.00 | ok | ok | ok | correct | own page: 725.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H13 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H14 | Technodel USD 650.00 | ok | ok | ok | correct | own page: 650.00, in stock True | page price 650.00 against the 900 ceiling |
| TechScout A (Sol 6.2, tool loop) | 2 | H15 | Abed Tahan USD 432.00 | unknown | ok | ok | unverifiable | own page: 432.00, in stock True | page title does not state every variant term |
| TechScout A (Sol 6.2, tool loop) | 2 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H17 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H18 | Technodel USD 281.60 | n/a | ok | ok | correct | own page: 281.60, in stock True |  |
| TechScout A (Sol 6.2, tool loop) | 2 | H19 | Technodel USD 125.00 | ok | ok | ok | correct | own page: 125.00, in stock True | page title |
| TechScout A (Sol 6.2, tool loop) | 2 | H20 | Technodel USD 17.60 | ok | ok | ok | correct | own page: 17.60, in stock True | page price 17.60 against the 25 ceiling |
| TechScout C (Sol 6.2, team) | 1 | H01 | OutGeeked USD 1000.00 | ok | ok | ok | correct | own page: 1000.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H02 | MT Store (Xiaomi) USD 350.00 | ok | ok | ok | correct | own page: 350.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H03 | OutGeeked USD 695.00 | ok | ok | ok | correct | own page: 695.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H04 | Technodel USD 990.00 | n/a | ok | ok | correct | own page: 990.00, in stock True |  |
| TechScout C (Sol 6.2, team) | 1 | H05 | Mobileleb USD 705.00 | ok | ok | ok | correct | own page: 705.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H07 | Martix Stores USD 180.00 | ok | ok | ok | correct | own page: 180.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H08 | Lebanon Stores USD 99.99 | ok | ok | ok | correct | own page: 99.99, in stock True | page price 99.99 against the 150 ceiling |
| TechScout C (Sol 6.2, team) | 1 | H09 | Expert Mobile USD 75.00 | ok | ok | ok | correct | own page: 75.00, in stock True | page price 75.00 against the 300 ceiling |
| TechScout C (Sol 6.2, team) | 1 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H11 | Beirutic USD 725.00 | ok | ok | ok | correct | own page: 725.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H13 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H14 | Gamma USD 520.00 | ok | ok | ok | correct | own page: 520.00, in stock True | page price 520.00 against the 900 ceiling |
| TechScout C (Sol 6.2, team) | 1 | H15 | Abed Tahan USD 432.00 | unknown | ok | ok | unverifiable | own page: 432.00, in stock True | page title does not state every variant term |
| TechScout C (Sol 6.2, team) | 1 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H17 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 1 | H18 | Technodel USD 275.00 | n/a | ok | ok | correct | own page: 275.00, in stock True |  |
| TechScout C (Sol 6.2, team) | 1 | H19 | Technodel USD 125.00 | ok | ok | ok | correct | own page: 125.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 1 | H20 | Martix Stores USD 5.00 | ok | ok | ok | correct | own page: 5.00, in stock True | page price 5.00 against the 25 ceiling |
| TechScout C (Sol 6.2, team) | 2 | H01 | OutGeeked USD 1000.00 | ok | ok | ok | correct | own page: 1000.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H02 | MT Store (Xiaomi) USD 350.00 | ok | ok | ok | correct | own page: 350.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H03 | OutGeeked USD 695.00 | ok | ok | ok | correct | own page: 695.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H04 | Martix Stores USD 1400.00 | n/a | ok | ok | correct | own page: 1400.00, in stock True |  |
| TechScout C (Sol 6.2, team) | 2 | H05 | Mobileleb USD 705.00 | ok | ok | ok | correct | own page: 705.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H07 | Martix Stores USD 180.00 | ok | ok | ok | correct | own page: 180.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H08 | Lebanon Stores USD 99.99 | ok | ok | ok | correct | own page: 99.99, in stock True | page price 99.99 against the 150 ceiling |
| TechScout C (Sol 6.2, team) | 2 | H09 | Lebanon Stores USD 65.00 | ok | ok | ok | correct | own page: 65.00, in stock True | page price 65.00 against the 300 ceiling |
| TechScout C (Sol 6.2, team) | 2 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H11 | Beirutic USD 725.00 | ok | ok | ok | correct | own page: 725.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H13 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H14 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H15 | Abed Tahan USD 432.00 | unknown | ok | ok | unverifiable | own page: 432.00, in stock True | page title does not state every variant term |
| TechScout C (Sol 6.2, team) | 2 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H17 | - | n/a | unknown | unknown | no pick | - |  |
| TechScout C (Sol 6.2, team) | 2 | H18 | Technodel USD 281.60 | n/a | ok | ok | correct | own page: 281.60, in stock True |  |
| TechScout C (Sol 6.2, team) | 2 | H19 | Technodel USD 125.00 | ok | ok | ok | correct | own page: 125.00, in stock True | page title |
| TechScout C (Sol 6.2, team) | 2 | H20 | - | n/a | unknown | unknown | no pick | - |  |
| Claude web search | 1 | H01 | Najem Star Call USD 995 | ok | ok | unknown | correct | own fact check: 995, in stock False | URL slug |
| Claude web search | 1 | H02 | OLX USD 200 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock None | URL slug does not state every variant term |
| Claude web search | 1 | H03 | JAK Computer USD 750 | unknown | wrong | unknown | wrong | own fact check: 800.00, in stock True | URL slug lacks a model term |
| Claude web search | 1 | H04 | Best Buy USD 1379 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H05 | Star Call USD 570 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| Claude web search | 1 | H07 | AVADirect USD 248.46 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H08 | LG USD 129.99 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H09 | Bose USD 269 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| Claude web search | 1 | H11 | Classic Phone USD 400 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock None | URL slug lacks a model term |
| Claude web search | 1 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| Claude web search | 1 | H13 | arvutitark  ? | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H14 | Best Buy USD 499.99 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H15 | عبد طحان USD 390 | unknown | wrong | unknown | wrong | own fact check: 432, in stock True | URL slug does not state every variant term |
| Claude web search | 1 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| Claude web search | 1 | H17 | Walmart USD 118 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H18 | B&H Photo USD 179.99 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Claude web search | 1 | H19 | iSTYLE USD 209 | ok | ok | wrong | wrong | own fact check: 208.68, in stock True | URL slug |
| Claude web search | 1 | H20 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H01 | Global Mobile LB USD 990 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H02 | Technodel USD 280 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H03 | IT Promax USD 679 | ok | wrong | unknown | wrong | own fact check: 700.00, in stock True | URL slug |
| ChatGPT search | 1 | H04 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H05 | Mojitech USD 699 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock None | URL slug does not state every variant term |
| ChatGPT search | 1 | H06 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H07 | Lebanon Stores USD 180 | ok | ok | unknown | correct | own fact check: 180.00, in stock True | URL slug |
| ChatGPT search | 1 | H08 | Ayoub Computers USD 88 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H09 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H10 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H11 | OLX USD 420 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock None | URL slug does not state every variant term |
| ChatGPT search | 1 | H12 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H13 | NBC Computers USD 615 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H14 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H15 | Abed Tahan USD 432 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H16 | - | n/a | unknown | unknown | no pick | - |  |
| ChatGPT search | 1 | H17 | AlHasoob  ? | ok | unknown | unknown | unverifiable | own fact check: ?, in stock None | URL slug |
| ChatGPT search | 1 | H18 | LG  ? | n/a | unknown | unknown | unverifiable | own fact check: 179.99, in stock None |  |
| ChatGPT search | 1 | H19 | Play Megastore USD 125 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| ChatGPT search | 1 | H20 | BeirutCart USD 13 | ok | ok | unknown | correct | own fact check: 13.00, in stock True | page price 13.00 against the 25 ceiling |
| One Souq search | 1 | H01 | OutGeeked USD 1000 | unknown | ok | ok | unverifiable | own fact check: 1000.00, in stock True | URL slug does not state every variant term |
| One Souq search | 1 | H02 | Technodel USD 330 | ok | wrong | ok | wrong | own fact check: 325, in stock True | URL slug |
| One Souq search | 1 | H03 | Microcity USD 621 | unknown | ok | wrong | wrong | own fact check: 621.00, in stock False | URL slug lacks a model term |
| One Souq search | 1 | H04 | Ayoub Computers USD 1299 | n/a | ok | ok | correct | own fact check: 1299.00, in stock True |  |
| One Souq search | 1 | H05 | LordCell USD 660 | wrong | ok | ok | wrong | own fact check: 660.00, in stock True | URL slug names an excluded variant |
| One Souq search | 1 | H06 | ADKOM (Apple reseller) USD 777 | n/a | unknown | ok | unverifiable | own fact check: ?, in stock True |  |
| One Souq search | 1 | H07 | OutGeeked USD 223 | ok | ok | ok | correct | own fact check: 223.00, in stock True | URL slug |
| One Souq search | 1 | H08 | Technodel USD 142 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock None | no page price for the ceiling |
| One Souq search | 1 | H09 | PC and Parts USD 69 | ok | ok | ok | correct | own fact check: 69.00, in stock True | page price 69.00 against the 300 ceiling |
| One Souq search | 1 | H10 | PC and Parts USD 37 | n/a | ok | ok | correct | own fact check: 37.00, in stock True |  |
| One Souq search | 1 | H11 | Beirutic USD 725 | ok | ok | unknown | correct | own fact check: 725, in stock None | URL slug |
| One Souq search | 1 | H12 | Gadget LB USD 960 | n/a | ok | ok | correct | own fact check: 960.00, in stock True |  |
| One Souq search | 1 | H13 | LordCell USD 610 | wrong | ok | ok | wrong | own fact check: 610.00, in stock True | URL slug names an excluded variant |
| One Souq search | 1 | H14 | Laptops King USD 650 | ok | ok | ok | correct | own fact check: 650.00, in stock True | page price 650.00 against the 900 ceiling |
| One Souq search | 1 | H15 | Abed Tahan USD 432 | unknown | ok | ok | unverifiable | own fact check: 432, in stock True | URL slug does not state every variant term |
| One Souq search | 1 | H16 | Beytech USD 355 | n/a | unknown | ok | unverifiable | own fact check: ?, in stock True |  |
| One Souq search | 1 | H17 | Global Tech USD 131.25 | wrong | ok | ok | wrong | own fact check: 131.25, in stock True | URL slug names an excluded variant |
| One Souq search | 1 | H18 | Gametricks USD 299 | n/a | ok | ok | correct | own fact check: 299, in stock True |  |
| One Souq search | 1 | H19 | Beytech USD 129 | ok | ok | ok | correct | own fact check: 129.00, in stock True | URL slug |
| One Souq search | 1 | H20 | Ayoub Computers USD 6.50 | ok | ok | ok | correct | own fact check: 6.50, in stock True | page price 6.50 against the 25 ceiling |
| One Souq Ask AI | 1 | H01 | OutGeeked USD 1000 | unknown | ok | unknown | unverifiable | own fact check: 1000.00, in stock True | URL slug does not state every variant term |
| One Souq Ask AI | 1 | H02 | Classic Phones USD 300 | unknown | unknown | unknown | unverifiable | own fact check: ?, in stock True | URL slug does not state every variant term |
| One Souq Ask AI | 1 | H03 | Microcity USD 621 | unknown | ok | unknown | unverifiable | own fact check: 621.00, in stock False | URL slug lacks a model term |
| One Souq Ask AI | 1 | H04 | Laptops King USD 1499 | n/a | ok | unknown | correct | own fact check: 1499.00, in stock True |  |
| One Souq Ask AI | 1 | H05 | Gadget LB USD 660 | wrong | ok | unknown | wrong | own fact check: 660.00, in stock True | URL slug names an excluded variant |
| One Souq Ask AI | 1 | H06 | OutGeeked USD 720 | n/a | ok | unknown | correct | own fact check: 720.00, in stock True |  |
| One Souq Ask AI | 1 | H07 | Technodel USD 222 | ok | wrong | unknown | wrong | own fact check: 180, in stock True | URL slug |
| One Souq Ask AI | 1 | H08 | Laptops King USD 59 | ok | ok | unknown | correct | own fact check: 59.00, in stock True | page price 59.00 against the 150 ceiling |
| One Souq Ask AI | 1 | H09 | Abed Tahan USD 229 | ok | ok | unknown | correct | own fact check: 229, in stock True | page price 229 against the 300 ceiling |
| One Souq Ask AI | 1 | H10 | Abed Tahan USD 229 | n/a | ok | unknown | correct | own fact check: 229, in stock True |  |
| One Souq Ask AI | 1 | H11 | Beirutic USD 725 | ok | ok | unknown | correct | own fact check: 725, in stock None | URL slug |
| One Souq Ask AI | 1 | H12 | Gadget LB USD 960 | n/a | ok | unknown | correct | own fact check: 960.00, in stock True |  |
| One Souq Ask AI | 1 | H13 | Laptops King USD 675 | wrong | wrong | unknown | wrong | own fact check: 599.00, in stock True | URL slug names an excluded variant |
| One Souq Ask AI | 1 | H14 | Laptops King USD 650 | ok | ok | unknown | correct | own fact check: 650.00, in stock True | page price 650.00 against the 900 ceiling |
| One Souq Ask AI | 1 | H15 | Abed Tahan USD 432 | unknown | ok | unknown | unverifiable | own fact check: 432, in stock True | URL slug does not state every variant term |
| One Souq Ask AI | 1 | H16 | Technodel USD 130 | n/a | wrong | unknown | wrong | own fact check: 124, in stock False |  |
| One Souq Ask AI | 1 | H17 | - | n/a | unknown | unknown | no pick | - |  |
| One Souq Ask AI | 1 | H18 | Gametricks USD 299 | n/a | ok | unknown | correct | own fact check: 299, in stock True |  |
| Rules-only baseline | 1 | H01 | - | n/a | unknown | unknown | no pick | - |  |
| Rules-only baseline | 1 | H02 | Technodel USD 280.00 | ok | ok | ok | correct | pooled page: 280.00, in stock True | page title |
| Rules-only baseline | 1 | H03 | OutGeeked USD 695.00 | ok | ok | ok | correct | pooled page: 695.00, in stock True | page title |
| Rules-only baseline | 1 | H04 | AntoineOnline.com: Online Shopping for Books, Stationery, T… USD 0.33 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H05 | Karizma Megastore USD 680.00 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H06 | COREX USD 14.00 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H07 | Martix Stores USD 180.00 | ok | ok | ok | correct | pooled page: 180.00, in stock True | page title |
| Rules-only baseline | 1 | H08 | - | n/a | unknown | unknown | no pick | - |  |
| Rules-only baseline | 1 | H09 | Abed Tahan USD 1.00 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H10 | Abed Tahan USD 1.00 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H11 | Beirutic USD 725.00 | ok | ok | ok | correct | pooled page: 725.00, in stock True | page title |
| Rules-only baseline | 1 | H12 | Najem Star Call USD 10.00 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H13 | - | n/a | unknown | unknown | no pick | - |  |
| Rules-only baseline | 1 | H14 | Classic Phones USD 4.00 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H15 | Najem Star Call USD 2.00 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H16 | Abed Tahan USD 1.00 | n/a | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |
| Rules-only baseline | 1 | H17 | iSolved IT Solutions USD 150.00 | wrong | ok | ok | wrong | pooled page: 150.00, in stock True | page title names an excluded variant |
| Rules-only baseline | 1 | H18 | 961Souq USD 255.00 | n/a | ok | ok | correct | pooled page: 255.00, in stock True |  |
| Rules-only baseline | 1 | H19 | - | n/a | unknown | unknown | no pick | - |  |
| Rules-only baseline | 1 | H20 | Abed Tahan USD 1.00 | unknown | unknown | unknown | unverifiable | - | no same-day evidence for the top pick |

## Independent cross-check of TechScout top picks

Pass-1 TechScout top picks whose page #307 also fact-checked on 30 Nov (a check TechScout did not make). Times differ by up to a few hours, so a difference may be price drift.

| Design | Request | Shop | Run price | Fact-check price | Agree |
|---|---|---|---:|---:|---|
| A | H01 | OutGeeked | 1000.00 | 1000.00 | True |
| A | H07 | Technodel | 180.00 | 180 | True |
| A | H11 | Beirutic | 725.00 | 725 | True |
| A | H15 | Abed Tahan | 432.00 | 432 | True |
| A | H15 | Abed Tahan | 432.00 | 432 | True |
| C | H01 | OutGeeked | 1000.00 | 1000.00 | True |
| C | H11 | Beirutic | 725.00 | 725 | True |
| C | H15 | Abed Tahan | 432.00 | 432 | True |
| C | H15 | Abed Tahan | 432.00 | 432 | True |
