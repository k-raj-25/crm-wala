"""Demo data for four screens, added to a workspace that already exists (the dev server's demo company, or anyone's on a
test server): Reports › Marketing & ROI, Today's Plan (with its Performance tab), Learn & Grow, the Gurgaon societies and
Broker Requirements.

- Marketing & ROI: four months of spend (daily ad rows for Meta and Google, monthly portal packages, an SEO retainer),
  monthly budgets, and the CRM side to match: leads from each platform's sources, some of them visited, booked and bought.
- Today's Plan: the owner's mandatory daily tasks, a month of history for each person (done on time, late, missed, with
  start/pause times), their own and assigned tasks, and today's plan in progress.
- Learn & Grow: the existing learn demo (seeds/learn_demo.py), plus putting its video clips back after a server whose disk is
  wiped on every deploy (Render's free plan) has lost them.
- Societies: every named housing society and township in Gurgaon that OpenStreetMap has (seeds/data/gurgaon_societies.csv,
  see seeds/data/README.md), added as projects with their sector and the pin on Properties › Map. A society the workspace
  already has (same name, or the name with its builder in front) is left alone. Builder only where the map name says it.
- Broker Requirements: outside brokers' flats (sale and rent) and clients looking for flats, in every status, with updates,
  follow-ups (due, today, later; each a 9 AM task in Today's Plan) and a few marked shared. Their details end with "Demo data".

Everything is marked so it can be taken out again with `flask demo-data --remove`: demo leads carry the tag `demo`, demo tasks
and mandatory tasks end their description with "Demo data", spend rows share one import batch (so Undo import works too) and
budgets have the note "Demo data", societies carry the tag `demo` and end their description with "Demo data", broker requirements end their details with
"Demo data". Each part runs once per workspace (flags in `settings.demo_data`)."""
from __future__ import annotations

import csv
import datetime as dt
import random
import re
import uuid
from pathlib import Path

from sqlalchemy import or_

from app.extensions import db
from app.models import (
    Activity,
    BrokerRequirement,
    Company,
    Deal,
    FileAsset,
    Lead,
    LearnItem,
    LearnProgress,
    MarketingBudget,
    MarketingPlatform,
    MarketingSpend,
    Meeting,
    Pipeline,
    PipelineStage,
    Project,
    Role,
    Task,
    TaskRoutine,
    Tower,
    User,
    Workspace,
    WorkspaceMember,
)
from app.models.base import utcnow

VERSION = 1
PARTS = ("marketing", "plan", "learn", "societies", "brokers")
TAG = "demo"
MARK = "Demo data"
_BATCH_NS = uuid.UUID("6f1c2a9e-0d7b-4c55-9a51-3e2b8d1f4c70")


def batch_id(ws: Workspace) -> uuid.UUID:
    """The import batch every demo spend row of this workspace shares."""
    return uuid.uuid5(_BATCH_NS, str(ws.id))


def _flags(ws: Workspace) -> dict:
    return dict((ws.settings or {}).get("demo_data") or {})


def _set_flag(ws: Workspace, part: str, value) -> None:
    settings = dict(ws.settings or {})
    flags = dict(settings.get("demo_data") or {})
    if value is None:
        flags.pop(part, None)
    else:
        flags[part] = value
    settings["demo_data"] = flags
    ws.settings = settings


def _marked(text: str | None) -> str:
    return f"{text}\n\n{MARK}" if text else MARK


def team_of(ws: Workspace) -> tuple[User, list[User]]:
    """The owner and the active team, people who do the selling first."""
    owner = db.session.get(User, ws.owner_id)
    rows = (db.session.query(User, Role.key).join(WorkspaceMember, WorkspaceMember.user_id == User.id).join(Role, Role.id == WorkspaceMember.role_id)
            .filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active", User.deleted_at.is_(None)).all())
    order = {"manager": 0, "sales_rep": 1, "owner": 2, "admin": 3}
    team = [u for u, _ in sorted(rows, key=lambda r: (order.get(r[1], 4), r[0].created_at or utcnow()))]
    if owner and owner not in team:
        team.append(owner)
    return owner, team


# ==== Marketing & ROI =================================================================================================

MONTHS = 4  # this month and the three before it

# platform key: daily campaigns (name, ₹ a day, shape) or one package (name, ₹, months it covers, figures a month)
DAILY = {
    "meta_ads": [("Ireo Victory Valley — 3 BHK lead form", 950, "lead_form"), ("Godrej Aria — click to WhatsApp", 620, "whatsapp")],
    "google_ads": [("Search — 3 BHK Golf Course Ext. Road", 720, "search"), ("Search — New launches Sector 79", 380, "search")],
}
PACKAGES = {
    "99acres": ("Premium listing package", 42000, 1, {"impressions": 16000, "clicks": 420, "platform_leads": 58}),
    "magicbricks": ("Prime listing package", 30000, 1, {"impressions": 11000, "clicks": 300, "platform_leads": 40}),
    "seo": ("Website & SEO retainer", 18000, 1, {"impressions": 46000, "clicks": 2700}),
    "housing": ("Basic listing pack (3 months)", 24000, 3, {}),  # no figures from Housing: the report shows "Not added"
}
BUDGETS = {"meta_ads": 50000, "google_ads": 35000, "99acres": 42000, "magicbricks": 30000, "seo": 18000}
QUARTER_BUDGETS = {"housing": 24000}

# lead source: (platform key, leads a month, chance a lead turns out interested)
SOURCES = {
    "facebook_ads": ("meta_ads", 12, 0.28), "instagram": ("meta_ads", 5, 0.22), "google_ads": ("google_ads", 9, 0.4),
    "website": ("seo", 6, 0.45), "99acres": ("99acres", 9, 0.45), "magicbricks": ("magicbricks", 6, 0.4), "housing": ("housing", 3, 0.33),
}
FIRST = ["Aakash", "Bhavna", "Chirag", "Deepika", "Gaurav", "Heena", "Imran", "Jyoti", "Kartik", "Lavanya", "Manoj", "Nidhi", "Parth", "Rashmi",
         "Sahil", "Trisha", "Uday", "Vandana", "Yuvraj", "Zainab", "Abhinav", "Charu", "Dhruv", "Ekta", "Faisal", "Garima", "Hemant", "Ira",
         "Jatin", "Kavya", "Lokesh", "Mansi", "Neeraj", "Prachi", "Rakesh", "Shreya", "Tarun", "Urvashi", "Varun", "Aditi"]
LAST = ["Sharma", "Malhotra", "Arora", "Bansal", "Chopra", "Dutta", "Goyal", "Khurana", "Luthra", "Mehra", "Nagpal", "Oberoi", "Puri", "Sethi",
        "Talwar", "Wadhwa", "Ahuja", "Bajaj", "Gill", "Kohli", "Rana", "Sood", "Tandon", "Yadav"]
WANTS = [  # intent, bhk, budget lo, hi, area
    ("buy", "3 BHK", 2.0e7, 2.8e7, "Sector 67, Gurgaon"), ("buy", "3 BHK", 2.2e7, 3.0e7, "Golf Course Ext. Road"), ("buy", "2 BHK", 1.3e7, 1.8e7, "Sector 79, Gurgaon"),
    ("buy", "4 BHK", 3.2e7, 4.5e7, "Golf Course Ext. Road"), ("invest", None, 3.0e7, 6.0e7, "Business Park"), ("rent", "3 BHK", 5.5e4, 8.0e4, "Sector 67, Gurgaon"),
]


def _month_starts(today: dt.date, n: int) -> list[dt.date]:
    out, d = [], today.replace(day=1)
    for _ in range(n):
        out.append(d)
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return sorted(out)


def _month_end(d: dt.date) -> dt.date:
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def _add_months(d: dt.date, n: int) -> dt.date:
    m = d.month - 1 + n
    return d.replace(year=d.year + m // 12, month=m % 12 + 1, day=1)


def seed_marketing(ws: Workspace, owner: User, team: list[User], rnd: random.Random, now: dt.datetime) -> dict:
    from sqlalchemy.dialects.postgresql import insert

    from app.services import first_call, marketing, scoring

    if _flags(ws).get("marketing") == VERSION:
        return {"skipped": "already added"}
    z = marketing.tz(ws)
    today = now.astimezone(z).date()
    months = _month_starts(today, MONTHS)
    start = months[0]
    plats = {p.key: p for p in marketing.platforms(ws.id)}
    batch = batch_id(ws)

    # ---- spend and budgets -------------------------------------------------------------------------------------------
    spend_rows: list[dict] = []

    def row(p: MarketingPlatform, d0: dt.date, d1: dt.date, campaign: str, **vals) -> None:
        spend_rows.append({"id": uuid.uuid4(), "workspace_id": ws.id, "platform_id": p.id, "start_date": d0, "end_date": d1, "campaign": campaign,
                           "origin": "import", "import_batch": batch, "note": MARK, "created_by": owner.id, "created_at": now, "updated_at": now,
                           **{k: vals.get(k) for k in marketing.METRICS}})

    d = start
    while d <= today:
        weekend = d.weekday() >= 5
        for key, camps in DAILY.items():
            p = plats.get(key)
            if not p:
                continue
            for name, per_day, shape in camps:
                if shape == "whatsapp" and d < months[1]:
                    continue  # the WhatsApp campaign started a month in, so the chart has a step
                amt = round(per_day * rnd.uniform(0.78, 1.25) * (1.15 if weekend else 1.0))
                if shape == "search":
                    imp = int(amt * rnd.uniform(2.2, 3.2))
                    clicks = int(imp * rnd.uniform(0.045, 0.075))
                    row(p, d, d, name, amount=amt, impressions=imp, clicks=clicks, platform_leads=max(0, round(amt / rnd.uniform(380, 620))))
                else:
                    imp = int(amt * rnd.uniform(9, 14))
                    clicks = int(imp * rnd.uniform(0.008, 0.016))
                    msgs = int(clicks * rnd.uniform(0.25, 0.4)) if shape == "whatsapp" else None
                    row(p, d, d, name, amount=amt, impressions=imp, clicks=clicks, messages=msgs,
                        platform_leads=max(0, round(amt / rnd.uniform(240, 420))) if shape == "lead_form" else max(0, round((msgs or 0) * 0.3)))
        d += dt.timedelta(days=1)
    for key, (name, amount, span, figs) in PACKAGES.items():
        p = plats.get(key)
        if not p:
            continue
        m = start
        while m <= today:
            d1 = _month_end(_add_months(m, span - 1))
            vals = {k: int(v * span * rnd.uniform(0.85, 1.15)) for k, v in figs.items()}
            row(p, m, d1, name, amount=amount, **vals)
            m = _add_months(m, span)
    if spend_rows:
        db.session.execute(insert(MarketingSpend).values(spend_rows).on_conflict_do_nothing(constraint="uq_marketing_spend_row"))

    budgets = 0
    for m in months:
        for key, amount in BUDGETS.items():
            if key in plats:
                if key == "meta_ads" and m == months[-2]:
                    amount = 40000  # last month's Meta budget was smaller than what was spent
                db.session.add(MarketingBudget(workspace_id=ws.id, platform_id=plats[key].id, start_date=m, end_date=_month_end(m), amount=amount,
                                               note=MARK, created_by=owner.id))
                budgets += 1
    m = start
    while m <= today:
        for key, amount in QUARTER_BUDGETS.items():
            if key in plats:
                db.session.add(MarketingBudget(workspace_id=ws.id, platform_id=plats[key].id, start_date=m, end_date=_month_end(_add_months(m, 2)), amount=amount,
                                               note=MARK, created_by=owner.id))
                budgets += 1
        m = _add_months(m, 3)

    # ---- the CRM side: leads from those sources and what became of them ---------------------------------------------
    sellers = [u for u in team if u.id != owner.id] or [owner]
    pipeline = db.session.query(Pipeline).filter_by(workspace_id=ws.id).order_by(Pipeline.created_at).first()
    stages = db.session.query(PipelineStage).filter_by(pipeline_id=pipeline.id).order_by(PipelineStage.position).all() if pipeline else []
    won_stage = next((s for s in stages if s.kind == "won"), None)
    token_stage = max((s for s in stages if s.kind == "open"), key=lambda s: s.probability or 0, default=None)
    projects = db.session.query(Project).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None)).order_by(Project.created_at).all()
    taken = {k for (k,) in db.session.query(Lead.phone_key).filter(Lead.workspace_id == ws.id, Lead.deleted_at.is_(None), Lead.phone_key.isnot(None))}

    def phone() -> str:
        while True:
            n = f"7{rnd.randint(100000000, 999999999)}"
            if n not in taken:
                taken.add(n)
                return f"+91 {n[:5]} {n[5:]}"

    span_days = (today - start).days + 1
    counts = {"leads": 0, "site_visits": 0, "bookings": 0, "sales": 0}
    with first_call.paused():  # made-up leads don't start first-call clocks or alerts
        for src, (pkey, per_month, interest) in SOURCES.items():
            if pkey not in plats:
                continue
            n = round(per_month * span_days / 30 * rnd.uniform(0.9, 1.1))
            for _ in range(n):
                back = rnd.randint(0, span_days - 1)
                created = dt.datetime.combine(today - dt.timedelta(days=back), dt.time(rnd.randint(8, 21), rnd.randint(0, 59)), z).astimezone(dt.timezone.utc)
                if created > now:
                    created = now - dt.timedelta(minutes=rnd.randint(5, 300))
                age = (now - created).days
                intent, bhk, lo, hi, area = rnd.choice(WANTS)
                first, last = rnd.choice(FIRST), rnd.choice(LAST)
                owner_u = sellers[counts["leads"] % len(sellers)]
                proj = rnd.choice(projects) if projects and rnd.random() < 0.6 else None
                interested = age >= 2 and rnd.random() < interest
                visited = interested and age >= 4 and rnd.random() < 0.5
                booked = visited and age >= 6 and rnd.random() < 0.42
                sold = booked and age >= 9 and rnd.random() < 0.75
                if booked:
                    status = "converted"
                elif interested:
                    status = "qualified"
                elif age < 3:
                    status = "new"
                else:
                    status = rnd.choices(["contacted", "unqualified", "lost", "new"], weights=[45, 25, 20, 10])[0]
                contacted = created + dt.timedelta(minutes=rnd.randint(4, 180)) if status != "new" else None
                lead = Lead(workspace_id=ws.id, first_name=first, last_name=last, email=f"{first.lower()}.{last.lower()}{rnd.randint(1, 99)}@example.com",
                            phone=phone(), source=src, status=status, owner_id=owner_u.id, intent=intent, bhk=bhk, budget_min=lo, budget_max=hi, location=area,
                            property_type="office" if intent == "invest" else "apartment", project_id=proj.id if proj else None, tags=[TAG],
                            created_at=created, last_contacted_at=contacted, last_activity_at=contacted or created,
                            lost_reason="Budget too low" if status == "lost" else None)
                if status in ("new", "contacted", "qualified"):
                    lead.next_follow_up_at = now.replace(minute=0, second=0, microsecond=0) + dt.timedelta(days=rnd.choice([-2, -1, 0, 1, 2, 4]))
                lead.score, lead.score_reasons = scoring.score_lead(lead, 2 if interested else 0)
                db.session.add(lead)
                db.session.flush()
                counts["leads"] += 1
                db.session.add(Activity(workspace_id=ws.id, type="created", title="Enquiry received", lead_id=lead.id, user_id=owner_u.id, occurred_at=created, is_demo=True))
                if contacted:
                    db.session.add(Activity(workspace_id=ws.id, type="call", title="Call logged — connected", lead_id=lead.id, user_id=owner_u.id, occurred_at=contacted, is_demo=True))
                if visited:
                    when = created + dt.timedelta(days=rnd.randint(2, min(age, 10)), hours=rnd.randint(0, 6))
                    when = min(when, now - dt.timedelta(hours=2))
                    db.session.add(Meeting(workspace_id=ws.id, title=f"Site visit — {lead.name}" + (f", {proj.name}" if proj else ""), kind="site_visit",
                                           starts_at=when, ends_at=when + dt.timedelta(minutes=45), status="completed", organizer_id=owner_u.id, lead_id=lead.id,
                                           project_id=proj.id if proj else None, location=f"{proj.name}, Gurgaon" if proj else area,
                                           summary="Liked the layout. Discussing the payment plan with family."))
                    counts["site_visits"] += 1
                if booked and pipeline and (won_stage if sold else token_stage):
                    st = won_stage if sold else token_stage
                    opened = created + dt.timedelta(days=rnd.randint(5, max(6, min(age - 1, 25))))
                    opened = min(opened, now - dt.timedelta(hours=3))
                    closed = min(opened + dt.timedelta(days=rnd.randint(3, 15)), now - dt.timedelta(hours=1)) if sold else None
                    value = round((rnd.uniform(lo, hi) if intent != "rent" else rnd.uniform(1.6e7, 2.6e7)) / 1e5) * 1e5
                    deal = Deal(workspace_id=ws.id, name=f"{lead.name} — {bhk or 'Office'}" + (f", {proj.name}" if proj else ""), lead_id=lead.id, pipeline_id=pipeline.id,
                                stage_id=st.id, value=value, currency="INR", probability=100 if sold else (st.probability or 90), owner_id=owner_u.id, source=src,
                                status="won" if sold else "open", created_at=opened, closed_at=closed, stage_entered_at=closed or opened, tags=[TAG],
                                project_id=proj.id if proj else None, last_activity_at=closed or opened)
                    db.session.add(deal)
                    db.session.flush()
                    lead.converted_at, lead.converted_deal_id = opened, deal.id
                    db.session.add(Activity(workspace_id=ws.id, type="won" if sold else "stage_changed", title="Deal closed 🎉" if sold else f"Moved to {st.name}",
                                            deal_id=deal.id, lead_id=lead.id, user_id=owner_u.id, occurred_at=closed or opened, is_demo=True))
                    counts["bookings"] += 1
                    counts["sales"] += 1 if sold else 0
        db.session.flush()
    if not (ws.settings or {}).get("marketing"):  # a brokerage earns its commission, not the flat's price
        marketing.save_settings(ws, {"revenue_basis": "commission", "commission_pct": 2.0})
        _set_flag(ws, "marketing_settings", True)
    _set_flag(ws, "marketing", VERSION)
    return {"spend rows": len(spend_rows), "budgets": budgets, **counts}


# ==== Today's Plan ====================================================================================================

HISTORY_DAYS = 30
# title, description, assign (everyone | roles:<key,...>), days (None = every working day), due, target minutes, priority, link
ROUTINES = [
    ("Spend 30 minutes on 99acres responses", "Reply to every new 99acres response and add or update its lead.", "everyone", None, "11:00", 30, "high",
     "https://www.99acres.com"),
    ("Call back yesterday's missed calls", "Everyone who called and didn't get through gets a call back before lunch.", "everyone", None, "12:30", 20, "urgent", None),
    ("Post two fresh listings on MagicBricks", "Two new or refreshed listings with photos and the latest price.", "roles:sales_rep", ["mon", "wed", "fri"], "16:00", 25,
     "medium", "https://www.magicbricks.com"),
    ("Update today's site visits and remarks", "Every visit done today has its feedback and next follow-up date in the CRM.", "everyone", None, "19:00", 10, "high", None),
    ("Send the weekly pipeline update", "Hot buyers, bookings this week and what's stuck, for the owner.", "roles:manager", ["sat"], "17:30", 20, "medium", None),
]
OWN_TASKS = ["Call back {lead} about the floor plan", "Send brochure and price sheet to {lead}", "Confirm Saturday's site visit with {lead}",
             "Share loan eligibility checklist with {lead}", "Negotiation call with {lead}", "WhatsApp the payment plan to {lead}",
             "Check parking options for {lead}", "Follow up with {lead} after the visit"]
GIVEN_TASKS = ["Collect token cheque from {lead}", "Get KYC documents from {lead}", "Re-check the 3 BHK prices in Tower D-12",
               "Update vacant flats list for this week", "Call the society office about visitor passes"]
# chance a task is done on time, done late, missed (or left open past its deadline), for each person in turn
PROFILES = [(0.84, 0.12, 0.04), (0.66, 0.2, 0.14), (0.5, 0.24, 0.26), (0.74, 0.16, 0.1)]


def seed_plan(ws: Workspace, owner: User, team: list[User], rnd: random.Random, now: dt.datetime) -> dict:
    from app.services import attendance, daily_plan

    if _flags(ws).get("plan") == VERSION:
        return {"skipped": "already added"}
    members = daily_plan.active_members(ws.id)
    doers = [m for m in members if daily_plan._does_tasks(m) and m.role.key != "owner"]
    solo = not doers  # a one-person company: the owner gets the tasks so the screens have something to show
    working = daily_plan.working_days(ws)
    routines: list[TaskRoutine] = []
    for i, (title, desc, assign, days, due, target, prio, link) in enumerate(ROUTINES):
        mode, roles = ("roles", assign.split(":", 1)[1].split(",")) if assign.startswith("roles:") else ("everyone", [])
        if solo:
            if mode == "roles":
                continue
            mode = "people"
        r = TaskRoutine(workspace_id=ws.id, title=title, description=_marked(desc), assign_mode=mode, role_keys=roles,
                        user_ids=[str(owner.id)] if solo else [], days=[d for d in (days or working) if d in working] or list(working), due_time=due,
                        target_minutes=target, priority=prio, link=link, active=True, position=i, created_by=owner.id,
                        created_at=now - dt.timedelta(days=HISTORY_DAYS + 5))
        db.session.add(r)
        routines.append(r)
    db.session.flush()

    people = [m.user_id for m in members if daily_plan._does_tasks(m) and (solo or m.role.key != "owner")]
    order = {u.id: i for i, u in enumerate(team)}
    people.sort(key=lambda uid: order.get(uid, 99))
    profile = {uid: PROFILES[i % len(PROFILES)] for i, uid in enumerate(people)}
    givers = [u.id for u in team if u.id in {m.user_id for m in members if m.role.key in ("owner", "admin", "manager")}] or [owner.id]
    leads = (db.session.query(Lead).filter(Lead.workspace_id == ws.id, Lead.deleted_at.is_(None), Lead.status.notin_(("lost", "unqualified")))
             .order_by(Lead.created_at.desc()).limit(80).all())
    cal = attendance.Calendar(attendance.settings_for(ws))
    today = daily_plan.today(ws, now)
    leave = attendance._leaves(ws.id, people, today - dt.timedelta(days=HISTORY_DAYS), today) if people else {}
    made = {"mandatory": 0, "own": 0, "assigned": 0}

    def finish_task(t: Task, kind: str, due: dt.datetime, target_min: int | None) -> None:
        """Fills in how it went: done on time, done late, or missed / left open, with the clock's numbers."""
        p_on, p_late, _ = profile.get(t.assignee_id, PROFILES[1])
        x = rnd.random()
        work = int((target_min or rnd.choice([10, 15, 20, 30])) * 60 * rnd.uniform(0.6, 1.35))
        if due <= now:  # its deadline has passed
            if x < p_on:
                t.completed_at = due - dt.timedelta(minutes=rnd.randint(4, 150))
            elif x < p_on + p_late:
                t.completed_at = due + dt.timedelta(minutes=rnd.randint(8, 260))
            if t.completed_at and t.completed_at > now:
                t.completed_at = now - dt.timedelta(minutes=rnd.randint(1, 20))
            if t.completed_at:
                t.status = "completed"
                if rnd.random() < 0.85:  # most people use Start / Pause / Done; some just tick it
                    t.time_spent_seconds = work
                    t.started_at = t.completed_at - dt.timedelta(seconds=work + (rnd.randint(0, 40) * 60 if rnd.random() < 0.35 else 0))
            elif kind == "mandatory":
                t.status = "missed" if t.routine_day < today else "todo"
                if rnd.random() < 0.3:  # started, then got pulled away
                    t.time_spent_seconds = int(work * rnd.uniform(0.2, 0.6))
                    t.started_at = due - dt.timedelta(minutes=rnd.randint(30, 120))
            else:
                t.status = "todo" if rnd.random() < 0.6 else "in_progress"  # left open: overdue
                if t.status == "in_progress":
                    t.started_at = due - dt.timedelta(minutes=rnd.randint(20, 90))
                    t.time_spent_seconds = int(work * 0.4)
        else:  # later today or tomorrow
            if rnd.random() < 0.25 and due - now < dt.timedelta(hours=5):
                t.status, t.completed_at, t.time_spent_seconds = "completed", now - dt.timedelta(minutes=rnd.randint(5, 90)), work
                t.started_at = t.completed_at - dt.timedelta(seconds=work)
            else:
                t.status = "todo"

    for back in range(HISTORY_DAYS, -1, -1):
        day = today - dt.timedelta(days=back)
        if not cal.working(day):
            continue
        wd = daily_plan.WEEKDAYS[day.weekday()]
        start_of_day = daily_plan.day_bounds(ws, day)[0]
        for uid in people:
            lv = leave.get((uid, day))
            if lv is not None and not lv.half_day:
                continue
            for r in routines:
                if wd not in r.days or uid not in daily_plan.targets(r, members):
                    continue
                due = daily_plan.at_time(ws, day, r.due_time)
                t = Task(workspace_id=ws.id, title=r.title, description=r.description, assignee_id=uid, created_by=r.created_by, due_at=due, priority=r.priority,
                         status="todo", kind="task", routine_id=r.id, routine_day=day, mandatory=True, target_minutes=r.target_minutes, link=r.link,
                         time_spent_seconds=0, created_at=start_of_day + dt.timedelta(minutes=rnd.randint(5, 50)))
                finish_task(t, "mandatory", due, r.target_minutes)
                db.session.add(t)
                made["mandatory"] += 1
            for _ in range(rnd.randint(2, 4)):
                giver = rnd.choice(givers) if rnd.random() < 0.3 else uid
                given = giver != uid
                ld = rnd.choice(leads) if leads else None
                title = rnd.choice(GIVEN_TASKS if given else OWN_TASKS)
                if "{lead}" in title and ld is None:
                    title = "Update vacant flats list for this week"
                due = daily_plan.at_time(ws, day, f"{rnd.randint(11, 18):02d}:{rnd.choice(['00', '15', '30', '45'])}")
                t = Task(workspace_id=ws.id, title=title.format(lead=ld.first_name if ld else ""), description=MARK, assignee_id=uid, created_by=giver, due_at=due,
                         priority=rnd.choice(["medium", "medium", "high", "low", "urgent"]), status="todo", kind="follow_up" if ld and "{lead}" in title else "task",
                         lead_id=ld.id if ld and "{lead}" in title else None, time_spent_seconds=0,
                         created_at=start_of_day + dt.timedelta(hours=rnd.randint(3, 6)) if back else min(now, start_of_day + dt.timedelta(hours=4)))
                finish_task(t, "task", due, None)
                db.session.add(t)
                made["assigned" if given else "own"] += 1
    db.session.flush()

    # right now: one person has a clock running on a task of today's plan
    for uid in people[:2]:
        t = (db.session.query(Task).filter(Task.workspace_id == ws.id, Task.assignee_id == uid, Task.status == "todo", Task.due_at > now,
                                           Task.due_at < daily_plan.day_bounds(ws, today)[1]).order_by(Task.due_at).first())
        if t:
            t.status, t.started_at, t.timer_started_at = "in_progress", now - dt.timedelta(minutes=rnd.randint(8, 25)), now - dt.timedelta(minutes=rnd.randint(3, 8))
            t.time_spent_seconds = rnd.randint(2, 6) * 60
            break
    db.session.flush()
    _set_flag(ws, "plan", VERSION)
    return {"mandatory tasks": len(routines), **made}


# ==== Learn & Grow ====================================================================================================

def seed_learn(ws: Workspace, owner: User, team: list[User], rnd: random.Random, now: dt.datetime) -> dict:
    from app.seeds.learn_demo import seed_learn as add

    projects = db.session.query(Project).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None)).order_by(Project.created_at).all()
    return add(ws, owner, team, projects, rnd, now)


def restore_clips(ws: Workspace) -> int:
    """Puts the demo training clips back where storage lost them (a disk wiped on deploy). Returns how many it restored."""
    import io

    from app.seeds.learn_demo import MEDIA
    from app.services import storage

    store = storage.get_storage()
    n = 0
    for fa in db.session.query(FileAsset).filter(FileAsset.workspace_id == ws.id, FileAsset.doc_kind == "learn", FileAsset.deleted_at.is_(None)):
        src = MEDIA / fa.filename
        if not src.exists() or src.stat().st_size != fa.size_bytes:
            continue  # not one of ours
        if store.exists(fa.storage_key):
            continue
        store.put(fa.storage_key, io.BytesIO(src.read_bytes()), "video/mp4")
        n += 1
    return n


# ==== Gurgaon societies ================================================================================================

SOCIETIES_CSV = Path(__file__).parent / "data" / "gurgaon_societies.csv"
SOCIETY_NOTE = "Housing society in {where}. Location from OpenStreetMap (© OpenStreetMap contributors, ODbL)."


def _plain(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def societies() -> list[dict]:
    with SOCIETIES_CSV.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def seed_societies(ws: Workspace, owner: User, now: dt.datetime) -> dict:
    """Every Gurgaon society from the list as a project, pinned on the map. Skips names the workspace already has."""
    if _flags(ws).get("societies"):
        return {"skipped": "already added"}
    have = [_plain(n) for (n,) in db.session.query(Project.name).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None))]
    added = 0
    for r in societies():
        name = _plain(r["name"])
        if any(h == name or h.endswith(" " + name) or name.endswith(" " + h) for h in have):  # "Ireo Victory Valley" is "Victory Valley"
            continue
        where = f"{r['sector']}, Gurgaon" if r["sector"] else "Gurgaon"
        db.session.add(Project(
            workspace_id=ws.id, name=r["name"], developer=r["developer"] or None, kind="residential", stage="ready",
            country="India", state="Haryana", city="Gurgaon", sector=r["sector"] or None,
            address=f"{r['name']}, {where}, Haryana", owner_id=owner.id, tags=[TAG],
            description=_marked(SOCIETY_NOTE.format(where=where)),
            latitude=float(r["latitude"]), longitude=float(r["longitude"]), pin_status="auto",
            pin_label=f"{r['name']}, {where} (OpenStreetMap)", created_at=now,
        ))
        added += 1
    _set_flag(ws, "societies", VERSION)
    db.session.flush()
    return {"societies": added}


def remove_societies(ws: Workspace) -> int:
    """Societies the demo added that nobody has built on yet (no towers or flats)."""
    rows = db.session.query(Project).filter(Project.workspace_id == ws.id, Project.tags.any(TAG), Project.description.like(f"%{MARK}"),
                                            ~Project.id.in_(db.session.query(Tower.project_id).filter(Tower.workspace_id == ws.id))).all()
    for p in rows:
        db.session.delete(p)
    _set_flag(ws, "societies", None)
    return len(rows)


# ==== Broker Requirements ==============================================================================================

# kind, deal, broker, phone, firm, client, type, bhk, sqft, where, lo, hi, status, follow-up (days from today or None), details, updates
BROKERS = [
    ("needs_property", "sale", "Vikas Mehta", "9810011101", "Mehta Realty", "Mr & Mrs Khanna (NRI, Dubai)", "apartment", "3 BHK", 1900, "Sector 67; Golf Course Ext. Road",
     2.0e7, 2.6e7, "working", 0, "Ready to move only, high floor, east facing preferred. Client visits Gurgaon on the 20th.",
     ["Called Vikas, client wants 2 car parks", "Sent Ireo Victory Valley 3 BHK options on WhatsApp"]),
    ("has_property", "sale", "Neha Gupta", "9810011102", "Gupta Estates", "Mr Arora", "apartment", "3 BHK", 1850, "Ireo Victory Valley, Sector 67",
     None, 1.95e7, "new", 2, "14th floor, park facing, fully furnished, 2 covered parkings. Owner wants a quick sale.", []),
    ("has_property", "rent", "Rohan Sethi", "9810011103", "Sethi Properties", "Col. Bhatia", "apartment", "2 BHK", 1250, "DLF Phase 4",
     None, 4.5e4, "shared", 1, "Semi furnished, family only, available from the 1st.", ["Shared with two of our rent leads", "One lead wants a visit on Saturday"]),
    ("needs_property", "rent", "Pooja Singh", "9810011104", "Square Feet Realtors", "Expat family (bank CFO)", "apartment", "4 BHK", 3200, "Golf Course Road",
     None, 1.5e5, "new", -2, "Company lease, 2 years minimum, needs servant room and pet friendly society.", []),
    ("has_property", "sale", "Amit Chawla", "9810011105", "Chawla & Sons", None, "villa", "4 BHK", 4200, "Sector 57, Gurgaon",
     None, 5.2e7, "working", 5, "Independent floor with basement and terrace rights, freehold.", ["Owner open to 5 Cr", "Asked for floor plan and registry copy"]),
    ("needs_property", "sale", "Sanjay Kapoor", "9810011106", "Kapoor Associates", "Investor", "plot", None, None, "Sector 79; Sohna Road",
     1.0e7, 1.6e7, "new", 3, "Residential plot 150 to 250 sq yd, investment, no loan.", []),
    ("needs_property", "sale", "Ritu Bhalla", "9810011107", "Bhalla Homes", "Young couple, first home", "apartment", "2 BHK", 1200, "Sector 79, Gurgaon",
     1.2e7, 1.7e7, "shared", 4, "Under construction is fine if possession is within 18 months. Home loan approved.", ["Shared 2 BHK options from our inventory"]),
    ("has_property", "rent", "Kunal Arora", "9810011108", "Prime Property Hub", None, "office", None, 1500, "Udyog Vihar Phase 4",
     None, 1.2e5, "new", None, "Furnished office, 22 workstations, 2 cabins, power backup.", []),
    ("needs_property", "rent", "Meenakshi Rao", "9810011109", None, "Software engineer", "apartment", "3 BHK", 1700, "Sector 67; Sector 65",
     6.0e4, 8.0e4, "working", 1, "Moving from Bengaluru next month, near Golf Course Ext. Road.", ["Broker says the client can stretch to 85k for a furnished flat"]),
    ("has_property", "sale", "Harpreet Gill", "9810011110", "Gill Realty", "Mrs Malhotra", "apartment", "3 BHK", 2050, "Sector 65, Gurgaon",
     None, 2.4e7, "closed", None, "Corner flat, 9th floor.", ["Our lead Kartik Bansal liked it", "Token paid, deal done. Commission 50-50"]),
    ("needs_property", "sale", "Deepak Yadav", "9810011111", "Yadav Estates", "Doctor couple", "apartment", "4 BHK", 2800, "Golf Course Road",
     4.0e7, 5.5e7, "dropped", None, "Wanted a ready 4 BHK in a premium society.", ["Client bought through another broker"]),
    ("has_property", "rent", "Simran Kohli", "9810011112", "Kohli Realty", None, "shop", None, 450, "Sector 56 market",
     None, 8.5e4, "new", 7, "Ground floor shop on the main road, good for a pharmacy or café.", []),
]


def seed_brokers(ws: Workspace, owner: User, team: list[User], now: dt.datetime) -> dict:
    """A dozen broker requirements of both kinds, in every status, with updates and follow-ups (and their Today's Plan tasks)."""
    if _flags(ws).get("brokers"):
        return {"skipped": "already added"}
    from app.services import broker_requirements as svc

    today = svc.today(ws)
    sellers = [u for u in team if u.id != owner.id] or [owner]
    added = []
    for n, (kind, deal, name, phone, firm, client, ptype, bhk, sqft, where, lo, hi, status, due, details, notes) in enumerate(BROKERS):
        made = now - dt.timedelta(days=12 - n, hours=n % 5)
        who = sellers[n % len(sellers)]
        r = BrokerRequirement(workspace_id=ws.id, kind=kind, deal=deal, broker_name=name, broker_phone=f"+91 {phone[:5]} {phone[5:]}", broker_firm=firm, client_name=client,
                              property_type=ptype, bhk=bhk, area_sqft=sqft, location=where, price_min=lo, price_max=hi, details=_marked(details),
                              commission="50-50" if n % 3 == 0 else "1% each side" if n % 3 == 1 else None, status=status,
                              follow_up_date=today + dt.timedelta(days=due) if due is not None else None,
                              follow_up_time=dt.time(9 + n % 8, 30 if n % 2 else 0) if due is not None else None,
                              payment_terms=("cheque", "cash", None)[n % 3], owner_id=who.id, created_by=owner.id,
                              created_at=made, updated_at=made, closed_at=made + dt.timedelta(days=3) if status in ("closed", "dropped") else None)
        log = [{"at": made.isoformat(), "by": str(owner.id), "text": "Added"}]
        for i, text in enumerate(notes):
            log.append({"at": (made + dt.timedelta(days=i + 1, hours=2)).isoformat(), "by": str(who.id), "text": text})
        if status != "new":
            log.append({"at": (made + dt.timedelta(days=len(notes) + 1)).isoformat(), "by": str(who.id), "text": f"Status: New → {svc.STATUSES[status]}"})
        r.updates = log
        r.shared = []
        db.session.add(r)
        db.session.flush()
        svc.sync_task(r, ws)
        added.append(r)
    # put two of them in touch: Vikas's client fits Neha's flat
    vikas, neha = added[0], added[1]
    neha.shared = [{"type": "broker", "id": str(vikas.id), "label": f"{vikas.broker_name} · {svc.title(vikas)}", "at": (now - dt.timedelta(hours=5)).isoformat(),
                    "by": str(neha.owner_id)}]
    _set_flag(ws, "brokers", VERSION)
    db.session.flush()
    return {"broker requirements": len(added)}


def remove_brokers(ws: Workspace) -> int:
    rows = db.session.query(BrokerRequirement).filter(BrokerRequirement.workspace_id == ws.id, BrokerRequirement.details.like(f"%{MARK}")).all()
    tasks = [r.task_id for r in rows if r.task_id]
    if tasks:
        db.session.query(Task).filter(Task.id.in_(tasks)).delete(synchronize_session=False)
    for r in rows:
        db.session.delete(r)
    _set_flag(ws, "brokers", None)
    return len(rows)


# ==== together ========================================================================================================

def seed(ws: Workspace, parts=PARTS, now: dt.datetime | None = None) -> dict:
    """Adds the parts asked for that the workspace doesn't have yet. Call inside the workspace's tenant scope; doesn't commit."""
    now = now or utcnow()
    owner, team = team_of(ws)
    out: dict = {}
    if "marketing" in parts:
        out["marketing"] = seed_marketing(ws, owner, team, random.Random(f"{ws.id}:marketing"), now)
    if "plan" in parts:
        out["plan"] = seed_plan(ws, owner, team, random.Random(f"{ws.id}:plan"), now)
    if "learn" in parts:
        out["learn"] = seed_learn(ws, owner, team, random.Random(f"{ws.id}:learn"), now)
        restored = restore_clips(ws)
        if restored:
            out["learn clips restored"] = restored
    if "societies" in parts:
        out["societies"] = seed_societies(ws, owner, now)
    if "brokers" in parts:
        out["brokers"] = seed_brokers(ws, owner, team, now)
    return out


def remove(ws: Workspace, parts=PARTS) -> dict:
    """Takes the demo data out again. Call inside the workspace's tenant scope; doesn't commit."""
    out: dict = {}
    wid = ws.id
    if "marketing" in parts:
        ids = [i for (i,) in db.session.query(Lead.id).filter(Lead.workspace_id == wid, Lead.tags.any(TAG), Lead.email.like("%@example.com"))]
        deals = [i for (i,) in db.session.query(Deal.id).filter(Deal.workspace_id == wid, Deal.lead_id.in_(ids))] if ids else []
        if ids:
            db.session.query(Activity).filter(Activity.workspace_id == wid, or_(Activity.lead_id.in_(ids), Activity.deal_id.in_(deals or [uuid.uuid4()]))).delete(synchronize_session=False)
            db.session.query(Meeting).filter(Meeting.workspace_id == wid, Meeting.lead_id.in_(ids)).delete(synchronize_session=False)
            db.session.query(Task).filter(Task.workspace_id == wid, Task.lead_id.in_(ids), Task.description == MARK).delete(synchronize_session=False)
            db.session.query(Deal).filter(Deal.id.in_(deals or [uuid.uuid4()])).delete(synchronize_session=False)
            db.session.query(Lead).filter(Lead.id.in_(ids)).delete(synchronize_session=False)
        spend = db.session.query(MarketingSpend).filter(MarketingSpend.workspace_id == wid, MarketingSpend.import_batch == batch_id(ws)).delete(synchronize_session=False)
        budgets = db.session.query(MarketingBudget).filter(MarketingBudget.workspace_id == wid, MarketingBudget.note == MARK).delete(synchronize_session=False)
        out["marketing"] = {"leads": len(ids), "deals": len(deals), "spend rows": spend, "budgets": budgets}
        if _flags(ws).get("marketing_settings"):  # the commission setting came with the demo
            ws.settings = {k: v for k, v in (ws.settings or {}).items() if k != "marketing"}
            _set_flag(ws, "marketing_settings", None)
        _set_flag(ws, "marketing", None)
    if "plan" in parts:
        rids = [i for (i,) in db.session.query(TaskRoutine.id).filter(TaskRoutine.workspace_id == wid, TaskRoutine.description.like(f"%{MARK}"))]
        tasks = db.session.query(Task).filter(Task.workspace_id == wid, or_(Task.description == MARK, Task.routine_id.in_(rids or [uuid.uuid4()]))).delete(synchronize_session=False)
        db.session.query(TaskRoutine).filter(TaskRoutine.id.in_(rids or [uuid.uuid4()])).delete(synchronize_session=False)
        out["plan"] = {"mandatory tasks": len(rids), "tasks": tasks}
        _set_flag(ws, "plan", None)
    if "learn" in parts:
        from app.seeds import learn_demo
        from app.services import storage

        titles = {t.format(company=ws.name) for _, t, *_ in learn_demo.VIDEOS} | {r["title"] for r in learn_demo.LIBRARY} \
            | {t for t, *_ in learn_demo.SOCIETY_NOTES} | {g["title"] for g in learn_demo.SOCIETY_GUIDES}
        items = db.session.query(LearnItem).filter(LearnItem.workspace_id == wid, LearnItem.title.in_(titles)).all()
        files = [i.file_id for i in items if i.file_id]
        if items:
            db.session.query(LearnProgress).filter(LearnProgress.item_id.in_([i.id for i in items])).delete(synchronize_session=False)
            for i in items:
                db.session.delete(i)
        for fa in db.session.query(FileAsset).filter(FileAsset.id.in_(files)).all() if files else []:
            try:
                storage.get_storage().delete(fa.storage_key)
            except Exception:  # noqa: BLE001, S110 - a file already gone is fine
                pass
            db.session.delete(fa)
        extra = {(n, site) for n, site, *_ in learn_demo.EXTRA_BUILDERS}
        builders = db.session.query(Company).filter(Company.workspace_id == wid, Company.name.in_([n for n, _ in extra]), Company.domain.in_([d for _, d in extra]),
                                                    Company.deleted_at.is_(None)).delete(synchronize_session=False)
        settings = dict(ws.settings or {})
        settings["learn"] = {k: v for k, v in (settings.get("learn") or {}).items() if k != "demo"}
        ws.settings = settings
        out["learn"] = {"items": len(items), "builders": builders}
    if "societies" in parts:
        out["societies"] = remove_societies(ws)
    if "brokers" in parts:
        out["brokers"] = remove_brokers(ws)
    db.session.flush()
    return out
