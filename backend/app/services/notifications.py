from __future__ import annotations

import uuid
from typing import Iterable

from flask import current_app

from app.extensions import db
from app.models import Notification, User, WorkspaceMember
from app.services import email as email_service, push

NOTIFICATION_TYPES = {
    "new_lead": "New lead", "task_assigned": "Assigned task", "task_completed": "Tasks your team finishes (owner and admins)", "deal_update": "Deal update", "mention": "Mention",
    "meeting_reminder": "Meeting reminder", "automation": "Automation result", "payment_issue": "Payment issue",
    "trial_ending": "Trial ending", "call": "Calls (incoming, missed, handed to you)",
    "client_viewing": "A client opens a page you shared", "shortlist_answered": "A client answers a shortlist you sent", "site_visit_signed": "A client signs a site visit (owner and admins)", "first_call": "Fresh leads not called in time",
    "first_call_report": "Daily first-call misses (managers)", "leave": "Leave requests and decisions",
    "rental_expiry": "Rent agreements ending soon", "rental_escalation": "Undecided rent renewals in your team (managers)", "training": "Training reminders from the owner",
    "team_chat": "Team chat messages (pop-ups and phone alerts)", "team_call": "Team calls (missed calls)", "system": "System notification",
}
# Defaults when a member hasn't customised preferences: in-app on, email only for important ones.
DEFAULT_PREFS = {t: {"in_app": True, "email": t in {"payment_issue", "trial_ending", "mention", "task_assigned", "first_call_report", "rental_expiry", "rental_escalation", "training"}} for t in NOTIFICATION_TYPES}


def prefs_for(member: WorkspaceMember | None, ntype: str) -> dict:
    base = DEFAULT_PREFS.get(ntype, {"in_app": True, "email": False})
    if member is None:
        return base
    return {**base, **(member.notification_prefs or {}).get(ntype, {})}


def notify(workspace_id, user_ids: Iterable, ntype: str, title: str, body: str | None = None, link: str | None = None,
           data: dict | None = None, *, exclude_user_id=None) -> int:
    count = 0
    for uid in {u for u in user_ids if u and u != exclude_user_id}:
        member = db.session.query(WorkspaceMember).filter_by(workspace_id=workspace_id, user_id=uid, status="active").one_or_none()
        if member is None:
            continue
        p = prefs_for(member, ntype)
        if p.get("in_app", True):
            n = Notification(id=uuid.uuid4(), workspace_id=workspace_id, user_id=uid, type=ntype, title=title[:200],
                             body=(body or "")[:500] or None, link=link, data=data or {})
            db.session.add(n)
            # pops up on their phone or computer straight away, even with the CRM closed (sent once this is committed)
            push.queue(uid, {"id": str(n.id), "type": ntype, "title": n.title, "body": n.body, "link": link,
                             "workspace_id": str(workspace_id)})
            count += 1
        if p.get("email"):
            user = db.session.get(User, uid)
            if user:
                html = f"<h1>{title}</h1><p>{body or ''}</p>"
                if link:
                    html += f"<p><a class='btn' href='{current_app.config['WEB_ORIGIN']}{link}'>Open in CRM</a></p>"
                subject, full = title, email_service.LAYOUT.replace("{{ content }}", html)
                email_service.send_raw(user.email, subject, full, workspace_id=workspace_id, template_key=f"notification.{ntype}")
    return count


def workspace_admins(workspace_id) -> list:
    from app.models import Role

    rows = (
        db.session.query(WorkspaceMember.user_id).join(Role, Role.id == WorkspaceMember.role_id)
        .filter(WorkspaceMember.workspace_id == workspace_id, Role.key.in_(("owner", "admin")), WorkspaceMember.status == "active").all()
    )
    return [r[0] for r in rows]
