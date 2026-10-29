from flask import current_app

# Plan new workspaces get while billing is off: unlimited users and every feature.
UNLOCKED_PLAN = "enterprise"


def enabled() -> bool:
    """False when BILLING_PROVIDER=off: no payment gateway, no trial clock, every workspace fully unlocked."""
    return current_app.config["BILLING_PROVIDER"] != "off"
