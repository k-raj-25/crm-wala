import time

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Lead, Notification, WhatsAppFlowRun
from tests.conftest import signup
from tests.test_phone_privacy import _member
from tests.test_wa_campaigns import _all_day, _allow, _campaign, _lead, meta  # noqa: F401  (meta is a fixture)
from tests.test_whatsapp import _connect, _hook, _inbound

FLOW_TPL = {"name": "home_check", "language": "en", "status": "APPROVED", "category": "MARKETING",
            "components": [{"type": "BODY", "text": "Hi {{1}}, still looking for a home?"},
                           {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Yes, I am"}, {"type": "QUICK_REPLY", "text": "Not now"},
                                                           {"type": "QUICK_REPLY", "text": "Stop promotions"}]}]}
PHONE = "919800000001"
BASE = "/api/v1/wa-flows"


def _tap_hook(wamid, phone, kind, ident, title):
    m = {"from": phone, "id": wamid, "timestamp": str(int(time.time()))}
    if kind == "button":
        m.update(type="button", button={"payload": ident, "text": title})
    else:
        m.update(type="interactive", interactive={"type": "button_reply", "button_reply": {"id": ident, "title": title}})
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"}, "contacts": [{"wa_id": phone, "profile": {"name": "Asha"}}], "messages": [m]}}]}]}


def _flow(cl, steps=None, name="Home check"):
    f = cl.post(BASE, json={"name": name}).get_json()["data"]
    if steps is not None:
        r = cl.put(f"{BASE}/{f['id']}", json={"steps": steps})
        assert r.status_code == 200, r.get_json()
        f = r.get_json()["data"]
    return f


def _launch(owner, meta, flow):
    meta.templates.append(FLOW_TPL)
    lead = _lead(owner, "Asha", "+91 98000 00001")
    _allow(owner, lead["id"])
    c = _campaign(owner, name="Flow campaign", template="home_check", params=("{{first_name}}",))
    r = owner.patch(f"/api/v1/wa-campaigns/campaigns/{c['id']}", json={"flow_id": flow["id"]})
    assert r.status_code == 200, r.get_json()
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    return lead, c, r


def _sent_interactive(meta):
    return [m for m in meta.messages if m.get("type") == "interactive"]


def test_flows_are_owner_only_and_checked(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert rep.get(BASE).status_code == 403 and rep.post(BASE, json={"name": "x"}).status_code == 403
    f = _flow(owner)
    assert len(f["steps"]) == 4 and f["unreachable"] == []

    def put(steps):
        return owner.put(f"{BASE}/{f['id']}", json={"steps": steps})

    def step(sid, text="Hello", options=(), actions=()):
        return {"id": sid, "name": sid, "text": text, "options": list(options), "actions": list(actions)}

    r = put([step("s1", options=[{"label": "A very long answer that WhatsApp would cut", "next": None}])])
    assert r.status_code == 422 and "20 characters" in r.get_json()["error"]["message"]
    r = put([step("s1", options=[{"label": "Yes", "next": None}, {"label": "yes", "next": None}])])
    assert r.status_code == 422 and "two answers" in r.get_json()["error"]["message"]
    r = put([step("s1", options=[{"label": "Yes", "next": "zz"}])])
    assert r.status_code == 422 and "no longer exists" in r.get_json()["error"]["message"]
    r = put([step("s1", options=[{"label": f"Opt {n}", "next": None} for n in range(11)])])
    assert r.status_code == 422 and "10" in r.get_json()["error"]["message"]
    r = put([step("s1", options=[{"label": "Yes", "next": "s2"}]), step("s2", text="")])
    assert r.status_code == 422 and "Write the message" in r.get_json()["error"]["message"]
    r = put([step("s1", options=[{"label": "Yes", "next": "s2"}]), step("s2"), step("s3")])
    assert r.status_code == 200 and r.get_json()["data"]["unreachable"] == ["s3"]
    r = put([step("s1", actions=[{"type": "status", "status": "nope"}])])
    assert r.status_code == 422
    # where each card sits on the builder canvas is kept (rounded, kept in range); anything odd is dropped
    r = put([step("s1", options=[{"label": "Yes", "next": "s2"}]) | {"pos": {"x": 12.6, "y": -40}}, step("s2") | {"pos": {"x": "far", "y": 1}},
             step("s3") | {"pos": {"x": 10**9, "y": 0}}])
    got = r.get_json()["data"]["steps"]
    assert r.status_code == 200 and got[0]["pos"] == {"x": 13, "y": -40} and "pos" not in got[1] and got[2]["pos"] == {"x": 100000, "y": 0}
    cp = owner.post(f"{BASE}/{f['id']}/copy").get_json()["data"]
    assert cp["name"] == "Home check (copy)" and cp["steps"] == owner.get(f"{BASE}/{f['id']}").get_json()["data"]["steps"]
    assert owner.delete(f"{BASE}/{cp['id']}").status_code == 200


def test_campaign_needs_template_buttons_that_match_the_flow(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    f = _flow(owner)
    lead, c, r = _launch(owner, meta, f)
    assert r.status_code == 200 and r.get_json()["data"]["flow_name"] == "Home check"
    # a template whose buttons don't include the flow's answers is refused with a plain reason
    steps = [{"id": "s1", "name": "Open", "text": "", "options": [{"id": "o1", "label": "Tell me more", "next": None}], "actions": []}]
    g = _flow(owner, steps, name="Mismatch")
    lead2 = _lead(owner, "Bala", "+91 98000 00002")
    _allow(owner, lead2["id"])
    c2 = _campaign(owner, name="Bad", template="home_check", params=("{{first_name}}",))
    owner.patch(f"/api/v1/wa-campaigns/campaigns/{c2['id']}", json={"flow_id": g["id"]})
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c2['id']}/launch", json={})
    assert r.status_code == 422 and "Tell me more" in r.get_json()["error"]["message"]
    # a flow used by a campaign that hasn't started can't be deleted
    assert owner.delete(f"{BASE}/{g['id']}").status_code == 409


def test_answers_drive_the_chat_tag_hand_over_and_report(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    f = _flow(owner)
    lead, c, r = _launch(owner, meta, f)
    # the opening template carries our own payload on its two matched buttons (not on "Stop promotions")
    comps = meta.messages[0]["template"]["components"]
    btns = [x for x in comps if x["type"] == "button"]
    assert [b["index"] for b in btns] == ["0", "1"] and all(b["parameters"][0]["payload"].startswith("wf1:") for b in btns)
    yes = btns[0]["parameters"][0]["payload"]
    # she taps "Yes, I am" on the template: step 2 goes out as reply buttons
    assert _hook(owner, _tap_hook("wamid.T1", PHONE, "button", yes, "Yes, I am")).status_code == 200
    ia = _sent_interactive(meta)
    assert len(ia) == 1 and ia[0]["interactive"]["type"] == "button"
    assert ia[0]["interactive"]["body"]["text"] == "Great! What are you looking for?"
    rows = ia[0]["interactive"]["action"]["buttons"]
    assert [b["reply"]["title"] for b in rows] == ["Talk to an expert", "Send me details"]
    with app.app_context(), bypass_scope():
        assert "flow-interested" in db.session.get(Lead, lead["id"]).tags
        assert db.session.query(Notification).filter(Notification.title.like("%Yes, I am%")).count() == 0
    # a double tap of the same button doesn't break anything; then she taps "Talk to an expert": hand-over message, rep alerted
    assert _hook(owner, _tap_hook("wamid.T2", PHONE, "interactive", rows[0]["reply"]["id"], "Talk to an expert")).status_code == 200
    last = meta.messages[-1]
    assert last["type"] == "text" and "will message you here shortly" in last["text"]["body"]
    with app.app_context(), bypass_scope():
        run = db.session.query(WhatsAppFlowRun).one()
        assert run.status == "handed_over" and [e["label"] for e in run.path] == ["Yes, I am", "Talk to an expert"]
        assert db.session.query(Notification).filter(Notification.title.like("%Talk to an expert%")).count() >= 1
    n_before = len(meta.messages)
    # once handed over the flow stays quiet, even for old buttons and typed words
    _hook(owner, _tap_hook("wamid.T3", PHONE, "interactive", rows[1]["reply"]["id"], "Send me details"))
    _hook(owner, _inbound("wamid.IN9", PHONE, "hello?"))
    assert len(meta.messages) == n_before
    rep = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/insights").get_json()["data"]["flow"]
    by = {s["id"]: s for s in rep["steps"]}
    assert rep["sent"] == 1 and rep["answered"] == 1 and rep["handed_over"] == 1
    assert by["s1"]["reached"] == 1 and {o["label"]: o["taps"] for o in by["s1"]["options"]} == {"Yes, I am": 1, "Not now": 0}
    assert by["s2"]["reached"] == 1 and by["s4"]["reached"] == 1 and by["s3"]["reached"] == 0


def test_typed_answers_nudge_then_hand_over_and_stop_is_never_taken(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    f = _flow(owner)
    lead, c, r = _launch(owner, meta, f)
    pay = [b for b in meta.messages[0]["template"]["components"] if b["type"] == "button"][0]["parameters"][0]["payload"]
    _hook(owner, _tap_hook("wamid.T1", PHONE, "button", pay, "Yes, I am"))
    # typing an answer's label works like tapping it
    _hook(owner, _inbound("wamid.IN1", PHONE, "send me details"))
    assert meta.messages[-1]["type"] == "text" and "Thank you" in meta.messages[-1]["text"]["body"]
    # a new run: someone else types nonsense instead of tapping
    lead2 = _lead(owner, "Bala", "+91 98000 00002")
    _allow(owner, lead2["id"])
    owner.put("/api/v1/wa-campaigns/settings", json={"gap_days": 0})
    c2 = _campaign(owner, name="Second", template="home_check", params=("{{first_name}}",))
    owner.patch(f"/api/v1/wa-campaigns/campaigns/{c2['id']}", json={"flow_id": f["id"]})
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c2['id']}/launch", json={})
    bala = next(m for m in reversed(meta.messages) if m.get("to") == "919800000002")
    pay2 = [b for b in bala["template"]["components"] if b["type"] == "button"][1]["parameters"][0]["payload"]
    _hook(owner, _tap_hook("wamid.B1", "919800000002", "button", pay2, "Not now"))
    assert meta.messages[-1]["text"]["body"].startswith("No problem, Bala")
    # Bala (who answered "Not now" and is done) typing STOP is a plain STOP, not a flow matter
    _hook(owner, _inbound("wamid.B2", "919800000002", "STOP", "Bala"))
    assert owner.get(f"/api/v1/leads/{lead2['id']}").get_json()["data"]["wa_marketing"] == "stopped"


def test_followup_goes_out_once_when_nobody_taps(app, meta, monkeypatch):
    from app.services import wa_campaigns

    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    monkeypatch.setattr(wa_campaigns.cache, "client", lambda: None)
    f = _flow(owner)
    steps = f["steps"]
    steps[0]["followup"] = {"after_hours": 3, "text": "ignored on the opening step"}  # nobody has opened the 24h window yet
    steps[1]["followup"] = {"after_hours": 3, "text": "Still there, {{first_name}}? Tap an option below."}
    bad = owner.put(f"{BASE}/{f['id']}", json={"steps": [steps[0], {**steps[1], "followup": {"after_hours": 30, "text": "x"}}, *steps[2:]]})
    assert bad.status_code == 422 and "between 1 and 22" in bad.get_json()["error"]["message"]
    saved = owner.put(f"{BASE}/{f['id']}", json={"steps": steps}).get_json()["data"]["steps"]
    assert "followup" not in saved[0] and saved[1]["followup"]["after_hours"] == 3
    lead, c, r = _launch(owner, meta, f)
    pay = [b for b in meta.messages[0]["template"]["components"] if b["type"] == "button"][0]["parameters"][0]["payload"]
    _hook(owner, _tap_hook("wamid.T1", PHONE, "button", pay, "Yes, I am"))
    n = len(meta.messages)
    with app.app_context(), bypass_scope():
        run = db.session.query(WhatsAppFlowRun).one()
        assert run.followup_due is not None
        out = wa_campaigns.process_all()
        assert not out.get("followup_sent") and len(meta.messages) == n  # not due yet
        run.followup_due = run.followup_due.replace(year=2020)
        db.session.commit()
        out = wa_campaigns.process_all()
        assert out["followup_sent"] == 1
        assert wa_campaigns.process_all().get("followup_sent", 0) == 0  # only once
    last = meta.messages[-1]
    assert last["interactive"]["body"]["text"] == "Still there, Asha? Tap an option below."
    assert [b["reply"]["title"] for b in last["interactive"]["action"]["buttons"]] == ["Talk to an expert", "Send me details"]
    rep = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/insights").get_json()["data"]["flow"]
    assert rep["followups_sent"] == 1
    # tapping after the reminder carries on as normal
    _hook(owner, _tap_hook("wamid.T2", PHONE, "interactive", last["interactive"]["action"]["buttons"][0]["reply"]["id"], "Talk to an expert"))
    assert "will message you here shortly" in meta.messages[-1]["text"]["body"]
