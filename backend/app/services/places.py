"""Places: where a project is, biggest to smallest: country > state > city > region > locality > sector.

Projects, leads and flats (the Inventory page) are all filtered with the same query params, `?country=India&state=Haryana&city=Gurgaon,Noida…`
(each one a comma-separated list), plus `project_id`. Names are compared without case or extra spaces, so "noida " finds "Noida".

- A project matches when its own fields match.
- A flat matches when its project does.
- A lead matches when the project it is interested in matches, or when one of the areas it asked for names the place (or a
  sector, locality or region of a project in that place) as whole words: "Sector 67, Gurgaon" is found by city Gurgaon and by
  sector "Sector 67", never by "Sector 6".

`facets()` gives the choices for the filter boxes. Each level only lists what's left once the levels above it are picked, so after
picking Haryana the city box shows Haryana's cities.
"""
from __future__ import annotations

import re
from collections import Counter

from flask import g, request
from sqlalchemy import func, or_, select

from app.extensions import db
from app.models import Project
from app.models.crm import MAX_KEY_WORDS, place_words

LEVELS = ("country", "state", "city", "region", "locality", "sector")
MAX_VALUES = 25  # per level, in one filter
MAX_AREA_NAMES = 200  # names a lead's areas are checked against
MAX_PROJECTS = 500  # projects offered in the project picker


def tidy(v: str | None) -> str | None:
    """'  sector   67 ' -> 'sector 67'; blank -> None."""
    v = re.sub(r"\s+", " ", v or "").strip()
    return v or None


def _key(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip().lower()


def chosen(args=None) -> dict[str, list[str]]:
    """The place filters on this request, lower-cased: {"state": ["haryana"], "city": ["gurgaon", "noida"]}."""
    args = request.args if args is None else args
    out: dict[str, list[str]] = {}
    for lvl in LEVELS:
        vals = [_key(v)[:120] for v in (args.get(lvl) or "").split(",") if v.strip()]
        if vals:
            out[lvl] = list(dict.fromkeys(vals))[:MAX_VALUES]
    return out


def project_conditions(sel: dict[str, list[str]]) -> list:
    return [func.lower(func.btrim(getattr(Project, lvl))).in_(vals) for lvl, vals in sel.items()]


def matching_projects(sel: dict[str, list[str]]):
    """A subquery of the ids of this workspace's projects in the chosen place."""
    return select(Project.id).where(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None), *project_conditions(sel))


def area_names(sel: dict[str, list[str]]) -> list[str]:
    """The names a lead's areas may mention to be in the chosen place: what was picked at the most detailed level, plus every
    smaller place (city, region, locality, sector) of the projects there."""
    if not sel:
        return []
    deepest = max(sel, key=LEVELS.index)
    below = [lvl for lvl in LEVELS[LEVELS.index(deepest) + 1:] if lvl not in ("country", "state")]
    names = list(sel[deepest])
    if below:
        cols = [getattr(Project, lvl) for lvl in below]
        for row in db.session.execute(select(*cols).where(Project.id.in_(matching_projects(sel))).distinct().limit(MAX_AREA_NAMES)):
            names.extend(v for v in row if v and v.strip())
    words = (place_words(n) for n in names)
    return list(dict.fromkeys(w for w in words if len(w) >= 2 and len(w.split()) <= MAX_KEY_WORDS))[:MAX_AREA_NAMES]


def lead_condition(sel: dict[str, list[str]]):
    """Leads in the chosen place: by their project, or by the areas they asked for (`leads.area_keys`, GIN-indexed)."""
    from sqlalchemy import String, cast
    from sqlalchemy.dialects.postgresql import ARRAY

    from app.models import Lead

    if not sel:
        return None
    by_project = Lead.project_id.in_(matching_projects(sel))
    names = area_names(sel)
    return or_(by_project, Lead.area_keys.op("&&")(cast(names, ARRAY(String)))) if names else by_project


def facets(sel: dict[str, list[str]]) -> dict:
    """Choices for each place box, narrowed by the boxes above it, and the projects in the whole selection.

    Spellings that differ only in case are one choice, shown the way most projects spell it."""
    rows = db.session.execute(select(Project.id, Project.name, *[getattr(Project, lvl) for lvl in LEVELS]).where(
        Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None))).all()
    places = [{"id": r[0], "name": r[1], **{lvl: (r[2 + i] or "").strip() for i, lvl in enumerate(LEVELS)}} for r in rows]

    def fits(p: dict, levels) -> bool:
        return all(_key(p[lvl]) in sel[lvl] for lvl in levels if lvl in sel)

    out: dict = {}
    for i, lvl in enumerate(LEVELS):
        above = LEVELS[:i]
        spelt: dict[str, Counter] = {}
        for p in places:
            if p[lvl] and fits(p, above):
                spelt.setdefault(_key(p[lvl]), Counter())[re.sub(r"\s+", " ", p[lvl])] += 1
        opts = [{"value": c.most_common(1)[0][0], "count": sum(c.values())} for c in spelt.values()]
        # Keep a picked value on the list even if nothing above leaves it, so it can be seen and taken off.
        for v in sel.get(lvl, []):
            if v not in spelt:
                opts.append({"value": v, "count": 0})
        out[lvl] = sorted(opts, key=lambda o: (_natural(o["value"])))
    inside = sorted((p for p in places if fits(p, LEVELS)), key=lambda p: p["name"].lower())
    out["projects"] = [{"id": str(p["id"]), "name": p["name"]} for p in inside[:MAX_PROJECTS]]
    out["projects_total"] = len(inside)
    return out


def _natural(v: str):
    """'Sector 9' before 'Sector 10'."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", v.lower())]
