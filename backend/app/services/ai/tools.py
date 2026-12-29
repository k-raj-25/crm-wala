"""CRM query tools exposed to the assistant.

Security: every tool reads `g.workspace` / `g.user` itself. The model can NEVER choose a workspace, and each tool
checks the caller's read permission, so the assistant sees exactly what the signed-in user could see.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Callable

from flask import g
from sqlalchemy import func, or_

from app.core import search_expr
from app.core.permissions import has_permission
from app.extensions import db
from app.models import TASK_OPEN, Company, Contact, Deal, Lead, Task, User, WorkspaceMember
from app.services import lead_visibility
from app.models.base import utcnow
from app.services import reporting


def _can(p: str) -> bool:
    return has_permission(g.permissions, p)


def _deal_row(d: Deal) -> dict:
    return {"id": str(d.id), "name": d.name, "company": d.company.name if d.company else None, "value": float(d.value), "currency": d.currency, "stage": d.stage.name, "probability": d.probability,
            "expected_close": d.expected_close_date.isoformat() if d.expected_close_date else None, "days_since_activity": (utcnow() - d.last_activity_at).days if d.last_activity_at else None,
            "url": f"/app/deals/{d.id}"}


def _lead_row(l: Lead) -> dict:
    return {"id": str(l.id), "name": l.name, "company": l.company_name, "status": l.status, "score": l.score, "source": l.source,
            "days_since_contact": (utcnow() - l.last_contacted_at).days if l.last_contacted_at else None, "url": f"/app/leads/{l.id}"}


def list_deals(status: str = "open", closing: str | None = None, sort: str = "value", min_value: float | None = None, stale_days: int | None = None, limit: int = 8) -> dict:
    if not _can("deals.read"):
        return {"error": "You don't have permission to view deals."}
    q = db.session.query(Deal).filter(Deal.workspace_id == g.workspace.id, Deal.deleted_at.is_(None))
    if status in ("open", "won", "lost"):
        q = q.filter(Deal.status == status)
    today = utcnow().date()
    if closing == "this_month":
        start = today.replace(day=1)
        end = (start + dt.timedelta(days=32)).replace(day=1)
        q = q.filter(Deal.expected_close_date >= start, Deal.expected_close_date < end)
    elif closing == "next_30_days":
        q = q.filter(Deal.expected_close_date >= today, Deal.expected_close_date <= today + dt.timedelta(days=30))
    if min_value:
        q = q.filter(Deal.value >= min_value)
    if stale_days:
        q = q.filter(or_(Deal.last_activity_at < utcnow() - dt.timedelta(days=stale_days), Deal.last_activity_at.is_(None)))
    order = {"value": Deal.value.desc(), "probability": (Deal.probability * Deal.value).desc(), "close_date": Deal.expected_close_date.asc()}.get(sort, Deal.value.desc())
    rows = q.order_by(order).limit(min(limit, 20)).all()
    total = db.session.query(func.coalesce(func.sum(Deal.value), 0), func.count()).filter(Deal.id.in_([r.id for r in rows])).one() if rows else (0, 0)
    return {"deals": [_deal_row(r) for r in rows], "total_value": float(total[0]), "count": total[1]}


def list_leads(status: str | None = None, stale_days: int | None = None, min_score: int | None = None, source: str | None = None, limit: int = 8) -> dict:
    if not _can("leads.read"):
        return {"error": "You don't have permission to view leads."}
    q = db.session.query(Lead).filter(Lead.workspace_id == g.workspace.id, Lead.deleted_at.is_(None), *lead_visibility.filters())
    if status:
        q = q.filter(Lead.status == status)
    else:
        q = q.filter(Lead.status.in_(("new", "contacted", "qualified")))
    if stale_days:
        q = q.filter(or_(Lead.last_contacted_at.is_(None), Lead.last_contacted_at < utcnow() - dt.timedelta(days=stale_days)))
    if min_score:
        q = q.filter(Lead.score >= min_score)
    if source:
        q = q.filter(Lead.source == source)
    total = q.count()
    rows = q.order_by(Lead.score.desc(), Lead.created_at.desc()).limit(min(limit, 20)).all()
    return {"leads": [_lead_row(r) for r in rows], "total": total}


def list_tasks(view: str = "today", mine: bool = True, limit: int = 10) -> dict:
    if not _can("tasks.read"):
        return {"error": "You don't have permission to view tasks."}
    now = utcnow()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    q = lead_visibility.apply_to_lead_id(db.session.query(Task).filter(Task.workspace_id == g.workspace.id, Task.deleted_at.is_(None), Task.status.in_(TASK_OPEN)), Task.lead_id)
    if mine:
        q = q.filter(Task.assignee_id == g.user.id)
    if view == "today":
        q = q.filter(Task.due_at >= start, Task.due_at < start + dt.timedelta(days=1))
    elif view == "overdue":
        q = q.filter(Task.due_at < start)
    elif view == "upcoming":
        q = q.filter(Task.due_at >= start + dt.timedelta(days=1))
    rows = q.order_by(Task.due_at).limit(limit).all()
    return {"tasks": [{"id": str(t.id), "title": t.title, "due_at": t.due_at.isoformat() if t.due_at else None, "priority": t.priority, "url": "/app/tasks"} for t in rows]}


def pipeline_summary() -> dict:
    if not _can("deals.read"):
        return {"error": "You don't have permission to view deals."}
    stages = reporting.pipeline_by_stage(g.workspace.id)
    return {"stages": stages, "open_value": sum(s["value"] for s in stages), "weighted_value": sum(s["weighted"] for s in stages), "open_deals": sum(s["deals"] for s in stages)}


def team_performance(days: int = 90) -> dict:
    if not _can("reports.read"):
        return {"error": "You don't have permission to view reports."}
    end = utcnow()
    r = reporting.run_report("team_performance", end - dt.timedelta(days=days), end)
    return {"days": days, "reps": [{k: row[k] for k in ("rep", "deals_won", "deals_lost", "win_rate", "revenue", "open_deals", "new_leads", "leads_converted")} for row in r["rows"]]}


def revenue_trend(days: int = 90) -> dict:
    if not _can("reports.read"):
        return {"error": "You don't have permission to view reports."}
    end = utcnow()
    start = end - dt.timedelta(days=days)
    m = reporting.headline_metrics(g.workspace.id, start, end)
    return {"days": days, "revenue": m["revenue"], "deals_won": m["deals_won"], "deals_lost": m["deals_lost"], "conversion_rate": m["conversion_rate"], "new_leads": m["new_leads"],
            "pipeline_value": m["pipeline_value"]}


def search_crm(query: str, limit: int = 5) -> dict:
    like = f"%{query.replace('%', '')[:80]}%"
    out: dict[str, list] = {}
    ws = g.workspace.id
    if _can("contacts.read"):
        out["contacts"] = [{"id": str(r.id), "name": r.name, "company": r.company.name if r.company else None, "url": f"/app/contacts/{r.id}"} for r in
                           db.session.query(Contact).filter(Contact.workspace_id == ws, Contact.deleted_at.is_(None), search_expr.CONTACTS.ilike(like)).limit(limit)]
    if _can("leads.read"):
        out["leads"] = [{"id": str(r.id), "name": r.name, "company": r.company_name, "url": f"/app/leads/{r.id}"} for r in
                        db.session.query(Lead).filter(Lead.workspace_id == ws, Lead.deleted_at.is_(None), *lead_visibility.filters(), search_expr.LEADS.ilike(like)).limit(limit)]
    if _can("companies.read"):
        out["companies"] = [{"id": str(r.id), "name": r.name, "url": f"/app/companies/{r.id}"} for r in
                            db.session.query(Company).filter(Company.workspace_id == ws, Company.deleted_at.is_(None), search_expr.COMPANIES.ilike(like)).limit(limit)]
    if _can("deals.read"):
        out["deals"] = [{"id": str(r.id), "name": r.name, "stage": r.stage.name, "value": float(r.value), "url": f"/app/deals/{r.id}"} for r in
                        db.session.query(Deal).filter(Deal.workspace_id == ws, Deal.deleted_at.is_(None), search_expr.DEALS.ilike(like)).limit(limit)]
    return {k: v for k, v in out.items() if v}


def record_context(entity: str, ident: str) -> dict:
    """Rich context about one record for summaries / drafts."""
    from app.models import Activity, Note

    model = {"lead": Lead, "contact": Contact, "company": Company, "deal": Deal}.get(entity)
    if model is None or not _can(f"{entity}s.read" if entity != "company" else "companies.read"):
        return {"error": "Not available"}
    try:
        rid = uuid.UUID(ident)
    except ValueError:
        return {"error": "Invalid id"}
    rec = db.session.query(model).filter(model.id == rid, model.workspace_id == g.workspace.id, model.deleted_at.is_(None)).first()
    if rec is None or (entity == "lead" and not lead_visibility.can_see(rec)):
        return {"error": "Record not found"}
    col = getattr(Activity, f"{entity}_id")
    acts = db.session.query(Activity).filter(Activity.workspace_id == g.workspace.id, col == rid).order_by(Activity.occurred_at.desc()).limit(12).all()
    notes = db.session.query(Note).filter(Note.workspace_id == g.workspace.id, Note.deleted_at.is_(None), getattr(Note, f"{entity}_id") == rid).order_by(Note.created_at.desc()).limit(5).all()
    base: dict[str, Any] = {"entity": entity, "id": str(rid), "name": getattr(rec, "name", None)}
    if entity == "deal":
        lead = db.session.get(Lead, rec.lead_id) if rec.lead_id else None
        base.update(_deal_row(rec), lead=lead.name if lead and lead_visibility.can_see(lead) else None, status=rec.status, priority=rec.priority, description=rec.description)
    elif entity == "lead":
        from app.services import inventory

        units, projects = inventory.labels_for({rec.unit_id}, {rec.project_id})
        deals = db.session.query(Deal).filter(Deal.lead_id == rid, Deal.deleted_at.is_(None)).all() if _can("deals.read") else []
        base.update(_lead_row(rec), email=rec.email, phone=rec.phone, job_title=rec.job_title, description=rec.description,
                    next_follow_up=rec.next_follow_up_at.isoformat() if rec.next_follow_up_at else None, score_reasons=rec.score_reasons, intent=rec.intent,
                    property_type=rec.property_type, bhk=rec.bhk, budget_min=float(rec.budget_min) if rec.budget_min is not None else None,
                    budget_max=float(rec.budget_max) if rec.budget_max is not None else None, preferred_areas=rec.locations, tags=rec.tags,
                    project=projects.get(rec.project_id), flat=units.get(rec.unit_id), owner=(db.session.get(User, rec.owner_id).name if rec.owner_id else None),
                    deals=[{"name": d.name, "value": float(d.value), "status": d.status} for d in deals])
    elif entity == "contact":
        base.update(email=rec.email, job_title=rec.job_title, company=rec.company.name if rec.company else None, description=rec.description)
    else:
        deals = db.session.query(Deal).filter(Deal.company_id == rid, Deal.deleted_at.is_(None)).all() if _can("deals.read") else []
        base.update(industry=rec.industry, size=rec.size, deals=[{"name": d.name, "value": float(d.value), "status": d.status} for d in deals])
    base["recent_activity"] = [{"type": a.type, "title": a.title, "when": a.occurred_at.isoformat()} for a in acts]
    base["notes"] = [n.body[:400] for n in notes]
    return base


READ_SPECS: list[dict] = [
    {"name": "list_deals", "description": "List deals. Use for questions about pipeline, likely-to-close, highest-value, stalled or lost/won deals.",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["open", "won", "lost", "any"]}, "closing": {"type": "string", "enum": ["this_month", "next_30_days"]},
                                                      "sort": {"type": "string", "enum": ["value", "probability", "close_date"]}, "min_value": {"type": "number"}, "stale_days": {"type": "integer"}, "limit": {"type": "integer"}}}},
    {"name": "list_leads", "description": "List open leads, optionally those not contacted for N days or with a minimum score.",
     "input_schema": {"type": "object", "properties": {"status": {"type": "string"}, "stale_days": {"type": "integer"}, "min_score": {"type": "integer"}, "source": {"type": "string"}, "limit": {"type": "integer"}}}},
    {"name": "list_tasks", "description": "List the user's open tasks.", "input_schema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["today", "overdue", "upcoming", "all"]}, "mine": {"type": "boolean"}}}},
    {"name": "pipeline_summary", "description": "Open pipeline value and weighted value by stage.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "team_performance", "description": "Per-salesperson wins, revenue, win rate and lead conversion.", "input_schema": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    {"name": "revenue_trend", "description": "Revenue, wins/losses, conversion and new leads for the last N days.", "input_schema": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    {"name": "search_crm", "description": "Find leads (clients are leads whose status is Client), flat owners, companies and deals by name or email.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "record_context", "description": "Full context (details, recent activity, notes) for one record.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string", "enum": ["lead", "contact", "company", "deal"]}, "ident": {"type": "string"}}, "required": ["entity", "ident"]}},
]

TOOLS: dict[str, Callable[..., dict]] = {
    "list_deals": list_deals, "list_leads": list_leads, "list_tasks": list_tasks, "pipeline_summary": pipeline_summary, "team_performance": team_performance,
    "revenue_trend": revenue_trend, "search_crm": search_crm, "record_context": record_context,
}




# ---- real-estate read tools ---------------------------------------------------------------------------------------------

def find_flats(project: str | None = None, bhk: str | None = None, status: str | None = None, max_price: float | None = None, min_price: float | None = None,
               for_rent: bool | None = None, facing: str | None = None, limit: int = 10) -> dict:
    if not _can("units.read"):
        return {"error": "You don't have permission to view flats."}
    from app.models import Project, Unit
    from app.services import inventory
    from app.services.ai import extract

    q = db.session.query(Unit).filter(Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None))
    if project:
        q = q.join(Project, Project.id == Unit.project_id).filter(Project.name.ilike(f"%{project}%"))
    if bhk:
        q = q.filter(Unit.bhk == (extract.bhk(bhk) or bhk))
    q = q.filter(Unit.status == status) if status else q.filter(Unit.status.in_(inventory.AVAILABLE))
    price = Unit.monthly_rent if for_rent else Unit.sale_price
    if max_price:
        q = q.filter(price <= max_price)
    if min_price:
        q = q.filter(price >= min_price)
    if facing:
        q = q.filter(Unit.facing.ilike(f"%{facing}%"))
    total = q.count()
    rows = q.order_by(price.asc().nullslast()).limit(min(limit, 25)).all()
    labels, _ = inventory.labels_for({u.id for u in rows}, set())
    return {"total": total, "units": [{"id": str(u.id), "label": labels.get(u.id, u.name), "bhk": u.bhk, "area_sqft": float(u.area_sqft) if u.area_sqft else None, "floor": u.floor,
                                       "facing": u.facing, "status": u.status, "sale_price": float(u.sale_price) if u.sale_price else None,
                                       "monthly_rent": float(u.monthly_rent) if u.monthly_rent else None,
                                       "url": f"/app/projects/{u.project_id}?tower={u.tower_id}&unit={u.id}"} for u in rows]}


def list_projects() -> dict:
    if not _can("projects.read"):
        return {"error": "You don't have permission to view projects."}
    from app.models import Project, Unit
    from app.services import inventory

    ps = db.session.query(Project).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)).order_by(Project.name).limit(40).all()
    counts = inventory.counts_by(Unit.project_id, [p.id for p in ps])
    return {"projects": [{"id": str(p.id), "name": p.name, "city": p.city, "locality": p.locality, "stage": p.stage, "possession": p.possession_date.isoformat() if p.possession_date else None,
                          **inventory.summarize(counts.get(p.id, {})), "url": f"/app/projects/{p.id}"} for p in ps]}


def list_site_visits(view: str = "upcoming", mine: bool = False, limit: int = 15) -> dict:
    if not _can("meetings.read"):
        return {"error": "You don't have permission to view site visits."}
    from app.models import Meeting, Project

    now = utcnow()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    q = lead_visibility.apply_to_lead_id(db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None), Meeting.kind == "site_visit"), Meeting.lead_id)
    if mine:
        q = q.filter(Meeting.organizer_id == g.user.id)
    if view == "today":
        q = q.filter(Meeting.starts_at >= start, Meeting.starts_at < start + dt.timedelta(days=1))
    elif view == "past_7_days":
        q = q.filter(Meeting.starts_at >= now - dt.timedelta(days=7), Meeting.starts_at < now)
    else:
        q = q.filter(Meeting.starts_at >= now)
    rows = q.order_by(Meeting.starts_at).limit(limit).all()
    names = {p.id: p.name for p in db.session.query(Project).filter(Project.id.in_({m.project_id for m in rows if m.project_id}))} if rows else {}
    return {"visits": [{"id": str(m.id), "title": m.title, "starts_at": m.starts_at.isoformat(), "status": m.status, "project": names.get(m.project_id), "location": m.location,
                        "lead_url": f"/app/leads/{m.lead_id}" if m.lead_id else None, "url": f"/app/leads/{m.lead_id}" if m.lead_id else "/app/calendar"} for m in rows]}


def list_calls(days: int = 7, mine: bool = False, outcome: str | None = None, limit: int = 10) -> dict:
    """Recent phone calls, only for leads this person may see. The numbers themselves are never returned."""
    if not _can("meetings.read"):
        return {"error": "You don't have permission to view calls."}
    from app.models import Call

    since = utcnow() - dt.timedelta(days=max(1, min(int(days or 7), 90)))
    when = func.coalesce(Call.occurred_at, Call.created_at)
    q = lead_visibility.apply_to_lead_id(db.session.query(Call).filter(Call.workspace_id == g.workspace.id, Call.deleted_at.is_(None), when >= since), Call.lead_id)
    if mine:
        q = q.filter(Call.user_id == g.user.id)
    if outcome:
        q = q.filter(Call.outcome == outcome)
    total = q.count()
    rows = q.order_by(when.desc()).limit(min(int(limit or 10), 25)).all()
    leads = {l.id: l.name for l in db.session.query(Lead).filter(Lead.id.in_({c.lead_id for c in rows if c.lead_id}))} if rows else {}
    users = {u.id: u.name for u in db.session.query(User).filter(User.id.in_({c.user_id for c in rows if c.user_id}))} if rows else {}
    return {"total": total, "days": days, "calls": [{"id": str(c.id), "lead": leads.get(c.lead_id), "by": users.get(c.user_id), "direction": c.direction, "status": c.status, "outcome": c.outcome,
                                                     "when": (c.occurred_at or c.created_at).isoformat(), "minutes": round(c.duration_seconds / 60, 1) if c.duration_seconds else None,
                                                     "notes": (c.notes or "")[:200] or None, "url": f"/app/leads/{c.lead_id}" if c.lead_id else None} for c in rows]}


def recent_activity(days: int = 1, mine: bool = False, limit: int = 15) -> dict:
    """What happened lately across the CRM (the same timeline the Activity page shows), narrowed to leads this person may see."""
    if not _can("activities.read"):
        return {"error": "You don't have permission to view activity."}
    from app.models import Activity

    since = utcnow() - dt.timedelta(days=max(1, min(int(days or 1), 30)))
    q = lead_visibility.apply_to_lead_id(db.session.query(Activity).filter(Activity.workspace_id == g.workspace.id, Activity.occurred_at >= since), Activity.lead_id)
    if mine:
        q = q.filter(Activity.user_id == g.user.id)
    rows = q.order_by(Activity.occurred_at.desc()).limit(min(int(limit or 15), 30)).all()
    users = {u.id: u.name for u in db.session.query(User).filter(User.id.in_({a.user_id for a in rows if a.user_id}))} if rows else {}
    link = lambda a: f"/app/leads/{a.lead_id}" if a.lead_id else f"/app/deals/{a.deal_id}" if a.deal_id else f"/app/contacts/{a.contact_id}" if a.contact_id else None  # noqa: E731
    return {"days": days, "events": [{"type": a.type, "title": a.title, "by": users.get(a.user_id), "when": a.occurred_at.isoformat(), "url": link(a)} for a in rows]}


def run_report(report: str, days: int = 90) -> dict:
    if not _can("reports.read"):
        return {"error": "You don't have permission to view reports."}
    if report not in reporting.REPORT_TYPES:
        return {"error": "Unknown report. Options: " + ", ".join(reporting.REPORT_TYPES)}
    end = utcnow()
    r = reporting.run_report(report, end - dt.timedelta(days=max(1, min(days, 730))), end)
    out = {"title": r["title"], "days": days, "summary": r.get("summary"), "rows": (r.get("rows") or [])[:30]}
    if r.get("breakdown"):
        out["breakdown"] = r["breakdown"]
        rows = r["breakdown"]["rows"][:12]
        if rows:
            out["chart"] = {"type": "bar", "title": r["breakdown"]["title"], "x": "label", "series": [{"key": "value", "label": r["breakdown"]["title"]}], "data": rows,
                            "format": rows[0].get("format")}
    elif r.get("chart") and r.get("rows"):
        c = r["chart"]
        out["chart"] = {"type": c.get("type", "bar"), "title": r["title"], "x": c.get("x"), "series": c.get("series"), "data": r["rows"][:24]}
    return out


def list_team() -> dict:
    rows = db.session.query(User.id, User.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id).filter(
        WorkspaceMember.workspace_id == g.workspace.id, WorkspaceMember.status == "active").order_by(User.name).all()
    return {"members": [{"id": str(i), "name": n} for i, n in rows], "you": g.user.name}


def my_attendance() -> dict:
    """The user's own attendance today, this month's totals, leave left this year and their recent leave requests."""
    from app.models import LeaveRequest
    from app.services import attendance as att

    cfg = att.settings_for(g.workspace)
    if not cfg["enabled"]:
        return {"error": "Attendance is turned off for this company."}
    t = att.today(g.workspace)
    start, end = att.month_bounds(None, g.workspace)
    month = att.person_month(g.workspace, g.member, start, min(end, t))
    rows = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id, LeaveRequest.user_id == g.user.id) \
        .order_by(LeaveRequest.start_date.desc()).limit(10).all()
    leave = att.leave_rows(rows, None, g.user.id)
    return {"today": att.today_for(g.workspace, g.member), "month": month.get("summary"), "office_hours": f"{cfg['start_time']} to {cfg['end_time']}",
            "balances": att.balances(g.workspace, g.user.id, t.year),
            "leave": [{**{k: r[k] for k in ("id", "label", "start_date", "end_date", "half_day", "days", "status", "reason", "decision_note")}, "url": "/app/attendance"} for r in leave]}


def team_attendance(date: str | None = None) -> dict:
    """Managers and the owner: who is in, late, absent or on leave on a day, and leave requests waiting for them."""
    from app.models import LeaveRequest
    from app.services import attendance as att

    if not att.settings_for(g.workspace)["enabled"]:
        return {"error": "Attendance is turned off for this company."}
    scope = att.scope_for(g.member, g.permissions)
    if scope is not None and not scope:
        return {"error": "Only managers and the owner can see the team's attendance."}
    try:
        d = dt.date.fromisoformat(date) if date else att.today(g.workspace)
    except ValueError:
        d = att.today(g.workspace)
    day = att.team_day(g.workspace, scope, d)
    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id, LeaveRequest.status == "pending", LeaveRequest.user_id != g.user.id)
    if scope is not None:
        q = q.filter(LeaveRequest.user_id.in_(scope))
    pending = att.leave_rows(q.order_by(LeaveRequest.start_date).limit(20).all(), scope, g.user.id)
    return {"date": day["date"], "counts": day["counts"], "holiday": day["holiday"],
            "people": [{"name": p["name"], "status": p["status"], "late": p["late"], "check_in_at": p["check_in_at"], "check_out_at": p["check_out_at"],
                        "mode": p["mode"], "url": "/app/attendance"} for p in day["people"]],
            "pending_leave": [{**{k: r[k] for k in ("id", "user_name", "label", "start_date", "end_date", "half_day", "days", "reason")}, "url": "/app/attendance"} for r in pending]}


def list_rentals(view: str = "expiring", search: str | None = None, limit: int = 15) -> dict:
    """Rent agreements: expiring soon (default), all, renewed or not_renewing; only the ones this person may see."""
    if not _can("units.read"):
        return {"error": "You don't have permission to view rent agreements."}
    from app.models import RentalAgreement
    from app.services import rentals as svc

    on = svc.today(g.workspace)
    cfg = svc.settings_for(g.workspace)
    window = on + dt.timedelta(days=max(cfg["days"] + [cfg["escalate_days"], 30]))
    q = svc.visible(db.session.query(RentalAgreement).filter(RentalAgreement.workspace_id == g.workspace.id, RentalAgreement.deleted_at.is_(None)),
                    svc.scope(g.member, g.permissions), g.user.id)
    if search:
        like = f"%{search.strip()[:80]}%"
        q = q.filter(RentalAgreement.tenant_name.ilike(like) | RentalAgreement.property_label.ilike(like) | RentalAgreement.landlord_name.ilike(like))
    if view == "expiring":
        q = q.filter(RentalAgreement.renewal_status == "pending", RentalAgreement.end_date <= window).order_by(RentalAgreement.end_date)
    elif view in ("renewed", "not_renewing"):
        q = q.filter(RentalAgreement.renewal_status == view).order_by(RentalAgreement.end_date.desc())
    else:
        q = q.order_by(RentalAgreement.end_date)
    total = q.count()
    rows = svc.rows(q.limit(min(int(limit or 15), 40)).all(), g.workspace)
    keep = ("id", "tenant_name", "property_label", "monthly_rent", "deposit", "start_date", "end_date", "days_left", "renewal_status", "owner_name")
    return {"total": total, "view": view, "rentals": [{**{k: r.get(k) for k in keep}, "url": "/app/rentals"} for r in rows]}


def help_topics(query: str) -> dict:
    from app.services.ai import help as help_kb

    return {"articles": help_kb.search(query)}


READ_SPECS += [
    {"name": "list_rentals", "description": "Rent agreements: view expiring (ending soon and not decided, the default), all, renewed or not_renewing; optional search by tenant or flat.",
     "input_schema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["expiring", "all", "renewed", "not_renewing"]}, "search": {"type": "string"}}}},
    {"name": "list_whatsapp_templates", "description": "Approved WhatsApp templates (name, language, text, placeholders, can_send). Use before propose_send_whatsapp_template.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_campaigns", "description": "Owner only: WhatsApp campaigns with status and results (people, sent, delivered, read, replied, not sent). view: active, drafts, finished or all.",
     "input_schema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["active", "drafts", "finished", "all"]}}}},
    {"name": "list_automations", "description": "Automations: name, on/off, when they run, their steps and how often they ran.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "find_duplicates", "description": "Possible duplicate leads or flat owners (contact) (same email, phone, or name and company), with record ids for merging.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string", "enum": ["lead", "contact"]}}}},
    {"name": "get_settings", "description": "Current settings in one area (company areas, or the user's own: my_profile, my_look, my_language, my_celebrations, my_notifications). Shows the keys propose_update_settings takes.",
     "input_schema": {"type": "object", "properties": {"area": {"type": "string", "enum": ["attendance", "reminders", "lead_assignment", "welcome", "first_call", "lead_visibility", "motivation", "rentals", "campaigns", "company", "company_look", "company_language", "training", "calling", "ai", "my_profile", "my_look", "my_language", "my_celebrations", "my_notifications"]}}, "required": ["area"]}},
    {"name": "my_attendance", "description": "The user's own attendance: today's check-in/out, this month, leave left this year (balances) and their leave requests.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "team_attendance", "description": "Managers/owner: who is in, late, absent or on leave on a day (default today) and leave requests waiting for their approval.",
     "input_schema": {"type": "object", "properties": {"date": {"type": "string", "description": "YYYY-MM-DD"}}}},
    {"name": "find_flats", "description": "Find flats (units) in inventory. Default: only available ones (vacant / for sale / for rent).",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, "bhk": {"type": "string"}, "status": {"type": "string"}, "max_price": {"type": "number"},
                                                       "min_price": {"type": "number"}, "for_rent": {"type": "boolean"}, "facing": {"type": "string"}, "limit": {"type": "integer"}}}},
    {"name": "list_projects", "description": "Projects with how many flats are available, sold, on hold.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "list_site_visits", "description": "Site visits: today, upcoming, or past_7_days.",
     "input_schema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["today", "upcoming", "past_7_days"]}, "mine": {"type": "boolean"}}}},
    {"name": "list_calls", "description": "Recent phone calls (who was called, by whom, outcome, notes) in the last N days.",
     "input_schema": {"type": "object", "properties": {"days": {"type": "integer"}, "mine": {"type": "boolean"}, "limit": {"type": "integer"},
                                                       "outcome": {"type": "string", "enum": ["connected", "no_answer", "follow_up_required", "interested", "not_interested"]}}}},
    {"name": "recent_activity", "description": "What happened lately in the CRM (new leads, status changes, notes, calls, visits, wins) in the last N days.",
     "input_schema": {"type": "object", "properties": {"days": {"type": "integer"}, "mine": {"type": "boolean"}, "limit": {"type": "integer"}}}},
    {"name": "run_report", "description": "Run a report and get its numbers (a chart is shown to the user automatically). Use 'leads' or 'conversion' for questions about lead sources.",
     "input_schema": {"type": "object", "properties": {"report": {"type": "string", "enum": list(reporting.REPORT_TYPES)}, "days": {"type": "integer"}}, "required": ["report"]}},
    {"name": "list_team", "description": "Active teammates (for assigning work).", "input_schema": {"type": "object", "properties": {}}},
    {"name": "help_topics", "description": "How-to articles about using CRM Wala (where things are, how to do something).",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
]
TOOLS.update({"my_attendance": my_attendance, "team_attendance": team_attendance, "list_rentals": list_rentals})


def list_whatsapp_templates() -> dict:
    from app.services.ai import share_actions

    return share_actions.list_whatsapp_templates()


TOOLS["list_whatsapp_templates"] = list_whatsapp_templates


def get_settings(area: str) -> dict:
    from app.services.ai import settings_actions

    return settings_actions.settings_view(area)


TOOLS["get_settings"] = get_settings


def list_campaigns(view: str | None = None) -> dict:
    from app.services.ai import campaign_actions

    return campaign_actions.list_campaigns(view)


TOOLS["list_campaigns"] = list_campaigns


def list_automations() -> dict:
    from app.services.ai import admin_actions

    return admin_actions.list_automations()


def find_duplicates(entity: str = "lead") -> dict:
    from app.services.ai import admin_actions

    return admin_actions.find_duplicates(entity)


TOOLS.update({"list_automations": list_automations, "find_duplicates": find_duplicates})


def crm_lookup(what: str, record: str | None = None, from_date: str | None = None, to_date: str | None = None, days: int | None = None, mine: bool | None = None,
               month: str | None = None, search: str | None = None, status: str | None = None, unread_only: bool | None = None, team: bool | None = None,
               record_type: str | None = None) -> dict:
    from app.services.ai import lookups

    return lookups.lookup(what, record, from_date, to_date, days, mine, month, search, status, unread_only, team, record_type)


TOOLS["crm_lookup"] = crm_lookup
from app.services.ai.lookups import SPEC as _LOOKUP_SPEC  # noqa: E402  (lookups imports actions, which doesn't import this module)

READ_SPECS.append(_LOOKUP_SPEC)
TOOLS.update({"find_flats": find_flats, "list_projects": list_projects, "list_site_visits": list_site_visits, "run_report": run_report, "list_team": list_team,
              "help_topics": help_topics, "list_calls": list_calls, "recent_activity": recent_activity})


def read_team_chat(chat_with: str | None = None, unread_only: bool = False, limit: int = 20) -> dict:
    from app.services.ai import chat_actions

    return chat_actions.read_team_chat(chat_with, unread_only, limit)


TOOLS["read_team_chat"] = read_team_chat
from app.services.ai.chat_actions import SPEC_READ as _CHAT_SPEC  # noqa: E402

READ_SPECS.append(_CHAT_SPEC)
TOOL_SPECS = READ_SPECS  # kept for callers that only need read tools


def specs(with_actions: bool) -> list[dict]:
    from app.services.ai import actions

    return READ_SPECS + (actions.SPECS if with_actions else [s for s in actions.SPECS if s["name"] == "propose_navigation"])


def run_tool(name: str, args: dict) -> dict:
    from app.services.ai import actions, settings as ai_settings

    if name in actions.PROPOSERS:
        if name != "propose_navigation" and not ai_settings.resolve().enabled("actions"):
            return {"error": "Making changes through the assistant is turned off in this workspace."}
        return actions.run(name, args)
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}
    allowed = {k: v for k, v in (args or {}).items() if k in fn.__code__.co_varnames[:fn.__code__.co_argcount]}
    try:
        out = fn(**allowed)
    except TypeError:
        return {"error": "Invalid arguments"}
    from app.services.ai import views

    views.collect(name, out)  # the same result, shaped for the screen (voice shows it as a table, a record or numbers)
    return out
