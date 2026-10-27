"""Automatic welcome WhatsApp / email for new leads: the owner's settings and the log of what went out."""
from __future__ import annotations

import uuid

from flask import Blueprint, g
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError
from app.core.responses import ok
from app.extensions import db
from app.models import Project
from app.schemas.common import Schema, parse
from app.services import audit
from app.services import auto_welcome as svc

bp = Blueprint("auto_welcome", __name__, url_prefix="/api/v1/auto-welcome")


def _view() -> dict:
    projects = db.session.query(Project.id, Project.name).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)) \
        .order_by(Project.name).limit(300).all()
    return {"settings": svc.settings_for(g.workspace), "placeholders": svc.PLACEHOLDERS, "fallbacks": svc.FALLBACKS,
            "sources": svc.known_sources(g.workspace.id), "projects": [{"id": str(i), "name": n} for i, n in projects]}


@bp.get("/settings")
@protect("settings.manage")
def get_settings():
    return ok(_view())


class TemplateIn(Schema):
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(min_length=1, max_length=15)
    body: str | None = Field(default=None, max_length=4096)
    body_params: int = Field(default=0, ge=0, le=20)
    param_names: list[str] = Field(default_factory=list, max_length=20)
    header: str | None = None


class WhatsAppIn(Schema):
    enabled: bool | None = None
    template: TemplateIn | None = None
    params: list[str] | None = Field(default=None, max_length=20)
    clear_template: bool | None = None


class EmailIn(Schema):
    enabled: bool | None = None
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=10000)


class RulesIn(Schema):
    sources: list[str] | None = Field(default=None, max_length=50)
    project_ids: list[uuid.UUID] | None = Field(default=None, max_length=300)
    min_budget: float | None = Field(default=None, ge=0)
    clear_min_budget: bool | None = None
    allow_no_budget: bool | None = None
    skip_duplicates: bool | None = None
    exclude_tags: list[str] | None = Field(default=None, max_length=50)
    include_imports: bool | None = None


class SettingsIn(Schema):
    enabled: bool | None = None
    whatsapp: WhatsAppIn | None = None
    email: EmailIn | None = None
    rules: RulesIn | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=2000)


def _bad(field: str, msg: str):
    raise ApiError(422, "validation_error", msg, {field: msg})


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    d = parse(SettingsIn)
    ch = d.model_dump(exclude_none=True, mode="json")
    wa, rules = ch.get("whatsapp"), ch.get("rules")
    if wa is not None:
        if wa.pop("clear_template", None):
            wa.update(template=None, params=[], enabled=False)
        t = wa.get("template")
        if t and t.get("header") not in (None, "TEXT"):
            _bad("template", "Pick a template without a document or image header for welcome messages.")
        if "params" in wa:
            wa["params"] = [p.strip()[:1000] for p in wa["params"]]
    if rules is not None:
        if rules.pop("clear_min_budget", None):
            rules["min_budget"] = None
        for k in ("sources", "exclude_tags"):
            if k in rules:
                rules[k] = list(dict.fromkeys(s.strip().lower()[:60] for s in rules[k] if s.strip()))
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    if after["whatsapp"]["enabled"] and not after["whatsapp"]["template"]:
        _bad("whatsapp", "Choose an approved WhatsApp template first.")
    tpl = after["whatsapp"]["template"]
    if after["whatsapp"]["enabled"] and tpl and len([p for p in after["whatsapp"]["params"] if p.strip()]) < int(tpl.get("body_params") or 0):
        _bad("whatsapp", "Fill in every variable of the WhatsApp template.")
    if after["email"]["enabled"] and not (after["email"]["subject"].strip() and after["email"]["body"].strip()):
        _bad("email", "The welcome email needs a subject and a message.")
    for text in (after["email"]["subject"], after["email"]["body"], *after["whatsapp"]["params"]):
        unknown = sorted({v for v in svc.placeholder_names(text) if v not in svc.PLACEHOLDERS})
        if unknown:
            _bad("placeholders", f"Unknown placeholder {{{{{unknown[0]}}}}}. Use one of: " + ", ".join("{{" + k + "}}" for k in svc.PLACEHOLDERS))
    audit.record("workspace.auto_welcome_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Welcome message settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


@bp.get("/log")
@protect("settings.manage")
def recent():
    return ok(svc.recent(g.workspace.id))
