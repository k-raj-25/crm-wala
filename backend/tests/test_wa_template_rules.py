"""The "may become Marketing" hints on Update (Utility) templates. Pure functions, no database."""
import pytest

from app.services.wa_template_rules import RULES, check


def ids(body: str, **kw) -> set[str]:
    return {w["id"] for w in check({"category": "UTILITY", "body": body, **kw})}


FINE = [
    "Hi {{1}}, your site visit at {{2}} is confirmed for {{3}}. Reply here if you need to change the time.",
    "Hi {{1}}, we have received your payment of {{2}} for unit {{3}}. Your receipt is attached.",
    "Hi {{1}}, your instalment of {{2}} is due on {{3}}. Please pay by then to avoid a late fee.",
    "Namaste {{1}}, aapki site visit {{2}} ko {{3}} baje confirm ho gayi hai. Jaldi hi aapko call karenge.",
    "नमस्ते {{1}}, आपकी साइट विज़िट {{2}} को पक्की हो गई है।",
    "Hi {{1}}, your allotment letter and sale deed draft for {{2}} are ready. Feel free to call us on our toll-free number.",
]


@pytest.mark.parametrize("body", FINE)
def test_real_updates_get_no_warning(body):
    assert ids(body) == set()


@pytest.mark.parametrize("body,rule", [
    ("Hi {{1}}, your visit is confirmed. Also enjoy a Diwali offer: 5% off on 3 BHK flats!", "offer"),
    ("Hi {{1}}, aapki booking confirm hai. Is hafte 2 lakh ki chhoot bhi hai.", "offer"),
    ("नमस्ते {{1}}, आपकी बुकिंग पक्की है। इस हफ्ते खास छूट भी है।", "offer"),
    ("Hi {{1}}, your visit is booked. 3 BHK homes starting at ₹1.2 Cr.", "price_pitch"),
    ("Hi {{1}}, thank you for your visit. Book now and own your dream home.", "buy_now"),
    ("Hi {{1}}, your enquiry is noted. Hurry, only 5 flats left!", "urgency"),
    ("Hi {{1}}, aapki enquiry mil gayi. Aakhri mauka, jaldi karein.", "urgency"),
    ("Hi {{1}}, thank you for your visit. Check out our new launch in Sector 79.", "launch"),
    ("Hi {{1}}, you are invited to our open house this Sunday at {{2}}.", "event"),
    ("Hi {{1}}, are you still interested in a 3 BHK? Your enquiry is open.", "renewal"),
    ("Happy Diwali {{1}}! Wishing you and your family joy. Your account is active.", "greeting"),
    ("Your OTP for login is {{1}}. Do not share your account code.", "code"),
])
def test_promo_wording_is_flagged(body, rule):
    assert rule in ids(body)


def test_buttons_and_links_count():
    btn = [{"type": "URL", "text": "See offers", "url": "https://acme.in/offers/diwali?utm_campaign=x"}]
    w = {x["id"]: x for x in check({"category": "UTILITY", "body": FINE[0], "buttons": btn})}
    assert "promo_button" in w and "offers" in [f.lower() for f in w["promo_button"]["found"]]
    plain = [{"type": "URL", "text": "Visit details", "url": "https://acme.in/visits/123"}]
    assert ids(FINE[0], buttons=plain) == set()


def test_header_and_footer_are_read():
    assert "offer" in ids(FINE[0], header_type="TEXT", header_text="Festive offer inside")
    assert "urgency" in ids(FINE[0], footer="Limited time only")
    assert ids(FINE[0], header_type="IMAGE", header_text="Festive offer") == set()  # an unused leftover header line isn't sent


@pytest.mark.parametrize("body", ["", "Hi {{1}}, ", "Hi {{1}}, we", "Hi {{1}}, we have something for you. Talk soon.", "Hi {{1}}!! Your visit is confirmed 🎉"])
def test_empty_half_written_or_plain_templates_get_no_warning(body):
    assert ids(body) == set()  # nothing concrete broken, so no box, even if vague or a bit excited


def test_ad_style_and_vague_are_extra_reasons_only():
    assert {"offer", "promo_style"} <= ids("Hi {{1}}!! Big Diwali offer 🎉🔥 GREAT NEWS TODAY")
    assert "not_specific" in ids("Hi {{1}}, we have a special price for you this week at our site.")
    assert "not_specific" not in ids("Hi {{1}}, your visit is confirmed. Also a special price this week.")
    assert ids("Congratulations {{1}}!") == {"greeting"}


def test_marketing_templates_are_never_warned():
    assert check({"category": "MARKETING", "body": "Hurry! 10% off, book now"}) == []


def test_offer_letter_is_not_an_offer():
    assert "offer" not in ids("Hi {{1}}, your offer letter for unit {{2}} is ready to sign.")


def test_every_rule_has_text_and_unique_id():
    assert len({r.id for r in RULES}) == len(RULES)
    for r in RULES:
        assert r.title and r.why and r.words and r.where in ("text", "buttons")


def test_found_words_show_the_whole_price_and_no_repeats():
    w = {x["id"]: x for x in check({"category": "UTILITY", "body": "Hi {{1}}, 3 BHK starting at ₹1.2 Cr.",
                                    "buttons": [{"type": "URL", "text": "See offers", "url": "https://a.in/offers/x"}]})}
    assert w["price_pitch"]["found"] == ["starting at ₹1.2 Cr"]
    assert [f.lower() for f in w["promo_button"]["found"]] == ["see offers", "offers"]
