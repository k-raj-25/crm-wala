from __future__ import annotations

import datetime as dt
import decimal
import uuid
from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.common import Schema, patchify

ProjectKind = Literal["residential", "commercial", "villa", "plotted", "mixed"]
ProjectStage = Literal["upcoming", "under_construction", "ready"]
UnitKind = Literal["apartment", "villa", "shop", "office", "plot"]
UnitStatus = Literal["vacant", "for_sale", "for_rent", "on_hold", "booked", "sold", "rented", "self_occupied"]
Money = decimal.Decimal | None


class ProjectSize(Schema):
    """One flat size on offer, e.g. 3 BHK of 1,800 sq ft, with its floor plan (an uploaded file)."""

    label: str = Field(min_length=1, max_length=40)
    area_sqft: float | None = Field(default=None, ge=0, le=9999999)  # super area
    carpet_sqft: float | None = Field(default=None, ge=0, le=9999999)
    builtup_sqft: float | None = Field(default=None, ge=0, le=9999999)
    floor_plan_file_id: uuid.UUID | None = None
    defaults: dict[str, Any] = Field(default_factory=dict)  # default answers of the owner's flat fields for flats of this size


TargetMarket = Literal["affordable", "mid", "premium", "luxury", "ultra_luxury"]
PlaceKind = Literal["landmark", "healthcare", "business", "education", "lifestyle", "connectivity"]


class NearbyPlace(Schema):
    """A place near the society and how far it is. `landmark` places (airport, big hospital, metro) are lined up by name across
    societies on the comparison; the others show the nearest one of their kind."""

    kind: PlaceKind = "landmark"
    name: str = Field(min_length=1, max_length=80)
    km: float = Field(ge=0, le=500)


class ProjectFacts(Schema):
    target_market: TargetMarket | None = None
    land_acres: float | None = Field(default=None, gt=0, le=100000)
    total_units: int | None = Field(default=None, ge=1, le=100000)  # when the CRM doesn't hold every flat of the society
    flats_per_floor: str | None = Field(default=None, max_length=40)  # "3" or "2–4"
    ceiling_ft: float | None = Field(default=None, gt=0, le=50)
    lifts: str | None = Field(default=None, max_length=60)  # "3 per tower + 1 service"
    club_sqft: int | None = Field(default=None, ge=0, le=10000000)
    nearby: list[NearbyPlace] = Field(default_factory=list, max_length=30)
    # The team's own scores, each out of 25 (100 in all)
    score_builder: int | None = Field(default=None, ge=0, le=25)
    score_investment: int | None = Field(default=None, ge=0, le=25)
    score_location: int | None = Field(default=None, ge=0, le=25)
    score_product: int | None = Field(default=None, ge=0, le=25)
    best_for: str | None = Field(default=None, max_length=200)
    strengths: str | None = Field(default=None, max_length=1000)  # one per line
    watch_outs: str | None = Field(default=None, max_length=1000)


class ProjectIn(Schema):
    name: str = Field(min_length=1, max_length=160)
    developer: str | None = Field(default=None, max_length=160)
    kind: ProjectKind = "residential"
    stage: ProjectStage = "ready"
    country: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=120)
    locality: str | None = Field(default=None, max_length=120)
    sector: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=300)
    rera_id: str | None = Field(default=None, max_length=80)
    possession_date: dt.date | None = None
    amenities: list[str] = Field(default_factory=list, max_length=40)
    description: str | None = Field(default=None, max_length=10000)
    cover_url: str | None = Field(default=None, max_length=500)
    owner_id: uuid.UUID | None = None
    tags: list[str] = Field(default_factory=list, max_length=25)
    sizes: list[ProjectSize] = Field(default_factory=list, max_length=20)
    video_url: str | None = Field(default=None, max_length=500)
    custom: dict[str, Any] = Field(default_factory=dict)
    facts: ProjectFacts = Field(default_factory=ProjectFacts)
    # The society's pin on Properties > Map
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("amenities", "tags")
    @classmethod
    def _clean(cls, v):
        return [t.strip()[:60] for t in v if t and t.strip()]


ProjectPatch = patchify(ProjectIn, "ProjectPatch")


class TowerIn(Schema):
    name: str = Field(min_length=1, max_length=80)
    floors: int = Field(default=10, ge=0, le=120, description="Floors above the ground floor")
    units_per_floor: int = Field(default=4, ge=1, le=24)
    # Floors that don't follow the usual count, e.g. {"3": 2, "9": 2} when floors 3 and 9 have only two flats (0 = no flats)
    floor_units: dict[int, int] = Field(default_factory=dict, max_length=121)
    has_ground: bool = True
    # Defaults stamped on every generated unit (edit individually afterwards)
    kind: UnitKind = "apartment"
    bhk: str | None = Field(default=None, max_length=20)
    area_sqft: decimal.Decimal | None = Field(default=None, ge=0, le=decimal.Decimal("9999999"))
    sale_price: decimal.Decimal | None = Field(default=None, ge=0)
    monthly_rent: decimal.Decimal | None = Field(default=None, ge=0)
    status: UnitStatus = "vacant"


    @field_validator("floor_units")
    @classmethod
    def _floor_units(cls, v: dict[int, int]) -> dict[int, int]:
        for f, n in v.items():
            if not 0 <= f <= 120 or not 0 <= n <= 24:
                raise ValueError("Each floor can have between 0 and 24 flats")
        return v


class TowerPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    status: Literal["active", "upcoming", "completed"] | None = None


class CoverIn(Schema):
    file_id: uuid.UUID


class AddFloorsIn(Schema):
    count: int = Field(default=1, ge=1, le=20)
    units_per_floor: int = Field(default=4, ge=1, le=24)


class UnitIn(Schema):
    tower_id: uuid.UUID
    floor: int = Field(default=1, ge=0, le=150)
    number: str = Field(min_length=1, max_length=20)
    kind: UnitKind = "apartment"
    bhk: str | None = Field(default=None, max_length=20)
    area_sqft: decimal.Decimal | None = Field(default=None, ge=0, le=decimal.Decimal("9999999"))
    facing: str | None = Field(default=None, max_length=20)
    status: UnitStatus = "vacant"
    sale_price: Money = Field(default=None, ge=0)
    monthly_rent: Money = Field(default=None, ge=0)
    owner_contact_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=25)
    assigned_to_id: uuid.UUID | None = None
    follow_up_at: dt.datetime | None = None
    custom: dict[str, Any] = Field(default_factory=dict)


class UnitPatchIn(Schema):
    number: str | None = Field(default=None, min_length=1, max_length=20)
    kind: UnitKind | None = None
    bhk: str | None = Field(default=None, max_length=20)
    area_sqft: Money = Field(default=None, ge=0, le=decimal.Decimal("9999999"))
    facing: str | None = Field(default=None, max_length=20)
    status: UnitStatus | None = None
    sale_price: Money = Field(default=None, ge=0)
    monthly_rent: Money = Field(default=None, ge=0)
    owner_contact_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=25)
    assigned_to_id: uuid.UUID | None = None
    follow_up_at: dt.date | dt.datetime | None = None  # the app sends a date; the server turns it into 9 AM in the workspace time zone
    custom: dict[str, Any] | None = None


class UnitRemarkIn(Schema):
    body: str = Field(min_length=1, max_length=2000)


class StatusIn(Schema):
    status: str = Field(min_length=2, max_length=40)  # a built-in status, or the key of one the owner made
    note: str | None = Field(default=None, max_length=500)
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    hold_hours: int | None = Field(default=None, ge=1, le=24 * 30)
