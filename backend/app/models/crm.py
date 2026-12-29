from __future__ import annotations

import datetime as dt
import decimal
import uuid

from sqlalchemy import (
    ARRAY, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text, Time, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship, validates

from app.extensions import Base
from app.models.base import Serializable, SoftDelete, Tenant, Timestamps, UUIDPk, utcnow


class Related:
    """Optional links to the primary CRM entities (used by tasks, notes, calls, meetings, emails, files, activities)."""

    @declared_attr
    def lead_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), index=True)

    @declared_attr
    def contact_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), index=True)

    @declared_attr
    def company_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), index=True)

    @declared_attr
    def deal_id(cls) -> Mapped[uuid.UUID | None]:
        return mapped_column(UUID(as_uuid=True), ForeignKey("deals.id", ondelete="CASCADE"), index=True)


class Pipeline(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "pipelines"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")

    stages: Mapped[list["PipelineStage"]] = relationship(
        back_populates="pipeline", order_by="PipelineStage.position", cascade="all, delete-orphan"
    )


class PipelineStage(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "pipeline_stages"

    pipeline_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipelines.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    probability: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(10), default="open", server_default="open")  # open|won|lost
    color: Mapped[str | None] = mapped_column(String(9))

    pipeline: Mapped[Pipeline] = relationship(back_populates="stages")


class Company(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    website: Mapped[str | None] = mapped_column(String(300))
    domain: Mapped[str | None] = mapped_column(String(200), index=True)
    industry: Mapped[str | None] = mapped_column(String(80))
    size: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str | None] = mapped_column(String(160))
    annual_revenue: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    phone: Mapped[str | None] = mapped_column(String(40))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    description: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    last_activity_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Contact(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "contacts"

    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    # More numbers / emails for the same person (a flat owner's second mobile). Reference only: calls and WhatsApp use `phone`. Masked like `phone`.
    other_phones: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    other_emails: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    job_title: Mapped[str | None] = mapped_column(String(120))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    location: Mapped[str | None] = mapped_column(String(160))
    socials: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    description: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    source_lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_contacted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    unsubscribed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # WhatsApp marketing consent (campaigns): None = not asked, "allowed" or "stopped"; when and how it was recorded.
    wa_marketing: Mapped[str | None] = mapped_column(String(10))
    wa_marketing_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    wa_marketing_source: Mapped[str | None] = mapped_column(String(80))

    company: Mapped[Company | None] = relationship(lazy="joined")

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name or ''}".strip()


AREA_SEP = "; "
MAX_AREAS = 10


def split_areas(value) -> list[str]:
    """Preferred areas from a list or from text like "Sector 67, Gurgaon; Golf Course Road" (commas stay inside one area)."""
    import re

    raw = value if isinstance(value, (list, tuple)) else re.split(r"[;|\n]+", value or "")
    out: list[str] = []
    for a in raw:
        a = " ".join(str(a or "").split())[:120]
        if a and a.lower() not in (x.lower() for x in out):
            out.append(a)
    return out[:MAX_AREAS]


def place_words(text: str | None) -> str:
    """'Golf Course Ext. Road' -> 'golf course ext road', 'Sector67' -> 'sector 67': how place names and a lead's areas are compared."""
    import re

    t = re.sub(r"(?<=[a-z])(?=\d)", " ", (text or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", t))


MAX_KEY_WORDS = 5


def area_keys(areas: list[str]) -> list[str]:
    """Every run of 1 to 5 words in each area. A place name is in a lead's areas, as whole words, when it is one of these keys,
    so the place filters can use a GIN index instead of reading every lead ("Sector 7" is not in "Sector 79, Gurgaon")."""
    keys: list[str] = []
    for a in areas:
        words = place_words(a).split()
        for n in range(1, MAX_KEY_WORDS + 1):
            keys.extend(" ".join(words[i:i + n]) for i in range(len(words) - n + 1))
    return list(dict.fromkeys(keys))[:300]


class Lead(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "leads"
    __hidden__ = ("area_keys", "phone_key")

    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(40))
    alternate_phone: Mapped[str | None] = mapped_column(String(40))
    phone_key: Mapped[str | None] = mapped_column(String(10))  # last 10 digits of `phone`; one live lead per number (services/lead_dedupe.py)
    company_name: Mapped[str | None] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(120))
    source: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(30), default="new", server_default="new", index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    score_reasons: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    # Preferred areas: `locations` is the list, `location` the same areas joined with "; " so search, filters, exports and
    # older callers that read or write one string keep working. Setting either one updates the other.
    locations: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    location: Mapped[str | None] = mapped_column(String(1300))
    area_keys: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))  # see area_keys()
    description: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    last_contacted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    next_follow_up_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_activity_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    converted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    converted_contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    converted_deal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    # What the client is looking for (realtor-first): buy | rent | invest | sell | lease
    intent: Mapped[str | None] = mapped_column(String(10))
    property_type: Mapped[str | None] = mapped_column(String(20))  # apartment|villa|plot|office|shop|other
    bhk: Mapped[str | None] = mapped_column(String(20))  # "2 BHK" ...
    budget_min: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    budget_max: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), index=True)
    # WhatsApp marketing consent (campaigns): None = not asked, "allowed" or "stopped"; when and how it was recorded.
    wa_marketing: Mapped[str | None] = mapped_column(String(10))
    wa_marketing_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    wa_marketing_source: Mapped[str | None] = mapped_column(String(80))

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name or ''}".strip()

    @validates("phone")
    def _sync_phone_key(self, key, value):
        digits = "".join(ch for ch in (value or "") if ch.isdigit())
        self.phone_key = digits[-10:] if len(digits) >= 6 else None
        return value

    @validates("locations", "location")
    def _sync_areas(self, key, value):
        if self.__dict__.get("_syncing_areas"):
            return value
        areas = split_areas(value)
        self.area_keys = area_keys(areas)
        self.__dict__["_syncing_areas"] = True
        try:
            if key == "locations":
                self.location = AREA_SEP.join(areas) or None
            else:
                self.locations = areas
        finally:
            self.__dict__.pop("_syncing_areas", None)
        return areas if key == "locations" else (AREA_SEP.join(areas) or None)


class Deal(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "deals"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    pipeline_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipelines.id"), index=True)
    stage_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipeline_stages.id"), index=True)
    value: Mapped[decimal.Decimal] = mapped_column(Numeric(16, 2), default=0, server_default="0")
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")
    probability: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    priority: Mapped[str] = mapped_column(String(10), default="medium", server_default="medium")
    expected_close_date: Mapped[dt.date | None] = mapped_column(Date, index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    source: Mapped[str | None] = mapped_column(String(60))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    description: Mapped[str | None] = mapped_column(Text)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open", index=True)  # open|won|lost
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    stage_entered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[float] = mapped_column(Numeric(20, 6), default=0, server_default="0")  # order within stage
    lead_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_activity_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)

    company: Mapped[Company | None] = relationship(lazy="joined")
    contact: Mapped[Contact | None] = relationship(lazy="joined")
    stage: Mapped[PipelineStage] = relationship(lazy="joined")


Index("ix_deals_ws_stage_pos", Deal.workspace_id, Deal.stage_id, Deal.position)


# A task still to do. `missed` is a mandatory daily task from the owner that wasn't done on its day (see services/daily_plan.py).
TASK_OPEN = ("todo", "in_progress")


class Task(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("routine_id", "assignee_id", "routine_day", name="uq_tasks_routine_person_day"),
                      Index("ix_tasks_ws_assignee_due", "workspace_id", "assignee_id", "due_at"))

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    due_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    priority: Mapped[str] = mapped_column(String(10), default="medium", server_default="medium")
    status: Mapped[str] = mapped_column(String(15), default="todo", server_default="todo", index=True)  # todo|in_progress|completed|missed
    kind: Mapped[str] = mapped_column(String(20), default="task", server_default="task")  # task|follow_up|deadline
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[float] = mapped_column(Numeric(20, 6), default=0, server_default="0")
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), index=True)  # the flat a follow-up reminder is about
    # A mandatory daily task: made from the owner's routine for one person and one day. They can't delete or change it.
    routine_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("task_routines.id", ondelete="SET NULL"), index=True)
    routine_day: Mapped[dt.date | None] = mapped_column(Date)  # the day it is for, in the workspace's time zone
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Its clock: runs while it is In progress, stops on pause or done. Time spent = time_spent_seconds + (now - timer_started_at).
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # the first time it was started
    timer_started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # set while the clock is running
    time_spent_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    target_minutes: Mapped[int | None] = mapped_column(Integer)  # time to spend on it, e.g. 30 minutes on 99acres
    link: Mapped[str | None] = mapped_column(String(500))  # a page or site to open for it


class TaskRoutine(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    """A mandatory task the owner (or an admin) sets once, which lands in people's Today's Plan on its days.

    Every day services/daily_plan.py makes one Task from it for each person it is for (`Task.routine_id` + `routine_day`),
    labelled Mandatory. They start it, pause it and mark it done, but can't delete or change it; one still open when its day
    ends becomes `missed`. `assign_mode`: everyone (all but the owner) | roles (`role_keys`) | people (`user_ids`)."""

    __tablename__ = "task_routines"

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    assign_mode: Mapped[str] = mapped_column(String(10), default="everyone", server_default="everyone")
    role_keys: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    user_ids: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    days: Mapped[list[str]] = mapped_column(ARRAY(String), default=lambda: ["mon", "tue", "wed", "thu", "fri", "sat"],
                                            server_default=text("'{mon,tue,wed,thu,fri,sat}'"))
    due_time: Mapped[str] = mapped_column(String(5), default="11:00", server_default="11:00")  # the deadline, local time HH:MM
    target_minutes: Mapped[int | None] = mapped_column(Integer)
    priority: Mapped[str] = mapped_column(String(10), default="high", server_default="high")
    link: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Note(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "notes"

    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    mentions: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))


class Call(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "calls"

    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    # scheduled|completed|canceled; dialled = Call was pressed on the rep's own phone and nobody has said yet how it went; calls through the company number also go ringing|in_progress -> completed|missed|failed
    status: Mapped[str] = mapped_column(String(15), default="completed")
    outcome: Mapped[str | None] = mapped_column(String(30))
    # connected|no_answer|follow_up_required|interested|not_interested
    phone: Mapped[str | None] = mapped_column(String(40))
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    occurred_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    provider: Mapped[str | None] = mapped_column(String(30))  # telephony integration hook
    provider_call_id: Mapped[str | None] = mapped_column(String(120))
    recording_url: Mapped[str | None] = mapped_column(String(500))
    # Company-number calls: who rang, who answered, hand-overs between colleagues, a pending transfer
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))


class Meeting(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "meetings"

    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(300))
    meeting_url: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(15), default="scheduled", server_default="scheduled")
    attendees: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    organizer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    summary: Mapped[str | None] = mapped_column(Text)
    external_event_id: Mapped[str | None] = mapped_column(String(200))
    reminder_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(15), default="meeting", server_default="meeting")  # meeting|site_visit
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), index=True)
    # A recording of the meeting made in the CRM (a file on the lead), and what AI heard in it
    recording_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    transcript: Mapped[str | None] = mapped_column(Text)
    ai: Mapped[dict | None] = mapped_column(JSONB)  # AI notes from the recording: {"status", "summary", "action_items", ...}


class VisitSignoff(Base, UUIDPk, Timestamps, Tenant, Related, Serializable):
    """A client's signed site-visit sheet from Client mode: how they rated each society they saw, the one they liked most, and their signature."""

    __tablename__ = "visit_signoffs"

    meeting_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # the advisor who showed the sites
    client_name: Mapped[str] = mapped_column(String(120), nullable=False)
    client_phone: Mapped[str | None] = mapped_column(String(40))
    # [{"project_id", "name", "ratings": {"location": 1-5, "space": .., "lifestyle": .., "value": ..}, "score": 4.25}]
    societies: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    preferred_project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    satisfaction: Mapped[int | None] = mapped_column(Integer)  # 1-5, how the visit went
    requests: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))  # "Floor plans", "Price and loan" ...
    notes: Mapped[str | None] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text, nullable=False)  # a PNG data URL drawn by the client's finger
    signed_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=text("now()"))


class Email(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "emails"

    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    status: Mapped[str] = mapped_column(String(15), default="sent", index=True)  # draft|scheduled|sent|failed|received
    subject: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    from_address: Mapped[str | None] = mapped_column(String(254))
    to_addresses: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    cc_addresses: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    tracking_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    opens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    clicks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    first_opened_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    thread_id: Mapped[str | None] = mapped_column(String(120), index=True)
    provider: Mapped[str | None] = mapped_column(String(30))
    provider_message_id: Mapped[str | None] = mapped_column(String(300))
    attachment_file_ids: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    error: Mapped[str | None] = mapped_column(String(300))


class EmailTemplate(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "crm_email_templates"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class FileAsset(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Related, Serializable):
    __tablename__ = "files"
    __hidden__ = ("storage_key",)

    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(15), default="ready", server_default="ready")  # pending|ready
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), index=True)
    doc_kind: Mapped[str | None] = mapped_column(String(20))  # brochure|floor_plan|price_list|photo|other (project / unit documents)


class Activity(Base, UUIDPk, Tenant, Related, Serializable):
    """Immutable timeline events shown on every entity."""

    __tablename__ = "activities"

    type: Mapped[str] = mapped_column(String(30), index=True)
    # created|updated|stage_changed|status_changed|note|email|call|meeting|task|task_completed|converted|file|assigned|won|lost|system
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    occurred_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True, server_default=text("now()"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


Index("ix_activities_ws_occurred", Activity.workspace_id, Activity.occurred_at.desc())


class Tag(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_tag_ws_name"),)

    name: Mapped[str] = mapped_column(String(40), nullable=False)
    color: Mapped[str | None] = mapped_column(String(9))


class CustomFieldDef(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "custom_field_defs"
    __table_args__ = (UniqueConstraint("workspace_id", "entity_type", "key", name="uq_cf_ws_entity_key"),)

    entity_type: Mapped[str] = mapped_column(String(20))  # lead|contact|company|deal|project|unit
    key: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(100))
    field_type: Mapped[str] = mapped_column(String(20))
    # text|number|currency|date|dropdown|multi_select|checkbox|url|email|phone
    options: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Flat fields only: which sizes (1 BHK, Studio, ...) and types (apartment, shop, ...) show this field. Empty = every one.
    applies_sizes: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    applies_kinds: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))


class SavedView(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "saved_views"

    entity_type: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(80))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    filters: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    sort: Mapped[str | None] = mapped_column(String(60))
    columns: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))


class DuplicateDismissal(Base, UUIDPk, Timestamps, Tenant):
    __tablename__ = "duplicate_dismissals"
    __table_args__ = (UniqueConstraint("workspace_id", "entity_type", "a_id", "b_id", name="uq_dup_pair"),)

    entity_type: Mapped[str] = mapped_column(String(20))
    a_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    b_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


# ---- real estate inventory -------------------------------------------------------------------------------------------
# Status colours/labels live in app.services.inventory.STATUSES (single source of truth for API + UI).

class Project(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    developer: Mapped[str | None] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(15), default="residential", server_default="residential")  # residential|commercial|villa|plotted|mixed
    stage: Mapped[str] = mapped_column(String(20), default="ready", server_default="ready")  # upcoming|under_construction|ready
    # Where it is, biggest to smallest: country > state > city > region > locality > sector (see services/places.py)
    country: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80), index=True)
    region: Mapped[str | None] = mapped_column(String(120))
    locality: Mapped[str | None] = mapped_column(String(120))
    sector: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(300))
    rera_id: Mapped[str | None] = mapped_column(String(80))
    possession_date: Mapped[dt.date | None] = mapped_column(Date)
    amenities: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(String(500))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    # Flat sizes on offer: [{"label": "3 BHK", "area_sqft": 1800, "floor_plan_file_id": "<files.id>"}]
    sizes: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    video_url: Mapped[str | None] = mapped_column(String(500))  # walkthrough / drone video (YouTube, Drive, ...)
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # owner-defined fields (Settings > Custom fields > Projects)
    # What the society comparison lines up beyond the basics (schemas.realestate.ProjectFacts): target market, land, ceiling,
    # lifts, clubhouse, nearby places with km, the team's 4 scores out of 25 and its verdict. Blank keys are left out.
    facts: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    # Where the society's gate is, for the Map page (Properties > Map)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    # How the pin was set: auto (found by name), approx (only the area was found), manual (a person placed it),
    # not_found (the address didn't match anything), None (not looked up yet). See services/geocode.py.
    pin_status: Mapped[str | None] = mapped_column(String(12))
    pin_label: Mapped[str | None] = mapped_column(String(300))  # what the map search matched, shown under the pin

    towers: Mapped[list["Tower"]] = relationship(back_populates="project", order_by="Tower.position", cascade="all, delete-orphan")


class DatabaseProject(Base, UUIDPk, Timestamps, Serializable):
    """A real project on the Database page, shared by every workspace (so not tenant-owned). Loaded only by a Super Admin's Excel
    upload; read through services/project_database.py, which limits how many a person and a company can open."""

    __tablename__ = "database_projects"
    __table_args__ = (UniqueConstraint("city", "source_no", name="uq_database_project_source"),)
    __hidden__ = ("source_no", "created_at")

    city: Mapped[str] = mapped_column(String(80))
    source_no: Mapped[int] = mapped_column(Integer)  # the file's own ID: uploading a newer file updates the same row
    name: Mapped[str] = mapped_column(String(160))
    developer: Mapped[str | None] = mapped_column(String(160))
    sector: Mapped[str | None] = mapped_column(String(120))  # "Sector 65", or a colony like "DLF Phase 4"
    market: Mapped[str | None] = mapped_column(String(120))  # the wider area, e.g. Dwarka Expressway
    property_type: Mapped[str | None] = mapped_column(String(120))
    building_type: Mapped[str | None] = mapped_column(String(40))  # High Rise|Mid Rise|Low Rise
    status: Mapped[str | None] = mapped_column(String(40))  # as in the file: Ready to Move In|Under Construction|New Launch|Partially Delivered
    possession: Mapped[str | None] = mapped_column(String(20))  # "Dec 2030", sometimes only "2012"
    rera_possession: Mapped[str | None] = mapped_column(String(20))
    rera_approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    launch_year: Mapped[int | None] = mapped_column(Integer)
    price_min: Mapped[int | None] = mapped_column(BigInteger)  # rupees; the asking price the list shows, filters and sorts on
    price_max: Mapped[int | None] = mapped_column(BigInteger)
    # [from, to] in rupees: resale, builder, launch, rate and launch_rate (the rates are per sq ft). Blank ones are left out.
    prices: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    acres: Mapped[float | None] = mapped_column(Float)
    towers: Mapped[int | None] = mapped_column(Integer)
    units: Mapped[int | None] = mapped_column(Integer)
    plots: Mapped[int | None] = mapped_column(Integer)
    plot_size: Mapped[str | None] = mapped_column(String(60))
    ceiling_height: Mapped[str | None] = mapped_column(String(40))
    lift_ratio: Mapped[str | None] = mapped_column(String(20))  # lifts : homes
    open_area_pct: Mapped[int | None] = mapped_column(Integer)
    carpet_pct: Mapped[int | None] = mapped_column(Integer)
    builtup_pct: Mapped[int | None] = mapped_column(Integer)
    club_sqft: Mapped[int | None] = mapped_column(Integer)
    bhks: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))  # "3 BHK", "4 BHK": for the filter
    sizes: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{label, area_sqft, units}]
    amenities: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    nearby: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{kind, name, km}], as in Project.facts


class DatabaseOpen(Base, UUIDPk):
    """The last time a person opened a Database project: what the daily and monthly limits count."""

    __tablename__ = "database_opens"
    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", "project_id", name="uq_database_open"),
        Index("ix_database_opens_workspace_opened", "workspace_id", "opened_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("database_projects.id", ondelete="CASCADE"), index=True)
    opened_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=text("now()"))


class ProjectAssignment(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """A manager or sales rep the owner gave this project to (Settings > Project access). While that setting is on, managers and
    reps open only their assigned projects; the Inventory still lists every flat, and flats of other projects are read-only."""

    __tablename__ = "project_assignments"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_assignment"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class Tower(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "towers"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_tower_project_name"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    floors: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # floors above ground floor
    has_ground: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    status: Mapped[str] = mapped_column(String(15), default="active", server_default="active")  # active|upcoming|completed
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    project: Mapped[Project] = relationship(back_populates="towers")


class Unit(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    """A flat / shop / villa / plot. Floor 0 is the ground floor. `status` drives the colour in the building view."""

    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("tower_id", "number", name="uq_unit_tower_number"),
        Index("ix_units_project_status", "project_id", "status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    tower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("towers.id", ondelete="CASCADE"), index=True)
    floor: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # left→right on the floor
    number: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(15), default="apartment", server_default="apartment")  # apartment|villa|shop|office|plot
    bhk: Mapped[str | None] = mapped_column(String(20))
    area_sqft: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2))
    facing: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(15), default="vacant", server_default="vacant", index=True)
    # An owner-made status (Settings > Flat statuses). `status` then holds the built-in one it behaves like, so counts and matching stay right.
    custom_status: Mapped[str | None] = mapped_column(String(40))
    sale_price: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    monthly_rent: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    owner_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), index=True)  # who owns the flat
    occupant_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))  # buyer / tenant
    hold_lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    hold_until: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    held_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status_changed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    # No longer used: flats used to be hidden until the owner approved them (removed 2026-12-10). Kept so old data and migrations stay intact.
    is_approved: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # the team member looking after this flat / its owner
    follow_up_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    custom: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # owner-defined fields (Settings > Custom fields > Flats)
    # Flat-field keys answered by hand on this flat (not from its project size's defaults). A changed default can skip these.
    custom_manual: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))

    @property
    def name(self) -> str:
        return f"Unit {self.number}"


class UnitRemark(Base, UUIDPk, Tenant, Serializable):
    """What was said in a conversation about a flat (with the owner or tenant). Add-only: a remark is never edited or removed.
    `created_at` is stamped by the server; the app shows it as date, day and time in the workspace's time zone."""

    __tablename__ = "unit_remarks"
    __table_args__ = (Index("ix_unit_remarks_unit_created", "unit_id", "created_at"),)

    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class UnitEvent(Base, UUIDPk, Tenant, Serializable):
    """Immutable history of a unit: who changed its status, when, and why."""

    __tablename__ = "unit_events"

    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("units.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))  # created|status|edited|remark|note|visit|follow_up
    from_status: Mapped[str | None] = mapped_column(String(15))
    to_status: Mapped[str | None] = mapped_column(String(15))
    from_custom: Mapped[str | None] = mapped_column(String(40))  # the owner's own status key (Settings > Flat statuses), if any
    to_custom: Mapped[str | None] = mapped_column(String(40))
    # "edited" rows: every field one save of Edit details changed, [{field, label, kind, from, to}] (kind: text|money|area)
    changes: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    note: Mapped[str | None] = mapped_column(String(500))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), index=True)


class WhatsAppMessage(Base, UUIDPk, Timestamps, Tenant, Related, Serializable):
    """Every WhatsApp message sent from or received into the workspace (Meta Cloud API). Status follows Meta's delivery webhooks."""

    __tablename__ = "whatsapp_messages"

    direction: Mapped[str] = mapped_column(String(10))  # outbound|inbound
    status: Mapped[str] = mapped_column(String(15))  # sent|delivered|read|failed|received
    kind: Mapped[str] = mapped_column(String(15))  # text|template|document|image|other
    phone: Mapped[str] = mapped_column(String(20))  # E.164 digits without "+"
    body: Mapped[str | None] = mapped_column(Text)
    template_name: Mapped[str | None] = mapped_column(String(120))
    template_language: Mapped[str | None] = mapped_column(String(15))
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    wa_message_id: Mapped[str | None] = mapped_column(String(200))
    error: Mapped[str | None] = mapped_column(String(400))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("whatsapp_campaigns.id", ondelete="SET NULL"), index=True)


class ReminderLog(Base, UUIDPk, Tenant, Serializable):
    """Follow-up reminder pop-ups: a row each time one is shown to someone, and one for each button they press on it.
    Managers and the owner read these to see who dismissed what, and how long it was on screen."""

    __tablename__ = "reminder_logs"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    item_type: Mapped[str] = mapped_column(String(15))  # site_visit|meeting|follow_up|task|call
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    due_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(String(240))
    action: Mapped[str] = mapped_column(String(12))  # shown|dismissed|snoozed|opened|done
    seconds_open: Mapped[int | None] = mapped_column(Integer)  # how long the pop-up was up before the button was pressed
    snooze_until: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # the lead / client it was about
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), index=True)


Index("ix_reminder_logs_ws_user_item", ReminderLog.workspace_id, ReminderLog.user_id, ReminderLog.item_id)


class AttendanceDay(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One person's working day: when they checked in and out, from where, and any correction a manager made.
    Days with no row are worked out from the calendar (weekly off, holiday, leave or absent), see services/attendance.py."""

    __tablename__ = "attendance_days"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "day", name="uq_attendance_ws_user_day"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day: Mapped[dt.date] = mapped_column(Date, index=True)  # in the workspace's time zone
    check_in_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    check_out_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    check_in_loc: Mapped[dict | None] = mapped_column(JSONB)  # {"lat", "lng", "accuracy"} from the browser, when they allowed it
    check_out_loc: Mapped[dict | None] = mapped_column(JSONB)
    mode: Mapped[str] = mapped_column(String(10), default="office", server_default="office")  # office|field|remote
    note: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str | None] = mapped_column(String(12))  # a manager's correction: present|half_day|absent|leave|off; NULL = worked out
    edited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # {"edits": [...]}


class LeaveRequest(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """A request for days off. The person's manager (or the owner) approves or turns it down."""

    __tablename__ = "leave_requests"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # casual|sick|earned|comp_off|unpaid
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    half_day: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    days: Mapped[decimal.Decimal] = mapped_column(Numeric(5, 1))  # working days it takes, not counting offs and holidays
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending")  # pending|approved|rejected|cancelled
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(300))


Index("ix_leave_requests_ws_user_dates", LeaveRequest.workspace_id, LeaveRequest.user_id, LeaveRequest.start_date)


class LocationPing(Base, UUIDPk, Tenant, Serializable):
    """Where someone was while they had the CRM open: one row about every 30 minutes, plus their check-in and check-out.
    A row with no lat/lng means the browser was asked and couldn't say (blocked, no signal), so the owner sees the gap."""

    __tablename__ = "location_pings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    lat: Mapped[float | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[float | None] = mapped_column(Numeric(9, 6))
    accuracy: Mapped[int | None] = mapped_column(Integer)  # metres, as the browser reports it
    status: Mapped[str] = mapped_column(String(12), default="ok", server_default="ok")  # ok|denied|unavailable|declined
    source: Mapped[str] = mapped_column(String(10), default="auto", server_default="auto")  # auto|check_in|check_out


Index("ix_location_pings_ws_user_at", LocationPing.workspace_id, LocationPing.user_id, LocationPing.at)


class WelcomeMessage(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One automatic welcome message (WhatsApp or email) for a new lead. The (lead, channel) pair is unique, so a lead can
    never be welcomed twice on the same channel; see services/auto_welcome.py."""

    __tablename__ = "welcome_messages"
    __table_args__ = (UniqueConstraint("lead_id", "channel", name="uq_welcome_messages_lead_channel"),)

    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(10))  # whatsapp|email
    status: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending", index=True)  # pending|sending|sent|failed|skipped
    via: Mapped[str | None] = mapped_column(String(20))  # how the lead came in: form, portal, import, manual...
    detail: Mapped[str | None] = mapped_column(String(300))  # why it failed or was skipped
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # whatsapp_message_id / email_id


class FirstCall(Base, UUIDPk, Tenant, Serializable):
    """The first-call clock on a fresh lead: when it reached its owner, when they had to call by, and when somebody did.
    A lead gets a new row each time it goes to someone new before anyone has called it. See services/first_call.py."""

    __tablename__ = "first_calls"

    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # whose clock it is
    trigger: Mapped[str] = mapped_column(String(10))  # created|assigned
    arrived_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))  # the lead came in / was given to them
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))  # the clock started (office opening, for a lead at night)
    due_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    # pending|met|missed|excused (rep on leave)|closed (lead closed or deleted first)|moved (given to someone else first)
    status: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending", index=True)
    called_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    called_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str | None] = mapped_column(String(120))
    alerted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # the manager was told it was missed
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), index=True)

    lead: Mapped[Lead] = relationship()


Index("ix_first_calls_ws_status_due", FirstCall.workspace_id, FirstCall.status, FirstCall.due_at)
Index("ix_first_calls_ws_user_started", FirstCall.workspace_id, FirstCall.user_id, FirstCall.started_at)


class TrainingProgress(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """How far one person is with one training tutorial. The tutorials themselves live in services/training.py."""

    __tablename__ = "training_progress"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "tutorial_id", name="uq_training_progress_user_tutorial"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tutorial_id: Mapped[str] = mapped_column(String(40))
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # tries at the questions
    score: Mapped[int | None] = mapped_column(Integer)  # 100 when every answer was right first time


class TrainingEvent(Base, UUIDPk, Tenant, Serializable):
    """One step on someone's training timeline (a tutorial passed, a practice task done, a badge, the practice workspace opened or
    deleted), with the points it earned. Kept in the real workspace, so it outlives the practice workspace."""

    __tablename__ = "training_events"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    ref: Mapped[str | None] = mapped_column(String(40))
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=text("now()"))


class RentalAgreement(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    """A rent agreement on a flat (or any property typed in): who rents it, the rent, and the day it ends.
    Before it ends, the person responsible gets reminders and a follow-up task, and their manager hears if nothing is
    decided in time. See services/rentals.py."""

    __tablename__ = "rental_agreements"

    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    property_label: Mapped[str | None] = mapped_column(String(200))  # "1204 · Tower B · Green Valley", or typed in
    tenant_name: Mapped[str] = mapped_column(String(160), nullable=False)
    tenant_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), index=True)
    tenant_lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    landlord_name: Mapped[str | None] = mapped_column(String(160))
    landlord_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    monthly_rent: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    deposit: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))
    start_date: Mapped[dt.date | None] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # who looks after the renewal
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    renewal_status: Mapped[str] = mapped_column(String(15), default="pending", server_default="pending", index=True)  # pending|renewed|not_renewing
    renewal_note: Mapped[str | None] = mapped_column(String(300))
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    renewed_from_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the agreement this one renews
    renewed_to_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the agreement that replaced this one
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the latest renewal follow-up task made for it
    alerts: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # {"60": iso, "30": iso, ...} reminders already sent
    escalated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # their manager was told it is still undecided
    notes: Mapped[str | None] = mapped_column(Text)


Index("ix_rental_agreements_ws_status_end", RentalAgreement.workspace_id, RentalAgreement.renewal_status, RentalAgreement.end_date)


class BrokerRequirement(Base, UUIDPk, Timestamps, Tenant, SoftDelete, Serializable):
    """A query from a broker outside the CRM (Broker Requirements page). Two kinds on one list:
    `has_property` = the broker has a flat and wants a buyer or tenant; `needs_property` = the broker has a client and wants a flat.
    Tracked by status and a follow-up date (a 9 AM follow-up task), with an add-only `updates` log and the leads, flats or other
    brokers' entries it was `shared` with. Matching lives in services/broker_requirements.py."""

    __tablename__ = "broker_requirements"

    kind: Mapped[str] = mapped_column(String(15), nullable=False)  # has_property | needs_property
    deal: Mapped[str] = mapped_column(String(6), default="sale", server_default="sale")  # sale | rent
    broker_name: Mapped[str] = mapped_column(String(160), nullable=False)
    broker_phone: Mapped[str | None] = mapped_column(String(40))
    broker_firm: Mapped[str | None] = mapped_column(String(160))
    client_name: Mapped[str | None] = mapped_column(String(160))  # the broker's client, or the flat's owner
    property_type: Mapped[str | None] = mapped_column(String(20))  # apartment|villa|plot|office|shop|other
    bhk: Mapped[str | None] = mapped_column(String(20))
    area_sqft: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2))
    location: Mapped[str | None] = mapped_column(String(300))  # society / sector / area, typed in
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    price_min: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))  # budget from (needs_property)
    price_max: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))  # budget up to, or the asking price / rent (has_property)
    details: Mapped[str | None] = mapped_column(Text)
    commission: Mapped[str | None] = mapped_column(String(120))  # how the brokerage is split, e.g. "50-50"
    status: Mapped[str] = mapped_column(String(10), default="new", server_default="new", index=True)  # new|working|shared|closed|dropped
    follow_up_date: Mapped[dt.date | None] = mapped_column(Date, index=True)
    follow_up_time: Mapped[dt.time | None] = mapped_column(Time)  # time of the follow-up task; none = 9 AM
    payment_terms: Mapped[str | None] = mapped_column(String(10))  # cheque | cash
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)  # who looks after it
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # its open follow-up task
    closed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    updates: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{at, by, text}] newest last, add-only
    shared: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{type: lead|unit|broker, id, label, at, by}]


Index("ix_broker_requirements_ws_kind_status", BrokerRequirement.workspace_id, BrokerRequirement.kind, BrokerRequirement.status)


class Shortlist(Base, UUIDPk, Timestamps, Tenant, Related, Serializable):
    """A set of flats a rep picked for one lead or client, sent as a no-login link (/l/<token>). The client marks each one
    Like / Maybe / Not for me; opens, views and answers go on the lead's timeline. See services/shortlists.py."""

    __tablename__ = "shortlists"

    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # random, so a link can be turned off or expire
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str | None] = mapped_column(String(160))
    message: Mapped[str | None] = mapped_column(Text)  # a line from the rep shown at the top of the page
    hide_prices: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    first_opened_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_opened_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    open_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    answered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # the client pressed "Send my choices"
    visit_requested_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ShortlistItem(Base, UUIDPk, Tenant, Serializable):
    """One card on a shortlist: a flat from Inventory (unit), a whole society (project), or a flat an outside broker has (broker)."""

    __tablename__ = "shortlist_items"

    shortlist_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shortlists.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # unit | project | broker
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    broker_requirement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("broker_requirements.id", ondelete="SET NULL"))
    label: Mapped[str] = mapped_column(String(200), nullable=False)  # what the rep saw when picking, kept if the flat is later removed
    note: Mapped[str | None] = mapped_column(String(300))  # the rep's line for the client: "East facing, best view"
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reaction: Mapped[str | None] = mapped_column(String(10))  # like | maybe | no
    reason: Mapped[str | None] = mapped_column(String(40))
    comment: Mapped[str | None] = mapped_column(String(500))
    viewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    reacted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppTemplate(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """A WhatsApp message template written in the CRM and sent to Meta for approval. Templates made in Meta's WhatsApp
    Manager aren't stored here; campaigns read approved ones straight from Meta. See services/wa_templates.py."""

    __tablename__ = "whatsapp_templates"
    __table_args__ = (UniqueConstraint("workspace_id", "name", "language", name="uq_whatsapp_templates_name_lang"),)

    name: Mapped[str] = mapped_column(String(512))  # Meta's name: lowercase letters, digits and underscores
    language: Mapped[str] = mapped_column(String(15))
    category: Mapped[str] = mapped_column(String(20))  # MARKETING|UTILITY
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")  # draft|pending|approved|rejected|paused|disabled
    header_type: Mapped[str | None] = mapped_column(String(10))  # TEXT|IMAGE|DOCUMENT
    header_text: Mapped[str | None] = mapped_column(String(60))
    header_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    footer: Mapped[str | None] = mapped_column(String(60))
    buttons: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{type, text, url?, phone?}]
    examples: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # a sample value per {{n}}
    meta_id: Mapped[str | None] = mapped_column(String(40))
    rejected_reason: Mapped[str | None] = mapped_column(String(400))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    submitted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppFlow(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """A chat the owner designs once: a message with tap-to-answer options, and what each answer leads to (another message with
    options, a hand-over to a rep, a tag...). Run by attaching it to a campaign. See services/wa_flows.py."""

    __tablename__ = "whatsapp_flows"

    name: Mapped[str] = mapped_column(String(120))
    steps: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{id, name, text, options:[{id,label,next}], actions:[{type,...}]}]; the first is the opening message
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class WhatsAppFlowRun(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One person's trip through a campaign's flow. Created when they first tap an answer (people who never answer have no row)."""

    __tablename__ = "whatsapp_flow_runs"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("whatsapp_campaigns.id", ondelete="CASCADE"), index=True)
    recipient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("whatsapp_campaign_recipients.id", ondelete="CASCADE"), unique=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    phone: Mapped[str] = mapped_column(String(20))
    step_id: Mapped[str] = mapped_column(String(20))  # the step they were last sent
    status: Mapped[str] = mapped_column(String(12), default="waiting", server_default="waiting")  # waiting|done|handed_over
    strikes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # typed words that matched no option
    last_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    path: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{step, option, label, to, at}]
    followup_due: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)  # when to nudge them if they still haven't tapped
    followup_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class WhatsAppCampaign(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One bulk WhatsApp message: an approved template sent to a filtered group of leads and clients, now or later.
    The audience is frozen into recipient rows at launch; see services/wa_campaigns.py."""

    __tablename__ = "whatsapp_campaigns"

    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), default="draft", server_default="draft", index=True)  # draft|scheduled|sending|paused|done|cancelled
    template: Mapped[dict | None] = mapped_column(JSONB)  # {name, language, category, body, header, body_params, param_names}
    params: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # per variable: text with {{placeholders}}
    header_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    header_media: Mapped[dict | None] = mapped_column(JSONB)  # Meta media id uploaded once per campaign: {kind, part, uploaded_at}
    flow_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("whatsapp_flows.id", ondelete="SET NULL"))  # reply-button flow that runs after the first message
    flow: Mapped[dict | None] = mapped_column(JSONB)  # copy of the flow's steps taken at launch, so later edits don't change a running campaign
    audience: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    scheduled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    paused_reason: Mapped[str | None] = mapped_column(String(300))
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    launched_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class WhatsAppCampaignRecipient(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One person in a campaign. A phone number is in a campaign once. `status` drives the sending queue; the times
    say how far the message got (read implies delivered), so the report counts them independently."""

    __tablename__ = "whatsapp_campaign_recipients"
    __table_args__ = (
        UniqueConstraint("campaign_id", "phone", name="uq_wa_campaign_recipients_phone"),
        Index("ix_wa_campaign_recipients_campaign_status", "campaign_id", "status"),
        Index("ix_wa_campaign_recipients_ws_phone_sent", "workspace_id", "phone", "sent_at"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("whatsapp_campaigns.id", ondelete="CASCADE"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(20))  # E.164 digits without "+"
    status: Mapped[str] = mapped_column(String(12), default="queued", server_default="queued")  # queued|sending|sent|failed|opted_out|skipped
    detail: Mapped[str | None] = mapped_column(String(300))
    error_code: Mapped[int | None] = mapped_column(Integer)
    whatsapp_message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class LearnItem(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """One thing to learn in Learn & Grow: a training video, a link, a short article or an uploaded file.

    `section` says where it shows: training (Employee Training, e.g. JJ's videos), library (Real Estate Learning) or society
    (Society Knowledge; `project_id` ties a note to one society). `audience` holds role keys; empty means everyone."""

    __tablename__ = "learn_items"
    __table_args__ = (Index("ix_learn_items_ws_section_pos", "workspace_id", "section", "position"),)

    section: Mapped[str] = mapped_column(String(12), nullable=False)  # training|library|society
    category: Mapped[str | None] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(10), default="video", server_default="video")  # video|link|article|file
    url: Mapped[str | None] = mapped_column(String(1000))
    body: Mapped[str | None] = mapped_column(Text)  # the article's text
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    audience: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    minutes: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class LearnProgress(Base, UUIDPk, Tenant, Serializable):
    """Someone finished (watched or read) a Learn & Grow item. Lives in the company's workspace, even when marked from a training workspace."""

    __tablename__ = "learn_progress"
    __table_args__ = (UniqueConstraint("item_id", "user_id", name="uq_learn_progress_item_user"),)

    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("learn_items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    completed_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, server_default=text("now()"))


class VisitFeedback(Base, UUIDPk, Timestamps, Tenant, Related, Serializable):
    """The client's feedback after a site visit: made (pending) the moment the visit is marked done, filled in by the sales rep.

    One per site visit (`meeting_id`). It carries the visit's client, project, flat and rep so every answer stays tied to them.
    `status`: pending | completed. Reminders go to the rep until it is completed (services/visit_feedback.py)."""

    __tablename__ = "visit_feedback"

    meeting_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), unique=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("units.id", ondelete="SET NULL"), index=True)
    rep_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))  # the "collect feedback" task
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending", index=True)
    rating: Mapped[int | None] = mapped_column(Integer)  # overall satisfaction, 1-5
    property_rating: Mapped[int | None] = mapped_column(Integer)  # 1-5
    location_rating: Mapped[int | None] = mapped_column(Integer)  # 1-5
    liked: Mapped[str | None] = mapped_column(Text)
    disliked: Mapped[str | None] = mapped_column(Text)
    interest: Mapped[str | None] = mapped_column(String(15))  # buy|rent|both|undecided|not_interested
    concerns: Mapped[str | None] = mapped_column(Text)
    next_action: Mapped[str | None] = mapped_column(String(20))  # another_visit|call_back|send_details|negotiate|book|think|none
    answers: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{question, answer}] from the checklist
    confirmation_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    confirmation_kind: Mapped[str | None] = mapped_column(String(10))  # signature|photo
    follow_up_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    reminders: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))  # [{"at": iso}] each reminder sent to the rep
    last_reminder_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
