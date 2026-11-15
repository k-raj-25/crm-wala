"""The voice assistant: answers worded for reading aloud, which cards a spoken "yes" may approve, the per-person
default (voice or text), and the extra tools both assistants share (calls, recent activity, tasks, site visits)."""
import datetime as dt

import httpx

from app.services.ai import actions, assistant
from tests.test_ai_assistant import FakeResponse, _lead, approve, undo


def test_voice_chat_gives_plain_speech_and_marks_what_a_yes_may_approve(client):
    lead = _lead(client, status="contacted")
    page = {"entity": "lead", "id": lead["id"], "label": "Priya Sharma"}
    r = client.post("/api/v1/ai/chat", json={"message": "Mark this as interested", "page": page, "voice": True}).get_json()["data"]
    p = r["proposals"][0]
    assert p["kind"] == "update_lead" and p["voice_confirm"] is True  # one lead, can be undone
    assert r["speech"] and not any(ch in r["speech"] for ch in "*#[]|`") and "/app/" not in r["speech"]
    assert client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["status"] == "contacted"  # talking saves nothing by itself
    # typing is unchanged: no speech, no voice flag
    t = client.post("/api/v1/ai/chat", json={"message": "Mark this as interested", "page": page}).get_json()["data"]
    assert "speech" not in t and "voice_confirm" not in t["proposals"][0]
    approve(client, p)  # what saying "yes" does: the browser presses the card's Approve
    assert client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["status"] == "qualified"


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
        assert '"events"' in res[1]["content"] and "awaiting_approval" in res[2]["content"] and "awaiting_approval" in res[3]["content"]
        return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 80, "output_tokens": 30},
                                  "content": [{"type": "text", "text": "I've prepared **both changes**. Shall I go ahead?"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    assert client.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    r = client.post("/api/v1/ai/chat", json={"message": "brochure task done and cancel Priya's visit", "voice": True}).get_json()["data"]
    assert "read aloud" in calls[1]["system"] and r["speech"] == "I've prepared both changes. Shall I go ahead?"
    assert {t["name"] for t in calls[1]["tools"]} >= {"list_calls", "recent_activity", "propose_update_task", "propose_update_visit"}
    by_kind = {p["kind"]: p for p in r["proposals"]}
    assert by_kind["update_task"]["voice_confirm"] and by_kind["update_visit"]["voice_confirm"]
    res_task = approve(client, by_kind["update_task"])
    assert client.get(f"/api/v1/tasks/{task['id']}").get_json()["data"]["status"] == "completed"
    undo(client, by_kind["update_task"], res_task)
    assert client.get(f"/api/v1/tasks/{task['id']}").get_json()["data"]["status"] == "todo"
    approve(client, by_kind["update_visit"])
    assert client.get(f"/api/v1/meetings/{visit['id']}").get_json()["data"]["status"] == "canceled"
    # a typed chat doesn't get the voice wording
    client.post("/api/v1/ai/chat", json={"message": "hello"})
    assert "read aloud" not in calls[-1]["system"]
