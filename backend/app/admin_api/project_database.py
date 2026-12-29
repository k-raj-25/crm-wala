"""Super Admin: load the Database page's Excel file, and see which companies open the most projects."""
from __future__ import annotations

import datetime as dt

from flask import Blueprint, request
from sqlalchemy import func

from app.admin_api.auth import admin_required
from app.core.errors import bad_request
from app.core.responses import ok
from app.extensions import db
from app.models import DatabaseOpen, DatabaseProject, Workspace
from app.models.base import utcnow
from app.services import audit
from app.services import project_database as svc

bp = Blueprint("admin_project_database", __name__, url_prefix="/admin-api/v1/database")


@bp.get("")
@admin_required()
def overview():
    total, updated = db.session.query(func.count(DatabaseProject.id), func.max(DatabaseProject.updated_at)).one()
    opened = func.count(func.distinct(DatabaseOpen.project_id))
    rows = db.session.query(Workspace, opened, func.count(func.distinct(DatabaseOpen.user_id)), func.max(DatabaseOpen.opened_at)).join(
        DatabaseOpen, DatabaseOpen.workspace_id == Workspace.id).filter(DatabaseOpen.opened_at > utcnow() - dt.timedelta(days=30)).group_by(Workspace.id).order_by(opened.desc()).limit(50)
    return ok({"total": total, "updated_at": updated.isoformat() if updated else None,
               "companies": [{"id": str(w.id), "name": w.name, "opened": n, "people": people, "last_opened_at": last.isoformat(), "limit": svc.company_limit(w)} for w, n, people, last in rows]})


@bp.post("/upload")
@admin_required("superadmin")
def upload():
    f = request.files.get("file")
    if f is None:
        raise bad_request("Choose the Excel file first.", "no_file")
    out = svc.load(f.read())
    audit.record("database.uploaded", entity_type="database", summary=f"Uploaded the project database: {out['added']} added, {out['updated']} updated", after=out)
    db.session.commit()
    return ok(out)
