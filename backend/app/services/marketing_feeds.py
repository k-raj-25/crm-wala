"""Connections that fill Marketing & ROI by themselves.

- Meta Ads (Facebook & Instagram): the owner pastes an ad account ID and a system-user token with `ads_read`. Each day we read
  the Insights API per campaign and day (spend, impressions, link clicks, leads, messaging chats started) for the last 7 days,
  because Meta keeps adjusting recent days. Connecting reads the last 30 days.
- Google Analytics 4: Google sign-in (the same OAuth app the other Google integrations use, scope analytics.readonly) and a
  property ID. Each day we read sessions from Google organic search per day and store them as the SEO platform's clicks.

Rows are written with origin meta_ads / google_analytics and a campaign name, so they never overwrite a line typed in by hand.
Google Ads, 99acres and MagicBricks have no reporting API the CRM can use (Google Ads needs a developer token Google approves
per company), so their spend is typed in or imported."""
from __future__ import annotations

import datetime as dt
import json
import logging

import httpx
from flask import current_app

from app.extensions import db
from app.models import Integration, MarketingPlatform, Workspace
from app.models.base import utcnow
from app.services import integrations as integ, marketing

log = logging.getLogger("app.marketing_feeds")
META, GA = "meta_ads", "google_analytics"
PROVIDERS = {META: "Meta Ads", GA: "Google Analytics"}
FIRST_DAYS, DAILY_DAYS = 30, 7
GA_CAMPAIGN = "Google organic search"
LEAD_ACTIONS = ("lead", "onsite_conversion.lead_grouped", "leadgen_grouped")
MESSAGE_ACTIONS = ("onsite_conversion.messaging_conversation_started_7d",)


class FeedError(Exception):
    def __init__(self, message: str, *, reconnect: bool = False):
        super().__init__(message)
        self.reconnect = reconnect


def get(ws_id, provider: str) -> Integration | None:
    return db.session.query(Integration).filter_by(workspace_id=ws_id, provider=provider).first()


def platform_for(ws_id, key: str) -> MarketingPlatform:
    """The workspace's platform a feed writes to, made again if someone deleted it."""
    marketing.platforms(ws_id)
    p = db.session.query(MarketingPlatform).filter_by(workspace_id=ws_id, key=key).first()
    if p is None:
        d = next(x for x in marketing.DEFAULT_PLATFORMS if x["key"] == key)
        taken = {s for (srcs,) in db.session.query(MarketingPlatform.lead_sources).filter_by(workspace_id=ws_id) for s in srcs or []}
        p = MarketingPlatform(workspace_id=ws_id, key=key, name=d["name"], kind=d["kind"], lead_sources=[s for s in d["lead_sources"] if s not in taken], position=99)
        db.session.add(p)
        db.session.flush()
    return p


def view(ws_id) -> list[dict]:
    out = []
    for prov, name in PROVIDERS.items():
        i = get(ws_id, prov)
        sandbox = i is not None and i.mode == "sandbox"
        status = "not_connected" if i is None or sandbox else i.status
        cfg = {k: v for k, v in (i.config or {}).items() if k in ("ad_account_id", "currency", "property_id")} if i and not sandbox else {}
        available = True if prov == META else bool(current_app.config.get("GOOGLE_CLIENT_ID"))
        out.append({"provider": prov, "name": name, "status": status, "account": None if sandbox or i is None else i.account_label,
                    "last_synced_at": i.last_synced_at.isoformat() if i and i.last_synced_at and not sandbox else None,
                    "last_error": None if sandbox or i is None else i.last_error, "config": cfg, "available": available,
                    "note": None if available else "Google sign-in isn't set up on this server yet (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)."})
    return out


# ---- Meta Ads ------------------------------------------------------------------------------------------------------

def _graph() -> str:
    return f"https://graph.facebook.com/{current_app.config['WHATSAPP_GRAPH_VERSION']}"


def _meta_get(url: str, params: dict) -> dict:
    try:
        r = httpx.get(url, params=params, timeout=30)
    except httpx.HTTPError as e:
        raise FeedError("Couldn't reach Meta just now. We'll try again later.") from e
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or "error" in body:
        err = body.get("error") or {}
        code = err.get("code")
        if code == 190:
            raise FeedError("Meta says the access token has expired or was removed. Make a new system-user token and connect again.", reconnect=True)
        if code in (10, 200, 270, 294) or r.status_code == 403:
            raise FeedError("This token can't read the ad account's reports. Give the system user the ad account with “View performance” and the ads_read permission.", reconnect=True)
        if code == 100:
            raise FeedError("Meta doesn't know that ad account ID. Copy the number after “act_” in Ads Manager.", reconnect=True)
        if code in (4, 17, 613, 80000, 80004):
            raise FeedError("Meta asked us to slow down. We'll try again later.")
        raise FeedError(f"Meta answered: {err.get('message') or r.text[:160]}")
    return body


def meta_verify(account_id: str, token: str) -> dict:
    acc = account_id.strip().removeprefix("act_")
    if not acc.isdigit():
        raise FeedError("The ad account ID is the number after “act_” in Ads Manager, like 123456789012345.", reconnect=True)
    d = _meta_get(f"{_graph()}/act_{acc}", {"fields": "name,currency,account_status", "access_token": token})
    return {"ad_account_id": acc, "name": d.get("name") or f"act_{acc}", "currency": d.get("currency")}


def _action(actions: list | None, names: tuple[str, ...]) -> int | None:
    for n in names:
        for a in actions or []:
            if a.get("action_type") == n:
                return int(float(a.get("value") or 0))
    return None


def meta_fetch(account_id: str, token: str, since: dt.date, until: dt.date) -> list[dict]:
    url = f"{_graph()}/act_{account_id}/insights"
    params = {"level": "campaign", "time_increment": 1, "time_range": json.dumps({"since": since.isoformat(), "until": until.isoformat()}), "limit": 500,
              "fields": "campaign_name,spend,impressions,inline_link_clicks,actions,date_start,date_stop", "access_token": token}
    rows: list[dict] = []
    for _ in range(40):  # 40 pages x 500 = 20,000 campaign-days, far more than one sync needs
        body = _meta_get(url, params)
        rows += body.get("data") or []
        nxt = (body.get("paging") or {}).get("next")
        if not nxt:
            break
        url, params = nxt, {}
    return rows


def meta_sync(i: Integration, ws: Workspace, days: int = DAILY_DAYS) -> dict:
    creds = integ.get_creds(i)
    cfg = dict(i.config or {})
    today = dt.datetime.now(marketing.tz(ws)).date()
    since = today - dt.timedelta(days=days - 1)
    try:
        rows = meta_fetch(cfg["ad_account_id"], creds["access_token"], since, today)
    except FeedError as e:
        i.status, i.last_error = ("reconnect" if e.reconnect else "error"), str(e)
        return {"error": str(e), "rows": 0}
    p = platform_for(ws.id, META)
    n = 0
    for r in rows:
        try:
            day = dt.date.fromisoformat(r["date_start"])
            end = dt.date.fromisoformat(r.get("date_stop") or r["date_start"])
        except (KeyError, ValueError):
            continue
        vals = {"amount": float(r.get("spend") or 0), "impressions": int(float(r.get("impressions") or 0)),
                "clicks": int(float(r["inline_link_clicks"])) if r.get("inline_link_clicks") is not None else None,
                "platform_leads": _action(r.get("actions"), LEAD_ACTIONS), "messages": _action(r.get("actions"), MESSAGE_ACTIONS)}
        marketing.upsert_spend(ws.id, p.id, day, end, (r.get("campaign_name") or "Meta campaign")[:200], vals, origin=META)
        n += 1
    i.status, i.last_synced_at = "connected", utcnow()
    i.last_error = None
    if cfg.get("currency") and cfg["currency"] != (ws.currency or "INR"):
        i.last_error = f"This ad account is billed in {cfg['currency']}. Amounts are shown as Meta reports them, without converting to {ws.currency}."
    return {"rows": n}


def meta_connect(i: Integration, ws: Workspace, account_id: str, token: str, user_id) -> dict:
    try:
        acc = meta_verify(account_id, token)
    except FeedError as e:
        from app.core.errors import ApiError

        raise ApiError(422, "meta_ads_failed", str(e), {"access_token": str(e)}) from e
    integ.set_creds(i, {"access_token": token.strip()})
    i.config = {"ad_account_id": acc["ad_account_id"], "currency": acc["currency"]}
    i.account_label, i.mode, i.status, i.last_error, i.connected_by = f"{acc['name']} (act_{acc['ad_account_id']})", "live", "connected", None, user_id
    return meta_sync(i, ws, FIRST_DAYS)


# ---- Google Analytics 4 --------------------------------------------------------------------------------------------

def ga_fetch(token: str, property_id: str, since: dt.date, until: dt.date) -> list[tuple[dt.date, int]]:
    body = {"dateRanges": [{"startDate": since.isoformat(), "endDate": until.isoformat()}], "dimensions": [{"name": "date"}], "metrics": [{"name": "sessions"}],
            "dimensionFilter": {"filter": {"fieldName": "sessionDefaultChannelGroup", "stringFilter": {"value": "Organic Search"}}}, "limit": 1000}
    try:
        r = httpx.post(f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport", json=body, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    except httpx.HTTPError as e:
        raise FeedError("Couldn't reach Google Analytics just now. We'll try again later.") from e
    if r.status_code in (401,):
        raise FeedError("Google sign-in expired. Sign in with Google again.", reconnect=True)
    if r.status_code in (403, 404):
        raise FeedError("This Google account can't see that Analytics property. Check the property ID (Admin › Property details) and that you have Viewer access.", reconnect=True)
    if r.status_code >= 400:
        raise FeedError(f"Google Analytics answered: {r.text[:160]}")
    out = []
    for row in r.json().get("rows") or []:
        try:
            d = row["dimensionValues"][0]["value"]
            out.append((dt.date(int(d[:4]), int(d[4:6]), int(d[6:8])), int(float(row["metricValues"][0]["value"]))))
        except (KeyError, IndexError, ValueError):
            continue
    return out


def ga_sync(i: Integration, ws: Workspace, days: int = DAILY_DAYS) -> dict:
    pid = str((i.config or {}).get("property_id") or "")
    if not pid:
        return {"error": "Add your GA4 property ID first.", "rows": 0}
    today = dt.datetime.now(marketing.tz(ws)).date()
    try:
        token = integ._google_token(i)  # noqa: SLF001 (shared Google token refresh)
        rows = ga_fetch(token, pid, today - dt.timedelta(days=days - 1), today)
    except RuntimeError as e:  # refresh refused: _google_token already marked it reconnect
        return {"error": str(e), "rows": 0}
    except FeedError as e:
        i.status, i.last_error = ("reconnect" if e.reconnect else "error"), str(e)
        return {"error": str(e), "rows": 0}
    p = platform_for(ws.id, "seo")
    for day, sessions in rows:
        marketing.upsert_spend(ws.id, p.id, day, day, GA_CAMPAIGN, {"clicks": sessions}, origin=GA)
    i.status, i.last_error, i.last_synced_at = "connected", None, utcnow()
    return {"rows": len(rows)}


# ---- every day -----------------------------------------------------------------------------------------------------

def sync_due() -> dict:
    """Celery beat / run-jobs: bring in each connected feed once it is 6 hours old."""
    from app.core.tenant import tenant_scope

    now, done = utcnow(), {}
    rows = [(i.id, i.workspace_id, i.provider) for i in db.session.query(Integration).filter(Integration.provider.in_(tuple(PROVIDERS)), Integration.status.in_(("connected", "error")),
                                                                                         Integration.mode == "live")
            if not i.last_synced_at or now - i.last_synced_at >= dt.timedelta(hours=6)]
    from app.services.features import ws_has

    for iid, wid, prov in [r for r in rows if ws_has(r[1], "advanced_reports")]:
        try:
            with tenant_scope(wid):
                i, ws = db.session.get(Integration, iid), db.session.get(Workspace, wid)
                done[f"{wid}:{prov}"] = (meta_sync if prov == META else ga_sync)(i, ws)
                db.session.commit()
        except Exception as e:  # one workspace must never stop the others
            db.session.rollback()
            log.exception("marketing feed %s failed for %s", prov, wid)
            done[f"{wid}:{prov}"] = {"error": str(e)[:200]}
    return {"feeds": len(rows), "rows": sum(r.get("rows", 0) for r in done.values())}
