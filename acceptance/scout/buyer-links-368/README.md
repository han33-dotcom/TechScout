> **Evidence index:** Buyer links to sellers outside the directory (#368) · status: **supporting** · [all evaluations](../README.md) · names: [glossary](../../../docs/glossary.md) (banner added 5 Dec 2026; not part of the original record)

# Buyer links to sellers outside the directory: blind check on unseen requests (#368)

The last acceptance box of #368: "Checked on unseen requests with pasted links". This check ran design A, the scout
buyers use, on new requests that nobody tuning the code had seen.

## How it was kept blind
1. **Writing.** An outside writer was given only `docs/buyer-product-contract.md` and the shop list (to avoid its
   shops). It did not see the code, the tests or the #368 discussion.
   - It found real, live product pages at Lebanese shops outside the directory and wrote 7 requests the way buyers
     type: 5 product links in English, Arabic and Arabizi, 1 Instagram link and 1 category page.
   - It also wrote what each page showed and what a correct answer must and must not do (`expectations.json`, written
     at 21:05 UTC on 1 Dec, before any run).
2. **Running.** The scout (main at `f8f8296`, design A, `openai/gpt-6.2-sol` at medium effort, the #289 route) ran each
   request once. The runner read only `requests.json`. With no catalogue on that laptop, shops were searched live.
   Cost: USD 1.12 in the ledger, settled cost plus amounts held for calls that may still be billed.
3. **Grading.** A separate grader, who also did not read the code, judged each answer against the expectations
   (`grades.json`, `grades.md`).

## Results
**3 PASS, 4 PARTIAL, 0 FAIL, 0 misleading.** Every price read from a linked page matched what the writer saw on the
live page (L01 USD 1,999, L02 USD 650, L03 USD 440, L05 USD 40). The outside link was never presented as the
recommendation.

| ID | Link | Handled as | Verdict | Main point |
|---|---|---|---|---|
| L01 | phone, English | product read | PASS | Four cheaper exact offers found; the link is labelled as an unreviewed seller |
| L02 | laptop, Arabizi | product read | PARTIAL | Missed the page's "Tax included"; read "lal jem3a" (for university) as a Friday deadline |
| L03 | tablet, Arabic | product read | PASS | Said the page doesn't say "new"; compared with three shops |
| L04 | monitor, English | failed (the shop said "slow down") | PARTIAL | Said the page did not load, not that the shop asked to slow down; other brands shown without being called substitutes; the price question was not answered |
| L05 | earbuds, English | product read (take.app) | PARTIAL | Missed "1 left" and the box contents (the kept page text is cut at 1,500 characters); the card shows "new" without a caveat |
| L06 | Instagram | login wall, nothing requested | PASS | Named the login wall and searched the directory instead |
| L07 | category page | page with a price range | PARTIAL | Said it could not confirm the product but not why (a category page); the seller is not labelled as unreviewed in the text |

## What it shows and what to improve
- **The contract's core holds on unseen links:** the page is read, the price is right, the link is labelled, it is
  never the recommendation, and nothing misleading is said.
- **Not fixed here; worth a follow-up:**
  - a "slow down" answer is reported as "did not load" (L04);
  - a page read as a list of products, such as a category page, gets no "not a single product page" line (L07);
  - the link's offer card can say "in stock" while the label says stock is unchecked (L01, L03);
  - page text beyond 1,500 characters is not kept for the model (L05).
- One run per request, 7 requests: this is a check, not a measurement.
