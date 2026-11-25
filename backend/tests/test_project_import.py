import datetime as dt
import io

from openpyxl import Workbook

from app.services import project_import
from tests.conftest import signup

CSV = (
    "Project Name,Builder,Type,Status,City,Locality,RERA No,Possession,Amenities,Sizes,Video,Towers,Floors,Flats per floor,Flat type,Flat area,Flat price\n"
    "Green Meadows,Acme Builders,Residential,Under construction,Pune,Baner,P52100012345,Dec 2027,\"Pool, Gym; Clubhouse\",\"2 BHK - 1,200; 3 BHK (1650 sq ft)\",youtu.be/abc,A; B,G+3,2,3 BHK,1650,1.2 Cr\n"
    "Sky Plots,,plots,new launch,Nashik,,,2028,,,,,,,,,\n"
    "Bad Row,,castle,someday,Pune,,,next year,,,,2,,,,,\n"
    "green meadows,,,,,,,,,,,C,G+20,6,4 BHK,2400,2.5 Cr\n"  # same project, a taller tower on its own row
)


def _parse(cl, data: bytes, name: str):
    r = cl.c.post("/api/v1/import/parse", data={"entity_type": "projects", "file": (io.BytesIO(data), name)}, headers=cl._h())
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def test_project_import_flow(app):
    cl, _ = signup(app)
    d = _parse(cl, CSV.encode(), "projects.csv")
    m = d["suggested_mapping"]
    assert m["name"] == "Project Name" and m["developer"] == "Builder" and m["stage"] == "Status" and m["rera_id"] == "RERA No"
    assert m["towers"] == "Towers" and m["units_per_floor"] == "Flats per floor" and m["unit_price"] == "Flat price" and m["sizes"] == "Sizes"
    body = {"entity_type": "projects", "mapping": m, "rows": d["rows"], "filename": "projects.csv"}

    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert v["total"] == 4 and v["valid"] == 3 and v["projects"] == {"valid": 2, "duplicates": 0}
    bad = {e["field"]: e["message"] for e in v["errors"] if e["row"] == 2 and e.get("severity") != "warning"}
    assert set(bad) >= {"kind", "stage", "possession_date", "floors", "units_per_floor"}
    assert {e["row"] for e in v["errors"]} == {2}

    c = cl.post("/api/v1/import/commit", json=body).get_json()["data"]
    assert c["created"] == 2 and c["skipped"] == 1 and c["towers_created"] == 3 and c["units_created"] == 16 + 21 * 6  # A, B: (G + 3) × 2; C: (G + 20) × 6

    projects = {p["name"]: p for p in cl.get("/api/v1/projects").get_json()["data"]}
    gm = projects["Green Meadows"]
    assert gm["developer"] == "Acme Builders" and gm["stage"] == "under_construction" and gm["kind"] == "residential"
    assert gm["possession_date"] == "2027-12-31" and gm["amenities"] == ["Pool", "Gym", "Clubhouse"] and gm["video_url"] == "https://youtu.be/abc"
    assert [(s["label"], s["area_sqft"]) for s in gm["sizes"]] == [("2 BHK", 1200), ("3 BHK", 1650)]
    assert [(t["name"], t["floors"]) for t in gm["towers"]] == [("A", 3), ("B", 3), ("C", 20)] and gm["summary"]["total"] == 142
    assert gm["starting_price"] == 12000000 and gm["available_bhks"] == ["3 BHK", "4 BHK"]
    sp = projects["Sky Plots"]
    assert sp["kind"] == "plotted" and sp["stage"] == "upcoming" and sp["possession_date"] == "2028-12-31" and sp["towers"] == []

    # Importing the same file again: everything is now a duplicate and skipped.
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert v["projects"] == {"valid": 2, "duplicates": 2}
    again = cl.post("/api/v1/import/commit", json=body).get_json()["data"]
    assert again["created"] == 0


def test_project_import_towers_on_several_rows(app):
    cl, _ = signup(app)
    mapping = {"name": "Project", "city": "City", "towers": "Towers", "floors": "Floors", "units_per_floor": "Per floor"}
    rows = [
        {"Project": "Palm Court", "City": "Noida", "Towers": "2", "Floors": "G+4", "Per floor": "2"},  # Tower A, Tower B
        {"Project": "Palm Court", "City": "", "Towers": "", "Floors": "S+8", "Per floor": "3"},  # next free name: Tower C
        {"Project": "Palm Court", "City": "", "Towers": "Tower D", "Floors": "5", "Per floor": "2"},
        {"Project": "Oak Hills", "City": "Pune", "Towers": "A", "Floors": "3", "Per floor": "2"},
        {"Project": "Oak Hills", "City": "", "Towers": "a", "Floors": "4", "Per floor": "2"},  # same tower name as row 5
        {"Project": "Oak Hills", "City": "", "Towers": "C", "Floors": "abc", "Per floor": "2"},  # a bad row holds back the whole project
    ]
    body = {"entity_type": "projects", "mapping": mapping, "rows": rows}
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    msgs = {(e["row"], e["field"]): e["message"] for e in v["errors"]}
    assert (5, "floors") in msgs and "row 7" in msgs[(3, "name")] and "row 7" in msgs[(4, "name")]
    assert not any(e["row"] < 3 for e in v["errors"]) and v["projects"]["valid"] == 1

    rows[5]["Floors"] = "4"
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    msgs = {(e["row"], e["field"]): e["message"] for e in v["errors"]}
    assert "already on row 5" in msgs[(4, "towers")] and "row 6" in msgs[(3, "name")] and v["projects"]["valid"] == 1

    rows[4]["Towers"] = "B"
    c = cl.post("/api/v1/import/commit", json=body).get_json()["data"]
    assert c["created"] == 2 and c["skipped"] == 0 and c["towers_created"] == 7
    projects = {p["name"]: p for p in cl.get("/api/v1/projects").get_json()["data"]}
    pc = projects["Palm Court"]
    assert pc["city"] == "Noida" and [(t["name"], t["floors"], t["has_ground"]) for t in pc["towers"]] == [
        ("Tower A", 4, True), ("Tower B", 4, True), ("Tower C", 8, False), ("Tower D", 5, True)]
    assert pc["summary"]["total"] == 2 * 5 * 2 + 8 * 3 + 6 * 2
    assert [t["name"] for t in projects["Oak Hills"]["towers"]] == ["A", "B", "C"]


def test_project_import_from_excel(app):
    cl, _ = signup(app)
    wb = Workbook()
    ws = wb.active
    ws.append(["Society name", "City", "Possession date", "No of towers", "Floors", "Units per floor", ""])
    ws.append(["Lake View", "Mumbai", dt.datetime(2026, 3, 31), 3, 10.0, 4, None])
    buf = io.BytesIO()
    wb.save(buf)
    d = _parse(cl, buf.getvalue(), "projects.xlsx")
    assert d["headers"] == ["Society name", "City", "Possession date", "No of towers", "Floors", "Units per floor"]
    assert d["rows"][0]["Possession date"] == "2026-03-31" and d["rows"][0]["Floors"] == "10"
    c = cl.post("/api/v1/import/commit", json={"entity_type": "projects", "mapping": d["suggested_mapping"], "rows": d["rows"]}).get_json()["data"]
    assert c["created"] == 1 and c["units_created"] == 3 * 11 * 4
    p = cl.get("/api/v1/projects").get_json()["data"][0]
    assert [t["name"] for t in p["towers"]] == ["Tower A", "Tower B", "Tower C"]


def test_project_import_refuses_old_xls(app):
    cl, _ = signup(app)
    r = cl.c.post("/api/v1/import/parse", data={"entity_type": "projects", "file": (io.BytesIO(b"\xd0\xcf\x11\xe0"), "old.xls")}, headers=cl._h())
    assert r.status_code == 400 and ".xlsx" in r.get_json()["error"]["message"]


def test_cell_parsers():
    assert project_import._sizes("2 BHK; 3BHK 1650; Penthouse - 3,200 sqft") == [
        {"label": "2 BHK", "area_sqft": None}, {"label": "3BHK", "area_sqft": 1650}, {"label": "Penthouse", "area_sqft": 3200}]
    assert project_import._floors("G+12") == (12, True) and project_import._floors("S+7") == (7, False) and project_import._floors("15") == (15, True)
    assert project_import._date("31/12/2027") == dt.date(2027, 12, 31) and project_import._date("Feb 2028") == dt.date(2028, 2, 29)
    assert project_import._date("Q2 2027") == dt.date(2027, 6, 30)
    assert project_import._tower_names("2") == [None, None] and project_import._tower_names("A; B") == ["A", "B"]


def test_project_import_many_towers_from_one_file(app):
    """A project with 30 towers (A, B, C, then D-01…D-27, some with blank flat type) imports; a bad row shows the real reason first."""
    import csv, pathlib
    cl, _ = signup(app)
    rows = list(csv.DictReader(open(pathlib.Path(__file__).parent / "data" / "ireo-victory-valley.csv", encoding="utf-8")))
    mapping = {"name": "Project name", "city": "City", "towers": "Towers", "floors": "Floors per tower", "units_per_floor": "Flats per floor", "unit_bhk": "Flat type", "unit_area": "Flat area (sq ft)"}
    body = {"entity_type": "projects", "mapping": mapping, "rows": rows}
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert not [e for e in v["errors"] if e.get("severity") != "warning"] and v["projects"]["valid"] == 1
    c = cl.post("/api/v1/import/commit", json=body).get_json()["data"]
    assert c["created"] == 1 and c["towers_created"] == 30

    rows[3]["Floors per tower"] = "abc"  # real error is listed first, and the other rows say why they were left out
    v = cl.post("/api/v1/import/validate", json={**body, "rows": rows}).get_json()["data"]
    errs = [e for e in v["errors"] if e.get("severity") != "warning"]
    assert errs[0]["row"] == 3 and errs[0]["field"] == "floors"
    assert "row 5" in errs[1]["message"] and "number of floors" in errs[1]["message"]
