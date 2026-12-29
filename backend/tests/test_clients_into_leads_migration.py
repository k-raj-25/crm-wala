"""Migration 0054: clients kept apart from leads are joined to them, flat owners are left alone."""
import importlib.util
import pathlib

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask import g  # noqa: F401

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Activity, Contact, Deal, Lead, Pipeline, Unit, WhatsAppMessage, Workspace
from app.services import lead_dedupe
from tests.conftest import signup
from tests.test_realestate import _project

FILE = pathlib.Path(__file__).parent.parent / "migrations/versions/0054_clients_into_leads.py"


def _upgrade():
    spec = importlib.util.spec_from_file_location("m0054", FILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    db.session.commit()
    with db.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        mod.upgrade()
    db.session.expire_all()


def test_clients_join_their_leads(app):
    owner, _ = signup(app)
    _project(owner)
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).order_by(Workspace.created_at.desc()).first()
        ws.settings = {**ws.settings, "lead_statuses": [{**s, "label": "Became a client"} if s["key"] == "converted" else s for s in ws.settings["lead_statuses"]]}
        pipe = db.session.query(Pipeline).filter_by(workspace_id=ws.id).first()
        stage = {s.kind: s.id for s in pipe.stages}
        sold, rented = db.session.query(Unit).filter_by(workspace_id=ws.id).limit(2)

        def add(model, **kw):
            o = model(workspace_id=ws.id, **kw)
            db.session.add(o)
            db.session.flush()
            return o

        def lead(name, phone=None, **kw):
            return add(Lead, first_name=name, phone=phone, phone_key=lead_dedupe.key_of(phone), **kw)

        def deal(contact, status):
            return add(Deal, name="D", contact_id=contact.id, pipeline_id=pipe.id, stage_id=stage[status], status=status)

        asha = lead("Asha", "98111 00001", status="converted", tags=["hot"])
        c_asha = add(Contact, first_name="Asha", phone="+91 98111 00001", other_phones=["+91 98111 00009"], source_lead_id=asha.id, tags=["nri"], wa_marketing="stopped")
        won = deal(c_asha, "won")
        ravi = lead("Ravi", "9811100002", status="contacted")  # same number, never linked
        c_ravi = add(Contact, first_name="Ravi S", phone="098111 00002", email="ravi@example.com")
        msg = add(WhatsAppMessage, contact_id=c_ravi.id, direction="inbound", kind="text", body="Hi", phone="919811100002", status="received")
        early = lead("Early", status="converted")  # "converted" before anything was sold
        c_early = add(Contact, first_name="Early", source_lead_id=early.id)
        open_deal = deal(c_early, "open")
        c_new = add(Contact, first_name="Tenant", phone="9811100003", location="Pune")
        twin = add(Contact, first_name="Tenant again", phone="+919811100003")
        rented.status, rented.occupant_contact_id = "rented", c_new.id
        act = add(Activity, type="note", title="Hello", contact_id=twin.id)
        landlord = add(Contact, first_name="Landlord", phone="9811100004")
        sold.owner_contact_id = landlord.id
        both = add(Contact, first_name="Both", phone="9811100005")  # owns a flat and bought another
        rented.owner_contact_id = both.id
        both_deal = deal(both, "lost")
        ids = {k: v.id for k, v in dict(asha=asha, c_asha=c_asha, won=won, ravi=ravi, c_ravi=c_ravi, msg=msg, early=early, open_deal=open_deal, c_new=c_new,
                                        twin=twin, act=act, landlord=landlord, both=both, both_deal=both_deal, rented=rented, ws=ws).items()}
        _upgrade()
        get = lambda model, k: db.session.get(model, ids[k])  # noqa: E731

        a = get(Lead, "asha")
        assert (a.status, bool(a.converted_at), a.alternate_phone, a.wa_marketing, a.tags) == ("converted", True, "+91 98111 00009", "stopped", ["hot", "nri"])
        assert (get(Deal, "won").lead_id, get(Deal, "won").contact_id) == (a.id, None)
        r = get(Lead, "ravi")
        assert (r.status, r.email, get(WhatsAppMessage, "msg").lead_id) == ("contacted", "ravi@example.com", r.id)
        assert (get(Lead, "early").status, get(Lead, "early").converted_at, get(Deal, "open_deal").lead_id) == ("qualified", None, ids["early"])
        t = db.session.get(Lead, get(Contact, "c_new").source_lead_id)
        assert (t.first_name, t.status, t.phone_key) == ("Tenant", "converted", "9811100003") and "Pune" in t.description
        assert get(Contact, "twin").source_lead_id == t.id == get(Unit, "rented").hold_lead_id == get(Activity, "act").lead_id
        assert get(Unit, "rented").occupant_contact_id is None
        # only flat owners are left in contacts, and an owner who only owns isn't made a lead
        left = {c.first_name for c in db.session.query(Contact).filter(Contact.workspace_id == ids["ws"], Contact.deleted_at.is_(None))}
        assert left == {"Landlord", "Both"} and get(Contact, "landlord").source_lead_id is None
        assert get(Deal, "both_deal").lead_id == get(Contact, "both").source_lead_id
        assert {s["key"]: s["label"] for s in get(Workspace, "ws").settings["lead_statuses"]}["converted"] == "Client"
        assert db.session.query(Lead).filter_by(workspace_id=ids["ws"], deleted_at=None).count() == 5
        c_asha_id = ids["c_asha"]
    r = owner.get(f"/api/v1/contacts/{c_asha_id}")  # an old link knows where the person went
    assert r.status_code == 404 and r.get_json()["error"]["details"]["lead_id"] == str(ids["asha"])
