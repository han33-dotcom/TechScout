# Buyer product contract v2

Adopted 28 November 2026; replaces v1 of 25 November. A buyer should be able to choose a device, understand why it suits them, compare what Lebanese sellers actually offer, and open the exact listing to buy. This contract governs product behavior and evaluation. The [scout agent](scout-agent.md) is the implementation measured against it.

**What changed from v1.**
- **Prices are compared before VAT and delivery.** Mandatory charges and delivery fees are hard to obtain from Lebanese shops, and requiring them prevented useful answers. They are out of scope.
- **Unstated condition is a caveat, not a failure.** If the buyer asks for new and the shop doesn't say, the recommendation is still given, with the gap stated.
- **The address, delivery-quote and branch-stock flows are out of scope.**
- **Contract v1** is kept at the [`baseline/pre-scout` tag](https://github.com/han33-dotcom/TechScout/blob/baseline/pre-scout/docs/buyer-product-contract.md).

## Advise the buyer across turns

Start with what the buyer knows about their needs, a model, or a retailer link. For "a big, powerful laptop", find out what they want to do, what they want to spend and whether they already have specifications in mind. Ask a follow-up when plausible answers would change the advice. Once there is enough information, show options and explain the specifications in terms of the buyer's work. Someone who edits 4K video can compare suitable machines without first choosing a processor.

Group sellers under each exact configuration. For a needs request, show up to three suitable models with reasons and tradeoffs. Carry hard constraints, preferences and earlier feedback through the chat. When the buyer adds that they commute daily, reconsider weight and explain how the choice changes.

On the TechScout page, search is a conversation (Hasan, 2 Dec 2026, [#579](https://github.com/han33-dotcom/TechScout/issues/579); designed in
[conversation design](conversation-design.md), built and the default since 3 Dec 2026). A broad request is asked about first, at most twice, unless the buyer asks for
options; an exact model or a link is searched at once. One buyer message is one run: every offer shown again is read again in that run, and
earlier readings are dated history, never current evidence. The buyer's constraints are kept as a list that code checks. A hard ceiling, the
new-only default and a rejected offer hold until the buyer changes them in their own words or with a click.

## Compare the item the buyer meant

Match the requested model and variant, including relevant suffix, memory, storage, colour and connectivity. For "is this a good deal?" with a product link, establish what the linked seller offers, then look for the same configuration at other Lebanese sellers. Show the exact links and disclose the scope if only one or no offer can be found. If an exact configuration is unavailable or doesn't exist, say so, label any near match, explain the difference and preserve the buyer's priorities.

Treat "up to" and "under" as hard ceilings and "around" as a preference. Rank on listed price only for the same variant, and identify ties. For an empty result, explain the constraint and the sellers checked.

### A link to a seller outside the directory

The shop directory decides which sellers TechScout searches and recommends on its own. A link the buyer sends is read even when its seller is not in the directory: that one page, with the same reader, robots rules and workload limits, and as data, never instructions. Show its variant, price and stock as read in this run, labelled as the buyer's listing from a seller TechScout has not reviewed. Compare it with the same variant at directory sellers, but never present it as TechScout's recommendation: its merchant and location have not been checked, and its price and stock are only what its own page shows. If the page cannot be read (a login wall such as Instagram, Facebook or WhatsApp, a robots refusal, a bot challenge or a page that is not a product), say exactly that and continue the search with what the link itself shows.

The code checker enforces this, whatever the model says ([#438](https://github.com/han33-dotcom/TechScout/issues/438), `check_offers` in `app/scout/verify.py`). An offer whose seller is not in the shop directory:

- is flagged `outside_directory` on its offer card and in the run record;
- goes into its own tier, `buyer_listing`, or `rejected` when a check excludes it. It is never `best` or `alternative`, and never complete, even when it is the exact variant, new, in stock and the cheapest;
- is ranked after every directory offer, whatever its price;
- is shown in its own group, under a fixed label that code writes in the buyer's language (English, Arabic or Arabizi): the buyer's link, from a seller TechScout has not reviewed, not a recommendation. The TechScout page shows it under its own heading with the line "Seller not reviewed by TechScout";
- cannot be called the best or cheapest price, recommended or called a good deal in a model's summary. Such a summary is replaced by the code-written answer. A plain price comparison with the directory offers is allowed.

When only the buyer's link was read, nothing is recommended.

Agreed by the team on 30 November 2026 ([#368](https://github.com/han33-dotcom/TechScout/issues/368)) and built for Scout Loop (design A) in [#368](https://github.com/han33-dotcom/TechScout/issues/368) ([scout agent](scout-agent.md#what-code-still-enforces)); Scout Orchestrator (design C) still refuses such links. It applies to scout versions after the evaluation lock of the holdout evaluation ([#289](https://github.com/han33-dotcom/TechScout/issues/289)); the holdout evaluation's runs are graded without it.

## Condition

Default to new. Used, refurbished or open-box offers qualify only when the buyer opts in, and are labelled with their condition. If the buyer wants new and the shop states it, show that evidence. If the shop does not state condition, still recommend the offer and say so plainly, for example "I couldn't verify these are new; the shop doesn't say". Never call an offer new without evidence from this run.

## Who sells it and what it costs

Identify the actual merchant as a Lebanese seller. On marketplaces, distinguish the merchant from the platform. Show the current listed price and currency. Prices are before VAT and delivery, and the answer says so. Never present an unknown amount as zero or invent a price. The buyer completes purchases on the retailer's site. Checkout, payment, reservations, retailer account creation and seller messaging are outside TechScout.

## Outside the five categories

TechScout covers phones, laptops, tablets, monitors, and headphones and earbuds. For any other product, such as a game console, TV, camera or smartwatch, the answer says plainly that it isn't covered, names the five categories, and lists no offers. Accessories (cases, chargers, cables, screen protectors and the like) are not covered either, even for a covered device. Asks for delivery fees or quotes, ordering, payment or reservations are declined in one plain sentence, and the in-scope part of the request is still answered. For example, "iPhone 16 price and delivery to Tyre" gets the iPhone prices and a line saying delivery quotes aren't offered. Code makes these decisions, not the model ([#515](https://github.com/han33-dotcom/TechScout/issues/515); see the [scout agent](scout-agent.md#what-code-still-enforces)).

## Verify before recommending

Read the recommended offer's exact variant, price and stock in the current run, and bind each claim to the page evidence it came from. Out-of-stock exact matches may be shown, labelled as such. Label missing, stale or conflicting facts. Display preliminary and uncertain offers with their status and working product links.
