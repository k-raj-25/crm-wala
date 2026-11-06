"""The project-level facts a buyer compares societies on (the sheet brokers fill in by hand today): specs, distances, lifestyle,
charges and investment outlook, plus a short pros and cons. Stored as plain text per field in projects.specs, so
a broker can write "₹12,000 / sq ft" or "Yes, 25 m heated" just as they would say it. The same catalog drives the project form,
the comparison and its PDF, so a new field is added in one place."""
from __future__ import annotations

from typing import Any

MAX_VALUE = 200  # one line of a table cell
MAX_LONG = 1000  # pros and cons

# Each section: id, number shown in the PDF, title, one-line description, and its fields (key, label, optional hint/example).
SECTIONS: list[dict[str, Any]] = [
    {"id": "overview", "num": "01", "title": "Project Overview", "desc": "The vitals of each project: specs, RERA status, build quality.", "fields": [
        {"key": "launch", "label": "Age / New launch", "hint": "e.g. New launch, or 4 years old"},
        {"key": "floors_offered", "label": "Floors offered", "hint": "e.g. 8th to 24th"},
        {"key": "land_area", "label": "Land area", "hint": "e.g. 12 acres"},
        {"key": "density", "label": "Density (units / acre)", "hint": "e.g. 38"},
        {"key": "open_area", "label": "Open area %", "hint": "e.g. 75%"},
        {"key": "club_size", "label": "Club size", "hint": "e.g. 40,000 sq ft"},
        {"key": "maintenance", "label": "Maintenance charges", "hint": "e.g. ₹4.5 / sq ft / month"},
        {"key": "parking", "label": "Parking", "hint": "e.g. 2 covered per flat"},
        {"key": "power_backup", "label": "Power backup", "hint": "e.g. 100% DG"},
        {"key": "lift_ratio", "label": "Lift ratio", "hint": "e.g. 1 lift per 2 flats"},
        {"key": "construction_quality", "label": "Construction quality", "hint": "e.g. RCC frame, branded fittings"},
        {"key": "view", "label": "View from apartment", "hint": "e.g. Park and golf course"},
        {"key": "ventilation", "label": "Ventilation", "hint": "e.g. Cross ventilated"},
        {"key": "sunlight", "label": "Sunlight", "hint": "e.g. East and south light"},
        {"key": "vastu", "label": "Vastu compliance", "hint": "e.g. Yes"},
        {"key": "green_rating", "label": "Green rating", "hint": "e.g. IGBC Gold"},
        {"key": "builder_reputation", "label": "Builder reputation", "hint": "e.g. 25 years, delivers on time"},
    ]},
    {"id": "location", "num": "02", "title": "Location & Connectivity", "desc": "Distances and access. The things that decide your daily commute.", "fields": [
        {"key": "main_road", "label": "Main road", "hint": "e.g. Golf Course Road, 2 km"},
        {"key": "metro", "label": "Metro distance", "hint": "e.g. 1.5 km"},
        {"key": "hospital", "label": "Nearest hospital", "hint": "e.g. Medanta, 6 km"},
        {"key": "school", "label": "Nearest school", "hint": "e.g. DPS, 2 km"},
        {"key": "mall", "label": "Nearest mall", "hint": "e.g. Ambience Mall, 4 km"},
        {"key": "office_hub", "label": "Office hub distance", "hint": "e.g. Cyber City, 8 km"},
        {"key": "airport", "label": "Airport distance", "hint": "e.g. 18 km"},
        {"key": "highway", "label": "Highway connectivity", "hint": "e.g. 5 min to NH48"},
        {"key": "future_infra", "label": "Future infrastructure", "hint": "e.g. Metro extension by 2028"},
    ]},
    {"id": "lifestyle", "num": "03", "title": "Lifestyle & Amenities", "desc": "What is actually on offer inside the gate.", "fields": [
        {"key": "pool", "label": "Swimming pool", "hint": "e.g. Yes, 25 m"},
        {"key": "gym", "label": "Gym", "hint": "e.g. Yes, air-conditioned"},
        {"key": "sports", "label": "Sports facilities", "hint": "e.g. Tennis, squash, basketball"},
        {"key": "kids_play", "label": "Kids play area", "hint": "e.g. Yes"},
        {"key": "walking_track", "label": "Walking track", "hint": "e.g. 1 km jogging track"},
        {"key": "clubhouse", "label": "Clubhouse", "hint": "e.g. 40,000 sq ft"},
        {"key": "restaurant", "label": "Restaurant / Cafe", "hint": "e.g. In the club"},
        {"key": "coworking", "label": "Co-working space", "hint": "e.g. Yes"},
        {"key": "pet_park", "label": "Pet park", "hint": "e.g. Yes"},
        {"key": "security", "label": "Security", "hint": "e.g. 3-tier, CCTV"},
    ]},
    {"id": "financial", "num": "04", "title": "Financial Breakdown", "desc": "Every line item that adds up to the real, all-in cost.", "fields": [
        {"key": "plc", "label": "PLC (location charge)", "hint": "e.g. ₹250 / sq ft"},
        {"key": "car_parking", "label": "Car parking", "hint": "e.g. ₹5 lakh per slot"},
        {"key": "club_charges", "label": "Club charges", "hint": "e.g. ₹3 lakh"},
        {"key": "ifms", "label": "IFMS", "hint": "e.g. ₹100 / sq ft"},
        {"key": "gst", "label": "GST", "hint": "e.g. 5%"},
        {"key": "stamp_duty", "label": "Stamp duty", "hint": "e.g. 7%"},
        {"key": "registration", "label": "Registration", "hint": "e.g. 1%"},
        {"key": "total_cost", "label": "Total cost", "hint": "e.g. ₹3.4 Cr all-in"},
        {"key": "loan_eligibility", "label": "Home loan eligibility", "hint": "e.g. Approved by SBI, HDFC"},
        {"key": "emi", "label": "EMI (approx.)", "hint": "e.g. ₹1.9 lakh / month"},
    ]},
    {"id": "investment", "num": "05", "title": "Investment Outlook", "desc": "How each project is likely to perform after you own it.", "fields": [
        {"key": "rental_yield", "label": "Rental yield", "hint": "e.g. 3%"},
        {"key": "appreciation", "label": "Expected appreciation", "hint": "e.g. 8% a year"},
        {"key": "resale_demand", "label": "Resale demand", "hint": "e.g. High"},
        {"key": "rental_demand", "label": "Rental demand", "hint": "e.g. Strong, expat tenants"},
        {"key": "future_growth", "label": "Future growth", "hint": "e.g. New office hub coming"},
        {"key": "liquidity", "label": "Liquidity", "hint": "e.g. Sells within 3 months"},
        {"key": "exit", "label": "Exit opportunity", "hint": "e.g. Hold 5 years"},
    ]},
]
PROS_CONS = [{"key": "pros", "label": "Pros", "hint": "e.g. Strong resale demand, park-facing units"},
             {"key": "cons", "label": "Cons", "hint": "e.g. High maintenance, tight parking"}]

SHORT_KEYS = {f["key"] for s in SECTIONS for f in s["fields"]}
LONG_KEYS = {f["key"] for f in PROS_CONS}
ALL_KEYS = SHORT_KEYS | LONG_KEYS


def catalog() -> dict:
    return {"sections": SECTIONS, "notes": PROS_CONS}


def clean(raw: Any) -> dict[str, str]:
    """Keeps only known fields with some text in them, trimmed to a sensible length. Anything else a client sends is dropped
    (so a typo can't store junk, and removing a field from the catalog never breaks a save)."""
    out: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k not in ALL_KEYS or v is None:
            continue
        text = " ".join(str(v).split()) if k in SHORT_KEYS else "\n".join(line.strip() for line in str(v).strip().splitlines() if line.strip())
        if text:
            out[k] = text[: MAX_VALUE if k in SHORT_KEYS else MAX_LONG]
    return out
