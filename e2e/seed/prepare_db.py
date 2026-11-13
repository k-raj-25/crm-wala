"""Builds the throwaway database the end-to-end tests run against.

Safety: refuses to run unless the database name ends in `_e2e`, so it can never wipe a real or dev database.
Steps: empty the database -> create tables -> platform defaults -> the standard demo workspace -> BIG extra data
(thousands of leads, contacts and deals) so list pages are tested at realistic scale.

Run from the repo root:  backend/.venv/bin/python e2e/seed/prepare_db.py
"""
from __future__ import annotations

import datetime as dt
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

DB_URL = os.environ.get("E2E_DATABASE_URL", "postgresql+psycopg://crm_app:crm_app_dev@localhost:5432/crm_e2e")
db_name = DB_URL.rsplit("/", 1)[-1].split("?")[0]
if not db_name.endswith("_e2e"):
    sys.exit(f"Refusing to run: database '{db_name}' does not end in _e2e. The test suite only ever touches *_e2e databases.")
os.environ["DATABASE_URL"] = DB_URL
os.environ["APP_ENV"] = "development"

BIG_LEADS = int(os.environ.get("E2E_BIG_LEADS", "3000"))
BIG_CONTACTS = int(os.environ.get("E2E_BIG_CONTACTS", "2000"))
BIG_DEALS = int(os.environ.get("E2E_BIG_DEALS", "600"))


def ensure_database() -> None:
    """Create the *_e2e database if it is missing (needs a Postgres admin login; the Docker dev database has postgres/postgres)."""
    import psycopg

    admin = os.environ.get("E2E_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
    try:
        with psycopg.connect(admin, autocommit=True) as conn:
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone():
                conn.execute(f'CREATE DATABASE "{db_name}" OWNER crm_app')
                print(f"created database {db_name}")
    except psycopg.OperationalError as e:  # fall through: the database may already exist and be reachable
        print(f"note: could not use the admin login to create {db_name} ({str(e).splitlines()[0]}); assuming it exists", file=sys.stderr)


def main() -> None:
    ensure_database()
    from sqlalchemy import text

    from app import create_app
    from app.config import Config
    from app.extensions import db

    app = create_app(Config)
    with app.app_context():
        db.session.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        db.session.commit()
        from flask_migrate import upgrade

        upgrade(directory="migrations")
        from app.seeds.demo import seed_demo

        info = seed_demo(reset=True)
        print("demo workspace:", info["counts"])
        t = time.time()
        add_scale_data()
        print(f"scale data added in {time.time() - t:.1f}s: {BIG_LEADS} leads, {BIG_CONTACTS} contacts, {BIG_DEALS} deals")
        quiet_reminders()


def quiet_reminders() -> None:
    """Turn reminder pop-ups off in the test workspace. The demo seeds tasks and visits at fixed times of day, so on a run that
    starts after one of them a modal pop-up opens over every page and hides the rest of it from the tests. Reminder pop-ups
    have their own backend tests (backend/tests/test_reminders.py)."""
    from app.core.tenant import bypass_scope
    from app.extensions import db
    from app.models import Workspace
    from app.services import reminders

    with bypass_scope():
        ws = db.session.query(Workspace).filter_by(slug="sunrise-demo").one()
        reminders.save_settings(ws, {"enabled": False})
        db.session.commit()


def add_scale_data() -> None:
    from app.core.tenant import bypass_scope, tenant_scope
    from app.extensions import db
    from app.models import Contact, Deal, Lead, Pipeline, PipelineStage, User, Workspace
    from app.models.base import utcnow

    rnd = random.Random(7)
    now = utcnow()
    firsts = ["Aarav", "Vihaan", "Anaya", "Diya", "Kabir", "Meera", "Rohan", "Sara", "Ishaan", "Tara", "Neel", "Riya", "Arnav", "Kiara", "Dev", "Zoya"]
    lasts = ["Sharma", "Verma", "Gupta", "Iyer", "Nair", "Khan", "Singh", "Patel", "Reddy", "Joshi", "Mehta", "Bose", "Kapoor", "Menon", "Rao", "Das"]
    sources = ["99acres", "magicbricks", "housing", "website", "referral", "walk_in", "facebook_ads", "instagram"]
    statuses = ["new", "contacted", "qualified", "unqualified", "lost"]
    areas = ["Sector 67, Gurgaon", "Sector 79, Gurgaon", "Golf Course Ext. Road", "Business Park", "Gurgaon"]
    with bypass_scope():
        ws = db.session.query(Workspace).filter_by(slug="sunrise-demo").one()
        owners = [u for u in db.session.query(User).filter(User.email.like("%@demo.crmwala.dev")).all()]
    with tenant_scope(ws.id):
        for i in range(BIG_LEADS):
            f, l = rnd.choice(firsts), rnd.choice(lasts)
            bud = rnd.choice([1.2e7, 1.8e7, 2.4e7, 3.0e7, 4.5e7])
            area = rnd.choice(areas)
            db.session.add(Lead(workspace_id=ws.id, first_name=f"{f}", last_name=f"{l} {i:04d}", email=f"bulk{i}@example.test", phone=f"+91 98{rnd.randint(10000000, 99999999)}",
                                source=rnd.choice(sources), status=rnd.choice(statuses), owner_id=rnd.choice(owners[1:4]).id, intent=rnd.choice(["buy", "rent", "invest"]),
                                bhk=rnd.choice(["2 BHK", "3 BHK", "4 BHK"]), budget_min=bud, budget_max=bud * 1.3, locations=[area], location=area, tags=[],
                                score=rnd.randint(10, 95), created_at=now - dt.timedelta(days=rnd.randint(0, 120), minutes=rnd.randint(0, 1400))))
        contacts = []
        for i in range(BIG_CONTACTS):
            f, l = rnd.choice(firsts), rnd.choice(lasts)
            c = Contact(workspace_id=ws.id, first_name=f, last_name=f"{l} {i:04d}", email=f"contact{i}@example.test", phone=f"+91 97{rnd.randint(10000000, 99999999)}")
            contacts.append(c)
            db.session.add(c)
        db.session.flush()
        pipeline = db.session.query(Pipeline).filter_by(workspace_id=ws.id).one()
        stages = list(db.session.query(PipelineStage).filter_by(pipeline_id=pipeline.id).order_by(PipelineStage.position))
        open_stages = [s for s in stages if s.probability not in (0, 100)] or stages
        for i in range(BIG_DEALS):
            st = rnd.choice(open_stages)
            db.session.add(Deal(workspace_id=ws.id, name=f"Bulk deal {i:04d}", contact_id=rnd.choice(contacts).id, pipeline_id=pipeline.id, stage_id=st.id,
                                value=rnd.choice([1.5e7, 2.2e7, 3.1e7, 4.0e7]), currency="INR", probability=st.probability, priority="medium",
                                owner_id=rnd.choice(owners[1:4]).id, source="referral", status="open", created_at=now - dt.timedelta(days=rnd.randint(0, 90)),
                                stage_entered_at=now - dt.timedelta(days=rnd.randint(0, 20)), position=float(i + 1) * 10, lead_score=rnd.randint(30, 95), custom={}))
        db.session.commit()


if __name__ == "__main__":
    main()
