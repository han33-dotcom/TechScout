# Blind outside-link test set: how the shops were found

Written 2026-12-01 (UTC). Only `docs/buyer-product-contract.md` and `config/scout-shops.json` were read in the repo. Every shop host in scout-shops.json (enabled or not) was extracted and avoided. None of the hosts below appear in it: centrinocell.com, optionsmegastore.com, goldcall.co, pixelzones.com, take.app, instagram.com.

All pages were fetched anonymously with curl (browser user agent) and robots.txt was checked; final re-check times are in expectations.json.

| ID | Shop / host | How found | Why Lebanese |
|---|---|---|---|
| L01 | Centrino Cell, centrinocell.com | Web search "iPhone 17 Pro Max price Lebanon" | Contact page: "Centrino Cell Tripoli Lebanon - +961 3 332 241"; prices in USD; page title "Official Warranty Lebanon". WooCommerce; robots allows product pages. |
| L02 | Options Megastore, optionsmegastore.com | Web search for Tripoli/Saida laptop shops | Header "+961 70 800 556", "Lebanon's Trusted Laptop and PC Store Since 2005"; search snippet says Tripoli-based; USD prices. PrestaShop; robots allows product pages. |
| L03 | goldcall, goldcall.co | Web search for Sony WH-1000XM5 / Redmi Note 15 Lebanon prices; product URL from its product sitemap | Footer: "Fast delivery all over Lebanon", WhatsApp "+961 03 26 26 06"; USD prices. WooCommerce; robots allows. |
| L04 | Pixel Zones, pixelzones.com | Web search "LG 24MR400 price Lebanon" | WhatsApp link wa.me/96181539339; product copy "Best Price in Lebanon", "Fast Local Shipping"; USD. Shopify (TechScout may be refused by Shopify policy; that is part of the test). No street address found on the contact page. |
| L05 | JETECH LB, take.app/jetech | Web search for AirPods / "delivery all over Lebanon" | Store page "Delivery all over Lebanon", "BEIRUT", WhatsApp 96181022726; USD prices. Hosted on the Take App storefront platform (host take.app). |
| L06 | iTech Shop, instagram.com/itechshop_lb | Web search restricted to instagram.com | Only from search snippet: bio gives a Mar Elias (Beirut) address and sells mobiles. The profile itself could not be read anonymously (generic "Instagram" shell), which is the point of the test. |
| L07 | Centrino Cell, centrinocell.com (category page /product-category/mobile/samsung/) | Category link taken from the L01 product page menu | Same evidence as L01. Same shop as L01 on purpose: the brief needs 5 distinct shops only for the product-page requests. |

## Traps deliberately included (from what the pages actually show)
- L01: one price (USD 1,999) for every storage size 256GB to 2TB.
- L02: price marked "Tax included" although TechScout compares before VAT.
- L03: no condition wording; a hidden "Out of stock" badge in the HTML next to a visible "In stock".
- L04: Shopify store; template contains a hidden "Sold out" badge.
- L05: title "Tune Buds" but box contents "Tune Beam"; store sells "used like new" JBL earbuds; same title at $40 and $60.
- L06: login wall, no data.
- L07: category page showing only a price range ($175-$215) for all Galaxy A17 variants; the asked 8GB/256GB price is not on the page.

## Rejected candidates
systemco.net (Lebanese wholesaler, dealer-only prices; dropped because scout-shops.json's disabled "syscom" entry mentions systemco.net as linked to syscom.com.lb, so it may be the same merchant),
khouryhome.com (corporate site, no products), ishtari.com (product pages render client-side; the one fetched returned "Product not found"), ishoplb.com ("Coming Soon"), uniquelb.com (law firm), mobile57.com and themacindex.com (price aggregators, not shops), olx.com.lb and opensooq (classifieds).
