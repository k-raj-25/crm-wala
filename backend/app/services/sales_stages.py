"""The sales funnel on Home: where every lead stands, worked out from what is already in the CRM (nothing extra to fill in).

    All leads -> Not connected | Connected -> Potential | Hot
    Potential and Hot each: Follow-up -> Site visit -> Negotiation -> Token paid -> Closed | Lost

- Connected: someone has dealt with the client: the lead is past New enquiry / Awaiting review, or it has an answered call,
  a completed meeting, a site visit that took place, or a deal. Contacted with only unanswered calls is still Not connected.
- Hot: lead score of 70 or more (the same line as the "Hot leads" view) or a "hot" tag. Marking a lead lost takes points off
  its score, so those are added back first: losing a hot lead doesn't turn it into a potential one.
- Site visit / Negotiation / Token paid: the furthest the lead got, from its site visits and from its deals' stage. Workspaces
  can rename stages, so a stage is recognised by its chance of closing (30 / 70 / 90 in the default pipeline).
  A lost deal counts for the stages it had passed before it was lost.
- Closed: a won deal. Lost: no open or won deal, and the lead is Lost / Not interested or its deal was lost.

The numbers and the lead list behind each number come from the same query (`facts`), so they always agree.
"""
from __future__ import annotations

import datetime as dt
import uuid
from bisect import bisect_right

from flask import g
from sqlalchemy import String, and_, case, cast, func, literal, not_, or_, select, union
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.dialects.postgresql import ARRAY

from app.core.errors import bad_request
from app.extensions import db
from app.models import Activity, Call, Deal, Lead, Meeting, PipelineStage, Unit
from app.models.base import utcnow
from app.services import attendance, lead_visibility
from app.services.marketing import BOOKING_PROBABILITY
from app.services.motivation import HOT_SCORE
from app.services.scoring import STATUS_POINTS

NOT_CONNECTED = ("new", "pending_review")
LOST = ("lost", "unqualified")
VISIT_PROBABILITY, NEGOTIATION_PROBABILITY = 30, 70  # "Site Visit" and "Negotiation" in the default pipeline
STAGES = ("follow_up", "site_visit", "negotiation", "token_paid", "closed")  # in order; a lead's `depth` is 1 to 5
KINDS = ("potential", "hot")
RANGES = {"today": 1, "7d": 7, "30d": 30}
RANG = (Call.deleted_at.is_(None), Call.status.notin_(("scheduled", "canceled", "ringing")))  # calls that were really tried
ANSWERED = and_(Call.status.in_(("completed", "in_progress")), func.coalesce(Call.outcome, "") != "no_answer")


def _pairs(ws: uuid.UUID):
    """Every lead-deal pair: made from the lead, or belonging to the client the lead became."""
    return union(
        select(Deal.lead_id.label("lead_id"), Deal.id.label("deal_id")).where(Deal.workspace_id == ws, Deal.lead_id.isnot(None)),
        select(Lead.id, Lead.converted_deal_id).where(Lead.workspace_id == ws, Lead.converted_deal_id.isnot(None)),
        select(Lead.id, Deal.id).join(Deal, Deal.contact_id == Lead.converted_contact_id).where(Lead.workspace_id == ws, Deal.workspace_id == ws),
    ).subquery()


def _met(ws: uuid.UUID, pairs):
    """Every meeting that took place with a lead, with when, and whether it was a site visit."""
    visit = and_(Meeting.kind == "site_visit", or_(Meeting.status == "completed", Meeting.starts_at <= utcnow()))
    held = [Meeting.workspace_id == ws, Meeting.deleted_at.is_(None), Meeting.status != "canceled", or_(visit, Meeting.status == "completed")]
    return union(
        select(Meeting.lead_id.label("lead_id"), visit.label("visit"), Meeting.starts_at.label("at")).where(*held, Meeting.lead_id.isnot(None)),
        select(Lead.id, visit, Meeting.starts_at).join(Meeting, Meeting.contact_id == Lead.converted_contact_id).where(Lead.workspace_id == ws, *held),
        select(pairs.c.lead_id, visit, Meeting.starts_at).join(Meeting, Meeting.deal_id == pairs.c.deal_id).where(*held),
    ).subquery()


def facts(ws: uuid.UUID):
    """One row per lead: connected, hot, depth (1-5), won and lost. Joined as whole sets, so it stays quick on large workspaces."""
    pairs = _pairs(ws)

    # a lost deal sits in the Lost stage; its timeline says which stages it left on the way there
    passed = (select(Activity.deal_id, func.max(PipelineStage.probability).label("probability"))
              .join(Deal, Deal.id == Activity.deal_id)
              .join(PipelineStage, and_(PipelineStage.pipeline_id == Deal.pipeline_id, PipelineStage.name == Activity.data["from"].astext, PipelineStage.kind == "open"))
              .where(Activity.workspace_id == ws, Activity.type.in_(("stage_changed", "lost")), Deal.status == "lost")
              .group_by(Activity.deal_id).subquery())
    probability = case((Deal.status == "lost", func.coalesce(passed.c.probability, 0)), else_=PipelineStage.probability)
    deals = (select(pairs.c.lead_id, func.bool_or(Deal.status == "won").label("won"), func.bool_or(Deal.status == "open").label("open"),
                    func.max(case((Deal.status == "won", 5),
                                  (or_(probability >= BOOKING_PROBABILITY, and_(Deal.status == "open", Unit.status.in_(("booked", "sold")))), 4),
                                  (probability >= NEGOTIATION_PROBABILITY, 3), (probability >= VISIT_PROBABILITY, 2), else_=1)).label("depth"))
             .join(Deal, Deal.id == pairs.c.deal_id).join(PipelineStage, PipelineStage.id == Deal.stage_id)
             .outerjoin(Unit, Unit.id == Deal.unit_id).outerjoin(passed, passed.c.deal_id == Deal.id)
             .where(Deal.deleted_at.is_(None)).group_by(pairs.c.lead_id).subquery())

    met_rows = _met(ws, pairs)
    met = select(met_rows.c.lead_id, func.bool_or(met_rows.c.visit).label("visited")).group_by(met_rows.c.lead_id).subquery()

    calls = (select(Call.lead_id, func.bool_or(ANSWERED).label("answered"))
             .where(Call.workspace_id == ws, Call.lead_id.isnot(None), *RANG)
             .group_by(Call.lead_id).subquery())
    # any call logged on a new lead turns it Contacted, answered or not, so Contacted alone doesn't count when nobody ever picked up
    talked = and_(Lead.status.notin_(NOT_CONNECTED), or_(Lead.status != "contacted", calls.c.lead_id.is_(None)))

    won = func.coalesce(deals.c.won, False)
    lost = and_(~won, ~func.coalesce(deals.c.open, False), or_(Lead.status.in_(LOST), deals.c.lead_id.isnot(None)))
    score = Lead.score - case({s: STATUS_POINTS[s] for s in LOST}, value=Lead.status, else_=0)
    return (select(Lead.id, won.label("won"), lost.label("lost"),
                   or_(talked, func.coalesce(calls.c.answered, False), met.c.lead_id.isnot(None), deals.c.lead_id.isnot(None)).label("connected"),
                   or_(score >= HOT_SCORE, Lead.tags.op("&&")(cast(["hot", "Hot"], ARRAY(String)))).label("hot"),
                   func.greatest(func.coalesce(deals.c.depth, 1), case((met.c.visited, 2), else_=1)).label("depth"),
                   func.coalesce(met.c.visited, False).label("visited"))
            .outerjoin(deals, deals.c.lead_id == Lead.id).outerjoin(met, met.c.lead_id == Lead.id).outerjoin(calls, calls.c.lead_id == Lead.id)
            .where(Lead.workspace_id == ws, Lead.deleted_at.is_(None)).subquery())


def first_contacted_at(leads: list[Lead]) -> dict[uuid.UUID, dt.datetime]:
    """When someone first got in touch with each lead, for the ones it happened to: the first outgoing call (pressing Call is enough,
    answered or not) or answered incoming one, the first meeting or deal, or when its status moved on. Every lead `facts` calls
    connected is in here, and also the ones that were only rung. Reads only these leads, so the leads list can ask for a page at a time."""
    ids = [lead.id for lead in leads]
    if not ids:
        return {}
    s, ws, now, pairs = db.session, g.workspace.id, utcnow(), _pairs(g.workspace.id)
    met = _met(ws, pairs)
    called = func.coalesce(Call.occurred_at, Call.created_at)
    rang = dict(s.query(Call.lead_id, func.min(called)).filter(Call.workspace_id == ws, Call.lead_id.in_(ids), *RANG, or_(Call.direction == "outbound", ANSWERED))
                .group_by(Call.lead_id).all())
    found = list(rang.items())
    found += s.query(met.c.lead_id, func.min(met.c.at)).filter(met.c.lead_id.in_(ids)).group_by(met.c.lead_id)
    found += (s.query(pairs.c.lead_id, func.min(Deal.created_at)).join(Deal, Deal.id == pairs.c.deal_id)
              .filter(pairs.c.lead_id.in_(ids), Deal.deleted_at.is_(None)).group_by(pairs.c.lead_id))
    talked = {lead.id: lead for lead in leads if lead.status not in NOT_CONNECTED or lead.last_contacted_at}
    if talked:
        moved = or_(Activity.type == "converted", and_(Activity.type == "status_changed", Activity.data["to"].astext.notin_(NOT_CONNECTED)))
        wrote = and_(Activity.type.in_(("email", "whatsapp")), Activity.user_id.isnot(None), not_(Activity.data.has_any(array(["campaign_id", "wa_marketing"]))))  # not a reply, a welcome, a campaign or a consent change
        steps = dict(s.query(Activity.lead_id, func.min(Activity.occurred_at)).filter(Activity.workspace_id == ws, Activity.lead_id.in_(talked), or_(moved, wrote))
                     .group_by(Activity.lead_id).all())
        for i, lead in talked.items():
            if i in steps:
                found.append((i, steps[i]))
            elif lead.status in NOT_CONNECTED:
                found.append((i, rang.get(i, lead.last_contacted_at)))
            elif lead.status != "contacted" or i not in rang:  # a call marks a lead Contacted without a line saying so; otherwise it was added like this
                found.append((i, lead.created_at))
    added, out = {lead.id: lead.created_at for lead in leads}, {}
    for i, at in found:
        out[i] = min(max(at, added[i]), out.get(i, now))  # never before the lead was added, never in the future
    return out


def ages(leads: list[Lead]) -> dict[uuid.UUID, dict]:
    """The two counters on every lead: days since it was added, and working days since the first contact (None until then).
    Both count from the next day, in the workspace's time zone; weekly offs and holidays come from Settings, Attendance."""
    zone, today, since = attendance.tz(g.workspace), attendance.today(g.workspace), first_contacted_at(leads)
    day = {i: at.astimezone(zone).date() for i, at in since.items()}
    cal, first = attendance.Calendar(attendance.settings_for(g.workspace)), min(day.values(), default=today)
    working = [d for d in (first + dt.timedelta(days=n) for n in range((today - first).days + 1)) if cal.working(d)]
    return {lead.id: {"age_days": (today - lead.created_at.astimezone(zone).date()).days,
                      "contacted_at": since[lead.id].isoformat() if lead.id in since else None,
                      "contacted_days": len(working) - bisect_right(working, day[lead.id]) if lead.id in since else None} for lead in leads}


def dates(preset: str | None, start: str | None, end: str | None) -> tuple[dt.date | None, dt.date | None]:
    """The first and last day asked for, in the workspace's own calendar: today, 7d, 30d, or chosen days."""
    today = attendance.today(g.workspace)
    if preset:
        if preset not in RANGES:
            raise bad_request("range must be today, 7d or 30d")
        return today - dt.timedelta(days=RANGES[preset] - 1), today
    try:
        a, b = (dt.date.fromisoformat(v) if v else None for v in (start, end))
    except ValueError:
        raise bad_request("Dates must look like 2026-12-28", "invalid_date")
    if a and b and a > b:
        raise bad_request("Start date must be before end date")
    return a, b


def created_between(start: dt.date | None, end: dt.date | None) -> list:
    """Leads that came in on those days, midnight to midnight in the workspace's time zone."""
    midnight = lambda d: dt.datetime.combine(d, dt.time(), attendance.tz(g.workspace))
    return [*([Lead.created_at >= midnight(start)] if start else []), *([Lead.created_at < midnight(end + dt.timedelta(days=1))] if end else [])]


def condition(key: str, start: str | None = None, end: str | None = None):
    """The leads behind one number, for the Leads list: all, connected, not_connected, potential, hot, or <potential|hot>.<stage>,
    <potential|hot>.<stage>.now (standing there today) and <potential|hot>.lost."""
    f = facts(g.workspace.id)
    c, parts = f.c, key.split(".")
    if key == "all":
        where = [literal(True)]
    elif key in ("connected", "not_connected"):
        where = [c.connected if key == "connected" else ~c.connected]
    elif parts[0] in KINDS and len(parts) <= 3:
        where = [c.connected, c.hot if parts[0] == "hot" else ~c.hot]
        if parts[1:] == ["lost"]:
            where.append(c.lost)
        elif len(parts) > 1 and parts[1] in STAGES and parts[2:] in ([], ["now"]):
            depth = STAGES.index(parts[1]) + 1
            where += [c.depth == depth, ~c.lost] if parts[2:] else [c.depth >= depth]
        elif len(parts) > 1:
            raise bad_request("Unknown funnel stage")
    else:
        raise bad_request("Unknown funnel stage")
    a, b = dates(None, start, end)
    return and_(Lead.id.in_(select(c.id).where(*where)), *created_between(a, b))


def standing(segment: str, stage: str | None):
    """The leads of one Pipeline filter. Dead leads (Lost) only show under `dead`, never among the active ones."""
    f = facts(g.workspace.id)
    c = f.c
    segments = {"all": [~c.lost], "connected": [~c.lost, c.connected], "not_connected": [~c.lost, ~c.connected], "dead": [c.lost],
                "potential": [~c.lost, c.connected, ~c.hot], "hot": [~c.lost, c.connected, c.hot]}
    if segment not in segments or (stage and stage not in ("not_connected", *STAGES)):
        raise bad_request("Unknown pipeline filter")
    at = [] if not stage else [~c.connected] if stage == "not_connected" else [c.connected, c.depth == STAGES.index(stage) + 1]
    return Lead.id.in_(select(c.id).where(*segments[segment], *at))


def journey(leads, segment: str) -> dict:
    """The numbers on top of Pipeline for a query of leads (search and filters applied, segment and stage not): how many leads each
    filter holds, and per stage how many stand there `now` and how many `reached` it, dead ones included, as in the Home funnel."""
    f = facts(g.workspace.id)
    # found once, up front: otherwise Postgres may search again for every lead, 10 seconds on 3,000 leads that were just imported
    chosen = leads.order_by(None).with_only_columns(Lead.id).cte("chosen").prefix_with("MATERIALIZED")
    c = f.c
    rows = db.session.execute(select(c.connected, c.hot, c.depth, c.lost, func.count()).join(chosen, chosen.c.id == c.id)
                              .group_by(c.connected, c.hot, c.depth, c.lost)).all()
    member = {"all": lambda conn, hot: True, "connected": lambda conn, hot: conn, "not_connected": lambda conn, hot: not conn,
              "potential": lambda conn, hot: conn and not hot, "hot": lambda conn, hot: conn and hot}
    counts = {k: sum(n for conn, hot, _, lost, n in rows if not lost and has(conn, hot)) for k, has in member.items()}
    counts["dead"] = sum(n for *_, lost, n in rows if lost)
    mine = [r for r in rows if segment in member and member[segment](r[0], r[1])]
    stages = [{"key": k, "now": sum(n for conn, _, depth, lost, n in mine if conn and depth == i and not lost),
               "reached": sum(n for conn, _, depth, _, n in mine if conn and depth >= i)} for i, k in enumerate(STAGES, 1)]
    if segment == "all":
        stages.insert(0, {"key": "not_connected", "now": counts["not_connected"], "reached": sum(n for *_, n in mine)})
    return {"segments": counts, "stages": stages if segment in member and segment != "not_connected" else []}


def first_of_each_stage(leads, n: int) -> tuple[list[uuid.UUID], int]:
    """For the board: the first `n` leads of every stage, in the order of the query, and how many leads there are in all."""
    f = facts(g.workspace.id)
    c = f.c
    stage, seen, ids = case((c.connected, c.depth), else_=0), {}, []
    rows = db.session.execute(leads.join(f, c.id == Lead.id).with_only_columns(Lead.id, stage)).all()
    for i, at in rows:
        seen[at] = seen.get(at, 0) + 1
        if seen[at] <= n:
            ids.append(i)
    return ids, len(rows)


def places(leads: list[Lead], with_deals: bool) -> dict[uuid.UUID, dict]:
    """Where each lead on a page of Pipeline stands, and the deal that moves it: the won one, else the furthest open one, else the last lost one."""
    ids, pairs = [lead.id for lead in leads], _pairs(g.workspace.id)
    c = facts(g.workspace.id).c
    out = {r.id: {"stage": "lost" if r.lost else STAGES[r.depth - 1] if r.connected else "not_connected", "hot": r.hot, "visited": r.visited, "deal": None}
           for r in db.session.execute(select(c.id, c.connected, c.hot, c.depth, c.lost, c.visited).where(c.id.in_(ids)))}
    if with_deals:
        rows = (db.session.query(pairs.c.lead_id, Deal).join(Deal, Deal.id == pairs.c.deal_id).join(PipelineStage, PipelineStage.id == Deal.stage_id)
                .filter(pairs.c.lead_id.in_(ids), Deal.deleted_at.is_(None)).order_by(case((Deal.status == "won", 0), (Deal.status == "open", 1), else_=2), PipelineStage.probability.desc(), Deal.closed_at.desc().nulls_last()))
        for i, d in rows:
            out[i]["deal"] = out[i]["deal"] or {"id": str(d.id), "pipeline_id": str(d.pipeline_id), "status": d.status, "lost_reason": d.lost_reason}
    return out


def funnel(start: dt.date | None, end: dt.date | None, owner: uuid.UUID | None = None) -> dict:
    """The counts for leads that came in between two days. A stage counts everyone who reached it (so each stage is a share of
    the one before); `now` is how many are standing there today."""
    f = facts(g.workspace.id)
    c = f.c
    rows = (db.session.query(c.connected, c.hot, c.depth, c.lost, func.count()).select_from(Lead).join(f, c.id == Lead.id)
            .filter(*lead_visibility.filters(), *([Lead.owner_id == owner] if owner else []), *created_between(start, end))
            .group_by(c.connected, c.hot, c.depth, c.lost).all())

    def pipeline(hot: bool) -> dict:
        mine = [(depth, lost, n) for conn, h, depth, lost, n in rows if conn and h == hot]
        return {"key": KINDS[hot], "total": sum(n for *_, n in mine), "lost": sum(n for _, lost, n in mine if lost),
                "stages": [{"key": k, "count": sum(n for d, _, n in mine if d >= i), "now": sum(n for d, lost, n in mine if d == i and not lost)}
                           for i, k in enumerate(STAGES, 1)]}

    total, connected = sum(r[-1] for r in rows), sum(r[-1] for r in rows if r[0])
    return {"from": start.isoformat() if start else None, "to": end.isoformat() if end else None, "total": total, "connected": connected,
            "not_connected": total - connected, "pipelines": [pipeline(False), pipeline(True)]}
