"""The Database page: look up real projects shared by every workspace (see services/project_database.py)."""
from __future__ import annotations

from flask import Blueprint, request

from app.core.auth import protect
from app.core.errors import bad_request
from app.core.responses import ok
from app.extensions import db
from app.services import project_database as svc

bp = Blueprint("project_database", __name__, url_prefix="/api/v1/database")


@bp.get("/projects")
@protect("projects.read")
def search():
    a = request.args
    try:
        page, budget = int(a.get("page", 1)), float(a["budget"]) if a.get("budget") else None
    except ValueError:
        raise bad_request("page and budget must be numbers")
    rows, meta = svc.search(q=a.get("q", ""), market=a.get("market", ""), status=a.get("status", ""), bhk=a.get("bhk", ""), budget=budget, sort=a.get("sort", "name"), page=page,
                            per_page=svc.SUGGESTIONS if a.get("suggest") else svc.PER_PAGE)
    return ok(rows, meta)


@bp.get("/projects/<uuid:pid>")
@protect("projects.read")
def open_project(pid):
    out = svc.open_project(pid)
    db.session.commit()
    return ok(out)
