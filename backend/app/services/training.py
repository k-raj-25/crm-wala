"""Training: the first-day tour, and the short tutorials the owner gives sales reps.

The library is built from the Help guide (services/help_guide.py): each tutorial is a few guide articles to read, an optional
"try it" walkthrough on the real screens (nothing is saved while one runs, see apps/web/src/components/training/), and a
two or three question check. The owner picks which tutorials count and who must do them; everyone in those roles who joined
after training started has to finish them before using the CRM (or, in remind mode, sees a reminder on every page). Progress is
one row per person and tutorial in `training_progress`. The settings live in `workspaces.settings.training`.
"""
from __future__ import annotations

import datetime as dt

from app.extensions import db
from app.models import Notification, Role, TrainingProgress, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.i18n import tr
from app.services import help_guide

# Accounts made before this were already using the CRM: they don't get the tour on their own, and training is asked of them
# only when the owner says so (`everyone`).
STARTED = dt.datetime(2026, 10, 28, tzinfo=dt.timezone.utc)
MODES = ("gate", "remind")  # gate = finish before using the CRM; remind = a reminder on every page until done
NUDGE_GAP = dt.timedelta(hours=1)


def _q(q: str, options: list[str], answer: int, why: str) -> dict:
    return {"q": q, "options": options, "answer": answer, "why": why}


# Short on purpose: a tutorial should take two or three minutes. `articles` are Help guide ids; `walkthrough` is a key in
# apps/web/src/components/training/flows.ts; `perm` hides a tutorial from people whose role can't do it.
TUTORIALS: list[dict] = [
    {"id": "basics", "title": "Find your way around", "minutes": 2, "icon": "rocket", "walkthrough": "tour",
     "blurb": "The menu, search and the + button: all you need to get anywhere.",
     "articles": ["find-your-way", "roles-overview"],
     "quiz": [
         _q("On a phone, where are Home, Projects, Leads and Daily Plan?", ["In the bar at the bottom", "Only in Settings", "In the bell"], 0,
            "The bar at the bottom of a phone has Home, Projects, Leads and Daily Plan; More has the rest."),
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
            "Set the Follow-up date in Details so it shows in Daily Plan and Do this next."),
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
     "blurb": "Daily Plan, site visits and reminder pop-ups.",
     "articles": ["daily-plan", "site-visit", "reminders"],
     "quiz": [
         _q("Where do you see everything due today?", ["Daily Plan", "Reports", "Settings"], 0,
            "Daily Plan shows today's tasks, follow-ups and overdue items."),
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
     "blurb": "Converting a lead and moving its deal to won.",
     "articles": ["convert-lead", "pipeline"],
     "quiz": [
         _q("How does an interested lead become a client?", ["Open the lead and press Convert to client", "Make a new lead", "Ask the owner to retype it"], 0,
            "Open the lead and press Convert to client; it keeps its full history."),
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
            "mode": s.get("mode") if s.get("mode") in MODES else "gate", "everyone": bool(s.get("everyone", False))}


def save_settings(ws: Workspace, ch: dict) -> dict:
    cur = settings_for(ws)
    if "tutorials" in ch:  # keep the library's order
        ch["tutorials"] = [t["id"] for t in TUTORIALS if t["id"] in set(ch["tutorials"])]
    if "roles" in ch:
        ch["roles"] = sorted({r for r in ch["roles"] if r != "owner"})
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


def mine(ws: Workspace, user: User, member: WorkspaceMember) -> dict:
    s = settings_for(ws)
    rows = {r.tutorial_id: r for r in _rows(ws.id, [user.id])}
    required = required_for(ws, member, s)
    assigned = s["tutorials"] if required else []
    done = [t for t in assigned if rows.get(t) and rows[t].completed_at]
    prefs = user.preferences or {}
    return {
        "required": required, "mode": s["mode"], "assigned": assigned, "done": len(done), "total": len(assigned),
        "pending": required and len(done) < len(assigned),
        "progress": {k: {"started_at": r.started_at, "completed_at": r.completed_at, "score": r.score} for k, r in rows.items()},
        # the tour opens by itself once, for people new to the CRM; someone with training to do gets it inside the first tutorial
        "tour": {"done_at": prefs.get("tour_done_at"), "auto": not prefs.get("tour_done_at") and _is_new(member)
                 and member.role.key != "owner" and not (required and len(done) < len(assigned))},
    }


def start(ws: Workspace, user: User, tutorial_id: str) -> TrainingProgress:
    return _row(ws.id, user.id, tutorial_id)


def check(ws: Workspace, user: User, tutorial_id: str, answers: list[int], lang: str = "en") -> dict:
    """Marks the tutorial done when every answer is right. Wrong ones come back with the reason, to try again."""
    t = BY_ID[tutorial_id]
    results = [{"correct": i < len(answers) and answers[i] == q["answer"], "why": tr(q["why"], lang)} for i, q in enumerate(t["quiz"])]
    passed = all(r["correct"] for r in results)
    r = _row(ws.id, user.id, tutorial_id)
    r.attempts = (r.attempts or 0) + 1
    if passed and r.completed_at is None:
        r.completed_at = utcnow()
        r.score = round(100 / r.attempts)  # 100 on the first try
    return {"passed": passed, "results": results, "completed_at": r.completed_at}


def set_tour(user: User, done: bool) -> None:
    prefs = dict(user.preferences or {})
    if done:
        prefs["tour_done_at"] = utcnow().isoformat()
    else:
        prefs.pop("tour_done_at", None)
    user.preferences = prefs


def team(ws: Workspace) -> list[dict]:
    """Everyone except the owner, with how far they are on the assigned tutorials."""
    s = settings_for(ws)
    members = (db.session.query(WorkspaceMember).join(Role, Role.id == WorkspaceMember.role_id)
               .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active", Role.key != "owner").all())
    ids = [m.user_id for m in members]
    rows: dict = {}
    for r in _rows(ws.id, ids):
        rows.setdefault(r.user_id, {})[r.tutorial_id] = r
    nudges = dict(db.session.query(Notification.user_id, db.func.max(Notification.created_at))
                  .filter(Notification.workspace_id == ws.id, Notification.type == "training", Notification.user_id.in_(ids))
                  .group_by(Notification.user_id).all()) if ids else {}
    out = []
    for m in members:
        mine_rows = rows.get(m.user_id, {})
        req = required_for(ws, m, s)
        done = [t for t in s["tutorials"] if mine_rows.get(t) and mine_rows[t].completed_at]
        starts = [r.started_at for r in mine_rows.values() if r.started_at]
        status = ("not_required" if not req else "done" if len(done) == len(s["tutorials"]) else "in_progress" if starts else "not_started")
        out.append({
            "user_id": m.user_id, "name": m.user.name, "email": m.user.email, "avatar_url": m.user.avatar_url,
            "role": {"key": m.role.key, "name": m.role.name}, "joined_at": m.created_at, "last_seen_at": m.last_seen_at,
            "required": req, "status": status,
            # why someone isn't asked: training off, their role isn't picked, or they were on the team before training started
            "not_asked": None if req else "off" if not (s["enabled"] and s["tutorials"]) else "role" if m.role.key not in s["roles"] else "existing", "done": len(done), "total": len(s["tutorials"]),
            "percent": round(100 * len(done) / len(s["tutorials"])) if s["tutorials"] else 0,
            "started_at": min(starts) if starts else None,
            "completed_at": max(mine_rows[t].completed_at for t in done) if done and len(done) == len(s["tutorials"]) else None,
            "tutorials": {t: {"completed_at": r.completed_at, "attempts": r.attempts, "score": r.score} for t, r in mine_rows.items()},
            "nudged_at": nudges.get(m.user_id),
        })
    order = {"not_started": 0, "in_progress": 1, "done": 2, "not_required": 3}
    out.sort(key=lambda x: (order[x["status"]], -x["percent"], (x["name"] or "").lower()))
    return out


def can_nudge(ws: Workspace, user_id) -> bool:
    last = (db.session.query(db.func.max(Notification.created_at))
            .filter(Notification.workspace_id == ws.id, Notification.type == "training", Notification.user_id == user_id).scalar())
    return last is None or utcnow() - last >= NUDGE_GAP
