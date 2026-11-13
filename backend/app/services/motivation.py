"""Motivation for the sales team: a money celebration with a cash-register sound when a deal is won, monthly targets,
a streak of working days, milestone badges, a leaderboard and a small pop-up for everyone else when a teammate wins.

The owner (or an admin) sets the company switches and the targets in Settings → Motivation (`Workspace.settings["motivation"]`).
Each person can turn the money rain, the sound or teammates' pop-ups off for themselves (`User.preferences["motivation"]`);
they can't turn on what the company has turned off.

Nothing new is stored per deal. Whether a deal was won before is read from its timeline (its "won" activities), so a deal
that is reopened and won again doesn't celebrate a second time, and a page refresh never celebrates anything.
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import case, func

from app.extensions import db
from app.models import Activity, Deal, Lead, User, Workspace, WorkspaceMember
from app.models.base import utcnow

DEFAULTS = {
    "celebrate": True,      # money rain + a card with the amount when a deal is won
    "sound": True,          # the cash-register sound with it
    "team_wins": True,      # a small pop-up for everyone else when a teammate wins a deal
    "leaderboard": True,    # everyone sees this month's leaders (off: only the owner and admins)
    "target_value": 0,      # monthly sales target for each person, in the workspace currency (0 = none)
    "target_deals": 0,      # monthly number of deals for each person (0 = none)
    "targets": {},          # per person: {user_id: {"value": n, "deals": n}}, overrides the two above
    "commission_rate": 0,   # commission each person earns on what they sell, in % of the deal value (0 = not shown)
    "commission_slabs": [], # higher rates once the month's sales pass a mark: [{"from": value, "rate": %}], lowest first
}
MAX_SLABS = 5
PERSONAL = ("celebrate", "sound", "team_wins")
# A teammate's win pops up for others only while it is this fresh, so someone opening the CRM later isn't flooded.
TEAM_WIN_WINDOW = dt.timedelta(minutes=10)
STREAK_DAYS = 60
LEAD_CLOSED = ("converted", "lost", "unqualified")  # lead statuses that are no longer being worked
HOT_SCORE = 70  # same line as the "Hot leads" view on Leads

# Milestone badges, earned for good from a person's won deals. (key, title, how it is earned, deals needed, value needed)
BADGES = [
    ("first_sale", "First sale", "Win your first deal", 1, 0),
    ("high_five", "High five", "Win 5 deals", 5, 0),
    ("perfect_ten", "Perfect 10", "Win 10 deals", 10, 0),
    ("silver_25", "Silver 25", "Win 25 deals", 25, 0),
    ("golden_50", "Golden 50", "Win 50 deals", 50, 0),
    ("crore_club", "Crore club", "Sell ₹1 crore in total", 0, 10_000_000),
    ("ten_crore_club", "10 crore club", "Sell ₹10 crore in total", 0, 100_000_000),
]


# ---------- settings ----------

def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("motivation") or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def save_settings(ws: Workspace, changes: dict) -> dict:
    cur = settings_for(ws)
    if "targets" in changes:
        targets = dict(cur["targets"])
        for uid, t in (changes.pop("targets") or {}).items():
            if t is None:
                targets.pop(str(uid), None)
            else:
                targets[str(uid)] = {"value": max(0, int(t.get("value") or 0)), "deals": max(0, int(t.get("deals") or 0))}
        cur["targets"] = targets
    if "commission_slabs" in changes:
        slabs = {}
        for x in changes.pop("commission_slabs") or []:
            f, r = max(0, int(x.get("from") or 0)), max(0.0, float(x.get("rate") or 0))
            if f > 0 and r > 0:
                slabs[f] = round(r, 2)  # one rate per mark; the later one wins
        cur["commission_slabs"] = [{"from": f, "rate": r} for f, r in sorted(slabs.items())][:MAX_SLABS]
    if "commission_rate" in changes:
        changes["commission_rate"] = round(max(0.0, float(changes["commission_rate"] or 0)), 2)
    ws.settings = {**(ws.settings or {}), "motivation": {**cur, **changes}}
    return settings_for(ws)


def personal_for(user: User) -> dict:
    mine = (user.preferences or {}).get("motivation") or {}
    return {k: bool(mine[k]) for k in PERSONAL if k in mine}


def save_personal(user: User, changes: dict) -> dict:
    """`changes` maps a switch to True/False, or None to follow the company again."""
    prefs = dict(user.preferences or {})
    mine = dict(prefs.get("motivation") or {})
    for k, v in changes.items():
        if k not in PERSONAL:
            continue
        if v is None:
            mine.pop(k, None)
        else:
            mine[k] = bool(v)
    prefs["motivation"] = mine
    user.preferences = prefs
    return personal_for(user)


def effective(ws: Workspace, user: User) -> dict:
    """What this person gets: on only when the company has it on and they haven't turned it off."""
    company, mine = settings_for(ws), personal_for(user)
    return {k: bool(company[k]) and mine.get(k, True) for k in PERSONAL}


def target_for(cfg: dict, user_id) -> dict:
    own = cfg["targets"].get(str(user_id))
    if own:
        return {"value": int(own.get("value") or 0), "deals": int(own.get("deals") or 0)}
    return {"value": int(cfg["target_value"] or 0), "deals": int(cfg["target_deals"] or 0)}


# ---------- commission ----------
# One rule, easy to say out loud: the rate for the month is the rate of the highest slab this month's sales reached, and it
# counts on the whole month's sales (not only on the part above the mark). Without slabs it is the one base rate.

def commission_on(cfg: dict) -> bool:
    return float(cfg.get("commission_rate") or 0) > 0 or bool(cfg.get("commission_slabs"))


def rate_at(cfg: dict, month_value: float) -> float:
    rate = float(cfg.get("commission_rate") or 0)
    for s in cfg.get("commission_slabs") or []:
        if month_value >= s["from"]:
            rate = max(rate, float(s["rate"]))
    return rate


def next_slab(cfg: dict, month_value: float) -> dict | None:
    cur = rate_at(cfg, month_value)
    for s in cfg.get("commission_slabs") or []:
        if s["from"] > month_value and float(s["rate"]) > cur:
            gap = s["from"] - month_value
            # what the higher rate adds on top once the mark is reached, on the whole month
            bonus = s["from"] * (float(s["rate"]) - cur) / 100
            return {"from": s["from"], "rate": float(s["rate"]), "gap": gap, "bonus": round(bonus, 2),
                    "pct": round(month_value / s["from"] * 100) if s["from"] else 0}
    return None


def _cut(value: float, rate: float) -> float:
    return round(value * rate / 100, 2)


def is_admin(permissions) -> bool:
    return "*" in permissions or "settings.manage" in permissions


# ---------- dates ----------

def _tz(ws: Workspace) -> ZoneInfo:
    try:
        return ZoneInfo(ws.timezone or "Asia/Kolkata")
    except Exception:  # noqa: BLE001 - an unknown zone name falls back to India
        return ZoneInfo("Asia/Kolkata")


def month_bounds(ws: Workspace, now: dt.datetime | None = None, back: int = 0) -> tuple[dt.datetime, dt.datetime]:
    """Start and end (UTC) of this month in the workspace's time zone, or of `back` months before it."""
    local = (now or utcnow()).astimezone(_tz(ws))
    y, m = local.year, local.month - back
    while m < 1:
        y, m = y - 1, m + 12
    start = dt.datetime(y, m, 1, tzinfo=_tz(ws))
    end = dt.datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=_tz(ws))
    return start.astimezone(dt.timezone.utc), end.astimezone(dt.timezone.utc)


def day_start(ws: Workspace, now: dt.datetime | None = None) -> dt.datetime:
    local = (now or utcnow()).astimezone(_tz(ws))
    return dt.datetime(local.year, local.month, local.day, tzinfo=_tz(ws)).astimezone(dt.timezone.utc)


# ---------- numbers ----------

def _won(ws: Workspace):
    return db.session.query(Deal).filter(Deal.workspace_id == ws.id, Deal.deleted_at.is_(None), Deal.status == "won")


def _value(ws: Workspace):
    # amounts in another currency are counted as deals but not added to the money, so targets stay in one currency
    return func.coalesce(func.sum(case((Deal.currency == ws.currency, Deal.value), else_=0)), 0)


def totals(ws: Workspace, owner_id, start: dt.datetime | None = None, end: dt.datetime | None = None, exclude=None) -> tuple[float, int]:
    q = _won(ws).filter(Deal.owner_id == owner_id)
    if start is not None:
        q = q.filter(Deal.closed_at >= start)
    if end is not None:
        q = q.filter(Deal.closed_at < end)
    if exclude is not None:
        q = q.filter(Deal.id != exclude)
    v, n = q.with_entities(_value(ws), func.count()).one()
    return float(v or 0), int(n or 0)


def best_month(ws: Workspace, owner_id, before: dt.datetime) -> float:
    """The most this person sold in any one month before `before` (last two years)."""
    tz = ws.timezone or "Asia/Kolkata"
    b = func.date_trunc("month", func.timezone(tz, Deal.closed_at))
    rows = (_won(ws).filter(Deal.owner_id == owner_id, Deal.closed_at < before, Deal.closed_at >= before - dt.timedelta(days=730))
            .with_entities(b, _value(ws)).group_by(b).all())
    return max((float(v or 0) for _, v in rows), default=0.0)


def streak(ws: Workspace, user_id, now: dt.datetime | None = None) -> int:
    """Days in a row this person did something in the CRM (a call, a note, a visit, an update). Today counts once
    they've done something; until then the streak from yesterday still stands."""
    now = now or utcnow()
    tz = _tz(ws)
    since = day_start(ws, now) - dt.timedelta(days=STREAK_DAYS)
    d = func.date(func.timezone(ws.timezone or "Asia/Kolkata", Activity.occurred_at))
    days = {r[0] for r in db.session.query(d).filter(Activity.workspace_id == ws.id, Activity.user_id == user_id, Activity.occurred_at >= since,
                                                     Activity.type != "system").distinct().all()}
    today = now.astimezone(tz).date()
    cur = today if today in days else today - dt.timedelta(days=1)
    n = 0
    while cur in days:
        n += 1
        cur -= dt.timedelta(days=1)
    return n


def badges(value: float, deals: int, currency: str) -> list[dict]:
    out = []
    for key, title, how, need_n, need_v in BADGES:
        if need_v and currency != "INR":
            continue  # crore milestones only make sense in rupees
        need = need_n or need_v
        have = deals if need_n else value
        out.append({"key": key, "title": title, "how": how, "earned": have >= need, "progress": min(1.0, have / need) if need else 1.0})
    return out


def _pct(have: float, want: float) -> int | None:
    return round(have / want * 100) if want else None


def _open_pipeline(ws: Workspace, owner_id) -> tuple[float, float, int]:
    """This person's open deals: total value, value weighted by each deal's chance of closing, and how many."""
    q = (db.session.query(Deal).filter(Deal.workspace_id == ws.id, Deal.deleted_at.is_(None), Deal.status == "open", Deal.owner_id == owner_id)
         .with_entities(_value(ws), func.coalesce(func.sum(case((Deal.currency == ws.currency, Deal.value * Deal.probability / 100), else_=0)), 0), func.count()))
    total, weighted, n = q.one()
    return float(total or 0), float(weighted or 0), int(n or 0)


def _wins(ws: Workspace, owner_id, start, end, limit: int = 12) -> list[dict]:
    rows = (_won(ws).filter(Deal.owner_id == owner_id, Deal.closed_at >= start, Deal.closed_at < end)
            .order_by(Deal.closed_at.desc()).limit(limit).all())
    return [{"id": str(d.id), "name": d.name, "value": float(d.value) if d.currency == ws.currency else 0.0,
             "closed_at": d.closed_at.isoformat() if d.closed_at else None} for d in rows]


def commission(ws: Workspace, cfg: dict, user_id, value: float, deals: int, today_value: float, start, now) -> dict | None:
    """Commission for this person this month, or None when the owner hasn't set a rate. Only ever sent to the person
    themselves (and it is worked out from their own deals), never in the leaderboard or a teammate's pop-up."""
    if not commission_on(cfg):
        return None
    rate = rate_at(cfg, value)
    total, weighted, n_open = _open_pipeline(ws, user_id)
    lstart, lend = month_bounds(ws, now, back=1)
    last_value, _ = totals(ws, user_id, lstart, lend)
    six, _ = month_bounds(ws, now, back=6)
    past_value, past_deals = totals(ws, user_id, six, start)
    # a usual deal: the last six months, or this month's while there is nothing before it
    avg = past_value / past_deals if past_deals else (value / deals if deals else 0)
    return {
        "rate": rate, "base_rate": float(cfg.get("commission_rate") or 0), "slabs": cfg.get("commission_slabs") or [],
        "earned": _cut(value, rate), "today": _cut(today_value, rate),
        # open deals at today's rate: likely = weighted by each deal's chance, possible = if every one of them closes
        "likely": _cut(weighted, rate), "possible": _cut(total, rate), "open_deals": n_open,
        "next_slab": next_slab(cfg, value), "last_month": _cut(last_value, rate_at(cfg, last_value)),
        "per_deal": _cut(avg, rate),
    }


# ---------- what each screen asks for ----------

def my_month(ws: Workspace, user: User) -> dict:
    cfg = settings_for(ws)
    now = utcnow()
    start, end = month_bounds(ws, now)
    value, deals = totals(ws, user.id, start, end)
    all_value, all_deals = totals(ws, user.id)
    target = target_for(cfg, user.id)
    best = best_month(ws, user.id, start)
    today_value, today_deals = totals(ws, user.id, day_start(ws, now))
    b = badges(all_value, all_deals, ws.currency)
    earned = [x for x in b if x["earned"]]
    nxt = next((x for x in b if not x["earned"]), None)
    return {
        "month": start.astimezone(_tz(ws)).strftime("%B"), "currency": ws.currency,
        "value": value, "deals": deals, "today": {"value": today_value, "deals": today_deals},
        "target": target, "value_pct": _pct(value, target["value"]), "deals_pct": _pct(deals, target["deals"]),
        "best_month": best, "is_best": value > best > 0,
        "streak": streak(ws, user.id, now), "badges": b, "earned": len(earned), "next_badge": nxt,
        "rank": rank_of(ws, user.id, start, end),
        "effective": effective(ws, user),
        "wins": _wins(ws, user.id, start, end),
        "commission": commission(ws, cfg, user.id, value, deals, today_value, start, now),
    }


def _board(ws: Workspace, start: dt.datetime, end: dt.datetime):
    v = _value(ws)
    return (_won(ws).filter(Deal.closed_at >= start, Deal.closed_at < end, Deal.owner_id.isnot(None))
            .with_entities(Deal.owner_id, v.label("value"), func.count().label("deals")).group_by(Deal.owner_id)
            .order_by(func.count().desc(), v.desc()))


def rank_of(ws: Workspace, user_id, start, end) -> int | None:
    for i, row in enumerate(_board(ws, start, end).all(), 1):
        if row.owner_id == user_id:
            return i
    return None


def _lead_counts(ws: Workspace) -> dict:
    """Per person: leads they are still working on, and how many of those are hot."""
    rows = (db.session.query(Lead.owner_id, func.count(), func.count().filter(Lead.score >= HOT_SCORE))
            .filter(Lead.workspace_id == ws.id, Lead.deleted_at.is_(None), Lead.owner_id.isnot(None), Lead.status.notin_(LEAD_CLOSED))
            .group_by(Lead.owner_id).all())
    return {o: (int(a), int(h)) for o, a, h in rows}


def leaderboard(ws: Workspace, user: User, limit: int = 5) -> dict:
    """This month's leaders by deals closed, showing work rather than money: active leads, deals closed and hot leads.
    Amounts never leave the server here, so nobody sees what a teammate earns."""
    start, end = month_bounds(ws)
    won = {r.owner_id: (int(r.deals), float(r.value or 0)) for r in _board(ws, start, end).all()}
    leads = _lead_counts(ws)
    members = {r[0] for r in db.session.query(WorkspaceMember.user_id).filter_by(workspace_id=ws.id, status="active").all()}
    people = [u for u in members if u in won or u in leads]
    key = lambda u: (won.get(u, (0, 0))[0], won.get(u, (0, 0))[1], leads.get(u, (0, 0))[1], leads.get(u, (0, 0))[0])
    people.sort(key=key, reverse=True)
    shown = people[:limit]
    if user.id in people and user.id not in shown:
        shown.append(user.id)
    names = {u.id: u for u in db.session.query(User).filter(User.id.in_(shown)).all()} if shown else {}
    out = []
    for uid in shown:
        u = names.get(uid)
        active, hot = leads.get(uid, (0, 0))
        out.append({"rank": people.index(uid) + 1, "user": {"id": str(uid), "name": u.name if u else "Someone", "avatar_url": u.avatar_url if u else None},
                    "closed": won.get(uid, (0, 0))[0], "active_leads": active, "hot_leads": hot, "me": uid == user.id})
    return {"month": start.astimezone(_tz(ws)).strftime("%B"), "rows": out,
            "team": {"closed": sum(n for n, _ in won.values()), "active_leads": sum(a for a, _ in leads.values()),
                     "hot_leads": sum(h for _, h in leads.values()), "people": len(people)}}


def _first_win(deal_id) -> bool:
    """True while the deal has been marked won only once (the "won" activity just written for it)."""
    n = db.session.query(func.count(Activity.id)).filter(Activity.deal_id == deal_id, Activity.type == "won").scalar() or 0
    return n <= 1


def _money(v: float, currency: str) -> str:
    if currency == "INR":
        if v >= 10_000_000:
            return f"₹{v / 10_000_000:.2f}".rstrip("0").rstrip(".") + " Cr"
        if v >= 100_000:
            return f"₹{v / 100_000:.2f}".rstrip("0").rstrip(".") + " L"
        return f"₹{v:,.0f}"
    return f"{currency} {v:,.0f}"


def celebration(ws: Workspace, deal: Deal, actor: User) -> dict | None:
    """What to celebrate right after `actor` marked `deal` won: None when the deal had been won before (reopened and won
    again), else the amount and a few short lines (first sale of the day, target progress, personal best, new badges)."""
    if deal.status != "won" or not _first_win(deal.id):
        return None
    owner = db.session.get(User, deal.owner_id) if deal.owner_id else actor
    owner = owner or actor
    mine = owner.id == actor.id
    first = owner.name.split(" ")[0] if owner.name else "They"
    cfg = settings_for(ws)
    now = utcnow()
    start, end = month_bounds(ws, now)
    lines: list[str] = []

    others_today = _won(ws).filter(Deal.closed_at >= day_start(ws, now), Deal.id != deal.id).count()
    all_value, all_deals = totals(ws, owner.id)
    if all_deals == 1:
        lines.append("Your first sale in the CRM!" if mine else f"{first}'s first sale in the CRM!")
    elif others_today == 0:
        lines.append("First sale of the day for the team")

    value, deals = totals(ws, owner.id, start, end)
    before_value, before_deals = value - (float(deal.value) if deal.currency == ws.currency else 0), deals - 1
    t = target_for(cfg, owner.id)
    month = start.astimezone(_tz(ws)).strftime("%B")
    if t["value"]:
        pct, was = _pct(value, t["value"]), _pct(before_value, t["value"])
        if pct >= 100 > was:
            lines.append(f"{month} target reached: {pct}%" if mine else f"{first} reached the {month} target: {pct}%")
        else:
            lines.append(f"{pct}% of the {month} target" + ("" if pct >= 100 else f", {_money(t['value'] - value, ws.currency)} to go"))
    elif t["deals"]:
        if deals >= t["deals"] > before_deals:
            lines.append(f"{month} target reached: {deals} of {t['deals']} deals")
        else:
            lines.append(f"{deals} of {t['deals']} deals this month")

    best = best_month(ws, owner.id, start)
    if best > 0 and value > best >= before_value:
        lines.append("New personal best month" if mine else f"A personal best month for {first}")

    was = {b["key"] for b in badges(all_value - (float(deal.value) if deal.currency == ws.currency else 0), all_deals - 1, ws.currency) if b["earned"]}
    new = [b for b in badges(all_value, all_deals, ws.currency) if b["earned"] and b["key"] not in was]

    if mine and commission_on(cfg) and deal.currency == ws.currency:
        # the person's own share, only on their own celebration (a teammate's pop-up never carries it)
        earned = _cut(value, rate_at(cfg, value)) - _cut(before_value, rate_at(cfg, before_value))
        if earned > 0:
            lines = lines[:2] + [f"{_money(earned, ws.currency)} commission for you"]

    return {
        "deal_id": str(deal.id), "name": deal.name, "value": float(deal.value), "currency": deal.currency,
        "owner": {"id": str(owner.id), "name": owner.name}, "mine": mine,
        "lines": lines[:3], "badges": [{"key": b["key"], "title": b["title"]} for b in new],
    }


def team_wins(ws: Workspace, user: User, since: dt.datetime | None) -> list[dict]:
    """Deals teammates won since `since` (never more than a few minutes back), for the small pop-up everyone else gets."""
    now = utcnow()
    floor = now - TEAM_WIN_WINDOW
    since = max(since, floor) if since else floor
    rows = (db.session.query(Activity, Deal).join(Deal, Deal.id == Activity.deal_id)
            .filter(Activity.workspace_id == ws.id, Activity.type == "won", Activity.occurred_at > since, Deal.status == "won",
                    Deal.deleted_at.is_(None), Deal.owner_id.isnot(None), Deal.owner_id != user.id,
                    (Activity.user_id.is_(None)) | (Activity.user_id != user.id))
            .order_by(Activity.occurred_at.asc()).limit(5).all())
    if not rows:
        return []
    names = dict(db.session.query(User.id, User.name).filter(User.id.in_({d.owner_id for _, d in rows})).all())
    out = []
    for a, d in rows:
        earlier = db.session.query(func.count(Activity.id)).filter(Activity.deal_id == d.id, Activity.type == "won", Activity.occurred_at < a.occurred_at).scalar()
        if earlier:
            continue  # reopened and won again: it was celebrated the first time
        out.append({"id": str(a.id), "deal_id": str(d.id), "name": d.name, "value": float(d.value), "currency": d.currency,
                    "owner": {"id": str(d.owner_id), "name": names.get(d.owner_id) or "A teammate"}, "at": a.occurred_at.isoformat()})
    return out


def members(ws: Workspace) -> list[dict]:
    rows = (db.session.query(User.id, User.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active").order_by(User.name).all())
    return [{"id": str(i), "name": n} for i, n in rows]


def parse_since(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    try:
        t = dt.datetime.fromisoformat(raw.strip().replace(" ", "+").replace("Z", "+00:00"))  # a "+" in a URL can arrive as a space
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
