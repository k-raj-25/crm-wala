"""`crm_lookup`: Mira reads any CRM screen's data the way that screen does.

Every lookup is one of the app's own GET endpoints, run inside this request as the signed-in person (same token), so the
endpoint's own permission, plan and lead-visibility checks decide what comes back, exactly as on the page. Nothing is
written here. Phone numbers are masked for people who can't see them, and big answers are cut down to what fits.
"""
from __future__ import annotations

import datetime as dt
import json

from flask import current_app, request
from werkzeug.exceptions import HTTPException

from app.extensions import db
from app.services.ai.actions import ActionError, _uuid, find_lead, find_project, find_unit

# what -> (path, what the record is, fixed query, description). {id} in the path is the record's id.
LOOKUPS: dict[str, tuple[str, str | None, dict, str]] = {
    "notifications": ("/api/v1/notifications", None, {"per_page": 25}, "your notifications (unread first; unread_only to see only unread)"),
    "calendar": ("/api/v1/calendar", None, {}, "meetings, site visits, scheduled calls, tasks and follow-ups between from and to (max 2 months; mine for only yours)"),
    "whatsapp_chat": ("/api/v1/whatsapp/conversation", "person", {"limit": 30}, "the last WhatsApp messages with a lead or client, and whether the 24-hour window is open"),
    "dashboard": ("/api/v1/dashboard", None, {}, "the home dashboard numbers"),
    "my_day": ("/api/v1/ai/my-day", None, {}, "today's plan: visits, follow-ups, tasks and hot leads (team for the whole team)"),
    "next_best_actions": ("/api/v1/ai/next-best-actions", None, {}, "who to contact next and why"),
    "churn_risk": ("/api/v1/ai/churn-risk", None, {}, "clients going quiet"),
    "data_cleanup": ("/api/v1/ai/data-cleanup", None, {}, "records with missing or messy data"),
    "pipeline_diagnosis": ("/api/v1/ai/pipeline-diagnosis", None, {}, "where deals get stuck (days)"),
    "loss_analysis": ("/api/v1/ai/loss-analysis", None, {}, "why leads and deals are lost (days)"),
    "inventory_advice": ("/api/v1/ai/inventory-advice", None, {}, "which flats to push and why"),
    "coaching": ("/api/v1/ai/coaching", None, {}, "a coaching note per salesperson (days)"),
    "flats_for_lead": ("/api/v1/leads/{id}/matches", "lead", {}, "flats that match a lead's needs"),
    "projects_for_lead": ("/api/v1/leads/{id}/project-matches", "lead", {}, "projects that match a lead's needs"),
    "lead_next_action": ("/api/v1/leads/{id}/next-action", "lead", {}, "the suggested next step for a lead"),
    "leads_for_flat": ("/api/v1/units/{id}/matches", "flat", {}, "leads who would fit a flat"),
    "flat_history": ("/api/v1/units/{id}/history", "flat", {}, "a flat's status and price history"),
    "flat_documents": ("/api/v1/units/{id}/documents", "flat", {}, "a flat's documents"),
    "project_documents": ("/api/v1/projects/{id}/media", "project", {}, "a project's photos, brochures, price lists and floor plans"),
    "project_flats_summary": ("/api/v1/projects/{id}/units-summary", "project", {}, "a project's flats by status, tower and type"),
    "deal_win_chance": ("/api/v1/deals/{id}/ai/probability", "deal", {}, "how likely a deal is to close, and why"),
    "builder": ("/api/v1/companies/{id}/summary", "builder", {}, "a builder (company): its clients, deals and projects"),
    "tasks_summary": ("/api/v1/tasks/summary", None, {}, "counts of overdue, today's and upcoming tasks"),
    "my_month": ("/api/v1/motivation/my-month", None, {}, "your sales this month against your target"),
    "leaderboard": ("/api/v1/motivation/leaderboard", None, {}, "the team's sales leaderboard"),
    "team_wins": ("/api/v1/motivation/team-wins", None, {}, "deals the team won lately"),
    "first_call_waiting": ("/api/v1/first-call/waiting", None, {}, "your fresh leads still waiting for their first call"),
    "first_call_report": ("/api/v1/first-call/report", None, {}, "how fast each person makes the first call (days)"),
    "reminders_due": ("/api/v1/reminders/due", None, {}, "reminders coming up for you"),
    "leave_requests": ("/api/v1/attendance/leave", None, {}, "leave requests you can see"),
    "attendance_register": ("/api/v1/attendance/register", None, {}, "the month's attendance register (month as YYYY-MM)"),
    "team_locations": ("/api/v1/locations/team", None, {}, "where the field team was last seen (managers and the owner)"),
    "audit_log": ("/api/v1/audit-logs", None, {"per_page": 30}, "who changed what and when (search, from, to)"),
    "emails": ("/api/v1/emails", None, {"per_page": 25, "sort": "-created_at"}, "emails sent and scheduled (status: scheduled|sent)"),
    "email_templates": ("/api/v1/emails/templates", None, {}, "saved email templates"),
    "whatsapp_templates_all": ("/api/v1/wa-campaigns/templates", None, {}, "every WhatsApp template, including drafts, ones in review and rejected ones with the reason"),
    "whatsapp_automations": ("/api/v1/wa-flows", None, {}, "WhatsApp Automation chats (tap-to-answer steps) and how many campaigns use each"),
    "whatsapp_automation": ("/api/v1/wa-flows/{id}", "flow", {}, "one WhatsApp Automation with all its steps"),
    "campaign_report": ("/api/v1/wa-campaigns/campaigns/{id}/insights", "campaign", {}, "a campaign's detailed results"),
    "automation_runs": ("/api/v1/automations/{id}/runs", "automation", {}, "when an automation ran and what it did"),
    "training": ("/api/v1/training/me", None, {}, "your training: tutorials done and left"),
    "team_training": ("/api/v1/training/settings", None, {}, "the owner's training settings and each person's progress"),
    "integrations": ("/api/v1/integrations", None, {}, "which connections (WhatsApp, calling, email, portals) are set up and working"),
    "billing": ("/api/v1/billing/overview", None, {}, "the company's plan, renewal date and usage"),
    "ai_usage": ("/api/v1/ai/usage", None, {}, "how much of the AI allowance is used"),
    "ai_settings": ("/api/v1/ai/settings", None, {}, "the AI assistant's settings (features on/off, limits, instructions)"),
    "members": ("/api/v1/team/members", None, {}, "everyone in the workspace with role, team and status"),
    "invitations": ("/api/v1/team/invitations", None, {}, "invitations not accepted yet"),
    "roles": ("/api/v1/roles", None, {}, "roles and what each may do"),
    "teams": ("/api/v1/teams", None, {}, "sales teams and their managers"),
    "pipelines": ("/api/v1/pipelines", None, {}, "deal pipelines and their stages in order"),
    "custom_fields": ("/api/v1/custom-fields", None, {}, "extra fields on leads, clients, deals and builders"),
    "tags": ("/api/v1/tags", None, {}, "tags and their colours"),
    "import_jobs": ("/api/v1/import/jobs", None, {}, "earlier imports and how they went"),
    "welcome_log": ("/api/v1/auto-welcome/log", None, {}, "welcome messages sent to new leads"),
    "saved_views": ("/api/v1/views", None, {}, "saved list views"),
    "saved_reports": ("/api/v1/saved-reports", None, {}, "saved reports"),
}
DROP = {"providers", "pos", "position", "storage_key", "user_agent", "ip_address", "credentials", "feature_list", "library", "missions"}
MAX_LIST, MAX_TEXT, MAX_JSON = 25, 600, 14000


def _find(kind: str, ref):
    """The record a lookup is about, found the same way the action tools find it."""
    if kind == "lead":
        return find_lead(ref)
    if kind == "flat":
        return find_unit(ref)
    if kind == "project":
        return find_project(ref)
    if kind == "deal":
        from app.services.ai.more_actions import find_deal

        return find_deal(ref)
    if kind == "builder":
        from app.services.ai.workflow_actions import find_builder

        return find_builder(ref)
    if kind == "campaign":
        from app.services.ai.campaign_actions import find_campaign

        return find_campaign(ref)
    if kind == "automation":
        from app.services.ai.admin_actions import _automation

        return _automation(ref)
    if kind == "flow":
        from app.services.ai.workflow_actions import find_flow

        return find_flow(ref)
    raise ActionError("Unknown record type.")


def _trim(v, cap: int = MAX_LIST, depth: int = 0):
    if depth > 6:
        return "…"
    if isinstance(v, dict):
        return {k: _trim(x, cap, depth + 1) for k, x in v.items() if k not in DROP}
    if isinstance(v, list):
        out = [_trim(x, cap, depth + 1) for x in v[:cap]]
        return out + [f"… and {len(v) - cap} more"] if len(v) > cap else out
    if isinstance(v, str) and len(v) > MAX_TEXT:
        return v[:MAX_TEXT] + "…"
    return v


def api_get(path: str, query: dict | None = None) -> dict:
    """Run one of the app's GET endpoints as the signed-in person and return its JSON (or {"error": ...})."""
    from app.core import tenant
    from app.core.errors import ApiError

    try:
        endpoint, args = current_app.url_map.bind("localhost").match(path, method="GET")
    except HTTPException:
        return {"error": "That page doesn't exist."}
    view = current_app.view_functions[endpoint]
    headers = [(k, v) for k, v in request.headers.items() if k.lower() not in ("content-type", "content-length")]
    q = {k: ("true" if v is True else "false" if v is False else str(v)) for k, v in (query or {}).items() if v not in (None, "")}
    saved = tenant._ctx.get()  # the inner request's teardown resets the tenant; the chat request still needs it
    try:
        with current_app.test_request_context(path, method="GET", query_string=q, headers=headers):
            try:
                rv = view(**args)
            except ApiError as e:
                return {"error": e.message}
            except HTTPException as e:
                return {"error": e.description or "Not allowed."}
            resp = current_app.make_response(rv)
    except Exception:  # noqa: BLE001  a lookup must never break the answer
        db.session.rollback()
        current_app.logger.exception("crm_lookup failed for %s", path)
        return {"error": "That information couldn't be read just now."}
    finally:
        tenant._ctx.set(saved)
    if not resp.is_json:
        return {"error": "That page answers with a file. Offer propose_download instead."}
    body = resp.get_json(silent=True) or {}
    out = {"data": body.get("data")} | ({"meta": body["meta"]} if body.get("meta") else {})
    return out


def lookup(what: str, record: str | None = None, from_date: str | None = None, to_date: str | None = None, days: int | None = None,
           mine: bool | None = None, month: str | None = None, search: str | None = None, status: str | None = None, unread_only: bool | None = None,
           team: bool | None = None, record_type: str | None = None) -> dict:
    w = str(what or "").strip().lower().replace(" ", "_").replace("-", "_")
    if w not in LOOKUPS:
        return {"error": "I can look up: " + ", ".join(LOOKUPS) + "."}
    path, kind, fixed, _ = LOOKUPS[w]
    q: dict = dict(fixed)
    try:
        if kind == "person":
            from app.services.ai.more_actions import _person

            t = "contact" if str(record_type or "").lower() in ("contact", "client") else "lead"
            fk, row = _person({"type": t, "id": record, "name": record} if _uuid(record) else {"type": t, "name": record})
            q[fk] = str(row.id)
        elif kind:
            if not record:
                return {"error": f"Which {kind}?"}
            path = path.replace("{id}", str(_find(kind, record).id))
    except ActionError as e:
        return {"error": str(e)}
    if w == "calendar":
        from app.services.ai.more_actions import _day

        try:
            start = _day(from_date) if from_date else dt.date.today()
            end = _day(to_date) if to_date else start + dt.timedelta(days=7)
        except ActionError as e:
            return {"error": str(e)}
        q.update({"from": start.isoformat(), "to": end.isoformat(), "mine": bool(mine)})
    elif w == "audit_log":
        q.update({"q": search, "from": from_date, "to": to_date})
    elif w == "attendance_register":
        q["month"] = month
    elif w == "emails":
        q["status"] = status
    elif w == "notifications" and unread_only:
        q["unread"] = True
    elif w == "my_day" and team:
        q["team"] = 1
    if days and w in ("pipeline_diagnosis", "loss_analysis", "coaching", "first_call_report"):
        q["days"] = int(days)
    out = api_get(path, q)
    if "error" in out:
        return out
    from app.services import privacy as phone_privacy
    from app.services.ai import privacy as ai_privacy

    data = out["data"]
    if w == "team_training" and isinstance(data, dict):
        data = {k: data.get(k) for k in ("settings", "team")}
    if w == "whatsapp_templates_all" and isinstance(data, dict):
        data = {"templates": [{k: t.get(k) for k in ("id", "name", "language", "category", "status", "body", "header_type", "header_text", "footer", "buttons", "reason", "examples")}
                              for t in data.get("crm") or []], "error": data.get("error")}
    if not phone_privacy.can_view():
        data = phone_privacy._scrub(data)
    data = ai_privacy.mask(data)
    for cap in (MAX_LIST, 12, 6, 3):
        res = {"what": w, "data": _trim(data, cap)} | ({"total": out["meta"].get("total")} if isinstance(out.get("meta"), dict) and "total" in out["meta"] else {})
        if len(json.dumps(res, default=str)) <= MAX_JSON:
            return res
    return {"what": w, "data": json.dumps(res, default=str)[:MAX_JSON] + "…"}


SPEC = {"name": "crm_lookup",
        "description": "Read anything a CRM screen shows, with the user's own permissions. what: "
                       + "; ".join(f"{k}: {v[3]}" for k, v in LOOKUPS.items())
                       + ". record: the lead, client, flat, project, deal, builder, campaign, automation or WhatsApp Automation it is about (name or id).",
        "input_schema": {"type": "object", "properties": {
            "what": {"type": "string", "enum": list(LOOKUPS)}, "record": {"type": "string", "description": "Name or id of the record (for record lookups)"},
            "record_type": {"type": "string", "enum": ["lead", "contact"], "description": "For whatsapp_chat: a lead (default) or a client"},
            "from_date": {"type": "string", "description": "YYYY-MM-DD"}, "to_date": {"type": "string", "description": "YYYY-MM-DD"},
            "days": {"type": "integer"}, "mine": {"type": "boolean"}, "month": {"type": "string", "description": "YYYY-MM"},
            "search": {"type": "string"}, "status": {"type": "string"}, "unread_only": {"type": "boolean"}, "team": {"type": "boolean"}},
            "required": ["what"]}}
