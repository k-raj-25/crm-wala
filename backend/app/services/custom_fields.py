from __future__ import annotations

import datetime as dt
import re
from typing import Any

from app.core.errors import ApiError
from app.extensions import db
from app.models import CustomFieldDef

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_URL = re.compile(r"^https?://[^\s]+$", re.I)
_PHONE = re.compile(r"^[+\d][\d\s().-]{5,}$")
TYPES = ["text", "number", "currency", "date", "dropdown", "radio", "multi_select", "checkbox", "url", "email", "phone"]


def definitions(workspace_id, entity_type: str) -> list[CustomFieldDef]:
    return db.session.query(CustomFieldDef).filter_by(workspace_id=workspace_id, entity_type=entity_type).order_by(CustomFieldDef.position).all()


def _coerce(d: CustomFieldDef, v: Any) -> Any:
    t = d.field_type
    if t in ("text",):
        return str(v)[:2000]
    if t in ("number", "currency"):
        return float(v)
    if t == "checkbox":
        if isinstance(v, bool):
            return v
        raise ValueError("must be true or false")
    if t == "date":
        dt.date.fromisoformat(str(v)[:10])
        return str(v)[:10]
    if t in ("dropdown", "radio"):
        if v not in d.options:
            raise ValueError("choose one of the listed options")
        return v
    if t == "multi_select":
        if not isinstance(v, list) or any(i not in d.options for i in v):
            raise ValueError("choose from the listed options")
        return v
    if t == "url":
        if not _URL.match(str(v)):
            raise ValueError("must be a valid http(s) URL")
        return str(v)
    if t == "email":
        if not _EMAIL.match(str(v)):
            raise ValueError("must be a valid email")
        return str(v)
    if t == "phone":
        if not _PHONE.match(str(v)):
            raise ValueError("must be a valid phone number")
        return str(v)
    return v


def validate(workspace_id, entity_type: str, values: dict | None, existing: dict | None = None, *, partial: bool = False) -> dict:
    """Validate custom-field values against workspace definitions; unknown keys are rejected."""
    defs = {d.key: d for d in definitions(workspace_id, entity_type)}
    merged = dict(existing or {})
    errors: dict[str, str] = {}
    for k, v in (values or {}).items():
        d = defs.get(k)
        if d is None:
            errors[f"custom.{k}"] = "Unknown custom field"
            continue
        if v in (None, "", []):
            merged.pop(k, None)
            continue
        try:
            merged[k] = _coerce(d, v)
        except (ValueError, TypeError) as e:
            errors[f"custom.{k}"] = f"{d.label}: {e}"
    for k, d in defs.items():
        if partial and k not in (values or {}):
            continue
        if d.required and merged.get(k) in (None, "", []):
            errors[f"custom.{k}"] = f"{d.label} is required"
    if errors:
        raise ApiError(422, "validation_error", "Please check the highlighted fields", errors)
    return merged


FILTERABLE = ("dropdown", "radio", "multi_select", "checkbox")


def filter_conditions(workspace_id, entity_type: str, column, args, prefix: str = "cf_") -> list:
    """`?cf_<key>=A,B` filters a list by a dropdown, multi-select or checkbox field (`cf_<key>=true` for a ticked box).
    Uses JSONB containment, so the GIN index on `custom` serves it."""
    from sqlalchemy import or_

    out = []
    for d in definitions(workspace_id, entity_type):
        raw = args.get(f"{prefix}{d.key}")
        if not raw or d.field_type not in FILTERABLE:
            continue
        if d.field_type == "checkbox":
            out.append(column.contains({d.key: True}) if raw == "true" else ~column.contains({d.key: True}))
            continue
        vals = [v for v in raw.split(",") if v in d.options]
        if vals:
            wrap = (lambda v: [v]) if d.field_type == "multi_select" else (lambda v: v)
            out.append(or_(*[column.contains({d.key: wrap(v)}) for v in vals]))
    return out


def from_text(d: CustomFieldDef, raw: str) -> Any:
    """A spreadsheet cell as this field's value: 'Yes' ticks a box, 'a; b' picks two options, an option matches without case."""
    s = raw.strip()
    if d.field_type == "checkbox":
        k = s.lower()
        if k in ("yes", "y", "true", "1", "✓", "haan", "ha"):
            return True
        if k in ("no", "n", "false", "0", "nahi"):
            return False
        raise ValueError("use Yes or No")
    if d.field_type in ("number", "currency"):
        cleaned = re.sub(r"[^\d.\-]", "", s)
        if not cleaned:
            raise ValueError("must be a number")
        return float(cleaned)
    by_lower = {o.lower(): o for o in d.options}
    if d.field_type in ("dropdown", "radio"):
        return by_lower.get(s.lower(), s)
    if d.field_type == "multi_select":
        return [by_lower.get(p.strip().lower(), p.strip()) for p in re.split(r"[,;|]", s) if p.strip()]
    if d.field_type == "date":
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else s
    return s


def unit_applies(d: CustomFieldDef, kind: str | None, bhk: str | None) -> bool:
    """Does this flat field show for a flat of this type and size? A field with no sizes or types picked shows for every flat."""
    from app.services import inventory

    if d.applies_kinds and (kind or "") not in d.applies_kinds:
        return False
    if d.applies_sizes:
        return bool(bhk) and any(re.search(inventory.bhk_regex(z), bhk, re.I) for z in d.applies_sizes)
    return True


def prune_unit(workspace_id, custom: dict | None, kind: str | None, bhk: str | None) -> dict:
    """Drop saved values of flat fields that don't belong to the flat's current type and size, so a changed size never keeps stale answers."""
    out = dict(custom or {})
    for d in definitions(workspace_id, "unit"):
        if d.key in out and not unit_applies(d, kind, bhk):
            out.pop(d.key)
    return out
