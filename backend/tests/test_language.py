"""Language of the screens: each person's own pick, the owner's starting language, and the Help guide and tutorials in it."""
import json
import re
from pathlib import Path

from app.i18n import catalog, tr
from app.services import help_guide, training
from tests.conftest import signup
from tests.test_phone_privacy import _member

LOCALES = Path(__file__).resolve().parents[1] / "app" / "i18n" / "locales"
WEB = Path(__file__).resolve().parents[2] / "apps" / "web" / "src" / "lib" / "i18n" / "locales"


def _lang(cl):
    return cl.get("/api/v1/auth/me").get_json()["data"]["language"]


def test_everyone_picks_their_own_and_the_owner_only_sets_where_people_start(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    admin = _member(app, owner, "admin", "meera@acme.io")
    assert _lang(rep) == {"company": "en", "mine": None, "effective": "en", "options": ["en", "hi", "hi-Latn", "pa"], "can_set_company": False}
    assert _lang(owner)["can_set_company"] is True

    # only the owner, not even an admin, sets the starting language
    assert rep.put("/api/v1/language", json={"language": "hi"}).status_code == 403
    assert admin.put("/api/v1/language", json={"language": "hi"}).status_code == 403
    assert owner.put("/api/v1/language", json={"language": "pa"}).status_code == 200
    assert _lang(rep)["effective"] == "pa" and _lang(admin)["effective"] == "pa"

    # a person's own pick always wins and is never locked, even after the owner changes the start again
    d = rep.put("/api/v1/language/me", json={"language": "hi-Latn"}).get_json()["data"]
    assert d["mine"] == "hi-Latn" and d["effective"] == "hi-Latn"
    owner.put("/api/v1/language", json={"language": "hi"})
    assert _lang(rep)["effective"] == "hi-Latn" and _lang(admin)["effective"] == "hi"
    # null goes back to the company's starting language
    assert rep.put("/api/v1/language/me", json={"language": None}).get_json()["data"]["effective"] == "hi"

    # unknown languages are refused
    assert rep.put("/api/v1/language/me", json={"language": "fr"}).status_code == 422
    assert owner.put("/api/v1/language", json={"language": "xx"}).status_code == 422
    assert owner.put("/api/v1/language", json={"language": None}).status_code == 422


def test_help_guide_and_its_search_in_hindi_and_punjabi(app):
    owner, _ = signup(app)
    owner.put("/api/v1/language/me", json={"language": "hi"})
    g = owner.get("/api/v1/help/guide").get_json()["data"]
    assert g["language"] == "hi"
    leave = next(a for a in g["articles"] if a["id"] == "apply-leave")
    assert leave["title"] == tr(help_guide.article("apply-leave")["title"], "hi") != help_guide.article("apply-leave")["title"]
    # ?lang= wins, for the login page and previews
    assert owner.get("/api/v1/help/guide?lang=en").get_json()["data"]["language"] == "en"

    def ask(q, lang):
        r = owner.post(f"/api/v1/help/ask?lang={lang}", json={"question": q, "history": []}).get_json()["data"]
        return r["articles"][0] if r["articles"] else None, r["answer"]

    # native words, English words and Hinglish all find the article, and the answer comes back in the screen's language
    assert ask("छुट्टी के लिए आवेदन कैसे करें", "hi")[0] == "apply-leave"
    first, text = ask("how do I apply for leave", "hi")
    assert first == "apply-leave" and tr(help_guide.article("apply-leave")["title"], "hi") in text
    assert ask("ਛੁੱਟੀ ਲਈ ਅਰਜ਼ੀ", "pa")[0] == "apply-leave"
    assert ask("flat ko hold kaise kare", "hi-Latn")[0] == "flat-status"
    assert ask("भाषा कैसे बदलें", "hi")[0] == "language"
    assert ask("change language to punjabi", "en")[0] == "language"
    # nothing found: the fallback is translated too, with the support address kept
    nothing, text = ask("zzqx", "pa")
    assert nothing is None and "support@" in text and "ਗਾਈਡ" in text


def test_tutorials_come_in_the_language_and_answers_still_check(app):
    owner, _ = signup(app)
    lib_en = owner.get("/api/v1/training/library").get_json()["data"]
    lib_hi = owner.get("/api/v1/training/library?lang=hi").get_json()["data"]
    assert [t["id"] for t in lib_hi] == [t["id"] for t in lib_en]
    assert lib_hi[0]["title"] != lib_en[0]["title"] and lib_hi[0]["quiz"][0]["q"] != lib_en[0]["quiz"][0]["q"]
    # options keep their order, so the same answer numbers are right in every language
    assert len(lib_hi[0]["quiz"][0]["options"]) == len(lib_en[0]["quiz"][0]["options"])
    tid = lib_en[0]["id"]
    owner.post(f"/api/v1/training/tutorials/{tid}/start")
    wrong = [(q["answer"] + 1) % len(q["options"]) for q in training.BY_ID[tid]["quiz"]]
    d = owner.post(f"/api/v1/training/tutorials/{tid}/check?lang=pa", json={"answers": wrong}).get_json()["data"]
    assert d["passed"] is False and d["results"][0]["why"] == tr(training.BY_ID[tid]["quiz"][0]["why"], "pa") != training.BY_ID[tid]["quiz"][0]["why"]
    right = [q["answer"] for q in training.BY_ID[tid]["quiz"]]
    assert owner.post(f"/api/v1/training/tutorials/{tid}/check?lang=pa", json={"answers": right}).get_json()["data"]["passed"] is True


def test_language_files_are_well_formed():
    for d in (LOCALES, WEB):
        for lang in ("hi", "hi-Latn", "pa"):
            data = json.loads((d / f"{lang}.json").read_text("utf-8"))
            assert data and all(isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in data.items()), (d, lang)
            for k, v in data.items():
                # a translation never invents a blank; it may drop English-only ones like the plural "s" in "lead{1}",
                # but keeps the named ones the server fills in (support address, tip, who can do it, reason)
                bk, bv = set(re.findall(r"\{\w+\}", k)), set(re.findall(r"\{\w+\}", v))
                assert bv <= bk and {"{support}", "{tip}", "{who}", "{reason}"} & bk <= bv, (lang, k, v)
    # every Help article title and summary has a Hindi and Punjabi version
    for lang in ("hi", "pa"):
        c = catalog(lang)
        missing = [a["id"] for a in help_guide.ARTICLES if a["title"] not in c or a["summary"] not in c]
        assert not missing, (lang, missing)
