"""Personal society pins: each person keeps up to MAX_PINS societies at the top of Projects for 7 days, 1 month or forever.

Stored on the person, per workspace, in User.preferences["pinned_projects"][<workspace id>] = [{id, until, pinned_at}]
(`until` is an ISO time, or None for Forever). A pin whose time has run out is dropped the next time the pins are read.
"""
from __future__ import annotations

import datetime as dt

from flask import g

from app.models.base import utcnow

MAX_PINS = 8
DURATIONS = {"7d": dt.timedelta(days=7), "1m": dt.timedelta(days=30), "forever": None}
KEY = "pinned_projects"


def _all() -> dict:
    return dict((g.user.preferences or {}).get(KEY) or {})


def _save(pins: list[dict]) -> None:
    prefs = dict(g.user.preferences or {})
    every = _all()
    every[str(g.workspace.id)] = pins
    prefs[KEY] = every
    g.user.preferences = prefs


def _live(p: dict, now: dt.datetime) -> bool:
    until = p.get("until")
    return not until or dt.datetime.fromisoformat(until) > now


def current(clean: bool = True) -> list[dict]:
    """This person's live pins in this workspace, newest first. Expired ones are dropped (and saved away when `clean`)."""
    stored = list(_all().get(str(g.workspace.id)) or [])
    now = utcnow()
    live = [p for p in stored if _live(p, now)]
    if clean and len(live) != len(stored):
        _save(live)
    return sorted(live, key=lambda p: p.get("pinned_at") or "", reverse=True)


def until_by_id() -> dict[str, str | None]:
    """{project id: until} for the live pins, without writing anything (for list payloads)."""
    return {p["id"]: p.get("until") for p in current(clean=False)}


def pin(project_id, duration: str) -> dict:
    """Pin (or change the duration of an existing pin). Raises ValueError("limit") when the person already has MAX_PINS."""
    pins = current()
    pid = str(project_id)
    delta = DURATIONS[duration]
    now = utcnow()
    entry = {"id": pid, "until": (now + delta).isoformat() if delta else None, "pinned_at": now.isoformat()}
    old = next((p for p in pins if p["id"] == pid), None)
    if old:
        entry["pinned_at"] = old.get("pinned_at") or entry["pinned_at"]
        pins = [entry if p["id"] == pid else p for p in pins]
    else:
        if len(pins) >= MAX_PINS:
            raise ValueError("limit")
        pins = [entry, *pins]
    _save(pins)
    return entry


def unpin(project_id) -> None:
    pid = str(project_id)
    _save([p for p in current() if p["id"] != pid])


def drop_missing(existing: set[str]) -> list[dict]:
    """Forget pins of societies that were deleted (or that this person can no longer see)."""
    pins = current()
    keep = [p for p in pins if p["id"] in existing]
    if len(keep) != len(pins):
        _save(keep)
    return keep
