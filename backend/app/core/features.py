"""Feature keys. Starter mode: every workspace gets BASIC; each add-on pack is switched on per workspace by a Super Admin
(Workspace.addons). A global feature flag can still switch a feature off everywhere. Billing plans no longer hide features."""

# Always on: what a broker needs to take a lead from enquiry to closed deal.
BASIC: set[str] = {"custom_fields"}

# Add-on packs, in the order the admin panel shows them. `also` = older feature keys the pack switches on with it.
PACKS: dict[str, dict] = {
    "whatsapp_integration": dict(name="WhatsApp", setup=True, description="WhatsApp chat on leads and clients, the floating WhatsApp window, templates, WhatsApp calls, campaigns and reply-button flows."),
    "email": dict(name="Email", setup=True, also=["email_tracking"], description="Emails on leads and clients, company email, email templates and welcome messages."),
    "calling": dict(name="Company calling", setup=True, description="Calling through the company number and call recordings (Exotel, Twilio, Edesy)."),
    "reminders": dict(name="Reminders and alerts", description="Reminder pop-ups and bell, alerts on phone and computer, the first-call speed timer and quiet leads."),
    "ai_assistant": dict(name="AI assistant", setup=True, also=["ai_insights"], description="Mona, the voice assistant, the lead Summary tab, AI search and writing help."),
    "automation_builder": dict(name="Automations", description="The Automations page and its settings."),
    "team_chat": dict(name="Team chat and calendar", description="Chats page (team chat, email inbox, colleague calls) and the Calendar page."),
    "advanced_reports": dict(name="Reports and insights", description="Reports, Activities, Marketing & ROI and the charts on Home."),
    "learn": dict(name="Learn & Grow", description="Builders, Employee Training, Society Knowledge, Real Estate Learning and guided training."),
    "rentals": dict(name="Rentals", description="The Rentals page and rent expiry reminders."),
    "map": dict(name="Map and client mode", description="Properties Map, the site-visit route, client mode with signatures, Visit feedback and client shortlist links."),
    "broker_requirements": dict(name="Broker requirements", description="The Broker Requirements page."),
    "integrations": dict(name="Portal leads and other apps", setup=True, description="Integrations page: 99acres, Meta lead ads, website forms, Zapier, webhooks and other apps."),
    "advanced_permissions": dict(name="Advanced team controls", description="Custom roles, lead assignment rules, lead visibility, project access, tags and the audit log."),
    "motivation": dict(name="Motivation", description="Targets, the commission card and celebrations (money rain, confetti)."),
}
ALL_PACKS = list(PACKS)

# Starter mode on the server: every endpoint of these blueprints needs the pack (a tuple = any of them).
# "training" stays open: /training/me backs the new-member tour every workspace has.
BLUEPRINT_FEATURE: dict[str, str | tuple[str, ...]] = {
    "automations": "automation_builder", "broker_requirements": "broker_requirements", "calling": "calling", "team_chat": "team_chat",
    "whatsapp": "whatsapp_integration", "wa_campaigns": "whatsapp_integration", "wa_flows": "whatsapp_integration",
    "emails": "email", "company_email": "email", "auto_welcome": ("email", "whatsapp_integration"),
    "first_call": "reminders", "quiet_leads": "reminders", "reminders": "reminders", "rentals": "rentals", "learn": "learn",
    "marketing": "advanced_reports", "motivation": "motivation", "lead_routing": "advanced_permissions", "lead_visibility": "advanced_permissions",
    "project_access": "advanced_permissions", "shortlists": "map", "visit_feedback": "map",
}

FEATURES: dict[str, str] = {"custom_fields": "Custom fields", **{k: v["name"] for k, v in PACKS.items()},
                            "email_tracking": "Email tracking", "ai_insights": "AI Insights"}

ALL_FEATURES = list(FEATURES)

DEFAULT_PLANS = [
    dict(
        key="trial", name="Free Trial", tagline="Everything, free for 3 days", price_monthly=0, price_annual=0,
        is_trial=True, is_public=False, sort_order=0,
        limits=dict(users=10, contacts=10000, pipelines=None, automations=25, ai_actions_month=100, storage_mb=1024, emails_month=1000),
        features=ALL_FEATURES,
        highlights=["All major features", "No credit card required"],
    ),
    dict(
        key="starter", name="Starter", tagline="For solo agents and small desks", price_monthly=99900,
        price_annual=999000, sort_order=1,
        limits=dict(users=2, contacts=1000, pipelines=2, automations=5, ai_actions_month=100, storage_mb=1024, emails_month=1000),
        features=["ai_assistant", "custom_fields", "automation_builder"],
        highlights=["2 team members", "1,000 clients & leads", "Unlimited projects", "5 automations", "100 AI actions / month"],
    ),
    dict(
        key="growth", name="Growth", tagline="For growing brokerages", price_monthly=249900, price_annual=2499000,
        sort_order=2,
        limits=dict(users=10, contacts=10000, pipelines=None, automations=25, ai_actions_month=500, storage_mb=10240, emails_month=10000),
        features=["ai_assistant", "ai_insights", "custom_fields", "advanced_reports", "automation_builder", "email_tracking"],
        highlights=["10 team members", "10,000 clients & leads", "Unlimited projects", "25 automations", "Advanced reports", "500 AI actions / month"],
    ),
    dict(
        key="business", name="Business", tagline="For large brokerages and developer sales teams", price_monthly=599900,
        price_annual=5999000, sort_order=3,
        limits=dict(users=50, contacts=100000, pipelines=None, automations=None, ai_actions_month=None, storage_mb=102400, emails_month=100000),
        features=ALL_FEATURES,
        highlights=["50 team members", "100,000 clients & leads", "Unlimited automations", "Advanced permissions", "WhatsApp", "Fair-use AI"],
    ),
    dict(
        key="enterprise", name="Enterprise", tagline="Custom limits, SSO and dedicated support", price_monthly=None,
        price_annual=None, is_custom=True, sort_order=4,
        limits=dict(users=None, contacts=None, pipelines=None, automations=None, ai_actions_month=None, storage_mb=None, emails_month=None),
        features=ALL_FEATURES,
        highlights=["Unlimited everything", "Custom contract & invoicing", "Priority support"],
    ),
]

DEFAULT_FLAGS = [(k, v, f"Controls access to {v}.") for k, v in FEATURES.items()]

DEFAULT_PLATFORM_SETTINGS = {
    "trial_days": ({"value": 15}, "Length of the free trial in days"),
    "sales_contact": ({"phone": "", "email": ""}, "Phone and email shown on \"Contact sales to renew\" when a trial ends"),
    "database_person_day": ({"value": 30}, "Projects one person can open on the Database page in 24 hours"),
    "database_company_month": ({"value": 300}, "Projects one company can open on the Database page in 30 days"),
    "database_trial_month": ({"value": 60}, "The same 30-day limit for companies on a free trial, and for the demo"),
    "grace_days": ({"value": 3}, "Days of access after a failed payment before the workspace is restricted"),
    "tax": ({"name": "GST", "percent": 18}, "Tax applied to invoices"),
    "annual_months_charged": ({"value": 10}, "Informational: months charged on annual plans"),
    "signups_enabled": ({"value": True}, "Allow new signups"),
    "maintenance_mode": ({"value": False}, "Read-only maintenance banner"),
    "allow_sleep": ({"value": False}, "Let the server sleep when idle: open CRM tabs stop refreshing in the background once hidden or unused for 10 minutes"),
}
