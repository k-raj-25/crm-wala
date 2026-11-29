"""Demo content for Learn & Grow: JJ's training videos (short clips that ship in learn_media/), the starter Real Estate
Learning guides plus a few of the company's own, team notes for each society, some builder details for the Builders
filters, and who has watched or read what, so the overview and Team progress have something to show.

Used by `flask seed-demo` for the demo workspace, and by `flask seed-learn-demo` to add the same content to a workspace
that already exists. It runs once per workspace (flag `settings.learn.demo`)."""
from __future__ import annotations

import datetime as dt
import io
import random
from pathlib import Path

from app.extensions import db
from app.models import Company, FileAsset, LearnItem, LearnProgress, Project, User, Workspace
from app.models.base import utcnow
from app.services import learn_library, storage

MEDIA = Path(__file__).parent / "learn_media"
VERSION = 1

# clip file, title, category, minutes, description, audience (empty = everyone)
VIDEOS = [
    ("first-week.mp4", "JJ: Your first week at {company}", "Getting started", 6,
     "Who we are, what your first week looks like, and the three projects to learn first.", []),
    ("first-call.mp4", "JJ: The first call script", "Calling and follow-ups", 8,
     "Open the call, ask budget, size and area, and book the site visit in under five minutes.", []),
    ("follow-ups.mp4", "JJ: Following up without being pushy", "Calling and follow-ups", 7,
     "A simple call, WhatsApp, wait rhythm that keeps buyers warm.", []),
    ("site-visit.mp4", "JJ: Running a great site visit", "Site visits", 10,
     "Before, during and after: the checklist JJ uses on every visit.", []),
    ("objections.mp4", "JJ: Handling price objections", "Closing deals", 9,
     "What to say to \"too expensive\" without reaching for a discount.", []),
    ("discounts.mp4", "JJ: Approving discounts and holds", "Closing deals", 6,
     "For managers: when to approve a discount or a hold, and how to record it.", ["manager"]),
    ("inventory.mp4", "JJ: Keeping flats and inventory up to date", "For assistants", 5,
     "Daily inventory updates: status, owner, tenant and the latest price list.", ["admin", "manager", "viewer"]),
]

# the company's own library items, next to the starter guides
LIBRARY = [
    {"category": "Sales training", "kind": "article", "minutes": 3, "title": "Our 10-minute callback rule",
     "description": "Every new enquiry gets a call within 10 minutes. Here is how we make that happen.",
     "body": "Buyers who get a call within 10 minutes book a site visit about twice as often as buyers called the next day.\n\n"
             "## What we do\n- The CRM gives each new enquiry to the next person in line and starts a clock.\n"
             "- If you can't call in 10 minutes, press Pass so the next person gets it.\n"
             "- Missed calls get a WhatsApp right away: \"Hi, this is {company}. When is a good time to talk?\"\n\n"
             "## What managers check\n1. The First call report every morning.\n2. Any enquiry still not called after an hour."},
    {"category": "Useful resources", "kind": "link", "minutes": None, "title": "DTCP Haryana (master plans and licences)",
     "description": "Town and Country Planning Haryana: Gurugram master plan, licences and approved layouts.", "url": "https://tcpharyana.gov.in"},
    {"category": "Property knowledge", "kind": "article", "minutes": 4, "title": "Golf Course Extension Road at a glance",
     "description": "The sectors, landmarks and travel times buyers ask about.",
     "body": "Golf Course Extension Road runs from Sector 56 to Sohna Road through Sectors 58 to 67.\n\n"
             "## What buyers like\n- Wide roads and newer societies.\n- Easy reach to Golf Course Road, Sohna Road and the Southern Peripheral Road.\n"
             "- Schools and hospitals in nearby sectors.\n\n## What buyers ask\n- Travel time to Cyber City at rush hour (about 30 to 45 minutes).\n"
             "- Water supply and power backup in the society.\n- Which projects are ready to move in."},
]

# society notes, written for any project; {name} is the society
SOCIETY_NOTES = [
    ("Clubhouse and amenities timings", 2, "Clubhouse 6 AM to 10 PM. Pool closed on Mondays for cleaning. Gym is free for residents; guests pay at the desk."),
    ("Parking and visitor rules", 2, "Two covered slots with every 3 BHK and 4 BHK, one with a 2 BHK.\n\n- Visitors park at the gate and get a pass.\n- For a site visit, call the security desk 30 minutes before."),
    ("What buyers ask most here", 3, "- Maintenance: about ₹4 per sq ft a month.\n- Power backup: full for lifts and common areas, 5 kW for each flat.\n- Water: municipal plus borewell, no shortage last summer.\n- Schools nearby: two within 3 km."),
    ("Best flats to show first", 2, "Start with an east-facing flat on a middle floor; buyers like the light and the view. Keep a park-facing corner flat for serious buyers."),
]
SOCIETY_GUIDES = [
    {"category": "How to judge a society", "kind": "article", "minutes": 4, "title": "Checking a society in 15 minutes",
     "description": "What to look at on any visit, so you can answer buyers with confidence.",
     "body": "## At the gate\n- How security checks visitors.\n- Is the entry road wide and lit?\n\n## Inside\n- Are lifts, lobbies and the clubhouse clean and working?\n"
             "- Talk to one resident or guard: water, power cuts, maintenance.\n\n## Write it down\nAdd what you learn as a note on the society, so the whole team knows."},
]

# builder: (size, annual revenue in rupees, industry) for the Builders filters
BUILDER_DETAILS = {
    "DLF": ("Large", 6.4e10, "Real estate developer"), "Godrej Properties": ("Large", 3.0e10, "Real estate developer"),
    "Sobha": ("Large", 3.3e10, "Real estate developer"), "Tata Housing": ("Large", 1.5e10, "Real estate developer"),
    "M3M India": ("Medium", 2.0e10, "Real estate developer"), "Ireo": ("Medium", 8.0e9, "Real estate developer"),
}
EXTRA_BUILDERS = [  # builders with no project in the CRM yet, so "Projects in the CRM: No" finds something
    ("Signature Global", "signatureglobal.in", "Gurugram, IN", "Medium", 1.2e10, "Affordable housing"),
    ("Elan Group", "elangroup.in", "Gurugram, IN", "Small", 3.5e9, "Commercial developer"),
]


def _store_clip(ws: Workspace, filename: str, user_id) -> FileAsset | None:
    path = MEDIA / filename
    if not path.exists():
        return None
    data = path.read_bytes()
    key = storage.new_key(ws.id, filename)
    storage.get_storage().put(key, io.BytesIO(data), "video/mp4")
    fa = FileAsset(workspace_id=ws.id, filename=filename, storage_key=key, mime_type="video/mp4", size_bytes=len(data), uploaded_by=user_id, doc_kind="learn")
    db.session.add(fa)
    db.session.flush()
    return fa


def _builders(ws: Workspace, owner_id, now: dt.datetime) -> None:
    rows = {c.name: c for c in db.session.query(Company).filter(Company.workspace_id == ws.id, Company.deleted_at.is_(None))}
    for name, (size, revenue, industry) in BUILDER_DETAILS.items():
        c = rows.get(name)
        if c:
            c.size = c.size or size
            c.annual_revenue = c.annual_revenue or revenue
            c.industry = c.industry or industry
            c.last_activity_at = c.last_activity_at or now - dt.timedelta(days=random.Random(name).randint(1, 40))
    for name, site, loc, size, revenue, industry in EXTRA_BUILDERS:
        if name not in rows:
            db.session.add(Company(workspace_id=ws.id, name=name, website=f"https://{site}", domain=site, location=loc, size=size, annual_revenue=revenue,
                                   industry=industry, owner_id=owner_id, created_at=now - dt.timedelta(days=random.Random(name).randint(20, 120))))


def seed_learn(ws: Workspace, owner: User, team: list[User], projects: list[Project], rnd: random.Random | None = None, now: dt.datetime | None = None) -> dict:
    """Adds the demo content to `ws` once (call inside the workspace's tenant scope). `team` is the people whose progress to fill in;
    earlier people in the list have watched and read more. Doesn't commit."""
    rnd = rnd or random.Random(7)
    now = now or utcnow()
    if (ws.settings or {}).get("learn", {}).get("demo") == VERSION:
        return {"skipped": "already added"}
    company = ws.name
    pos = 0
    training: list[LearnItem] = []
    for n, (clip, title, cat, minutes, desc, audience) in enumerate(VIDEOS):
        fa = _store_clip(ws, clip, owner.id)
        pos += 1
        it = LearnItem(workspace_id=ws.id, section="training", category=cat, title=title.format(company=company), description=desc, kind="video",
                       file_id=fa.id if fa else None, audience=audience, minutes=minutes, position=pos, created_by=owner.id,
                       created_at=now - dt.timedelta(days=30 - n * 3, hours=rnd.randint(0, 8)))
        db.session.add(it)
        training.append(it)

    learn_library.ensure_starter(ws, commit=False)
    last = max([i.position for i in db.session.query(LearnItem).filter(LearnItem.workspace_id == ws.id, LearnItem.section == "library")] or [0])
    for n, row in enumerate(LIBRARY, start=1):
        db.session.add(LearnItem(workspace_id=ws.id, section="library", position=last + n, created_by=owner.id, audience=[], created_at=now - dt.timedelta(days=6 - n),
                                 **{**row, "body": row.get("body", "").format(company=company) or None}))

    for n, g in enumerate(SOCIETY_GUIDES, start=1):
        db.session.add(LearnItem(workspace_id=ws.id, section="society", position=n, created_by=owner.id, audience=[], created_at=now - dt.timedelta(days=12), **g))
    notes = 0
    for p in projects[:3]:
        for n, (title, minutes, body) in enumerate(SOCIETY_NOTES[: 4 if p.kind != "commercial" else 2], start=1):
            db.session.add(LearnItem(workspace_id=ws.id, section="society", project_id=p.id, category="Society notes", title=title, kind="article", body=body,
                                     minutes=minutes, position=n, created_by=rnd.choice(team).id if team else owner.id, audience=[],
                                     created_at=now - dt.timedelta(days=rnd.randint(2, 25))))
            notes += 1
    db.session.flush()

    # who has watched or read what: earlier people in `team` are further along
    library = db.session.query(LearnItem).filter(LearnItem.workspace_id == ws.id, LearnItem.section == "library").order_by(LearnItem.position).all()
    share = [(0.9, 0.5), (0.7, 0.35), (0.45, 0.2), (0.15, 0.05), (0.0, 0.0)]
    done = 0
    had = set(db.session.query(LearnProgress.item_id, LearnProgress.user_id).filter(LearnProgress.workspace_id == ws.id))  # e.g. guides read before a re-seed
    for i, u in enumerate(team):
        t_share, l_share = share[min(i, len(share) - 1)]
        for items, frac in ((training, t_share), (library, l_share)):
            for it in items[: round(len(items) * frac)]:
                if (it.id, u.id) in had:
                    continue
                had.add((it.id, u.id))
                db.session.add(LearnProgress(workspace_id=ws.id, item_id=it.id, user_id=u.id, completed_at=now - dt.timedelta(days=rnd.randint(0, 20), hours=rnd.randint(0, 10))))
                done += 1

    _builders(ws, owner.id, now)
    settings = dict(ws.settings or {})
    settings["learn"] = {**settings.get("learn", {}), "demo": VERSION}
    ws.settings = settings
    db.session.flush()
    return {"videos": len(training), "library": len(library), "society notes": notes, "finished": done}
