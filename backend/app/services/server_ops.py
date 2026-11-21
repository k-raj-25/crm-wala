"""The API's side of the Admin panel's Server pages.

On the VPS a root service (deploy/hostinger/ops_agent.py) does the work that needs the server itself: backups, restores,
deploys, restarts, logs, health checks. It shares one folder with the API container (OPS_DIR):

    OPS_DIR/inbox/requests/<id>.json   we ask for a task here (the only thing the API can write, besides settings.json)
    OPS_DIR/inbox/settings.json        backup schedule
    OPS_DIR/out/...                    read-only for us: state.json, metrics.jsonl, jobs/<id>.json|.log, downloads/

The helper accepts only its fixed task names and checks every argument again, so nothing here can become a shell command.
Where there is no helper (Render, local dev) `status()` says so and the pages show the app-level checks only.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid

from flask import current_app

DUMP_RE = re.compile(r"^crm-\d{8}-\d{4,6}\.dump$")
ID_RE = re.compile(r"^[0-9a-f]{32}$")
SERVICES = ("api", "worker", "web", "admin", "all")
ACTIONS = {"backup", "restore", "verify_backup", "deploy", "rollback", "restart", "cleanup", "renew_cert", "logs", "prepare_download"}
SENSITIVE = {"restore", "deploy", "rollback", "restart", "prepare_download"}  # need a fresh authenticator code
STALE_AFTER = 120  # seconds without a heartbeat before we call the helper offline (it writes every 30 s)


def _dir(*parts: str) -> str:
    return os.path.join(current_app.config["OPS_DIR"], *parts)


def _read_json(path: str, default=None, limit: int = 4 << 20):
    try:
        if os.path.getsize(path) > limit:
            return default
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _age(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(iso)).total_seconds()
    except ValueError:
        return None


def read_state() -> dict | None:
    return _read_json(_dir("out", "state.json"))


def status(state: dict | None = None) -> dict:
    """Is the helper there and alive? reason: not_installed (no shared folder: Render/dev) | not_running | stale | ok."""
    if not os.path.isdir(_dir("inbox")):
        return {"connected": False, "reason": "not_installed"}
    state = read_state() if state is None else state
    if not state:
        return {"connected": False, "reason": "not_running"}
    age = _age((state.get("agent") or {}).get("heartbeat"))
    if age is None or age > STALE_AFTER:
        return {"connected": False, "reason": "stale", "heartbeat_age_s": age}
    return {"connected": True, "reason": "ok", "heartbeat_age_s": age}


def submit(action: str, args: dict, requested_by: str) -> dict:
    """Queue a task for the helper. The caller has already checked the action, its arguments and the admin's rights."""
    job_id = uuid.uuid4().hex
    req = {"id": job_id, "action": action, "args": args, "requested_by": requested_by, "requested_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    d = _dir("inbox", "requests")
    tmp = os.path.join(d, f".{job_id}.tmp")  # the helper only picks up *.json, so it never sees a half-written file
    with open(tmp, "w") as f:
        json.dump(req, f)
    os.replace(tmp, os.path.join(d, f"{job_id}.json"))
    return {**req, "status": "sent", "result": {}}


def get_job(job_id: str) -> dict | None:
    if not ID_RE.match(job_id or ""):
        return None
    j = _read_json(_dir("out", "jobs", f"{job_id}.json"))
    if j:
        return j
    if os.path.exists(_dir("inbox", "requests", f"{job_id}.json")):
        return {"id": job_id, "status": "sent", "result": {}}  # written, not picked up yet (the helper looks every second)
    return None


def read_log(job_id: str, offset: int = 0, limit: int = 256 * 1024) -> tuple[str, int]:
    """A chunk of a task's output from `offset`, so the dialog can follow a long restore without re-reading it all."""
    if not ID_RE.match(job_id or ""):
        return "", 0
    try:
        with open(_dir("out", "jobs", f"{job_id}.log"), "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            offset = max(0, min(offset, size))
            if size - offset > limit and offset == 0:
                offset = size - limit  # first read of a huge log: start near the end
            f.seek(offset)
            data = f.read(limit)
        return data.decode("utf-8", "replace"), offset + len(data)
    except OSError:
        return "", 0


def log_path(job_id: str) -> str | None:
    p = _dir("out", "jobs", f"{job_id}.log")
    return p if ID_RE.match(job_id or "") and os.path.isfile(p) else None


def list_jobs(action: str | None = None, limit: int = 50) -> list[dict]:
    d = _dir("out", "jobs")
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return []
    names.sort(key=lambda n: os.path.getmtime(os.path.join(d, n)), reverse=True)
    out = []
    for n in names:
        j = _read_json(os.path.join(d, n), limit=1 << 16)
        if not j or (action and j.get("action") != action):
            continue
        out.append(j)
        if len(out) >= limit:
            break
    return out


def active_job(action: str) -> dict | None:
    pending = []
    try:
        pending = [_read_json(os.path.join(_dir("inbox", "requests"), n)) for n in os.listdir(_dir("inbox", "requests")) if n.endswith(".json")]
    except OSError:
        pass
    for j in pending + list_jobs(action, 20):
        if j and j.get("action") == action and j.get("status", "sent") in ("sent", "queued", "running"):
            return j
    return None


def download_path(job_id: str) -> str | None:
    p = _dir("out", "downloads", f"{job_id}.dump")
    return p if ID_RE.match(job_id or "") and os.path.isfile(p) else None


def save_settings(data: dict) -> None:
    p = _dir("inbox", "settings.json")
    with open(p + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(p + ".tmp", p)


def metrics(hours: int = 24, points: int = 288) -> list[dict]:
    """Host CPU / memory / disk / network samples (one a minute), averaged into at most `points` buckets."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    rows = []
    try:
        with open(_dir("out", "metrics.jsonl")) as f:
            for line in f:
                try:
                    r = json.loads(line)
                    if dt.datetime.fromisoformat(r["t"]) >= cutoff:
                        rows.append(r)
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return []
    if len(rows) <= points:
        return rows
    size = -(-len(rows) // points)
    out = []
    for i in range(0, len(rows), size):
        chunk = rows[i:i + size]
        b = {"t": chunk[-1]["t"]}
        for k in ("cpu", "load", "mem", "swap", "disk", "rx", "tx"):
            vals = [c[k] for c in chunk if isinstance(c.get(k), (int, float))]
            b[k] = round(max(vals) if k in ("cpu", "load") else sum(vals) / len(vals), 1) if vals else None  # peaks matter for CPU
        out.append(b)
    return out


# ---- alerts by email (Celery job ops_alerts, every 5 minutes) --------------------------------------------------------

ALERT_TTL = {"critical": 12 * 3600, "warning": 24 * 3600}
QUIET_KEYS = {"offsite": 7 * 86400, "reboot": 3 * 86400}  # useful nudges, not emergencies: remind now and then


def current_alerts() -> list[dict]:
    """The helper's own alerts, plus one if the helper itself has gone quiet (then backups and checks are paused)."""
    st = status()
    if st["reason"] == "not_installed":
        return []
    state = read_state() or {}
    if not st["connected"]:
        mins = int((st.get("heartbeat_age_s") or 0) // 60)
        return [{"key": "helper_down", "level": "critical", "title": "The server helper has stopped",
                 "detail": ("No update for %d minutes. " % mins if mins else "") + "Backups, restores and monitoring are paused. On the server: systemctl restart crmwala-ops"}]
    return [a for a in state.get("alerts") or [] if a.get("level") in ALERT_TTL]


def notify_alerts() -> dict:
    from app.core import cache
    from app.extensions import db
    from app.models import AdminUser
    from app.services import email as email_service

    alerts = current_alerts()
    r = cache.client()
    if not alerts or r is None:
        return {"alerts": len(alerts), "sent": 0}
    new = [a for a in alerts if r.set(f"ops_alert:{a['key']}:{a['level']}", "1", nx=True, ex=QUIET_KEYS.get(a["key"], ALERT_TTL[a["level"]]))]
    if not new:
        return {"alerts": len(alerts), "sent": 0}
    to = {a.email for a in db.session.query(AdminUser).filter(AdminUser.role == "superadmin", AdminUser.status == "active")}
    to |= {e.strip() for e in current_app.config.get("OPS_ALERT_EMAILS", "").split(",") if "@" in e}
    worst = "critical" if any(a["level"] == "critical" for a in new) else "warning"
    subject = f"[CRM Wala server] {new[0]['title']}" + (f" (+{len(new) - 1} more)" if len(new) > 1 else "")
    from markupsafe import escape

    items = "".join(f"<li style='margin:0 0 10px'><b style='color:{'#b91c1c' if a['level'] == 'critical' else '#b45309'}'>{escape(a['title'])}</b><br>"
                    f"<span style='color:#555'>{escape(a.get('detail') or '')}</span></li>" for a in new)
    link = current_app.config["ADMIN_ORIGIN"].rstrip("/") + "/server"
    html = (f"<div style='font-family:system-ui,sans-serif;font-size:14px;line-height:1.5'><p>The CRM server needs a look ({worst}):</p><ul style='padding-left:18px'>{items}</ul>"
            f"<p><a href='{escape(link)}'>Open Server in the Admin panel</a></p><p style='color:#888;font-size:12px'>You get each alert once (repeated after 12 to 24 hours if it is still there).</p></div>")
    sent = sum(1 for addr in sorted(to) if email_service.send_raw(addr, subject, html, template_key="ops_alert"))
    return {"alerts": len(alerts), "new": [a["key"] for a in new], "sent": sent}
