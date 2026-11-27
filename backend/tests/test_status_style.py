from tests.conftest import signup
from tests.test_phone_privacy import _member


def test_owner_renames_and_recolours_built_in_statuses(app):
    cl, _ = signup(app)
    mgr = _member(app, cl, "manager", "mgr2@acme.io")
    ok = {"style": {"sold": {"label": "Closed", "color": "#0891b2"}, "vacant": {"label": "Empty", "color": "#ff0000"}}}
    assert mgr.put("/api/v1/settings/flat-status-style", json=ok).status_code == 403  # owner only
    assert cl.put("/api/v1/settings/flat-status-style", json={"style": {"sold": {"color": "#808080"}}}).status_code == 422  # grey is Vacant's
    assert cl.put("/api/v1/settings/flat-status-style", json={"style": {"sold": {"label": "Booked"}}}).status_code == 422  # name clash
    assert cl.put("/api/v1/settings/flat-status-style", json={"style": {"nope": {"label": "X"}}}).status_code == 422
    r = cl.put("/api/v1/settings/flat-status-style", json=ok)
    assert r.status_code == 200
    ws = cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]
    assert ws["status_style"] == {"sold": {"label": "Closed", "color": "#0891b2"}, "vacant": {"label": "Empty"}}  # Vacant's colour is never stored
    assert cl.put("/api/v1/settings/flat-status-style", json={"style": {}}).status_code == 200  # reset
    assert cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]["status_style"] == {}
