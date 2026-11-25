"""The November 2026 audit: everything left on the screens is now doable through Mira (crm_lookup to read any screen,
downloads, builders, bulk changes, notes and call logs, email templates, meetings, towers, WhatsApp templates and
WhatsApp Automation, training, integrations and the last settings pages), still as cards the person's own role decides."""
import datetime as dt
import json

import httpx

from app.services.ai import actions
from tests.conftest import signup
from tests.test_ai_assistant import _lead, approve, undo
from tests.test_ai_do_everything import _ask, _connect, cmeta  # noqa: F401  (cmeta is a fixture)
from tests.test_phone_privacy import _member

NAV = ("propose_navigation", {"url": "/app", "label": "Home"})


def _later(days=2, hour=11):
    return (dt.datetime.now() + dt.timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()


def test_crm_lookup_reads_screens_with_the_persons_own_rights(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    lead = _lead(owner)
    owner.post("/api/v1/tasks", json={"title": "Call Priya back", "due_at": _later(1), "lead_id": lead["id"]})
    today, week = dt.date.today().isoformat(), (dt.date.today() + dt.timedelta(days=6)).isoformat()
    # several lookups in one chat, then a change in the same chat still saves in the right workspace
    r, seen = _ask(owner, monkeypatch, [("crm_lookup", {"what": "calendar", "from_date": today, "to_date": week}), ("crm_lookup", {"what": "pipelines"}),
                                        ("crm_lookup", {"what": "notifications"}), ("crm_lookup", {"what": "whatsapp_chat", "record": lead["id"]}),
                                        ("propose_create_task", {"title": "Send brochure", "due_at": _later(1)})], connect=False)
    cal, pipes, notes, chat = (json.loads(s) for s in seen[:4])
    assert any(e["title"] == "Call Priya back" for e in cal["data"]) and pipes["data"][0]["stages"]
    assert notes["what"] == "notifications" and ("error" in chat or "messages" in chat["data"])
    res = approve(owner, r["proposals"][0])
    assert owner.get(f"/api/v1/tasks/{res[0]['id']}").status_code == 200
    # the endpoint's own permission decides: a rep can't read the audit log; unknown lookups list what exists
    _, seen = _ask(rep, monkeypatch, [("crm_lookup", {"what": "audit_log"}), ("crm_lookup", {"what": "nope"}), NAV], connect=False)
    assert "error" in json.loads(seen[0]) and "calendar" in json.loads(seen[1])["error"]
    _, seen = _ask(owner, monkeypatch, [("crm_lookup", {"what": "audit_log", "search": "task"}), NAV], connect=False)
    assert json.loads(seen[0])["data"]
    # phone numbers stay hidden from employees when the owner hides them
    owner.patch("/api/v1/workspace", json={"hide_phones": True})
    _, seen = _ask(rep, monkeypatch, [("crm_lookup", {"what": "flats_for_lead", "record": lead["id"]}), ("crm_lookup", {"what": "members"}), NAV], connect=False)
    assert "9876543210" not in seen[0] + seen[1]


def test_downloads_lists_reports_and_attendance(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    _lead(owner)
    r, _ = _ask(owner, monkeypatch, [("propose_download", {"what": "leads"}), ("propose_download", {"what": "report", "report": "leads", "format": "pdf", "days": 60}),
                                     ("propose_download", {"what": "attendance", "month": dt.date.today().strftime("%Y-%m")}), ("propose_download", {"what": "everything"})],
                voice=True, connect=False)
    leads, report, att, everything = r["proposals"]
    assert leads["kind"] == "download" and leads["ops"][0]["download"].endswith(".csv") and leads["voice_confirm"] and not leads["auto"]
    for p in (leads, report, att, everything):
        op = p["ops"][0]
        got = owner.get(op["path"] + ("&" if "?" in op["path"] else "?") + "via=ai")
        assert got.status_code == 200 and not got.is_json, (op, got.status_code)
    assert b"Priya" in owner.get(leads["ops"][0]["path"]).data and report["ops"][0]["path"].endswith("export.pdf?days=60")
    _, seen = _ask(owner, monkeypatch, [("propose_download", {"what": "report", "report": "nope"}), ("propose_download", {"what": "flat_comparison", "flats": []})],
                   connect=False)
    assert "Which report?" in seen[0] and "2 to" in seen[1]


def test_builders_bulk_changes_and_notifications(client, monkeypatch):
    r, _ = _ask(client, monkeypatch, [("propose_create_builder", {"fields": {"name": "DLF", "website": "https://dlf.in", "location": "Gurugram"}})], voice=True)
    p = r["proposals"][0]
    assert p["kind"] == "create_builder" and p["auto"]
    b = approve(client, p)[0]
    r, _ = _ask(client, monkeypatch, [("propose_update_builder", {"builder": "DLF", "changes": {"type": "Developer", "notes": "Big launches"}})], connect=False)
    res = approve(client, r["proposals"][0])
    got = client.get(f"/api/v1/companies/{b['id']}").get_json()["data"]
    assert got["industry"] == "Developer" and got["description"] == "Big launches"
    undo(client, r["proposals"][0], res)
    assert client.get(f"/api/v1/companies/{b['id']}").get_json()["data"]["industry"] is None
    # many tasks at once: my overdue ones marked done, and undone
    past = (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
    ids = [client.post("/api/v1/tasks", json={"title": f"Old {i}", "due_at": past}).get_json()["data"]["id"] for i in range(3)]
    r, _ = _ask(client, monkeypatch, [("propose_bulk_update", {"what": "task", "action": "complete", "task_view": "overdue"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "bulk_task" and len(p["items"]) == 3 and not p["voice_confirm"]  # many records: a tap
    res = approve(client, p)
    assert all(client.get(f"/api/v1/tasks/{i}").get_json()["data"]["status"] == "completed" for i in ids)
    undo(client, p, res)
    assert all(client.get(f"/api/v1/tasks/{i}").get_json()["data"]["status"] != "completed" for i in ids)
    # tag builders together, then delete one
    r, _ = _ask(client, monkeypatch, [("propose_bulk_update", {"what": "builder", "action": "add_tags", "records": ["DLF"], "value": ["premium"]})], connect=False)
    approve(client, r["proposals"][0])
    assert "premium" in client.get(f"/api/v1/companies/{b['id']}").get_json()["data"]["tags"]
    r, _ = _ask(client, monkeypatch, [("propose_delete", {"what": "builder", "record": "DLF"})], connect=False)
    approve(client, r["proposals"][0])
    assert client.get(f"/api/v1/companies/{b['id']}").status_code == 404
    # notifications: nothing unread says so
    _, seen = _ask(client, monkeypatch, [("propose_mark_notifications_read", {})], connect=False)
    assert "no unread" in seen[0]


def test_notes_call_logs_email_templates_and_meetings(client, monkeypatch):
    lead = _lead(client, email="priya@example.com")
    rec = {"type": "lead", "id": lead["id"]}
    client.post("/api/v1/notes", json={"body": "Wants 3 BHK near metro", "lead_id": lead["id"]})
    client.post("/api/v1/calls", json={"outcome": "no_answer", "lead_id": lead["id"]})
    r, _ = _ask(client, monkeypatch, [("propose_edit_note", {"note": "metro", "text": "Wants 3 BHK near the metro, budget 1.2 cr", "pinned": True}),
                                      ("propose_update_call", {"record": rec, "outcome": "interested", "notes": "Call back Sunday"})], voice=True)
    note, call = r["proposals"]
    assert note["auto"] and call["auto"]  # small edits that can be undone: saved straight away in voice
    approve(client, note)
    res = approve(client, call)
    n = client.get("/api/v1/notes", query_string={"lead_id": lead["id"]}).get_json()["data"][0]
    assert n["body"].endswith("1.2 cr") and n["pinned"]
    c = client.get(f"/api/v1/calls/{res[0]['id']}").get_json()["data"]
    assert c["outcome"] == "interested" and c["notes"] == "Call back Sunday"
    undo(client, call, res)
    assert client.get(f"/api/v1/calls/{res[0]['id']}").get_json()["data"]["outcome"] == "no_answer"
    r, _ = _ask(client, monkeypatch, [("propose_delete", {"what": "call", "record": lead["id"]})], connect=False)
    approve(client, r["proposals"][0])
    assert client.get(f"/api/v1/calls/{res[0]['id']}").status_code == 404
    # email templates: add, then an email from it (filled on the card), then change and delete it
    r, _ = _ask(client, monkeypatch, [("propose_manage_email_template", {"action": "add", "name": "Brochure", "subject": "Your brochure", "body": "Hi {first_name}, here it is."})],
                connect=False)
    approve(client, r["proposals"][0])
    r, _ = _ask(client, monkeypatch, [("propose_send_email", {"record": rec, "template": "Brochure", "send_at": _later(3)})], connect=False)
    rows = {c["key"]: c["to"] for c in r["proposals"][0]["changes"]}
    assert rows["subject"] == "Your brochure" and rows["body"].startswith("Hi {first_name}")
    r, _ = _ask(client, monkeypatch, [("propose_manage_email_template", {"action": "edit", "template": "Brochure", "subject": "Brochure attached"}),
                                      ("propose_manage_email_template", {"action": "delete", "template": "Brochure"})], connect=False)
    edit, delete = r["proposals"]
    approve(client, edit)
    assert client.get("/api/v1/emails/templates").get_json()["data"][0]["subject"] == "Brochure attached"
    assert delete["warning"]
    approve(client, delete)
    assert client.get("/api/v1/emails/templates").get_json()["data"] == []
    _, seen = _ask(client, monkeypatch, [("propose_cancel_email", {"record": rec})], connect=False)
    assert "no scheduled email" in seen[0]
    # a meeting that isn't a site visit, moved, then cancelled
    r, _ = _ask(client, monkeypatch, [("propose_schedule_meeting", {"title": "Review with DLF", "starts_at": _later(2), "duration_minutes": 30, "meeting_url": "https://meet.example/x"})],
                voice=True, connect=False)
    p = r["proposals"][0]
    assert p["auto"]
    m = approve(client, p)[0]
    assert m["kind"] == "meeting" and m["meeting_url"] == "https://meet.example/x"
    r, _ = _ask(client, monkeypatch, [("propose_update_meeting", {"meeting": "Review with DLF", "action": "reschedule", "starts_at": _later(3, 15)})], connect=False)
    approve(client, r["proposals"][0])
    assert client.get(f"/api/v1/meetings/{m['id']}").get_json()["data"]["starts_at"].startswith((dt.date.today() + dt.timedelta(days=3)).isoformat())
    r, _ = _ask(client, monkeypatch, [("propose_update_meeting", {"meeting": "Review", "action": "cancel"})], connect=False)
    approve(client, r["proposals"][0])
    assert client.get(f"/api/v1/meetings/{m['id']}").get_json()["data"]["status"] == "canceled"


def test_towers_cover_photo_stage_order_and_automation_steps(client, monkeypatch):
    from tests.test_realestate import _file

    pid = client.post("/api/v1/projects", json={"name": "Skyline"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/towers", json={"name": "A", "floors": 1, "units_per_floor": 2})
    first = _file(client, "front.jpg", "image/jpeg", project_id=pid, doc_kind="photo").get_json()["data"]
    _file(client, "pool.jpg", "image/jpeg", project_id=pid, doc_kind="photo")
    r, _ = _ask(client, monkeypatch, [("propose_update_tower", {"project": "Skyline", "tower": "A", "name": "Tower Alpha", "status": "upcoming"}),
                                      ("propose_set_project_cover", {"project": "Skyline", "photo": "pool"})])
    tower, cover = r["proposals"]
    res = approve(client, tower)
    t = client.get(f"/api/v1/projects/{pid}").get_json()["data"]["towers"][0]
    assert t["name"] == "Tower Alpha" and t["status"] == "upcoming"
    undo(client, tower, res)
    approve(client, cover)
    media = client.get(f"/api/v1/projects/{pid}/media").get_json()["data"]
    photos = [f["filename"] for f in (media.get("photos") if isinstance(media, dict) else media) if f.get("doc_kind", "photo") == "photo"]
    assert photos[0] == "pool.jpg" and cover["undo"][0]["body"]["file_id"] == first["id"]
    r, _ = _ask(client, monkeypatch, [("propose_update_tower", {"project": "Skyline", "tower": "A", "delete": True})], connect=False)
    assert "4 flats" in r["proposals"][0]["warning"]  # ground + 1 floor, 2 a floor
    # pipeline stages in a new order, and back
    r, _ = _ask(client, monkeypatch, [("propose_manage_pipeline", {"action": "reorder_stages", "stage": "Negotiation", "position": 1})], connect=False)
    p = r["proposals"][0]
    res = approve(client, p)
    assert client.get("/api/v1/pipelines").get_json()["data"][0]["stages"][0]["name"] == "Negotiation"
    undo(client, p, res)
    assert client.get("/api/v1/pipelines").get_json()["data"][0]["stages"][0]["name"] == "Enquiry"
    # an automation's steps replaced, and a dry run
    r, _ = _ask(client, monkeypatch, [("propose_create_automation", {"name": "Tag new", "trigger": "new lead", "steps": [{"action": "add_tag", "tag": "fresh"}]})], connect=False)
    aid = approve(client, r["proposals"][0])[0]["id"]
    r, _ = _ask(client, monkeypatch, [("propose_update_automation", {"automation": "Tag new", "action": "steps", "steps": [
        {"action": "add_tag", "tag": "hot"}, {"action": "create_task", "title": "Call them", "due_in_days": 0}]}),
        ("propose_update_automation", {"automation": "Tag new", "action": "test"})], connect=False)
    steps, test = r["proposals"]
    res = approve(client, steps)
    nodes = client.get(f"/api/v1/automations/{aid}").get_json()["data"]["graph"]["nodes"]
    assert [n["data"].get("config", {}).get("tag") for n in nodes[1:2]] == ["hot"] and len(nodes) == 3
    undo(client, steps, res)
    assert len(client.get(f"/api/v1/automations/{aid}").get_json()["data"]["graph"]["nodes"]) == 2
    assert approve(client, test)[0]["status"]


def test_whatsapp_templates_and_automation_chats(app, cmeta, monkeypatch):
    from tests.test_realestate import _file
    from tests.test_wa_campaigns import _all_day, _allow, _lead as _wlead
    from tests.test_wa_flows import FLOW_TPL
    from tests.test_whatsapp import _connect as _wa_connect

    owner, _ = signup(app)
    _wa_connect(owner)
    _all_day(owner)
    pid = owner.post("/api/v1/projects", json={"name": "Skyline"}).get_json()["data"]["id"]
    _file(owner, "tower.jpg", "image/jpeg", project_id=pid, doc_kind="photo")
    _connect(owner, monkeypatch)
    # a template with the project's photo at the top, sent to Meta for approval
    r, _ = _ask(owner, monkeypatch, [("propose_save_whatsapp_template", {"name": "Skyline launch", "body": "Hi {{1}}, Skyline's new tower is open. Want to visit?",
                                                                         "examples": ["Priya"], "header_project": "Skyline", "buttons": [{"type": "reply", "text": "Yes"}]})],
                connect=False)
    p = r["proposals"][0]
    rows = {c["key"]: c["to"] for c in p["changes"]}
    assert p["kind"] == "save_whatsapp_template" and rows["name"] == "skyline_launch" and "tower.jpg" in rows["header"] and not p["undo"]
    monkeypatch.setattr(httpx, "post", cmeta.post)
    approve(owner, p)
    assert cmeta.created[-1]["name"] == "skyline_launch" and any(c["type"] == "HEADER" for c in cmeta.created[-1]["components"])
    # Meta's rules are checked before the card: a blank at the end is refused with the reason
    _, seen = _ask(owner, monkeypatch, [("propose_save_whatsapp_template", {"name": "bad", "body": "Hello {{1}}", "examples": ["A"]})], connect=False)
    assert "very start or end" in seen[0]
    r, _ = _ask(owner, monkeypatch, [("propose_whatsapp_template_action", {"template": "skyline_launch", "action": "copy"})], connect=False)
    monkeypatch.setattr(httpx, "post", cmeta.post)
    approve(owner, r["proposals"][0])
    _, seen = _ask(owner, monkeypatch, [("crm_lookup", {"what": "whatsapp_templates_all"}), NAV], connect=False)
    assert "skyline_launch_copy" in seen[0]
    # a WhatsApp Automation chat, attached to a campaign whose reply buttons match its first answers
    cmeta.templates.append(FLOW_TPL)
    steps = [{"name": "Opening", "text": "Hi {{first_name}}, still looking?", "answers": [{"label": "Yes, I am", "next": "Interested"}, {"label": "Not now", "next": "Later"}]},
             {"name": "Interested", "text": "Great, {{rep_name}} will message you.", "actions": [{"type": "handover"}, {"type": "tag", "tag": "wa-hot"}]},
             {"name": "Later", "text": "No problem. Message us any time."}]
    r, _ = _ask(owner, monkeypatch, [("propose_save_whatsapp_automation", {"name": "Home check", "steps": steps})], connect=False)
    p = r["proposals"][0]
    res = approve(owner, p)
    flow = owner.get(f"/api/v1/wa-flows/{res[0]['id']}").get_json()["data"]
    assert [s["name"] for s in flow["steps"]] == ["Opening", "Interested", "Later"] and flow["steps"][0]["options"][0]["next"] == "s2" and not flow["unreachable"]
    _, seen = _ask(owner, monkeypatch, [("propose_save_whatsapp_automation", {"steps": [{"name": "A", "text": "Hi", "answers": [{"label": "Go", "next": "Nowhere"}]}]})], connect=False)
    assert "isn't one of the steps" in seen[0]
    a = _wlead(owner, "Asha", "+91 98000 00001")
    _allow(owner, a["id"])
    r, _ = _ask(owner, monkeypatch, [("propose_create_campaign", {"name": "Check-in", "template": "home_check", "params": ["{{first_name}}"], "automation": "Home check"}),
                                     ("propose_create_campaign", {"name": "Wrong", "template": "diwali_offer", "params": ["a", "b"], "automation": "Home check"})], connect=False)
    good = r["proposals"][0]
    assert good["ops"][1]["body"]["flow_id"] == flow["id"]
    monkeypatch.setattr(httpx, "post", cmeta.post)
    cid = approve(owner, good)[0]["id"]
    assert owner.get(f"/api/v1/wa-campaigns/campaigns/{cid}").get_json()["data"]["flow_id"] == flow["id"]
    # a test send goes to the owner's own number only
    owner.patch("/api/v1/me/preferences", json={"phone": "+91 98111 11111"})
    r, _ = _ask(owner, monkeypatch, [("propose_campaign_action", {"campaign": "Check-in", "action": "test"})], voice=True, connect=False)
    p = r["proposals"][0]
    assert p["kind"] == "campaign_test" and p["voice_confirm"]
    monkeypatch.setattr(httpx, "post", cmeta.post)
    approve(owner, p)
    assert cmeta.messages[-1]["to"] == "919811111111"
    r, _ = _ask(owner, monkeypatch, [("propose_whatsapp_automation_action", {"automation": "Home check", "action": "rename", "name": "Home check v2"})], connect=False)
    approve(owner, r["proposals"][0])
    assert owner.get(f"/api/v1/wa-flows/{flow['id']}").get_json()["data"]["name"] == "Home check v2"


def test_training_ai_and_calling_settings_and_integrations(app, monkeypatch):
    owner, _ = signup(app)
    _connect(owner, monkeypatch)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    r, seen = _ask(owner, monkeypatch, [("get_settings", {"area": "training"}), ("propose_update_settings", {"area": "training", "changes": {"mode": "remind", "practice": False}}),
                                        ("propose_update_settings", {"area": "ai", "changes": {"user_limit": 300, "features.writer": False, "instructions": "Answer in Hinglish"}}),
                                        ("propose_training_reminder", {"person": "rep@acme.io"})], connect=False)
    assert "Training on" in seen[0]
    training, ai, remind = r["proposals"]
    res = approve(owner, training)
    s = owner.get("/api/v1/training/settings").get_json()["data"]["settings"]
    assert s["mode"] == "remind" and s["practice"] is False
    undo(owner, training, res)
    assert owner.get("/api/v1/training/settings").get_json()["data"]["settings"]["mode"] == "gate"
    approve(owner, ai)
    a = owner.get("/api/v1/ai/settings").get_json()["data"]
    assert a["user_limit"] == 300 and a["features"]["writer"] is False and a["features"]["chat"] is True and a["instructions"] == "Answer in Hinglish"
    approve(owner, remind)
    assert any("training" in (n.get("title") or "").lower() for n in rep.get("/api/v1/notifications").get_json()["data"])
    _, seen = _ask(owner, monkeypatch, [("propose_update_settings", {"area": "calling", "changes": {"record": True}}), ("propose_integration_action", {"integration": "99acres", "action": "sync"})],
                   connect=False)
    assert "isn't connected" in seen[0] and "isn't connected" in seen[1]
    _, seen = _ask(rep, monkeypatch, [("propose_update_settings", {"area": "training", "changes": {"enabled": False}}), ("propose_training_reminder", {"person": "me"})], connect=False)
    assert "Only the owner" in seen[0] and "Only the owner" in seen[1]


def test_voice_rules_for_the_audit_kinds():
    op = {"method": "POST", "path": "/api/v1/x", "body": {}}
    for kind in ("create_builder", "update_builder", "update_note", "update_call", "schedule_meeting"):
        assert actions.voice_auto({"kind": kind, "ops": [op], "undo": [op]}), kind
    assert actions.voice_auto({"kind": "notifications_read", "ops": [op], "undo": None})  # only the person's own bell
    for kind in ("download", "training_reminder", "campaign_test"):  # harmless, no undo: a yes is enough, never saved unasked
        assert actions.voice_confirmable({"kind": kind, "ops": [op], "undo": None}) and not actions.voice_auto({"kind": kind, "ops": [op], "undo": None}), kind
    for kind in ("save_whatsapp_template", "delete_whatsapp_automation", "disconnect_integration", "cancel_email", "delete_tower"):
        assert not actions.voice_confirmable({"kind": kind, "ops": [op], "undo": None}), kind
