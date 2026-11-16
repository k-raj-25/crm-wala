"""Help page: the guide, and the chat that answers only from it (basic mode, a faked AI key, and roles)."""
import json

import httpx

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import AiUsage
from app.services import help_guide
from app.services.ai import help as help_ai
from tests.conftest import signup
from tests.test_ai_assistant import FakeResponse
from tests.test_phone_privacy import _member


def _ask(cl, q, history=None):
    r = cl.post("/api/v1/help/ask", json={"question": q, "history": history or []})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


PUBLIC_PAGES = {"/privacy"}  # pages on the public website that a Help article may open


def test_guide_is_well_formed():
    areas = {a["key"] for a in help_guide.AREAS}
    ids = [a["id"] for a in help_guide.ARTICLES]
    assert len(ids) == len(set(ids)) and len(ids) >= 50
    for a in help_guide.ARTICLES:
        assert a["area"] in areas and (a["url"].startswith("/app") or a["url"] in PUBLIC_PAGES) and a["steps"] and a["summary"], a["id"]
    assert all(any(a["area"] == k for a in help_guide.ARTICLES) for k in areas)


def test_everyone_gets_the_guide_and_basic_answers(app):
    owner, _ = signup(app)
    viewer = _member(app, owner, "viewer", "vik@acme.io")
    g = viewer.get("/api/v1/help/guide").get_json()["data"]
    assert g["ai"] is False and len(g["areas"]) == len(help_guide.AREAS) and g["support"]

    d = _ask(viewer, "How do I apply for leave?")
    assert d["ai"] is False and d["found"] and d["articles"][0] == "apply-leave" and "Apply for leave" in d["answer"]
    assert _ask(owner, "flat ko hold kaise kare")["articles"][0] == "flat-status"
    assert _ask(owner, "why can't I see the client's number")["articles"][0] == "phone-privacy"

    miss = _ask(owner, "zzzz qqqq")
    assert miss["found"] is False and miss["articles"] == [] and help_ai.SUPPORT in miss["answer"]
    # a short follow-up leans on the question before it
    d = _ask(owner, "and then?", [{"role": "user", "content": "how to check in"}, {"role": "assistant", "content": "…"}])
    assert d["articles"][0] == "check-in"


def test_answers_say_when_your_role_cant(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert "Your role can't do this" in _ask(rep, "invite a new team member")["answer"]
    assert "Your role can't do this" not in _ask(owner, "invite a new team member")["answer"]
    assert "Ask the owner." in _ask(rep, "change billing plan")["answer"]


def test_ai_answers_from_the_guide_only(client, monkeypatch):
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        sent.append(json)
        if json.get("max_tokens") == 1 or "help desk" not in str(json):  # the key test on save
            return FakeResponse(200, {"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}, "model": json["model"]})
        body = {"answer": "Open **Attendance** and press **Apply for leave**.", "article_ids": ["apply-leave", "made-up-id"], "found": True}
        return FakeResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(body)}}], "usage": {"prompt_tokens": 900, "completion_tokens": 40}, "model": json["model"]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "openai", "api_key": "sk-good-key-9876"}).status_code == 200
    lead = client.post("/api/v1/leads", json={"first_name": "Zoravar", "last_name": "Khanna", "phone": "9812345678"})
    assert lead.status_code == 201
    assert client.get("/api/v1/help/guide").get_json()["data"]["ai"] is True

    d = _ask(client, "how do I apply for leave")
    assert d["ai"] is True and d["articles"] == ["apply-leave"] and "Apply for leave" in d["answer"]
    prompt = json.dumps(sent[-1])
    assert "Apply for leave" in prompt and "Never invent" in prompt
    assert "Zoravar" not in prompt and "9812345678" not in prompt  # no workspace data reaches the model
    with client.app.app_context(), bypass_scope():
        assert db.session.query(AiUsage).filter_by(feature="help").count() == 1

    # the provider failing falls back to the guide, and says so
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(401, {"error": {"message": "bad key"}}))
    d = _ask(client, "how do I apply for leave")
    assert d["ai"] is False and d["articles"][0] == "apply-leave" and "closest guide article" in d["note"]


def test_people_without_ai_access_get_the_guide_search(app, monkeypatch):
    owner, _ = signup(app)
    monkeypatch.setattr(httpx, "post", lambda url, headers=None, json=None, **k: FakeResponse(
        200, {"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}, "model": json["model"]}))
    assert owner.put("/api/v1/ai/settings", json={"provider": "openai", "api_key": "sk-good-key-9876"}).status_code == 200
    viewer = _member(app, owner, "viewer", "vik@acme.io")  # viewers have no ai.use, so their questions never spend the AI allowance
    assert viewer.get("/api/v1/help/guide").get_json()["data"]["ai"] is False
    assert _ask(viewer, "how do I check in")["ai"] is False
    # chat switched off for the workspace: the same
    owner.put("/api/v1/ai/settings", json={"features": {"chat": False}})
    assert _ask(owner, "how do I check in")["ai"] is False


def test_assistant_help_topics_uses_the_guide(app):
    with app.test_request_context():
        r = help_ai.search("hold a flat")
    assert r[0]["title"] == help_guide.BY_ID["flat-status"]["title"] and r[0]["url"].startswith("/app")


def test_table_columns_article_is_found_and_translated(app):
    """The Columns button is explained in Help, in every language, and plain questions land on it."""
    owner, _ = signup(app)
    for q in ("how do I hide a column in the table", "show or hide columns", "customize table columns"):
        assert _ask(owner, q)["articles"][0] == "table-columns", q
    en = help_guide.article("table-columns")
    assert en["title"] == "Choose which columns a table shows" and len(en["steps"]) >= 4
    for lang in ("hi", "hi-Latn", "pa"):
        tr = help_guide.article("table-columns", lang)
        assert tr["title"] != en["title"], lang  # translated, not left in English
        assert all(s != e for s, e in zip(tr["steps"], en["steps"])), lang
    # it is the same for every role: no permission is needed to choose your own columns
    assert en["perm"] is None and en["roles"] is None


def test_ping_is_public_and_cheap(client):
    for path in ("/ping", "/healthz"):
        r = client.get(path)
        assert r.status_code == 200 and r.get_json() == {"status": "ok"}
