"""Placing projects on Properties › Map by themselves, from their name and address.

The map search is OpenStreetMap's free Nominatim service (no key; at most one lookup a second, so lookups are spaced out).
When GOOGLE_MAPS_API_KEY is set, Google's Geocoding API is used instead.

A lookup gives one of:
- auto: the society was found by its name, in the project's city or sector;
- approx: only the area (address, sector or locality) was found, so the pin sits near it and should be checked;
- not_found: nothing matched the project's address, and someone pins it by hand.
A pin a person placed or dragged (manual) is never moved by a lookup.
"""
from __future__ import annotations

import os
import re
import threading
import time

import httpx
from flask import current_app, has_app_context

from app.models import Project

NOMINATIM = os.environ.get("GEOCODER_URL", "https://nominatim.openstreetmap.org/search")
_lock = threading.Lock()
_last = [0.0]
# words that don't tell one society from another, so they can't make a name match on their own
_GENERIC = {"the", "and", "of", "at", "by", "in", "on", "new", "phase", "tower", "towers", "residency", "residences", "residence", "apartments",
            "apartment", "homes", "home", "society", "city", "estate", "estates", "park", "heights", "greens", "valley", "garden", "gardens",
            "project", "floors", "villas", "villa", "plots", "sector", "block", "enclave", "complex", "group", "housing", "ltd", "limited"}
# cities that go by two names
_SAME_PLACE = [{"gurgaon", "gurugram"}, {"bombay", "mumbai"}, {"bangalore", "bengaluru"}, {"calcutta", "kolkata"}, {"madras", "chennai"},
               {"new delhi", "delhi"}, {"poona", "pune"}, {"noida", "gautam buddha nagar"}]


def _words(s: str | None) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w]


def _key_words(name: str) -> set[str]:
    """The words of a society's name that identify it: "Ireo Victory Valley" -> {ireo, victory}."""
    return {w for w in _words(name) if len(w) >= 3 and w not in _GENERIC and not w.isdigit()}


def _names_of(place: str | None) -> set[str]:
    p = " ".join(_words(place))
    for group in _SAME_PLACE:
        if p in group:
            return group
    return {p} if p else set()


def _in_place(found: str, p: Project) -> bool:
    """The search result is in the project's city (or sector/locality when no city is set)."""
    text = " ".join(_words(found))
    wanted = _names_of(p.city) or _names_of(p.locality) or _names_of(p.region) or _names_of(p.state)
    if not wanted:
        return True
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in wanted)


def _sector_ok(found: str, p: Project) -> bool:
    """When the project names a sector ("Sector 67"), a result naming a different sector number is the wrong place."""
    m = re.search(r"sector\s*-?\s*(\d+[a-z]?)", (p.sector or "").lower())
    if not m:
        return True
    others = re.findall(r"sector\s*-?\s*(\d+[a-z]?)", found.lower())
    return not others or m.group(1) in others


def _search(q: str) -> list[dict]:
    """Up to 5 places for a text, as [{"lat", "lng", "label"}]. Empty on any failure."""
    key = os.environ.get("GOOGLE_MAPS_API_KEY")
    try:
        if key:
            r = httpx.get("https://maps.googleapis.com/maps/api/geocode/json", params={"address": q, "key": key, "region": "in"}, timeout=8)
            return [{"lat": x["geometry"]["location"]["lat"], "lng": x["geometry"]["location"]["lng"], "label": x.get("formatted_address", "")}
                    for x in (r.json().get("results") or [])[:5]]
        with _lock:  # Nominatim allows one lookup a second
            wait = 1.1 - (time.monotonic() - _last[0])
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.monotonic()
        origin = current_app.config.get("WEB_ORIGIN", "") if has_app_context() else ""
        r = httpx.get(NOMINATIM, params={"q": q, "format": "jsonv2", "limit": 5, "addressdetails": 0},
                      headers={"User-Agent": f"CRM-Wala/1.0 (+{origin or 'https://crmwala.com'})", "Accept-Language": "en"}, timeout=8)
        if r.status_code != 200:
            return []
        return [{"lat": float(x["lat"]), "lng": float(x["lon"]), "label": x.get("display_name", "")} for x in r.json()[:5]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []


def locate(p: Project) -> tuple[str, float | None, float | None, str | None]:
    """(status, lat, lng, what was found) for a project, from its name and address."""
    place = ", ".join(x for x in (p.sector, p.locality, p.region, p.city, p.state, p.country) if x)
    keys = _key_words(p.name)
    # 1) the society by name in its area (then with just the city, in case the sector is written differently on the map)
    if keys:
        for q in dict.fromkeys(x for x in (", ".join(y for y in (p.name, place) if y), place and f"{p.name}, {p.city or p.state or ''}") if x):
            for hit in _search(q):
                label_words = set(_words(hit["label"]))
                if len(keys & label_words) >= min(2, len(keys)) and _in_place(hit["label"], p) and _sector_ok(hit["label"], p):
                    return "auto", round(hit["lat"], 6), round(hit["lng"], 6), hit["label"][:300]
    # 2) only the area: the written address, else sector/locality in the city
    for q in (p.address and ", ".join(x for x in (p.address, p.city) if x), place if (p.sector or p.locality) else None):
        if not q:
            continue
        for hit in _search(q):
            if _in_place(hit["label"], p) and _sector_ok(hit["label"], p):
                return "approx", round(hit["lat"], 6), round(hit["lng"], 6), hit["label"][:300]
    return "not_found", None, None, None


def apply(p: Project) -> str:
    """Look the project up and set its pin, unless a person placed it. Returns the new status."""
    if p.pin_status == "manual":
        return "manual"
    status, lat, lng, label = locate(p)
    p.pin_status, p.latitude, p.longitude, p.pin_label = status, lat, lng, label
    return status
