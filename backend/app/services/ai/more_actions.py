"""More "do it for me" tools: attendance and leave, deals, clients, messages, calls and deleting.

Same rules as actions.py: nothing is written here. Each tool returns a proposal (the exact API calls the browser runs as
the signed-in person after Approve), so every permission check, validation rule, audit entry and notification applies as
if they had clicked through the screens themselves. Anything sent outside the CRM (WhatsApp, email, a call) or deleted
can't be undone, so it always waits for a tap on the card.
"""
from __future__ import annotations

import datetime as dt

from flask import g
from sqlalchemy import func

from app.extensions import db
from app.models import Contact, Deal, LeaveRequest, User
from app.services.ai.actions import (ActionError, _add, _can, _jsonable, _member_options, _need, _num, _uuid, _url, change, find_lead, find_member,
                                     find_project, find_unit, lead_ref, money, parse_when, proposal, record_ref, unit_label, when_label)


def _tz():
    from app.services.ai.actions import _tz as tz

    return tz()


def _day(v, what: str = "date") -> dt.date:
    """A date the model gave (ISO date or date-time) as the workspace's local calendar day."""
    if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
        return v
    s = str(v or "").strip()
    if not s:
        raise ActionError(f"Which {what}?")
    if len(s) == 10:
        try:
            return dt.date.fromisoformat(s)
        except ValueError:
            pass
    d = parse_when(s)
    return d.astimezone(_tz()).date()


def _day_label(d: dt.date) -> str:
    return d.strftime("%a %d %b %Y").replace(" 0", " ")


def _range_label(s: dt.date, e: dt.date, half: bool = False) -> str:
    if s == e:
        return _day_label(s) + (" (half day)" if half else "")
    return f"{_day_label(s)} to {_day_label(e)}"


# ---- attendance ---------------------------------------------------------------------------------------------------------

def _att():
    from app.services import attendance as att

    if not att.settings_for(g.workspace)["enabled"]:
        raise ActionError("Attendance is turned off for this company, so there is nothing to check in to or apply leave for. The owner can turn it on in Settings > Attendance.")
    return att


def _time(iso: str | None) -> str | None:
    if not iso:
        return None
    return dt.datetime.fromisoformat(iso).astimezone(_tz()).strftime("%I:%M %p").lstrip("0")


def propose_check_in(mode: str = "office", note: str | None = None) -> dict:
    att = _att()
    if g.workspace.sandbox_of:
        raise ActionError("This is your practice workspace. Check in from the real CRM.")
    today = att.today_for(g.workspace, g.member)
    if today.get("check_in_at"):
        raise ActionError(f"You're already checked in today (since {_time(today['check_in_at'])}).")
    m = mode if mode in att.MODES else "office"
    loc = att.settings_for(g.workspace)["location"]
    body = {"mode": "{{mode}}", "note": note}
    if loc != "off":
        body["location"] = "{{location}}"  # filled in by the browser from the device's location just before saving
    rows = [change("mode", "Where", None, m, input="select", options=[[k, v] for k, v in att.MODES.items()], display_to=att.MODES[m])]
    if note:
        rows.append(change("note", "Note", None, note, input="readonly"))
    return _add(proposal("check_in", "Check in for today", changes=rows, url="/app/attendance", ops=[{"method": "POST", "path": "/api/v1/attendance/check-in", "body": body}],
                         description="Your location is taken from this device when it saves." if loc != "off" else None,
                         extra={"needs_location": loc if loc != "off" else None}))


def propose_check_out(note: str | None = None) -> dict:
    att = _att()
    today = att.today_for(g.workspace, g.member)
    if not today.get("check_in_at"):
        raise ActionError("You haven't checked in today, so there is nothing to check out of.")
    if today.get("check_out_at"):
        raise ActionError(f"You already checked out today at {_time(today['check_out_at'])}.")
    loc = att.settings_for(g.workspace)["location"]
    body: dict = {"note": note}
    if loc != "off":
        body["location"] = "{{location}}"
    return _add(proposal("check_out", "Check out for today", changes=[change("since", "Checked in at", None, _time(today["check_in_at"]), input="readonly")],
                         url="/app/attendance", ops=[{"method": "POST", "path": "/api/v1/attendance/check-out", "body": body}],
                         extra={"needs_location": loc if loc != "off" else None}))


def _leave_kind(v) -> str:
    from app.services import attendance as att

    s = str(v or "casual").lower().strip().replace("-", " ").replace("_", " ")
    for k, label in att.LEAVE_KINDS.items():
        if s in (k, k.replace("_", " "), label.lower()) or s.split()[0] == k.split("_")[0]:
            return k
    if any(w in s for w in ("sick", "ill", "bimar", "medical")):
        return "sick"
    if any(w in s for w in ("comp", "compensat")):
        return "comp_off"
    if any(w in s for w in ("without pay", "unpaid", "lwp", "loss of pay")):
        return "unpaid"
    if any(w in s for w in ("earned", "privilege", "annual", "pl")):
        return "earned"
    return "casual"


def propose_apply_leave(start_date: str, end_date: str | None = None, kind: str = "casual", half_day: bool = False, reason: str | None = None) -> dict:
    att = _att()
    s = _day(start_date, "day")
    e = _day(end_date, "last day") if end_date else s
    if e < s:
        raise ActionError("The last day can't be before the first.")
    half = bool(half_day) and s == e
    k = _leave_kind(kind)
    cfg = att.settings_for(g.workspace)
    days = att.leave_days(att.Calendar(cfg), s, e, half)
    if days == 0:
        raise ActionError(f"{_range_label(s, e)} is already a weekly off or holiday, so no leave is needed.")
    bal = {b["kind"]: b for b in att.balances(g.workspace, g.user.id, s.year)}
    left = (bal.get(k) or {}).get("left") if k != "unpaid" else None
    if k != "unpaid" and (k not in bal or (left is not None and left < days)):
        have = ", ".join(f"{b['label']} {b['left']:g} left" for b in bal.values() if b.get("left") is not None)
        raise ActionError(f"You don't have enough {att.LEAVE_KINDS[k].lower()} for {days:g} day(s)" + (f" ({have})" if have else "") +
                          ". Ask whether to use another kind or unpaid leave.")
    kinds = [[x, lbl] for x, lbl in att.LEAVE_KINDS.items()]
    rows = [change("kind", "Leave", None, k, input="select", options=kinds, display_to=att.LEAVE_KINDS[k]),
            change("start_date", "From", None, s.isoformat(), input="date", display_to=_day_label(s)),
            change("end_date", "To", None, e.isoformat(), input="date", display_to=_day_label(e) + (" (half day)" if half else "")),
            change("reason", "Reason", None, reason or "", input="textarea")]
    body = {"kind": "{{kind}}", "start_date": "{{start_date}}", "end_date": "{{end_date}}", "half_day": half, "reason": "{{reason}}"}
    return _add(proposal("apply_leave", f"Apply for {att.LEAVE_KINDS[k].lower()}: {_range_label(s, e, half)}", changes=rows, url="/app/attendance",
                         description=f"{days:g} working day(s). It goes to your manager to approve.",
                         ops=[{"method": "POST", "path": "/api/v1/attendance/leave", "body": body}],
                         undo=[{"method": "POST", "path": "/api/v1/attendance/leave/{{result.0.id}}/cancel", "body": {}}]))


def _my_leave(date: str | None, leave: str | None) -> LeaveRequest:
    from app.services import attendance as att

    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id, LeaveRequest.user_id == g.user.id,
                                              LeaveRequest.status.in_(("pending", "approved")), LeaveRequest.end_date >= att.today(g.workspace))
    rid = _uuid(leave)
    if rid:
        q = q.filter(LeaveRequest.id == rid)
    elif date:
        d = _day(date)
        q = q.filter(LeaveRequest.start_date <= d, LeaveRequest.end_date >= d)
    rows = q.order_by(LeaveRequest.start_date).limit(6).all()
    if not rows:
        raise ActionError("You have no pending or upcoming leave" + (" on that day" if date else "") + " to cancel.")
    if len(rows) > 1:
        raise ActionError("You have several leave requests: " + "; ".join(f"{att.LEAVE_KINDS[r.kind]} {_range_label(r.start_date, r.end_date)} ({r.status}, id {r.id})" for r in rows)
                          + ". Ask which one.")
    return rows[0]


def propose_cancel_leave(date: str | None = None, leave: str | None = None) -> dict:
    from app.services import attendance as att

    lv = _my_leave(date, leave)
    if lv.status == "approved" and lv.start_date <= att.today(g.workspace):
        raise ActionError("That leave has already started, so it can't be cancelled. Ask your manager to fix the days.")
    again = {"kind": lv.kind, "start_date": lv.start_date.isoformat(), "end_date": lv.end_date.isoformat(), "half_day": lv.half_day, "reason": lv.reason}
    return _add(proposal("cancel_leave", f"Cancel your {att.LEAVE_KINDS[lv.kind].lower()}: {_range_label(lv.start_date, lv.end_date, lv.half_day)}",
                         changes=[change("status", "Status", lv.status, "cancelled", input="readonly", display_from=lv.status.title(), display_to="Cancelled")],
                         url="/app/attendance", description="Undo asks for the same leave again" + (", so it goes back to your manager to approve." if lv.status == "approved" else "."),
                         ops=[{"method": "POST", "path": f"/api/v1/attendance/leave/{lv.id}/cancel", "body": {}}],
                         undo=[{"method": "POST", "path": "/api/v1/attendance/leave", "body": again}]))


def propose_decide_leave(approve: bool = True, person: str | None = None, date: str | None = None, leave: str | None = None, note: str | None = None) -> dict:
    """Approve or turn down a teammate's pending leave (only someone who reports to you, or anyone for the owner)."""
    from app.services import attendance as att

    scope = att.scope_for(g.member, g.permissions)
    if scope is not None and not scope:
        raise ActionError("Only managers and the owner can approve leave.")
    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id, LeaveRequest.status == "pending", LeaveRequest.user_id != g.user.id)
    if scope is not None:
        q = q.filter(LeaveRequest.user_id.in_(scope))
    rid = _uuid(leave)
    if rid:
        q = q.filter(LeaveRequest.id == rid)
    if person:
        q = q.filter(LeaveRequest.user_id == find_member(person).id)
    if date:
        d = _day(date)
        q = q.filter(LeaveRequest.start_date <= d, LeaveRequest.end_date >= d)
    rows = q.order_by(LeaveRequest.start_date).limit(6).all()
    names = {u.id: u.name for u in db.session.query(User).filter(User.id.in_({r.user_id for r in rows}))} if rows else {}
    if not rows:
        raise ActionError("There's no pending leave" + (f" from {person}" if person else "") + " waiting for you.")
    if len(rows) > 1:
        raise ActionError("Several leave requests are waiting: " + "; ".join(f"{names.get(r.user_id)}: {att.LEAVE_KINDS[r.kind]} {_range_label(r.start_date, r.end_date)} (id {r.id})" for r in rows)
                          + ". Ask which one.")
    lv = rows[0]
    who = names.get(lv.user_id, "Teammate")
    yes = bool(approve)
    rows_ = [change("leave", "Leave", None, f"{who}: {att.LEAVE_KINDS[lv.kind]}, {_range_label(lv.start_date, lv.end_date, lv.half_day)}", input="readonly"),
             change("decision", "Decision", "Pending", "Approve" if yes else "Turn down", input="readonly"),
             change("note", "Note to them", None, note or "", input="textarea")]
    if lv.reason:
        rows_.insert(1, change("their_reason", "Their reason", None, lv.reason, input="readonly"))
    return _add(proposal("decide_leave", f"{'Approve' if yes else 'Turn down'} {who}'s leave", changes=rows_, url="/app/attendance",
                         description=f"{who} is told straight away. A decision can't be undone here.",
                         ops=[{"method": "POST", "path": f"/api/v1/attendance/leave/{lv.id}/decide", "body": {"approve": yes, "note": "{{note}}"}}]))


DAY_STATUSES = [["present", "Present"], ["half_day", "Half day"], ["absent", "Absent"], ["leave", "On leave"], ["off", "Day off"]]


def propose_mark_attendance(person: str, date: str, reason: str, status: str | None = None, check_in_time: str | None = None, check_out_time: str | None = None) -> dict:
    """A manager fixes someone's day: marks it present/absent/off, or sets a forgotten check-in or check-out time."""
    att = _att()
    who = find_member(person)
    scope = att.scope_for(g.member, g.permissions)
    if not att.can_manage(scope, g.user.id, who.id):
        raise ActionError("Only their manager or the owner can change someone's attendance.")
    d = _day(date)
    if d > att.today(g.workspace):
        raise ActionError("That day hasn't happened yet. For days ahead, they should apply for leave.")
    if not reason or len(str(reason).strip()) < 2:
        raise ActionError("Why is the day being changed? A short reason is saved with it.")
    from app.models import WorkspaceMember

    m = db.session.query(WorkspaceMember).filter_by(workspace_id=g.workspace.id, user_id=who.id).one()
    cur = att.person_month(g.workspace, m, d, d)["days"][0]
    body: dict = {"reason": "{{reason}}"}
    rows = [change("day", "Day", None, f"{who.name}, {_day_label(d)}", input="readonly")]
    before: dict = {"reason": "Undone"}
    if status:
        st = str(status).lower().replace(" ", "_")
        st = {"present": "present", "half": "half_day", "half_day": "half_day", "absent": "absent", "leave": "leave", "on_leave": "leave", "off": "off", "day_off": "off"}.get(st)
        if not st:
            raise ActionError("A day can be marked present, half day, absent, on leave or a day off.")
        rows.append(change("status", "Mark as", cur["status"], st, input="select", options=DAY_STATUSES, display_from=cur["status"].replace("_", " ").title(),
                           display_to=dict(DAY_STATUSES)[st]))
        body["status"], before["status"] = "{{status}}", cur["status"] if cur["corrected"] and cur["status"] in dict(DAY_STATUSES) else None
    for key, v, label in (("check_in_at", check_in_time, "Check-in"), ("check_out_at", check_out_time, "Check-out")):
        if v:
            t = parse_when(v if "T" in str(v) or len(str(v)) > 8 else f"{d.isoformat()}T{v}")
            rows.append(change(key, label, cur.get(key), t, input="datetime", display_from=_time(cur.get(key)), display_to=when_label(t)))
            body[key], before[key] = "{{" + key + "}}", cur.get(key)
    if len(body) == 1:
        raise ActionError("What should change on that day: mark it present, absent, half day, leave or off, or set a check-in or check-out time?")
    rows.append(change("reason", "Reason", None, str(reason).strip()[:300], input="text"))
    return _add(proposal("mark_attendance", f"Fix {who.name}'s attendance on {_day_label(d)}", changes=rows, url="/app/attendance",
                         ops=[{"method": "PUT", "path": f"/api/v1/attendance/days/{who.id}/{d.isoformat()}", "body": body}],
                         undo=[{"method": "PUT", "path": f"/api/v1/attendance/days/{who.id}/{d.isoformat()}", "body": before}]))


# ---- deals --------------------------------------------------------------------------------------------------------------

def _stage(deal: Deal | None, ref: str):
    from app.models import Pipeline, PipelineStage

    pid = deal.pipeline_id if deal else None
    if pid is None:
        p = db.session.query(Pipeline).filter(Pipeline.workspace_id == g.workspace.id).order_by(Pipeline.is_default.desc(), Pipeline.created_at).first()
        if p is None:
            raise ActionError("This workspace has no sales pipeline yet.")
        pid = p.id
    stages = db.session.query(PipelineStage).filter(PipelineStage.pipeline_id == pid).order_by(PipelineStage.position).all()
    s = str(ref).strip().lower()
    for st in stages:
        if s in (st.name.lower(), st.kind) and (st.kind != "open" or s == st.name.lower()):
            return st
    hits = [st for st in stages if s in st.name.lower()]
    if len(hits) == 1:
        return hits[0]
    raise ActionError(f"“{ref}” isn't a stage. The stages are: " + ", ".join(st.name for st in stages) + ".")


def find_deal(ref) -> Deal:
    if isinstance(ref, dict):
        ref = ref.get("id") or ref.get("name")
    _, row = record_ref({"type": "deal", "id": ref, "name": ref})
    return row


def _contact(ref) -> Contact:
    if isinstance(ref, dict):
        ref = ref.get("id") or ref.get("name")
    _, row = record_ref({"type": "contact", "id": ref, "name": ref})
    return row


def propose_create_deal(name: str | None = None, value: float | str | None = None, client: str | None = None, lead: str | None = None, stage: str | None = None,
                        expected_close_date: str | None = None, project: str | None = None, unit: str | None = None, owner: str | None = None) -> dict:
    _need("deals.create", "create deals")
    c = _contact(client) if client else None
    l = find_lead(lead) if lead and not c else None
    if l is not None and l.converted_contact_id:  # the lead is already a client: the deal belongs to the client
        c, l = db.session.get(Contact, l.converted_contact_id), None
    u = find_unit(unit, project) if unit else None
    p = find_project(project) if project else None
    if p is None and u is not None:
        from app.models import Project

        p = db.session.get(Project, u.project_id)
    title = (name or " ".join(x for x in ((c.name if c else l.name if l else None), (unit_label(u) if u else p.name if p else None)) if x) or "New deal").strip()[:200]
    body: dict = {"name": "{{deal_name}}", "value": "{{deal_value}}"}
    rows = [change("deal_name", "Deal", None, title), change("deal_value", "Value", None, _num(value) or 0, input="money", display_to=money(_num(value) or 0) or "₹0")]
    if c:
        body["contact_id"] = str(c.id)
        rows.append(change("client", "Client", None, c.name, input="readonly"))
    elif l:
        rows.append(change("lead", "For lead", None, l.name, input="readonly"))
        body["description"] = f"For lead {l.name}"
    if stage:
        st = _stage(None, stage)
        body["stage_id"] = str(st.id)
        rows.append(change("stage", "Stage", None, st.name, input="readonly"))
    if expected_close_date:
        d = _day(expected_close_date, "closing date")
        body["expected_close_date"] = "{{expected_close_date}}"
        rows.append(change("expected_close_date", "Expected to close", None, d.isoformat(), input="date", display_to=_day_label(d)))
    if p:
        body["project_id"] = str(p.id)
        rows.append(change("project", "Project", None, p.name, input="readonly"))
    if u:
        body["unit_id"] = str(u.id)
        rows.append(change("unit", "Flat", None, unit_label(u), input="readonly"))
    if owner:
        who = find_member(owner)
        body["owner_id"] = "{{owner}}"
        rows.append(change("owner", "Owner", None, str(who.id), input="select", display_to=who.name, options=_member_options()))
    return _add(proposal("create_deal", f"New deal: {title}", changes=rows, ops=[{"method": "POST", "path": "/api/v1/deals", "body": body}],
                         undo=[{"method": "DELETE", "path": "/api/v1/deals/{{result.0.id}}"}], extra={"open_result": "/app/deals/{{result.0.id}}"}))


def propose_update_deal(deal: str, stage: str | None = None, outcome: str | None = None, value: float | str | None = None, expected_close_date: str | None = None,
                        probability: int | None = None, owner: str | None = None, lost_reason: str | None = None) -> dict:
    """Move a deal to a stage, mark it won or lost, or change its value, closing date, chance or owner."""
    _need("deals.update", "change deals")
    d = find_deal(deal)
    from app.models import PipelineStage

    rows, ops, undo = [], [], []
    target = None
    if outcome and str(outcome).lower() in ("won", "win", "lost", "lose"):
        target = _stage(d, "won" if str(outcome).lower().startswith("w") else "lost")
    elif stage:
        target = _stage(d, stage)
    if target is not None and target.id != d.stage_id:
        old = db.session.get(PipelineStage, d.stage_id)
        rows.append(change("stage", "Stage", old.name if old else None, target.name, input="readonly"))
        body: dict = {"stage_id": str(target.id)}
        if target.kind == "lost":
            body["lost_reason"] = "{{lost_reason}}"
            rows.append(change("lost_reason", "Why lost", None, lost_reason or "", input="text"))
        ops.append({"method": "POST", "path": f"/api/v1/deals/{d.id}/move", "body": body})
        undo.append({"method": "POST", "path": f"/api/v1/deals/{d.id}/move", "body": {"stage_id": str(d.stage_id)}})
    patch, before = {}, {}
    if value not in (None, ""):
        n = _num(value)
        rows.append(change("deal_value", "Value", float(d.value or 0), n, input="money", display_from=money(d.value), display_to=money(n)))
        patch["value"], before["value"] = "{{deal_value}}", _jsonable(d.value)
    if expected_close_date:
        dd = _day(expected_close_date, "closing date")
        rows.append(change("expected_close_date", "Expected to close", d.expected_close_date.isoformat() if d.expected_close_date else None, dd.isoformat(), input="date",
                           display_from=_day_label(d.expected_close_date) if d.expected_close_date else None, display_to=_day_label(dd)))
        patch["expected_close_date"], before["expected_close_date"] = "{{expected_close_date}}", d.expected_close_date.isoformat() if d.expected_close_date else None
    if probability is not None:
        pr = max(0, min(100, int(probability)))
        rows.append(change("probability", "Chance (%)", d.probability, pr, input="number"))
        patch["probability"], before["probability"] = "{{probability}}", d.probability
    if owner:
        who = find_member(owner)
        old = db.session.get(User, d.owner_id) if d.owner_id else None
        rows.append(change("owner", "Owner", str(d.owner_id) if d.owner_id else None, str(who.id), input="select", display_from=old.name if old else None, display_to=who.name,
                           options=_member_options()))
        patch["owner_id"], before["owner_id"] = "{{owner}}", str(d.owner_id) if d.owner_id else None
    if patch:
        ops.append({"method": "PATCH", "path": f"/api/v1/deals/{d.id}", "body": patch})
        undo.append({"method": "PATCH", "path": f"/api/v1/deals/{d.id}", "body": before})
    if not ops:
        raise ActionError("What should change on the deal: its stage, won or lost, value, closing date, chance or owner?")
    title = f"Mark {d.name} as {target.kind}" if target is not None and target.kind in ("won", "lost") and len(ops) == 1 else f"Update deal {d.name}"
    return _add(proposal("update_deal", title, record={"type": "deal", "id": str(d.id), "name": d.name, "url": f"/app/deals/{d.id}"}, changes=rows, ops=ops, undo=undo,
                         warning="Marking a deal won or lost tells the team." if target is not None and target.kind in ("won", "lost") else None))


# ---- clients --------------------------------------------------------------------------------------------------------------

CONTACT_FIELDS = {"first_name": "First name", "last_name": "Last name", "email": "Email", "phone": "Phone", "job_title": "Role", "location": "Location", "description": "Notes"}


def _contact_rows(c: Contact | None, fields: dict) -> tuple[list[dict], dict, dict]:
    rows, body, undo = [], {}, {}
    f = dict(fields or {})
    if f.get("name") and not f.get("first_name"):
        first, *rest = str(f.pop("name")).split()
        f["first_name"] = first
        f.setdefault("last_name", " ".join(rest) or None)
    for k, label in CONTACT_FIELDS.items():
        if k not in f or f[k] in (None, ""):
            continue
        v = str(f[k]).strip()
        if k == "phone":
            from app.services.ai import extract

            v = extract.normalize_phone(v)
        old = getattr(c, k) if c else None
        if old == v:
            continue
        rows.append(change(k, label, old, v, input="textarea" if k == "description" else "text"))
        body[k], undo[k] = "{{" + k + "}}", old
    if f.get("owner"):
        who = find_member(f["owner"])
        rows.append(change("owner", "Owner", str(c.owner_id) if c and c.owner_id else None, str(who.id), input="select", display_to=who.name, options=_member_options()))
        body["owner_id"], undo["owner_id"] = "{{owner}}", str(c.owner_id) if c and c.owner_id else None
    tags = list(c.tags or []) if c else []
    add = [t for t in (f.get("add_tags") or []) if t not in tags]
    rem = [t for t in (f.get("remove_tags") or []) if t in tags]
    if add or rem:
        new = [t for t in tags if t not in rem] + add
        rows.append(change("tags", "Tags", tags, new, input="tags", display_from=", ".join(tags) or None, display_to=", ".join(new) or None))
        body["tags"], undo["tags"] = "{{tags}}", tags
    return rows, body, undo


def propose_create_client(fields: dict) -> dict:
    _need("contacts.create", "add clients")
    rows, body, _ = _contact_rows(None, fields)
    if "first_name" not in body:
        raise ActionError("What is the client's name?")
    name = " ".join(str(r["to"]) for r in rows if r["key"] in ("first_name", "last_name") and r["to"])
    return _add(proposal("create_client", f"New client: {name}", changes=rows, ops=[{"method": "POST", "path": "/api/v1/contacts", "body": body}],
                         undo=[{"method": "DELETE", "path": "/api/v1/contacts/{{result.0.id}}"}], extra={"open_result": "/app/contacts/{{result.0.id}}"}))


def propose_update_client(client: str, changes: dict) -> dict:
    _need("contacts.update", "edit clients")
    c = _contact(client)
    rows, body, undo = _contact_rows(c, changes)
    if not rows:
        raise ActionError("Nothing would change: the client already has those details.")
    return _add(proposal("update_client", f"Update {c.name}", record={"type": "contact", "id": str(c.id), "name": c.name, "url": f"/app/contacts/{c.id}"}, changes=rows,
                         ops=[{"method": "PATCH", "path": f"/api/v1/contacts/{c.id}", "body": body}], undo=[{"method": "PATCH", "path": f"/api/v1/contacts/{c.id}", "body": undo}]))


# ---- messages and calls (sent outside the CRM: always a tap) --------------------------------------------------------------

def _person(record) -> tuple[str, object]:
    fk, row = record_ref(record)
    if fk not in ("lead_id", "contact_id"):
        raise ActionError("Messages and calls go to a lead or a client. Which one?")
    return fk, row


def propose_send_whatsapp(record: dict | str, text: str) -> dict:
    _need("emails.create", "send messages")
    if not text or not str(text).strip():
        raise ActionError("What should the WhatsApp message say?")
    fk, row = _person(record)
    from app.services import sandbox, whatsapp

    phone = whatsapp.normalize_phone(getattr(row, "phone", None))
    if not phone:
        raise ActionError(f"{row.name} has no valid mobile number, so WhatsApp can't reach them.")
    if not sandbox.current() and not whatsapp.window_open(g.workspace.id, phone):
        raise ActionError(f"{row.name} hasn't messaged you on WhatsApp in the last 24 hours, so WhatsApp only allows an approved template, not a typed message. "
                          "Tell the user and offer an approved template instead (list_whatsapp_templates, then propose_send_whatsapp_template).")
    rec = {"type": fk[:-3], "id": str(row.id), "name": row.name, "url": _url(fk, row)}
    return _add(proposal("send_whatsapp", f"Send a WhatsApp to {row.name}", record=rec, changes=[change("text", "Message", None, str(text).strip()[:4096], input="textarea")],
                         description="Goes out from the company WhatsApp number as soon as you approve. A sent message can't be taken back.",
                         ops=[{"method": "POST", "path": "/api/v1/whatsapp/send", "body": {fk: str(row.id), "text": "{{text}}"}}]))


def propose_send_email(record: dict | str, subject: str | None = None, body: str | None = None, send_at: str | None = None, template: str | None = None,
                       attach: list[dict] | None = None) -> dict:
    _need("emails.create", "send emails")
    fk, row = _person(record)
    to = getattr(row, "email", None)
    if not to:
        raise ActionError(f"{row.name} has no email address. Ask for it, or add it to their record first.")
    if template:
        from app.services.ai.workflow_actions import find_email_template

        t = find_email_template(template)
        subject, body = subject or t.subject, body or t.body
    files = []
    for a in attach or []:
        from app.services.ai.workflow_actions import find_document

        a = a if isinstance(a, dict) else {"project": str(a)}
        files.append(find_document(a.get("project"), a.get("kind"), None, a.get("name")))
    if not subject or not body:
        raise ActionError("What should the email's subject and message be?")
    when = parse_when(send_at) if send_at else None
    rows = [change("to", "To", None, to, input="readonly"), change("subject", "Subject", None, str(subject).strip()[:500]),
            change("body", "Message", None, str(body).strip(), input="textarea")]
    payload = {"to": [to], "subject": "{{subject}}", "body": "{{body}}", fk: str(row.id)}
    if when:
        payload["scheduled_at"] = "{{send_at}}"
        rows.append(change("send_at", "Send at", None, when, input="datetime", display_to=when_label(when)))
    if files:
        payload["attachment_file_ids"] = [str(f.id) for f in files]
        rows.append(change("files", "Attached", None, ", ".join(f.filename for f in files), input="readonly"))
    rec = {"type": fk[:-3], "id": str(row.id), "name": row.name, "url": _url(fk, row)}
    return _add(proposal("send_email", f"Email {row.name}", record=rec, changes=rows,
                         description="Sent from your company email when you approve. A sent email can't be taken back.",
                         ops=[{"method": "POST", "path": "/api/v1/emails/send", "body": payload}]))


def propose_call(record: dict | str) -> dict:
    """Call a lead or client through the company number: rings the person's own phone (or this browser), then the client."""
    _need("calls.place", "call through the company number")
    fk, row = _person(record)
    from app.services import calling, sandbox

    if not sandbox.current() and calling.find_connection(g.workspace.id) is None:
        raise ActionError("Calling through the company number isn't set up in this workspace, so I can't place the call. "
                          "The owner can connect it in Settings > Integrations. Until then they can call from their own phone.")
    rec = {"type": fk[:-3], "id": str(row.id), "name": row.name, "url": _url(fk, row)}
    return _add(proposal("place_call", f"Call {row.name}", record=rec, changes=[change("via", "From", None, "Company number", input="readonly")],
                         description="Your phone (or this browser) rings first, then the client. They see the company number, not yours.",
                         ops=[{"method": "POST", "path": "/api/v1/calling/call", "body": {fk: str(row.id)}}], extra={"dial": True}))


# ---- delete (always a tap: there is no undo) -------------------------------------------------------------------------------

DELETABLE = {"lead": ("leads", "leads.delete"), "client": ("contacts", "contacts.delete"), "contact": ("contacts", "contacts.delete"), "deal": ("deals", "deals.delete"),
             "task": ("tasks", "tasks.delete"), "note": ("notes", "notes.delete"), "visit": ("meetings", "meetings.delete"),
             "rental": ("rentals", "units.delete"), "project": ("projects", "projects.delete"), "flat": ("units", "units.delete"),
             "builder": ("companies", "companies.delete"), "call": ("calls", "meetings.delete"), "meeting": ("meetings", "meetings.delete")}


def propose_delete(what: str, record: str) -> dict:
    t = str(what or "").lower().strip()
    if t not in DELETABLE:
        raise ActionError("I can delete a lead, client, builder, deal, task, note, call log, site visit, meeting, rent agreement, project or flat.")
    path, perm = DELETABLE[t]
    _need(perm, f"delete {t}s")
    if t == "lead":
        row, label, url = (l := find_lead(record)), l.name, f"/app/leads/{l.id}"
    elif t in ("client", "contact"):
        row = _contact(record)
        label, url = row.name, f"/app/contacts/{row.id}"
    elif t == "deal":
        row = find_deal(record)
        label, url = row.name, f"/app/deals/{row.id}"
    elif t == "task":
        from app.services.ai.actions import find_task

        row = find_task(record)
        label, url = row.title, "/app/tasks"
    elif t == "rental":
        from app.services.ai.property_actions import _rental

        row = _rental(record)
        label, url = f"{row.tenant_name}" + (f", {row.property_label}" if row.property_label else ""), "/app/rentals"
    elif t == "project":
        row = find_project(record)
        label, url = row.name, f"/app/projects/{row.id}"
    elif t == "flat":
        row = find_unit(record)
        label, url = unit_label(row), f"/app/projects/{row.project_id}?tower={row.tower_id}"
    elif t == "builder":
        from app.services.ai.workflow_actions import find_builder

        row = find_builder(record)
        label, url = row.name, "/app/companies"
    elif t == "call":
        from app.services.ai.workflow_actions import _find_call

        from app.models import Call

        rid = _uuid(record)
        if rid and db.session.query(Call.id).filter(Call.id == rid, Call.workspace_id == g.workspace.id).first():
            row = _find_call(None, record)
        else:  # the latest call log with that lead
            row = _find_call({"type": "lead", "id": record} if rid else record)
        label, url = f"Call log from {when_label(row.occurred_at or row.created_at)}" + (f": {row.notes[:60]}" if row.notes else ""), None
    elif t == "meeting":
        from app.models import Meeting

        q = db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None), Meeting.kind == "meeting")
        row = q.filter(Meeting.id == _uuid(record)).first() if _uuid(record) else q.filter(Meeting.title.ilike(f"%{str(record).strip()}%")).order_by(Meeting.starts_at.desc()).first()
        if row is None:
            raise ActionError(f"I couldn't find a meeting called “{record}”.")
        label, url = f"{row.title} · {when_label(row.starts_at)}", "/app/calendar"
    elif t == "visit":
        from app.models import Meeting

        l = find_lead(record)
        base = db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None), Meeting.kind == "site_visit", Meeting.lead_id == l.id)
        row = base.filter(Meeting.status == "scheduled").order_by(Meeting.starts_at.asc()).first() or base.order_by(Meeting.starts_at.desc()).first()
        if row is None:
            raise ActionError(f"{l.name} has no site visit to delete.")
        label, url = f"{row.title} · {when_label(row.starts_at)}", f"/app/leads/{l.id}"
    else:  # note: the latest note on a lead/client/deal, or one whose text matches
        from app.models import Note

        rid = _uuid(record)
        q = db.session.query(Note).filter(Note.workspace_id == g.workspace.id, Note.deleted_at.is_(None))
        if rid:
            row = q.filter(Note.id == rid).first()
        else:
            row = q.filter(func.lower(Note.body).like(f"%{str(record).lower()}%")).order_by(Note.created_at.desc()).first()
        if row is None:
            raise ActionError("I couldn't find that note. Tell me a few words from it.")
        label, url = (row.body or "")[:80], None
    return _add(proposal("delete", f"Delete {t}: {label}"[:120], changes=[change("delete", "Delete", label, "Deleted", input="readonly")], url=url,
                         warning="Deleting can't be undone from the assistant.", ops=[{"method": "DELETE", "path": f"/api/v1/{path}/{row.id}"}]))


PROPOSERS = {
    "propose_check_in": propose_check_in, "propose_check_out": propose_check_out, "propose_apply_leave": propose_apply_leave,
    "propose_cancel_leave": propose_cancel_leave, "propose_decide_leave": propose_decide_leave, "propose_mark_attendance": propose_mark_attendance,
    "propose_create_deal": propose_create_deal, "propose_update_deal": propose_update_deal, "propose_create_client": propose_create_client,
    "propose_update_client": propose_update_client, "propose_send_whatsapp": propose_send_whatsapp, "propose_send_email": propose_send_email,
    "propose_call": propose_call, "propose_delete": propose_delete,
}

_DATE = {"type": "string", "description": "Date as YYYY-MM-DD in the workspace's local calendar"}
_REC = {"type": "object", "description": "The lead or client: {type: lead|contact, id or name}",
        "properties": {"type": {"type": "string", "enum": ["lead", "contact"]}, "id": {"type": "string"}, "name": {"type": "string"}}}
_CLIENT_PROPS = {"name": {"type": "string"}, "first_name": {"type": "string"}, "last_name": {"type": "string"}, "phone": {"type": "string"}, "email": {"type": "string"},
                 "job_title": {"type": "string"}, "location": {"type": "string"}, "description": {"type": "string"}, "owner": {"type": "string"},
                 "add_tags": {"type": "array", "items": {"type": "string"}}, "remove_tags": {"type": "array", "items": {"type": "string"}}}
SPECS: list[dict] = [
    {"name": "propose_check_in", "description": "Check the user in for today (attendance). Their device's location is added when it saves if the company asks for it.",
     "input_schema": {"type": "object", "properties": {"mode": {"type": "string", "enum": ["office", "field", "remote"], "description": "office, field (at a site) or remote (from home)"},
                                                       "note": {"type": "string"}}}},
    {"name": "propose_check_out", "description": "Check the user out for today (attendance).", "input_schema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "propose_apply_leave", "description": "Apply for leave for the user (it goes to their manager to approve). Kinds: casual, sick, earned, comp_off, unpaid. "
                                                   "If they don't say the kind, use casual; the card lets them change it.",
     "input_schema": {"type": "object", "properties": {"start_date": _DATE, "end_date": _DATE, "kind": {"type": "string", "enum": ["casual", "sick", "earned", "comp_off", "unpaid"]},
                                                       "half_day": {"type": "boolean"}, "reason": {"type": "string"}}, "required": ["start_date"]}},
    {"name": "propose_cancel_leave", "description": "Cancel the user's own pending or upcoming leave (by a date inside it, or its id).",
     "input_schema": {"type": "object", "properties": {"date": _DATE, "leave": {"type": "string", "description": "Leave request id"}}}},
    {"name": "propose_decide_leave", "description": "Approve (approve=true) or turn down (approve=false) a teammate's pending leave request. Managers and the owner only.",
     "input_schema": {"type": "object", "properties": {"approve": {"type": "boolean"}, "person": {"type": "string", "description": "Teammate's name"}, "date": _DATE,
                                                       "leave": {"type": "string", "description": "Leave request id"}, "note": {"type": "string"}}, "required": ["approve"]}},
    {"name": "propose_mark_attendance", "description": "Manager or owner: fix a teammate's past day: mark it present, half_day, absent, leave or off, or set a forgotten check-in/check-out time (HH:MM).",
     "input_schema": {"type": "object", "properties": {"person": {"type": "string"}, "date": _DATE, "reason": {"type": "string"},
                                                       "status": {"type": "string", "enum": ["present", "half_day", "absent", "leave", "off"]},
                                                       "check_in_time": {"type": "string"}, "check_out_time": {"type": "string"}}, "required": ["person", "date", "reason"]}},
    {"name": "propose_create_deal", "description": "Create a deal (a sale in progress), optionally for a client or lead, at a stage, for a project/flat, with a value and closing date.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "number", "description": "Rupees"}, "client": {"type": "string"},
                                                       "lead": {"type": "string"}, "stage": {"type": "string"}, "expected_close_date": _DATE, "project": {"type": "string"},
                                                       "unit": {"type": "string"}, "owner": {"type": "string"}}}},
    {"name": "propose_update_deal", "description": "Change a deal: move it to a stage, mark it won or lost (outcome), or change its value, closing date, chance (probability %) or owner.",
     "input_schema": {"type": "object", "properties": {"deal": {"type": "string", "description": "Deal id or name"}, "stage": {"type": "string"},
                                                       "outcome": {"type": "string", "enum": ["won", "lost"]}, "value": {"type": "number"}, "expected_close_date": _DATE,
                                                       "probability": {"type": "integer"}, "owner": {"type": "string"}, "lost_reason": {"type": "string"}}, "required": ["deal"]}},
    {"name": "propose_create_client", "description": "Add a client (contact) directly. To turn a lead into a client use propose_convert_lead instead.",
     "input_schema": {"type": "object", "properties": {"fields": {"type": "object", "properties": _CLIENT_PROPS}}, "required": ["fields"]}},
    {"name": "propose_update_client", "description": "Edit a client's details (name, phone, email, role, location, notes, owner, tags).",
     "input_schema": {"type": "object", "properties": {"client": {"type": "string", "description": "Client id or name"}, "changes": {"type": "object", "properties": _CLIENT_PROPS}},
                      "required": ["client", "changes"]}},
    {"name": "propose_send_whatsapp", "description": "Send a WhatsApp message to a lead or client from the company number. Write the full message text.",
     "input_schema": {"type": "object", "properties": {"record": _REC, "text": {"type": "string"}}, "required": ["record", "text"]}},
    {"name": "propose_send_email", "description": "Send (or schedule) an email to a lead or client from the user's company email. Write the subject and the full message, "
                                                  "or use a saved email template. attach: project documents already in the CRM, e.g. [{project, kind: brochure}].",
     "input_schema": {"type": "object", "properties": {"record": _REC, "subject": {"type": "string"}, "body": {"type": "string"},
                                                       "send_at": {"type": "string", "description": "Optional ISO date-time to send later"},
                                                       "template": {"type": "string", "description": "A saved email template's name"},
                                                       "attach": {"type": "array", "items": {"type": "object", "properties": {
                                                           "project": {"type": "string"}, "kind": {"type": "string", "enum": ["brochure", "price_list", "floor_plan", "photo", "other"]},
                                                           "name": {"type": "string"}}}}},
                      "required": ["record"]}},
    {"name": "propose_call", "description": "Call a lead or client through the company number (the user's phone or browser rings first).",
     "input_schema": {"type": "object", "properties": {"record": _REC}, "required": ["record"]}},
    {"name": "propose_delete", "description": "Delete a lead, client, builder, deal, task, note, call log, site visit, meeting, rent agreement, project (with its towers and flats) "
                                              "or flat. Only when the user clearly asks to delete it.",
     "input_schema": {"type": "object", "properties": {"what": {"type": "string", "enum": ["lead", "client", "builder", "deal", "task", "note", "call", "visit", "meeting", "rental",
                                                                                            "project", "flat"]},
                                                       "record": {"type": "string", "description": "Its id or name (for a task: words from its title; for a visit or call log: the lead's "
                                                                                                   "name; for a note: words from it; for a meeting: its title)"}},
                      "required": ["what", "record"]}},
]
