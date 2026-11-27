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


def size_matches(label: str, bhk: str | None) -> bool:
    """Is a flat of size `bhk` one of a project's "3 BHK" size? Same reading as the Inventory size filter."""
    from app.services import inventory

    return bool(bhk and label) and re.search(inventory.bhk_regex(label.strip()), bhk, re.I) is not None


def clean_size_defaults(workspace_id, label: str, values: dict | None) -> dict:
    """A project size's default flat-field answers, checked like a flat's own and kept only for fields that show for that size."""
    if not values:
        return {}
    checked = validate(workspace_id, "unit", values, partial=True)
    defs = {d.key: d for d in definitions(workspace_id, "unit")}
    return {k: v for k, v in checked.items() if k in defs and (not defs[k].applies_sizes or any(z.strip().lower() == label.strip().lower() or size_matches(z, label) for z in defs[k].applies_sizes))}


def fill_size_defaults(project, units=None) -> int:
    """Give flats the default answers of their project size, only where a flat has no answer yet: a flat's own answer (even No) always wins.
    Returns how many flats changed."""
    from app.models import Unit

    sizes = [z for z in (project.sizes or []) if z.get("defaults")]
    if not sizes:
        return 0
    defs = definitions(project.workspace_id, "unit")
    if units is None:
        units = db.session.query(Unit).filter(Unit.project_id == project.id, Unit.deleted_at.is_(None), Unit.bhk.isnot(None)).all()
    n = 0
    for u in units:
        z = next((z for z in sizes if size_matches(z["label"], u.bhk)), None)
        if not z:
            continue
        cur = dict(u.custom or {})
        manual = set(u.custom_manual or [])
        add = {d.key: z["defaults"][d.key] for d in defs if d.key in z["defaults"] and d.key not in cur and d.key not in manual and unit_applies(d, u.kind, u.bhk)}
        if add:
            u.custom = {**cur, **add}
            n += 1
    return n


def defaults_for(project, bhk: str | None) -> dict:
    """The default flat-field answers of the project size this flat belongs to ({} when none)."""
    z = next((z for z in (project.sizes or []) if size_matches(z.get("label", ""), bhk)), None) if project else None
    return dict((z or {}).get("defaults") or {})


def mark_manual(unit, project, submitted: dict) -> None:
    """After a flat is saved from Edit details: an answer that differs from its size's default (or clears one) is the flat's own;
    one equal to the default follows the default again."""
    defaults = defaults_for(project, unit.bhk)
    manual = set(unit.custom_manual or [])
    for k, v in submitted.items():
        blank = v in (None, "", [])
        if (blank and k in defaults) or (not blank and defaults.get(k, None) != v):
            manual.add(k)
        else:
            manual.discard(k)
    manual &= set((unit.custom or {}).keys()) | set(defaults.keys())
    unit.custom_manual = sorted(manual)


def size_flats(project) -> dict[str, dict]:
    """Per project size: how many flats it has and how many have an answer set by hand. For the "update flats?" question."""
    from app.models import Unit

    out = {z["label"]: {"flats": 0, "by_hand": 0} for z in (project.sizes or []) if z.get("label")}
    for bhk, manual in db.session.query(Unit.bhk, Unit.custom_manual).filter(Unit.project_id == project.id, Unit.deleted_at.is_(None), Unit.bhk.isnot(None)):
        label = next((lb for lb in out if size_matches(lb, bhk)), None)
        if label:
            out[label]["flats"] += 1
            out[label]["by_hand"] += 1 if manual else 0
    return out


def apply_changed_defaults(project, before_sizes: list[dict], mode: str) -> int:
    """A size's defaults changed: give its flats the new answers. mode "keep_manual" skips answers set by hand on a flat;
    "all" overwrites them too (and they follow the default again). A default that was removed is cleared where it came from the default."""
    from app.models import Unit

    old = {z.get("label"): dict(z.get("defaults") or {}) for z in before_sizes or []}
    defs = {d.key: d for d in definitions(project.workspace_id, "unit")}
    changed = {}
    for z in project.sizes or []:
        new, prev = dict(z.get("defaults") or {}), old.get(z["label"], {})
        diff = {k: new.get(k) for k in set(new) | set(prev) if new.get(k) != prev.get(k)}
        if diff:
            changed[z["label"]] = diff
    if not changed:
        return 0
    n = 0
    for u in db.session.query(Unit).filter(Unit.project_id == project.id, Unit.deleted_at.is_(None), Unit.bhk.isnot(None)).all():
        label = next((lb for lb in changed if size_matches(lb, u.bhk)), None)
        if not label:
            continue
        cur, manual = dict(u.custom or {}), set(u.custom_manual or [])
        touched = False
        for k, v in changed[label].items():
            if k in manual and mode != "all":
                continue
            d = defs.get(k)
            if d is None or not unit_applies(d, u.kind, u.bhk):
                continue
            if v is None:
                if k not in manual:
                    cur.pop(k, None)
            else:
                cur[k] = v
            manual.discard(k)
            touched = True
        if touched:
            u.custom, u.custom_manual = cur, sorted(manual)
            n += 1
    return n
