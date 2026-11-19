"""Calling providers (see base.Provider). One provider is connected per workspace."""
from __future__ import annotations

from app.services.telephony.base import Dial, Leg, Provider
from app.services.telephony.edesy import Edesy
from app.services.telephony.exotel import Exotel
from app.services.telephony.twilio import Twilio

PROVIDERS: dict[str, Provider] = {p.key: p for p in (Exotel(), Twilio(), Edesy())}


def adapter(key: str) -> Provider:
    return PROVIDERS[key]


__all__ = ["PROVIDERS", "Dial", "Leg", "Provider", "adapter"]
