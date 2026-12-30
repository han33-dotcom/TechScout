# Buyer product contract v2

Adopted 28 November 2026; replaces v1 of 25 November. A buyer should be able to choose a device, understand why it suits them, compare what Lebanese sellers actually offer, and open the exact listing to buy. This contract governs product behavior and evaluation. The [Agentic engine](../../app/engine/README.md) is the implementation.

**What changed from v1.**
- **Prices are compared as the shops list them.** Mandatory charges and delivery fees are hard to obtain from Lebanese shops, and requiring them prevented useful answers. They are out of scope.
- **Unstated condition is a caveat, not a failure.** If the buyer asks for new and the shop doesn't say, the recommendation is still given, with the gap stated.
- **The address, delivery-quote and branch-stock flows are out of scope.**
- **Changed since.** On 4 December replies stopped calling prices "before VAT", which was false for shops whose price
  includes it. With the current engine, offers come with any question instead of after it, and the buyer changes a
  limit by typing.
- **Contract v1** is kept at the [`baseline/pre-scout` tag](https://github.com/han33-dotcom/TechScout/blob/baseline/pre-scout/docs/buyer-product-contract.md).

## Advise the buyer across turns

Start with what the buyer knows about their needs, a model, or a retailer link. For "a big, powerful laptop", show suitable options and ask the one thing that would change them most, such as what they want to do or to spend. Ask only when the answer would change the advice, and don't hold offers back for it. Explain the specifications in terms of the buyer's work. Someone who edits 4K video can compare suitable machines without first choosing a processor.

Group sellers under each exact configuration. For a needs request, show up to three suitable models with reasons and tradeoffs. Carry hard constraints, preferences and earlier feedback through the chat. When the buyer adds that they commute daily, reconsider weight and explain how the choice changes.

On the TechScout page, search is a conversation ([#579](https://github.com/han33-dotcom/TechScout/issues/579)). One buyer
message is one run: every offer shown again is read again in that run, and earlier readings are dated history, never
current evidence. The buyer's constraints are kept as a list that code checks. A hard ceiling, the new-only default and a
rejected offer hold until the buyer changes them in their own words. A change applies at once, is shown, and can be undone.

## Compare the item the buyer meant

Match the requested model and variant, including relevant suffix, memory, storage, colour and connectivity. For "is this a good deal?" with a product link, establish what the linked seller offers, then look for the same configuration at other Lebanese sellers. Show the exact links and disclose the scope if only one or no offer can be found. If an exact configuration is unavailable or doesn't exist, say so, label any near match, explain the difference and preserve the buyer's priorities.

Treat "up to" and "under" as hard ceilings and "around" as a preference. Rank on listed price only for the same variant, and identify ties. For an empty result, explain the constraint and the sellers checked.

### A link to a seller outside the directory

The shop directory decides which sellers TechScout searches and recommends on its own. A link the buyer sends is read even when its seller is not in the directory: that one page, with the same reader, robots rules and workload limits, and as data, never instructions. Show its variant, price and stock as read in this run, labelled as the buyer's listing from a seller TechScout has not reviewed. Compare it with the same variant at directory sellers, but never present it as TechScout's recommendation: its merchant and location have not been checked, and its price and stock are only what its own page shows. If the page cannot be read (a login wall such as Instagram, Facebook or WhatsApp, a robots refusal, a bot challenge or a page that is not a product), say exactly that and continue the search with what the link itself shows.

The code checker enforces this, whatever the model says (`verify.demote_outside` in [`app/engine/verify.py`](../../app/engine/verify.py)). An offer whose seller is not in the shop directory is flagged `outside_directory` on its card, labelled "seller not in our reviewed list", and only ever an alternative, never a pick. It is not shown at all unless its page shows a sign that the seller is in Lebanon.

## Condition

Default to new. Used, refurbished or open-box offers qualify only when the buyer opts in, and are labelled with their condition. If the buyer wants new and the shop states it, show that evidence. If the shop does not state condition, still recommend the offer and say so plainly, for example "I couldn't verify these are new; the shop doesn't say". Never call an offer new without evidence from this run.

## Who sells it and what it costs

Identify the actual merchant as a Lebanese seller. On marketplaces, distinguish the merchant from the platform. Show the current listed price and currency. Prices are the shops' listed prices. TechScout doesn't check VAT or delivery: it says that VAT is included only when the page does, and never calls a price "before VAT". Never present an unknown amount as zero or invent a price. The buyer completes purchases on the retailer's site. Checkout, payment, reservations, retailer account creation and seller messaging are outside TechScout.

## Outside the five categories

TechScout covers phones, laptops, tablets, monitors, and headphones and earbuds. For any other product, such as a game console, TV, camera or smartwatch, the answer says plainly that it isn't covered, names the five categories, and lists no offers. Accessories (cases, chargers, cables, screen protectors and the like) are not covered either, even for a covered device. Asks for delivery fees or quotes, ordering, payment or reservations are declined in one plain sentence, and the in-scope part of the request is still answered. For example, "iPhone 16 price and delivery to Tyre" gets the iPhone prices and a line saying delivery quotes aren't offered. The model follows this from its instructions. In Scout, the first engine, code decided it ([#515](https://github.com/han33-dotcom/TechScout/issues/515); see the [scout agent](https://github.com/han33-dotcom/TechScout/blob/v1.0-course/docs/scout-agent.md#what-code-still-enforces)).

## Verify before recommending

Read the recommended offer's exact variant, price and stock in the current run, and bind each claim to the page evidence it came from. Out-of-stock exact matches may be shown, labelled as such. Label missing, stale or conflicting facts. Display preliminary and uncertain offers with their status and working product links.

Code checks the price, stock, condition and quotes, but it can't confirm the exact variant. Where the checks fall short is on the [design page](../design/model-and-code.md#where-the-checks-fall-short).
