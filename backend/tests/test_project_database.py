"""The Database page: the Excel upload, looking projects up, and the limits that stop anyone copying the lot. The projects here are made up."""
import datetime as dt
import io

import pytest
from openpyxl import Workbook

from app.core.tenant import bypass_scope
from app.extensions import db, limiter
from app.models import AuditLog, DatabaseOpen, DatabaseProject, EmailLog, PlatformSetting, Workspace
from app.models.base import utcnow
from app.services import project_database as svc
from tests.conftest import signup
from tests.test_admin_and_security import admin_login, make_admin
from tests.test_phone_privacy import _member

HEAD = ["ID", "Project", "Sector or locality", "Market", "Developer", "Status", "Possession", "Listing price", "Rate as shown", "Type", "Configuration", "Acres", "Towers", "Units", "Plots", "Plot size",
        "Carpet efficiency", "Launch year", "RERA label", "Original price", "Ceiling height", "Lift ratio", "Open area", "Clubhouse", "Resale price", "Developer price", "Score / 100"]
HEIGHTS = [1, "Test Heights", "Sector 65", "Golf Course Extension Road", "Testco", "Under Construction", "Dec 2030", "₹95 Lakh – ₹1.20 Cr", "₹26,000 – ₹26,500/sqft", "High Rise", "2 BHK / 3 BHK", 13.28, 7, 556,
           None, None, "55%", "2025", "RERA APPROVED", "₹90 Lakh – ₹1.10 Cr", "9–18\xa0ft", "1:20", "65%", "1,00,000 sq.ft", "₹95 Lakh – ₹1.30 Cr", "₹95 Lakh – ₹1.20 Cr", 87]
GREENS = [2, "Test Greens", "DLF Phase 9", "New Gurgaon", None, "Ready to Move In", "2012", "—", None, None, None, 40, None, None, 120, "120-179 sqyd"] + ["—"] + [None] * 10


def _file(projects=(HEIGHTS, GREENS)) -> bytes:
    wb = Workbook()
    wb.active.title = "Projects"
    for sheet, rows in {
        "Projects": [HEAD, *projects],
        "Project details": [["ID", "Project", "Overview and prices"], [1, "Test Heights", "1 / 10  •  Verified  •  UNDER CONSTRUCTION  •  RESIDENTIAL  •  APARTMENTS, PENTHOUSE  •  HIGH RISE  •  Test Heights  •  Testco"],
                            [2, "Test Greens", "RESIDENTIAL  •  PLOTS  •  DDJAY  •  Test Greens"]],
        "Unit sizes": [["ID", "Project", "Layout", "Area (sq ft)", "Units shown"], [1, "", "2BHK", 1250, 200], [1, "", "3 BHK+ SERVANT", 1800.5, None], [1, "", "TOTAL SALEABLE AREA", 1250, None]],
        "Amenities": [["ID", "Project", "Amenity", "Category"], [1, "", "Sky Deck", "Standard"], [1, "", "SKY DECK", "Premium"], [1, "", "Gym", "Standard"]],
        "Landmarks": [["ID", "Project", "Category", "Landmark", "Distance (km)"], [1, "", "Healthcare", "Test Hospital", 2.5]],
    }.items():
        ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet)
        for r in rows:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@pytest.fixture()
def loaded(app):
    with app.app_context(), bypass_scope():
        svc.load(_file())
        db.session.commit()
    yield app
    with app.app_context(), bypass_scope():
        db.session.query(DatabaseProject).delete()
        db.session.query(PlatformSetting).filter(PlatformSetting.key.like("database_%")).delete()
        db.session.commit()


def _limits(app, **values):
    with app.app_context(), bypass_scope():
        for k, v in values.items():
            db.session.merge(PlatformSetting(key=k, value={"value": v}, description=""))
        db.session.commit()


def _ids(cl) -> dict:
    return {p["name"]: p["id"] for p in cl.get("/api/v1/database/projects").get_json()["data"]}


def test_a_new_starter_workspace_looks_up_a_project_and_creates_it(loaded):
    cl, _ = signup(loaded, starter=True)
    r = cl.get("/api/v1/database/projects?q=testco 65&bhk=3 BHK&budget=10000000").get_json()
    assert [p["name"] for p in r["data"]] == ["Test Heights"] and r["meta"]["markets"] == ["Golf Course Extension Road", "New Gurgaon"]
    assert (r["data"][0]["price_min"], r["data"][0]["price_max"], r["data"][0]["bhks"]) == (9_500_000, 12_000_000, ["2 BHK", "3 BHK"])
    assert not {"sizes", "prices", "amenities", "nearby"} & set(r["data"][0])  # the list never gives the details away
    assert cl.get("/api/v1/database/projects?q=%25").get_json()["meta"]["total"] == 2  # a wildcard isn't a pattern
    assert [p["name"] for p in cl.get("/api/v1/database/projects?q=t h&suggest=1").get_json()["data"]] == ["Test Heights", "Test Greens"]  # called that first, then found by its area

    d = cl.get(f"/api/v1/database/projects/{r['data'][0]['id']}").get_json()["data"]
    assert d["prices"] == {"resale": [9_500_000, 13_000_000], "builder": [9_500_000, 12_000_000], "launch": [9_000_000, 11_000_000], "rate": [26_000, 26_500]}
    assert d["property_type"] == "Apartments, Penthouse" and d["sizes"] == [{"label": "2 BHK", "area_sqft": 1250, "units": 200}, {"label": "3 BHK + Servant", "area_sqft": 1800.5, "units": None}]
    p = cl.post("/api/v1/projects", json=d["prefill"])
    assert p.status_code == 201, p.get_json()
    p = p.get_json()["data"]
    assert (p["stage"], p["sector"], p["region"], p["city"], p["possession_date"], p["amenities"]) == ("under_construction", "Sector 65", "Golf Course Extension Road", "Gurgaon", "2030-12-01", ["Sky Deck", "Gym"])
    assert p["facts"] == {"land_acres": 13.28, "total_units": 556, "ceiling_ft": 9, "lifts": "1 lift for every 20 homes", "club_sqft": 100000, "nearby": [{"kind": "healthcare", "name": "Test Hospital", "km": 2.5}]}

    g = cl.get(f"/api/v1/database/projects/{_ids(cl)['Test Greens']}").get_json()["data"]
    assert (g["price_min"], g["carpet_pct"], g["plot_size"], g["property_type"]) == (None, None, "120-179 sq yd", "Plots, DDJAY")
    assert (g["prefill"]["kind"], g["prefill"]["locality"], g["prefill"]["sector"], g["prefill"]["possession_date"]) == ("plotted", "DLF Phase 9", None, None)


def test_reading_the_file_as_it_really_is(app):
    assert svc._property_type("9 / 10  •  READY TO MOVE IN  •  RESIDENTIAL  •  APARTMENTS  •  HIGH RISE  •  Testco The Grand  •  Testco", "The Grand") == "Apartments"
    assert svc._property_type("RESIDENTIAL  •  BUILDER FLOOR  •  DDJAY  •  LOW RISE  •  Test Floors", "Test Floors") == "Builder floor, DDJAY"
    assert svc._property_type(None, "Test") is None
    floors = svc.prefill(DatabaseProject(name="Test Floors", city="Gurgaon", property_type="Builder floor", plots=90, sizes=[], amenities=[], nearby=[]))
    assert floors["kind"] == "residential" and floors["facts"] == {}  # floors on 90 plots: neither a plotted project nor 90 homes
    assert svc._price("₹15,500 – ₹17,000/sqft") is None and svc._range("₹15,500 – ₹17,000/sqft") == [15_500, 17_000]


def test_nobody_gets_in_without_signing_in(loaded):
    from tests.conftest import Client

    assert Client(loaded).get("/api/v1/database/projects").status_code == 401
    assert Client(loaded).get("/admin-api/v1/database").status_code == 401


def test_the_list_stops_and_details_are_limited_per_person_and_company(loaded):
    adm = admin_login(loaded, *make_admin(loaded))
    with loaded.app_context(), bypass_scope():
        svc.load(_file([[n, f"Made Up {n:03}", "Sector 1", "New Gurgaon", *([None] * 23)] for n in range(10, 130)]))
        db.session.commit()
    owner, me = signup(loaded)
    wid = me["workspace"]["id"]
    m = owner.get("/api/v1/database/projects?page=99&per_page=500").get_json()
    assert m["meta"]["total"] == 122 and m["meta"]["page"] == m["meta"]["pages"] == 5 and len(m["data"]) == 20
    ids = [p["id"] for p in owner.get("/api/v1/database/projects").get_json()["data"]]
    opens = lambda cl, i: cl.get(f"/api/v1/database/projects/{ids[i]}").status_code  # noqa: E731

    _limits(loaded, database_person_day=2, database_trial_month=3, database_company_month=4)
    assert [opens(owner, i) for i in (0, 1, 0, 2, 1)] == [200, 200, 200, 429, 200]  # opening one again is free
    rep = _member(loaded, owner, "sales_rep", "ravi@acme.io")
    assert [opens(rep, i) for i in (0, 2, 3)] == [200, 200, 429]
    ann = _member(loaded, owner, "sales_rep", "ann@acme.io")
    r = ann.get(f"/api/v1/database/projects/{ids[5]}")
    assert r.status_code == 429 and r.get_json()["error"]["code"] == "database_limit" and "Your company" in r.get_json()["error"]["message"]
    assert opens(ann, 1) == 200  # one the company already opened

    with loaded.app_context(), bypass_scope():  # told once, not on every refusal
        assert db.session.query(AuditLog).filter_by(workspace_id=wid, action="database.limit_reached").count() == 1
        assert [e.to_address for e in db.session.query(EmailLog).filter_by(template_key="database_limit")] == ["root@crmwala.dev"]
        db.session.get(Workspace, wid).subscription_status = "active"  # a customer gets more than a trial
        db.session.commit()
    assert opens(ann, 5) == 200
    seen = adm.get("/admin-api/v1/database").get_json()["data"]
    assert seen["total"] == 122 and [(c["id"], c["opened"], c["people"], c["limit"]) for c in seen["companies"]] == [(wid, 4, 3, 4)]
    with loaded.app_context(), bypass_scope():  # both limits move along with time
        db.session.query(DatabaseOpen).update({"opened_at": utcnow() - dt.timedelta(days=31)})
        db.session.commit()
    assert opens(owner, 7) == 200


def test_searching_is_limited_too(loaded, monkeypatch):
    from limits.storage import MemoryStorage
    from limits.strategies import FixedWindowRateLimiter

    monkeypatch.setattr(limiter, "enabled", True)
    monkeypatch.setattr(limiter, "_limiter", FixedWindowRateLimiter(MemoryStorage()))
    monkeypatch.setattr(type(limiter), "_check_request_limit", lambda *a, **k: None, raising=False)
    cl, _ = signup(loaded)
    codes = [cl.get("/api/v1/database/projects").status_code for _ in range(41)]
    assert codes == [200] * 40 + [429]


def test_nobody_pages_through_the_whole_list_in_a_day(loaded, monkeypatch):
    class Redis(set):
        sadd = lambda self, _key, *ids: self.update(ids)  # noqa: E731
        expire = lambda self, *_: None  # noqa: E731
        scard = lambda self, _key: len(self)  # noqa: E731

    fake = Redis()
    monkeypatch.setattr(limiter, "enabled", True)
    monkeypatch.setattr(svc, "SEARCHES", ())
    monkeypatch.setattr(svc, "LISTED", 1)
    monkeypatch.setattr(svc.cache, "client", lambda: fake)
    cl, _ = signup(loaded)
    look = lambda q: cl.get(f"/api/v1/database/projects?q={q}").status_code  # noqa: E731
    assert [look("heights"), look("heights"), look("nothing"), look("greens")] == [200, 200, 200, 429]


def test_upload_updates_what_is_there(loaded):
    adm = admin_login(loaded, *make_admin(loaded))
    send = lambda data: adm.c.post("/admin-api/v1/database/upload", data={"file": (io.BytesIO(data), "x.xlsx")}, headers=adm._h())  # noqa: E731
    renamed = [1, "Test Heights Phase 2", *HEIGHTS[2:]]
    assert send(_file([renamed, [3, "Test Three", *GREENS[2:]]])).get_json()["data"] == {"in_file": 2, "added": 1, "updated": 1, "total": 3}
    cl, _ = signup(loaded)
    assert set(_ids(cl)) == {"Test Heights Phase 2", "Test Greens", "Test Three"}
    assert send(b"not excel").status_code == 400
    assert cl.c.post("/admin-api/v1/database/upload", data={"file": (io.BytesIO(_file()), "x.xlsx")}, headers=cl._h()).status_code in (401, 403)
