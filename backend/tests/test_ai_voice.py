"""The voice assistant: answers worded for reading aloud, which cards a spoken "yes" may approve, the per-person
default (voice or text), and the extra tools both assistants share (calls, recent activity, tasks, site visits)."""
import datetime as dt

import httpx

from app.services.ai import actions, assistant, views
from tests.test_ai_assistant import FakeResponse, _lead, approve, undo


def test_voice_chat_gives_plain_speech_and_marks_what_a_yes_may_approve(client):
    lead = _lead(client, status="contacted")
    page = {"entity": "lead", "id": lead["id"], "label": "Priya Sharma"}
    r = client.post("/api/v1/ai/chat", json={"message": "Mark this as interested", "page": page, "voice": True}).get_json()["data"]
    p = r["proposals"][0]
    assert p["kind"] == "update_lead" and p["voice_confirm"] is True and p["auto"] is True  # a small edit to one lead: saved without asking
    assert r["speech"] and not any(ch in r["speech"] for ch in "*#[]|`") and "/app/" not in r["speech"]
    assert client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["status"] == "contacted"  # talking saves nothing by itself
    # typing is unchanged: no speech, no voice flag
    t = client.post("/api/v1/ai/chat", json={"message": "Mark this as interested", "page": page}).get_json()["data"]
    assert "speech" not in t and "views" not in t and "voice_confirm" not in t["proposals"][0] and "auto" not in t["proposals"][0]
    assert "ai" not in client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]  # nothing made by AI yet
    approve(client, p)  # what saying "yes" does: the browser presses the card's Approve
    got = client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]
    assert got["status"] == "qualified"
    # ...and from then on the lead says the AI changed it, on its page and in the list
    assert got["ai"]["updated"] is True and got["ai"]["created"] is False and got["ai"]["by"]
    row = next(r for r in client.get("/api/v1/leads").get_json()["data"] if r["id"] == lead["id"])
    assert row["ai"]["updated"] is True


def test_new_entries_are_saved_without_asking_and_marked_as_made_by_ai(client):
    lead = _lead(client)
    page = {"entity": "lead", "id": lead["id"], "label": "Priya Sharma"}
    r = client.post("/api/v1/ai/chat", json={"message": "Remind me to follow up tomorrow 11am", "page": page, "voice": True}).get_json()["data"]
    p = r["proposals"][0]
    assert p["kind"] == "create_task" and p["auto"] is True
    assert "added" in r["speech"] and "Approve" not in r["speech"]  # it says it is done, it doesn't ask
    res = approve(client, p)  # the voice view runs an `auto` entry straight away
    task = client.get(f"/api/v1/tasks/{res[0]['id']}").get_json()["data"]
    assert task["ai"] == {"created": True, "updated": False, "at": task["ai"]["at"], "by": task["ai"]["by"]}
    mine = client.post("/api/v1/tasks", json={"title": "Typed by hand"}).get_json()["data"]
    assert "ai" not in client.get(f"/api/v1/tasks/{mine['id']}").get_json()["data"]


def test_what_is_saved_at_once_and_what_still_asks():
    op = {"method": "POST", "path": "/api/v1/tasks", "body": {}}
    base = {"ops": [op], "undo": [op]}
    for kind in ("create_lead", "create_task", "log_note", "log_call", "schedule_visit", "update_lead", "update_task"):
        assert actions.voice_auto({**base, "kind": kind}), kind
    for kind in ("update_unit", "convert_lead", "update_visit", "bulk_update_leads", "data_fix", "navigate"):  # important: ask first
        assert not actions.voice_auto({**base, "kind": kind}), kind
    assert not actions.voice_auto({**base, "kind": "create_lead", "duplicates": [{"id": "1"}]})  # might already exist: ask
    assert not actions.voice_auto({**base, "kind": "create_task", "undo": None})


def test_tool_results_become_tables_details_and_numbers():
    t = views.build("list_leads", {"total": 40, "leads": [{"id": "1", "name": "Priya", "status": "new", "score": 80, "source": None, "company": None, "url": "/app/leads/1"}]})[0]
    assert t["type"] == "table" and t["total"] == 40 and t["rows"][0]["url"] == "/app/leads/1"
    assert [c["key"] for c in t["columns"]] == ["name", "status", "score"]  # empty columns are left out
    d = views.build("record_context", {"entity": "lead", "id": "1", "name": "Priya Sharma", "status": "new", "budget_max": 9000000.0, "url": "/app/leads/1",
                                       "recent_activity": [{"type": "note", "title": "Note added", "when": "2026-11-15T06:00:00"}], "notes": ["Wants 3 BHK"]})[0]
    assert d["type"] == "detail" and d["title"] == "Priya Sharma" and {"label": "Budget up to", "value": 9000000.0, "format": "money"} in d["fields"] and d["notes"] == ["Wants 3 BHK"]
    s = views.build("revenue_trend", {"days": 30, "revenue": 5.0, "deals_won": 2, "deals_lost": 1, "new_leads": 9, "conversion_rate": 12.5, "pipeline_value": 7.0})[0]
    assert s["type"] == "stats" and s["items"][0] == {"label": "Revenue", "value": 5.0, "format": "money"}
    assert views.build("list_leads", {"error": "You don't have permission to view leads."}) == [] and views.build("list_leads", {"leads": []}) == []


def test_only_small_undoable_changes_can_be_approved_by_voice():
    op = {"method": "PATCH", "path": "/api/v1/leads/x", "body": {}}
    ok = {"kind": "update_lead", "ops": [op], "undo": [op]}
    assert actions.voice_confirmable(ok)
    assert not actions.voice_confirmable({**ok, "undo": None})  # can't be undone
    assert not actions.voice_confirmable({**ok, "kind": "bulk_update_leads", "items": [{"id": "1", "name": "A"}]})  # many records
    assert not actions.voice_confirmable({**ok, "warning": "This flat is already on hold"})
    assert not actions.voice_confirmable({**ok, "duplicates": [{"id": "1"}]})
    assert not actions.voice_confirmable({**ok, "ops": [op] * 4})
    assert not actions.voice_confirmable({"kind": "navigate", "ops": [], "undo": None})


def test_speakable_strips_markdown_links_and_symbols():
    s = assistant.speakable("**3 open leads** need a call:\n\n- **[Priya Sharma](/app/leads/1)** — ₹85 L · new\n- [Raj](https://x.io/a)\n\n| a | b |\n|---|---|")
    assert s.startswith("3 open leads need a call: Priya Sharma, rupees 85 L, new. Raj")
    assert not any(ch in s for ch in "*[]()|—₹") and "/app" not in s and "http" not in s


def test_default_mode_is_voice_and_each_person_can_change_it(client):
    assert client.get("/api/v1/ai/status").get_json()["data"]["assistant_mode"] == "voice"
    r = client.put("/api/v1/ai/preferences", json={"assistant_mode": "text"})
    assert r.status_code == 200 and r.get_json()["data"]["assistant_mode"] == "text"
    assert client.get("/api/v1/ai/status").get_json()["data"]["assistant_mode"] == "text"
    assert client.put("/api/v1/ai/preferences", json={"assistant_mode": "shout"}).status_code in (400, 422)
    assert client.put("/api/v1/ai/preferences", json={"assistant_mode": "voice"}).get_json()["data"]["assistant_mode"] == "voice"


def test_voice_prompt_and_new_tools_through_a_real_provider(client, monkeypatch):
    lead = _lead(client)
    assert client.post("/api/v1/calls", json={"lead_id": lead["id"], "outcome": "interested", "notes": "Wants a 3 BHK", "phone": "9876543210"}).status_code == 201
    task = client.post("/api/v1/tasks", json={"title": "Send brochure to Priya", "lead_id": lead["id"]}).get_json()["data"]
    starts = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).replace(microsecond=0)
    visit = client.post("/api/v1/meetings", json={"title": "Site visit: Priya", "kind": "site_visit", "lead_id": lead["id"], "starts_at": starts.isoformat(),
                                                  "ends_at": (starts + dt.timedelta(hours=1)).isoformat()}).get_json()["data"]
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        calls.append(json)
        n = len(calls)
        if n == 1:  # the ping when saving the key
            return FakeResponse(200, {"content": [{"type": "text", "text": "OK"}], "usage": {"input_tokens": 1, "output_tokens": 1}})
        if n == 2:
            return FakeResponse(200, {"stop_reason": "tool_use", "usage": {"input_tokens": 50, "output_tokens": 20}, "content": [
                {"type": "tool_use", "id": "t1", "name": "list_calls", "input": {"days": 7}},
                {"type": "tool_use", "id": "t2", "name": "recent_activity", "input": {"days": 1}},
                {"type": "tool_use", "id": "t3", "name": "propose_update_task", "input": {"task": "brochure", "status": "completed"}},
                {"type": "tool_use", "id": "t4", "name": "propose_update_visit", "input": {"lead": lead["id"], "action": "cancel"}}]})
        res = json["messages"][-1]["content"]
        assert "Wants a 3 BHK" in res[0]["content"] and "9876543210" not in res[0]["content"]  # call notes yes, the number never
        # marking a task done is saved at once; cancelling a visit is important, so it waits for a yes
        assert '"events"' in res[1]["content"] and "saving_now" in res[2]["content"] and "awaiting_approval" in res[3]["content"] and "saying yes" in res[3]["content"]
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 80, "output_tokens": 30},
                                  "content": [{"type": "text", "text": "I've prepared **both changes**. Shall I go ahead?"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    r = client.post("/api/v1/ai/chat", json={"message": "brochure task done and cancel Priya's visit", "voice": True}).get_json()["data"]
    assert "read aloud" in calls[1]["system"] and r["speech"] == "I've prepared both changes. Shall I go ahead?"
    assert {t["name"] for t in calls[1]["tools"]} >= {"list_calls", "recent_activity", "propose_update_task", "propose_update_visit"}
    by_kind = {p["kind"]: p for p in r["proposals"]}
    assert by_kind["update_task"]["auto"] and by_kind["update_visit"]["voice_confirm"] and not by_kind["update_visit"]["auto"]
    assert [v["title"] for v in r["views"]] == ["Calls", "Recent activity"] and r["views"][0]["rows"][0]["notes"] == "Wants a 3 BHK"
    res_task = approve(client, by_kind["update_task"])
    assert client.get(f"/api/v1/tasks/{task['id']}").get_json()["data"]["status"] == "completed"
    undo(client, by_kind["update_task"], res_task)
    assert client.get(f"/api/v1/tasks/{task['id']}").get_json()["data"]["status"] == "todo"
    approve(client, by_kind["update_visit"])
    assert client.get(f"/api/v1/meetings/{visit['id']}").get_json()["data"]["status"] == "canceled"
    # a typed chat doesn't get the voice wording
    client.post("/api/v1/ai/chat", json={"message": "hello"})
    assert "read aloud" not in calls[-1]["system"]


def test_a_list_is_shown_not_read_out(client):
    for i in range(3):
        _lead(client, first_name=f"Lead{i}", phone=f"98765000{i:02d}")
    r = client.post("/api/v1/ai/chat", json={"message": "Which leads have not been contacted in 3 days", "voice": True}).get_json()["data"]
    assert r["views"][0]["type"] == "table" and len(r["views"][0]["rows"]) == 3
    assert "Lead0" in r["answer"] and "Lead0" not in r["speech"] and r["speech"].endswith("ones")  # the headline only; the names are in the table


def test_each_voice_session_is_kept_in_history_with_what_was_shown(client):
    for i in range(2):
        _lead(client, first_name=f"Lead{i}", phone=f"98765001{i:02d}")
    r = client.post("/api/v1/ai/chat", json={"message": "Which leads have not been contacted in 3 days", "voice": True, "voice_lang": "hi-Latn"}).get_json()["data"]
    typed = client.post("/api/v1/ai/chat", json={"message": "hello"}).get_json()["data"]
    rows = {c["id"]: c for c in client.get("/api/v1/ai/conversations").get_json()["data"]}
    assert rows[r["conversation_id"]]["voice"] is True and rows[typed["conversation_id"]]["voice"] is False
    msgs = client.get(f"/api/v1/ai/conversations/{r['conversation_id']}").get_json()["data"]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] and all(m["voice"] for m in msgs)
    assert msgs[1]["views"][0]["type"] == "table" and len(msgs[1]["views"][0]["rows"]) == 2  # the table shown on screen, readable again later
    assert client.post("/api/v1/ai/chat", json={"message": "hi", "voice": True, "voice_lang": "fr-FR"}).status_code == 422


def test_the_picked_language_reaches_the_prompt(client, monkeypatch):
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        calls.append(json)
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "text", "text": "Aaj 3 visits hain."}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    client.post("/api/v1/ai/chat", json={"message": "aaj kitne visits hain", "voice": True, "voice_lang": "hi-Latn"})
    assert "Hinglish" in calls[-1]["system"] and "Latin" in calls[-1]["system"]
    client.post("/api/v1/ai/chat", json={"message": "aaj kitne visits hain", "voice": True, "voice_lang": "hi-IN"})
    assert "Devanagari" in calls[-1]["system"]
    client.post("/api/v1/ai/chat", json={"message": "hello", "voice_lang": "hi-IN"})  # typed chats ignore it
    assert "Devanagari" not in calls[-1]["system"]


def test_hinglish_shows_english_letters_and_speaks_devanagari(client, monkeypatch):
    assert assistant.split_say("Aaj 3 visits hain.\nSAY: आज 3 विज़िट्स हैं।") == ("Aaj 3 visits hain.", "आज 3 विज़िट्स हैं।")
    assert assistant.split_say("Aaj 3 visits hain.") == ("Aaj 3 visits hain.", None)
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        calls.append(json)
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1},
                                  "content": [{"type": "text", "text": "Aaj aapke **3 site visits** hain.\n\nSAY: आज आपके 3 साइट विज़िट्स हैं।"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    r = client.post("/api/v1/ai/chat", json={"message": "आज कितने विज़िट्स हैं", "voice": True, "voice_lang": "hi-Latn"}).get_json()["data"]
    assert "SAY:" in calls[-1]["system"] and "short bullets" not in calls[-1]["system"]  # voice drops the screen style
    assert r["answer"] == "Aaj aapke **3 site visits** hain." and r["speech"] == "आज आपके 3 साइट विज़िट्स हैं।"
    msgs = client.get(f"/api/v1/ai/conversations/{r['conversation_id']}").get_json()["data"]["messages"]
    assert "SAY" not in msgs[1]["content"]  # the Devanagari copy is only read aloud, never kept
    client.post("/api/v1/ai/chat", json={"message": "hello"})
    assert "short bullets" in calls[-1]["system"]  # typing keeps it


def test_basic_mode_understands_spoken_hinglish(client):
    from app.services.ai.mock import english

    assert english("aaj kya karna hai").startswith("what should i focus on today")
    assert "not contacted" in english("किन लीड्स से 3 दिन से बात नहीं हुई") and "3 days" in english("किन लीड्स से 3 दिन से बात नहीं हुई")
    assert english("Which leads have not been contacted in 3 days") == "Which leads have not been contacted in 3 days"
    for i in range(2):
        _lead(client, first_name=f"Lead{i}", phone=f"98765002{i:02d}")
    r = client.post("/api/v1/ai/chat", json={"message": "kin leads se 3 din se baat nahi hui", "voice": True, "voice_lang": "hi-Latn"}).get_json()["data"]
    assert r["views"] and r["views"][0]["type"] == "table" and len(r["views"][0]["rows"]) == 2


def test_natural_voice_reads_answers_with_the_openai_key_and_only_then(client, monkeypatch):
    # no key: the browser's own voice is used, and the endpoint says so
    st = client.get("/api/v1/ai/status").get_json()["data"]
    assert st["natural_voice"] is False and "voices" not in st
    assert client.post("/api/v1/ai/speak", json={"text": "Hello"}).status_code == 400

    sent = []

    class Audio:
        status_code, content, text = 200, b"RIFF-fake-wav", ""

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        sent.append((url, headers, json))
        if url.endswith("/chat/completions"):
            return FakeResponse(200, {"choices": [{"message": {"content": "OK"}}], "usage": {}, "model": json["model"]})
        return Audio()

    monkeypatch.setattr(httpx, "post", fake_post)
    client.put("/api/v1/ai/settings", json={"provider": "openai", "api_key": "sk-good-key-9876"})
    st = client.get("/api/v1/ai/status").get_json()["data"]
    assert st["natural_voice"] is True and "voices" not in st
    r = client.post("/api/v1/ai/speak", json={"text": "**Hey!** You've got [3 visits](https://x.in/a) today. 😀", "voice": "coral"})  # a voice sent by an old client is ignored
    assert r.status_code == 200 and r.mimetype == "audio/wav" and r.data == b"RIFF-fake-wav"
    url, headers, body = sent[-1]
    assert url == "https://api.openai.com/v1/audio/speech" and headers["Authorization"] == "Bearer sk-good-key-9876"
    assert body["voice"] == "marin" and "Hindi" in body["instructions"] and body["model"] == "gpt-4o-mini-tts" and body["instructions"]
    assert body["input"] == "Hey! You've got 3 visits today." and "*" not in body["input"] and "http" not in body["input"]
    # Hindi is read by the same voice, from Devanagari
    client.post("/api/v1/ai/speak", json={"text": "आज आपके 3 साइट विज़िट्स हैं।"})
    assert sent[-1][2]["voice"] == "marin" and "साइट" in sent[-1][2]["input"]

    # Gemini / Claude keys can't make speech: the browser voice stays
    client.put("/api/v1/ai/settings", json={"provider": "gemini", "api_key": "AIza-good-key-1234"})
    assert client.get("/api/v1/ai/status").get_json()["data"]["natural_voice"] is False


def test_everything_mona_creates_carries_an_ai_mark_on_every_screen(client):
    # a campaign made by hand has no mark; one made by the assistant (?via=ai, like the browser does after Approve) does
    by_hand = client.post("/api/v1/wa-campaigns/campaigns", json={"name": "By hand"}).get_json()["data"]
    by_ai = client.post("/api/v1/wa-campaigns/campaigns?via=ai", json={"name": "By Mona"}).get_json()["data"]
    assert "ai" not in by_hand and by_ai["ai"]["created"] is True and by_ai["ai"]["updated"] is False
    rows = {c["name"]: c for c in client.get("/api/v1/wa-campaigns/campaigns").get_json()["data"]}
    assert "ai" not in rows["By hand"] and rows["By Mona"]["ai"]["created"] is True and rows["By Mona"]["ai"]["by"]
    assert client.get(f"/api/v1/wa-campaigns/campaigns/{by_ai['id']}").get_json()["data"]["ai"]["created"] is True
    # changing a hand-made record through the assistant marks it "changed by AI"; the earlier mark stays
    client.patch(f"/api/v1/wa-campaigns/campaigns/{by_hand['id']}?via=ai", json={"name": "By hand, edited"})
    got = client.get(f"/api/v1/wa-campaigns/campaigns/{by_hand['id']}").get_json()["data"]
    assert got["ai"]["updated"] is True and got["ai"]["created"] is False


def test_mona_works_out_the_language_herself_and_says_which(client, monkeypatch):
    calls = []
    reply = {"text": "You have 3 visits today."}

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        calls.append(json)
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "text", "text": reply["text"]}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    r = client.post("/api/v1/ai/chat", json={"message": "how many visits today", "voice": True, "voice_lang": "auto"}).get_json()["data"]
    sysmsg = calls[-1]["system"]
    assert r["lang"] == "en" and "speaking English" in sysmsg
    reply["text"] = "आज आपके 3 साइट विज़िट्स हैं।"
    assert client.post("/api/v1/ai/chat", json={"message": "आज कितने विज़िट्स हैं", "voice": True, "voice_lang": "auto"}).get_json()["data"]["lang"] == "hi"
    reply["text"] = "Aaj aapke 3 site visits hain.\nSAY: आज आपके 3 साइट विज़िट्स हैं।"
    h = client.post("/api/v1/ai/chat", json={"message": "aaj kitne visits hain", "voice": True}).get_json()["data"]  # no language sent at all: still automatic
    assert h["lang"] == "hinglish" and h["speech"] == "आज आपके 3 साइट विज़िट्स हैं।" and "speaking Hinglish" in calls[-1]["system"]


def test_mona_answers_in_the_language_they_spoke_whatever_the_model_thinks(client, monkeypatch):
    from app.services.ai.assistant import spoken_lang

    assert spoken_lang("Mere ko jo main yeh template banata hoon campaign ke liye woh kab tak approve hota hai") == "hinglish"
    assert spoken_lang("आज कितने विज़िट्स हैं") == "hi"
    assert spoken_lang("Send it to me") == "en" and spoken_lang("Do I have visits today") == "en"
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        calls.append(json)
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "text", "text": "OK"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    client.post("/api/v1/ai/chat", json={"message": "template kab tak approve hoga", "voice": True, "voice_lang": "auto"})
    assert "speaking Hinglish" in calls[-1]["system"]
    client.post("/api/v1/ai/chat", json={"message": "टेम्पलेट कब तक अप्रूव होगा", "voice": True})
    assert "speaking Hindi" in calls[-1]["system"] and "never in English" in calls[-1]["system"]
    client.post("/api/v1/ai/chat", json={"message": "When will my template be approved", "voice": True})
    assert "speaking English" in calls[-1]["system"]


def test_mona_hears_any_language_through_the_openai_key(client, monkeypatch):
    import io

    assert client.post("/api/v1/ai/hear", data={"file": (io.BytesIO(b"x"), "speech.webm")}, content_type="multipart/form-data").status_code == 400  # no OpenAI key yet
    sent = []

    def fake_post(url, headers=None, json=None, data=None, files=None, timeout=None, **kw):
        sent.append((url, data, files))
        if url.endswith("/chat/completions"):
            return FakeResponse(200, {"choices": [{"message": {"content": "OK"}}], "usage": {}, "model": json["model"]})
        return FakeResponse(200, {"text": "मेरे को template कब तक approve होगा"})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "openai", "api_key": "sk-good-key-9876"}).status_code == 200
    r = client.post("/api/v1/ai/hear", data={"file": (io.BytesIO(b"webm-bytes"), "speech.webm", "audio/webm")}, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["data"]["text"] == "मेरे को template कब तक approve होगा"
    url, data, files = sent[-1]
    assert url.endswith("/audio/transcriptions") and data["model"] == "gpt-4o-transcribe" and "language" not in data and "Hinglish" in data["prompt"]
    assert client.post("/api/v1/ai/hear", data={}, content_type="multipart/form-data").status_code == 400


def test_mona_never_works_in_urdu_script(client, monkeypatch):
    import io

    from app.services.ai import speech as sp

    assert sp.has_urdu_script("میں ٹھیک ہوں") and not sp.has_urdu_script("मैं ठीक हूँ और I am fine")
    from app.services.ai.assistant import spoken_lang
    assert spoken_lang("کیا چل گئے بھائی") == "hi"  # Urdu letters are only ever Hindi heard in the wrong script
    calls = []

    def fake_post(url, headers=None, json=None, data=None, files=None, timeout=None, **kw):
        calls.append((url, data, json))
        if url.endswith("/chat/completions"):
            return FakeResponse(200, {"choices": [{"message": {"content": "OK"}}], "usage": {}, "model": (json or {}).get("model", "x")})
        # the first listen writes Hindi in Urdu script; fixing the language to Hindi gives Devanagari
        return FakeResponse(200, {"text": "کیا چل گئے بھائی" if not (data or {}).get("language") else "क्या चल गए भाई"})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "openai", "api_key": "sk-good-key-9876"}).status_code == 200
    r = client.post("/api/v1/ai/hear", data={"file": (io.BytesIO(b"webm"), "speech.webm", "audio/webm")}, content_type="multipart/form-data")
    assert r.get_json()["data"]["text"] == "क्या चल गए भाई"
    speech_calls = [c for c in calls if c[0].endswith("/audio/transcriptions")]
    assert "language" not in speech_calls[0][1] and speech_calls[1][1]["language"] == "hi"  # asked again only because of the Urdu script
    assert "Urdu" in speech_calls[0][1]["prompt"]
