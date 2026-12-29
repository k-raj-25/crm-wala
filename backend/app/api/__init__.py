from __future__ import annotations

import importlib

from flask import Flask, jsonify

# Customer API modules (each exposes one or more Blueprints named `bp` / `*_bp`).
CUSTOMER_MODULES = [
    "auth", "workspace", "settings", "team", "projects", "project_database", "units", "leads", "contacts", "companies", "deals", "pipelines", "tasks", "plan",
    "interactions", "push", "team_chat", "company_email", "comparisons", "society_share", "site_visits", "activity", "analytics", "marketing", "billing", "data", "automations", "integrations", "whatsapp", "calling", "reminders", "auto_welcome", "wa_campaigns", "wa_flows", "first_call", "quiet_leads", "rentals", "broker_requirements", "shortlists", "visit_feedback", "attendance", "locations", "lead_routing", "lead_visibility", "project_access", "appearance", "motivation", "language", "help", "training", "learn", "ai", "public", "internal",
]


def register_blueprints(app: Flask) -> None:
    from flask import Blueprint

    for name in CUSTOMER_MODULES:
        mod = importlib.import_module(f"app.api.v1.{name}")
        for attr in dir(mod):
            obj = getattr(mod, attr)
            if isinstance(obj, Blueprint) and obj.name not in app.blueprints and getattr(obj, "import_name", "") == mod.__name__:
                app.register_blueprint(obj)

    from app.admin_api import register_admin

    register_admin(app)

    @app.get("/healthz")
    def healthz():
        from sqlalchemy import text

        from app.extensions import db

        db.session.execute(text("select 1"))
        return jsonify({"status": "ok"})
