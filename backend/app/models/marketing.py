"""Marketing money: where a workspace advertises (platforms), what it planned to spend (budgets) and what it actually spent
and got from each platform (spend rows). Reports › Marketing & ROI joins these with the CRM's own leads, visits and deals.
See services/marketing.py."""
from __future__ import annotations

import datetime as dt
import decimal
import uuid

from sqlalchemy import ARRAY, BigInteger, Boolean, Date, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import Base
from app.models.base import Serializable, Tenant, Timestamps, UUIDPk


class MarketingPlatform(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """A place the business pays for (or works on) to get enquiries: Meta ads, Google Ads, SEO, 99acres, MagicBricks…
    `lead_sources` are the lead Source values that count as this platform's leads; a source belongs to one platform."""

    __tablename__ = "marketing_platforms"
    __table_args__ = (UniqueConstraint("workspace_id", "key", name="uq_marketing_platforms_key"),)

    key: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12), default="other", server_default="other")  # ads|portal|seo|social|offline|other
    lead_sources: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class MarketingBudget(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """Money set aside for one platform over a period (usually a month). Reports count the share of it that falls in the dates picked."""

    __tablename__ = "marketing_budgets"
    __table_args__ = (Index("ix_marketing_budgets_ws_dates", "workspace_id", "start_date", "end_date"),)

    platform_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketing_platforms.id", ondelete="CASCADE"), index=True)
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    amount: Mapped[decimal.Decimal] = mapped_column(Numeric(16, 2))
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    platform: Mapped[MarketingPlatform] = relationship(lazy="joined")


class MarketingSpend(Base, UUIDPk, Timestamps, Tenant, Serializable):
    """What one platform cost and showed over a period: one day (an ad report row) or a longer stretch (a portal package).
    Every figure is optional: None means nobody told us, which the report shows as "not added", never as 0.
    One row per platform, dates and campaign, so re-importing a file or re-syncing an ad account updates it in place."""

    __tablename__ = "marketing_spend"
    __table_args__ = (
        UniqueConstraint("workspace_id", "platform_id", "start_date", "end_date", "campaign", name="uq_marketing_spend_row"),
        Index("ix_marketing_spend_ws_dates", "workspace_id", "start_date", "end_date"),
    )

    platform_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("marketing_platforms.id", ondelete="CASCADE"), index=True)
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    campaign: Mapped[str] = mapped_column(String(200), default="", server_default="")
    amount: Mapped[decimal.Decimal | None] = mapped_column(Numeric(16, 2))  # money spent
    impressions: Mapped[int | None] = mapped_column(BigInteger)
    clicks: Mapped[int | None] = mapped_column(BigInteger)
    messages: Mapped[int | None] = mapped_column(BigInteger)  # chats started from the ad (click-to-WhatsApp / Messenger)
    platform_leads: Mapped[int | None] = mapped_column(BigInteger)  # leads or responses as the platform itself counted them
    origin: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")  # manual|import|meta_ads|google_analytics
    import_batch: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    platform: Mapped[MarketingPlatform] = relationship(lazy="joined")
