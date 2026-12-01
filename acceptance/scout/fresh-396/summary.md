# Demo and fresh-case runs on the hosted build (#396)

Written by `python eval/fresh_396.py`. Design A on the hosted demo page, through the same API as the browser.
Prices are listed prices before VAT and delivery. "As expected" checks only the final status and the hard
ceiling (no USD match above it). "Fallback" means the model did not finish its review and the buyer got
the related listings read in the run, never confirmed matches. Each offer, its evidence and the model
calls are in the run files under `runs/`; they are not graded here.

| Id | Kind | Request | Run | Status | Matches shown | Time, calls, shop requests, USD | As expected |
| --- | --- | --- | --- | --- | --- | --- | --- |
| READY-1 | exact model | Sony WH-CH520 headphones under $50 | `scout-20261201T095126-266246` | offers | Classic Phones USD 31.00 (best, complete); Abed Tahan USD 39.00 (best, complete); Mobileleb USD 42.00 (best, complete) | 40.6 s, 2 calls, 46 requests, USD 0.0436315 | yes |
| READY-2 | needs-based, Arabizi | baddi laptop jdid lal jem3a, 16GB RAM, ma baddi edfa3 aktar men 700$ | `scout-20261201T095209-262c02` | offers (fallback: review not finished) | Abed Tahan USD 649.00 (alternative, not complete); Technodel USD 685.00 (alternative, not complete); Karizma Megastore USD 699.00 (alternative, not complete) | 101.9 s, 5 calls, 44 requests, USD 0.0488585 | yes |
| READY-3 | clarifying question | I need a good phone | `scout-20261201T095353-34c7e3` | clarify | none | 5.0 s, 1 calls, 0 requests, USD 0.0047655 | yes |
| READY-3-answer | clarifying question | For photos and WhatsApp, new, under $400 | `scout-20261201T095400-440170` | offers (fallback: review not finished) | Classic Phones USD 395.00 (alternative, not complete) | 114.5 s, 6 calls, 76 requests, USD 0.0934115 | yes |
| READY-4 | honest refusal | Find me a new PS5 | `scout-20261201T095607-f1e1df` | out_of_scope | none | 0.0 s, 0 calls, 0 requests, USD 0 | yes |
| FRESH-1 | exact model | New Samsung Galaxy A26 128GB, which shop is cheapest? | `scout-20261201T095613-4e4b84` | offers | Classic Phones USD 247.00 (best, complete) | 57.6 s, 4 calls, 55 requests, USD 0.1188445 | yes |
| FRESH-2 | needs-based, hard ceiling | A 24 inch monitor for my son's homework, under $120 | `scout-20261201T095715-e8f3c2` | offers (fallback: review not finished) | Compuline USD 70.00 (alternative, not complete) | 100.7 s, 5 calls, 45 requests, USD 0.0338285 | yes |
| FRESH-3 | exact model, Arabic | بدي آيباد A16 جديد ١٢٨ جيجا، وين أرخص سعر؟ | `scout-20261201T095859-212b23` | offers (fallback: review not finished) | 961Souq USD 427.00 (alternative, not complete); Mediatech USD 435.00 (alternative, not complete); Mobileleb USD 458.00 (alternative, not complete); Macrotronics USD 480.70 (alternative, not complete) | 99.2 s, 5 calls, 50 requests, USD 0.0352485 | yes |
| FRESH-4 | exact model, 'around' is a preference | Honor Pad X9 for my mom to watch videos, around $180 | `scout-20261201T100043-439411` | checked_unavailable | none | 55.9 s, 4 calls, 73 requests, USD 0.132447 | yes |
| FRESH-5 | needs-based, hard ceiling | Lenovo laptop for an engineering student, 16GB RAM, under $900 | `scout-20261201T100142-c5e076` | offers | Technodel USD 685.00 (best, complete); Martix Stores USD 850.00 (best, complete); IT Promax USD 850.00 (best, complete) | 44.1 s, 3 calls, 43 requests, USD 0.105519 | yes |

## Replies the buyer saw

**FRESH-1** (`scout-20261201T095613-4e4b84`)

> Classic Phones is the cheapest shop I found with the Samsung Galaxy A26 128GB in stock online, at $247.00. The listing doesn’t say whether it’s brand new, so confirm it’s sealed before ordering. Najem Star Call ($195.00), OutGeeked ($199.00), and Beytech ($225.00) list it for less, but their checked 128GB variants are out of stock. These are listed prices before delivery and VAT. I couldn't verify these are new; the shop doesn't say: Classic Phones. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**FRESH-2** (`scout-20261201T095715-e8f3c2`)

> The assistant could not finish its review in time. These related listings were read in this run; check the exact model and options before buying. Prices are the listed prices, before VAT and delivery. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**FRESH-3** (`scout-20261201T095859-212b23`)

> لم يتمكن المساعد من إنهاء المراجعة في الوقت المحدد. هذه منتجات قريبة قرأها في هذا البحث؛ تحقق من الموديل والخيارات بالضبط قبل الشراء. الأسعار هي الأسعار المعلنة في المتاجر، قبل الضريبة والتوصيل. تم البحث مباشرة في مواقع هذه المتاجر لعدم توفر فهرس حديث لها: Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. تم البحث في فهرس أقدم (لا يوجد فهرس حديث، والمتجر لا يتيح البحث المباشر): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**FRESH-4** (`scout-20261201T100043-439411`)

> No suitable offer could be confirmed at the shops checked. Checked but out of stock: Najem Star Call: Honor Pad X9 4GB 128GB With Cover (USD 165.00) Closest alternatives found (not the product you asked for; how each differs is noted): - OutGeeked: Honor Pad X8b WiFi 4GB/128GB - USD 218.00 listed. Differs: Honor Pad X9. Open questions: new condition is not stated by the shop Prices are the listed prices, before VAT and delivery. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**FRESH-5** (`scout-20261201T100142-c5e076`)

> I found three Lenovo laptops with 16GB RAM under $900. All three are listed as new and in stock online. • **Lenovo LOQ — Martix Stores, $850.00:** Best if your courses involve 3D CAD. Its dedicated RTX 4050 has 6GB of graphics memory. It’s listed with DOS, so budget for Windows if your software requires it. • **Lenovo IdeaPad Slim 5 — IT Promax, $850.00:** Best all-rounder for coding, MATLAB coursework, and light CAD. It has a Ryzen AI 7 350, a 1TB SSD, and integrated Radeon 860M graphics. • **Lenovo IdeaPad Slim 3 — Technodel, $685.00:** Best value for programming, reports, and 2D drafting. It has a Core i5-13420H and a 512GB SSD. Check your department’s software requirements before buying. If you don’t need dedicated graphics, I’d choose the Slim 5 or save money with the Slim 3. These are listed prices before delivery and VAT. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**READY-1** (`scout-20261201T095126-266246`)

> I found three in-stock Sony WH-CH520 offers under $50: • Classic Phones — $31.00 for white, the lowest price I found. The variant says white, but the description says black, so double-check the color before ordering. • Abed Tahan — $39.00 for black. • Mobileleb — $42.00 for black, explicitly listed as brand new. I’d pick Mobileleb if you want a listing that confirms it’s new. Classic Phones and Abed Tahan don’t state the condition. These are listed prices before delivery and VAT. I couldn't verify these are new; the shop doesn't say: Classic Phones, Abed Tahan. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**READY-2** (`scout-20261201T095209-262c02`)

> Ma la72a2t khallis el muraj3a 3al wa2t. Hawde listings 2arib 2reton bhal ba7s; t2akkad mn el model wel options abel ma techtere. Hayde l as3ar l ma3rouda bel mahallet, abel el TVA wel delivery. Fattashna direct 3al site, ma fi catalogue jdid la: Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Fattashna b catalogue a2dam (ma fi wa7ad jdid, wel mahal ma fi ba7s direct): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**READY-3-answer** (`scout-20261201T095400-440170`)

> The assistant could not finish its review in time. These related listings were read in this run; check the exact model and options before buying. Prices are the listed prices, before VAT and delivery. Searched live: no fresh catalogue for Tech Zone, Phonefinity, DR. PC, Beirutic, Afif Itani. Searched in an older catalogue (no fresh one, and the shop has no live search): PrimeLeb, AS Store, MT Store (Xiaomi), Expert Mobile.

**READY-3** (`scout-20261201T095353-34c7e3`)

> What’s your budget, and what matters most to you in a phone—camera, battery life, gaming, or everyday use?

**READY-4** (`scout-20261201T095607-f1e1df`)

> TechScout doesn't cover game consoles. It compares phones, laptops, tablets, monitors, and headphones and earbuds from Lebanese shops.
