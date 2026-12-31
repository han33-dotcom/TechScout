# Why the experiment and Scout `b1801f2` fell short (quick check, 4 Dec 2026)

**Sources:**
- the blind grades in [grades.json](grades.json): verdicts, wrong and unsupported claims, the conversation points C1–C6,
  and the graders' notes;
- each arm's transcripts and run records;
- for one claim, the saved page itself.

Eight items, so these are failure patterns to fix, not rates.

Both arms passed the singles well: the experiment 4 of 4 and `b1801f2` 3 of 4 (strict). Every other shortfall is in the
five-turn conversations.

## The experiment (`agentic`, `3609862`): C06 FAIL, C09 FAIL, C10 PARTIAL, C14 PARTIAL

| # | Cause | Items | What happened | Where to fix |
|---|---|---|---|---|
| E1 | **A "New" badge passed as the condition** | C14 (PARTIAL), C06 (FAIL) | The C-Tech A36 page shows "New" only as a shop badge beside the photo, on related products, and in the shop's slogan "new, used and open box". The agent quoted it and code accepted it: `verify.py` accepts any quote containing "new". In C06 the message said "Classic Phones tags its listing as New" while the offer line said "condition not stated". The checker does not look at condition words in the message | `verify.py`: accept "new" only from a condition field, a spec row or a phrase like "brand new" or "sealed", never a lone badge; check condition words in the message against each pick's condition (Scout's #689 fixed the same fault) |
| E2 | **A passed-over product came back** | C09 (FAIL, C4) | Turn 4: "Can you show me another one?" The agent offered a Lenovo but did not record the HP as set aside. Turn 5 made the HP the final pick again. Code never checks picks against `rejected` | `listing`/`verify`: record a product the buyer moved away from; the checker refuses a pick on the `rejected` list; one prompt line |
| E3 | **Recommendations outside the checked picks** | C06 T3 and T5, C14 T1 | With a new-only list and pages that don't state the condition, the agent recommended products in the message with a link but without making them picks. They therefore had no checked price or facts: the final reply in C06 named M2 with no price. The money check's 1% tolerance also let a "$960" for an unopened shop pass beside a $965 pick | `verify.py`: every product link in the message is a pick or listed as unverified; dollar amounts match a pick's price exactly. Prompt: AGENTS.md allows recommending an offer whose condition isn't stated, with that caveat |
| E4 | **Spec claims from memory** | C09 (unsupported) | "About 0.99 kg" was repeated across turns without a quote; the grader's page extract didn't show it | Prompt: spec claims in the message carry a quote, or are left out |
| E5 | **A shop our reader can't open** | C10 (PARTIAL; PASS when unverified picks count as good) | The final pick came from Mobileleb, which slowed our grading reader. The agent read the page itself, but the evidence must come from the reader | Prefer shops the reader can open when two offers are equal; otherwise not a design fault |

## Scout `b1801f2` (#689): S07 FAIL, C09 FAIL, C10 PARTIAL, C14 PARTIAL

| # | Cause | Items | What happened | Where to fix |
|---|---|---|---|---|
| S1 | **The model-switch gate is still on** | C14 (C2 and C3) | "w el A36 256GB?" got the bare question "Dawwer 3a A36 badal el model bel zabet?". The scripted buyer said "No preference", so the A56 stayed locked. The A17 that fitted the budget was shown only as "not an option", and the final turn ended on "not an option now". #689 applies a typed budget or used opt-in at once, but not a model switch | `conversation.py`: apply a plainly typed model switch at once, as #689 did for budget and used |
| S2 | **"The second one" against numbering that runs across turns** | C10 (C3), C14 (C3) | Cards are numbered across the conversation ((4), (5) …), so "التاني" ("the second") in turn 4 got "Which option do you mean?" (C10), and in C14 "first" and "second" were read by internal ids | `conversation_turn`: read ordinals against the latest reply's list, in the order shown |
| S3 | **Model text claims more than the checks allow** | C09 (FAIL, 3 wrong) | "All three are listed as new and in stock" (the Acer's condition and stock were unconfirmed). "Your budget was under $700" (the buyer said "$700 max", so the $700 ASUS was wrongly excluded). "Couldn't verify the HP's weight" (the page states about 0.99 kg) | Claim checks: group claims ("all three are new") checked per offer; budget wording from the list ("up to" / "max"), never rewritten; "not confirmed" only after the full page text was read |
| S4 | **A code-written check line was wrong** | S07 (FAIL) | Scout's own "Checks: requested 16 GB not in the listed variant" contradicted the listing ("256gb/16R", 16GB RAM) | The variant parser: read "16R" or "/16" as RAM |
| S5 | **A shop our reader can't open** | C10 (the Gadget LB pick unverified) | As E5 | As E5 |

## What both have in common

- **Singles are solid; conversations are where both lose:** C2, C3 and C4 for Scout, C4 and C5 for the experiment.
- **Condition and "not confirmed" claims** still cause most wrong claims: E1 and S3.
- **Shops that slow our reader** (Mobileleb, Gadget LB, Classic Phones) cost both arms unverified picks.

## Fixes ranked by what they would have changed on these items

1. **Experiment:**
   - E1, condition evidence and message condition words: C06 → PASS likely, C14 → PASS likely.
   - E2, rejected products: C09 → PASS likely.
   - E3, links and exact amounts: fewer unsupported claims.
2. **Scout:**
   - S1, apply a typed model switch: C14 likely PASS.
   - S2, ordinals by the latest list: C10 → PASS likely.
   - S3 and S4, claim and variant checks: C09 and S07 → PASS likely.

Each is a fix to code or one prompt line, shaped by these 8 items. Applying any of them before stage 1 would be tuning
on items already seen, so it must be done before the stage 1 items are run and recorded by amendment. Stage 1's new
items would then test whether the fixes generalise.
