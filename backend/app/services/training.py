"""Training: the first-day tour, and the short tutorials the owner gives sales reps.

The library is built from the Help guide (services/help_guide.py): each tutorial is a few guide articles to read, an optional
"try it" walkthrough on the real screens (nothing is saved while one runs, see apps/web/src/components/training/), and a
two or three question check. The owner picks which tutorials count and who must do them; everyone in those roles who joined
after training started has to finish them before using the CRM (or, in remind mode, sees a reminder on every page). Progress is
one row per person and tutorial in `training_progress`. The settings live in `workspaces.settings.training`.

With practice on (the default), people who must train do it in their own training workspace (services/sandbox.py): a small copy of
the CRM with dummy data, where they also do a few hands-on practice tasks (MISSIONS) that are checked against what they really did
there. It is gamified (points, levels, badges, a day streak) and every step goes on a timeline (`training_events`) that the owner
can see per person. The training workspace is deleted when they finish.
"""
from __future__ import annotations

import datetime as dt

from app.extensions import db
from app.models import Call, Lead, Notification, Role, Task, TrainingEvent, TrainingProgress, Unit, UnitEvent, User, WhatsAppMessage, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.i18n import tr
from app.core.permissions import has_permission
from app.services import help_guide

# Accounts made before this were already using the CRM: they don't get the tour on their own, and training is asked of them
# only when the owner says so (`everyone`).
STARTED = dt.datetime(2026, 10, 28, tzinfo=dt.timezone.utc)
MODES = ("gate", "remind")  # gate = finish before using the CRM; remind = a reminder on every page until done
NUDGE_GAP = dt.timedelta(hours=1)
# People who had finished every tutorial before practice tasks existed aren't sent back to do them.
PRACTICE_STARTED = dt.datetime(2026, 10, 29, tzinfo=dt.timezone.utc)


def _q(q: str, options: list[str], answer: int, why: str) -> dict:
    return {"q": q, "options": options, "answer": answer, "why": why}


# Short on purpose: a tutorial should take two or three minutes. `articles` are Help guide ids; `walkthrough` is a key in
# apps/web/src/components/training/flows.ts; `perm` hides a tutorial from people whose role can't do it.
TUTORIALS: list[dict] = [
    {"id": "basics", "title": "Find your way around", "minutes": 2, "icon": "rocket", "walkthrough": "tour",
     "blurb": "The menu, search and the + button: all you need to get anywhere.",
     "articles": ["find-your-way", "roles-overview"],
     "quiz": [
         _q("On a phone, where are Home, All Leads, Pipeline and Today's Plan?", ["In the bar at the bottom", "Only in Settings", "In the bell"], 0,
            "The bar at the bottom of a phone has Home, All Leads, Pipeline and Today's Plan; More has the rest."),
         _q("What is the quickest way to find a lead or a page?", ["Scroll the leads list", "The search box at the top (Ctrl K)", "Ask the owner"], 1,
            "The search box at the top finds any lead, client, project or page."),
     ]},
    {"id": "leads", "title": "Work your leads", "minutes": 3, "icon": "users", "walkthrough": "leads", "perm": "leads.read",
     "blurb": "Add an enquiry, find it again and keep its next step moving.",
     "articles": ["add-lead", "work-a-lead", "lead-statuses", "do-this-next"],
     "quiz": [
         _q("How do you add a lead?", ["Press + (or C) and choose Lead", "Email the owner", "Only from 99acres"], 0,
            "Press C or the + button at the top and choose Lead."),
         _q("Where do you set when to follow up with a buyer?", ["In their WhatsApp chat", "Follow-up date in the lead's Details", "Nowhere"], 1,
            "Set the Follow-up date in Details so it shows in Today's Plan and Do this next."),
         _q("What does Do this next show?", ["The one clear next step for each open lead", "Leads from last year", "Your salary"], 0,
            "Every open lead shows one clear next step, worked out by fixed rules."),
     ]},
    {"id": "calls", "title": "Call clients", "minutes": 2, "icon": "phone", "perm": "leads.read",
     "blurb": "Calling from the company number and the 60-second first call.",
     "articles": ["call-client", "first-call-speed", "phone-privacy"],
     "quiz": [
         _q("You press Call on a lead. Whose phone rings first?", ["The client's", "Yours, from the company number", "The owner's"], 1,
            "Your phone rings first from the company number; pick up and the client is rung."),
         _q("A fresh lead reaches you. How long do you have for the first call, by default?", ["60 seconds", "One day", "One week"], 0,
            "The clock is 60 seconds by default, and any outgoing call stops it."),
         _q("Why do you see only the last digits of a client's number?", ["It's a bug", "Numbers are hidden from employees, but Call and WhatsApp still work", "The client asked"], 1,
            "Numbers are masked so the client list stays with the company; you can still Call and WhatsApp from the CRM."),
     ]},
    {"id": "followups", "title": "Follow-ups and your day", "minutes": 2, "icon": "calendar", "walkthrough": "day", "perm": "tasks.read",
     "blurb": "Today's Plan, site visits and reminder pop-ups.",
     "articles": ["daily-plan", "site-visit", "reminders"],
     "quiz": [
         _q("Where do you see everything due today?", ["Today's Plan", "Reports", "Settings"], 0,
            "Today's Plan shows today's tasks, follow-ups and overdue items."),
         _q("After a site visit, what should you do?", ["Nothing", "Note how it went so Do this next moves on", "Delete the lead"], 1,
            "Note how the visit went so the next step moves on."),
     ]},
    {"id": "whatsapp", "title": "WhatsApp and email", "minutes": 2, "icon": "message",
     "blurb": "Message buyers from the company number, and the 24-hour rule.",
     "articles": ["send-whatsapp", "send-email"],
     "quiz": [
         _q("The client last wrote 3 days ago. What can you send on WhatsApp?", ["Anything", "Only an approved template", "Nothing at all"], 1,
            "After 24 hours Meta only allows an approved template."),
         _q("Where do the client's WhatsApp replies go?", ["To your personal phone", "To the lead's timeline", "They are lost"], 1,
            "Replies come back to the lead's timeline."),
     ]},
    {"id": "flats", "title": "Projects and flats", "minutes": 2, "icon": "building", "perm": "projects.read",
     "blurb": "Find the right flat and hold it for a buyer.",
     "articles": ["find-project", "flat-status", "suggestions"],
     "quiz": [
         _q("You hold a flat and forget about it. What happens when the hold runs out?", ["It stays on hold for ever", "It goes back on sale by itself", "It is sold"], 1,
            "When the hold runs out the flat goes back on sale by itself."),
         _q("How do you open a flat to change it?", ["Click it on the building", "Email the builder", "Only the owner can"], 0,
            "Click any flat on the building to open it."),
     ]},
    {"id": "sharing", "title": "Share with buyers", "minutes": 2, "icon": "share",
     "blurb": "Comparisons and the society page link.",
     "articles": ["compare-flats", "society-page"],
     "quiz": [
         _q("Does a buyer need to log in to see a society page link?", ["Yes", "No, it is a no-login page", "Only on a computer"], 1,
            "A society page is a no-login page with photos, layouts and the brochure."),
         _q("What happens when the client opens a page you shared?", ["You get an alert", "Nothing", "The lead is closed"], 0,
            "You get an alert when the client opens it."),
     ]},
    {"id": "deals", "title": "Clients and deals", "minutes": 2, "icon": "kanban", "perm": "deals.read",
     "blurb": "Marking a lead as a client and moving its deal to won.",
     "articles": ["convert-lead", "pipeline"],
     "quiz": [
         _q("How does an interested lead become a client?", ["Open the lead and press Mark as client", "Make a new lead", "Ask the owner to retype it"], 0,
            "When the sale is done, open the lead and press Mark as client; it stays the same lead with its full history."),
         _q("You mark a deal won. What happens to its flat?", ["Nothing", "It becomes Sold or Rented", "It is deleted"], 1,
            "Winning a deal marks its flat Sold or Rented."),
     ]},
    {"id": "attendance", "title": "Attendance and leave", "minutes": 1, "icon": "clock",
     "blurb": "Checking in and out, and asking for a day off.",
     "articles": ["check-in", "apply-leave"],
     "quiz": [
         _q("Where is Check in?", ["At the top of any page", "Only on the owner's phone", "In Reports"], 0,
            "Press Check in at the top of any page when you start."),
         _q("Who approves your leave?", ["Nobody", "Your manager", "The client"], 1,
            "Your manager approves or rejects it under Leave requests."),
     ]},
]
BY_ID = {t["id"]: t for t in TUTORIALS}
DEFAULT_TUTORIALS = ["basics", "leads", "calls", "followups"]
DEFAULT_ROLES = ["sales_rep"]


# Hands-on practice tasks, done in the training workspace on dummy data and checked against what really happened there.
# `perm`/`feature` hide a task from people who can't do it at work either; `link` is where to start.
MISSIONS: list[dict] = [
    {"id": "add_lead", "title": "Add a new lead", "points": 25, "icon": "user-plus", "perm": "leads.create", "link": "/app/leads",
     "hint": "Press + (or C), choose Lead, type a name and a mobile number, and save."},
    {"id": "call", "title": "Call a lead", "points": 25, "icon": "phone", "perm": "calls.place", "link": "/app/leads",
     "hint": "Open any lead and press Call. In practice no phone rings: the call ends by itself after a few seconds."},
    {"id": "status", "title": "Move a lead to its next status", "points": 20, "icon": "arrow-right", "perm": "leads.update", "link": "/app/leads",
     "hint": "Open a lead and change its status, for example from New enquiry to Contacted."},
    {"id": "follow_up", "title": "Set a follow-up date", "points": 20, "icon": "calendar", "perm": "leads.update", "link": "/app/leads",
     "hint": "Open a lead and pick a Follow-up date in its Details, so it shows in Today's Plan."},
    {"id": "whatsapp", "title": "Send a WhatsApp message", "points": 25, "icon": "message", "perm": "emails.create", "feature": "whatsapp_integration", "link": "/app/leads",
     "hint": "Open a lead, press WhatsApp, type a message and send it. In practice it stays in the CRM and nobody gets it."},
    {"id": "hold_flat", "title": "Hold a flat for a buyer", "points": 30, "icon": "building", "perm": "units.update", "link": "/app/projects",
     "hint": "Open Projects, then Practice Heights, click a flat that is for sale and put it on hold."},
    {"id": "task", "title": "Finish a task in Today's Plan", "points": 20, "icon": "check", "perm": "tasks.update", "link": "/app/tasks",
     "hint": "Open Today's Plan and tick off one of today's tasks."},
    {"id": "convert", "title": "Turn a lead into a client", "points": 35, "icon": "trophy", "perm": "leads.convert", "link": "/app/leads",
     "hint": "Open Divya, who is marked Interested, and press Mark as client."},
]
MISSION_BY_ID = {m["id"]: m for m in MISSIONS}
DEFAULT_MISSIONS = [m["id"] for m in MISSIONS]
QUIZ_POINTS = {1: 50, 2: 30}  # by the try it took; later tries get 20
FINISH_POINTS = 100
BADGE_POINTS = 10
# Levels by points. Everything done right first time lands on the last one.
LEVELS = [(0, "Rookie"), (80, "Learner"), (200, "Go-getter"), (350, "Pro"), (500, "Star")]
BADGES = [
    {"id": "first_steps", "title": "First steps", "icon": "footprints", "about": "Did your first practice task."},
    {"id": "sharp_mind", "title": "Sharp mind", "icon": "brain", "about": "Got every question right first time in a tutorial."},
    {"id": "hands_on", "title": "Hands-on", "icon": "hand", "about": "Did every practice task."},
    {"id": "perfect", "title": "Perfect score", "icon": "star", "about": "Got every tutorial right first time."},
    {"id": "quick", "title": "Quick learner", "icon": "zap", "about": "Finished within a day of starting."},
    {"id": "graduate", "title": "Graduate", "icon": "graduation", "about": "Finished the training."},
]
BADGE_BY_ID = {b["id"]: b for b in BADGES}


def library(lang: str = "en") -> list[dict]:
    """Every tutorial with its lessons from the guide, and its questions without the answers, in the person's language."""
    out = []
    for t in TUTORIALS:
        lessons = [{k: help_guide.article(a, lang)[k] for k in ("id", "title", "summary", "steps", "tips", "url")} for a in t["articles"]]
        out.append({**{k: v for k, v in t.items() if k not in ("articles", "quiz")}, "title": tr(t["title"], lang), "blurb": tr(t["blurb"], lang),
                    "lessons": lessons, "quiz": [{"q": tr(q["q"], lang), "options": [tr(o, lang) for o in q["options"]]} for q in t["quiz"]]})
    return out


# ---- settings ---------------------------------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    s = (ws.settings or {}).get("training") or {}
    tutorials = [t for t in s.get("tutorials", DEFAULT_TUTORIALS) if t in BY_ID]
    return {"enabled": bool(s.get("enabled", True)), "tutorials": tutorials, "roles": [r for r in s.get("roles", DEFAULT_ROLES) if r != "owner"],
            "mode": s.get("mode") if s.get("mode") in MODES else "gate", "everyone": bool(s.get("everyone", False)),
            "practice": bool(s.get("practice", True)), "missions": [m for m in s.get("missions", DEFAULT_MISSIONS) if m in MISSION_BY_ID]}


def save_settings(ws: Workspace, ch: dict) -> dict:
    cur = settings_for(ws)
    if "tutorials" in ch:  # keep the library's order
        ch["tutorials"] = [t["id"] for t in TUTORIALS if t["id"] in set(ch["tutorials"])]
    if "roles" in ch:
        ch["roles"] = sorted({r for r in ch["roles"] if r != "owner"})
    if "missions" in ch:
        ch["missions"] = [m["id"] for m in MISSIONS if m["id"] in set(ch["missions"])]
    ws.settings = {**(ws.settings or {}), "training": {**cur, **ch}}
    return settings_for(ws)


def _is_new(member: WorkspaceMember) -> bool:
    return member.created_at is not None and member.created_at >= STARTED


def required_for(ws: Workspace, member: WorkspaceMember, s: dict | None = None) -> bool:
    s = s or settings_for(ws)
    return bool(s["enabled"] and s["tutorials"] and member.role.key in s["roles"] and (s["everyone"] or _is_new(member)))


# ---- progress ---------------------------------------------------------------------------------------------------------

def _rows(ws_id, user_ids=None) -> list[TrainingProgress]:
    q = db.session.query(TrainingProgress).filter(TrainingProgress.workspace_id == ws_id)
    if user_ids is not None:
        q = q.filter(TrainingProgress.user_id.in_(list(user_ids)))
    return q.all()


def _row(ws_id, user_id, tutorial_id) -> TrainingProgress:
    r = db.session.query(TrainingProgress).filter_by(workspace_id=ws_id, user_id=user_id, tutorial_id=tutorial_id).one_or_none()
    if r is None:
        r = TrainingProgress(workspace_id=ws_id, user_id=user_id, tutorial_id=tutorial_id, started_at=utcnow())
        db.session.add(r)
    return r


def missions_for(s: dict, perms, features) -> list[str]:
    """The practice tasks this person gets: the owner's pick, less the ones their role (or the plan) can't do at work."""
    out = []
    for mid in s["missions"]:
        m = MISSION_BY_ID[mid]
        if (m.get("perm") and not has_permission(perms, m["perm"])) or (m.get("feature") and m["feature"] not in features):
            continue
        out.append(mid)
    return out


def _practice_applies(s: dict, rows: dict, assigned: list[str]) -> bool:
    if not s["practice"]:
        return False
    # finished every tutorial before practice tasks existed: they aren't sent back for them
    return not (assigned and all(rows.get(t) and rows[t].completed_at and rows[t].completed_at < PRACTICE_STARTED for t in assigned))


def _events(ws_id, user_ids) -> list[TrainingEvent]:
    return (db.session.query(TrainingEvent).filter(TrainingEvent.workspace_id == ws_id, TrainingEvent.user_id.in_(list(user_ids)))
            .order_by(TrainingEvent.created_at, TrainingEvent.id).all())


def log(ws_id, user_id, kind: str, ref: str | None = None, points: int = 0, data: dict | None = None) -> TrainingEvent:
    """Add one step to someone's timeline. Call with the company's workspace as the tenant."""
    e = TrainingEvent(workspace_id=ws_id, user_id=user_id, kind=kind, ref=ref, points=points, data=data or {}, created_at=utcnow())
    db.session.add(e)
    db.session.flush()
    return e


def level_for(points: int) -> dict:
    i = max(n for n, (at, _) in enumerate(LEVELS) if points >= at)
    nxt = LEVELS[i + 1] if i + 1 < len(LEVELS) else None
    return {"index": i, "name": LEVELS[i][1], "from": LEVELS[i][0], "next": nxt[1] if nxt else None, "next_at": nxt[0] if nxt else None, "count": len(LEVELS)}


def _streak(evs: list[TrainingEvent], tz: str, now: dt.datetime) -> int:
    """Days in a row with any training, ending today (or yesterday, so it isn't lost before today's first step)."""
    from zoneinfo import ZoneInfo

    try:
        zone = ZoneInfo(tz or "Asia/Kolkata")
    except Exception:  # pragma: no cover
        zone = ZoneInfo("Asia/Kolkata")
    days = {e.created_at.astimezone(zone).date() for e in evs}
    day = now.astimezone(zone).date()
    if day not in days:
        day -= dt.timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= dt.timedelta(days=1)
    return n


def _state(ws: Workspace, user: User, member: WorkspaceMember, s: dict, rows: dict, evs: list[TrainingEvent], features) -> dict:
    required = required_for(ws, member, s)
    assigned = s["tutorials"] if required else []
    done = [t for t in assigned if rows.get(t) and rows[t].completed_at]
    missions = missions_for(s, member.role.permissions, features) if (required and _practice_applies(s, rows, assigned)) or (not required and s["practice"]) else []
    missions_done = {e.ref: e.created_at for e in evs if e.kind == "mission_done"}
    left = [m for m in missions if m not in missions_done]
    finished = next((e.created_at for e in evs if e.kind == "finished"), None)
    return {"required": required, "assigned": assigned, "done": done, "missions": missions, "missions_done": missions_done,
            "pending": required and (len(done) < len(assigned) or (bool(missions) and bool(left))), "finished_at": finished,
            "points": sum(e.points for e in evs), "badges": {e.ref: e.created_at for e in evs if e.kind == "badge"}}


def _award(ws: Workspace, user: User, member: WorkspaceMember, s: dict, rows: dict, features, *, finishing: bool = False) -> list[TrainingEvent]:
    """Hand out badges and level-ups that are now earned, and the finish once everything is done. Returns the new timeline steps."""
    out: list[TrainingEvent] = []
    evs = _events(ws.id, [user.id])
    st = _state(ws, user, member, s, rows, evs, features)
    before = level_for(st["points"])["index"]
    if st["required"] and not st["pending"] and not st["finished_at"] and (finishing or not st["missions"]):
        out.append(log(ws.id, user.id, "finished", points=FINISH_POINTS))
        evs.append(out[-1])
        st["finished_at"] = out[-1].created_at
    passed = [e for e in evs if e.kind == "quiz_passed"]
    first = evs[0].created_at if evs else None
    earned = {
        "first_steps": bool(st["missions_done"]),
        "sharp_mind": any((e.data or {}).get("attempts") == 1 for e in passed),
        "hands_on": bool(st["missions"]) and all(m in st["missions_done"] for m in st["missions"]),
        "perfect": bool(st["assigned"]) and all(rows.get(t) and rows[t].attempts == 1 and rows[t].completed_at for t in st["assigned"]),
        "quick": bool(st["finished_at"] and first and st["finished_at"] - first <= dt.timedelta(days=1)),
        "graduate": bool(st["finished_at"]),
    }
    for b in BADGES:
        if earned[b["id"]] and b["id"] not in st["badges"]:
            out.append(log(ws.id, user.id, "badge", b["id"], BADGE_POINTS))
    points = st["points"] + sum(e.points for e in out)
    after = level_for(points)["index"]
    for i in range(before + 1, after + 1):
        out.append(log(ws.id, user.id, "level_up", LEVELS[i][1]))
    return out


def check_missions(ws: Workspace, user: User, member: WorkspaceMember, sandbox: Workspace, features) -> list[TrainingEvent]:
    """Inside the training workspace: notice practice tasks the person has just done there, and put them on the timeline."""
    from app.core.tenant import tenant_scope

    s = settings_for(ws)
    evs = _events(ws.id, [user.id])
    done = {e.ref for e in evs if e.kind == "mission_done"}
    todo = [m for m in missions_for(s, member.role.permissions, features) if m not in done]
    if not todo:
        return []
    meta = (sandbox.settings or {}).get("sandbox") or {}
    since = dt.datetime.fromisoformat(meta["ready_at"]) if meta.get("ready_at") else sandbox.created_at
    statuses, follows = meta.get("statuses") or {}, meta.get("follow_ups") or {}
    sid = sandbox.id
    hits: list[str] = []
    with tenant_scope(sid):
        live = db.session.query(Lead).filter(Lead.workspace_id == sid, Lead.deleted_at.is_(None))

        def any_(q) -> bool:
            return db.session.query(q.exists()).scalar()

        checks = {
            "add_lead": lambda: any_(live.filter(Lead.created_at >= since)),
            "call": lambda: any_(db.session.query(Call).filter(Call.workspace_id == sid, Call.created_at >= since, Call.user_id == user.id)),
            "status": lambda: any(str(l.id) in statuses and statuses[str(l.id)] != l.status for l in live.all()),
            "follow_up": lambda: any(l.next_follow_up_at and (str(l.id) not in follows or follows[str(l.id)] != l.next_follow_up_at.isoformat()) for l in live.all()),
            "whatsapp": lambda: any_(db.session.query(WhatsAppMessage).filter(WhatsAppMessage.workspace_id == sid, WhatsAppMessage.direction == "outbound",
                                                                               WhatsAppMessage.created_at >= since)),
            "hold_flat": lambda: any_(db.session.query(UnitEvent).filter(UnitEvent.workspace_id == sid, UnitEvent.to_status == "on_hold", UnitEvent.created_at >= since))
            or any_(db.session.query(Unit).filter(Unit.workspace_id == sid, Unit.status == "on_hold", Unit.deleted_at.is_(None))),
            "task": lambda: any_(db.session.query(Task).filter(Task.workspace_id == sid, Task.status == "completed", Task.completed_at >= since)),
            "convert": lambda: any_(live.filter(Lead.converted_at >= since)) or any_(db.session.query(Lead).filter(Lead.workspace_id == sid, Lead.converted_at >= since)),
        }
        hits = [m for m in todo if checks[m]()]
    out = [log(ws.id, user.id, "mission_done", m, MISSION_BY_ID[m]["points"]) for m in hits]
    if out:
        out += _award(ws, user, member, s, {r.tutorial_id: r for r in _rows(ws.id, [user.id])}, features)
    return out


def title_of(e: TrainingEvent, lang: str = "en") -> str:
    """The timeline line for one step, in the person's language."""
    name = ""
    if e.kind in ("tutorial_started", "quiz_passed", "quiz_missed") and e.ref in BY_ID:
        name = tr(BY_ID[e.ref]["title"], lang)
    elif e.kind == "mission_done" and e.ref in MISSION_BY_ID:
        name = tr(MISSION_BY_ID[e.ref]["title"], lang)
    elif e.kind == "badge" and e.ref in BADGE_BY_ID:
        name = tr(BADGE_BY_ID[e.ref]["title"], lang)
    elif e.kind == "level_up":
        name = tr(e.ref or "", lang)
    pattern = {
        "workspace_opened": "Training workspace made, with practice data", "workspace_deleted": "Training workspace deleted",
        "tutorial_started": "Started {0}", "quiz_passed": "Passed the questions in {0}", "quiz_missed": "Some answers wrong in {0}, tried again",
        "mission_done": "Practice task done: {0}", "badge": "Badge earned: {0}", "level_up": "New level: {0}", "tour_done": "Took the tour",
        "finished": "Finished the training",
    }.get(e.kind, e.kind)
    return tr(pattern, lang).replace("{0}", name)


def timeline(ws_id, user_id, lang: str = "en") -> list[dict]:
    return [{"id": str(e.id), "kind": e.kind, "ref": e.ref, "title": title_of(e, lang), "points": e.points, "data": e.data or {}, "at": e.created_at}
            for e in reversed(_events(ws_id, [user_id]))]


def mine(ws: Workspace, user: User, member: WorkspaceMember, *, features=None, sandbox_ws: Workspace | None = None, new: list | None = None,
         lang: str = "en") -> dict:
    from app.services import features as feature_service
    from app.services import sandbox

    s = settings_for(ws)
    features = feature_service.workspace_features(ws) if features is None else features
    rows = {r.tutorial_id: r for r in _rows(ws.id, [user.id])}
    evs = _events(ws.id, [user.id])
    st = _state(ws, user, member, s, rows, evs, features)
    required, assigned, pending = st["required"], st["assigned"], st["pending"]
    prefs = user.preferences or {}
    lv = level_for(st["points"])
    box = sandbox_ws if sandbox_ws is not None else (sandbox.find(ws.id, user.id) if (s["practice"] or required) else None)
    steps_total = len(assigned) + len(st["missions"])
    steps_done = len(st["done"]) + sum(1 for m in st["missions"] if m in st["missions_done"])
    return {
        "required": required, "mode": s["mode"], "assigned": assigned, "done": len(st["done"]), "total": len(assigned),
        "pending": pending, "finished_at": st["finished_at"],
        "progress": {k: {"started_at": r.started_at, "completed_at": r.completed_at, "score": r.score, "attempts": r.attempts} for k, r in rows.items()},
        # the tour opens by itself once, for people new to the CRM; someone with training to do gets it inside the first tutorial
        "tour": {"done_at": prefs.get("tour_done_at"), "auto": not prefs.get("tour_done_at") and _is_new(member)
                 and member.role.key != "owner" and not pending},
        "practice": {"on": bool(st["missions"]) or (required and pending and s["practice"]), "inside": sandbox_ws is not None, "workspace": sandbox.info(box),
                     "can_finish": sandbox_ws is not None and (not required or not pending)},
        "missions": [{"id": m, "title": tr(MISSION_BY_ID[m]["title"], lang), "hint": tr(MISSION_BY_ID[m]["hint"], lang), "points": MISSION_BY_ID[m]["points"],
                      "icon": MISSION_BY_ID[m]["icon"], "link": MISSION_BY_ID[m]["link"], "done_at": st["missions_done"].get(m)} for m in st["missions"]],
        "steps": {"done": steps_done, "total": steps_total},
        "game": {"points": st["points"], "level": {**lv, "name": tr(lv["name"], lang), "next": tr(lv["next"], lang) if lv["next"] else None},
                 "streak": _streak(evs, ws.timezone, utcnow()),
                 "badges": [{"id": b["id"], "title": tr(b["title"], lang), "about": tr(b["about"], lang), "icon": b["icon"], "earned_at": st["badges"].get(b["id"])} for b in BADGES]},
        "new": [{"kind": e.kind, "ref": e.ref, "title": title_of(e, lang), "points": e.points} for e in (new or [])],
    }


def start(ws: Workspace, user: User, tutorial_id: str) -> TrainingProgress:
    r = _row(ws.id, user.id, tutorial_id)
    if not db.session.query(TrainingEvent.id).filter_by(workspace_id=ws.id, user_id=user.id, kind="tutorial_started", ref=tutorial_id).first():
        log(ws.id, user.id, "tutorial_started", tutorial_id)
    return r


def check(ws: Workspace, user: User, tutorial_id: str, answers: list[int], lang: str = "en", member: WorkspaceMember | None = None,
          features=None) -> dict:
    """Marks the tutorial done when every answer is right. Wrong ones come back with the reason, to try again."""
    from app.services import features as feature_service

    t = BY_ID[tutorial_id]
    results = [{"correct": i < len(answers) and answers[i] == q["answer"], "why": tr(q["why"], lang)} for i, q in enumerate(t["quiz"])]
    passed = all(r["correct"] for r in results)
    r = _row(ws.id, user.id, tutorial_id)
    r.attempts = (r.attempts or 0) + 1
    new: list[TrainingEvent] = []
    if passed and r.completed_at is None:
        r.completed_at = utcnow()
        r.score = round(100 / r.attempts)  # 100 on the first try
        db.session.flush()
        new.append(log(ws.id, user.id, "quiz_passed", tutorial_id, QUIZ_POINTS.get(r.attempts, 20), {"attempts": r.attempts}))
        if member is not None:
            features = feature_service.workspace_features(ws) if features is None else features
            new += _award(ws, user, member, settings_for(ws), {x.tutorial_id: x for x in _rows(ws.id, [user.id])}, features)
    elif not passed and r.completed_at is None:
        db.session.flush()
        new.append(log(ws.id, user.id, "quiz_missed", tutorial_id, data={"wrong": sum(1 for x in results if not x["correct"])}))
    return {"passed": passed, "results": results, "completed_at": r.completed_at, "new": new}


def finish(ws: Workspace, user: User, member: WorkspaceMember, features) -> list[TrainingEvent]:
    """Called when the person leaves their training workspace for good: the finish (if everything is done) and its badges."""
    return _award(ws, user, member, settings_for(ws), {r.tutorial_id: r for r in _rows(ws.id, [user.id])}, features, finishing=True)


def set_tour(user: User, done: bool) -> None:
    prefs = dict(user.preferences or {})
    if done:
        prefs["tour_done_at"] = utcnow().isoformat()
    else:
        prefs.pop("tour_done_at", None)
    user.preferences = prefs


def team(ws: Workspace) -> list[dict]:
    """Everyone except the owner, with how far they are on the assigned tutorials and practice tasks, their points and level."""
    from app.models import Workspace as W
    from app.services import features as feature_service

    s = settings_for(ws)
    features = feature_service.workspace_features(ws)
    members = (db.session.query(WorkspaceMember).join(Role, Role.id == WorkspaceMember.role_id)
               .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active", Role.key != "owner").all())
    ids = [m.user_id for m in members]
    rows: dict = {}
    for r in _rows(ws.id, ids):
        rows.setdefault(r.user_id, {})[r.tutorial_id] = r
    events: dict = {}
    for e in _events(ws.id, ids) if ids else []:
        events.setdefault(e.user_id, []).append(e)
    nudges = dict(db.session.query(Notification.user_id, db.func.max(Notification.created_at))
                  .filter(Notification.workspace_id == ws.id, Notification.type == "training", Notification.user_id.in_(ids))
                  .group_by(Notification.user_id).all()) if ids else {}
    from app.core.tenant import bypass_scope

    with bypass_scope():
        boxes = {o: (c, a) for o, c, a in db.session.query(W.owner_id, W.created_at, W.last_activity_at).filter(W.sandbox_of == ws.id)} if ids else {}
    now = utcnow()
    out = []
    for m in members:
        mine_rows = rows.get(m.user_id, {})
        evs = events.get(m.user_id, [])
        st = _state(ws, m.user, m, s, mine_rows, evs, features)
        req = st["required"]
        done = [t for t in s["tutorials"] if mine_rows.get(t) and mine_rows[t].completed_at]
        steps_total = len(s["tutorials"]) + len(st["missions"])
        steps_done = len(done) + sum(1 for x in st["missions"] if x in st["missions_done"])
        starts = [r.started_at for r in mine_rows.values() if r.started_at] + [e.created_at for e in evs[:1]]
        status = ("not_required" if not req else "done" if not st["pending"] else "in_progress" if starts else "not_started")
        lv = level_for(st["points"])
        box = boxes.get(m.user_id)
        out.append({
            "user_id": m.user_id, "name": m.user.name, "email": m.user.email, "avatar_url": m.user.avatar_url,
            "role": {"key": m.role.key, "name": m.role.name}, "joined_at": m.created_at, "last_seen_at": m.last_seen_at,
            "required": req, "status": status,
            # why someone isn't asked: training off, their role isn't picked, or they were on the team before training started
            "not_asked": None if req else "off" if not (s["enabled"] and s["tutorials"]) else "role" if m.role.key not in s["roles"] else "existing", "done": len(done), "total": len(s["tutorials"]),
            "missions_done": steps_done - len(done), "missions_total": len(st["missions"]),
            "percent": round(100 * steps_done / steps_total) if steps_total else 0,
            "started_at": min(starts) if starts else None,
            "completed_at": st["finished_at"] or (max(mine_rows[t].completed_at for t in done) if done and not st["pending"] and req else None),
            "tutorials": {t: {"completed_at": r.completed_at, "attempts": r.attempts, "score": r.score} for t, r in mine_rows.items()},
            "points": st["points"], "level": lv["name"], "level_index": lv["index"], "badges": len(st["badges"]), "streak": _streak(evs, ws.timezone, now),
            "practice": {"since": box[0], "last_active_at": box[1]} if box else None,
            "nudged_at": nudges.get(m.user_id),
        })
    order = {"not_started": 0, "in_progress": 1, "done": 2, "not_required": 3}
    out.sort(key=lambda x: (order[x["status"]], -x["percent"], (x["name"] or "").lower()))
    return out


def can_nudge(ws: Workspace, user_id) -> bool:
    last = (db.session.query(db.func.max(Notification.created_at))
            .filter(Notification.workspace_id == ws.id, Notification.type == "training", Notification.user_id == user_id).scalar())
    return last is None or utcnow() - last >= NUDGE_GAP
