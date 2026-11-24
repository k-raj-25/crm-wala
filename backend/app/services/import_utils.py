"""Small helpers every spreadsheet import shares: reading a cell as a date or an amount, finding a team member or a project by
the name written in the file, and turning a custom-field column into a checked value."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from flask import g

from app.core.errors import ApiError
from app.extensions import db
from app.models import Project, User, WorkspaceMember
from app.services import custom_fields

CUSTOM_ENTITY = {"leads": "lead", "contacts": "contact", "companies": "company", "deals": "deal", "projects": "project"}


def clean_cell(v: Any) -> Any:
    """An exported file protects cells that start with = + - @ by putting a ' in front; take it off again."""
    if isinstance(v, str):
        v = v.strip()
        if len(v) > 1 and v[0] == "'" and v[1] in "=+-@":
            return v[1:]
    return v


def when(v: str, *, date_only: bool = False) -> str:
    """2026-12-31, 2026-12-31 10:30, 31/12/2026 or 31-12-2026 18:00 -> an ISO date or date-time. Raises ValueError for anything else."""
    s = v.strip()
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?:[ T,]+(\d{1,2}):(\d{2}))?", s)
    if m:
        s = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" + (f"T{int(m[4]):02d}:{m[5]}:00" if m[4] else "")
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Use a date like 2026-12-31 or 31/12/2026") from None
    return parsed.date().isoformat() if date_only else s


def money(v: str) -> float | None:
    """'1.2 Cr', '85 lakh', '₹ 50,000' or '500000' -> a number."""
    from app.services.ai import extract

    vals = extract.money_values(v)
    if vals:
        return vals[0]
    cleaned = re.sub(r"[^\d.\-]", "", v)
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def yes_no(v: str) -> bool:
    k = v.strip().lower()
    if k in ("yes", "y", "true", "1", "haan", "ha"):
        return True
    if k in ("no", "n", "false", "0", "nahi", ""):
        return False
    raise ValueError("Use Yes or No")


class Lookups:
    """Team members and projects of this workspace, read once per import."""

    def __init__(self) -> None:
        ws = g.workspace.id
        self.by_email: dict[str, Any] = {}
        names: dict[str, list] = {}
        rows = db.session.query(User.id, User.name, User.email).join(WorkspaceMember, WorkspaceMember.user_id == User.id).filter(
            WorkspaceMember.workspace_id == ws, WorkspaceMember.status == "active").all()
        for r in rows:
            self.by_email[str(r.email).lower()] = r.id
            names.setdefault(r.name.strip().lower(), []).append(r.id)
        self.by_name = {k: v[0] for k, v in names.items() if len(v) == 1}
        self.ambiguous = {k for k, v in names.items() if len(v) > 1}
        self._projects: dict[str, Any] | None = None

    def owner(self, v: str):
        k = v.strip().lower()
        if k in self.by_email:
            return self.by_email[k]
        if k in self.by_name:
            return self.by_name[k]
        if k in self.ambiguous:
            raise ValueError(f"More than one team member is called “{v}”. Use their email")
        raise ValueError(f"“{v}” isn't on your team. Use a member's email or name, or leave it blank")

    @property
    def projects(self) -> dict[str, Any]:
        if self._projects is None:
            self._projects = {n.strip().lower(): i for i, n in db.session.query(Project.id, Project.name).filter(
                Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None))}
        return self._projects

    def project(self, v: str):
        pid = self.projects.get(v.strip().lower())
        if pid is None:
            raise ValueError(f"No project called “{v}” in your CRM. Import or add the project first")
        return pid


def custom_values(entity: str, d: dict[str, Any], errors: dict[str, str]) -> dict:
    """Pull the `custom.<key>` columns out of a row and check them like the record form does (only the columns in the file)."""
    cols = {k[7:]: d.pop(k) for k in [k for k in d if k.startswith("custom.")]}
    if not cols:
        return {}
    defs = {c.key: c for c in custom_fields.definitions(g.workspace.id, CUSTOM_ENTITY[entity])}
    vals: dict[str, Any] = {}
    for k, raw in cols.items():
        c = defs.get(k)
        if c is None:
            continue
        try:
            vals[k] = custom_fields.from_text(c, str(raw))
        except ValueError as e:
            errors[f"custom.{k}"] = f"{c.label}: {e}"
    ok = {k: v for k, v in vals.items() if f"custom.{k}" not in errors}
    try:
        return custom_fields.validate(g.workspace.id, CUSTOM_ENTITY[entity], ok, partial=True)
    except ApiError as e:
        for k, msg in (e.details or {}).items():
            errors.setdefault(k, msg)
        return {}


def custom_fields_list(entity: str) -> list[dict]:
    """The workspace's custom fields for this record type, as import columns."""
    out = []
    for c in custom_fields.definitions(g.workspace.id, CUSTOM_ENTITY[entity]):
        hint = ", ".join(c.options) if c.options else ("Yes or No" if c.field_type == "checkbox" else ("YYYY-MM-DD" if c.field_type == "date" else None))
        out.append({"key": f"custom.{c.key}", "label": c.label, "required": False, "hint": hint})
    return out


def custom_example(c) -> str:
    t = c.field_type
    if t == "dropdown":
        return c.options[0] if c.options else "Option"
    if t == "multi_select":
        return "; ".join(c.options[:2]) if c.options else "Option"
    return {"number": "12", "currency": "50000", "date": "2026-12-31", "checkbox": "Yes", "url": "https://example.com", "email": "name@example.com",
            "phone": "+91 98765 43210"}.get(t, "Example")
