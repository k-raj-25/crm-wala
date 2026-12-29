"""The assistant can do what the person can do on the screens: attendance and leave, deals, clients, messages, calls and
deleting, each as a card that runs the person's own API calls (so their role still decides), with voice saving only the
small, undoable entries straight away."""
from urllib.parse import quote
import datetime as dt

import httpx
import pytest

from app.services.ai import actions
from tests.conftest import signup
from tests.test_ai_assistant import FakeResponse, _lead, approve, undo
from tests.test_attendance import _no_offs, _today, _user_id
from tests.test_phone_privacy import _member
from tests.test_whatsapp import meta  # noqa: F401  (fixture)

HERE = {"lat": 28.4595, "lng": 77.0266, "accuracy": 20}


def _ask(cl, monkeypatch, tool_calls: list[tuple[str, dict]], message="do it", voice=False, connect=True):
    """A real-provider chat whose model calls `tool_calls`; returns (data, tool results the model saw)."""
    seen: list = []

    def fake_post(url, headers=None, json=None, timeout=None, **kw):
        msgs = (json or {}).get("messages") or []
        if not msgs or msgs[-1].get("content") == "Reply with OK.":
            return FakeResponse(200, {"content": [{"type": "text", "text": "OK"}], "usage": {"input_tokens": 1, "output_tokens": 1}})
        last = msgs[-1]["content"]
        if isinstance(last, list) and last and last[0].get("type") == "tool_result":
            seen.extend(c["content"] for c in last)
            return FakeResponse(200, {"stop_reason": "end_turn", "usage": {"input_tokens": 5, "output_tokens": 5}, "content": [{"type": "text", "text": "Done."}]})
        return FakeResponse(200, {"stop_reason": "tool_use", "usage": {"input_tokens": 5, "output_tokens": 5},
                                  "content": [{"type": "tool_use", "id": f"t{i}", "name": n, "input": a} for i, (n, a) in enumerate(tool_calls)]})

    monkeypatch.setattr(httpx, "post", fake_post)
    if connect:
        assert cl.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200
    r = cl.post("/api/v1/ai/chat", json={"message": message, "voice": voice})
    assert r.status_code == 200, r.get_json()
    data = r.get_json()["data"]
    assert data["proposals"] or any("error" in s for s in seen), seen
    return data, seen


def _connect(owner, monkeypatch):
    """The owner saves the workspace's AI key (the provider's key test answers OK)."""
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(200, {"content": [{"type": "text", "text": "OK"}], "usage": {"input_tokens": 1, "output_tokens": 1}}))
    assert owner.put("/api/v1/ai/settings", json={"provider": "anthropic", "api_key": "sk-ant-test-0001"}).status_code == 200


def test_apply_for_leave_in_basic_mode_from_hindi_words(app):
    """The complaint: "मेरे लिए एक छुट्टी अप्लाई कर दो 23 नवंबर 2026 की" now prepares the leave instead of a "go there" card."""
    owner, _ = signup(app)
    _no_offs(owner)
    day = _today() + dt.timedelta(days=8)
    hindi = {11: "नवंबर", 12: "दिसंबर", 1: "जनवरी"}.get(day.month)
    words = f"मेरे लिए एक छुट्टी अप्लाई कर दो {day.day} {hindi} {day.year} की" if hindi else f"apply a leave for me on {day:%d %b %Y}"
    r = owner.post("/api/v1/ai/chat", json={"message": words, "voice": True}).get_json()["data"]
    p = r["proposals"][0]
    assert p["kind"] == "apply_leave" and p["auto"] is True  # your own leave request is saved straight away in voice
    assert {c["key"]: c["to"] for c in p["changes"]}["start_date"] == day.isoformat()
    assert "added" in r["speech"]
    res = approve(owner, p)
    mine = owner.get("/api/v1/attendance/leave").get_json()["data"]
    assert mine[0]["id"] == res[0]["id"] and mine[0]["status"] == "pending" and mine[0]["start_date"] == day.isoformat()
    # the audit trail says the AI did it
    logs = owner.get("/api/v1/audit-logs").get_json()["data"] if owner.get("/api/v1/audit-logs").status_code == 200 else []
    assert not logs or any("(via AI assistant)" in (l.get("actor_label") or "") for l in logs if l.get("action") == "leave.requested")
    undo(owner, p, res)  # undo cancels it
    assert owner.get("/api/v1/attendance/leave").get_json()["data"][0]["status"] == "cancelled"


def test_check_in_and_out_in_basic_mode(app):
    owner, _ = signup(app)
    _no_offs(owner)
    p = owner.post("/api/v1/ai/chat", json={"message": "check me in, I'm at the site"}).get_json()["data"]["proposals"][0]
    assert p["kind"] == "check_in" and p["needs_location"] == "ask" and {c["key"]: c["to"] for c in p["changes"]}["mode"] == "field"
    approve(owner, p, {"location": HERE})  # the browser adds the device's location just before saving
    today = owner.get("/api/v1/attendance/today").get_json()["data"]["today"]
    assert today["mode"] == "field" and today["check_in_loc"]["lat"] == HERE["lat"]
    again = owner.post("/api/v1/ai/chat", json={"message": "check in"}).get_json()["data"]
    assert not again["proposals"] and "already checked in" in again["answer"]
    out = owner.post("/api/v1/ai/chat", json={"message": "check out please", "voice": True}).get_json()["data"]["proposals"][0]
    assert out["kind"] == "check_out" and out["auto"] is True
    approve(owner, out, {"location": None})  # said no to location: fine when the company only asks
    assert owner.get("/api/v1/attendance/today").get_json()["data"]["today"]["check_out_at"]


def test_manager_approves_leave_and_fixes_a_day_but_a_rep_cannot(app, monkeypatch):
    owner, _ = signup(app)
    _no_offs(owner)
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rep_m = next(m for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "rep@acme.io")
    owner.patch(f"/api/v1/calling/members/{rep_m['id']}/manager", json={"reports_to": _user_id(mgr)})
    start = _today() + dt.timedelta(days=4)
    assert rep.post("/api/v1/attendance/leave", json={"kind": "casual", "start_date": start.isoformat()}).status_code == 201
    _connect(owner, monkeypatch)
    # the rep can't approve anyone's leave
    _, seen = _ask(rep, monkeypatch, [("propose_decide_leave", {"approve": True, "person": "Rep"})], connect=False)
    assert "Only managers" in seen[0]
    # the manager reads the team board and approves
    r, seen = _ask(mgr, monkeypatch, [("team_attendance", {}), ("propose_decide_leave", {"approve": True, "person": "Rep", "note": "Enjoy"})], connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "decide_leave" and not p.get("undo") and "Rep" in seen[0]
    approve(mgr, p, {"note": "Enjoy"})
    assert rep.get("/api/v1/attendance/leave").get_json()["data"][0]["status"] == "approved"
    # ...and fixes yesterday for the rep, which can be undone
    y = (_today() - dt.timedelta(days=1)).isoformat()
    r, _ = _ask(mgr, monkeypatch, [("propose_mark_attendance", {"person": "Rep", "date": y, "status": "present", "reason": "Was at a site visit"})], connect=False)
    p = r["proposals"][0]
    res = approve(mgr, p)
    assert res[0]["status"] == "present"
    undo(mgr, p, res)
    # the rep can apply and cancel their own leave by asking
    r, _ = _ask(rep, monkeypatch, [("propose_cancel_leave", {"date": start.isoformat()})], connect=False)
    assert r["proposals"][0]["kind"] == "cancel_leave"
    approve(rep, r["proposals"][0])
    assert rep.get("/api/v1/attendance/leave").get_json()["data"][0]["status"] == "cancelled"


def test_not_enough_leave_asks_instead_of_failing_on_approve(app, monkeypatch):
    owner, _ = signup(app)
    _no_offs(owner)
    far = _today() + dt.timedelta(days=20)
    _, seen = _ask(owner, monkeypatch, [("propose_apply_leave", {"start_date": far.isoformat(), "end_date": (far + dt.timedelta(days=40)).isoformat(), "kind": "sick"})])
    assert "enough sick leave" in seen[0]


def test_deals_clients_and_delete(client, monkeypatch):
    c = _lead(client, first_name="Ravi", last_name="Kumar", email="ravi@example.com")
    _connect(client, monkeypatch)
    r, _ = _ask(client, monkeypatch, [("propose_create_deal", {"lead": "Ravi Kumar", "value": 8500000, "stage": "negotiation"})], connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "create_deal"
    d = approve(client, p)[0]
    assert d["lead_id"] == c["id"] and float(d["value"]) == 8500000
    r, _ = _ask(client, monkeypatch, [("propose_update_deal", {"deal": d["id"], "outcome": "won", "value": 9000000})], connect=False)
    p = r["proposals"][0]
    assert p["warning"] and not actions.voice_auto(p)  # telling the team a deal is won asks first
    res = approve(client, p)
    got = client.get(f"/api/v1/deals/{d['id']}").get_json()["data"]
    assert got["status"] == "won" and float(got["value"]) == 9000000
    undo(client, p, res)
    assert client.get(f"/api/v1/deals/{d['id']}").get_json()["data"]["status"] == "open"
    r, _ = _ask(client, monkeypatch, [("propose_mark_client", {"lead": "Ravi"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "mark_client" and not actions.voice_auto(p)  # a sale is always confirmed
    approve(client, p)
    assert client.get(f"/api/v1/leads/{c['id']}").get_json()["data"]["status"] == "converted"
    r, _ = _ask(client, monkeypatch, [("propose_create_flat_owner", {"fields": {"name": "Meera Nair"}})], connect=False)
    approve(client, r["proposals"][0])
    r, _ = _ask(client, monkeypatch, [("propose_update_flat_owner", {"owner": "Meera", "changes": {"job_title": "Doctor"}})], connect=False)
    assert approve(client, r["proposals"][0])[0]["job_title"] == "Doctor"
    r, _ = _ask(client, monkeypatch, [("propose_delete", {"what": "deal", "record": d["id"]})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "delete" and not p["auto"] and not p["voice_confirm"]  # deleting always needs a tap
    approve(client, p)
    assert client.get(f"/api/v1/deals/{d['id']}").status_code == 404


def test_messages_and_calls_wait_for_a_tap_and_say_why_they_cannot(client, monkeypatch):
    lead = _lead(client, email="priya@example.com")
    r, _ = _ask(client, monkeypatch, [("propose_send_email", {"record": {"type": "lead", "id": lead["id"]}, "subject": "Brochure", "body": "Hi Priya, sharing it."})], voice=True)
    p = r["proposals"][0]
    assert p["kind"] == "send_email" and not p["auto"] and not p["voice_confirm"] and p["ops"][0]["body"]["to"] == ["priya@example.com"]
    # WhatsApp: a typed message only inside the 24-hour window, so the model is told to offer a template instead
    _, seen = _ask(client, monkeypatch, [("propose_send_whatsapp", {"record": {"type": "lead", "id": lead["id"]}, "text": "Hello"})], connect=False)
    assert "24 hours" in seen[0]
    # calling isn't connected: say so plainly
    _, seen = _ask(client, monkeypatch, [("propose_call", {"record": {"type": "lead", "id": lead["id"]}})], connect=False)
    assert "isn't set up" in seen[0]


def test_a_rep_cannot_do_more_through_the_assistant_than_on_the_screens(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    lead = owner.post("/api/v1/leads", json={"first_name": "Owner", "last_name": "Lead"}).get_json()["data"]
    _, seen = _ask(rep, monkeypatch, [("propose_delete", {"what": "lead", "record": lead["id"]})], connect=False)
    assert "doesn't allow" in seen[0] or "doesn't exist" in seen[0]  # no delete right, and the lead isn't theirs to see


def test_voice_rules_for_the_new_kinds():
    op = {"method": "POST", "path": "/api/v1/x", "body": {}}
    for kind in ("apply_leave", "create_deal", "create_flat_owner", "update_flat_owner"):
        assert actions.voice_auto({"kind": kind, "ops": [op], "undo": [op]}), kind
    for kind in ("check_in", "check_out"):  # your own day: no undo, but saved when asked
        assert actions.voice_auto({"kind": kind, "ops": [op], "undo": None}), kind
    assert actions.voice_confirmable({"kind": "place_call", "ops": [op], "undo": None}) and not actions.voice_auto({"kind": "place_call", "ops": [op], "undo": None})
    for kind in ("send_whatsapp", "send_email", "delete", "decide_leave"):
        assert not actions.voice_confirmable({"kind": kind, "ops": [op], "undo": None}), kind


def test_rent_agreements_add_renew_and_decide(client, monkeypatch):
    end = (_today() + dt.timedelta(days=20)).isoformat()
    r, _ = _ask(client, monkeypatch, [("propose_add_rental", {"tenant": "Anil Mehta", "property_label": "B-402 Green Park", "monthly_rent": 35000, "deposit": 100000, "end_date": end})],
                voice=True)
    p = r["proposals"][0]
    assert p["kind"] == "add_rental" and p["auto"] is True  # a new entry: saved at once in voice, with undo
    ag = approve(client, p)[0]
    assert ag["tenant_name"] == "Anil Mehta" and ag["monthly_rent"] == 35000 and ag["end_date"] == end
    r, seen = _ask(client, monkeypatch, [("list_rentals", {}), ("propose_update_rental", {"rental": "Anil", "action": "not_renewing", "note": "Moving out"})], connect=False)
    assert "Anil Mehta" in seen[0]
    p = r["proposals"][0]
    res = approve(client, p)
    assert res[0]["renewal_status"] == "not_renewing"
    undo(client, p, res)
    new_end = (_today() + dt.timedelta(days=385)).isoformat()
    r, _ = _ask(client, monkeypatch, [("propose_update_rental", {"rental": "Anil", "action": "renew", "end_date": new_end, "monthly_rent": 37000})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "renew_rental" and not p["auto"]  # a renewal asks first
    out = approve(client, p)[0]
    assert out["agreement"]["end_date"] == new_end and out["agreement"]["monthly_rent"] == 37000 and out["previous"]["renewal_status"] == "renewed"


def test_projects_towers_floors_and_flats(client, monkeypatch):
    r, _ = _ask(client, monkeypatch, [("propose_create_project", {"name": "Skyline Heights", "fields": {"city": "Gurugram", "sector": "Sector 65", "stage": "under construction"},
                                                                  "tower": {"name": "Tower A", "floors": 3, "units_per_floor": 2, "bhk": "3bhk", "sale_price": 15000000}})])
    p = r["proposals"][0]
    assert p["kind"] == "create_project" and {c["key"]: c["to"] for c in p["changes"]}["total"] == 8
    res = approve(client, p)
    pid = res[0]["id"]
    assert res[1]["units_created"] == 8
    _, seen = _ask(client, monkeypatch, [("propose_create_project", {"name": "skyline heights"})], connect=False)
    assert "already exists" in seen[0]
    r, _ = _ask(client, monkeypatch, [("propose_add_floors", {"project": "Skyline", "tower": "A", "count": 2, "units_per_floor": 2}),
                                      ("propose_add_tower", {"project": "Skyline", "name": "Tower B", "floors": 1, "units_per_floor": 1}),
                                      ("propose_update_project", {"project": "Skyline", "changes": {"rera_id": "RERA-GGM-1", "add_amenities": ["Pool", "Gym"]}})], connect=False)
    floors, tower_b, upd = r["proposals"]
    assert approve(client, floors)[0]["floors"] == 5
    tb = approve(client, tower_b)
    undo(client, tower_b, tb)  # the new tower and its flats go away again
    approve(client, upd)
    got = client.get(f"/api/v1/projects/{pid}").get_json()["data"]
    assert got["rera_id"] == "RERA-GGM-1" and got["amenities"] == ["Pool", "Gym"]
    assert client.get(f"/api/v1/projects/{pid}/towers/{tb[0]['id']}/building").status_code == 404  # undone: Tower B is gone
    r, _ = _ask(client, monkeypatch, [("propose_add_flat", {"project": "Skyline", "tower": "Tower A", "floor": 2})], connect=False)
    flat = approve(client, r["proposals"][0])[0]
    r, _ = _ask(client, monkeypatch, [("propose_edit_flat", {"unit": flat["id"], "facing": "East", "area_sqft": 1650})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["auto"] is True
    approve(client, p)
    u = client.get(f"/api/v1/units/{flat['id']}").get_json()["data"]
    assert u["facing"] == "East" and float(u["area_sqft"]) == 1650
    r, _ = _ask(client, monkeypatch, [("propose_delete", {"what": "flat", "record": flat["id"]})], connect=False)
    approve(client, r["proposals"][0])
    assert client.get(f"/api/v1/units/{flat['id']}").status_code == 404


def _wa(client, meta, lead_phone="919876543210"):
    """Company WhatsApp connected and the lead wrote in the last 24 hours, so a free message (link or PDF) can go from the company number."""
    from tests.test_whatsapp import _connect as _wa_connect, _hook, _inbound

    _wa_connect(client)
    assert _hook(client, _inbound("wamid.IN1", lead_phone, "Hi, please share details")).status_code == 200


def test_share_society_page_from_the_company_number(client, meta, monkeypatch):
    from tests.test_comparisons import _societies

    a, b, _ = _societies(client)
    lead = _lead(client, email="priya@example.com")
    _wa(client, meta)
    r, _ = _ask(client, monkeypatch, [("propose_share_society", {"project": a, "record": {"type": "lead", "id": lead["id"]}})], voice=True)
    p = r["proposals"][0]
    assert p["kind"] == "share_society" and not p["auto"] and not p["voice_confirm"]  # goes to a client: always a tap
    monkeypatch.setattr(httpx, "post", meta.post)  # from here on httpx.post is Meta
    res = approve(client, p)
    sent = meta.messages[-1]
    assert sent["type"] == "text" and res[0]["url"] in sent["text"]["body"] and sent["text"]["body"].startswith("Hi Priya")
    # by email: the share endpoint emails the page link
    r, _ = _ask(client, monkeypatch, [("propose_share_society", {"project": a, "record": {"type": "lead", "id": lead["id"]}, "channel": "email"})], connect=False)
    p = r["proposals"][0]
    assert p["ops"][0]["body"]["channel"] == "email" and p["ops"][0]["body"]["to"] == ["priya@example.com"]
    # a comparison PDF from the company number: uploaded to WhatsApp and sent as a document
    r, _ = _ask(client, monkeypatch, [("propose_send_comparison", {"record": {"type": "lead", "id": lead["id"]}, "projects": [a, b]})], connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "send_comparison" and len(p["ops"]) == 2
    monkeypatch.setattr(httpx, "post", meta.post)
    approve(client, p)
    assert meta.uploads and meta.messages[-1]["type"] == "document"
    _, seen = _ask(client, monkeypatch, [("propose_send_comparison", {"record": {"type": "lead", "id": lead["id"]}, "projects": [a]})], connect=False)
    assert "2 to 4" in seen[0]


def test_share_without_the_company_number_gives_a_whatsapp_button(client, monkeypatch):
    from tests.test_comparisons import _societies

    a, _, _ = _societies(client)
    lead = _lead(client)
    r, _ = _ask(client, monkeypatch, [("propose_share_society", {"project": a, "record": {"type": "lead", "id": lead["id"]}, "message": "Have a look"})])
    p = r["proposals"][0]
    assert p["open_label"] == "Open WhatsApp chat" and len(p["ops"]) == 1
    res = approve(client, p)
    assert res[0]["chat_url"] == f"/app/leads/{lead['id']}?tab=whatsapp&text=Have%20a%20look%0A%0A" + quote(res[0]["url"])  # the CRM chat, no number in the link


def test_whatsapp_templates_list_and_send(client, meta, monkeypatch):
    from tests.test_whatsapp import _connect as _wa_connect

    lead = _lead(client)
    _wa_connect(client)  # no message from the lead: outside the 24-hour window, templates still work
    rec = {"type": "lead", "id": lead["id"]}
    r, seen = _ask(client, monkeypatch, [("list_whatsapp_templates", {}),
                                         ("propose_send_whatsapp_template", {"record": rec, "template": "site_visit_reminder", "params": ["Priya", "Skyline", "Sunday 11 AM"]})])
    assert "site_visit_reminder" in seen[0]
    p = r["proposals"][0]
    assert p["kind"] == "send_whatsapp_template" and not p.get("auto")
    assert "a reminder about your site visit to Skyline on Sunday 11 AM" in {c["key"]: c["to"] for c in p["changes"]}["preview"]
    monkeypatch.setattr(httpx, "post", meta.post)
    approve(client, p)
    assert meta.messages[-1]["template"]["name"] == "site_visit_reminder"
    _, seen = _ask(client, monkeypatch, [("propose_send_whatsapp_template", {"record": rec, "template": "site_visit_reminder", "params": ["Priya"]})], connect=False)
    assert "needs 3 value" in seen[0]
    _, seen = _ask(client, monkeypatch, [("propose_send_whatsapp_template", {"record": rec, "template": "no_such_one"})], connect=False)
    assert "no approved template" in seen[0]


def test_owner_settings_attendance_reminders_and_assignment(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    r, seen = _ask(owner, monkeypatch, [("get_settings", {"area": "attendance"}),
                                        ("propose_update_settings", {"area": "attendance", "changes": {"start_time": "9:30 am", "weekly_off": ["sun", "sat"], "allowances.casual": 10},
                                                                     "add_holidays": [{"date": "2026-12-25", "name": "Christmas"}]})], voice=True, connect=False)
    assert "Office starts" in seen[0]
    p = r["proposals"][0]
    assert p["kind"] == "update_settings" and not p["auto"] and p["voice_confirm"]  # company-wide: a yes or a tap, never saved on its own
    approve(owner, p)
    s = owner.get("/api/v1/attendance/settings").get_json()["data"]["settings"]
    assert s["start_time"] == "09:30" and s["weekly_off"] == ["sat", "sun"] and s["allowances"]["casual"] == 10 and s["holidays"] == [{"date": "2026-12-25", "name": "Christmas"}]
    undo(owner, p, [])
    s = owner.get("/api/v1/attendance/settings").get_json()["data"]["settings"]
    assert s["start_time"] == "10:00" and s["weekly_off"] == ["sun"] and s["allowances"]["casual"] == 12 and s["holidays"] == []
    r, _ = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "reminders", "changes": {"lead_minutes": 20, "sound": "off"}}),
                                     ("propose_update_settings", {"area": "lead_assignment", "changes": {"mode": "review", "pool": ["Rep"]}})], connect=False)
    rem, la = r["proposals"]
    approve(owner, rem)
    approve(owner, la)
    assert owner.get("/api/v1/reminders/settings").get_json()["data"]["settings"]["lead_minutes"] == 20
    routing = owner.get("/api/v1/lead-routing/settings").get_json()["data"]["settings"]
    assert routing["mode"] == "review" and len(routing["pool"]) == 1
    r, _ = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "welcome", "changes": {"enabled": True, "email.subject": "Welcome {{first_name}}"}})], connect=False)
    approve(owner, r["proposals"][0])
    w = owner.get("/api/v1/auto-welcome/settings").get_json()["data"]["settings"]
    assert w["enabled"] and w["email"]["subject"] == "Welcome {{first_name}}"
    _, seen = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "welcome", "changes": {"whatsapp.enabled": True}})], connect=False)
    assert "template" in seen[0]
    _, seen = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "attendance", "changes": {"end_time": "8 am"}})], connect=False)
    assert "close after it opens" in seen[0]
    # a rep can't change company settings through the assistant
    _, seen = _ask(rep, monkeypatch, [("propose_update_settings", {"area": "reminders", "changes": {"enabled": False}})], connect=False)
    assert "doesn't allow" in seen[0]


def test_team_invites_roles_and_access(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    _member(app, owner, "sales_rep", "rahul@acme.io")
    r, _ = _ask(owner, monkeypatch, [("propose_invite_member", {"email": "neha@acme.io", "role": "sales rep"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "invite_member" and not p["voice_confirm"]  # an email goes out: a tap
    approve(owner, p)
    assert any(i["email"] == "neha@acme.io" for i in owner.get("/api/v1/team/invitations").get_json()["data"])
    r, _ = _ask(owner, monkeypatch, [("propose_update_member", {"member": "Rahul", "role": "manager"})], connect=False)
    p = r["proposals"][0]
    approve(owner, p)
    team = {m["email"]: m for m in owner.get("/api/v1/team/members").get_json()["data"]}
    assert team["rahul@acme.io"]["role"]["key"] == "manager"
    undo(owner, p, [])
    r, _ = _ask(owner, monkeypatch, [("propose_update_member", {"member": "rahul@acme.io", "status": "disabled"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["warning"] and not p["voice_confirm"]  # turning someone off signs them out: a tap
    approve(owner, p)
    team = {m["email"]: m for m in owner.get("/api/v1/team/members").get_json()["data"]}
    assert team["rahul@acme.io"]["status"] == "disabled" and team["rahul@acme.io"]["role"]["key"] == "sales_rep"
    r, _ = _ask(owner, monkeypatch, [("propose_update_member", {"member": "Rahul", "status": "active"}), ("propose_cancel_invite", {"email": "neha@acme.io"})], connect=False)
    for p in r["proposals"]:
        approve(owner, p)
    assert not owner.get("/api/v1/team/invitations").get_json()["data"]
    r, _ = _ask(owner, monkeypatch, [("propose_remove_member", {"member": "Rahul"})], connect=False)
    p = r["proposals"][0]
    assert not p["undo"]
    approve(owner, p)
    assert "rahul@acme.io" not in {m["email"] for m in owner.get("/api/v1/team/members").get_json()["data"]}
    _, seen = _ask(owner, monkeypatch, [("propose_invite_member", {"email": "x@acme.io", "role": "owner"})], connect=False)
    assert "can't invite" in seen[0]


def test_tags_and_lead_statuses(client, monkeypatch):
    lead = _lead(client, tags=["vip"])
    r, _ = _ask(client, monkeypatch, [("propose_manage_tag", {"action": "add", "name": "Hot buyer", "color": "red"})])
    p = r["proposals"][0]
    res = approve(client, p)
    assert res[0]["name"] == "Hot buyer" and res[0]["color"] == "#ef4444"
    undo(client, p, res)
    assert "Hot buyer" not in {t["name"] for t in client.get("/api/v1/tags").get_json()["data"]}
    if "vip" not in {t["name"] for t in client.get("/api/v1/tags").get_json()["data"]}:
        client.post("/api/v1/tags", json={"name": "vip"})
    r, _ = _ask(client, monkeypatch, [("propose_manage_tag", {"action": "rename", "name": "vip", "new_name": "VIP buyer"})], connect=False)
    p = r["proposals"][0]
    approve(client, p)
    assert client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["tags"] == ["VIP buyer"]  # renamed on the lead too
    undo(client, p, [])
    assert client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["tags"] == ["vip"]
    r, _ = _ask(client, monkeypatch, [("propose_manage_tag", {"action": "delete", "name": "vip"})], connect=False)
    p = r["proposals"][0]
    assert p["warning"] and not p["undo"]
    r, _ = _ask(client, monkeypatch, [("propose_manage_lead_status", {"action": "add", "label": "Site visit done", "color": "teal"})], connect=False)
    p = r["proposals"][0]
    approve(client, p)
    keys = [s["key"] for s in client.get("/api/v1/workspace").get_json()["data"]["lead_statuses"]]
    assert "site_visit_done" in keys and keys.index("site_visit_done") < keys.index("converted")
    undo(client, p, [])
    _, seen = _ask(client, monkeypatch, [("propose_manage_lead_status", {"action": "remove", "status": "new"})], connect=False)
    assert "can't be removed" in seen[0]
    _, seen = _ask(client, monkeypatch, [("propose_manage_lead_status", {"action": "remove", "status": lead["status"]})], connect=False)
    assert "can't be removed" in seen[0] or "still" in seen[0]


@pytest.fixture()
def cmeta(monkeypatch):
    from app.services import wa_templates, whatsapp
    from tests.test_wa_campaigns import CampaignMeta

    m = CampaignMeta()
    for mod in (whatsapp, wa_templates):
        monkeypatch.setattr(mod.httpx, "get", m.get)
        monkeypatch.setattr(mod.httpx, "post", m.post)
    return m


def test_whatsapp_campaigns_made_sent_and_paused(app, cmeta, monkeypatch):
    from tests.test_wa_campaigns import _all_day, _allow, _lead as _wlead
    from tests.test_whatsapp import _connect as _wa_connect

    owner, _ = signup(app)
    _wa_connect(owner)
    _all_day(owner)
    a = _wlead(owner, "Asha", "+91 98000 00001")
    b = _wlead(owner, "Bala", "+91 98000 00002")
    _wlead(owner, "Chetan", "+91 98000 00003")  # never agreed to offers: left out
    _allow(owner, a["id"], b["id"])
    _connect(owner, monkeypatch)
    r, _ = _ask(owner, monkeypatch, [("propose_create_campaign", {"name": "Diwali offer", "template": "diwali_offer", "params": ["{{first_name}}", "{{project}}"],
                                                                  "audience": {"entity": "leads", "sources": ["99acres"]}, "send": "now"})], voice=True, connect=False)
    p = r["proposals"][0]
    rows = {c["key"]: c["to"] for c in p["changes"]}
    assert p["kind"] == "create_campaign" and p["warning"] and not p["voice_confirm"] and not p["undo"]  # many people, can't be undone: a tap
    assert rows["count"].startswith("2 people") and rows["params"] == ["{{first_name}}", "{{project}}"]
    monkeypatch.setattr(httpx, "post", cmeta.post)
    res = approve(owner, p)
    assert res[2]["status"] in ("sending", "done") and res[2]["total"] == 2
    assert {m["to"] for m in cmeta.messages if m.get("type") == "template"} == {"919800000001", "919800000002"}
    assert cmeta.messages[-1]["template"]["components"][0]["parameters"][0]["text"] in ("Asha", "Bala")  # each person's own name, not "{{first_name}}"
    # a draft, then scheduled, then paused (they just got one, so the gap between campaigns is turned off for the test)
    _, seen = _ask(owner, monkeypatch, [("propose_create_campaign", {"name": "Again", "template": "diwali_offer", "params": ["a", "b"], "send": "now"})], connect=False)
    assert "Nobody" in seen[0] and "left out" in seen[0]
    owner.put("/api/v1/wa-campaigns/settings", json={"gap_days": 0})
    later = (dt.datetime.now() + dt.timedelta(days=2)).replace(microsecond=0).isoformat()
    r, _ = _ask(owner, monkeypatch, [("propose_create_campaign", {"name": "Weekend visit", "template": "diwali_offer", "params": ["{{first_name}}", "Skyline"]})], connect=False)
    p = r["proposals"][0]
    assert p["undo"]
    approve(owner, p)
    r, seen = _ask(owner, monkeypatch, [("list_campaigns", {}), ("propose_campaign_action", {"campaign": "Weekend", "action": "send", "scheduled_at": later})], connect=False)
    assert "Weekend visit" in seen[0] and "Diwali offer" in seen[0]
    approve(owner, r["proposals"][0])
    r, _ = _ask(owner, monkeypatch, [("propose_campaign_action", {"campaign": "Weekend visit", "action": "pause"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["voice_confirm"]  # pausing can be undone (resume): a yes is enough
    approve(owner, p)
    listed = {c["name"]: c["status"] for c in owner.get("/api/v1/wa-campaigns/campaigns").get_json()["data"]}
    assert listed["Weekend visit"] == "paused"
    _, seen = _ask(owner, monkeypatch, [("propose_campaign_action", {"campaign": "Diwali offer", "action": "resume"})], connect=False)
    assert "can't be" in seen[0]
    _, seen = _ask(owner, monkeypatch, [("propose_create_campaign", {"name": "x", "template": "diwali_offer", "params": ["Hi"]})], connect=False)
    assert "2 blank" in seen[0]
    # consent: Chetan agreed on the phone
    r, _ = _ask(owner, monkeypatch, [("propose_set_wa_consent", {"record": {"type": "lead", "name": "Chetan Test"}, "status": "allowed", "note": "on call"})], connect=False)
    approve(owner, r["proposals"][0])
    leads = {x["first_name"]: x for x in owner.get("/api/v1/leads").get_json()["data"]}
    assert leads["Chetan"]["wa_marketing"] == "allowed"


def test_only_the_owner_runs_campaigns_through_the_assistant(app, cmeta, monkeypatch):
    from tests.test_whatsapp import _connect as _wa_connect

    owner, _ = signup(app)
    _wa_connect(owner)
    _connect(owner, monkeypatch)
    admin = _member(app, owner, "admin", "admin@acme.io")
    _, seen = _ask(admin, monkeypatch, [("list_campaigns", {}), ("propose_create_campaign", {"name": "x", "template": "diwali_offer"})], connect=False)
    assert all("only the owner" in s for s in seen)


def test_my_own_settings_and_any_company_setting(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    # anyone: their own look, language, notifications and profile, saved at once in voice with undo
    r, seen = _ask(rep, monkeypatch, [("get_settings", {"area": "my_notifications"}),
                                      ("propose_update_settings", {"area": "my_look", "changes": {"mode": "dark", "text": "large"}})], voice=True, connect=False)
    assert "New lead: by email" in seen[0]
    p = r["proposals"][0]
    assert p["kind"] == "update_my_settings" and p["auto"] is True
    approve(rep, p)
    mine = rep.get("/api/v1/appearance").get_json()["data"]["mine"]
    assert mine["mode"] == "dark" and mine["text"] == "large"
    undo(rep, p, [])
    assert "text" not in rep.get("/api/v1/appearance").get_json()["data"]["mine"]  # back to following the company
    r, _ = _ask(rep, monkeypatch, [("propose_update_settings", {"area": "my_language", "changes": {"language": "Hinglish"}}),
                                   ("propose_update_settings", {"area": "my_notifications", "changes": {"prefs.new_lead.email": True}}),
                                   ("propose_update_settings", {"area": "my_profile", "changes": {"job_role": "Senior advisor"}})], connect=False)
    for p in r["proposals"]:
        approve(rep, p)
    assert rep.get("/api/v1/language").get_json()["data"]["mine"] == "hi-Latn"
    n = {x["type"]: x for x in rep.get("/api/v1/me/notification-preferences").get_json()["data"]}
    assert n["new_lead"]["email"] is True and n["new_lead"]["in_app"] is True  # the other switch is kept
    # company pages: the owner can, a rep can't
    r, _ = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "first_call", "changes": {"seconds": 120}}),
                                     ("propose_update_settings", {"area": "lead_visibility", "changes": {"rep": "team"}}),
                                     ("propose_update_settings", {"area": "company", "changes": {"name": "Acme Realty"}})], connect=False)
    for p in r["proposals"]:
        assert p["kind"] == "update_settings"
        approve(owner, p)
    assert owner.get("/api/v1/first-call/settings").get_json()["data"]["settings"]["seconds"] == 120
    assert owner.get("/api/v1/workspace").get_json()["data"]["name"] == "Acme Realty"
    _, seen = _ask(rep, monkeypatch, [("propose_update_settings", {"area": "lead_visibility", "changes": {"rep": "all"}})], connect=False)
    assert "Only the owner" in seen[0]


def test_pipelines_automations_custom_fields_teams_and_roles(client, monkeypatch):
    r, _ = _ask(client, monkeypatch, [("propose_manage_pipeline", {"action": "add_stage", "name": "Loan approved", "probability": 80}),
                                      ("propose_manage_pipeline", {"action": "edit_stage", "stage": "Negotiation", "probability": 65})])
    add, edit = r["proposals"]
    approve(client, add)
    approve(client, edit)
    stages = {s["name"]: s for s in client.get("/api/v1/pipelines").get_json()["data"][0]["stages"]}
    assert stages["Loan approved"]["probability"] == 80 and stages["Negotiation"]["probability"] == 65
    undo(client, edit, [])
    r, _ = _ask(client, monkeypatch, [("propose_manage_pipeline", {"action": "remove_stage", "stage": "Loan approved"})], connect=False)
    approve(client, r["proposals"][0])
    assert "Loan approved" not in {s["name"] for s in client.get("/api/v1/pipelines").get_json()["data"][0]["stages"]}
    # an automation: new lead -> tag + task to call {{first_name}}
    r, _ = _ask(client, monkeypatch, [("propose_create_automation", {"name": "New lead call", "trigger": "new lead", "steps": [
        {"action": "add_tag", "tag": "fresh"}, {"action": "create_task", "title": "Call {{first_name}}", "due_in_days": 0}]})], connect=False)
    p = r["proposals"][0]
    res = approve(client, p)
    a = client.get(f"/api/v1/automations/{res[0]['id']}").get_json()["data"]
    assert a["is_active"] and a["graph"]["nodes"][2]["data"]["config"]["title"] == "Call {{first_name}}"  # kept for each lead, not filled by the card
    lead = _lead(client, first_name="Meena")
    assert "fresh" in client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]["tags"]
    r, seen = _ask(client, monkeypatch, [("list_automations", {}), ("propose_update_automation", {"automation": "New lead call", "action": "off"})], connect=False)
    assert "New lead call" in seen[0]
    approve(client, r["proposals"][0])
    assert not client.get(f"/api/v1/automations/{res[0]['id']}").get_json()["data"]["is_active"]
    # custom field, team, role
    r, _ = _ask(client, monkeypatch, [("propose_manage_custom_field", {"action": "add", "label": "Loan needed", "on": "lead", "field_type": "dropdown", "options": ["Yes", "No"]}),
                                      ("propose_manage_team_group", {"action": "add", "name": "Gurgaon sales"}),
                                      ("propose_manage_role", {"action": "add", "name": "Senior rep", "like": "sales rep", "add": ["leads.delete"]})], connect=False)
    cf, team, role = r["proposals"]
    cres = approve(client, cf)
    assert cres[0]["label"] == "Loan needed" and cres[0]["options"] == ["Yes", "No"]
    undo(client, cf, cres)
    approve(client, team)
    assert "Gurgaon sales" in {t["name"] for t in client.get("/api/v1/teams").get_json()["data"]}
    rres = approve(client, role)
    assert "leads.delete" in rres[0]["permissions"] and "leads.read" in rres[0]["permissions"]
    _, seen = _ask(client, monkeypatch, [("propose_manage_role", {"action": "change", "name": "Sales rep", "add": ["leads.delete"]})], connect=False)
    assert "built-in" in seen[0]


def test_import_pasted_rows_and_merge_duplicates(client, monkeypatch):
    text = "Name\tPhone\tEmail\tSource\nRavi Kumar\t9811122233\travi@example.com\twebsite\nSita Rao\t9822233344\tsita@example.com\t99acres"
    r, _ = _ask(client, monkeypatch, [("propose_import", {"entity": "leads", "text": text})])
    p = r["proposals"][0]
    assert p["kind"] == "import_rows" and {c["key"]: c["to"] for c in p["changes"]}["check"].startswith("2 ready")
    res = approve(client, p)
    assert res[0]["created"] == 2
    names = {l["first_name"] for l in client.get("/api/v1/leads").get_json()["data"]}
    assert {"Ravi", "Sita"} <= names
    # a duplicate of Ravi, found and merged
    client.post("/api/v1/leads", json={"first_name": "Ravi", "last_name": "K", "email": "ravi@example.com"})
    r, seen = _ask(client, monkeypatch, [("find_duplicates", {"entity": "lead"}), ("propose_navigation", {"url": "/app/settings/data", "label": "Duplicates"})], connect=False)
    import json as _json

    group = _json.loads(seen[0])["groups"][0]
    keep, other = group["records"][0]["id"], group["records"][1]["id"]
    r, _ = _ask(client, monkeypatch, [("propose_merge_duplicates", {"entity": "lead", "keep": keep, "merge": [other]})], connect=False)
    p = r["proposals"][0]
    assert p["warning"] and not p["undo"]
    assert approve(client, p)[0]["merged"] == 1
    assert client.get(f"/api/v1/leads/{other}").status_code == 404
