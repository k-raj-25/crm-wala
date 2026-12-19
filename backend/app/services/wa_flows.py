"""WhatsApp flows: a chat with tap-to-answer options that the owner designs once and runs inside a campaign.

How it works
- A flow is a list of steps. Each step is a message with up to 10 answers; each answer says which step comes next (or ends
  the chat). The first step is the opening message. In a campaign that message is the approved template, whose quick-reply
  buttons carry the opening answers (matched by their text), so a flow can reach people outside the 24-hour window.
- Every later message is an interactive message sent inside the 24-hour window the person just opened by tapping: up to 3
  answers show as reply buttons, 4 to 10 as a list. WhatsApp sends the tap back to the webhook with the id we gave it
  (`wf1:<campaign recipient>:<step>:<answer>`), so a tap is matched without guessing from the text.
- The campaign keeps a copy of the flow taken at launch, so editing the flow later never changes a running campaign.
- A person's progress is a `WhatsAppFlowRun`, created at their first tap. Taps on older buttons still work (they simply
  jump to that answer's next step). Typed words that match an answer's label count as a tap; any other typed word gets
  the options once more, and a second one hands the chat to the rep. STOP words are never taken by a flow.
- A step after the first can carry a follow-up: if the person hasn't tapped within N hours (1 to 22, inside the 24-hour window)
  they get one reminder message with the same answers. A job (part of the campaign job) sends it. The opening message can't:
  nobody has opened the 24-hour window yet, so WhatsApp would only allow a template.
- Steps can also do things when someone reaches them: tell the rep, hand the chat over to the rep (the flow stops talking),
  add a tag, or set the lead's status.
- In the CRM this is called "WhatsApp Automation". The builder is a canvas; each step may carry `pos` ({x, y}), where its card
  sits on that canvas. Sending ignores it.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import uuid
from collections import Counter

from app.core.errors import ApiError
from app.extensions import db
from app.models import Contact, Lead, Tag, User, WhatsAppCampaign, WhatsAppCampaignRecipient, WhatsAppFlow, WhatsAppFlowRun, Workspace
from app.models.base import utcnow

log = logging.getLogger("app.wa_flows")

MAX_STEPS = 25
MAX_OPTIONS = 10
BUTTON_MAX = 3          # up to this many answers show as reply buttons; more become a list
LABEL_MAX = 20          # WhatsApp's limit for a button's text
TEXT_MAX = 1024
WINDOW = dt.timedelta(hours=24)
FOLLOWUP_MAX_HOURS = 22
ACTION_TYPES = ("notify", "handover", "tag", "status")
NUDGE = "Please tap one of the options below 👇"
HANDOVER_TEXT = "Thanks! One of our team will message you here shortly."
POS_MAX = 100_000      # where a step sits on the builder canvas; only the screen uses it
_ID = re.compile(r"^[a-z0-9]{1,12}$")


def starter_steps() -> list[dict]:
    return [
        {"id": "s1", "name": "Opening message", "text": "Hi {{first_name}}, are you still looking for a home?",
         "options": [{"id": "o1", "label": "Yes, I am", "next": "s2"}, {"id": "o2", "label": "Not now", "next": "s3"}], "actions": []},
        {"id": "s2", "name": "Interested", "text": "Great! What are you looking for?",
         "options": [{"id": "o1", "label": "Talk to an expert", "next": "s4"}, {"id": "o2", "label": "Send me details", "next": "s4"}], "actions": [{"type": "tag", "tag": "flow-interested"}]},
        {"id": "s3", "name": "Not now", "text": "No problem, {{first_name}}. Message us any time you're ready.", "options": [], "actions": []},
        {"id": "s4", "name": "Hand over", "text": "Thank you! {{rep_name}} will message you here shortly.", "options": [], "actions": [{"type": "handover"}]},
    ]


# ---- checking what the owner built -------------------------------------------------------------------------------

def clean_steps(raw, lead_statuses: list[str] | None = None) -> list[dict]:
    """Validate and tidy the steps; raises a plain-English 422 for the first problem."""
    def bad(msg: str, field: str = "steps"):
        raise ApiError(422, "validation_error", msg, {field: msg})

    if not isinstance(raw, list) or not raw:
        bad("Add at least one step.")
    if len(raw) > MAX_STEPS:
        bad(f"A flow can have up to {MAX_STEPS} steps.")
    used: set[str] = set()
    for n, s in enumerate(raw):
        sid = str((s or {}).get("id") or "").strip().lower()
        if not _ID.match(sid) or sid in used:
            sid = next(f"s{k}" for k in range(1, 200) if f"s{k}" not in used and f"s{k}" not in {str((x or {}).get("id") or "").lower() for x in raw[n + 1:]})
        used.add(sid)
        s["id"] = sid
    steps: list[dict] = []
    for n, s in enumerate(raw):
        name = str(s.get("name") or "").strip()[:60] or ("Opening message" if n == 0 else f"Step {n + 1}")
        text = str(s.get("text") or "").strip()
        label = f"“{name}”"
        if len(text) > TEXT_MAX:
            bad(f"{label} is too long: WhatsApp allows {TEXT_MAX} characters.")
        if not text and n > 0:
            bad(f"Write the message for {label}.")
        opts_raw = s.get("options") or []
        if len(opts_raw) > MAX_OPTIONS:
            bad(f"{label} has more than {MAX_OPTIONS} answers. WhatsApp allows {MAX_OPTIONS}.")
        oused: set[str] = set()
        opts, seen = [], set()
        for k, o in enumerate(opts_raw):
            lab = " ".join(str((o or {}).get("label") or "").split())
            if not lab:
                bad(f"Every answer in {label} needs a label.")
            if len(lab) > LABEL_MAX:
                bad(f"The answer “{lab[:24]}…” is longer than {LABEL_MAX} characters. WhatsApp cuts button text at {LABEL_MAX}.")
            if lab.lower() in seen:
                bad(f"{label} has two answers called “{lab}”. Give each a different label.")
            seen.add(lab.lower())
            oid = str((o or {}).get("id") or "").strip().lower()
            if not _ID.match(oid) or oid in oused:
                oid = next(f"o{j}" for j in range(1, 100) if f"o{j}" not in oused)
            oused.add(oid)
            nxt = (o or {}).get("next") or None
            if nxt is not None and nxt not in used:
                bad(f"An answer in {label} leads to a step that no longer exists. Pick where “{lab}” goes.")
            opts.append({"id": oid, "label": lab, "next": nxt})
        actions = []
        for a in s.get("actions") or []:
            t = (a or {}).get("type")
            if t not in ACTION_TYPES:
                bad(f"Unknown action in {label}.")
            if t == "tag":
                tag = " ".join(str(a.get("tag") or "").split())[:40]
                if not tag:
                    bad(f"Type the tag to add in {label}.")
                actions.append({"type": "tag", "tag": tag})
            elif t == "status":
                st = str(a.get("status") or "")
                if lead_statuses is not None and st not in lead_statuses:
                    bad(f"Pick a lead status to set in {label}.")
                actions.append({"type": "status", "status": st})
            elif t not in [x["type"] for x in actions]:
                actions.append({"type": t})
        step = {"id": s["id"], "name": name, "text": text, "options": opts, "actions": actions}
        pos = s.get("pos")
        if isinstance(pos, dict):
            try:
                step["pos"] = {k: max(-POS_MAX, min(POS_MAX, round(float(pos.get(k) or 0)))) for k in ("x", "y")}
            except (TypeError, ValueError, OverflowError):
                pass
        fu = s.get("followup")
        if n > 0 and opts and isinstance(fu, dict) and (fu.get("text") or "").strip():
            try:
                hrs = int(fu.get("after_hours") or 0)
            except (TypeError, ValueError):
                hrs = 0
            if not 1 <= hrs <= FOLLOWUP_MAX_HOURS:
                bad(f"The follow-up in {label} must wait between 1 and {FOLLOWUP_MAX_HOURS} hours. WhatsApp only lets you write for 24 hours after their last tap.")
            if len(fu["text"].strip()) > TEXT_MAX:
                bad(f"The follow-up in {label} is too long: WhatsApp allows {TEXT_MAX} characters.")
            step["followup"] = {"after_hours": hrs, "text": fu["text"].strip()}
        steps.append(step)
    return steps


def unreachable(steps: list[dict]) -> list[str]:
    """Names of steps no answer leads to (the opening message is always reachable)."""
    if not steps:
        return []
    seen, todo = {steps[0]["id"]}, [steps[0]]
    by = {s["id"]: s for s in steps}
    while todo:
        for o in todo.pop()["options"]:
            if o["next"] and o["next"] not in seen:
                seen.add(o["next"])
                todo.append(by[o["next"]])
    return [s["name"] for s in steps if s["id"] not in seen]


def serialize(f: WhatsAppFlow, *, used_by: int = 0) -> dict:
    steps = f.steps or []
    return {"id": str(f.id), "name": f.name, "steps": steps, "step_count": len(steps), "used_by": used_by, "unreachable": unreachable(steps),
            "created_at": f.created_at.isoformat() if f.created_at else None, "updated_at": f.updated_at.isoformat() if f.updated_at else None}


def lead_status_keys(ws: Workspace) -> list[str]:
    return [s["key"] for s in (ws.settings or {}).get("lead_statuses") or [] if isinstance(s, dict) and s.get("key")]


# ---- campaign side -------------------------------------------------------------------------------------------------

def opening_buttons(steps: list[dict], template: dict | None) -> dict[str, int]:
    """Match the opening step's answers to the template's quick-reply buttons by text: {answer id: button position}.
    Raises a 422 that says which answers have no button."""
    btns = [b for b in (template or {}).get("buttons") or []]
    pos = {" ".join(str(b.get("text") or "").split()).lower(): n for n, b in enumerate(btns) if b.get("type") == "QUICK_REPLY"}
    out, missing = {}, []
    for o in steps[0]["options"]:
        n = pos.get(o["label"].lower())
        if n is None:
            missing.append(o["label"])
        else:
            out[o["id"]] = n
    if not steps[0]["options"]:
        raise ApiError(422, "flow_needs_answers", "The first step of this flow has no answers, so there is nothing for people to tap. Add some in the flow.", {"flow_id": "No answers"})
    if missing:
        have = ", ".join(f"“{b.get('text')}”" for b in btns if b.get("type") == "QUICK_REPLY") or "no reply buttons"
        raise ApiError(422, "flow_template_mismatch",
                       f"The template's reply buttons ({have}) don't match the flow's first answers. Add a reply button called "
                       f"{' and '.join('“' + m + '”' for m in missing)} to the template, or rename the answers in the flow.", {"flow_id": "Buttons don't match"})
    return out


def snapshot(f: WhatsAppFlow) -> dict:
    return {"id": str(f.id), "name": f.name, "steps": f.steps}


def payload(recipient_id, step_id: str, option_id: str) -> str:
    return f"wf1:{uuid.UUID(str(recipient_id)).hex}:{step_id}:{option_id}"


def opening_payloads(c: WhatsAppCampaign, r: WhatsAppCampaignRecipient) -> dict[int, str]:
    """{button position: payload} for the template's quick-reply buttons, so each tap names this person and answer."""
    steps = (c.flow or {}).get("steps") or []
    if not steps:
        return {}
    return {n: payload(r.id, steps[0]["id"], oid) for oid, n in opening_buttons(steps, c.template).items()}


# ---- what comes back ---------------------------------------------------------------------------------------------

def _tap(m: dict) -> tuple[uuid.UUID, str, str] | None:
    raw = ""
    if m.get("type") == "interactive":
        it = m.get("interactive") or {}
        raw = (it.get("button_reply") or it.get("list_reply") or {}).get("id") or ""
    elif m.get("type") == "button":
        raw = (m.get("button") or {}).get("payload") or ""
    parts = str(raw).split(":")
    if len(parts) != 4 or parts[0] != "wf1":
        return None
    try:
        return uuid.UUID(parts[1]), parts[2], parts[3]
    except ValueError:
        return None


def _step(flow: dict, sid: str) -> dict | None:
    return next((s for s in flow.get("steps") or [] if s["id"] == sid), None)


def on_inbound(i, m: dict, phone: str, etype: str, entity, text: str) -> bool:
    """Called for every message a client sends. True when the flow took it (so reps aren't alerted for every tap)."""
    from app.services import wa_campaigns

    ws_id = i.workspace_id
    tap = _tap(m)
    if tap is not None:
        rid, sid, oid = tap
        r = db.session.query(WhatsAppCampaignRecipient).filter_by(id=rid, workspace_id=ws_id, phone=phone).one_or_none()
        c = db.session.get(WhatsAppCampaign, r.campaign_id) if r else None
        if c is None or not c.flow:
            return False
        step = _step(c.flow, sid)
        opt = next((o for o in (step or {}).get("options") or [] if o["id"] == oid), None)
        if opt is None:
            return False
        run = _run(c, r, etype, entity, c.flow["steps"][0]["id"])
        if run.status == "handed_over":
            return True
        _take(i, c, run, step, opt, etype, entity)
        return True
    if m.get("type") != "text":
        return False
    word = " ".join((text or "").lower().replace("’", "'").strip(" .!\n\t").split())
    if not word or word in wa_campaigns.STOP_WORDS or word in wa_campaigns.START_WORDS:
        return False
    run = db.session.query(WhatsAppFlowRun).filter(
        WhatsAppFlowRun.workspace_id == ws_id, WhatsAppFlowRun.phone == phone, WhatsAppFlowRun.status == "waiting",
        WhatsAppFlowRun.last_at >= utcnow() - WINDOW).order_by(WhatsAppFlowRun.last_at.desc()).first()
    if run is None:
        return False
    c = db.session.get(WhatsAppCampaign, run.campaign_id)
    step = _step(c.flow or {}, run.step_id) if c else None
    if step is None or not step["options"]:
        return False
    opts = step["options"]
    opt = next((o for o in opts if o["label"].lower() == word), None)
    if opt is None and word.isdigit() and 1 <= int(word) <= len(opts):
        opt = opts[int(word) - 1]
    if opt is not None:
        _take(i, c, run, step, opt, etype, entity)
        return True
    run.strikes += 1
    run.last_at, run.followup_due = utcnow(), None
    if run.strikes == 1:
        _send(i, c, run, etype, entity, {**step, "text": f"{NUDGE}\n\n{step['text']}" if len(step["text"]) + len(NUDGE) + 2 <= TEXT_MAX else step["text"]})
        return True
    run.status = "handed_over"
    _send_text(i, entity, etype, HANDOVER_TEXT, c)
    _tell_rep(c, run, entity, etype, f"Wrote “{text[:80]}” instead of tapping an answer, so the chat was handed over")
    return True


def _run(c: WhatsAppCampaign, r: WhatsAppCampaignRecipient, etype: str, entity, first_step: str) -> WhatsAppFlowRun:
    run = db.session.query(WhatsAppFlowRun).filter_by(recipient_id=r.id).one_or_none()
    if run is None:
        run = WhatsAppFlowRun(workspace_id=c.workspace_id, campaign_id=c.id, recipient_id=r.id, lead_id=r.lead_id, contact_id=r.contact_id,
                              phone=r.phone, step_id=first_step, status="waiting", strikes=0, path=[], last_at=utcnow())
        db.session.add(run)
        db.session.flush()
    return run


def _take(i, c: WhatsAppCampaign, run: WhatsAppFlowRun, step: dict, opt: dict, etype: str, entity) -> None:
    now = utcnow()
    run.path = [*(run.path or []), {"step": step["id"], "option": opt["id"], "label": opt["label"], "to": opt["next"], "at": now.isoformat()}]
    run.last_at, run.strikes, run.followup_due = now, 0, None
    nxt = _step(c.flow, opt["next"]) if opt["next"] else None
    if nxt is None:
        run.status = "done"
        return
    run.step_id = nxt["id"]
    run.status = "waiting" if nxt["options"] else "done"
    for a in nxt.get("actions") or []:
        _act(c, run, a, etype, entity, nxt, opt)
    _send(i, c, run, etype, entity, nxt)
    fu = nxt.get("followup")
    if fu and run.status == "waiting":
        run.followup_due = now + dt.timedelta(hours=fu["after_hours"])


def _act(c: WhatsAppCampaign, run: WhatsAppFlowRun, a: dict, etype: str, entity, step: dict, opt: dict) -> None:
    t = a["type"]
    if t in ("notify", "handover"):
        if t == "handover":
            run.status = "handed_over"
        _tell_rep(c, run, entity, etype, f"Chose “{opt['label']}”: reached “{step['name']}”" + (". The chat is yours now." if t == "handover" else ""))
    elif t == "tag":
        if a["tag"] not in (entity.tags or []):
            entity.tags = [*(entity.tags or []), a["tag"]]
        if not db.session.query(Tag.id).filter_by(workspace_id=c.workspace_id, name=a["tag"]).first():
            db.session.add(Tag(workspace_id=c.workspace_id, name=a["tag"], color="#6366f1"))
    elif t == "status" and etype == "lead" and entity.status != a["status"]:
        from app.services import activities

        entity.status = a["status"]
        activities.log_activity("status_changed", f"Status set to “{a['status']}” by the WhatsApp flow “{c.flow.get('name')}”", workspace_id=c.workspace_id,
                                lead_id=entity.id, user_id=None, data={"flow": True})


def _tell_rep(c: WhatsAppCampaign, run: WhatsAppFlowRun, entity, etype: str, what: str) -> None:
    from app.services import notifications

    owners = [entity.owner_id] if getattr(entity, "owner_id", None) else notifications.workspace_admins(c.workspace_id)
    path = f"/app/{'contacts' if etype == 'contact' else 'leads'}/{entity.id}?tab=whatsapp"
    notifications.notify(c.workspace_id, owners, "whatsapp_reply", f"{entity.name}: {what}"[:200], f"WhatsApp flow “{(c.flow or {}).get('name', '')}”", path)


def _send(i, c: WhatsAppCampaign, run: WhatsAppFlowRun, etype: str, entity, step: dict) -> None:
    from app.services import whatsapp, wa_campaigns

    ws = db.session.get(Workspace, c.workspace_id)
    text = wa_campaigns.fill(step["text"], wa_campaigns.context(etype, entity, ws))[:TEXT_MAX]
    title = f"WhatsApp flow “{(c.flow or {}).get('name', '')}”: sent “{step['name']}”"
    try:
        if step["options"]:
            opts = [{"id": payload(run.recipient_id, step["id"], o["id"]), "label": o["label"]} for o in step["options"]]
            whatsapp.send(i, etype, entity, interactive={"body": text, "options": opts}, automated=True, campaign_id=c.id, activity_title=title,
                          activity_data={"campaign_id": str(c.id), "flow": True})
        elif text:
            whatsapp.send(i, etype, entity, text=text, automated=True, campaign_id=c.id, activity_title=title, activity_data={"campaign_id": str(c.id), "flow": True})
    except ApiError as e:
        log.warning("flow message not sent to %s: %s", entity.id, e.message)


def _send_text(i, entity, etype: str, text: str, c: WhatsAppCampaign) -> None:
    from app.services import whatsapp

    try:
        whatsapp.send(i, etype, entity, text=text, automated=True, campaign_id=c.id, activity_title="WhatsApp flow: handed the chat to the team",
                      activity_data={"campaign_id": str(c.id), "flow": True})
    except ApiError as e:
        log.warning("flow hand-over message not sent to %s: %s", entity.id, e.message)


# ---- follow-ups ----------------------------------------------------------------------------------------------------

def process_followups(limit: int = 200) -> dict:
    """Part of the every-minute campaign job (RLS bypassed): send the reminder to people who still haven't tapped."""
    from app.core.tenant import tenant_scope

    now = utcnow()
    wids = [w for (w,) in db.session.query(WhatsAppFlowRun.workspace_id).filter(
        WhatsAppFlowRun.status == "waiting", WhatsAppFlowRun.followup_due <= now).distinct().limit(50)]
    from app.services.features import only_with

    wids = only_with(wids, "whatsapp_integration")
    out: Counter = Counter()
    for wid in wids:
        with tenant_scope(wid):
            out.update(_followups(wid, now, limit))
    return dict(out)


def _followups(wid, now: dt.datetime, limit: int) -> Counter:
    from app.services import whatsapp

    out: Counter = Counter()
    try:
        i = whatsapp.connection(wid)
    except ApiError:
        return out
    runs = db.session.query(WhatsAppFlowRun).filter(
        WhatsAppFlowRun.workspace_id == wid, WhatsAppFlowRun.status == "waiting", WhatsAppFlowRun.followup_due <= now) \
        .order_by(WhatsAppFlowRun.followup_due).limit(limit).with_for_update(skip_locked=True).all()
    for run in runs:
        run.followup_due = None  # one reminder only, and never twice even if the send below is interrupted
        db.session.commit()
        c = db.session.get(WhatsAppCampaign, run.campaign_id)
        step = _step(c.flow or {}, run.step_id) if c else None
        fu = (step or {}).get("followup")
        etype, model, eid = ("lead", Lead, run.lead_id) if run.lead_id else ("contact", Contact, run.contact_id)
        entity = db.session.get(model, eid) if eid else None
        if not fu or not step["options"] or entity is None or entity.deleted_at is not None or getattr(entity, "wa_marketing", None) == "stopped" \
                or not whatsapp.window_open(wid, run.phone):
            out["skipped"] += 1
            continue
        _send(i, c, run, etype, entity, {**step, "text": fu["text"], "name": f"{step['name']} (follow-up)"})
        run.followup_sent_at = utcnow()
        db.session.commit()
        out["sent"] += 1
    return out


# ---- reporting ---------------------------------------------------------------------------------------------------

def report(c: WhatsAppCampaign) -> dict | None:
    """Per step: how many people reached it and how many tapped each answer."""
    if not c.flow:
        return None
    steps = c.flow.get("steps") or []
    runs = db.session.query(WhatsAppFlowRun).filter_by(campaign_id=c.id).all()
    reached: dict[str, set] = {s["id"]: set() for s in steps}
    taps: dict[tuple[str, str], set] = {}
    for r in runs:
        if steps:
            reached[steps[0]["id"]].add(r.id)
        for e in r.path or []:
            taps.setdefault((e["step"], e["option"]), set()).add(r.id)
            if e.get("to") in reached:
                reached[e["to"]].add(r.id)
    sent = db.session.query(WhatsAppCampaignRecipient).filter(WhatsAppCampaignRecipient.campaign_id == c.id, WhatsAppCampaignRecipient.sent_at.isnot(None)).count()
    status = Counter(r.status for r in runs)
    out = []
    for n, s in enumerate(steps):
        got = sent if n == 0 else len(reached[s["id"]])
        out.append({"id": s["id"], "name": s["name"], "opening": n == 0, "reached": got, "followups_sent": sum(1 for r in runs if r.step_id == s["id"] and r.followup_sent_at),
                    "options": [{"id": o["id"], "label": o["label"], "next": o["next"], "taps": len(taps.get((s["id"], o["id"]), ()))} for o in s["options"]]})
    return {"flow": {"id": c.flow.get("id"), "name": c.flow.get("name")}, "sent": sent, "answered": len(runs), "handed_over": status.get("handed_over", 0),
            "finished": status.get("done", 0), "waiting": status.get("waiting", 0), "followups_sent": sum(1 for r in runs if r.followup_sent_at), "steps": out}
