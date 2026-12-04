"""The buyer's language for the lines code writes itself (#287).

The model answers in the buyer's language when it writes the summary. Code writes the answer when the
summary is replaced (it named an unverified amount or claim), when the pipeline's template writes it, and on every
fallback. Those fixed lines come from this table in English, Arabic or Arabizi (Lebanese Arabic in Latin
letters), chosen from the request text. Shop titles and the checker's per-offer details stay as published.
"""
from __future__ import annotations

import re

ARABIC_LETTER = re.compile(r'[؀-ۿ]')
# A digit inside a Latin word stands for an Arabic letter in Arabizi (3 = ع, 2 = ء, 7 = ح, 5 = خ): "ha2o", "3a".
# Product codes are not Arabizi: "5G", "M3", "S24", "2TB", "5GHz", "3rd", "PS5" never count.
ARABIZI_DIGIT_WORD = re.compile(
    r'\b[a-z]+[2357][a-z]+\b'                       # se3er, a7san, ha2o
    r'|\b[a-z]{2,}[2357]\b(?<!ps5)'                 # la2, wa2 (not one-letter chip names such as M3)
    r'|\b[2357](?!(?:gb|tb|mb|ghz|hz|mp|mm|th|nd|rd|st|pin|way|ds)\b)[a-z]{2,}\b',   # 3al, 7ada, 2adesh
    re.IGNORECASE)
ARABIZI_WORDS = {
    'baddi', 'badde', 'bade', 'bedde', 'adesh', 'adde', 'addeh', 'addesh', 'shu', 'chou', 'shou', 'jdid', 'jdide',
    'jdide', 'kif', 'keef', 'hek', 'hayda', 'hayde', 'fi', 'fe', 'ma', 'mish', 'mesh', 'kteer', 'ktir', 'mni7',
    'w', 'aw', 'la', 'ya', 'yalla', 'se3er', 'sa3er', 'si3er',
    'mosta3mal', 'mesta3mal', 'ma3', 'men', 'mn', 'ana', 'enta', 'inta', 'hiye', 'huwe', 'bas', 'kamen',
}
LINK = re.compile(r'https?://\S+', re.IGNORECASE)
ENGLISH_HINTS = {'the', 'and', 'with', 'for', 'what', 'how', 'much', 'price', 'need', 'want', 'is', 'are', 'new',
                 'find', 'me', 'compare', 'cheapest', 'which', 'under', 'around', 'up', 'to'}


def detect(text: str | None) -> str:
    """'ar' for Arabic script, 'arabizi' for Lebanese Arabic in Latin letters, else 'en'. Links are not words: a
    pasted product address ("…/galaxy-a55-5g-8gb") never decides the language (#368)."""
    text = LINK.sub(' ', text or '')
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if ARABIC_LETTER.match(c)) * 2 >= len(letters):
        return 'ar'
    words = re.findall(r'[a-z0-9]+', text.lower())
    if not words:
        return 'en'
    arabizi = sum(1 for w in words if w in ARABIZI_WORDS) + 2 * len(ARABIZI_DIGIT_WORD.findall(text))
    english = sum(1 for w in words if w in ENGLISH_HINTS)
    return 'arabizi' if arabizi >= 2 and arabizi > english else 'en'


TEXT = {
    'scope': {
        'en': "Prices are the shops' listed prices as shown. We don't check VAT or delivery.",
        'ar': 'الأسعار هي الأسعار المعلنة في المتاجر كما هي. لا نتحقق من الضريبة أو التوصيل.',
        'arabizi': 'Hayde l as3ar l ma3rouda bel mahallet metel ma hiye. Ma mnet2akkad men el TVA wala el delivery.',
    },
    'scope_pipeline': {
        'en': "Prices are the shops' listed prices as shown. We don't check VAT or delivery. You buy on the shop's own site.",
        'ar': 'الأسعار هي الأسعار المعلنة في المتاجر كما هي. لا نتحقق من الضريبة أو التوصيل. الشراء يتم على موقع المتجر نفسه.',
        'arabizi': 'Hayde l as3ar l ma3rouda bel mahallet metel ma hiye. Ma mnet2akkad men el TVA wala el delivery. Btechtere 3a site el mahal nafso.',
    },
    'unstated': {
        'en': "I couldn't confirm from the shop pages that these are new: {shops}.",
        'ar': 'لم أتمكن من التأكد من صفحات المتاجر أنها جديدة: {shops}.',
        'arabizi': "Ma 2deret et2akkad men safhet el mahal enno jdid: {shops}.",
    },
    'none_confirmed': {
        'en': 'No suitable offer could be confirmed at the shops checked.',
        'ar': 'لم أتمكن من تأكيد أي عرض مناسب في المتاجر التي تحققت منها.',
        'arabizi': 'Ma 2deret akked ay 3ard mnese bel mahallet li checkayton.',
    },
    'checked_offers': {'en': 'Checked offers:', 'ar': 'العروض التي تحققت منها:', 'arabizi': 'El 3rud li checkayton:'},
    'open_questions': {'en': 'Open questions', 'ar': 'ما زال غير مؤكد', 'arabizi': 'Ba3d mesh makkad'},
    'fallback_related': {
        'en': ('The assistant could not finish its review in time. These related listings were read in this run; '
               'check the exact model and options before buying.'),
        'ar': ('لم يتمكن المساعد من إنهاء المراجعة في الوقت المحدد. هذه منتجات قريبة قرأها في هذا البحث؛ '
               'تحقق من الموديل والخيارات بالضبط قبل الشراء.'),
        'arabizi': ("Ma la72a2t khallis el muraj3a 3al wa2t. Hawde listings 2arib 2reton bhal ba7s; "
                    "t2akkad mn el model wel options abel ma techtere."),
    },
    'fallback_leads': {
        'en': ('The assistant could not finish its review in time, so nothing below has been checked. '
               'Its searches found these leads (price, stock and fit unverified): {names}.'),
        'ar': ('لم يتمكن المساعد من إنهاء المراجعة في الوقت المحدد، لذلك لم يتم التحقق من أي شيء أدناه. '
               'وجد البحث هذه النتائج (السعر والتوفر والمطابقة غير مؤكدة): {names}.'),
        'arabizi': ("Ma la72a2t khallis el muraj3a 3al wa2t, fa wala shi ta7t mchakkak fi. "
                    "El ba7s la2a hawde (el se3er, el stock w iza bimechou mesh makkadin): {names}."),
    },
    'fallback_none': {
        'en': 'The assistant could not finish its review in time and has no checked listing to show.',
        'ar': 'لم يتمكن المساعد من إنهاء المراجعة في الوقت المحدد وليس لديه أي منتج تم التحقق منه.',
        'arabizi': 'Ma la72a2t khallis el muraj3a 3al wa2t, w ma fi wala listing mchakkak fi.',
    },
    # The fallback names why the model gave no answer (#429). The three lines above are the time cause; for any
    # other cause, one of these opening sentences is followed by the matching fallback_rest_* line.
    'fallback_budget': {
        'en': "The assistant stopped early: TechScout's spending limit for AI calls was reached.",
        'ar': 'توقف المساعد قبل أن يُنهي المراجعة: تم بلوغ حد الإنفاق المخصص لاستخدام الذكاء الاصطناعي في TechScout.',
        'arabizi': "Wa2aft abel ma khallis el muraj3a: TechScout wosel la 7ad el masrouf taba3 el AI.",
    },
    'fallback_replies': {
        'en': "The assistant's replies could not be used, so it could not finish its review.",
        'ar': 'لم يكن بالإمكان استخدام ردود المساعد، لذلك لم يتمكن من إنهاء المراجعة.',
        'arabizi': "El rudud li tal3o ma ken fina nesta3mela, fa ma 2deret khallis el muraj3a.",
    },
    'fallback_service': {
        'en': 'The AI service failed for this search, so the assistant could not finish its review.',
        'ar': 'تعذّر استخدام خدمة الذكاء الاصطناعي في هذا البحث، لذلك لم يتمكن المساعد من إنهاء المراجعة.',
        'arabizi': "Khedmet el AI ma zabatet bhal ba7s, fa ma 2deret khallis el muraj3a.",
    },
    'fallback_rest_related': {
        'en': 'These related listings were read in this run; check the exact model and options before buying.',
        'ar': 'هذه منتجات قريبة قرأها في هذا البحث؛ تحقق من الموديل والخيارات بالضبط قبل الشراء.',
        'arabizi': "Hawde listings 2arib 2reton bhal ba7s; t2akkad mn el model wel options abel ma techtere.",
    },
    'fallback_rest_leads': {
        'en': ('Nothing below has been checked. Its searches found these leads (price, stock and fit unverified): '
               '{names}.'),
        'ar': 'لم يتم التحقق من أي شيء أدناه. وجد البحث هذه النتائج (السعر والتوفر والمطابقة غير مؤكدة): {names}.',
        'arabizi': "Wala shi ta7t mchakkak fi. El ba7s la2a hawde (el se3er, el stock w iza bimechou mesh makkadin): "
                   "{names}.",
    },
    'fallback_rest_none': {
        'en': 'It has no checked listing to show.',
        'ar': 'وليس لديه أي منتج تم التحقق منه لعرضه.',
        'arabizi': 'W ma fi wala listing mchakkak fi.',
    },
    'could_not_read': {
        'en': 'The assistant could not read the request in time. Please try again.',
        'ar': 'لم يتمكن المساعد من قراءة الطلب في الوقت المحدد. يرجى المحاولة مرة أخرى.',
        'arabizi': 'Ma 2deret e2ra talabak 3al wa2t. Jarreb kamen marra.',
    },
    'no_plan': {
        'en': 'No search could be planned for this request.',
        'ar': 'لم يكن بالإمكان تخطيط بحث لهذا الطلب.',
        'arabizi': 'Ma 2deret khatet ba7s la hal talab.',
    },
    'describe': {
        'en': 'Please describe the product you want.',
        'ar': 'يرجى وصف المنتج الذي تريده.',
        'arabizi': 'Khabberne shu el product li baddak yeh.',
    },
    'link_unread': {
        'en': 'I could not read the listing you linked in this search, so its price and stock are not checked here.',
        'ar': 'لم أتمكن من قراءة المنتج الذي أرسلت رابطه في هذا البحث، لذلك لم يتم التحقق من سعره وتوفره هنا.',
        'arabizi': 'Ma 2deret e2ra el listing li ba3atlo link, fa se3ro wel stock taba3o mesh mchakkakin hon.',
    },
    # Why a buyer's link to a seller outside the directory was not shown (#368). Code writes these lines.
    'link_login': {
        'en': ('I could not read the link you sent ({host}): that site shows its pages only after a login, so its '
               'price and stock are not checked here.'),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): هذا الموقع لا يعرض صفحاته إلا بعد تسجيل الدخول، '
               'لذلك لم يتم التحقق من سعره وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): hayda el site ma byfarje l pages illa ba3d el login, "
                    "fa se3ro wel stock taba3o mesh mchakkakin hon."),
    },
    'link_robots': {
        'en': ("I could not read the link you sent ({host}): the site's robots.txt does not allow automated reading of "
               "that page, so its price and stock are not checked here."),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): ملف robots.txt في هذا الموقع لا يسمح بالقراءة الآلية '
               'لهذه الصفحة، لذلك لم يتم التحقق من سعره وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): el robots.txt taba3 el site ma byesma7 bel 2raye "
                    "el automatic la hal page, fa se3ro wel stock taba3o mesh mchakkakin hon."),
    },
    'link_challenge': {
        'en': ('I could not read the link you sent ({host}): the site answered with a bot check, which TechScout never '
               'bypasses, so its price and stock are not checked here.'),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): ردّ الموقع بفحص للتحقق من البرامج الآلية، ولا يتجاوزه '
               'TechScout أبداً، لذلك لم يتم التحقق من سعره وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): el site radd b bot check, w TechScout ma byetkhatta "
                    "abadan, fa se3ro wel stock taba3o mesh mchakkakin hon."),
    },
    'link_failed': {
        'en': ('I could not read the link you sent ({host}): the page did not load, so its price and stock are not '
               'checked here.'),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): لم يتم تحميل الصفحة، لذلك لم يتم التحقق من سعره '
               'وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): el page ma t7ammalet, fa se3ro wel stock taba3o "
                    "mesh mchakkakin hon."),
    },
    'link_disabled': {
        'en': ("I could not read the link you sent ({host}): this shop is not live in TechScout's shop directory "
               "(switched off or still on trial), so its page is not read and its price and stock are not checked here."),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): هذا المتجر غير مفعّل حالياً في دليل متاجر TechScout '
               '(موقوف أو ما زال قيد التجربة)، لذلك لا تتم قراءة صفحته ولم يتم التحقق من سعره وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): hayda el mahal mesh mfa33al halla2 b list el "
                    "mahallet taba3 TechScout (maw2uf aw ba3do 3al tajrbe), fa ma men2ra el page taba3o w se3ro wel "
                    "stock mesh mchakkakin hon."),
    },
    'link_not_product': {
        'en': 'I could not find a price that TechScout can read on the page you linked ({host}), so no offer from it is '
              'shown.',
        'ar': 'لم أجد في الصفحة التي أرسلت رابطها ({host}) سعراً يستطيع TechScout قراءته، لذلك لا يظهر منها أي عرض.',
        'arabizi': "Ma l2eet se3er TechScout byi2dar ye2ro 3al page li ba3atla link ({host}), fa ma fi 3ard menna hon.",
    },
    'link_slowed': {
        'en': ('I could not read the link you sent ({host}): the site asked TechScout to slow down, so its page was not '
               'read in this search and its price and stock are not checked here. Try again later.'),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): طلب الموقع من TechScout الإبطاء، لذلك لم تُقرأ صفحته في '
               'هذا البحث ولم يتم التحقق من سعره وتوفره هنا. حاول مرة أخرى لاحقاً.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): el site talab men TechScout ykhaffef, fa ma n2aret "
                    "el page bhal ba7s w se3ro wel stock taba3o mesh mchakkakin hon. Jarreb ba3dein."),
    },
    'link_list_page': {
        'en': ('The page you linked ({host}) lists several products or a price range, not one product with one price, '
               'so no offer from it is shown. Send the link of the exact product to compare it.'),
        'ar': ('الصفحة التي أرسلت رابطها ({host}) تعرض عدة منتجات أو مجالاً من الأسعار، لا منتجاً واحداً بسعر واحد، '
               'لذلك لا يظهر منها أي عرض. أرسل رابط المنتج نفسه لمقارنته.'),
        'arabizi': ("El page li ba3atla link ({host}) fiya kaza product aw majal as3ar, mesh product wa7ad b se3er "
                    "wa7ad, fa ma fi 3ard menna hon. Ba3atle link el product bel zabet la 2arno."),
    },
    'link_too_long': {
        'en': ('I did not read the link you sent ({host}): it is too long to be a product link, so its price and stock '
               'are not checked here.'),
        'ar': 'لم أقرأ الرابط الذي أرسلته ({host}): إنه أطول من أن يكون رابط منتج، لذلك لم يتم التحقق من سعره وتوفره هنا.',
        'arabizi': ("Ma 2reet el link li ba3atto ({host}): ktir tawil la ykoun link la product, fa se3ro wel stock "
                    "taba3o mesh mchakkakin hon."),
    },
    'link_denied': {
        'en': ('I did not open the link you sent ({host}): it is a cart, checkout or account page, which TechScout '
               'never opens.'),
        'ar': 'لم أفتح الرابط الذي أرسلته ({host}): إنه صفحة سلة شراء أو دفع أو حساب، ولا يفتح TechScout هذه الصفحات أبداً.',
        'arabizi': ("Ma fata7et el link li ba3atto ({host}): hayda page la cart aw checkout aw account, w TechScout "
                    "ma byefta7 hayda el pages abadan."),
    },
    'link_off_site': {
        'en': ('I could not read the link you sent ({host}): it sends you on to a different website, which TechScout '
               'does not follow, so its price and stock are not checked here.'),
        'ar': ('لم أتمكن من قراءة الرابط الذي أرسلته ({host}): إنه يحوّلك إلى موقع آخر، ولا يتبع TechScout هذا التحويل، '
               'لذلك لم يتم التحقق من سعره وتوفره هنا.'),
        'arabizi': ("Ma 2deret e2ra el link li ba3atto ({host}): byeb3atak 3a site tene, w TechScout ma byla7e2 hal "
                    "ta7wil, fa se3ro wel stock taba3o mesh mchakkakin hon."),
    },
    'links_ignored': {
        'en': ('I did not look at {count} more links you sent: TechScout looks at no more than {rows} links in one '
               'search and reads at most {max} of them.'),
        'ar': ('لم أطّلع على {count} روابط أخرى أرسلتها: يطّلع TechScout على {rows} روابط على الأكثر في البحث الواحد '
               'ويقرأ {max} منها على الأكثر.'),
        'arabizi': ("Ma ttala3et 3a {count} links tenyin ba3atton: TechScout byetalla3 3a {rows} links bel ktir bel "
                    "ba7s el wa7ad w byi2ra {max} menon bel ktir."),
    },
    'link_skipped': {
        'en': ('I did not read the link you sent ({host}): TechScout reads at most two links to other sellers in one '
               'search.'),
        'ar': ('لم أقرأ الرابط الذي أرسلته ({host}): يقرأ TechScout رابطين على الأكثر لبائعين آخرين في البحث '
               'الواحد.'),
        'arabizi': ("Ma 2reet el link li ba3atto ({host}): TechScout byi2ra la 7ad linkayn la bayy3in tenyin "
                    "bel ba7s el wa7ad."),
    },
    'link_no_offer': {
        'en': 'I read the page you linked ({host}), but could not confirm its product, price and stock from it.',
        'ar': 'قرأت الصفحة التي أرسلت رابطها ({host})، لكن لم أتمكن من تأكيد المنتج وسعره وتوفره منها.',
        'arabizi': "2reet el page li ba3atla link ({host}), bas ma 2deret akked el product w se3ro wel stock menna.",
    },
    'confirmed': {
        'en': 'Confirmed offers (the product you asked for, new, in stock):',
        'ar': 'عروض مؤكدة (المنتج الذي طلبته، جديد، ومتوفر):',
        'arabizi': '3rud makkade (el product li talabto, jdid, w mawjoud):',
    },
    'unstated_header': {
        'en': "In stock at the listed price. I couldn't verify these are new; the shop doesn't say:",
        'ar': 'متوفرة بالسعر المعلن. لم أتمكن من التأكد أنها جديدة، فالمتجر لا يذكر ذلك:',
        'arabizi': "Mawjoude bel se3er l ma3rud. Ma 2deret et2akkad enna jdide, el mahal ma byezkor:",
    },
    'other_condition': {
        'en': "Not new, as you accepted (the condition is the shop's own wording):",
        'ar': 'ليست جديدة، كما قبلت (الحالة كما يصفها المتجر):',
        'arabizi': "Mesh jdide, metel ma 2belet (el 7ale metel ma katbe el mahal):",
    },
    'open_matches': {
        'en': 'Matching offers with something still to confirm:',
        'ar': 'عروض مطابقة ما زال فيها شيء يحتاج إلى تأكيد:',
        'arabizi': '3rud bimechou bas ba3d fi shi lezem yet2akkad:',
    },
    'alternatives_impossible': {
        'en': 'Closest real alternatives:', 'ar': 'أقرب البدائل الموجودة فعلاً:', 'arabizi': 'A2rab badayel mawjoude:'},
    'alternatives': {'en': 'Close alternatives:', 'ar': 'بدائل قريبة:', 'arabizi': 'Badayel 2rib:'},
    'needs_picks': {
        'en': 'Top picks for your needs (up to three):',
        'ar': 'أفضل الخيارات لاحتياجاتك (ثلاثة كحد أقصى):',
        'arabizi': 'A7san el khiyarat la 7ajtak (la 7ad tlete):',
    },
    'why_pick': {'en': 'Why', 'ar': 'السبب', 'arabizi': 'Lesh'},
    'why_unconfirmed': {'en': 'it fits your limits; how it suits your use is not confirmed',
                        'ar': 'ضمن حدودك؛ لم أتأكد كيف يناسب استعمالك',
                        'arabizi': 'dmn el 7dud taba3ak; ma t2akkadt kif byenseb este3melak'},
    'more_options': {
        'en': 'Other options (not among the top picks):', 'ar': 'خيارات أخرى (ليست من أفضل الخيارات):',
        'arabizi': 'Khiyarat tenye (mesh men a7san el khiyarat):'},
    'around_overshoot': {
        'en': '{shop}: {title} is USD {price}, USD {over} above your budget of around USD {budget}.',
        'ar': '{shop}: {title} سعره USD {price}، أي أعلى بـ USD {over} من ميزانيتك التقريبية USD {budget}.',
        'arabizi': '{shop}: {title} se3ro USD {price}, ya3ne USD {over} aktar men budget-ak ta2riban USD {budget}.',
    },
    'unavailable': {
        'en': 'Checked but out of stock: {items}',
        'ar': 'تم التحقق لكنها غير متوفرة: {items}',
        'arabizi': 'Checkayton bas mesh mawjoudin: {items}',
    },
    # The fallback summary keeps what the model's replaced summary answered (#512).
    'substitutes': {
        'en': 'Closest alternatives found (not the product you asked for; how each differs is noted):',
        'ar': 'أقرب البدائل التي وجدتها (ليست المنتج الذي طلبته؛ الفرق مذكور لكل منها):',
        'arabizi': 'A2rab badayel l2eton (mesh el product li talabto; el far2 maktoub 7ad kel wa7ad):',
    },
    'differs': {'en': 'Differs', 'ar': 'الفرق', 'arabizi': 'El far2'},
    'order_warranty': {
        'en': 'Ordered by the longest listed warranty first:',
        'ar': 'مرتبة حسب أطول كفالة معلنة أولاً:',
        'arabizi': 'Mratabin 7asab atwal kafale ma3loune awwal shi:',
    },
    'order_price': {
        'en': 'Ordered by listed price, lowest first:',
        'ar': 'مرتبة حسب السعر المعلن، الأرخص أولاً:',
        'arabizi': 'Mratabin 7asab el se3er, el ar5as awwal shi:',
    },
    'order_storage': {
        'en': 'Ordered by listed storage, most first:',
        'ar': 'مرتبة حسب سعة التخزين المعلنة، الأكبر أولاً:',
        'arabizi': 'Mratabin 7asab el storage, el akbar awwal shi:',
    },
    'order_screen': {
        'en': 'Ordered by listed screen size, largest first:',
        'ar': 'مرتبة حسب حجم الشاشة المعلن، الأكبر أولاً:',
        'arabizi': 'Mratabin 7asab 7ajm el shashe, el akbar awwal shi:',
    },
    'order_battery': {
        'en': 'Ordered by listed battery, largest first:',
        'ar': 'مرتبة حسب البطارية المعلنة، الأكبر أولاً:',
        'arabizi': 'Mratabin 7asab el battery, el akbar awwal shi:',
    },
    'where_all': {
        'en': 'the {total} shops searched', 'ar': '{total} متجراً تم البحث فيها',
        'arabizi': 'el {total} mahal li ba7atet fihon'},
    'where_some': {
        'en': 'the {answered} of {total} shops that answered the search',
        'ar': '{answered} من أصل {total} متجراً ردّت على البحث',
        'arabizi': 'el {answered} men {total} mahal li jawabo 3al ba7s'},
    'no_stock_at': {
        'en': 'No matching offer is in stock at {where}.',
        'ar': 'لا يوجد عرض مطابق متوفر في {where}.',
        'arabizi': 'Ma fi 3ard bimechi mawjoud b {where}.',
    },
    'none_found_at': {
        'en': 'No matching offer was found at {where}.',
        'ar': 'لم يتم العثور على عرض مطابق في {where}.',
        'arabizi': 'Ma l2et 3ard bimechi b {where}.',
    },
    'exact_not_found': {
        'en': "I couldn't confirm the exact product you asked for at the shops checked.",
        'ar': 'لم أتمكن من تأكيد المنتج الذي طلبته بالضبط في المتاجر التي تحققت منها.',
        'arabizi': "Ma 2deret akked el product li talabto bel zabet bel mahallet li checkayton.",
    },
    'over_budget': {
        'en': 'Nothing fits your maximum; the lowest real listed prices found are: {items}',
        'ar': 'لا شيء ضمن الحد الأقصى الذي حددته؛ أقل الأسعار المعلنة الفعلية التي وجدتها: {items}',
        'arabizi': 'Ma fi shi b2alb el budget; a2al as3ar 7a2i2iye l2eton: {items}',
    },
    'checked_listings': {'en': 'Checked listings:', 'ar': 'المنتجات التي تحققت منها:',
                         'arabizi': 'El listings li checkayton:'},
    'unchecked': {
        'en': ('Not checked in this search (the shop asked us to slow down). These listings appeared in the search '
               'results; the product match, price and stock are unconfirmed:'),
        'ar': ('لم يتم التحقق منها في هذا البحث (طلب المتجر التمهل). ظهرت هذه المنتجات في نتائج البحث؛ '
               'المطابقة والسعر والتوفر غير مؤكدة:'),
        'arabizi': ("Ma checkayton bhal ba7s (el mahal talab nkhaffef). Hawde tal3o bel nata2ej; "
                    "iza bimechou, el se3er wel stock mesh makkadin:"),
    },
    'unreviewed': {
        'en': 'Read but not reviewed in time, so whether they match your request is unconfirmed:',
        'ar': 'تمت قراءتها لكن لم تتم مراجعتها في الوقت المحدد، لذلك مطابقتها لطلبك غير مؤكدة:',
        'arabizi': "2reton bas ma la72a2t raje3on 3al wa2t, fa iza bimechou ma3 talabak mesh makkad:",
    },
    # Offers from a seller outside the shop directory (a buyer's link, #368/#438). Code always writes this line
    # above them, so the label never depends on the model; they are never the recommendation.
    'buyer_listing': {
        'en': ("Your link, from a seller TechScout has not reviewed (not a recommendation: the merchant and where it "
               "is have not been checked; price and stock are as shown on its page):"),
        'ar': ('الرابط الذي أرسلته، من بائع لم يراجعه TechScout (ليس توصية: لم يتم التحقق من التاجر وموقعه؛ '
               'السعر والتوفر كما يظهران في صفحته):'),
        'arabizi': ("El link li ba3atto, men bayya3 TechScout ma raja3o (mesh tawsiye: ma t2akkadna mn el tajer w "
                    "wen mawjoud; el se3er wel stock metel ma mbayyanin 3al page taba3o):"),
    },
    # Appended to a buyer-link row (#438) when the page read in this run showed the item out of stock.
    'buyer_listing_out_of_stock': {
        'en': 'out of stock on its page',
        'ar': 'غير متوفر حسب صفحته',
        'arabizi': 'mesh mawjoud 7asab el page',
    },
    # The chat (#665). 'shortened': after a summary that lost the sentences code could not confirm
    # (``agent.salvaged``). 'replaced_brief': instead of a replaced summary, above the cards (the cards show each
    # offer, so it is not listed again as text).
    'shortened': {
        'en': "I left out a part I couldn't confirm on the shop pages.",
        'ar': 'حذفت جزءاً لم أستطع تأكيده من صفحات المتاجر.',
        'arabizi': 'Shelt jez2 ma 2deret akkdo men safa7at el mahallet.',
    },
    'replaced_brief': {
        'en': 'Here is what the shop pages confirm.',
        'ar': 'هذا ما تؤكده صفحات المتاجر.',
        'arabizi': 'Hayda li bi2akkdo safa7at el mahallet.',
    },
    'unconfirmed_reqs': {
        'en': 'Not confirmed on the shop page: {items}.',
        'ar': 'غير مؤكد من صفحة المتجر: {items}.',
        'arabizi': 'Mesh m2akkad men safhet el mahal: {items}.',
    },
    'lowest_listed': {
        'en': 'The lowest listed price among the best matches is {price}, at {shop}.',
        'ar': 'أقل سعر معلن بين أفضل النتائج هو {price} لدى {shop}.',
        'arabizi': 'A2al se3er ma3roud ben a7san el khiyarat howwe {price}, 3and {shop}.',
    },
    'lowest_listed_new': {
        'en': 'The lowest one the shop lists as new is {price}, at {shop}.',
        'ar': 'وأقلها سعراً مما يذكر المتجر أنه جديد هو {price} لدى {shop}.',
        'arabizi': 'W a2al wa7ad el mahal kateb enno jdid howwe {price}, 3and {shop}.',
    },
    'searched_live': {
        'en': 'Searched live: no fresh catalogue for {shops}.',
        'ar': 'تم البحث مباشرة في مواقع هذه المتاجر لعدم توفر فهرس حديث لها: {shops}.',
        'arabizi': 'Fattashna direct 3al site, ma fi catalogue jdid la: {shops}.',
    },
    'no_catalogue': {
        'en': 'Searched live: no fresh catalogue was available.',
        'ar': 'تم البحث مباشرة في مواقع المتاجر لعدم توفر فهرس حديث.',
        'arabizi': 'Fattashna direct 3al sites, ma kan fi catalogue jdid.',
    },
    'older_catalogue': {
        'en': 'Searched in an older catalogue (no fresh one, and the shop has no live search): {shops}.',
        'ar': 'تم البحث في فهرس أقدم (لا يوجد فهرس حديث، والمتجر لا يتيح البحث المباشر): {shops}.',
        'arabizi': 'Fattashna b catalogue a2dam (ma fi wa7ad jdid, wel mahal ma fi ba7s direct): {shops}.',
    },
}


def t(key: str, lang: str = 'en', **values) -> str:
    """The fixed line ``key`` in ``lang`` (English when unknown), with ``values`` filled in."""
    table = TEXT[key]
    return table.get(lang, table['en']).format(**values)


def has_scope_note(message: str, lang: str) -> bool:
    """Whether a message already says how its prices stand on VAT and delivery, in its own language."""
    low = (message or '').lower()
    if 'vat' in low and 'delivery' in low:
        return True
    if lang == 'ar':
        return 'الضريبة' in message and 'التوصيل' in message
    if lang == 'arabizi':
        return ('tva' in low or 'vat' in low) and 'delivery' in low
    return False
