"""Starter mode launch: which add-on packs each workspace already has data or connections for, so a Super Admin can switch
those back on the day every workspace moves to Starter (`flask addon-usage`). Read-only unless asked to apply."""
from __future__ import annotations

from collections import defaultdict

from app.core.features import ALL_PACKS
from app.extensions import db
from app.models import (AiUsage, Automation, BrokerRequirement, ChatMessage, Email, FirstCall, Integration, LearnItem, MarketingSpend,
                        RentalAgreement, Role, Shortlist, Tag, VisitFeedback, VisitSignoff, WhatsAppCampaign, WhatsAppMessage, Workspace)
from app.services.integrations import CATALOG

# A row in any of these tables means the workspace has used that pack.
SIGNALS = {
    "whatsapp_integration": [WhatsAppMessage, WhatsAppCampaign], "email": [Email], "reminders": [FirstCall], "ai_assistant": [AiUsage],
    "automation_builder": [Automation], "team_chat": [ChatMessage], "advanced_reports": [MarketingSpend], "learn": [LearnItem],
    "rentals": [RentalAgreement], "map": [VisitSignoff, Shortlist, VisitFeedback], "broker_requirements": [BrokerRequirement],
    "advanced_permissions": [Role, Tag],
}


def report() -> list[dict]:
    """[{workspace, used: [pack keys], addons: [already on]}] for every live, non-demo, non-practice workspace. Run inside bypass_scope()."""
    used: dict = defaultdict(set)
    for pack, models in SIGNALS.items():
        for m in models:
            for (wid,) in db.session.query(m.workspace_id).filter(m.workspace_id.isnot(None)).group_by(m.workspace_id):
                used[wid].add(pack)
    for wid, provider in db.session.query(Integration.workspace_id, Integration.provider).filter(Integration.status == "connected"):
        if CATALOG.get(provider, {}).get("feature"):
            used[wid].add(CATALOG[provider]["feature"])
        elif provider == "company_email":
            used[wid].add("email")
    rows = db.session.query(Workspace).filter(Workspace.deleted_at.is_(None), Workspace.is_demo.is_(False), Workspace.sandbox_of.is_(None)).order_by(Workspace.name)
    out = []
    for w in rows:
        if (w.settings or {}).get("motivation"):
            used[w.id].add("motivation")
        out.append({"workspace": w, "used": [p for p in ALL_PACKS if p in used[w.id]], "addons": list(w.addons or [])})
    return out


def apply(rows: list[dict]) -> int:
    """Switch on the packs each workspace uses (keeps any already on). Returns how many workspaces changed."""
    changed = 0
    for r in rows:
        new = [p for p in ALL_PACKS if p in r["used"] or p in r["addons"]]
        if new != r["addons"]:
            r["workspace"].addons, changed = new, changed + 1
    db.session.commit()
    return changed
