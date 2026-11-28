"""Reports › Marketing & ROI: the dashboard, and the budgets, spend and platforms behind it.

Seeing it needs `marketing.read`; adding or changing the figures needs `marketing.manage` (owner and admin by default),
because what the business spends on ads is the owner's information."""
from __future__ import annotations

import csv
import datetime as dt
import io
import uuid

from flask import Blueprint, Response, g, request
from pydantic import Field, field_validator

from app.core.auth import protect, require
from app.core.errors import ApiError, bad_request, not_found
from app.core.responses import created, no_content, ok
from app.extensions import db
from app.models import MarketingBudget, MarketingPlatform, MarketingSpend
from app.schemas.common import Schema, parse
from app.services import audit, importer, marketing as svc

bp = Blueprint("marketing", __name__, url_prefix="/api/v1/marketing")


def _day(v: str | None, what: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        raise bad_request(f"Pick a {what} date like 2026-11-30", "invalid_date") from None


def _range() -> tuple[dt.date, dt.date]:
    a = request.args
    today = dt.datetime.now(svc.tz(g.workspace)).date()
    end = _day(a.get("to"), "end") if a.get("to") else today
    start = _day(a.get("from"), "start") if a.get("from") else end.replace(day=1)
    if start > end:
        raise bad_request("The start date must be before the end date")
    if (end - start).days > svc.MAX_DAYS:
        raise bad_request("Choose a range of up to about 2 years")
    return start, end


def _platform(pid) -> MarketingPlatform:
    try:
        p = db.session.query(MarketingPlatform).filter_by(id=uuid.UUID(str(pid)), workspace_id=g.workspace.id).one_or_none()
    except ValueError:
        p = None
    if p is None:
        raise not_found("Platform")
    return p


# ---- the dashboard -------------------------------------------------------------------------------------------------

@bp.get("/overview")
@protect("marketing.read")
def overview():
    start, end = _range()
    only = {x for x in request.args.getlist("platform") for x in x.split(",") if x} or None
    data = svc.overview(g.workspace, start, end, only)
    db.session.commit()  # the first look creates the usual platforms
    return ok(data)


@bp.get("/overview/export.csv")
@protect("data.export", allow_restricted=True)
def export_overview():
    require("marketing.read")
    start, end = _range()
    d = svc.overview(g.workspace, start, end)
    cols = [("name", "Platform"), ("budget", "Budget"), ("spend", "Spent"), ("remaining", "Left"), ("impressions", "Impressions"), ("clicks", "Clicks"),
            ("messages", "Messages"), ("platform_leads", "Leads (platform count)"), ("leads", "Leads in CRM"), ("qualified", "Interested"),
            ("site_visits", "Site visits"), ("bookings", "Bookings"), ("sales", "Sales"), ("revenue", "Revenue"), ("cost_per_lead", "Cost per lead"),
            ("cost_per_sale", "Cost per sale"), ("return_per_rupee", "Return per 1 spent"), ("roi_pct", "ROI %")]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Marketing & ROI {start.isoformat()} to {end.isoformat()}. Blank = not added."])
    w.writerow([c[1] for c in cols])
    for r in d["platforms"]:
        w.writerow(["" if r.get(k) is None else r.get(k) for k, _ in cols])
    audit.record("report.exported", entity_type="report", summary="Exported the Marketing & ROI report (CSV)")
    db.session.commit()
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="marketing-roi-{start}-{end}.csv"'})


class SettingsIn(Schema):
    revenue_basis: str | None = Field(default=None, pattern="^(deal_value|commission)$")
    commission_pct: float | None = Field(default=None, ge=0, le=100)


@bp.get("/settings")
@protect("marketing.read")
def get_settings():
    return ok(svc.settings_for(g.workspace))


@bp.put("/settings")
@protect("marketing.manage")
def put_settings():
    d = parse(SettingsIn)
    out = svc.save_settings(g.workspace, d.model_dump(exclude_none=True))
    audit.record("marketing.settings", entity_type="workspace", entity_id=g.workspace.id,
                 summary="Marketing revenue now counts " + ("the full deal value" if out["revenue_basis"] == "deal_value" else f"commission at {out['commission_pct']}%"))
    db.session.commit()
    return ok(out)


# ---- platforms -----------------------------------------------------------------------------------------------------

class PlatformIn(Schema):
    name: str = Field(min_length=1, max_length=80)
    kind: str = Field(default="other", pattern="^(ads|portal|seo|social|offline|other)$")
    lead_sources: list[str] = Field(default_factory=list, max_length=20)
    active: bool = True


class PlatformPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    kind: str | None = Field(default=None, pattern="^(ads|portal|seo|social|offline|other)$")
    lead_sources: list[str] | None = Field(default=None, max_length=20)
    active: bool | None = None
    position: int | None = Field(default=None, ge=0, le=1000)


@bp.get("/platforms")
@protect("marketing.read")
def list_platforms():
    rows = svc.platforms(g.workspace.id)
    conns = svc.connections(g.workspace.id)
    db.session.commit()
    return ok({"platforms": [svc.platform_view(p, conns) for p in rows], "kinds": svc.KINDS})


@bp.post("/platforms")
@protect("marketing.manage")
def add_platform():
    d = parse(PlatformIn)
    ws = g.workspace.id
    rows = svc.platforms(ws)
    if len(rows) >= 40:
        raise bad_request("You can have up to 40 platforms")
    if any(p.name.strip().lower() == d.name.strip().lower() for p in rows):
        raise ApiError(422, "validation_error", f"There is already a platform called {d.name}.", {"name": "Already used"})
    p = MarketingPlatform(workspace_id=ws, key=svc.new_key(ws, d.name), name=d.name.strip(), kind=d.kind, active=d.active,
                          lead_sources=svc.clean_sources(ws, d.lead_sources), position=max((x.position for x in rows), default=0) + 1)
    db.session.add(p)
    db.session.flush()
    audit.record("marketing.platform_added", entity_type="marketing_platform", entity_id=p.id, summary=f"Added marketing platform “{p.name}”")
    db.session.commit()
    return created(svc.platform_view(p, svc.connections(ws)))


@bp.patch("/platforms/<pid>")
@protect("marketing.manage")
def edit_platform(pid):
    p = _platform(pid)
    d = parse(PlatformPatch)
    if d.name is not None:
        p.name = d.name.strip()
    if d.kind is not None:
        p.kind = d.kind
    if d.lead_sources is not None:
        p.lead_sources = svc.clean_sources(g.workspace.id, d.lead_sources, p.id)
    if d.active is not None:
        p.active = d.active
    if d.position is not None:
        p.position = d.position
    audit.record("marketing.platform_changed", entity_type="marketing_platform", entity_id=p.id, summary=f"Changed marketing platform “{p.name}”")
    db.session.commit()
    return ok(svc.platform_view(p, svc.connections(g.workspace.id)))


@bp.delete("/platforms/<pid>")
@protect("marketing.manage")
def delete_platform(pid):
    p = _platform(pid)
    n = db.session.query(MarketingSpend.id).filter_by(platform_id=p.id).count() + db.session.query(MarketingBudget.id).filter_by(platform_id=p.id).count()
    if n and request.args.get("confirm") != "1":
        raise ApiError(409, "has_data", f"{p.name} has {n} spend or budget entries. Deleting it deletes them too.", {"entries": n})
    audit.record("marketing.platform_deleted", entity_type="marketing_platform", entity_id=p.id, summary=f"Deleted marketing platform “{p.name}” and {n} entries")
    db.session.delete(p)
    db.session.commit()
    return no_content()


# ---- spend ---------------------------------------------------------------------------------------------------------

class SpendIn(Schema):
    platform_id: str
    start_date: str
    end_date: str | None = None
    campaign: str | None = Field(default=None, max_length=200)
    amount: float | None = Field(default=None, ge=0, le=1e12)
    impressions: int | None = Field(default=None, ge=0, le=10**13)
    clicks: int | None = Field(default=None, ge=0, le=10**13)
    messages: int | None = Field(default=None, ge=0, le=10**13)
    platform_leads: int | None = Field(default=None, ge=0, le=10**9)
    note: str | None = Field(default=None, max_length=300)


def _dates(start: str, end: str | None) -> tuple[dt.date, dt.date]:
    a = _day(start, "start")
    b = _day(end, "end") if end else a
    if b < a:
        raise ApiError(422, "validation_error", "The end date is before the start date.", {"end_date": "Before start"})
    if (b - a).days > 400:
        raise ApiError(422, "validation_error", "One entry can cover up to about a year. Add a second entry for longer.", {"end_date": "Too long"})
    return a, b


@bp.get("/spend")
@protect("marketing.read")
def list_spend():
    a = request.args
    q = db.session.query(MarketingSpend).filter(MarketingSpend.workspace_id == g.workspace.id)
    if a.get("from"):
        q = q.filter(MarketingSpend.end_date >= _day(a["from"], "start"))
    if a.get("to"):
        q = q.filter(MarketingSpend.start_date <= _day(a["to"], "end"))
    if a.get("platform_id"):
        q = q.filter(MarketingSpend.platform_id == _platform(a["platform_id"]).id)
    if a.get("origin"):
        q = q.filter(MarketingSpend.origin == a["origin"])
    if a.get("batch"):
        try:
            q = q.filter(MarketingSpend.import_batch == uuid.UUID(a["batch"]))
        except ValueError:
            raise bad_request("Unknown import") from None
    try:
        page, per = max(int(a.get("page", 1)), 1), min(max(int(a.get("per_page", 50)), 1), 200)
    except ValueError:
        raise bad_request("page and per_page must be numbers") from None
    total = q.count()
    rows = q.order_by(MarketingSpend.start_date.desc(), MarketingSpend.created_at.desc()).limit(per).offset((page - 1) * per).all()
    return ok([svc.spend_view(r) for r in rows], meta={"page": page, "per_page": per, "total": total, "pages": max((total + per - 1) // per, 1)})


@bp.post("/spend")
@protect("marketing.manage")
def add_spend():
    d = parse(SpendIn)
    p = _platform(d.platform_id)
    a, b = _dates(d.start_date, d.end_date)
    vals = {k: getattr(d, k) for k in svc.METRICS}
    if all(v is None for v in vals.values()):
        raise ApiError(422, "validation_error", "Add the money spent, or at least one figure such as clicks or leads.", {"amount": "Required"})
    r, new = svc.upsert_spend(g.workspace.id, p.id, a, b, d.campaign or "", {**vals, "note": d.note}, origin="manual", user_id=g.user.id)
    db.session.flush()
    audit.record("marketing.spend_added" if new else "marketing.spend_changed", entity_type="marketing_spend", entity_id=r.id,
                 summary=f"{'Added' if new else 'Updated'} {p.name} spend for {a.isoformat()}{'' if a == b else ' to ' + b.isoformat()}")
    db.session.commit()
    return (created if new else ok)({**svc.spend_view(r), "updated_existing": not new})


@bp.patch("/spend/<sid>")
@protect("marketing.manage")
def edit_spend(sid):
    r = _spend_row(sid)
    d = parse(SpendIn)
    p = _platform(d.platform_id)
    a, b = _dates(d.start_date, d.end_date)
    camp = (d.campaign or "").strip()[:200]
    clash = db.session.query(MarketingSpend.id).filter(MarketingSpend.workspace_id == g.workspace.id, MarketingSpend.id != r.id, MarketingSpend.platform_id == p.id,
                                                       MarketingSpend.start_date == a, MarketingSpend.end_date == b, MarketingSpend.campaign == camp).first()
    if clash:
        raise ApiError(409, "duplicate", "There is already an entry for this platform, dates and campaign. Change that one instead.")
    vals = {k: getattr(d, k) for k in svc.METRICS}
    if all(v is None for v in vals.values()):
        raise ApiError(422, "validation_error", "Add the money spent, or at least one figure such as clicks or leads.", {"amount": "Required"})
    r.platform_id, r.start_date, r.end_date, r.campaign = p.id, a, b, camp
    for k, v in vals.items():
        setattr(r, k, v)
    r.note, r.origin = d.note, "manual" if r.origin == "manual" else r.origin
    audit.record("marketing.spend_changed", entity_type="marketing_spend", entity_id=r.id, summary=f"Changed {p.name} spend for {a.isoformat()}")
    db.session.commit()
    db.session.refresh(r)
    return ok(svc.spend_view(r))


def _spend_row(sid) -> MarketingSpend:
    try:
        r = db.session.query(MarketingSpend).filter_by(id=uuid.UUID(str(sid)), workspace_id=g.workspace.id).one_or_none()
    except ValueError:
        r = None
    if r is None:
        raise not_found("Spend entry")
    return r


@bp.delete("/spend/<sid>")
@protect("marketing.manage")
def delete_spend(sid):
    r = _spend_row(sid)
    audit.record("marketing.spend_deleted", entity_type="marketing_spend", entity_id=r.id, summary=f"Deleted {r.platform.name} spend for {r.start_date.isoformat()}")
    db.session.delete(r)
    db.session.commit()
    return no_content()


@bp.delete("/spend")
@protect("marketing.manage")
def delete_import():
    """Undo one import: every row it wrote (rows it only updated keep their newer figures, so check them)."""
    try:
        batch = uuid.UUID(request.args.get("batch", ""))
    except ValueError:
        raise bad_request("Say which import to undo") from None
    n = db.session.query(MarketingSpend).filter_by(workspace_id=g.workspace.id, import_batch=batch).delete(synchronize_session=False)
    audit.record("marketing.import_undone", entity_type="marketing_spend", summary=f"Removed {n} spend entries from one import")
    db.session.commit()
    return ok({"deleted": n})


@bp.post("/spend/import")
@protect("marketing.manage")
def import_spend():
    f = request.files.get("file")
    if f is None or not f.filename:
        raise bad_request("Choose a CSV or Excel file", "missing_file")
    headers, body = importer.parse_file(f.read(), f.filename)
    pid = request.form.get("platform_id")
    default = _platform(pid) if pid else None
    commit = request.form.get("dry_run") not in ("1", "true")
    out = svc.import_rows(g.workspace.id, headers, body, default, user_id=g.user.id, commit=commit)
    if commit and out["ok"] and out["rows"]:
        audit.record("marketing.imported", entity_type="marketing_spend", summary=f"Imported {out['rows']} spend rows from {f.filename[:80]}")
        db.session.commit()
    else:
        db.session.rollback()
    return ok(out)


@bp.get("/spend/template.csv")
@protect("marketing.read")
def spend_template():
    buf = io.StringIO()
    csv.writer(buf).writerows(svc.TEMPLATE)
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="marketing-spend-template.csv"'})


# ---- budgets -------------------------------------------------------------------------------------------------------

class BudgetIn(Schema):
    platform_id: str
    start_date: str
    end_date: str
    amount: float = Field(gt=0, le=1e12)
    note: str | None = Field(default=None, max_length=300)

    @field_validator("note")
    @classmethod
    def _n(cls, v):
        return v or None


def _budget(bid) -> MarketingBudget:
    try:
        b = db.session.query(MarketingBudget).filter_by(id=uuid.UUID(str(bid)), workspace_id=g.workspace.id).one_or_none()
    except ValueError:
        b = None
    if b is None:
        raise not_found("Budget")
    return b


@bp.get("/budgets")
@protect("marketing.read")
def list_budgets():
    q = db.session.query(MarketingBudget).filter(MarketingBudget.workspace_id == g.workspace.id)
    if request.args.get("from"):
        q = q.filter(MarketingBudget.end_date >= _day(request.args["from"], "start"))
    if request.args.get("to"):
        q = q.filter(MarketingBudget.start_date <= _day(request.args["to"], "end"))
    return ok([svc.budget_view(b) for b in q.order_by(MarketingBudget.start_date.desc()).limit(500)])


@bp.post("/budgets")
@protect("marketing.manage")
def add_budget():
    d = parse(BudgetIn)
    p = _platform(d.platform_id)
    a, b = _dates(d.start_date, d.end_date)
    row = MarketingBudget(workspace_id=g.workspace.id, platform_id=p.id, start_date=a, end_date=b, amount=d.amount, note=d.note, created_by=g.user.id)
    db.session.add(row)
    db.session.flush()
    audit.record("marketing.budget_added", entity_type="marketing_budget", entity_id=row.id, summary=f"Set a {p.name} budget for {a.isoformat()} to {b.isoformat()}")
    db.session.commit()
    db.session.refresh(row)
    return created(svc.budget_view(row))


@bp.patch("/budgets/<bid>")
@protect("marketing.manage")
def edit_budget(bid):
    row = _budget(bid)
    d = parse(BudgetIn)
    p = _platform(d.platform_id)
    row.platform_id, (row.start_date, row.end_date), row.amount, row.note = p.id, _dates(d.start_date, d.end_date), d.amount, d.note
    audit.record("marketing.budget_changed", entity_type="marketing_budget", entity_id=row.id, summary=f"Changed a {p.name} budget")
    db.session.commit()
    db.session.refresh(row)
    return ok(svc.budget_view(row))


@bp.delete("/budgets/<bid>")
@protect("marketing.manage")
def delete_budget(bid):
    row = _budget(bid)
    audit.record("marketing.budget_deleted", entity_type="marketing_budget", entity_id=row.id, summary=f"Deleted a {row.platform.name} budget")
    db.session.delete(row)
    db.session.commit()
    return no_content()


# ---- connections (Meta Ads, Google Analytics) ----------------------------------------------------------------------

class MetaIn(Schema):
    ad_account_id: str = Field(min_length=1, max_length=40)
    access_token: str = Field(min_length=20, max_length=1000)


class GaIn(Schema):
    property_id: str = Field(pattern=r"^\d{5,15}$")


def _feed(provider: str):
    from app.services import marketing_feeds

    if provider not in marketing_feeds.PROVIDERS:
        raise not_found("Connection")
    return marketing_feeds


@bp.get("/connections")
@protect("marketing.read")
def list_connections():
    from app.services import marketing_feeds

    return ok({"connections": marketing_feeds.view(g.workspace.id)})


@bp.post("/connections/<provider>")
@protect("marketing.manage")
def connect_feed(provider):
    from flask import current_app

    from app.services import accounts, integrations as integ

    feeds = _feed(provider)
    if provider == feeds.GA:
        if not current_app.config.get("GOOGLE_CLIENT_ID"):
            raise ApiError(409, "not_configured", "Google sign-in isn't set up on this server yet. Import the Google Analytics report as a file for now.")
        state = accounts.signed_token("integ_oauth", f"{g.workspace.id}:{provider}:{g.user.id}", 15)
        return ok({"auth_url": integ.google_auth_url(provider, state)})
    d = parse(MetaIn)
    i = integ.upsert(g.workspace.id, provider, g.user.id)
    result = feeds.meta_connect(i, g.workspace, d.ad_account_id, d.access_token, g.user.id)
    audit.record("integration.connected", entity_type="integration", entity_id=i.id, summary=f"Connected Meta Ads ({i.account_label})")
    db.session.commit()
    return ok({"connection": next(c for c in feeds.view(g.workspace.id) if c["provider"] == provider), "result": result})


@bp.put("/connections/<provider>")
@protect("marketing.manage")
def set_property(provider):
    feeds = _feed(provider)
    if provider != feeds.GA:
        raise not_found("Connection")
    i = feeds.get(g.workspace.id, provider)
    if i is None or i.mode != "live" or i.status == "not_connected":
        raise ApiError(409, "not_connected", "Sign in with Google first.")
    d = parse(GaIn)
    i.config = {**(i.config or {}), "property_id": d.property_id}
    result = feeds.ga_sync(i, g.workspace, feeds.FIRST_DAYS)
    db.session.commit()
    if result.get("error"):
        raise ApiError(422, "google_analytics_failed", result["error"], {"property_id": result["error"]})
    return ok({"connection": next(c for c in feeds.view(g.workspace.id) if c["provider"] == provider), "result": result})


@bp.post("/connections/<provider>/sync")
@protect("marketing.manage")
def sync_feed(provider):
    feeds = _feed(provider)
    i = feeds.get(g.workspace.id, provider)
    if i is None or i.mode != "live" or i.status == "not_connected":
        raise ApiError(409, "not_connected", "Connect it first.")
    result = (feeds.meta_sync if provider == feeds.META else feeds.ga_sync)(i, g.workspace)
    db.session.commit()
    if result.get("error"):
        raise ApiError(502, "sync_failed", result["error"])
    return ok({"connection": next(c for c in feeds.view(g.workspace.id) if c["provider"] == provider), "result": result})


@bp.delete("/connections/<provider>")
@protect("marketing.manage")
def disconnect_feed(provider):
    feeds = _feed(provider)
    i = feeds.get(g.workspace.id, provider)
    if i is not None:
        i.status, i.credentials_enc, i.last_error, i.account_label, i.config = "not_connected", None, None, None, {}
        audit.record("integration.disconnected", entity_type="integration", entity_id=i.id, summary=f"Disconnected {feeds.PROVIDERS[provider]}")
        db.session.commit()
    return no_content()
