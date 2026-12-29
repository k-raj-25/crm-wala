"""Training workspace: a small practice copy of the CRM, made for one person while they train, and deleted when they finish.

It is a real workspace row (so every screen works on it unchanged) marked with `sandbox_of` = the company's workspace, owned by the
person training and holding only made-up data: a couple of projects, a handful of leads given to them, a few tasks. Row-level
security keeps it apart from the company's data both ways. Nothing in it reaches the outside world: WhatsApp messages, calls and
emails are recorded as practice and never sent (see `is_sandbox` uses in whatsapp, calling, mailbox, email and automation), and the
settings that could connect real services are closed (BLOCKED). The person's session points at the practice workspace while they
train (`enter`), and back at the company when they leave or finish (`leave`, `finish`). Deleting it is one row: everything in it
goes with ON DELETE CASCADE. Their training progress and timeline live in the company's workspace, so they survive the delete.
"""
from __future__ import annotations

import datetime as dt
import secrets
import uuid

from flask import g
from sqlalchemy import text

from app.core.tenant import bypass_scope, tenant_scope
from app.extensions import db
from app.models import (
    Activity, Call, Deal, Lead, Meeting, Note, Pipeline, PipelineStage, Project, Role, Task, Tower, Unit, User,
    UserSession, Workspace, WorkspaceMember,
)
from app.models.base import utcnow

# Permissions nobody has in a practice workspace: they connect or change real things (integrations, the team, billing, settings)
# or take data out. Everything else works as it does at work.
BLOCKED = frozenset({"integrations.manage", "team.manage", "roles.manage", "billing.manage", "settings.manage", "data.import",
                     "data.export", "audit.read", "automations.create", "automations.update", "automations.delete", "campaigns.manage"})
# Settings copied from the company so the practice workspace looks and reads the same (colours, text size, language, lead statuses).
COPIED_SETTINGS = ("lead_statuses", "appearance", "language", "hide_phones")
IDLE_AFTER = dt.timedelta(days=30)  # a practice workspace nobody opened for this long is cleared away (progress is kept)


def is_sandbox(workspace_id) -> bool:
    """True for a practice workspace. Cheap: the row is usually already in the session."""
    if not workspace_id:
        return False
    ws = db.session.get(Workspace, workspace_id if isinstance(workspace_id, uuid.UUID) else uuid.UUID(str(workspace_id)))
    return bool(ws is not None and ws.sandbox_of)


def current() -> bool:
    ws = getattr(g, "workspace", None)
    return bool(ws is not None and ws.sandbox_of)


def _lock(parent_id, user_id) -> None:
    """Serialise making/deleting one person's practice workspace, so two tabs (or a double click) can't race."""
    db.session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"sandbox:{parent_id}:{user_id}"})


def find(parent_id, user_id) -> Workspace | None:
    with bypass_scope():
        return db.session.query(Workspace).filter(Workspace.sandbox_of == parent_id, Workspace.owner_id == user_id).one_or_none()


def info(ws: Workspace | None) -> dict | None:
    if ws is None:
        return None
    s = (ws.settings or {}).get("sandbox") or {}
    return {"id": str(ws.id), "created_at": ws.created_at, "ready_at": s.get("ready_at"), "last_activity_at": ws.last_activity_at}


def create(parent: Workspace, user: User, member: WorkspaceMember) -> tuple[Workspace, bool]:
    """The person's practice workspace, made and filled with dummy data the first time. Returns (workspace, made_now)."""
    _lock(parent.id, user.id)
    existing = find(parent.id, user.id)
    if existing is not None:
        return existing, False
    now = utcnow()
    role = member.role
    with bypass_scope():
        ws = Workspace(
            id=uuid.uuid4(), name=f"{parent.name} · practice"[:160], slug=f"practice-{secrets.token_hex(6)}", owner_id=user.id,
            sandbox_of=parent.id, logo_url=parent.logo_url, brand_color=parent.brand_color, industry=parent.industry,
            timezone=parent.timezone, currency=parent.currency, locale=parent.locale, onboarding_completed_at=now,
            plan_key=parent.plan_key, subscription_status="active", last_activity_at=now,
            settings={k: v for k, v in (parent.settings or {}).items() if k in COPIED_SETTINGS},
        )
        db.session.add(ws)
        db.session.flush()
        if role.workspace_id is not None:  # a custom role belongs to the company; give the practice workspace a copy
            role = Role(workspace_id=ws.id, key=role.key, name=role.name, description=role.description, permissions=list(role.permissions), rank=role.rank)
            db.session.add(role)
            db.session.flush()
        db.session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role_id=role.id, created_at=member.created_at))
        db.session.flush()
    with tenant_scope(ws.id):
        snapshot = _fill(ws, user)
        ws.settings = {**(ws.settings or {}), "sandbox": {"ready_at": utcnow().isoformat(), **snapshot}}
        db.session.flush()
    return ws, True


def switch_session(workspace_id) -> None:
    """Point the person's current session (this device) at another workspace. The caller sends a fresh access cookie."""
    g.session.workspace_id = workspace_id


def delete(sandbox: Workspace) -> bool:
    """Delete one practice workspace and everything in it. Safe to call twice: the second call finds nothing and returns False."""
    parent_id, user_id, sid = sandbox.sandbox_of, sandbox.owner_id, sandbox.id
    _lock(parent_id, user_id)
    with bypass_scope():
        if db.session.query(Workspace.id).filter(Workspace.id == sid).first() is None:
            return False
        # other devices still on the practice workspace go back to the company instead of losing their session
        db.session.query(UserSession).filter(UserSession.workspace_id == sid).update({"workspace_id": parent_id}, synchronize_session=False)
        db.session.flush()
        db.session.execute(text("DELETE FROM workspaces WHERE id = :id AND sandbox_of IS NOT NULL"), {"id": sid})
        # forget the rows just deleted, so nothing tries to save them later in this request
        for obj in list(db.session.identity_map.values()):
            if obj is sandbox or getattr(obj, "workspace_id", None) == sid:
                db.session.expunge(obj)
    return True


def cleanup(now: dt.datetime | None = None) -> dict:
    """Daily: clear practice workspaces that are no longer needed. Their owner left the company, the owner switched practice off,
    or nobody opened them for IDLE_AFTER (progress and timeline are kept, and a fresh one is made if they come back)."""
    from app.services import training

    now = now or utcnow()
    removed = {"left": 0, "not_needed": 0, "idle": 0}
    with bypass_scope():
        rows = db.session.query(Workspace).filter(Workspace.sandbox_of.isnot(None)).all()
        parents = {w.id: w for w in db.session.query(Workspace).filter(Workspace.id.in_({r.sandbox_of for r in rows}))} if rows else {}
        for sb in rows:
            parent = parents.get(sb.sandbox_of)
            member = db.session.query(WorkspaceMember).filter_by(workspace_id=sb.sandbox_of, user_id=sb.owner_id, status="active").one_or_none()
            why = None
            if parent is None or parent.deleted_at is not None or member is None:
                why = "left"
            elif not training.settings_for(parent)["practice"]:
                why = "not_needed"
            elif (sb.last_activity_at or sb.created_at) < now - IDLE_AFTER:
                why = "idle"
            if why:
                delete(sb)
                if parent is not None and member is not None:
                    with tenant_scope(parent.id):
                        training.log(parent.id, sb.owner_id, "workspace_deleted", data={"why": why})
                removed[why] += 1
        db.session.commit()
    return removed


# ---- the dummy data -----------------------------------------------------------------------------------------------------

# Clearly made-up people: phone numbers in one fixed fake block and emails at example.com, which can never receive mail.
LEADS = [  # first, last, source, intent, bhk, budget lo, hi, area, status, follow-up in days (None = not set)
    ("Aman", "Practice", "99acres", "buy", "3 BHK", 1.8e7, 2.4e7, "Sector 50", "new", None),
    ("Bhavna", "Sample", "website", "buy", "2 BHK", 1.1e7, 1.5e7, "Sector 50", "new", 0),
    ("Chetan", "Demo", "walk_in", "rent", "2 BHK", 3.5e4, 5.0e4, "Sector 52", "contacted", 1),
    ("Divya", "Trial", "referral", "buy", "3 BHK", 2.0e7, 2.6e7, "Sector 50", "qualified", 2),
    ("Eshan", "Mock", "magicbricks", "buy", "4 BHK", 3.0e7, 3.8e7, "Sector 52", "contacted", -1),
    ("Farah", "Example", "instagram", "rent", "3 BHK", 5.0e4, 7.0e4, "Sector 50", "new", None),
]
LAYOUT = [("3 BHK", 1650, "North"), ("2 BHK", 1150, "East"), ("3 BHK", 1600, "South"), ("4 BHK", 2200, "West")]
# Practice Heights, Tower A: floor -> one letter per flat. s=for sale v=vacant d=sold b=booked r=rented
TOWER = {6: "svsv", 5: "sdvs", 4: "vsbs", 3: "sdsv", 2: "rsvs", 1: "svds", 0: "vsrv"}
CODES = {"s": "for_sale", "v": "vacant", "d": "sold", "b": "booked", "r": "rented"}


def _phone(i: int) -> str:
    return f"+91 55500 {i:05d}"  # 5xxxx is never an Indian mobile number


def _fill(ws: Workspace, user: User) -> dict:
    """A small, believable office: two projects, six leads given to the trainee, two clients, a deal, a site visit and three tasks.
    Returns what the practice tasks compare against (statuses and follow-ups as they started)."""
    from app.services.workspaces import create_default_pipeline

    now = utcnow()
    uid, wid = user.id, ws.id
    pipeline = create_default_pipeline(ws)
    stages = {s.name: s for s in db.session.query(PipelineStage).filter_by(pipeline_id=pipeline.id)}

    def ago(days: float) -> dt.datetime:
        return now - dt.timedelta(days=days)

    p1 = Project(workspace_id=wid, name="Practice Heights", developer="Sample Builders", kind="residential", stage="ready", city="Gurugram",
                 locality="Sohna Road", sector="Sector 50", owner_id=uid, amenities=["Clubhouse", "Gym", "Swimming pool", "Kids play area", "24x7 security"],
                 description="A made-up project for practice. Nothing here is real.", created_at=ago(90),
                 sizes=[{"label": b, "area_sqft": a, "floor_plan_file_id": None} for b, a in (("2 BHK", 1150), ("3 BHK", 1650), ("4 BHK", 2200))])
    p2 = Project(workspace_id=wid, name="Sample Greens", developer="Demo Developers", kind="residential", stage="under_construction", city="Gurugram",
                 locality="Golf Course Ext. Road", sector="Sector 52", owner_id=uid, amenities=["Clubhouse", "Jogging track", "Power backup"],
                 possession_date=(now + dt.timedelta(days=420)).date(), description="A made-up project for practice. Nothing here is real.", created_at=ago(60))
    db.session.add_all([p1, p2])
    db.session.flush()
    units: list[Unit] = []
    for p, tname, plan in ((p1, "Tower A", TOWER), (p2, "Tower 1", {3: "svss", 2: "vsvs", 1: "ssvs"})):
        t = Tower(workspace_id=wid, project_id=p.id, name=tname, floors=max(plan), has_ground=0 in plan, position=0, status="active")
        db.session.add(t)
        db.session.flush()
        for floor in sorted(plan):
            for pos, code in enumerate(plan[floor], start=1):
                bhk, area, facing = LAYOUT[(pos - 1) % len(LAYOUT)]
                status = CODES[code]
                price = round(area * (12500 + floor * 40) / 1e5) * 1e5
                units.append(Unit(workspace_id=wid, project_id=p.id, tower_id=t.id, floor=floor, position=pos, number=f"{pos:03d}" if floor == 0 else f"{floor}{pos:02d}",
                                  kind="apartment", bhk=bhk, area_sqft=area, facing=facing, status=status, status_changed_at=ago(20 + floor),
                                  sale_price=price if status in ("for_sale", "vacant", "sold", "booked") else None,
                                  monthly_rent=round(area * 50 / 500) * 500 if status == "rented" else None))
    db.session.add_all(units)
    db.session.flush()
    for_sale = [u for u in units if u.status == "for_sale"]

    clients = [Lead(workspace_id=wid, first_name=f, last_name=l, email=f"{f.lower()}.{l.lower()}@example.com", phone=_phone(50 + i), owner_id=uid,
                       source="referral", status="qualified", tags=["practice"], created_at=ago(40 - i * 10), last_contacted_at=ago(3 + i))
               for i, (f, l) in enumerate([("Gaurav", "Sample"), ("Hina", "Demo")])]
    db.session.add_all(clients)
    db.session.flush()

    leads: list[Lead] = []
    for i, (first, last, source, intent, bhk, lo, hi, area, status, follow) in enumerate(LEADS):
        interest = for_sale[i] if i in (0, 3) else None
        ld = Lead(workspace_id=wid, first_name=first, last_name=last, email=f"{first.lower()}.{last.lower()}@example.com", phone=_phone(i + 1), source=source,
                  status=status, owner_id=uid, intent=intent, property_type="apartment", bhk=bhk, budget_min=lo, budget_max=hi, location=area, locations=[area],
                  project_id=interest.project_id if interest else None, unit_id=interest.id if interest else None, created_at=ago(6 - i * 0.8),
                  last_contacted_at=None if status == "new" else ago(1 + i % 3), tags=["practice"],
                  next_follow_up_at=(now.replace(hour=11, minute=0, second=0, microsecond=0) + dt.timedelta(days=follow)) if follow is not None else None)
        db.session.add(ld)
        leads.append(ld)
    db.session.flush()
    for ld in leads:
        db.session.add(Activity(workspace_id=wid, type="created", title="Enquiry received", lead_id=ld.id, user_id=uid, occurred_at=ld.created_at))
        if ld.last_contacted_at:
            db.session.add(Activity(workspace_id=wid, type="call", title="Call logged — connected", lead_id=ld.id, user_id=uid, occurred_at=ld.last_contacted_at))
            db.session.add(Call(workspace_id=wid, direction="outbound", status="completed", outcome="connected", occurred_at=ld.last_contacted_at,
                                duration_seconds=180, user_id=uid, lead_id=ld.id, notes="Discussed budget and preferred floor.", created_at=ld.last_contacted_at))
            ld.last_activity_at = ld.last_contacted_at
    db.session.add(Note(workspace_id=wid, body="Wants an east-facing flat above the 3rd floor. Can visit on weekends.", author_id=uid, lead_id=leads[3].id, pinned=True, created_at=ago(1)))

    deal = Deal(workspace_id=wid, name=f"{clients[0].name} — {for_sale[-1].number}, {p1.name}", lead_id=clients[0].id, pipeline_id=pipeline.id,
                stage_id=stages["Site Visit"].id, value=float(for_sale[-1].sale_price or 0), currency=ws.currency or "INR", probability=stages["Site Visit"].probability,
                owner_id=uid, source="referral", status="open", created_at=ago(10), stage_entered_at=ago(4), unit_id=for_sale[-1].id, project_id=p1.id,
                expected_close_date=(now + dt.timedelta(days=20)).date(), last_activity_at=ago(2))
    db.session.add(deal)
    visit = now.replace(minute=0, second=0, microsecond=0) + dt.timedelta(days=1, hours=2)
    db.session.add(Meeting(workspace_id=wid, title=f"Site visit — {leads[3].name}, {for_sale[3].number}", kind="site_visit", starts_at=visit, ends_at=visit + dt.timedelta(minutes=45),
                           status="scheduled", organizer_id=uid, lead_id=leads[3].id, unit_id=for_sale[3].id, project_id=p1.id, location=f"{p1.name}, Gurugram"))
    today = now.replace(hour=12, minute=0, second=0, microsecond=0)
    for title, ld, off, prio, kind in [(f"Call back {leads[1].first_name} about the 2 BHK", leads[1], 0, "high", "follow_up"),
                                       (f"Send the brochure to {leads[2].first_name}", leads[2], -1, "medium", "follow_up"),
                                       (f"Confirm tomorrow's site visit with {leads[3].first_name}", leads[3], 0, "urgent", "task")]:
        db.session.add(Task(workspace_id=wid, title=title, assignee_id=uid, created_by=uid, due_at=today + dt.timedelta(days=off), priority=prio, status="todo", kind=kind, lead_id=ld.id))
    db.session.flush()
    return {"statuses": {str(ld.id): ld.status for ld in leads},
            "follow_ups": {str(ld.id): ld.next_follow_up_at.isoformat() if ld.next_follow_up_at else None for ld in leads}}
