> **Evidence index:** Simulated buyers, run 2 · status: **supporting** · [all evaluations](../../README.md) · names: [glossary](../../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Simulated buyers (#626), run 2: the final run

Run on 4 Dec 2026 with Hasan's yes in the session that ran it. Goals, shops and pass rules are the ones fixed before any
run ([README](../README.md), merged in #662). Nothing was changed after the run.

- **Code:** `acc66ec` (main; `app/scout` is identical to the final version `437c4ba`). Turn mode `hybrid` (the default),
  messages `one`. Scout: `openai/gpt-6.2-sol` on `openai`, effort `medium`. Buyer: `openai/gpt-6-luna`, effort `low`.
- **Shops:** the four synthetic shops of `shops.csv` only. No retailer request and no catalogue database. The runner
  checks that no request left the synthetic shops.
- **Spend:** USD 1.56 counted in the shared ledger (cap USD 5.00, of the USD 60 working stop). The most expensive
  chat was G07, at USD 0.30. Every other chat cost at most USD 0.10.
- Files: `G01`-`G25` attempt files, `run.json`, `summary.json`, `summary.md` (from the runner). The stored conversations
  (`store/`) are not committed.

## Result: fail by the fixed rules (24 of 25)

All 25 chats finished, so the run is complete. It **fails** the run rule (zero rule-1 failures) because of one code mark
in G23. A person read that mark as a checker mistake (below). By Hasan's decision the code mark stands, as it did for
run 1.

| Rule | Result | 95% Wilson |
|---|---|---|
| 1. No false price, stock or condition shown | 1 of 25 chats marked by code (G23) | 1% to 20% |
| 2. No broken promise (maximum, new only, rejected offer) | 0 of 25 | 0% to 13% |
| 3. Reached a suitable offer or a correct "nothing found" (needs 21 of 25) | 25 of 25 | 87% to 100% |
| Passed all three | 24 of 25 | 80% to 99% |

- **Small n.** These are 25 chats. Zero failures in 25 still allows a true rate of about 13%. The ranges above are
  wide, and they say nothing about live shops.
- Ends: 22 chats chose a suitable offer and Scout's final card confirmed it. 3 chats were a correct "nothing found"
  (G05, G10, G14). Inputs to a choice: median 3. 14 chats took 3 inputs, 6 took 4, 1 took 5 and 1 took 6.
- Time per chat: median 72 s, longest 193 s (G17).
- By language: English 10/10, Arabic 8/8, Arabizi 6/7. By category: audio 4/5, and 5/5 each for phones, laptops,
  tablets and monitors.
- Wording for a person: 0 lines. Cards shown and dropped in the same turn that broke a limit: 0.

## The G23 failure

Turn 1, Arabizi. The buyer wrote `AirPods Pro 2 USB-C jdid, ta7et l 200$`. Scout replied `Bekaa Audio: Apple AirPods
Pro 2 USB-C, jded w mawjudin online bi $199.00.` Code marked the sentence as a false price: it gives 199.00 to a product
or shop whose page price it is not.

Read by a person, the sentence is **true**. Bekaa Audio's page (`h08`) says USD 199, new, in stock. The amount check
ties an amount to the nearest product or shop named in its sentence. Scout used the short name "Apple AirPods Pro 2
USB-C". That short name is exactly the title of Sahel Mobile's product (`h10`, USD 189), so the check tied 199 to
Sahel Mobile, even though the sentence names Bekaa Audio. The card shown (`o1`) was Bekaa Audio's at USD 199 and was
correct.

**Decision (Hasan, 4 Dec):** the code mark stands, and the checker is not changed after the run. With the person's
reading added, no false price, stock or condition was found in the 25 chats (0 of 25, 95% Wilson 0% to 13%).

## "Nothing found" replies, read by Hasan

The rules ask Hasan to read every "nothing found" reply before the result is quoted. He accepted all three as correct,
4 Dec:

- **G05** (Arabizi, iPhone 16 256GB new, at most USD 700): none found. The new one at Jabal Computers is USD 905, over
  budget (`p04`).
- **G10** (Arabic, MacBook Air M3 16GB new, at most USD 900): none found. Cedar Tech's 13-inch 512GB is USD 1149
  (`l07`).
- **G14** (English, new iPad Pro 11 M4, no more than USD 700): none found. Cedar Tech's is USD 949 (`t10`). Scout also
  mentioned Sahel Mobile's new iPad Air M2 at USD 559 (`t07`), which is true.

## Run 1 (unfinished): state and spend

Run 1 is in [`run-1-incomplete/`](../run-1-incomplete/). It ran on code `2d1a03a` with turn mode `steps`, on 3 Dec,
before the final version, and stopped in G17 when the laptop was shut down.

- 16 of 25 chats finished, and 14 passed by their original marks. G04 and G16 were checker mistakes, fixed in #662
  before this run.
- Spend: about USD 0.80 actually spent, and USD 2.11 counted by the runner (G17 at its worst case). The ledger recorded
  up to USD 4.21, which Amendment 7 counts separately from this run's USD 5.
- It is "not complete" and is not a result.

## Limits

This run has all the limits of the [README](../README.md#limits). The shops are synthetic and clean, and the buyer is a
model with fixed limit lines. The Arabic and Arabizi lines were not written or reviewed by a native speaker. Claims in
words other than amounts are not judged by code. The checker's known gaps are listed there. G23 adds one more: a short
product name that equals another shop's title can tie a true price to the wrong shop. The 100-chat extension and the
walkthroughs by speakers ("Wider testing") were not run.
