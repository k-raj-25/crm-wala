from __future__ import annotations

import re
import uuid

from flask import Blueprint, g, request
from sqlalchemy import and_, exists, func

from app.core import search_expr
from app.core.auth import protect
from app.core.crud import CrudResource
from app.core.responses import ok
from app.extensions import db
from app.models import Company, Contact, Deal, Project
from app.schemas.crm import CompanyIn, CompanyPatch
from app.services import activities
from app.services.tags import ensure_tags

bp = Blueprint("companies", __name__, url_prefix="/api/v1/companies")


def domain_of(website: str | None) -> str | None:
    if not website:
        return None
    d = re.sub(r"^https?://", "", website.strip().lower()).split("/")[0]
    return d.removeprefix("www.") or None


class CompanyResource(CrudResource):
    name, entity_type, model = "companies", "company", Company
    create_schema, patch_schema = CompanyIn, CompanyPatch
    search_cols = [search_expr.COMPANIES]
    sort_fields = {
        "created_at": Company.created_at, "updated_at": Company.updated_at, "name": Company.name, "industry": Company.industry,
        "size": Company.size, "annual_revenue": Company.annual_revenue, "last_activity_at": Company.last_activity_at,
    }
    filters = {
        "owner_id": ("in", Company.owner_id), "industry": ("in", Company.industry), "size": ("in", Company.size),
        "tags": ("array", Company.tags), "created_at": ("date", Company.created_at), "location": ("in", Company.location),
        "annual_revenue": ("num", Company.annual_revenue), "last_activity_at": ("date", Company.last_activity_at),
    }
    refs = {"owner_id": "member"}
    custom_fields = True
    export_columns = [
        ("Company name", lambda o: o.name), ("Website", lambda o: o.website), ("Industry", lambda o: o.industry), ("Size", lambda o: o.size),
        ("Location", lambda o: o.location), ("Annual revenue", lambda o: o.annual_revenue), ("Phone", lambda o: o.phone),
        ("Owner", lambda o: o._owner_name), ("Owner email", lambda o: o._owner_email), ("Tags", lambda o: o.tags), ("Notes", lambda o: o.description),
        ("Last activity", (lambda o: o.last_activity_at.isoformat() if o.last_activity_at else "")), ("Created", lambda o: o.created_at.isoformat()),
    ]

    def extra_filters(self, q):
        """Yes/no filters: builders with (or without) projects in the CRM, open deals, clients or a website."""
        checks = {
            # a project belongs to a builder when its Builder / developer name is the builder's name
            "has_projects": exists().where(Project.workspace_id == Company.workspace_id, Project.deleted_at.is_(None),
                                           func.lower(func.trim(Project.developer)) == func.lower(func.trim(Company.name))),
            "has_deals": exists().where(Deal.company_id == Company.id, Deal.deleted_at.is_(None), Deal.status == "open"),
            "has_clients": exists().where(Contact.company_id == Company.id, Contact.deleted_at.is_(None)),
            "has_website": and_(Company.website.is_not(None), Company.website != ""),
        }
        for param, cond in checks.items():
            v = request.args.get(param)
            if v == "yes":
                q = q.where(cond)
            elif v == "no":
                q = q.where(~cond)
        return q

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        if not objs:
            return out
        ids = [o.id for o in objs]
        contacts = dict(db.session.query(Contact.company_id, func.count()).filter(Contact.company_id.in_(ids), Contact.deleted_at.is_(None)).group_by(Contact.company_id).all())
        deals = {r[0]: (r[1], float(r[2] or 0)) for r in db.session.query(Deal.company_id, func.count(), func.sum(Deal.value)).filter(
            Deal.company_id.in_(ids), Deal.deleted_at.is_(None), Deal.status == "open").group_by(Deal.company_id).all()}
        names = {o.id: o.name.strip().lower() for o in objs}
        projects = dict(db.session.query(func.lower(func.trim(Project.developer)), func.count()).filter(
            Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None), func.lower(func.trim(Project.developer)).in_(set(names.values())))
            .group_by(func.lower(func.trim(Project.developer))).all())
        for d in out:
            cid = uuid.UUID(d["id"])
            d["projects_count"] = projects.get(names.get(cid), 0)
            d["contacts_count"] = contacts.get(cid, 0)
            d["open_deals_count"], d["open_deals_value"] = deals.get(cid, (0, 0.0))
        return out

    def prepare_create(self, data):
        data["owner_id"] = data.get("owner_id") or g.user.id
        data["domain"] = domain_of(data.get("website"))
        return data

    def prepare_update(self, obj, changes):
        if "website" in changes:
            changes["domain"] = domain_of(changes["website"])
        return changes

    def after_create(self, c, data):
        ensure_tags(c.tags)
        activities.log_activity("created", "Company created", company_id=c.id)

    def after_update(self, c, before, changes):
        if "tags" in changes:
            ensure_tags(c.tags)


res = CompanyResource()
res.register(bp)


@bp.get("/facets")
@protect("companies.read")
def facets():
    """The industries, sizes and locations your builders use, with how many builders have each, for the list's filters."""
    out = {}
    for key, col in (("industries", Company.industry), ("sizes", Company.size), ("locations", Company.location)):
        rows = (db.session.query(col, func.count()).filter(Company.workspace_id == g.workspace.id, Company.deleted_at.is_(None), col.is_not(None), col != "")
                .group_by(col).order_by(func.count().desc(), col).limit(200).all())
        out[key] = [{"value": v, "count": n} for v, n in rows]
    return ok(out)


@bp.get("/<uuid:ident>/summary")
@protect("companies.read")
def summary(ident):
    c = res.get_or_404(ident)
    won = db.session.query(func.count(), func.coalesce(func.sum(Deal.value), 0)).filter(Deal.company_id == c.id, Deal.deleted_at.is_(None), Deal.status == "won").one()
    open_ = db.session.query(func.count(), func.coalesce(func.sum(Deal.value), 0)).filter(Deal.company_id == c.id, Deal.deleted_at.is_(None), Deal.status == "open").one()
    contacts = db.session.query(func.count()).filter(Contact.company_id == c.id, Contact.deleted_at.is_(None)).scalar()
    return ok({"won_count": won[0], "won_value": float(won[1]), "open_count": open_[0], "open_value": float(open_[1]), "contacts_count": contacts})
