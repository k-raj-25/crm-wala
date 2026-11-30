"""Marketing & ROI: where the money goes and what comes back, per platform.

Two halves are joined here:
- What the business tells us (or an ad account sends): budgets and spend rows per platform, with impressions, clicks,
  messages and the platform's own lead count when known. Each row covers one day or a longer stretch (a portal package),
  and a report counts the share of a row that falls inside the dates picked.
- What the CRM already knows: leads, interested buyers, site visits, bookings, sales and revenue. A lead belongs to a
  platform through its Source (each platform lists the sources that are its leads). Deals follow their lead.

Rules the page relies on:
- A figure nobody gave us is None, never 0, so the page can say "Not added" instead of showing a made-up number.
- The funnel and returns follow the leads that came in during the dates picked (a "cohort"): what those leads have become so
  far. Sales take months, so recent periods keep growing.
- Cost per lead, cost per sale and the return are worked out only from platforms whose spend is known.
"""
from __future__ import annotations

import datetime as dt
import decimal
import re
import uuid
from collections import defaultdict
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Deal, Integration, Lead, MarketingBudget, MarketingPlatform, MarketingSpend, Meeting, PipelineStage, Unit, WhatsAppCampaign,
    WhatsAppCampaignRecipient, Workspace,
)
from app.models.base import utcnow

DEFAULT_PLATFORMS: list[dict] = [
    {"key": "meta_ads", "name": "Meta ads (Facebook & Instagram)", "kind": "ads", "lead_sources": ["facebook_ads", "instagram"]},
    {"key": "google_ads", "name": "Google Ads", "kind": "ads", "lead_sources": ["google_ads"]},
    {"key": "seo", "name": "SEO & website", "kind": "seo", "lead_sources": ["website", "website_form"]},
    {"key": "99acres", "name": "99acres", "kind": "portal", "lead_sources": ["99acres"]},
    {"key": "magicbricks", "name": "MagicBricks", "kind": "portal", "lead_sources": ["magicbricks"]},
    {"key": "housing", "name": "Housing.com", "kind": "portal", "lead_sources": ["housing"]},
]
KINDS = {"ads": "Online ads", "portal": "Property portal", "seo": "SEO & website", "social": "Social media", "offline": "Offline (print, hoardings, events)",
         "other": "Other"}
# Connections that fill a platform's numbers by themselves, and the ones that only bring its leads in.
SPEND_FEEDS = {"meta_ads": "meta_ads", "seo": "google_analytics"}
LEAD_FEEDS = {"99acres": "99acres"}
METRICS = ("amount", "impressions", "clicks", "messages", "platform_leads")
COUNTS = ("impressions", "clicks", "messages", "platform_leads")
QUALIFIED_STATUSES = ("qualified", "converted")
BOOKING_PROBABILITY = 90  # "Token Paid" in the default pipeline
SETTINGS_DEFAULTS = {"revenue_basis": "deal_value", "commission_pct": 2.0}
MAX_DAYS = 800


# ---- settings ------------------------------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    return {**SETTINGS_DEFAULTS, **((ws.settings or {}).get("marketing") or {})}


def save_settings(ws: Workspace, changes: dict) -> dict:
    ws.settings = {**(ws.settings or {}), "marketing": {**settings_for(ws), **changes}}
    return settings_for(ws)


# ---- platforms -----------------------------------------------------------------------------------------------------

def norm_source(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")


def platforms(ws_id) -> list[MarketingPlatform]:
    """The workspace's platforms, creating the usual six the first time anyone looks."""
    q = db.session.query(MarketingPlatform).filter_by(workspace_id=ws_id).order_by(MarketingPlatform.position, MarketingPlatform.created_at)
    rows = q.all()
    if rows:
        return rows
    try:
        with db.session.begin_nested():
            for i, p in enumerate(DEFAULT_PLATFORMS):
                db.session.add(MarketingPlatform(workspace_id=ws_id, position=i, key=p["key"], name=p["name"], kind=p["kind"], lead_sources=list(p["lead_sources"])))
    except IntegrityError:  # someone else created them a moment ago
        pass
    return q.all()


def new_key(ws_id, name: str) -> str:
    base = norm_source(name)[:30] or "platform"
    taken = {k for (k,) in db.session.query(MarketingPlatform.key).filter_by(workspace_id=ws_id)}
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def clean_sources(ws_id, sources: Iterable[str], platform_id=None) -> list[str]:
    """Lead sources for one platform: tidy, unique, and not already claimed by another platform (a lead counts once)."""
    out = list(dict.fromkeys(s for s in (norm_source(x) for x in sources) if s))[:20]
    others = db.session.query(MarketingPlatform).filter(MarketingPlatform.workspace_id == ws_id, *([MarketingPlatform.id != platform_id] if platform_id else [])).all()
    for p in others:
        clash = set(out) & {norm_source(x) for x in p.lead_sources or []}
        if clash:
            from app.core.errors import ApiError

            raise ApiError(422, "validation_error", f"{', '.join(sorted(clash))} already counts for {p.name}. A lead source can belong to one platform only.",
                           {"lead_sources": "Already used"})
    return out


def connections(ws_id) -> dict[str, dict]:
    """State of the connections that can feed a platform, by provider."""
    provs = set(SPEND_FEEDS.values()) | set(LEAD_FEEDS.values())
    rows = db.session.query(Integration).filter(Integration.workspace_id == ws_id, Integration.provider.in_(provs)).all()
    return {i.provider: {"provider": i.provider, "status": i.status, "account": i.account_label, "last_synced_at": i.last_synced_at.isoformat() if i.last_synced_at else None,
                         "last_error": i.last_error} for i in rows}


def platform_view(p: MarketingPlatform, conns: dict[str, dict]) -> dict:
    spend_feed = SPEND_FEEDS.get(p.key)
    lead_feed = LEAD_FEEDS.get(p.key)
    sc = conns.get(spend_feed) if spend_feed else None
    lc = conns.get(lead_feed) if lead_feed else None
    return {"id": str(p.id), "key": p.key, "name": p.name, "kind": p.kind, "kind_label": KINDS.get(p.kind, "Other"), "lead_sources": list(p.lead_sources or []),
            "active": p.active, "position": p.position, "builtin": p.key in {d["key"] for d in DEFAULT_PLATFORMS},
            "spend_feed": {"provider": spend_feed, "status": (sc or {}).get("status", "not_connected"), "last_synced_at": (sc or {}).get("last_synced_at"),
                           "last_error": (sc or {}).get("last_error"), "account": (sc or {}).get("account")} if spend_feed else None,
            "lead_feed": {"provider": lead_feed, "status": (lc or {}).get("status", "not_connected")} if lead_feed else None}


# ---- dates ---------------------------------------------------------------------------------------------------------

def tz(ws: Workspace) -> ZoneInfo:
    try:
        return ZoneInfo(ws.timezone or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def utc_bounds(ws: Workspace, start: dt.date, end: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Local midnight at the start, and local midnight after the last day (exclusive), in UTC."""
    z = tz(ws)
    a = dt.datetime.combine(start, dt.time(), tzinfo=z).astimezone(dt.timezone.utc)
    b = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), tzinfo=z).astimezone(dt.timezone.utc)
    return a, b


def overlap_days(a0: dt.date, a1: dt.date, b0: dt.date, b1: dt.date) -> int:
    return max(0, (min(a1, b1) - max(a0, b0)).days + 1)


def bucket_for(start: dt.date, end: dt.date) -> str:
    days = (end - start).days + 1
    return "day" if days <= 45 else "week" if days <= 200 else "month"


def bucket_start(d: dt.date, bucket: str) -> dt.date:
    if bucket == "week":
        return d - dt.timedelta(days=d.weekday())
    if bucket == "month":
        return d.replace(day=1)
    return d


def buckets(start: dt.date, end: dt.date, bucket: str) -> list[dt.date]:
    out, cur = [], bucket_start(start, bucket)
    while cur <= end:
        out.append(cur)
        cur = cur + dt.timedelta(days=1 if bucket == "day" else 7) if bucket != "month" else (cur.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def _add(a: float | None, b: float | None) -> float | None:
    if b is None:
        return a
    return (a or 0) + b


# ---- what the business entered -------------------------------------------------------------------------------------

def _spend(ws_id, start: dt.date, end: dt.date, pids: list, bucket: str):
    """Per platform: each figure's share inside the dates (None when no row had it), the spend per time bucket, and per campaign."""
    per: dict[Any, dict[str, float | None]] = {pid: {m: None for m in METRICS} for pid in pids}
    series: dict[dt.date, dict[Any, float]] = defaultdict(lambda: defaultdict(float))
    camps: dict[tuple, dict[str, float | None]] = {}
    if not pids:
        return per, series, camps
    rows = db.session.query(MarketingSpend).filter(MarketingSpend.workspace_id == ws_id, MarketingSpend.platform_id.in_(pids),
                                                   MarketingSpend.start_date <= end, MarketingSpend.end_date >= start).all()
    for r in rows:
        days = (r.end_date - r.start_date).days + 1
        share = overlap_days(r.start_date, r.end_date, start, end) / days
        if share <= 0:
            continue
        c = camps.setdefault((r.platform_id, r.campaign), {m: None for m in METRICS}) if r.campaign else None
        for m in METRICS:
            v = getattr(r, m)
            if v is None:
                continue
            part = float(v) * share
            per[r.platform_id][m] = _add(per[r.platform_id][m], part)
            if c is not None:
                c[m] = _add(c[m], part)
        if r.amount is not None:
            daily = float(r.amount) / days
            d, last = max(r.start_date, start), min(r.end_date, end)
            while d <= last:
                series[bucket_start(d, bucket)][r.platform_id] += daily
                d += dt.timedelta(days=1)
    return per, series, camps


def _budgets(ws_id, start: dt.date, end: dt.date, pids: list) -> dict[Any, float | None]:
    out: dict[Any, float | None] = {pid: None for pid in pids}
    if not pids:
        return out
    for b in db.session.query(MarketingBudget).filter(MarketingBudget.workspace_id == ws_id, MarketingBudget.platform_id.in_(pids),
                                                      MarketingBudget.start_date <= end, MarketingBudget.end_date >= start):
        days = (b.end_date - b.start_date).days + 1
        out[b.platform_id] = _add(out[b.platform_id], float(b.amount) * overlap_days(b.start_date, b.end_date, start, end) / days)
    return out


# ---- what the CRM knows --------------------------------------------------------------------------------------------

def _crm(ws_id, a: dt.datetime, b: dt.datetime, factor: float) -> dict[str, dict]:
    """Leads that came in between a and b, by their source, and what they have become so far."""
    L, now = Lead, utcnow()
    lead_deals = select(Deal.id).where(Deal.deleted_at.is_(None), or_(Deal.lead_id == L.id, Deal.id == L.converted_deal_id,
                                                                        and_(L.converted_contact_id.isnot(None), Deal.contact_id == L.converted_contact_id)))
    visited = exists().where(
        Meeting.workspace_id == L.workspace_id, Meeting.deleted_at.is_(None), Meeting.kind == "site_visit", Meeting.status != "canceled",
        or_(Meeting.status == "completed", Meeting.starts_at <= now),
        or_(Meeting.lead_id == L.id, and_(L.converted_contact_id.isnot(None), Meeting.contact_id == L.converted_contact_id), Meeting.deal_id.in_(lead_deals)))
    has_deal = exists().where(Deal.workspace_id == L.workspace_id, Deal.deleted_at.is_(None),
                              or_(Deal.lead_id == L.id, Deal.id == L.converted_deal_id, and_(L.converted_contact_id.isnot(None), Deal.contact_id == L.converted_contact_id)))
    out: dict[str, dict] = defaultdict(lambda: {"leads": 0, "qualified": 0, "site_visits": 0, "bookings": 0, "sales": 0, "revenue": 0.0})
    rows = db.session.query(L.source, func.count(), func.count().filter(or_(L.status.in_(QUALIFIED_STATUSES), L.converted_at.isnot(None), has_deal, visited)),
                            func.count().filter(visited)).filter(L.workspace_id == ws_id, L.deleted_at.is_(None), L.created_at >= a, L.created_at < b).group_by(L.source).all()
    for src, n, q, v in rows:
        o = out[norm_source(src)]
        o["leads"] += n
        o["qualified"] += q
        o["site_visits"] += v

    # Deals follow the lead they came from (its source and the day it came in); a deal made without a lead uses its own.
    # (made when the lead was converted, or later for the client it became)
    link = or_(Deal.lead_id == L.id, and_(Deal.lead_id.is_(None), or_(L.converted_deal_id == Deal.id, and_(Deal.contact_id.isnot(None), L.converted_contact_id == Deal.contact_id))))
    born = func.coalesce(L.created_at, Deal.created_at)
    deals = db.session.query(Deal.id, func.coalesce(L.source, Deal.source), Deal.status, Deal.value, PipelineStage.kind, PipelineStage.probability, Unit.status) \
        .outerjoin(L, and_(link, L.deleted_at.is_(None), L.workspace_id == Deal.workspace_id)) \
        .join(PipelineStage, PipelineStage.id == Deal.stage_id) \
        .outerjoin(Unit, Unit.id == Deal.unit_id) \
        .filter(Deal.workspace_id == ws_id, Deal.deleted_at.is_(None), Deal.status != "lost", born >= a, born < b).all()
    seen: set = set()
    for did, src, status, value, kind, prob, unit_status in deals:
        if did in seen:
            continue
        seen.add(did)
        o = out[norm_source(src)]
        won = status == "won"
        if won or (kind == "open" and (prob or 0) >= BOOKING_PROBABILITY) or unit_status in ("booked", "sold"):
            o["bookings"] += 1
        if won:
            o["sales"] += 1
            o["revenue"] += float(value or 0) * factor
    return out


def _messages(ws_id, a: dt.datetime, b: dt.datetime) -> dict:
    """WhatsApp campaign messages that went out (or failed) between a and b."""
    R = WhatsAppCampaignRecipient
    wa = db.session.query(Integration.status).filter_by(workspace_id=ws_id, provider="whatsapp").scalar()
    when = func.coalesce(R.sent_at, R.updated_at)
    base = [R.workspace_id == ws_id, when >= a, when < b, R.status.notin_(("queued", "sending", "skipped"))]
    row = db.session.query(func.count(), func.count(R.sent_at), func.count(R.delivered_at), func.count(R.read_at), func.count(R.replied_at),
                           func.count().filter(R.status == "failed"), func.count().filter(R.status == "opted_out"),
                           func.count().filter(R.error_code == 131049)).filter(*base).one()
    keys = ("attempted", "sent", "delivered", "read", "replied", "failed", "blocked", "held_back")
    n = dict(zip(keys, (int(x or 0) for x in row)))
    per = db.session.query(WhatsAppCampaign.id, WhatsAppCampaign.name, func.count(R.sent_at), func.count(R.delivered_at), func.count(R.replied_at),
                           func.count().filter(R.status.in_(("failed", "opted_out")))) \
        .select_from(R).join(WhatsAppCampaign, WhatsAppCampaign.id == R.campaign_id).filter(*base) \
        .group_by(WhatsAppCampaign.id, WhatsAppCampaign.name).order_by(func.count(R.sent_at).desc()).limit(6).all()
    return {"connected": wa == "connected", "status": wa or "not_connected", **n,
            "campaigns": [{"id": str(i), "name": nm, "sent": s, "delivered": d, "replied": r, "not_delivered": f} for i, nm, s, d, r, f in per]}


# ---- the report ----------------------------------------------------------------------------------------------------

def _ratio(a: float | None, b: float | None, scale: float = 1.0) -> float | None:
    if a is None or not b:
        return None
    return round(a / b * scale, 2)


def _derive(x: dict) -> dict:
    spend, budget = x["spend"], x["budget"]
    x["remaining"] = round(budget - spend, 2) if budget is not None and spend is not None else None
    x["used_pct"] = round(spend / budget * 100, 1) if budget and spend is not None else None
    x["cost_per_lead"] = _ratio(spend, x["leads"])
    x["cost_per_visit"] = _ratio(spend, x["site_visits"])
    x["cost_per_sale"] = _ratio(spend, x["sales"])
    x["return_per_rupee"] = _ratio(x["revenue"], spend) if spend else None
    x["roi_pct"] = round((x["revenue"] - spend) / spend * 100, 1) if spend else None
    x["ctr"] = _ratio(x["clicks"], x["impressions"], 100)
    return x


def _rounded(v: float | None, money: bool) -> float | int | None:
    return None if v is None else round(v, 2) if money else int(round(v))


def compute(ws: Workspace, start: dt.date, end: dt.date, only: set | None = None, *, detail: bool = True) -> dict:
    ws_id = ws.id
    cfg = settings_for(ws)
    factor = (float(cfg.get("commission_pct") or 0) / 100) if cfg.get("revenue_basis") == "commission" else 1.0
    plats = [p for p in platforms(ws_id) if p.active]
    shown = [p for p in plats if not only or str(p.id) in only]
    pids = [p.id for p in plats]
    bucket = bucket_for(start, end)
    per, series, camps = _spend(ws_id, start, end, pids, bucket)
    budgets = _budgets(ws_id, start, end, pids)
    a, b = utc_bounds(ws, start, end)
    crm = _crm(ws_id, a, b, factor)
    conns = connections(ws_id) if detail else {}

    claimed: set[str] = set()
    rows = []
    for p in plats:
        srcs = {norm_source(s) for s in p.lead_sources or []}
        claimed |= srcs
        c = {k: sum(crm[s][k] for s in srcs if s in crm) for k in ("leads", "qualified", "site_visits", "bookings", "sales", "revenue")}
        m = per[p.id]
        row = {**(platform_view(p, conns) if detail else {"id": str(p.id), "key": p.key, "name": p.name, "kind": p.kind}),
               "budget": _rounded(budgets[p.id], True), "spend": _rounded(m["amount"], True),
               **{k: _rounded(m[k], False) for k in COUNTS}, **c, "revenue": round(c["revenue"], 2)}
        rows.append(_derive(row))

    sel = [r for r in rows if r["id"] in {str(p.id) for p in shown}]
    paid = [r for r in sel if r["spend"] is not None]

    def total(key, rs) -> float | int | None:
        vals = [r[key] for r in rs if r[key] is not None]
        return (round(sum(vals), 2) if isinstance(vals[0], float) else sum(vals)) if vals else None

    t = {k: total(k, sel) for k in ("budget", "spend", *COUNTS)}
    t.update({k: sum(r[k] for r in sel) for k in ("leads", "qualified", "site_visits", "bookings", "sales")})
    t["revenue"] = round(sum(r["revenue"] for r in sel), 2)
    t = _derive(t)
    # money-in-vs-out figures only from platforms whose spend we know, so a platform with no spend added can't flatter them
    pl = {k: sum(r[k] for r in paid) for k in ("leads", "site_visits", "sales")}
    p_rev = round(sum(r["revenue"] for r in paid), 2)
    both = [r for r in sel if r["budget"] is not None and r["spend"] is not None]  # left = budget minus spend, only where both are known
    t["remaining"] = round(sum(r["remaining"] for r in both), 2) if both else None
    t["used_pct"] = round(sum(r["spend"] for r in both) / sum(r["budget"] for r in both) * 100, 1) if both and sum(r["budget"] for r in both) else None
    t.update({"paid_platforms": len(paid), "platforms": len(sel), "paid_leads": pl["leads"], "paid_revenue": p_rev,
              "cost_per_lead": _ratio(t["spend"], pl["leads"]), "cost_per_visit": _ratio(t["spend"], pl["site_visits"]), "cost_per_sale": _ratio(t["spend"], pl["sales"]),
              "return_per_rupee": _ratio(p_rev, t["spend"]) if t["spend"] else None, "roi_pct": round((p_rev - t["spend"]) / t["spend"] * 100, 1) if t["spend"] else None,
              "with": {k: sum(1 for r in sel if r[k] is not None) for k in ("budget", "spend", *COUNTS)}})
    out: dict[str, Any] = {"totals": t}
    if not detail:
        return out

    others = sorted(({"source": s or None, "leads": v["leads"], "site_visits": v["site_visits"], "sales": v["sales"], "revenue": round(v["revenue"], 2)}
                     for s, v in crm.items() if s not in claimed and (v["leads"] or v["sales"])), key=lambda x: (-x["leads"], -x["revenue"]))
    by_key = {p.id: p for p in plats}
    spent_keys = [p for p in shown if any(series[k].get(p.id) for k in series)]
    out.update({
        "platforms": rows,
        "other_sources": others if not only else [],
        "bucket": bucket,
        "spend_series": [{"period": k.isoformat(), **{p.key: round(series[k].get(p.id, 0.0), 2) for p in spent_keys}} for k in buckets(start, end, bucket)],
        "series": [{"key": p.key, "label": p.name} for p in spent_keys],
        "campaigns": sorted(({"platform": by_key[pid].name, "platform_key": by_key[pid].key, "campaign": name, "spend": _rounded(v["amount"], True),
                              **{k: _rounded(v[k], False) for k in COUNTS},
                              "cost_per_platform_lead": _ratio(v["amount"], v["platform_leads"]), "ctr": _ratio(v["clicks"], v["impressions"], 100)}
                             for (pid, name), v in camps.items() if str(pid) in {str(p.id) for p in shown}), key=lambda x: -(x["spend"] or 0))[:50],
        "messages": _messages(ws_id, a, b),
        "settings": cfg,
    })
    return out


def funnel(t: dict) -> list[dict]:
    """The journey from seeing an ad to buying. A step nobody gave us figures for is None."""
    steps = [("impressions", "Saw your ad or listing"), ("clicks", "Clicked"), ("messages", "Sent a message"), ("leads", "Became a lead"),
             ("qualified", "Interested buyers"), ("site_visits", "Visited a site"), ("bookings", "Booked (token paid)"), ("sales", "Bought")]
    return [{"key": k, "label": lbl, "value": t.get(k), "platforms_with_data": t["with"].get(k) if k in t["with"] else None} for k, lbl in steps]


def overview(ws: Workspace, start: dt.date, end: dt.date, only: set | None = None) -> dict:
    cur = compute(ws, start, end, only)
    span = (end - start).days + 1
    pend = start - dt.timedelta(days=1)
    pstart = pend - dt.timedelta(days=span - 1)
    prev = compute(ws, pstart, pend, only, detail=False)["totals"]
    cur["previous"] = {"from": pstart.isoformat(), "to": pend.isoformat(),
                       **{k: prev[k] for k in ("budget", "spend", "leads", "qualified", "site_visits", "bookings", "sales", "revenue", "cost_per_lead", "return_per_rupee", "remaining")}}
    cur["funnel"] = funnel(cur["totals"])
    cur["range"] = {"from": start.isoformat(), "to": end.isoformat(), "days": span}
    cur["currency"] = ws.currency or "INR"
    return cur


# ---- spend rows ----------------------------------------------------------------------------------------------------

def spend_view(r: MarketingSpend) -> dict:
    return {"id": str(r.id), "platform_id": str(r.platform_id), "platform": r.platform.name if r.platform else None, "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat(), "campaign": r.campaign or "", "amount": float(r.amount) if r.amount is not None else None,
            **{k: getattr(r, k) for k in COUNTS}, "origin": r.origin, "note": r.note, "import_batch": str(r.import_batch) if r.import_batch else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None}


def budget_view(b: MarketingBudget) -> dict:
    return {"id": str(b.id), "platform_id": str(b.platform_id), "platform": b.platform.name if b.platform else None, "start_date": b.start_date.isoformat(),
            "end_date": b.end_date.isoformat(), "amount": float(b.amount), "note": b.note}


def upsert_spend(ws_id, platform_id, start: dt.date, end: dt.date, campaign: str, values: dict, *, origin: str, user_id=None, batch=None,
                 replace: bool = True) -> tuple[MarketingSpend, bool]:
    """One row per platform, dates and campaign: a second entry for the same ones updates it. Returns (row, created)."""
    campaign = (campaign or "").strip()[:200]
    r = db.session.query(MarketingSpend).filter_by(workspace_id=ws_id, platform_id=platform_id, start_date=start, end_date=end, campaign=campaign).one_or_none()
    created = r is None
    if created:
        r = MarketingSpend(workspace_id=ws_id, platform_id=platform_id, start_date=start, end_date=end, campaign=campaign, created_by=user_id)
        db.session.add(r)
    for k in METRICS:
        if k in values and (replace or values[k] is not None):
            setattr(r, k, None if values[k] is None else decimal.Decimal(str(round(values[k], 2))) if k == "amount" else int(values[k]))
    if "note" in values:
        r.note = (values["note"] or None) and str(values["note"])[:300]
    r.origin = origin
    if batch is not None:
        r.import_batch = batch
    return r, created


# ---- importing an ad report ----------------------------------------------------------------------------------------

# Column names in Meta Ads Manager, Google Ads, portal statements and hand-made sheets, best match first.
COLUMNS: dict[str, list[str]] = {
    "start_date": ["date", "day", "reporting starts", "reporting start", "start date", "from date", "date start", "start", "from", "week"],
    "end_date": ["reporting ends", "reporting end", "end date", "to date", "date stop", "date end", "end", "to", "till"],
    "month": ["month", "period", "billing month"],
    "platform": ["platform", "channel", "network", "portal", "source", "marketing platform", "ad platform"],
    "campaign": ["campaign name", "campaign", "ad campaign", "package", "listing", "project"],
    "amount": ["amount spent inr", "amount spent", "spend", "spent", "cost", "money spent", "total spend", "spend inr", "cost inr", "amount", "amount inr", "price paid"],
    "impressions": ["impressions", "impr", "views", "listing views", "property views"],
    "clicks": ["link clicks", "clicks", "clicks all", "website clicks", "interactions"],
    "messages": ["messaging conversations started", "messages", "conversations", "chats", "whatsapp chats", "messaging conversations", "new messaging contacts"],
    "platform_leads": ["leads", "on facebook leads", "leads form", "responses", "enquiries", "enquiry", "contacts viewed", "conversions", "results"],
    "note": ["note", "notes", "remark", "remarks", "comment"],
}
FIELD_LABELS = {"start_date": "Date (or start date)", "end_date": "End date", "month": "Month", "platform": "Platform", "campaign": "Campaign", "amount": "Money spent",
                "impressions": "Impressions / views", "clicks": "Clicks", "messages": "Messages", "platform_leads": "Leads (as the platform counted)", "note": "Note"}
PLATFORM_WORDS = {"facebook": "meta_ads", "fb": "meta_ads", "instagram": "meta_ads", "insta": "meta_ads", "meta": "meta_ads", "facebook ads": "meta_ads",
                  "meta ads": "meta_ads", "google": "google_ads", "adwords": "google_ads", "google adwords": "google_ads", "google ads": "google_ads",
                  "99 acres": "99acres", "99acres com": "99acres", "magic bricks": "magicbricks", "magicbricks com": "magicbricks", "housing com": "housing",
                  "housing": "housing", "seo": "seo", "website": "seo", "google organic": "seo"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _hnorm(h: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (h or "").lower().replace("_", " ").replace("-", " "))).strip()


def map_columns(headers: list[str]) -> dict[str, int]:
    """Which column holds which figure: exact names first, in the order above, each column used once."""
    normed = [_hnorm(h) for h in headers]
    found: dict[str, int] = {}
    used: set[int] = set()
    for field, names in COLUMNS.items():
        for n in names:
            idx = next((i for i, h in enumerate(normed) if i not in used and h == n), None)
            if idx is None and len(n) > 4:  # "Amount spent (INR)" -> "amount spent inr"; "Cost / conv." must not count as cost
                idx = next((i for i, h in enumerate(normed) if i not in used and h.startswith(n + " ") and "per" not in h.split() and "conv" not in h), None)
            if idx is not None:
                found[field] = idx
                used.add(idx)
                break
    return found


def find_header(rows: list[list[str]]) -> int:
    """Ad exports often start with a title or a date line; the header is the first row that names a date and a figure."""
    best, best_n = 0, -1
    for i, r in enumerate(rows[:15]):
        m = map_columns(r)
        n = len(m) + (2 if ("start_date" in m or "month" in m) else 0)
        if n > best_n:
            best, best_n = i, n
    return best


def parse_month(v: str) -> tuple[dt.date, dt.date] | None:
    s = v.strip().lower()
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})", s) or None
    y = mo = None
    if m:
        y, mo = int(m[1]), int(m[2])
    else:
        m = re.fullmatch(r"(\d{1,2})[-/](\d{4})", s)
        if m:
            y, mo = int(m[2]), int(m[1])
        else:
            m = re.fullmatch(r"([a-z]{3,9})[\s,'-]*(\d{2,4})", s)
            if m and m[1][:3] in MONTHS:
                y, mo = int(m[2]) + (2000 if len(m[2]) == 2 else 0), MONTHS[m[1][:3]]
    if not y or not mo or not 1 <= mo <= 12:
        return None
    a = dt.date(y, mo, 1)
    return a, (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def parse_day(v: str) -> dt.date:
    from app.services.import_utils import when

    s = v.strip()
    m = re.fullmatch(r"(\d{1,2})[\s-]([A-Za-z]{3,9})[\s,-]+(\d{4})", s) or re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", s)
    if m:
        day, mon = (m[1], m[2]) if m[1].isdigit() else (m[2], m[1])
        if mon[:3].lower() in MONTHS:
            return dt.date(int(m[3]), MONTHS[mon[:3].lower()], int(day))
    return dt.date.fromisoformat(when(s, date_only=True))


def parse_count(v: str) -> int | None:
    s = (v or "").strip()
    if not s or s in ("-", "—", "--"):
        return None
    digits = re.sub(r"[^\d.]", "", s)
    if not digits:
        raise ValueError(f"“{s}” isn't a number")
    return int(round(float(digits)))


def parse_amount(v: str) -> float | None:
    from app.services.import_utils import money

    s = (v or "").strip()
    if not s or s in ("-", "—", "--"):
        return None
    n = money(s)
    if n is None:
        raise ValueError(f"“{s}” isn't an amount")
    return float(n)


def match_platform(value: str, plats: list[MarketingPlatform]) -> MarketingPlatform | None:
    k = _hnorm(value)
    if not k:
        return None
    for p in plats:
        if k in (_hnorm(p.key), _hnorm(p.name)) or norm_source(value) in {norm_source(s) for s in p.lead_sources or []}:
            return p
    alias = PLATFORM_WORDS.get(k) or PLATFORM_WORDS.get(k.split(" ")[0])
    return next((p for p in plats if p.key == alias), None)


def import_rows(ws_id, headers: list[str], body: list[list[str]], default_platform: MarketingPlatform | None, *, user_id=None, commit: bool) -> dict:
    """Read an ad or portal report into spend rows. With commit=False nothing is saved: it says what would happen."""
    rows = [headers, *body]
    h = find_header(rows)
    headers, body = rows[h], [r + [""] * (len(rows[h]) - len(r)) for r in rows[h + 1:]]
    cols = map_columns(headers)
    plats = platforms(ws_id)
    errors: list[dict] = []
    if "start_date" not in cols and "month" not in cols:
        errors.append({"row": h + 1, "message": "No date column found. Add a column called Date (or Month, or Reporting starts / Reporting ends)."})
    if not any(k in cols for k in METRICS):
        errors.append({"row": h + 1, "message": "No figures found. Add a column such as Spend, Amount spent, Impressions, Clicks or Leads."})
    if "platform" not in cols and default_platform is None:
        errors.append({"row": h + 1, "message": "The file has no Platform column. Pick the platform this file is from."})
    if errors:
        return {"ok": False, "columns": {k: headers[i] for k, i in cols.items()}, "errors": errors, "rows": 0, "created": 0, "updated": 0, "preview": []}

    batch = uuid.uuid4() if commit else None
    preview, created, updated, total = [], 0, 0, 0
    merged: dict[tuple, dict] = {}
    for n, r in enumerate(body, start=h + 2):
        cell = lambda k: (r[cols[k]] if k in cols and cols[k] < len(r) else "").strip()  # noqa: E731
        if not any(c.strip() for c in r):
            continue
        first = (r[0] or "").strip().lower()
        if first.startswith(("total", "grand total", "results from")):  # summary lines at the bottom of an export
            continue
        try:
            if cell("month") and not cell("start_date"):
                rng = parse_month(cell("month"))
                if rng is None:
                    raise ValueError(f"“{cell('month')}” isn't a month. Use Nov 2026 or 2026-11")
                start, end = rng
            else:
                if not cell("start_date"):
                    raise ValueError("The date is empty")
                start = parse_day(cell("start_date"))
                end = parse_day(cell("end_date")) if cell("end_date") else start
            if end < start:
                raise ValueError("The end date is before the start date")
            if (end - start).days > 400:
                raise ValueError("One row can cover up to about a year")
            p = match_platform(cell("platform"), plats) if cell("platform") else default_platform
            if p is None:
                raise ValueError(f"No platform called “{cell('platform')}”. Add it under Platforms first, or fix the name")
            vals = {"amount": parse_amount(cell("amount")) if "amount" in cols else None, **{k: parse_count(cell(k)) if k in cols else None for k in COUNTS}}
            if all(v is None for v in vals.values()):
                continue  # a row with a date but no figures (a day the ad didn't run)
            if vals["amount"] is not None and vals["amount"] < 0:
                raise ValueError("Spend can't be below zero")
        except ValueError as e:
            if len(errors) < 50:
                errors.append({"row": n, "message": str(e)})
            continue
        key = (p.id, start, end, cell("campaign")[:200])
        if key in merged:  # an export by ad or ad set has several lines per campaign and day: add them up
            m = merged[key]
            for k, v in vals.items():
                m[k] = _add(m[k], v)
        else:
            merged[key] = {**vals, "note": cell("note") or None, "_platform": p.name}
    for (pid, start, end, camp), vals in merged.items():
        total += 1
        if len(preview) < 8:
            preview.append({"platform": vals["_platform"], "start_date": start.isoformat(), "end_date": end.isoformat(), "campaign": camp,
                            **{k: vals[k] for k in METRICS}})
        exists_ = db.session.query(MarketingSpend.id).filter_by(workspace_id=ws_id, platform_id=pid, start_date=start, end_date=end, campaign=camp).first() is not None
        if commit:
            upsert_spend(ws_id, pid, start, end, camp, {k: vals[k] for k in (*METRICS, "note")}, origin="import", user_id=user_id, batch=batch)
        if exists_:
            updated += 1
        else:
            created += 1
    return {"ok": True, "columns": {k: headers[i] for k, i in cols.items()}, "labels": FIELD_LABELS, "errors": errors, "rows": total, "created": created,
            "updated": updated, "preview": preview, "batch": str(batch) if batch else None}


TEMPLATE = [
    ["Date", "End date", "Platform", "Campaign", "Spend", "Impressions", "Clicks", "Messages", "Leads", "Note"],
    ["2026-11-01", "", "Meta ads", "Diwali 2 BHK launch", "1500", "42000", "610", "35", "18", ""],
    ["2026-11-01", "2026-11-30", "99acres", "Premium listing package", "25000", "", "", "", "64", "Monthly package"],
    ["2026-11-02", "", "Google Ads", "Search - flats in Pune", "2200", "9800", "450", "", "12", ""],
]
