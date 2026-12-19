"""Client feedback after a site visit.

The moment a sales rep marks a site visit done, a pending feedback record is made for that visit, tied to its client
(lead / contact / deal), project, flat and rep, together with a "Collect feedback" task in the rep's task list.
The rep fills in a short survey (ratings, likes and dislikes, interest, concerns, the client's preferred next step, the
workspace's suggested questions), can add the client's signature or a photo as confirmation, and can book the next
follow-up. Until it is filled in, the rep gets a gentle reminder now and then (`send_reminders`, run by the scheduler).

Where it stands, as shown on site visits and on the Sales Pipeline:
  feedback_pending   - visit done, feedback not filled in yet
  follow_up_required - feedback in, and a follow-up booked from it is still open
  feedback_completed - feedback in, nothing left to chase
The suggested questions live in `Workspace.settings["visit_feedback"]["questions"]`.
"""
from __future__ import annotations

import datetime as dt
import logging

from app.extensions import db
from app.models import TASK_OPEN, Meeting, Task, VisitFeedback, Workspace
from app.models.base import utcnow

log = logging.getLogger(__name__)

STAGES = {"feedback_pending": "Feedback Pending", "follow_up_required": "Follow-up Required", "feedback_completed": "Feedback Completed"}
INTEREST = {"buy": "Wants to buy", "rent": "Wants to rent", "both": "Buy or rent", "undecided": "Undecided", "not_interested": "Not interested"}
NEXT_ACTIONS = {"another_visit": "Another site visit", "call_back": "Call back", "send_details": "Send details / price list",
                "negotiate": "Discuss price", "book": "Ready to book", "think": "Needs time to think", "none": "No next step"}
DEFAULT_QUESTIONS = [
    "How did you find the flat overall?",
    "Did the size and layout suit your family?",
    "How did you like the location and the surroundings?",
    "Does the price fit your budget?",
    "Who else needs to see it before you decide?",
    "When would you like to move in?",
]
FIRST_REMINDER_AFTER = dt.timedelta(hours=2)  # after the visit is marked done
REMIND_EVERY = dt.timedelta(hours=24)
MAX_REMINDERS = 5  # gentle: stop nagging after this many


# ---- the checklist ---------------------------------------------------------------------------

def questions(ws: Workspace) -> list[str]:
    saved = ((ws.settings or {}).get("visit_feedback") or {}).get("questions")
    return list(saved) if isinstance(saved, list) else list(DEFAULT_QUESTIONS)


def save_questions(ws: Workspace, items: list[str]) -> list[str]:
    clean = [q.strip()[:300] for q in items if q and q.strip()][:30]
    ws.settings = {**(ws.settings or {}), "visit_feedback": {**((ws.settings or {}).get("visit_feedback") or {}), "questions": clean}}
    return clean


# ---- status ----------------------------------------------------------------------------------

def stage(fb: VisitFeedback, open_tasks: set | None = None) -> str:
    if fb.status != "completed":
        return "feedback_pending"
    if fb.follow_up_task_id:
        is_open = (fb.follow_up_task_id in open_tasks) if open_tasks is not None else bool(
            db.session.query(Task.id).filter(Task.id == fb.follow_up_task_id, Task.status.in_(TASK_OPEN), Task.deleted_at.is_(None)).first())
        if is_open:
            return "follow_up_required"
    return "feedback_completed"


def open_follow_ups(rows: list[VisitFeedback]) -> set:
    ids = {r.follow_up_task_id for r in rows if r.follow_up_task_id}
    if not ids:
        return set()
    return {t for (t,) in db.session.query(Task.id).filter(Task.id.in_(ids), Task.status.in_(TASK_OPEN), Task.deleted_at.is_(None))}


def summary(rows: list[VisitFeedback]) -> dict:
    """{meeting_id: {"id", "status", "stage", "label"}} for showing a badge on each visit."""
    live = open_follow_ups(rows)
    out = {}
    for r in rows:
        s = stage(r, live)
        out[r.meeting_id] = {"id": str(r.id), "status": r.status, "stage": s, "label": STAGES[s], "rating": r.rating}
    return out


def latest_stage_by(field: str, ids: set) -> dict:
    """The newest visit's feedback stage per lead, client or deal id (`field` = "lead_id" | "contact_id" | "deal_id")."""
    if not ids:
        return {}
    col = getattr(VisitFeedback, field)
    rows = db.session.query(VisitFeedback).filter(col.in_(ids)).order_by(VisitFeedback.created_at.desc()).all()
    live = open_follow_ups(rows)
    out: dict = {}
    for r in rows:
        k = getattr(r, field)
        if k not in out:
            s = stage(r, live)
            out[k] = {"stage": s, "label": STAGES[s], "feedback_id": str(r.id)}
    return out


# ---- the trigger -----------------------------------------------------------------------------

def on_visit_completed(m: Meeting) -> VisitFeedback | None:
    """Called when a site visit becomes completed. Makes the pending feedback and the rep's task (only once per visit)."""
    if m.kind != "site_visit":
        return None
    fb = db.session.query(VisitFeedback).filter_by(meeting_id=m.id).one_or_none()
    if fb is not None:
        return fb
    now = utcnow()
    task = Task(workspace_id=m.workspace_id, title=f"Collect client feedback: {m.title}"[:240], kind="task", priority="high",
                description="Fill in the short feedback survey for this site visit (Site visits tab → Give feedback).",
                assignee_id=m.organizer_id, created_by=m.organizer_id, due_at=now + FIRST_REMINDER_AFTER, unit_id=m.unit_id,
                lead_id=m.lead_id, contact_id=m.contact_id, company_id=m.company_id, deal_id=m.deal_id, link="/app/visit-feedback")
    db.session.add(task)
    db.session.flush()
    fb = VisitFeedback(workspace_id=m.workspace_id, meeting_id=m.id, lead_id=m.lead_id, contact_id=m.contact_id, company_id=m.company_id,
                       deal_id=m.deal_id, project_id=m.project_id, unit_id=m.unit_id, rep_id=m.organizer_id, task_id=task.id, status="pending")
    db.session.add(fb)
    db.session.flush()
    return fb


# ---- filling it in ---------------------------------------------------------------------------

def submit(fb: VisitFeedback, data: dict, user_id) -> VisitFeedback:
    """Save the survey. Closes the "collect feedback" task and books the follow-up, if a date was given."""
    from app.services import activities

    first = fb.status != "completed"
    for k in ("rating", "property_rating", "location_rating", "liked", "disliked", "interest", "concerns", "next_action", "answers",
              "confirmation_file_id", "confirmation_kind"):
        if k in data:
            setattr(fb, k, data[k])
    now = utcnow()
    fb.status = "completed"
    if first:
        fb.completed_at, fb.completed_by = now, user_id
    if fb.task_id:
        t = db.session.get(Task, fb.task_id)
        if t is not None and t.status in TASK_OPEN:
            t.status, t.completed_at = "completed", now
    if data.get("follow_up_at") and data["follow_up_at"] != fb.follow_up_at:
        schedule_follow_up(fb, data["follow_up_at"], data.get("follow_up_note"))
    m = db.session.get(Meeting, fb.meeting_id)
    if first:
        bits = [f"Rating {fb.rating}/5" if fb.rating else None, INTEREST.get(fb.interest or ""), NEXT_ACTIONS.get(fb.next_action or "")]
        activities.log_activity("meeting", f"Visit feedback: {m.title if m else 'site visit'}", body=" · ".join(b for b in bits if b) or None,
                                lead_id=fb.lead_id, contact_id=fb.contact_id, company_id=fb.company_id, deal_id=fb.deal_id,
                                data={"meeting_id": str(fb.meeting_id), "visit_feedback_id": str(fb.id)})
    return fb


def schedule_follow_up(fb: VisitFeedback, when: dt.datetime, note: str | None = None) -> Task:
    m = db.session.get(Meeting, fb.meeting_id)
    t = db.session.get(Task, fb.follow_up_task_id) if fb.follow_up_task_id else None
    if t is None or t.status not in TASK_OPEN:
        nxt = NEXT_ACTIONS.get(fb.next_action or "")
        t = Task(workspace_id=fb.workspace_id, title=f"Follow up after site visit{f': {nxt}' if nxt and fb.next_action != 'none' else ''}"[:240],
                 kind="follow_up", priority="medium", assignee_id=fb.rep_id, created_by=fb.rep_id, unit_id=fb.unit_id,
                 lead_id=fb.lead_id, contact_id=fb.contact_id, company_id=fb.company_id, deal_id=fb.deal_id)
        db.session.add(t)
    t.due_at = when
    t.description = (note or "").strip()[:5000] or (f"From the feedback on {m.title}" if m else None)
    db.session.flush()
    fb.follow_up_at, fb.follow_up_task_id = when, t.id
    return t


# ---- gentle reminders ------------------------------------------------------------------------

def due_reminder(fb: VisitFeedback, now: dt.datetime) -> bool:
    if fb.status != "pending" or not fb.rep_id or len(fb.reminders or []) >= MAX_REMINDERS:
        return False
    if fb.last_reminder_at is None:
        return now - fb.created_at >= FIRST_REMINDER_AFTER
    return now - fb.last_reminder_at >= REMIND_EVERY


def remind(fb: VisitFeedback, now: dt.datetime) -> None:
    from app.services import notifications

    m = db.session.get(Meeting, fb.meeting_id)
    n = len(fb.reminders or []) + 1
    notifications.notify(fb.workspace_id, [fb.rep_id], "meeting_reminder", "Client feedback still to fill in",
                         f"A quick 1-minute survey for {m.title if m else 'your site visit'}." + (" Gentle nudge #%d." % n if n > 1 else ""),
                         link=f"/app/visit-feedback?open={fb.id}", data={"visit_feedback_id": str(fb.id)})
    fb.reminders = [*(fb.reminders or []), {"at": now.isoformat()}]
    fb.last_reminder_at = now


def send_reminders(now: dt.datetime | None = None) -> dict:
    """The scheduler job: remind reps of feedback they still owe, across every workspace."""
    from app.core.tenant import tenant_scope

    now = now or utcnow()
    from app.services.features import only_with

    ids = only_with({w for (w,) in db.session.query(VisitFeedback.workspace_id).filter(VisitFeedback.status == "pending").distinct()}, "map")
    sent = failed = 0
    for wid in ids:
        try:
            with tenant_scope(wid):
                for fb in db.session.query(VisitFeedback).filter(VisitFeedback.workspace_id == wid, VisitFeedback.status == "pending"):
                    if due_reminder(fb, now):
                        remind(fb, now)
                        sent += 1
                db.session.commit()
        except Exception:  # one workspace must never stop the others
            db.session.rollback()
            failed += 1
            log.exception("visit feedback reminders failed for workspace %s", wid)
    return {"workspaces": len(ids), "sent": sent, "failed": failed}
