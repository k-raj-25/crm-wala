"""Admin > Server pages: the API side of the VPS server helper (backups, restores, deploys, logs, alerts)."""
from __future__ import annotations

import datetime as dt
import json
import os

import pytest

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import AdminSession, AuditLog, EmailLog
from app.models.base import utcnow
from tests.test_admin_and_security import admin_login, make_admin

DUMP = "crm-20261121-023000.dump"


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


@pytest.fixture()
def ops(app, tmp_path):
    for d in ("inbox/requests", "out/jobs", "out/downloads"):
        (tmp_path / d).mkdir(parents=True)
    old = app.config["OPS_DIR"]
    app.config["OPS_DIR"] = str(tmp_path)

    def state(**over):
        st = {"agent": {"heartbeat": _now()}, "backups": {"files": [{"file": DUMP, "size": 1000, "created_at": _now()}]},
              "log_sources": ["api", "nginx_error"], "version": {"can_pull": False, "can_rollback": True}, "settings": {"backup_time": "02:30"}, "alerts": []}
        st.update(over)
        (tmp_path / "out/state.json").write_text(json.dumps(st))

    state()
    yield tmp_path, state
    app.config["OPS_DIR"] = old


def _requests(tmp):
    return [json.loads((tmp / "inbox/requests" / n).read_text()) for n in os.listdir(tmp / "inbox/requests") if n.endswith(".json")]


def _fresh_mfa(app):
    with app.app_context(), bypass_scope():
        for s in db.session.query(AdminSession):
            s.mfa_verified_at = utcnow()
        db.session.commit()


def test_not_installed_shows_app_checks_only(app):
    adm = admin_login(app, *make_admin(app))
    d = adm.get("/admin-api/v1/ops/state").get_json()["data"]
    assert d["helper"] == {"connected": False, "reason": "not_installed"} and d["server"] is None
    assert d["app"]["db_size"] > 0 and len(d["app"]["db_tables"]) == 10
    r = adm.post("/admin-api/v1/ops/tasks", json={"action": "backup"})
    assert r.status_code == 503 and r.get_json()["error"]["code"] == "ops_unavailable"


def test_only_superadmins(app, ops):
    adm = admin_login(app, *make_admin(app, email="help@crmwala.dev", role="support"))
    assert adm.get("/admin-api/v1/ops/state").status_code == 403
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "backup"}).status_code == 403


def test_backup_now_is_queued_once_and_audited(app, ops):
    tmp, _ = ops
    adm = admin_login(app, *make_admin(app))
    r = adm.post("/admin-api/v1/ops/tasks", json={"action": "backup"})
    assert r.status_code == 202, r.get_json()
    job = r.get_json()["data"]
    reqs = _requests(tmp)
    assert [q["action"] for q in reqs] == ["backup"] and reqs[0]["id"] == job["id"] and reqs[0]["requested_by"] == "root@crmwala.dev"
    assert adm.get(f"/admin-api/v1/ops/tasks/{job['id']}").get_json()["data"]["status"] == "sent"
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "backup"}).status_code == 409  # already waiting
    with app.app_context(), bypass_scope():
        assert db.session.query(AuditLog).filter_by(action="admin.server_backup").count() == 1


def test_restore_needs_fresh_code_typed_confirm_and_a_known_backup(app, ops):
    tmp, _ = ops
    adm = admin_login(app, *make_admin(app))
    body = {"action": "restore", "file": DUMP, "confirm": "RESTORE"}
    r = adm.post("/admin-api/v1/ops/tasks", json=body)
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "mfa_recent_required"
    _fresh_mfa(app)
    assert adm.post("/admin-api/v1/ops/tasks", json={**body, "confirm": "yes"}).status_code == 422
    assert adm.post("/admin-api/v1/ops/tasks", json={**body, "file": "crm-20990101-000000.dump"}).status_code == 404
    assert adm.post("/admin-api/v1/ops/tasks", json={**body, "file": "../../etc/passwd"}).status_code in (404, 422)
    r = adm.post("/admin-api/v1/ops/tasks", json=body)
    assert r.status_code == 202
    assert [(q["action"], q["args"]) for q in _requests(tmp)] == [("restore", {"file": DUMP})]
    with app.app_context(), bypass_scope():
        assert "replaces all CRM data" in db.session.query(AuditLog).filter_by(action="admin.server_restore").one().summary


def test_stale_helper_refuses_tasks(app, ops):
    _, state = ops
    state(agent={"heartbeat": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=10)).isoformat()})
    adm = admin_login(app, *make_admin(app))
    assert adm.get("/admin-api/v1/ops/state").get_json()["data"]["helper"]["reason"] == "stale"
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "cleanup"}).status_code == 503


def test_logs_deploy_and_rollback_checks(app, ops):
    tmp, state = ops
    adm = admin_login(app, *make_admin(app))
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "logs", "source": "/etc/shadow"}).status_code == 422
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "logs", "source": "api", "lines": 200}).status_code == 202
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "shell", "cmd": "rm -rf /"}).status_code == 422
    _fresh_mfa(app)
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "deploy", "pull": True}).status_code == 422  # code is owned by the automatic deploys
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "deploy"}).status_code == 202
    state(version={"can_pull": False, "can_rollback": False})
    assert adm.post("/admin-api/v1/ops/tasks", json={"action": "rollback"}).status_code == 409
    assert {(q["action"], json.dumps(q["args"], sort_keys=True)) for q in _requests(tmp)} == {("logs", '{"lines": 200, "source": "api"}'), ("deploy", '{"pull": false}')}


def test_task_log_follows_offset_and_download(app, ops):
    tmp, _ = ops
    jid = "a" * 32
    (tmp / f"out/jobs/{jid}.json").write_text(json.dumps({"id": jid, "action": "prepare_download", "status": "succeeded", "result": {"file": DUMP}}))
    (tmp / f"out/jobs/{jid}.log").write_bytes(b"line one\nline two\n")  # bytes: write_text would turn \n into \r\n on Windows
    (tmp / f"out/downloads/{jid}.dump").write_bytes(b"PGDMP-fake")
    adm = admin_login(app, *make_admin(app))
    d = adm.get(f"/admin-api/v1/ops/tasks/{jid}").get_json()["data"]
    assert d["log"] == "line one\nline two\n" and d["next_offset"] == 18
    assert adm.get(f"/admin-api/v1/ops/tasks/{jid}?offset=9").get_json()["data"]["log"] == "line two\n"
    assert adm.get("/admin-api/v1/ops/tasks/not-an-id").status_code == 404
    assert [j["id"] for j in adm.get("/admin-api/v1/ops/tasks").get_json()["data"]] == [jid]
    assert adm.get(f"/admin-api/v1/ops/downloads/{jid}").status_code == 403  # needs a fresh code
    _fresh_mfa(app)
    r = adm.get(f"/admin-api/v1/ops/downloads/{jid}")
    assert r.status_code == 200 and r.data == b"PGDMP-fake" and DUMP in r.headers["Content-Disposition"]


def test_backup_schedule_settings(app, ops):
    tmp, _ = ops
    adm = admin_login(app, *make_admin(app))
    _fresh_mfa(app)
    body = {"backup_enabled": True, "backup_time": "03:15", "keep_days": 21, "verify_weekly": True, "cleanup_weekly": False}
    assert adm.put("/admin-api/v1/ops/settings", json={**body, "backup_time": "25:00"}).status_code == 422
    assert adm.put("/admin-api/v1/ops/settings", json=body).status_code == 200
    assert json.loads((tmp / "inbox/settings.json").read_text()) == body


def test_metrics_are_bucketed(app, ops):
    tmp, _ = ops
    base = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=10)
    with open(tmp / "out/metrics.jsonl", "w") as f:
        for i in range(600):
            f.write(json.dumps({"t": (base + dt.timedelta(minutes=i)).isoformat(), "cpu": i % 100, "mem": 50, "disk": 20}) + "\n")
        f.write("not json\n")
    adm = admin_login(app, *make_admin(app))
    rows = adm.get("/admin-api/v1/ops/metrics?hours=24").get_json()["data"]
    assert len(rows) <= 288 and rows[0]["mem"] == 50
    assert len(adm.get("/admin-api/v1/ops/metrics?hours=1").get_json()["data"]) <= 61


def test_app_jobs_list_and_run_now(app):
    adm = admin_login(app, *make_admin(app))
    d = adm.get("/admin-api/v1/ops/app-jobs").get_json()["data"]
    by = {j["name"]: j for j in d["jobs"]}
    assert by["housekeeping"]["schedule"] == "Daily at 09:00 IST" and by["send_reminders"]["schedule"] == "Every 5 minutes" and "ops_alerts" in by
    assert adm.post("/admin-api/v1/ops/app-jobs/fetch_whatsapp_media/run").status_code == 404  # needs arguments, not on the schedule
    r = adm.post("/admin-api/v1/ops/app-jobs/release_expired_holds/run")
    assert r.status_code == 200 and r.get_json()["data"]["mode"] == "inline"
    runs = adm.get("/admin-api/v1/ops/app-jobs/release_expired_holds/runs").get_json()["data"]
    assert len(runs) == 1 and runs[0]["status"] == "success"


def test_alert_emails_go_once(app, ops):
    from app.core import cache
    from app.services import server_ops

    tmp, state = ops
    make_admin(app)
    r = cache.client()
    if r is None:
        pytest.skip("needs Redis")
    for k in r.scan_iter("ops_alert:*"):
        r.delete(k)
    state(alerts=[{"key": "disk", "level": "critical", "title": "Disk 93% full", "detail": "Clean up."}, {"key": "x", "level": "info", "title": "ignored"}])
    with app.app_context():
        assert server_ops.notify_alerts()["sent"] == 1
        assert server_ops.notify_alerts()["sent"] == 0  # same alert, not again for 12 hours
        state(agent={"heartbeat": "2026-01-01T00:00:00+00:00"})
        assert server_ops.notify_alerts()["new"] == ["helper_down"]
        with bypass_scope():
            subjects = [e.subject for e in db.session.query(EmailLog).filter_by(template_key="ops_alert")]
        assert subjects == ["[CRM Wala server] Disk 93% full", "[CRM Wala server] The server helper has stopped"] or sorted(subjects) == sorted(
            ["[CRM Wala server] Disk 93% full", "[CRM Wala server] The server helper has stopped"])
