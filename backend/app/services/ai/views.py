"""What the voice assistant puts on the screen: a tool's result turned into a table, one record's details or a row of
numbers, so the person sees the answer in front of them instead of opening the CRM page. Built only from what the tool
already returned, so it can never show more than the tool was allowed to read."""
from __future__ import annotations

from flask import g, has_request_context

MAX_ROWS = 25


def begin() -> None:
    g.ai_views = []


def collected() -> list[dict]:
    return list(getattr(g, "ai_views", []) or [])[-4:]


def _col(key: str, label: str, fmt: str | None = None) -> dict:
    return {"key": key, "label": label, **({"format": fmt} if fmt else {})}


def _table(title: str, cols: list[dict], rows: list[dict], total: int | None = None) -> dict | None:
    if not rows:
        return None
    keys = [c["key"] for c in cols]
    cols = [c for c in cols if any(r.get(c["key"]) not in (None, "", []) for r in rows)] or cols[:1]
    return {"type": "table", "title": title, "columns": cols, "total": total if total is not None else len(rows),
            "rows": [{**{k: r.get(k) for k in keys}, "url": r.get("url")} for r in rows[:MAX_ROWS]]}


TABLES: dict[str, tuple[str, str, list[dict]]] = {
    "list_leads": ("leads", "Leads", [_col("name", "Lead"), _col("status", "Status", "label"), _col("score", "Score"), _col("source", "Source", "label"),
                                      _col("days_since_contact", "Days since contact")]),
    "list_deals": ("deals", "Deals", [_col("name", "Deal"), _col("company", "Company"), _col("value", "Value", "money"), _col("stage", "Stage"),
                                      _col("probability", "Chance", "percent"), _col("expected_close", "Closing", "date")]),
    "list_tasks": ("tasks", "Tasks", [_col("title", "Task"), _col("due_at", "Due", "datetime"), _col("priority", "Priority", "label")]),
    "find_flats": ("units", "Flats", [_col("label", "Flat"), _col("bhk", "Size"), _col("area_sqft", "Sq ft"), _col("floor", "Floor"), _col("facing", "Facing"),
                                      _col("status", "Status", "label"), _col("sale_price", "Price", "money"), _col("monthly_rent", "Rent", "money")]),
    "list_projects": ("projects", "Projects", [_col("name", "Project"), _col("locality", "Area"), _col("city", "City"), _col("stage", "Stage", "label"),
                                               _col("available", "Available"), _col("total", "Flats")]),
    "list_site_visits": ("visits", "Site visits", [_col("title", "Visit"), _col("starts_at", "When", "datetime"), _col("project", "Project"), _col("status", "Status", "label")]),
    "list_calls": ("calls", "Calls", [_col("lead", "Lead"), _col("by", "By"), _col("outcome", "Outcome", "label"), _col("when", "When", "datetime"), _col("minutes", "Minutes"),
                                      _col("notes", "Notes")]),
    "recent_activity": ("events", "Recent activity", [_col("title", "What happened"), _col("by", "By"), _col("when", "When", "datetime")]),
    "team_performance": ("reps", "Team performance", [_col("rep", "Person"), _col("deals_won", "Won"), _col("revenue", "Revenue", "money"), _col("win_rate", "Win rate", "percent"),
                                                      _col("new_leads", "New leads"), _col("leads_converted", "Converted")]),
    "list_team": ("members", "Team", [_col("name", "Name")]),
    "list_rentals": ("rentals", "Rent agreements", [_col("tenant_name", "Tenant"), _col("property_label", "Property"), _col("monthly_rent", "Rent", "money"),
                                                     _col("end_date", "Ends", "date"), _col("days_left", "Days left"), _col("renewal_status", "Renewal", "label")]),
    "team_attendance": ("people", "Attendance", [_col("name", "Person"), _col("status", "Status", "label"), _col("check_in_at", "In", "datetime"),
                                                 _col("check_out_at", "Out", "datetime"), _col("mode", "Where", "label")]),
}
_FIELDS = [("status", "Status", "label"), ("stage", "Stage", None), ("value", "Value", "money"), ("score", "Score", None), ("owner", "Owner", None), ("phone", "Phone", None),
           ("email", "Email", None), ("company", "Company", None), ("source", "Source", "label"), ("intent", "Looking to", "label"), ("property_type", "Property type", "label"),
           ("bhk", "Size", None), ("budget_min", "Budget from", "money"), ("budget_max", "Budget up to", "money"), ("preferred_areas", "Preferred areas", None),
           ("project", "Project", None), ("flat", "Flat", None), ("next_follow_up", "Follow-up", "datetime"), ("expected_close", "Closing", "date"),
           ("probability", "Chance", "percent"), ("job_title", "Role", None), ("industry", "Industry", None), ("tags", "Tags", None), ("description", "Notes", None)]


def build(name: str, out: dict) -> list[dict]:
    if not isinstance(out, dict) or out.get("error"):
        return []
    views: list[dict | None] = []
    if name in TABLES:
        key, title, cols = TABLES[name]
        views.append(_table(title, cols, out.get(key) or [], out.get("total") or out.get("count")))
        if name == "team_attendance":
            views.append(_table("Leave waiting for you", [_col("user_name", "Person"), _col("label", "Leave"), _col("start_date", "From", "date"), _col("end_date", "To", "date"),
                                                          _col("days", "Days"), _col("reason", "Reason")], out.get("pending_leave") or []))
    elif name == "my_attendance":
        bal = [{"label": f"{b['label']} left", "value": b["left"]} for b in out.get("balances") or [] if b.get("left") is not None]
        if bal:
            views.append({"type": "stats", "title": "Leave left this year", "items": bal[:6]})
        views.append(_table("Your leave", [_col("label", "Leave"), _col("start_date", "From", "date"), _col("end_date", "To", "date"), _col("days", "Days"),
                                           _col("status", "Status", "label")], out.get("leave") or []))
    elif name == "search_crm":
        for key, title in (("leads", "Leads"), ("contacts", "Flat owners"), ("deals", "Deals"), ("companies", "Companies")):
            views.append(_table(title, [_col("name", "Name"), _col("company", "Company"), _col("stage", "Stage"), _col("value", "Value", "money")], out.get(key) or []))
    elif name == "record_context" and out.get("name"):
        fields = [{"label": label, "value": ", ".join(map(str, v)) if isinstance(v, list) else v, **({"format": fmt} if fmt else {})}
                  for k, label, fmt in _FIELDS if (v := out.get(k)) not in (None, "", [])]
        views.append({"type": "detail", "entity": out.get("entity"), "title": out["name"], "url": out.get("url"), "fields": fields,
                      "activity": (out.get("recent_activity") or [])[:6], "notes": (out.get("notes") or [])[:3]})
    elif name == "pipeline_summary":
        views.append({"type": "stats", "title": "Pipeline", "items": [{"label": "Open deals", "value": out.get("open_deals")}, {"label": "Open value", "value": out.get("open_value"), "format": "money"},
                                                                      {"label": "Weighted value", "value": out.get("weighted_value"), "format": "money"}]})
        views.append(_table("By stage", [_col("stage", "Stage"), _col("deals", "Deals"), _col("value", "Value", "money"), _col("weighted", "Weighted", "money")],
                            [{**s, "stage": s.get("stage") or s.get("name")} for s in out.get("stages") or []]))
    elif name == "revenue_trend":
        views.append({"type": "stats", "title": f"Last {out.get('days')} days", "items": [
            {"label": "Revenue", "value": out.get("revenue"), "format": "money"}, {"label": "Deals won", "value": out.get("deals_won")}, {"label": "Deals lost", "value": out.get("deals_lost")},
            {"label": "New leads", "value": out.get("new_leads")}, {"label": "Conversion", "value": out.get("conversion_rate"), "format": "percent"},
            {"label": "Pipeline", "value": out.get("pipeline_value"), "format": "money"}]})
    elif name == "run_report" and isinstance(out.get("summary"), dict):
        items = [{"label": str(k).replace("_", " ").capitalize(), "value": v} for k, v in out["summary"].items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)][:6]
        if items:
            views.append({"type": "stats", "title": out.get("title") or "Report", "items": items})
    return [v for v in views if v]


def collect(name: str, out: dict) -> None:
    if not has_request_context() or not hasattr(g, "ai_views"):
        return
    try:
        g.ai_views.extend(build(name, out))
    except Exception:  # a view is a nicety; it must never break the answer
        pass
