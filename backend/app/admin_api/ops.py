"""Super Admin: Server pages. Server health, one-click backups and restores, releases, logs, and the app's background jobs.

The work on the server itself is done by the VPS server helper (see app/services/server_ops.py); these endpoints check
who is asking and what, record it in the audit log, and hand the task over. Superadmins only."""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, g, request, send_file
from pydantic import Field
from sqlalchemy import func, text

from app.admin_api.auth import admin_required
from app.core import cache
from app.core.errors import ApiError, conflict, not_found
from app.core.responses import ok
from app.extensions import db
from app.models import JobLog
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, server_ops

bp = Blueprint("admin_ops", __name__, url_prefix="/admin-api/v1/ops")
IST = ZoneInfo("Asia/Kolkata")

LABELS = {
    "backup": "Back up now", "restore": "Restore a backup", "verify_backup": "Check a backup restores", "deploy": "Deploy", "rollback": "Roll back",
    "restart": "Restart", "cleanup": "Free disk space", "renew_cert": "Renew HTTPS certificate", "logs": "Read logs", "prepare_download": "Download a backup",
}


def _need_helper() -> dict:
    state = server_ops.read_state()
    st = server_ops.status(state)
    if not st["connected"]:
        msg = {"not_installed": "This server has no server helper (it runs only on the VPS install).",
               "not_running": "The server helper isn't running yet. On the server run: sudo bash deploy/hostinger/install-ops-agent.sh",
               "stale": "The server helper stopped answering. On the server run: sudo systemctl restart crmwala-ops"}[st["reason"]]
        raise ApiError(503, "ops_unavailable", msg)
    return state or {}


def _fresh_mfa() -> None:
    s = g.admin_session
    if not s.mfa_verified_at or utcnow() - s.mfa_verified_at > dt.timedelta(hours=1):
        raise ApiError(403, "mfa_recent_required", "Re-verify your authenticator code to perform this action.")


def _app_checks() -> dict:
    """Measured by the API itself, so these show on every host (Render too)."""
    s, out = db.session, {}
    try:
        out["db_size"] = s.execute(text("select pg_database_size(current_database())")).scalar()
        out["db_connections"] = s.execute(text("select count(*) from pg_stat_activity where datname = current_database()")).scalar()
        out["db_tables"] = [{"name": n, "bytes": b, "rows": r} for n, b, r in s.execute(text(
            "select c.relname, pg_total_relation_size(c.oid), greatest(c.reltuples, 0)::bigint from pg_class c join pg_namespace n on n.oid = c.relnamespace "
            "where c.relkind = 'r' and n.nspname = 'public' order by 2 desc limit 10"))]
    except Exception as e:  # pragma: no cover - shown on the page instead of failing it
        db.session.rollback()
        out["db_error"] = str(e)[:200]
    r = cache.client()
    if r:
        try:
            mem = r.info("memory")
            out["redis"] = {"used": mem.get("used_memory"), "max": mem.get("maxmemory") or None, "queue": r.llen("celery")}
        except Exception:  # pragma: no cover
            out["redis"] = None
    day = utcnow() - dt.timedelta(days=1)
    out["jobs_failed_24h"] = s.query(func.count(JobLog.id)).filter(JobLog.created_at >= day, JobLog.status == "failed").scalar()
    out["last_job_at"] = (lambda v: v.isoformat() if v else None)(s.query(func.max(JobLog.created_at)).scalar())
    return out


@bp.get("/state")
@admin_required("superadmin")
def state():
    st = server_ops.read_state()
    return ok({"helper": server_ops.status(st), "server": st, "app": _app_checks(), "time": utcnow().isoformat()})


@bp.get("/metrics")
@admin_required("superadmin")
def metrics():
    hours = min(max(request.args.get("hours", 24, type=int) or 24, 1), 168)
    return ok(server_ops.metrics(hours))


class TaskIn(Schema):
    action: str = Field(pattern="^(" + "|".join(sorted(server_ops.ACTIONS)) + ")$")
    file: str | None = Field(default=None, max_length=40)
    service: str | None = Field(default=None, max_length=10)
    source: str | None = Field(default=None, max_length=30)
    lines: int | None = Field(default=None, ge=10, le=5000)
    pull: bool = False
    confirm: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)


@bp.post("/tasks")
@admin_required("superadmin")
def start_task():
    d = parse(TaskIn)
    state = _need_helper()
    if d.action in server_ops.SENSITIVE:
        _fresh_mfa()
    args: dict = {}
    files = {f["file"] for f in (state.get("backups") or {}).get("files", [])}
    if d.action in ("restore", "prepare_download", "verify_backup"):
        if d.file or d.action != "verify_backup":
            if not d.file or not server_ops.DUMP_RE.match(d.file) or d.file not in files:
                raise not_found("Backup")
            args["file"] = d.file
    if d.action == "restore" and (d.confirm or "").strip() != "RESTORE":
        raise ApiError(422, "validation_error", "Type RESTORE to confirm", {"confirm": "Type RESTORE"})
    if d.action == "restart":
        if (d.service or "all") not in server_ops.SERVICES:
            raise ApiError(422, "validation_error", "Unknown service", {"service": "Unknown"})
        args["service"] = d.service or "all"
    if d.action == "logs":
        if d.source not in (state.get("log_sources") or []):
            raise ApiError(422, "validation_error", "Unknown log source", {"source": "Unknown"})
        args.update(source=d.source, lines=d.lines or 300)
    if d.action == "deploy":
        if d.pull and not (state.get("version") or {}).get("can_pull"):
            raise ApiError(422, "validation_error", "Automatic deploys own the code on this server: merge into main to deploy new code.")
        args["pull"] = d.pull
    if d.action == "rollback" and not (state.get("version") or {}).get("can_rollback"):
        raise conflict("There is no earlier version to roll back to yet")
    if d.action not in ("logs", "prepare_download") and server_ops.active_job(d.action):
        raise conflict(f"{LABELS[d.action]} is already queued or running")
    job = server_ops.submit(d.action, args, g.admin.email)
    if d.action != "logs":  # reading logs is routine; everything else changes the server or hands out data
        what = {"restore": f"Restore of {d.file} requested (replaces all CRM data)", "prepare_download": f"Download of backup {d.file} requested",
                "restart": f"Restart of {args.get('service')} requested", "deploy": "Deploy requested" + (" (pull new code)" if d.pull else "")}.get(d.action, f"{LABELS[d.action]} requested")
        audit.record(f"admin.server_{d.action}", entity_type="server_task", entity_id=None, summary=what + (f". Note: {d.note}" if d.note else ""),
                     after={"task_id": job["id"], **args})
        db.session.commit()
    return ok(job, status=202)


@bp.get("/tasks")
@admin_required("superadmin")
def tasks():
    action = request.args.get("action")
    if action and action not in server_ops.ACTIONS:
        action = None
    rows = server_ops.list_jobs(action, min(request.args.get("limit", 50, type=int) or 50, 300))
    if not action and request.args.get("include_logs") != "1":
        rows = [j for j in rows if j.get("action") != "logs"]
    return ok(rows)


@bp.get("/tasks/<job_id>")
@admin_required("superadmin")
def task(job_id: str):
    j = server_ops.get_job(job_id)
    if not j:
        raise not_found("Task")
    chunk, nxt = server_ops.read_log(job_id, max(request.args.get("offset", 0, type=int) or 0, 0))
    return ok({**j, "log": chunk, "next_offset": nxt})


@bp.get("/tasks/<job_id>/log")
@admin_required("superadmin")
def task_log(job_id: str):
    p = server_ops.log_path(job_id)
    if not p:
        raise not_found("Log")
    j = server_ops.get_job(job_id) or {}
    return send_file(p, mimetype="text/plain", as_attachment=True, download_name=f"crmwala-{j.get('action', 'task')}-{job_id[:8]}.log", max_age=0)


@bp.get("/downloads/<job_id>")
@admin_required("superadmin", recent_mfa=True)
def download(job_id: str):
    j = server_ops.get_job(job_id)
    p = server_ops.download_path(job_id)
    if not j or j.get("action") != "prepare_download" or not p:
        raise not_found("Download (it is kept for 30 minutes)")
    name = (j.get("result") or {}).get("file") or "crm-backup.dump"
    audit.record("admin.server_backup_downloaded", entity_type="server_task", summary=f"Downloaded backup {name}", after={"task_id": job_id})
    db.session.commit()
    return send_file(p, mimetype="application/octet-stream", as_attachment=True, download_name=name if server_ops.DUMP_RE.match(name) else "crm-backup.dump", max_age=0)


class SettingsIn(Schema):
    backup_enabled: bool
    backup_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    keep_days: int = Field(ge=1, le=365)
    verify_weekly: bool = True
    cleanup_weekly: bool = True


@bp.put("/settings")
@admin_required("superadmin", recent_mfa=True)
def settings():
    d = parse(SettingsIn)
    before = (server_ops.read_state() or {}).get("settings")
    _need_helper()
    server_ops.save_settings(d.model_dump())
    audit.record("admin.server_backup_schedule", entity_type="server_settings", summary="Changed the backup schedule", before=before, after=d.model_dump())
    db.session.commit()
    return ok(d.model_dump())


# ---- the app's own background jobs (Celery beat) ---------------------------------------------------------------------

DESCRIPTIONS = {
    "billing_lifecycle": "Trial ends, renewals, dunning and plan changes", "resume_automations": "Continues paused lead automations and WhatsApp flows",
    "send_welcome_messages": "Welcome WhatsApp to new leads", "send_wa_campaigns": "Sends queued WhatsApp campaign messages",
    "send_scheduled_emails": "Sends emails scheduled for later", "check_first_calls": "First-call timers for new leads (SLA)",
    "send_first_call_summaries": "First-call summaries to managers", "check_rentals": "Rental agreement expiry reminders",
    "send_reminders": "Task and follow-up reminders", "send_scheduled_reports": "Scheduled report emails", "release_expired_holds": "Frees unit holds that ran out",
    "sync_99acres": "Pulls new 99acres leads", "sync_marketing_feeds": "Brings in Meta Ads and Google Analytics figures for Marketing & ROI", "housekeeping": "Deletes old logs, sessions and temporary data", "cleanup_training_workspaces": "Removes expired training workspaces",
    "ops_alerts": "Emails superadmins when the server needs a look", "fetch_whatsapp_media": "Downloads WhatsApp photos and files (on demand)",
}


def _describe(cr) -> tuple[str, int]:
    """Human schedule and roughly how often it runs (seconds), from a Celery crontab (which is in UTC)."""
    minute, hour = str(cr._orig_minute), str(cr._orig_hour)
    if hour == "*":
        if minute == "*":
            return "Every minute", 60
        if minute.startswith("*/"):
            return f"Every {minute[2:]} minutes", int(minute[2:]) * 60
        if minute.isdigit():
            return f"Every hour at :{int(minute):02d}", 3600
    if minute.isdigit() and hour.isdigit():
        t = dt.datetime.combine(dt.date.today(), dt.time(int(hour), int(minute)), tzinfo=dt.timezone.utc).astimezone(IST)
        return f"Daily at {t:%H:%M} IST", 86400
    return f"cron {minute} {hour}", 86400


@bp.get("/app-jobs")
@admin_required("superadmin")
def app_jobs():
    from app.celery_app import celery

    s, now = db.session, utcnow()
    day = now - dt.timedelta(days=1)
    last = {j.name: j for j in s.query(JobLog).distinct(JobLog.name).order_by(JobLog.name, JobLog.created_at.desc())}
    stats = {n: (runs, failed, avg) for n, runs, failed, avg in s.query(
        JobLog.name, func.count(), func.count().filter(JobLog.status == "failed"), func.avg(JobLog.duration_ms)).filter(JobLog.created_at >= day).group_by(JobLog.name)}
    rows, seen = [], set()
    for entry in celery.conf.beat_schedule.values():
        name = entry["task"].removeprefix("jobs.")
        seen.add(name)
        when, every = _describe(entry["schedule"])
        lj = last.get(name)
        runs, failed, avg = stats.get(name, (0, 0, None))
        age = (now - lj.created_at).total_seconds() if lj else None
        rows.append({"name": name, "description": DESCRIPTIONS.get(name, ""), "schedule": when, "every_s": every, "runs_24h": runs, "failed_24h": failed,
                     "avg_ms": int(avg) if avg is not None else None, "last": lj.to_dict() if lj else None,
                     "late": age is not None and age > every * 2 + 300})
    for name, lj in last.items():
        if name not in seen:
            runs, failed, avg = stats.get(name, (0, 0, None))
            rows.append({"name": name, "description": DESCRIPTIONS.get(name, ""), "schedule": "When needed", "every_s": None, "runs_24h": runs, "failed_24h": failed,
                         "avg_ms": int(avg) if avg is not None else None, "last": lj.to_dict(), "late": False})
    workers = None
    if not current_app.config.get("CELERY_ALWAYS_EAGER"):
        try:
            workers = len(celery.control.inspect(timeout=1.0).ping() or {})
        except Exception:
            workers = 0
    failures = [j.to_dict() for j in s.query(JobLog).filter(JobLog.status == "failed").order_by(JobLog.created_at.desc()).limit(25)]
    return ok({"jobs": rows, "workers": workers, "failures": failures})


@bp.get("/app-jobs/<name>/runs")
@admin_required("superadmin")
def app_job_runs(name: str):
    if not re.fullmatch(r"[a-z0-9_]{1,80}", name):
        raise not_found("Job")
    rows = db.session.query(JobLog).filter(JobLog.name == name).order_by(JobLog.created_at.desc()).limit(min(request.args.get("limit", 50, type=int) or 50, 200))
    return ok([r.to_dict() for r in rows])


@bp.post("/app-jobs/<name>/run")
@admin_required("superadmin")
def run_app_job(name: str):
    from app.celery_app import celery
    from app.jobs import tasks as _tasks  # noqa: F401 - registers the tasks

    allowed = {e["task"].removeprefix("jobs.") for e in celery.conf.beat_schedule.values()}
    if name not in allowed:
        raise not_found("Job")
    task = celery.tasks[f"jobs.{name}"]
    audit.record("admin.job_run", entity_type="job", summary=f"Ran background job {name} by hand")
    db.session.commit()
    workers = 0
    if not current_app.config.get("CELERY_ALWAYS_EAGER"):
        try:
            workers = len(celery.control.inspect(timeout=1.0).ping() or {})
        except Exception:
            workers = 0
    if workers:
        res = task.delay()
        return ok({"mode": "worker", "task_id": res.id}, status=202)
    detail = task()  # no worker (Render free tier, dev): run it here and now
    return ok({"mode": "inline", "detail": detail if isinstance(detail, dict) else {}})

