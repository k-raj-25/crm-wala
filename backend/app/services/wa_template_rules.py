"""Warnings for WhatsApp templates marked "Update" (Meta's UTILITY category) that read like marketing.

Meta re-checks every template's category. A Utility template must (1) carry no promotional or persuasive intent and
(2) be about something the buyer already did or asked for (a visit, a booking, a payment) or be essential to them.
Offers, upsells, launches, renewals/"still interested?" nudges, generic greetings and mixed content (an update plus a
promo) are Marketing. Meta then approves it as Marketing (higher price, needs marketing consent) or rejects it with
INCORRECT_CATEGORY, and repeated misuse gets utility sending rate-limited or switched off for the whole account.
One-time codes may only go in Authentication templates, which the CRM doesn't write.
Source: developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-categorization (read 2026-11-14).

The rules are hints only: they never block saving or sending for approval. To change one, edit RULES below (and its
test in backend/tests/test_wa_template_rules.py). Each rule:
  id     - stable key (tests use it)
  where  - "text" = header + body + footer + button labels; "buttons" = button labels only
  words  - regexes matched case-insensitively at word edges: English, romanised Hindi/Hinglish/Punjabi, Devanagari, Gurmukhi
  links  - regexes looked for anywhere inside button link addresses (no word edges)
  title  - short reason shown to the owner
  why    - one sentence on what Meta's rule says
Texts are English; the web's page translator swaps them using apps/web/src/lib/i18n/locales/*.json, so add new ones there.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Word edges that also work next to Devanagari/Gurmukhi letters and vowel signs.
_L = r"(?<![\wऀ-੿])"
_R = r"(?![\wऀ-੿])"
_RS = r"(?:₹|rs\.?|inr)\s?"
_AMT = r"\d[\d.,]*\s*(?:l|lakhs?|lacs?|cr|crores?)"


@dataclass(frozen=True)
class Rule:
    id: str
    where: str
    words: tuple[str, ...]
    title: str
    why: str
    links: tuple[str, ...] = ()


RULES: tuple[Rule, ...] = (
    Rule("offer", "text", (
        r"offers?(?!\s+letter)", r"discounts?", r"cash\s?back", r"\d+\s?%\s?off", r"flat\s+" + _RS + r"?\d[\d,.]*\s?(?:%|off|lakh|lac)",
        r"save\s+(?:up\s+to\s+)?(?:₹|rs|inr|\d)", r"(?<!toll-)(?<!toll )free(?!\s+to)", r"coupons?", r"vouchers?", r"freebies?", r"bonanza",
        r"best\s+(?:price|deal|rates?)", r"lowest\s+price", r"special\s+(?:price|rates?|deal|scheme)", r"(?:hot|big|great)\s+deals?",
        r"(?:exclusive|festive|diwali|navratri|holi|new\s+year)\s+(?:offer|deal|price|scheme)s?", r"sale(?!\s+(?:deed|agreement|consideration))",
        r"no\s+(?:brokerage|pre-?emi)", r"zero\s+(?:brokerage|down\s?payment)",
        # romanised Hindi / Hinglish / Punjabi
        r"chh?oo?t", r"chhot", r"muf[ae]?t", r"bachat", r"bachaiye", r"sast[aie]", r"kam\s+(?:daam|dam|keemat|kimat)", r"khaas\s+(?:daam|keemat)",
        # Devanagari / Gurmukhi
        r"छूट", r"ऑफ़?र", r"डिस्काउंट", r"मुफ़?्त", r"बचत", r"सस्त[ाेी]", r"ਛੋਟ", r"ਆਫ਼?ਰ", r"ਮੁਫ਼?ਤ", r"ਬੱਚਤ",
    ), "Mentions an offer, discount or freebie",
        "Meta says any offer, discount or promotion makes a template Marketing, even inside an update."),
    Rule("price_pitch", "text", (
        r"(?:starting|starts?)\s+(?:at|from|@)\s*(?:" + _RS + r"\d[\d.,]*\d(?:\s*(?:l|lakhs?|lacs?|cr|crores?))?|" + _RS + r"\d|" + _AMT + r")", r"(?:price|prices|rates?)\s+(?:start|starting)", r"onwards",
        r"only\s+" + _RS + r"\d", r"price\s+(?:hike|increase|revision)", r"prices?\s+(?:will\s+)?(?:go|going|rise|rising)\s+up",
        r"easy\s+emis?", r"emis?\s+(?:starts|starting|from|@|just|only)", r"(?:sirf|keval)\s+" + _RS + r"?\d", r"(?:" + _AMT + r")\s+se\s+shuru",
        r"शुरुआती\s+कीमत", r"सिर्फ़?\s*₹",
    ), "Pitches a price",
        "Price pitches (\"starting at\", \"only ₹…\", \"prices going up\") try to sell, which Meta treats as Marketing."),
    Rule("buy_now", "text", (
        r"book\s+(?:now|today|yours?|your\s+(?:flat|home|unit|dream)|a\s+(?:flat|unit)|before)", r"buy\s+(?:now|today|your)", r"invest\s+(?:now|today|in)",
        r"(?:grab|avail|claim|unlock)(?:\s+(?:the|this|your|it|now))?", r"shop\s+now", r"order\s+now", r"don'?t\s+miss", r"(?:enquire|inquire)\s+now", r"call\s+now",
        r"reserve\s+(?:now|yours|your\s+(?:flat|unit|home))", r"own\s+your\s+(?:dream\s+)?(?:home|flat)", r"dream\s+home",
        r"abhi\s+(?:book|khareed|kharid|call)", r"aaj\s+hi\s+(?:book|khareed|kharid|call)", r"(?:khareed|kharid)\s+(?:karein|karen|karo|kijiye|kro|lo|lijiye)",
        r"अभी\s+(?:बुक|खरीद)", r"आज\s+ही\s+(?:बुक|खरीद)", r"ਹੁਣੇ\s+(?:ਬੁੱਕ|ਖਰੀਦ)",
    ), "Asks the buyer to book or buy",
        "\"Book now\", \"invest today\" and similar pushes are sales language, so Meta files them as Marketing."),
    Rule("urgency", "text", (
        r"hurry", r"limited\s+(?:time|period|offer|units?|stock|inventory|seats?)", r"last\s+(?:chance|few)", r"selling\s+fast", r"act\s+(?:now|fast)",
        r"(?:offers?|sale|schemes?|deals?|prices?)\s+(?:ends?|ending|expires?|valid\s+(?:till|until))", r"ends\s+(?:today|tonight|soon|this\s+week(?:end)?|on\s+\w+day)",
        r"only\s+\d+\s+(?:flats?|units?|homes?|apartments?|villas?|plots?)\s+left", r"only\s+\d+\s+left", r"few\s+(?:units?|flats?|homes?)\s+(?:left|remaining)",
        r"while\s+(?:stocks?|units?)\s+last", r"till\s+stocks?\s+last", r"before\s+it'?s\s+(?:too\s+late|gone)", r"today\s+only",
        r"jaldi\s+(?:karein|karen|karo|kijiye|kro)", r"aa?khi?ri\s+(?:mauka|din|tareekh)", r"sunehra\s+mauka", r"seemit\s+(?:samay|samey|unit)",
        r"sirf\s+\d+\s+(?:flat|unit|ghar)\w*\s+baaki",
        r"जल्दी\s+कर(?:ें|े|ो)", r"आखिरी\s+मौका", r"सुनहरा\s+मौका", r"सीमित", r"ਜਲਦੀ\s+ਕਰੋ", r"ਆਖਰੀ\s+ਮੌਕਾ", r"ਸੀਮਿਤ",
    ), "Creates urgency",
        "\"Hurry\", \"limited time\" or \"only a few left\" is persuasive, and Meta says a Utility template can't persuade."),
    Rule("launch", "text", (
        r"(?:new\s+|pre-?|just\s+|newly\s+|soft\s+)?launch(?:es|ed|ing)?", r"introducing", r"unveil(?:s|ing|ed)?", r"check\s+out", r"explore\s+(?:our|the|more|new)",
        r"you\s+(?:may|might|will)\s+(?:also\s+)?(?:like|love)", r"recommend(?:ed|s|ation)?", r"upgrade\s+to", r"other\s+projects", r"new\s+(?:project|tower|phase|inventory)",
        r"luxur(?:y|ious)", r"world-?class", r"(?:naya|nayi|naye)\s+(?:project|tower|launch|ghar)", r"नया\s+प्रोजेक्ट", r"लॉन्च", r"ਨਵਾਂ\s+ਪ੍ਰੋਜੈਕਟ", r"ਲਾਂਚ",
    ), "Promotes a project, launch or upgrade",
        "Recommending, launching or cross-selling a property is Marketing, even to a buyer who once enquired."),
    Rule("event", "text", (
        r"(?:you\s*(?:'re|are)\s+)?invit(?:e|ed|ation|ing)", r"join\s+us", r"open\s+house", r"property\s+(?:expo|fair|show)", r"expo",
        r"(?:mega|grand)\s+(?:launch|event|opening|offer|sale|expo|fair)", r"site\s+visit\s+(?:offer|weekend|special)", r"bhoomi\s+pujan", r"mela",
        r"aamantran", r"आमंत्रण", r"निमंत्रण", r"ਸੱਦਾ",
    ), "Invites to an event or open house",
        "Invitations the buyer didn't ask for are promotion. A visit the buyer booked is fine as an update."),
    Rule("renewal", "text", (
        r"still\s+(?:interested|looking|searching)", r"(?:we|we've)\s+miss(?:ed)?\s+you", r"haven'?t\s+heard", r"renew\s+(?:now|today)",
        r"renew\s+your\s+(?:subscription|membership|plan)", r"(?:complete|finish)\s+your\s+(?:booking|purchase)", r"looking\s+for\s+(?:a\s+)?(?:new\s+)?(?:home|flat|property)",
        r"abhi\s+bhi\s+(?:interested|dhoondh)", r"kya\s+aap\s+(?:abhi|ab)\s+bhi", r"क्या\s+आप\s+अभी\s+भी", r"ਕੀ\s+ਤੁਸੀਂ\s+ਹਾਲੇ\s+ਵੀ",
    ), "Chases a buyer who went quiet",
        "Retargeting (\"still interested?\", renewals, finishing a dropped booking) is Marketing even if the buyer once asked."),
    Rule("greeting", "text", (
        r"happy\s+(?:diwali|holi|new\s+year|dussehra|navratri|eid|lohri|baisakhi|vaisakhi|independence|republic|birthday|anniversary|ganesh|onam|pongal|christmas|festive|weekend|raksha)",
        r"(?:season'?s|festive|diwali|holi|new\s+year)\s+greetings", r"congratulations", r"congrats", r"wishing\s+you", r"best\s+wishes",
        r"shubh(?:\s+\w+)?", r"badhai", r"mubarak", r"shubhkamnayein", r"शुभ", r"बधाई", r"मुबारक", r"शुभकामनाएं", r"ਮੁਬਾਰਕ", r"ਵਧਾਈ",
    ), "Is a greeting or wish",
        "Greetings and wishes aren't about a buyer's own request, so Meta counts them as Marketing (its own example is \"Congratulations!\")."),
    Rule("code", "text", (
        r"otp", r"one[-\s]?time\s+(?:password|pass\s?code|code|pin)", r"verification\s+code", r"(?:login|security|verify)\s+code", r"passcode",
        r"सत्यापन\s+कोड", r"ਤਸਦੀਕ\s+ਕੋਡ",
    ), "Sends a one-time code",
        "Meta only allows one-time codes in Authentication templates (from its template library), never in Utility or Marketing."),
    Rule("promo_button", "buttons", (
        r"book\s+now", r"buy\s+now", r"shop(?:\s+now)?", r"(?:see|view|get|grab|claim)\s+(?:the\s+)?(?:offers?|deals?|prices?|discount)", r"(?:know|learn|read)\s+more",
        r"explore(?:\s+\w+)?", r"(?:new|our)\s+projects?", r"(?:register|enquire)\s+now", r"(?:abhi|jaldi)\s+\w+", r"offers?(?!\s+letter)",
    ), "A button opens an offer or sales page",
        "Buttons and links count too: \"Book now\", \"See offers\" or a link to a promo page make Meta treat the template as Marketing.",
        links=(r"[/?&=._-](?:offers?|promo\w*|sale|deals?|launch\w*|discount\w*)(?=[/?&#=._-]|$)", r"utm_(?:campaign|source|medium)")),
)

# Words showing the message is about something this buyer did or asked for (Meta's "specific to the user" test).
_ABOUT_THEM = (
    r"your\s+(?:site\s+)?(?:visit|booking|payment|instal+ment|receipt|appointment|enquiry|inquiry|request|call|meeting|documents?|agreement|allotment|application"
    r"|loan|unit|flat|token|registration|possession|refund|order|account|complaint|ticket|kyc|demand|invoice|rent|lease|keys?)",
    r"(?:visit|booking|payment|appointment|meeting|call|instal+ment|registration|possession|refund|kyc)\s+(?:is\s+|has\s+been\s+|was\s+)?"
    r"(?:confirmed|scheduled|booked|received|due|rescheduled|cancelled|approved|done|pending|on)",
    r"receipt", r"invoice", r"demand\s+letter", r"allotment\s+letter", r"offer\s+letter", r"agreement", r"statement",
    r"as\s+(?:you\s+)?requested", r"you\s+(?:asked|requested|booked|paid|scheduled|enquired|visited)",
    r"thank\s+you\s+for\s+(?:your\s+)?(?:visit|visiting|payment|booking|enquir\w*|choosing|calling)",
    r"(?:aapki|aapka|aapke)\s+\w+", r"आपकी", r"आपका", r"आपके", r"ਤੁਹਾਡ[ਾੀੇ]",
)

PROMO_EMOJI = set("🎉🎊🔥💥🎁🏷💰💸🤑⏰⏳🚀😍🤩🏆✨💯⚡🛍📣📢🥳💎🌟")
_CAPS_OK = {"RERA", "PDF", "KYC", "HDFC", "ICICI", "AXIS", "GST", "PAN", "UPI", "NEFT", "RTGS", "IMPS", "NOTE"}
_BLANK = re.compile(r"\{\{\s*\w+\s*\}\}")


def _parts(d: dict) -> tuple[str, str, str]:
    """(text the buyer reads, button labels, button links) from a template dict shaped like the editor's form."""
    header = (d.get("header_text") or "") if (d.get("header_type") or "TEXT") == "TEXT" else ""
    buttons = [b for b in (d.get("buttons") or []) if isinstance(b, dict)]
    labels = " \n ".join(str(b.get("text") or "") for b in buttons)
    links = " \n ".join(str(b.get("url") or "") for b in buttons)
    text = " \n ".join(str(x) for x in (header, d.get("body") or "", d.get("footer") or "", labels) if x)
    return _BLANK.sub(" ", text), _BLANK.sub(" ", labels), links


def _found(patterns: tuple[str, ...], text: str) -> list[str]:
    hits: list[str] = []
    for p in patterns:
        for m in re.finditer(_L + "(?:" + p + ")" + _R, text, re.IGNORECASE):
            w = m.group(0).strip()
            if w and w.lower() not in {h.lower() for h in hits}:
                hits.append(w)
    return hits


def check(d: dict) -> list[dict]:
    """Reasons a template marked Utility may be moved to Marketing by Meta: [{id, title, why, found}].
    Empty for Marketing templates, or when nothing trips."""
    if str(d.get("category") or "").upper() != "UTILITY":
        return []
    # Only concrete breaks of Meta's rules (the RULES list) raise the warning. "Reads like an ad" and "Doesn't say what the
    # buyer asked for" are added as extra reasons only when one of those has fired, so an empty, half-written or plain
    # update never shows a warning on its own.
    text, labels, links = _parts(d)
    out: list[dict] = []
    for r in RULES:
        hits = _found(r.words, text if r.where == "text" else labels)
        for p in r.links:
            m = re.search(p, links, re.IGNORECASE)
            if m:
                hits.append(m.group(0).strip("/?&=._-#"))
        seen: set[str] = set()
        hits = [h for h in hits if not (h.lower() in seen or seen.add(h.lower()))]  # drop repeats
        if hits:
            out.append({"id": r.id, "title": r.title, "why": r.why, "found": hits[:4]})
    if not out:
        return []
    style: list[str] = ["!!"] if text.count("!") >= 2 else []
    style += [c for c in dict.fromkeys(text) if c in PROMO_EMOJI][:3]
    caps = [w for w in dict.fromkeys(re.findall(r"\b[A-Z]{4,}\b", text)) if w not in _CAPS_OK]
    if len(caps) >= 2:
        style += caps[:2]
    if style:
        out.append({"id": "promo_style", "title": "Reads like an ad",
                    "why": "Lots of exclamation marks, party emojis or words in CAPITALS look promotional to Meta's reviewers.", "found": style})
    body = _BLANK.sub(" ", d.get("body") or "")
    if len(re.findall(r"\w+", body)) >= 5 and not _found(_ABOUT_THEM, text):
        out.append({"id": "not_specific", "title": "Doesn't say what the buyer asked for",
                    "why": "An update has to be about this buyer's own visit, booking, payment or request. Vague or very short messages are Marketing.",
                    "found": []})
    return out
