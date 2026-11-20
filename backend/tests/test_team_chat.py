"""Team chat: chats between colleagues, files and voice notes, shared records, mentions, hand-overs, calls and AI notes."""
import io
import json

import pytest

from app.services import push
from tests.conftest import signup
from tests.test_phone_privacy import _member, _user_id

PHONE = "+91 98765 43210"


@pytest.fixture()
def pushed(monkeypatch):
    calls = []
    monkeypatch.setattr(push, "queue", lambda uid, payload: calls.append((str(uid), payload)))
    return calls


def _team(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    return owner, rep, mgr


def _dm(a, b):
    r = a.post("/api/v1/chat/conversations", json={"kind": "direct", "user_id": _user_id(b)})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _say(cl, cid, body, **kw):
    r = cl.post(f"/api/v1/chat/conversations/{cid}/messages", json={"body": body, **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_one_to_one_chat_is_found_again_and_counts_unread(app, pushed):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    assert _dm(rep, owner)["id"] == a["id"]  # the same pair always lands in the same chat
    assert a["kind"] == "direct" and a["title"] == "Rep"
    _say(owner, a["id"], "Hi, did the Sharma family call back?")
    _say(owner, a["id"], "They wanted a 3 BHK")
    assert any(p["type"] == "team_chat" and p["link"] == f"/app/chat/{a['id']}" for uid, p in pushed if uid == _user_id(rep))
    lst = rep.get("/api/v1/chat/conversations").get_json()["data"]
    assert lst[0]["unread"] == 2 and lst[0]["last_preview"] == "They wanted a 3 BHK" and lst[0]["title"] == "Asha Rao"
    pulse = rep.get("/api/v1/chat/pulse", query_string={"since": "2000-01-01T00:00:00+00:00"}).get_json()["data"]
    assert pulse["unread_total"] == 2 and len(pulse["fresh"]) == 2
    msgs = rep.get(f"/api/v1/chat/conversations/{a['id']}/messages", query_string={"read": "1"}).get_json()
    assert [m["body"] for m in msgs["data"]] == ["Hi, did the Sharma family call back?", "They wanted a 3 BHK"]
    assert msgs["meta"]["reads"][_user_id(rep)]
    assert rep.get("/api/v1/chat/pulse").get_json()["data"]["unread_total"] == 0
    # someone outside the chat can't read it
    mgr = _member(app, owner, "viewer", "viewer@acme.io")
    assert mgr.get(f"/api/v1/chat/conversations/{a['id']}/messages").status_code == 404


def test_groups_mentions_reactions_replies_pins_edit_delete_search(app, pushed):
    owner, rep, mgr = _team(app)
    g = owner.post("/api/v1/chat/conversations", json={"kind": "group", "title": "Sales floor", "member_ids": [_user_id(rep)]}).get_json()["data"]
    assert {m["name"] for m in g["members"]} == {"Asha Rao", "Rep"}
    # a rep can't add people to someone else's group; the admin can
    assert rep.post(f"/api/v1/chat/conversations/{g['id']}/members", json={"user_ids": [_user_id(mgr)]}).status_code == 403
    assert owner.post(f"/api/v1/chat/conversations/{g['id']}/members", json={"user_ids": [_user_id(mgr)]}).status_code == 200
    m = _say(owner, g["id"], "@Rep please send the brochure", mentions=[_user_id(rep), "00000000-0000-0000-0000-000000000000"])
    assert m["mentions"] == [_user_id(rep)]
    bell = rep.get("/api/v1/notifications").get_json()["data"]
    assert bell[0]["type"] == "mention" and "mentioned you in Sales floor" in bell[0]["title"] and bell[0]["link"].startswith(f"/app/chat/{g['id']}?m=")
    everyone = _say(owner, g["id"], "Meeting at 5 @all")
    assert set(everyone["mentions"]) == {_user_id(rep), _user_id(mgr)}

    reply = _say(rep, g["id"], "Sent!", reply_to_id=m["id"])
    assert reply["reply_to"]["id"] == m["id"] and reply["reply_to"]["sender"] == "Asha Rao"
    r = owner.post(f"/api/v1/chat/messages/{reply['id']}/react", json={"emoji": "👍"}).get_json()["data"]
    assert r["reactions"] == [{"emoji": "👍", "count": 1, "mine": True, "names": ["Asha Rao"]}]
    assert owner.post(f"/api/v1/chat/messages/{reply['id']}/react", json={"emoji": "👍"}).get_json()["data"]["reactions"] == []
    assert owner.post(f"/api/v1/chat/messages/{m['id']}/pin").get_json()["data"]["pinned"] is True
    assert owner.get(f"/api/v1/chat/conversations/{g['id']}").get_json()["data"]["pinned"][0]["id"] == m["id"]

    assert rep.patch(f"/api/v1/chat/messages/{m['id']}", json={"body": "hacked"}).status_code == 403
    e = owner.patch(f"/api/v1/chat/messages/{m['id']}", json={"body": "@Rep please send the brochure today"}).get_json()["data"]
    assert e["edited"] and e["body"].endswith("today")
    hits = mgr.get("/api/v1/chat/search", query_string={"q": "brochure"}).get_json()["data"]
    assert {h["id"] for h in hits} == {m["id"]} and hits[0]["conversation_title"] == "Sales floor"
    assert rep.delete(f"/api/v1/chat/messages/{reply['id']}").status_code == 204
    after = owner.get(f"/api/v1/chat/conversations/{g['id']}/messages").get_json()["data"]
    gone = next(x for x in after if x["id"] == reply["id"])
    assert gone["deleted"] and gone["body"] is None

    # muted: no push for ordinary messages, but a mention still alerts
    rep.post(f"/api/v1/chat/conversations/{g['id']}/mute", json={"minutes": 60})
    pushed.clear()
    _say(owner, g["id"], "lunch?")
    assert not [p for uid, p in pushed if uid == _user_id(rep)]
    # leaving a group
    assert mgr.delete(f"/api/v1/chat/conversations/{g['id']}/members/{_user_id(mgr)}").status_code == 204
    assert mgr.get(f"/api/v1/chat/conversations/{g['id']}").status_code == 404


def test_shared_lead_card_never_carries_the_phone_and_numbers_in_text_are_masked(app):
    owner, rep, _ = _team(app)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "last_name": "Dhillon", "phone": PHONE, "email": "jas@x.io", "intent": "buy",
                                              "bhk": "3 BHK", "budget_max": 22000000, "locations": ["Sector 50"]}).get_json()["data"]
    a = _dm(owner, rep)
    m = _say(owner, a["id"], "Call her at +91 98765 43210 today", card={"type": "lead", "id": lead["id"]})
    assert m["kind"] == "card" and m["card"]["title"] == "Jasmine Dhillon" and m["card"]["url"] == f"/app/leads/{lead['id']}"
    raw = json.dumps(m["card"])
    assert "43210" not in raw and "jas@x.io" not in raw and "Sector 50" in raw
    seen = rep.get(f"/api/v1/chat/conversations/{a['id']}/messages").get_json()["data"][-1]
    assert "43210" not in seen["body"] and "•" in seen["body"]  # the rep may not see client numbers
    assert "43210" in owner.get(f"/api/v1/chat/conversations/{a['id']}/messages").get_json()["data"][-1]["body"]
    # a rep can't share a lead they can't see
    other = owner.post("/api/v1/leads", json={"first_name": "Hidden", "owner_id": _user_id(owner)}).get_json()["data"]
    assert rep.post(f"/api/v1/chat/conversations/{a['id']}/messages", json={"body": "x", "card": {"type": "lead", "id": other["id"]}}).status_code == 404


def test_discuss_with_team_room_note_and_handover(app):
    owner, rep, mgr = _team(app)
    lead = owner.post("/api/v1/leads", json={"first_name": "Kabir", "owner_id": _user_id(rep)}).get_json()["data"]
    room = owner.post("/api/v1/chat/conversations", json={"kind": "record", "record_type": "lead", "record_id": lead["id"]}).get_json()["data"]
    assert room["kind"] == "record" and room["title"] == "Kabir" and {m["name"] for m in room["members"]} == {"Asha Rao", "Rep"}
    again = rep.post("/api/v1/chat/conversations", json={"kind": "record", "record_type": "lead", "record_id": lead["id"]}).get_json()["data"]
    assert again["id"] == room["id"]
    m = _say(rep, room["id"], "Client wants to visit on Sunday morning")
    n = rep.post(f"/api/v1/chat/messages/{m['id']}/to-note", json={}).get_json()["data"]
    assert n["record_type"] == "lead" and n["record_id"] == lead["id"]
    notes = owner.get("/api/v1/notes", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert notes[0]["body"] == "From team chat, Rep: Client wants to visit on Sunday morning"

    # hand the lead from the rep to the manager: a chat between the two carries the lead, and the manager joins the room
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(mgr)})
    chats = mgr.get("/api/v1/chat/conversations").get_json()["data"]
    dm = next(c for c in chats if c["kind"] == "direct")
    assert dm["title"] == "Rep"
    last = mgr.get(f"/api/v1/chat/conversations/{dm['id']}/messages").get_json()["data"][-1]
    assert last["card"]["id"] == lead["id"] and last["data"]["handover"] and "handed this lead from Rep to Mgr" in last["body"]
    assert any(c["id"] == room["id"] for c in chats)


def test_files_and_voice_notes_are_for_members_only(app):
    owner, rep, mgr = _team(app)
    a = _dm(owner, rep)
    r = owner.post(f"/api/v1/chat/conversations/{a['id']}/files", data={"file": (io.BytesIO(b"OggS" + b"\0" * 100), "note.ogg", "audio/ogg"), "voice": "1", "seconds": "7"},
                   content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    v = r.get_json()["data"]
    assert v["kind"] == "voice" and v["attachments"][0]["seconds"] == 7 and v["attachments"][0]["voice"]
    url = v["attachments"][0]["url"]
    assert rep.get(url).status_code == 200 and rep.get(url).mimetype == "audio/ogg"
    assert mgr.get(url).status_code == 404  # not in that chat
    # chat files don't show in the workspace's file list
    files = owner.get("/api/v1/files").get_json()["data"]
    assert all(f["id"] != v["attachments"][0]["file_id"] for f in files)
    bad = owner.post(f"/api/v1/chat/conversations/{a['id']}/files", data={"file": (io.BytesIO(b"MZ"), "x.exe", "application/x-msdownload")},
                     content_type="multipart/form-data")
    assert bad.status_code == 415


def test_call_rings_connects_passes_signals_and_ends(app, pushed):
    owner, rep, mgr = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls", json={"media": "video"}).get_json()["data"]
    assert call["status"] == "ringing" and call["me"] == "joined"
    assert any(p["type"] == "team_call" for uid, p in pushed if uid == _user_id(rep))
    ringing = rep.get("/api/v1/chat/pulse").get_json()["data"]["ringing"]
    assert [c["id"] for c in ringing] == [call["id"]]
    owner_name = owner.get("/api/v1/auth/me").get_json()["data"]["user"]["name"]
    assert ringing[0]["conversation_title"] == ringing[0]["caller_name"] == owner_name  # a one-on-one call shows who is calling
    assert mgr.get(f"/api/v1/chat/calls/{call['id']}").status_code == 404

    j = rep.post(f"/api/v1/chat/calls/{call['id']}/join").get_json()["data"]
    assert j["status"] == "live" and j["answered_at"]
    assert owner.post(f"/api/v1/chat/calls/{call['id']}/signal", json={"to": _user_id(rep), "kind": "offer", "payload": {"sdp": "v=0"}}).status_code == 204
    got = rep.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"after": 0, "muted": "1"}).get_json()["data"]
    assert got["signals"][0]["kind"] == "offer" and got["signals"][0]["from"] == _user_id(owner)
    # the rep may not see client numbers, but call connection data reaches them untouched (masking it broke the call)
    sdp = "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111 63 9 0 8 13 110 126\r\na=candidate:1467250027 1 udp 2122260223 192.168.1.20 46243 typ host\r\n"
    assert owner.post(f"/api/v1/chat/calls/{call['id']}/signal", json={"to": _user_id(rep), "kind": "offer", "payload": {"sdp": sdp}}).status_code == 204
    again = rep.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"after": got["signals"][0]["seq"]}).get_json()["data"]["signals"]
    assert again[0]["payload"]["sdp"] == sdp
    got = {**got, "signals": again}
    assert rep.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"after": got["signals"][0]["seq"]}).get_json()["data"]["signals"] == []
    assert next(p for p in got["call"]["participants"] if p["id"] == _user_id(rep))["muted"] is True
    # recording shows for everyone
    rec = owner.post(f"/api/v1/chat/calls/{call['id']}/recording/start").get_json()["data"]
    assert rec["recording"]["by"] == "Asha Rao"

    owner.post(f"/api/v1/chat/calls/{call['id']}/leave")
    done = rep.get(f"/api/v1/chat/calls/{call['id']}").get_json()["data"]
    assert done["status"] == "ended"
    msgs = rep.get(f"/api/v1/chat/conversations/{a['id']}/messages").get_json()["data"]
    line = next(m for m in msgs if m["kind"] == "call")
    assert line["data"]["status"] == "ended" and line["body"].startswith("Video call · ")
    assert rep.get("/api/v1/chat/calls").get_json()["data"][0]["id"] == call["id"]


def test_unanswered_call_becomes_a_missed_call_alert(app, pushed):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls", json={"media": "audio"}).get_json()["data"]
    owner.post(f"/api/v1/chat/calls/{call['id']}/leave")  # the caller gave up
    assert rep.get(f"/api/v1/chat/calls/{call['id']}").get_json()["data"]["status"] == "missed"
    bell = rep.get("/api/v1/notifications").get_json()["data"]
    assert bell[0]["type"] == "team_call" and bell[0]["title"] == "Missed voice call from Asha Rao"


def test_declining_a_one_to_one_call_ends_it(app):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls").get_json()["data"]
    assert rep.post(f"/api/v1/chat/calls/{call['id']}/decline").get_json()["data"]["status"] == "missed"
    # declined calls don't also land in the bell as missed
    assert not [n for n in rep.get("/api/v1/notifications").get_json()["data"] if n["type"] == "team_call"]


def test_call_recording_gets_ai_notes(app, monkeypatch):
    from app.services import call_insights

    owner, rep, _ = _team(app)
    monkeypatch.setattr(call_insights, "can_hear", lambda: True)
    monkeypatch.setattr(call_insights, "transcribe", lambda audio, name, mime: "Asha: Rep, send the Sharma family the price list by Friday. Rep: okay, will do.")
    monkeypatch.setattr(call_insights, "summarize", lambda text, **kw: {
        "summary": "Agreed to send the Sharma family the price list.", "key_points": [], "decisions": [], "next_step": "Send price list",
        "follow_up_at": None, "sentiment": "neutral", "language": "english", "action_items": [{"text": "Send price list", "owner": "Rep", "due": None}]})
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls").get_json()["data"]
    rep.post(f"/api/v1/chat/calls/{call['id']}/join")
    heard = []
    real = call_insights.transcribe
    monkeypatch.setattr(call_insights, "transcribe", lambda audio, name, mime: heard.append(mime) or real(audio, name, mime))
    r = owner.post(f"/api/v1/chat/calls/{call['id']}/recording", data={"file": (io.BytesIO(b"\x1aE\xdf\xa3" + b"\0" * 200), "call.webm", "video/webm"),
                                                                        "audio": (io.BytesIO(b"\x1aE\xdf\xa3" + b"\0" * 90), "call-audio.webm", "audio/webm"),
                                                                        "seconds": "95", "summarize": "1"}, content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    out = r.get_json()["data"]
    # the video of the call window is shown; the sound-only copy is kept for AI and never listed in the chat
    assert [a["mime"] for a in out["message"]["attachments"]] == ["video/webm"] and out["message"]["attachments"][0]["recording"]
    assert heard == ["audio/webm"]
    lst = rep.get("/api/v1/chat/conversations").get_json()["data"]
    assert lst[0]["last_preview"].startswith("✨") or "Call recording (1:35)" in lst[0]["last_preview"]
    # a player can jump to any point: the file answers byte ranges
    rng = rep.get(out["message"]["attachments"][0]["url"], headers={"Range": "bytes=10-19"})
    assert rng.status_code == 206 and len(rng.data) == 10 and rng.headers["Content-Range"].endswith("/204")
    v = rep.get(f"/api/v1/chat/calls/{call['id']}").get_json()["data"]
    assert v["summary"]["status"] == "done" and v["summary"]["action_items"][0]["owner"] == "Rep"
    msgs = rep.get(f"/api/v1/chat/conversations/{a['id']}/messages").get_json()["data"]
    assert msgs[-1]["kind"] == "ai" and msgs[-1]["data"]["summary"]["summary"].startswith("Agreed")


def test_ai_notes_without_an_audio_key_say_what_is_needed(app):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls").get_json()["data"]
    rep.post(f"/api/v1/chat/calls/{call['id']}/join")
    owner.post(f"/api/v1/chat/calls/{call['id']}/recording", data={"file": (io.BytesIO(b"\x1aE\xdf\xa3" + b"\0" * 50), "call.webm", "audio/webm")},
               content_type="multipart/form-data")
    r = owner.post(f"/api/v1/chat/calls/{call['id']}/summary")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "ai_audio_unsupported"


def test_meeting_recording_is_kept_on_the_lead_with_ai_notes(app, monkeypatch):
    from app.services import call_insights

    owner, _, _ = _team(app)
    monkeypatch.setattr(call_insights, "can_hear", lambda: True)
    monkeypatch.setattr(call_insights, "transcribe", lambda audio, name, mime: "Client liked tower B, wants 2 parking slots.")
    lead = owner.post("/api/v1/leads", json={"first_name": "Meera"}).get_json()["data"]
    m = owner.post("/api/v1/meetings", json={"title": "Site visit", "lead_id": lead["id"], "starts_at": "2026-11-20T10:00:00+05:30",
                                             "ends_at": "2026-11-20T11:00:00+05:30", "kind": "site_visit"}).get_json()["data"]
    r = owner.post(f"/api/v1/meetings/{m['id']}/recording", data={"file": (io.BytesIO(b"\x1aE\xdf\xa3" + b"\0" * 80), "rec.webm", "audio/webm"), "summarize": "1"},
                   content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    got = r.get_json()["data"]
    assert got["recording_file_id"] and got["ai"]["status"] == "done" and got["summary"] and got["has_transcript"]
    files = owner.get("/api/v1/files", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert files[0]["filename"].startswith("Meeting recording")
    assert "tower B" in owner.get(f"/api/v1/meetings/{m['id']}/transcript").get_json()["data"]["transcript"]


def test_catch_up_and_presence(app):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    for t in ("Site visit moved to 4pm", "Bring the brochure", "Client prefers east facing"):
        _say(owner, a["id"], t)
    r = rep.post(f"/api/v1/chat/conversations/{a['id']}/catch-up")
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["scope"] == "unread" and d["count"] == 3 and d["summary"]
    owner.get("/api/v1/chat/pulse")  # the CRM asks every few seconds while it's open, which is what "online" means
    people = rep.get("/api/v1/chat/people").get_json()["data"]
    me_seen = next(p for p in people if p["name"] == "Asha Rao")
    assert me_seen["presence"]["state"] == "online" and "phone" not in me_seen


def test_mona_reads_and_prepares_a_team_message(app):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    _say(rep, a["id"], "Need help with the Gupta deal")
    from flask import g

    from app.core.auth import _load_identity
    from app.services.ai import actions, tools

    # the assistant runs as the signed-in person: call its tools inside a request made as them
    with app.test_request_context(headers={"Cookie": f"crm_access={owner.c.get_cookie('crm_access').value}"}):
        _load_identity(True)
        g.features = {"ai_assistant"}
        out = tools.run_tool("read_team_chat", {"chat_with": "Rep"})
        assert out["messages"][-1]["text"] == "Need help with the Gupta deal"
        assert tools.run_tool("read_team_chat", {})["unread_total"] == 1
        actions.begin()
        p = tools.run_tool("propose_send_team_message", {"to": "Rep", "message": "On my way"})
        assert p["status"] == "awaiting_approval"
        card = actions.collected()[0]
        assert card["ops"][0]["path"] == "/api/v1/chat/send" and card["ops"][0]["body"]["user_id"] == _user_id(rep)
    sent = owner.post("/api/v1/chat/send", json={"user_id": _user_id(rep), "body": "On my way"}).get_json()["data"]
    assert sent["conversation_id"] == a["id"]


def test_read_receipts_show_delivered_and_read(app):
    owner, rep, mgr = _team(app)
    grp = owner.post("/api/v1/chat/conversations", json={"kind": "group", "title": "Sales", "member_ids": [_user_id(rep), _user_id(mgr)]}).get_json()["data"]
    m = _say(owner, grp["id"], "Team meeting at 5")
    info = owner.get(f"/api/v1/chat/messages/{m['id']}/receipts").get_json()["data"]
    assert info["read"] == [] and info["delivered"] == [] and {p["name"] for p in info["waiting"]} == {"Rep", "Mgr"}
    rep.get("/api/v1/chat/pulse")  # the rep's CRM fetched their chats: delivered, not read yet
    meta = owner.get(f"/api/v1/chat/conversations/{grp['id']}/messages").get_json()["meta"]
    assert meta["delivered"][_user_id(rep)] >= m["created_at"]
    info = owner.get(f"/api/v1/chat/messages/{m['id']}/receipts").get_json()["data"]
    assert [p["name"] for p in info["delivered"]] == ["Rep"] and [p["name"] for p in info["waiting"]] == ["Mgr"]
    mgr.get(f"/api/v1/chat/conversations/{grp['id']}/messages", query_string={"read": "1"})
    info = owner.get(f"/api/v1/chat/messages/{m['id']}/receipts").get_json()["data"]
    assert [p["name"] for p in info["read"]] == ["Mgr"] and info["read"][0]["at"] and [p["name"] for p in info["delivered"]] == ["Rep"]
    # only the sender sees who read their message
    assert rep.get(f"/api/v1/chat/messages/{m['id']}/receipts").status_code == 403


def test_status_busy_away_offline_and_quiet_pushes(app, pushed):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    rep.get("/api/v1/chat/pulse")
    who = lambda: next(p for p in owner.get("/api/v1/chat/people").get_json()["data"] if p["name"] == "Rep")["presence"]  # noqa: E731
    assert who()["state"] == "online"
    r = rep.put("/api/v1/chat/status", json={"status": "busy", "minutes": 60})
    assert r.status_code == 200 and r.get_json()["data"]["me_status"]["status"] == "busy"
    assert who()["state"] == "busy" and who()["until"]
    pushed.clear()
    _say(owner, a["id"], "Quick question")
    assert not [p for uid, p in pushed if uid == _user_id(rep)]  # Busy: no chat pop-ups
    _say(owner, a["id"], "@Rep this one is urgent", mentions=[_user_id(rep)])
    assert [p for uid, p in pushed if uid == _user_id(rep)]  # ...but an @mention still gets through
    assert rep.get("/api/v1/chat/pulse").get_json()["data"]["quiet"] is True
    rep.put("/api/v1/chat/status", json={"status": "away"})
    assert who()["state"] == "away"
    rep.put("/api/v1/chat/status", json={"status": "offline"})
    assert who()["state"] == "offline"
    rep.put("/api/v1/chat/status", json={"status": "auto"})
    assert who()["state"] == "online"
    assert rep.put("/api/v1/chat/status", json={"status": "sleeping"}).status_code in (400, 422)


def test_screen_sharing_status_and_raised_hand(app):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls").get_json()["data"]
    rep.post(f"/api/v1/chat/calls/{call['id']}/join")
    owner.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"screen": "1"})
    v = rep.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"hand": "1"}).get_json()["data"]["call"]
    assert next(p for p in v["participants"] if p["name"] == "Rep")["hand"]
    people = {p["name"]: p["presence"]["state"] for p in rep.get("/api/v1/chat/people").get_json()["data"]}
    assert people["Asha Rao"] == "screen_sharing"
    people = {p["name"]: p["presence"]["state"] for p in owner.get("/api/v1/chat/people").get_json()["data"]}
    assert people["Rep"] == "busy"
    v = rep.get(f"/api/v1/chat/calls/{call['id']}/signals", query_string={"hand": "0"}).get_json()["data"]["call"]
    assert next(p for p in v["participants"] if p["name"] == "Rep")["hand"] is None


def test_call_to_cabin_pops_up_and_the_answer_goes_to_the_chat(app, pushed):
    owner, rep, mgr = _team(app)
    r = owner.post("/api/v1/chat/cabin", json={"user_id": _user_id(rep), "note": "Bring the Sharma file"})
    assert r.status_code == 201, r.get_json()
    assert any(p["type"] == "cabin" for uid, p in pushed if uid == _user_id(rep))
    waiting = rep.get("/api/v1/chat/pulse").get_json()["data"]["cabin"]
    assert len(waiting) == 1 and waiting[0]["from"]["name"] == "Asha Rao" and waiting[0]["note"] == "Bring the Sharma file"
    a = rep.post(f"/api/v1/chat/cabin/{waiting[0]['id']}/answer", json={"answer": "coming"})
    assert a.status_code == 200 and a.get_json()["data"]["body"].startswith("On my way")
    assert rep.get("/api/v1/chat/pulse").get_json()["data"]["cabin"] == []
    conv = owner.get(f"/api/v1/chat/conversations/{waiting[0]['conversation_id']}").get_json()["data"]
    assert conv["can_call_to_cabin"] is True
    # a rep can't call anyone, and nobody answers someone else's call
    assert rep.post("/api/v1/chat/cabin", json={"user_id": _user_id(mgr)}).status_code == 403
    assert rep.get(f"/api/v1/chat/conversations/{waiting[0]['conversation_id']}").get_json()["data"]["can_call_to_cabin"] is False
    # a manager can call the people below them
    assert mgr.post("/api/v1/chat/cabin", json={"user_id": _user_id(rep)}).status_code == 201


def test_call_details_list_recordings(app, monkeypatch):
    owner, rep, _ = _team(app)
    a = _dm(owner, rep)
    call = owner.post(f"/api/v1/chat/conversations/{a['id']}/calls").get_json()["data"]
    rep.post(f"/api/v1/chat/calls/{call['id']}/join")
    for _ in range(2):
        owner.post(f"/api/v1/chat/calls/{call['id']}/recording", data={"file": (io.BytesIO(b"\x1aE\xdf\xa3" + b"\0" * 50), "call.webm", "video/webm"), "seconds": "12"},
                   content_type="multipart/form-data")
    d = rep.get(f"/api/v1/chat/calls/{call['id']}", query_string={"details": "1"}).get_json()["data"]
    assert len(d["recordings"]) == 2 and d["recordings"][0]["by"] == "Asha Rao" and d["recordings"][0]["seconds"] == 12 and d["has_transcript"] is False
