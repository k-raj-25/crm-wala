"""Clients become leads: a client is a lead with a won sale, so nobody is kept in two places any more.

Everyone in `contacts` who isn't only a flat owner is joined to their lead (the one they came from, else the one with the same
phone number, else a new one) together with their whole history. Flat owners stay in `contacts`. A joined client is soft-deleted
and keeps `source_lead_id`, so old links still find the lead. The data change can't be undone by a downgrade: back up first.

Revision ID: 0054_clients_into_leads
Revises: 0053_lead_alternate_phone
"""
import json
import re
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0054_clients_into_leads"
down_revision = "0053_lead_alternate_phone"
branch_labels = None
depends_on = None

HISTORY = ["activities", "calls", "deals", "emails", "files", "meetings", "notes", "shortlists", "tasks", "unit_events", "visit_feedback",
           "visit_signoffs", "whatsapp_campaign_recipients", "whatsapp_flow_runs", "whatsapp_messages"]

# clients: everyone in contacts, except people who only own flats
CLIENTS = """
SELECT c.*, co.name AS company FROM contacts c LEFT JOIN companies co ON co.id = c.company_id
WHERE c.deleted_at IS NULL AND (
  NOT (EXISTS (SELECT 1 FROM units u WHERE u.owner_contact_id = c.id) OR EXISTS (SELECT 1 FROM rental_agreements r WHERE r.landlord_contact_id = c.id))
  OR c.source_lead_id IS NOT NULL
  OR EXISTS (SELECT 1 FROM deals d WHERE d.contact_id = c.id AND d.deleted_at IS NULL)
  OR EXISTS (SELECT 1 FROM units u WHERE u.occupant_contact_id = c.id)
  OR EXISTS (SELECT 1 FROM rental_agreements r WHERE r.tenant_contact_id = c.id))
ORDER BY c.created_at, c.id
"""


def _key(phone):
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 6 else None


def _notes(c) -> str | None:
    """What a lead has no field for. Extra phone numbers are left out: the description isn't hidden from people who can't see numbers."""
    extra = [f"Location: {c.location}"] if c.location else []
    extra += [f"Other emails: {', '.join(c.other_emails)}"] if c.other_emails else []
    extra += [f"{k}: {v}" for k, v in (c.socials or {}).items() if v]
    return "\n".join([c.description or ""] + extra).strip() or None


def _merge(bind) -> None:
    run = lambda sql, **kw: bind.execute(sa.text(sql), kw)  # noqa: E731
    lead_by_key, live = {}, set()
    for r in run("SELECT id, workspace_id, phone_key FROM leads WHERE deleted_at IS NULL ORDER BY created_at"):
        live.add(r.id)
        if r.phone_key:
            lead_by_key.setdefault((r.workspace_id, r.phone_key), r.id)
    for c in run(CLIENTS).all():
        phones = [p for p in [c.phone, *(c.other_phones or [])] if _key(p)]
        lead_id = c.source_lead_id if c.source_lead_id in live else next(
            (lead_by_key[c.workspace_id, _key(p)] for p in phones if (c.workspace_id, _key(p)) in lead_by_key), None)
        if lead_id is None:
            lead_id = uuid.uuid4()
            phone = phones[0] if phones else None
            run("""INSERT INTO leads (id, workspace_id, first_name, last_name, phone, phone_key, source, status, owner_id, created_at)
                   VALUES (:id, :ws, :first, :last, :phone, :key, 'client_list', 'contacted', :owner, :at)""",
                id=lead_id, ws=c.workspace_id, first=c.first_name, last=c.last_name, phone=phone or c.phone, key=_key(phone), owner=c.owner_id, at=c.created_at)
            live.add(lead_id)
            if phone:
                lead_by_key[c.workspace_id, _key(phone)] = lead_id
        lead = run("SELECT * FROM leads WHERE id = :id", id=lead_id).one()
        if not lead.phone and phones and (c.workspace_id, _key(phones[0])) not in lead_by_key:
            run("UPDATE leads SET phone = :p, phone_key = :k WHERE id = :id", p=phones[0], k=_key(phones[0]), id=lead_id)
            lead_by_key[c.workspace_id, _key(phones[0])] = lead_id
        main = _key(lead.phone) or _key(next(iter(phones), None))
        notes = _notes(c)
        if notes and notes not in (lead.description or ""):
            notes = "\n\n".join(x for x in (lead.description, notes) if x)
        else:
            notes = lead.description
        consent = c if c.wa_marketing and (not lead.wa_marketing or (c.wa_marketing == "stopped" and lead.wa_marketing != "stopped")) else lead
        run("""UPDATE leads SET email = COALESCE(email, :email), alternate_phone = COALESCE(alternate_phone, :alt),
                 company_name = COALESCE(company_name, :company), job_title = COALESCE(job_title, :job), owner_id = COALESCE(owner_id, :owner),
                 description = :notes, tags = :tags, custom = CAST(:custom AS jsonb) || custom,
                 last_contacted_at = GREATEST(last_contacted_at, :contacted), last_activity_at = GREATEST(last_activity_at, :active),
                 wa_marketing = :wa, wa_marketing_at = :wa_at, wa_marketing_source = :wa_src WHERE id = :id""",
            id=lead_id, email=c.email, alt=next((p for p in phones if _key(p) != main), None), company=c.company,
            job=None if c.job_title == "Client" else c.job_title, owner=c.owner_id, notes=notes, tags=list(dict.fromkeys([*(lead.tags or []), *(c.tags or [])])),
            custom=json.dumps(c.custom or {}), contacted=c.last_contacted_at, active=c.last_activity_at,
            wa=consent.wa_marketing, wa_at=consent.wa_marketing_at, wa_src=consent.wa_marketing_source)
        run("INSERT INTO client_lead VALUES (:c, :l)", c=c.id, l=lead_id)

    # fields owners made for clients, so the values that came along can be seen
    run("""INSERT INTO custom_field_defs (id, workspace_id, entity_type, key, label, field_type, options, required, position)
           SELECT gen_random_uuid(), workspace_id, 'lead', key, label, field_type, options, false, position + 100 FROM custom_field_defs d
           WHERE entity_type = 'contact' AND EXISTS (SELECT 1 FROM contacts c JOIN client_lead m ON m.contact_id = c.id WHERE c.workspace_id = d.workspace_id AND c.custom ? d.key)
           ON CONFLICT (workspace_id, entity_type, key) DO NOTHING""")
    for t in HISTORY:
        run(f"UPDATE {t} SET lead_id = COALESCE({t}.lead_id, m.lead_id), contact_id = NULL FROM client_lead m WHERE {t}.contact_id = m.contact_id")
    run("""UPDATE units u SET occupant_contact_id = NULL, hold_lead_id = CASE WHEN u.status IN ('booked', 'sold', 'rented') THEN m.lead_id ELSE u.hold_lead_id END
           FROM client_lead m WHERE u.occupant_contact_id = m.contact_id""")
    run("UPDATE rental_agreements r SET tenant_lead_id = COALESCE(r.tenant_lead_id, m.lead_id), tenant_contact_id = NULL FROM client_lead m WHERE r.tenant_contact_id = m.contact_id")
    for r in run("SELECT v.id, v.workspace_id, m.lead_id FROM chat_conversations v JOIN client_lead m ON v.record_id = m.contact_id WHERE v.record_type = 'contact'").all():
        taken = run("SELECT 1 FROM chat_conversations WHERE workspace_id = :ws AND record_type = 'lead' AND record_id = :l", ws=r.workspace_id, l=r.lead_id).first()
        # the lead already has its own discussion: this one stays as an ordinary group chat
        run("UPDATE chat_conversations SET record_type = :t, record_id = :l WHERE id = :id", id=r.id, t=None if taken else "lead", l=None if taken else r.lead_id)
    _draft_campaigns(run)
    run("""UPDATE contacts c SET source_lead_id = m.lead_id, deleted_at = CASE WHEN
             EXISTS (SELECT 1 FROM units u WHERE u.owner_contact_id = c.id) OR EXISTS (SELECT 1 FROM rental_agreements r WHERE r.landlord_contact_id = c.id)
             THEN NULL ELSE now() END FROM client_lead m WHERE c.id = m.contact_id""")


def _draft_campaigns(run) -> None:
    """Campaigns that haven't gone out yet pick the same people as before."""
    moved = {str(r.contact_id): str(r.lead_id) for r in run("SELECT * FROM client_lead")}
    for r in run("SELECT id, audience FROM whatsapp_campaigns WHERE status IN ('draft', 'scheduled')").all():
        a = dict(r.audience or {})
        picked = a.get("picked_contact_ids") or []
        a["picked_lead_ids"] = list(dict.fromkeys([*(a.get("picked_lead_ids") or []), *(moved[x] for x in picked if x in moved)]))
        a["picked_contact_ids"] = [x for x in picked if x not in moved]
        if a.get("entity") == "contacts":
            a.update(entity="leads", statuses=["converted"])
        run("UPDATE whatsapp_campaigns SET audience = CAST(:a AS jsonb) WHERE id = :id", a=json.dumps(a), id=r.id)


# A client is someone whose sale is done. The rest of the old "converted" leads go back to where their deals say they are.
STATUSES = """
WITH facts AS (
  SELECT l.id, l.status,
         (SELECT min(d.closed_at) FROM deals d WHERE d.lead_id = l.id AND d.deleted_at IS NULL AND d.status = 'won') AS won_at,
         EXISTS (SELECT 1 FROM deals d WHERE d.lead_id = l.id AND d.deleted_at IS NULL AND d.status = 'won')
           OR EXISTS (SELECT 1 FROM units u WHERE u.hold_lead_id = l.id AND u.deleted_at IS NULL AND u.status IN ('sold', 'rented')) AS client,
         EXISTS (SELECT 1 FROM deals d WHERE d.lead_id = l.id AND d.deleted_at IS NULL AND d.status = 'open') AS open,
         EXISTS (SELECT 1 FROM deals d WHERE d.lead_id = l.id AND d.deleted_at IS NULL AND d.status = 'lost') AS lost,
         l.source = 'client_list' AS brought_in,
         COALESCE(w.settings->'lead_statuses', '[]') @> '[{"key": "qualified"}]' AS has_qualified
  FROM leads l JOIN workspaces w ON w.id = l.workspace_id WHERE l.deleted_at IS NULL)
UPDATE leads l SET
  status = CASE WHEN f.client THEN 'converted'
                WHEN f.lost AND NOT f.open THEN 'lost'
                WHEN f.brought_in AND NOT f.open THEN 'contacted'
                WHEN f.has_qualified THEN 'qualified' ELSE 'new' END,
  converted_at = CASE WHEN f.client THEN COALESCE(l.converted_at, f.won_at, now()) END,
  converted_deal_id = CASE WHEN f.client THEN l.converted_deal_id END
FROM facts f WHERE f.id = l.id AND (f.client OR f.status = 'converted' OR f.brought_in)
"""


def upgrade() -> None:
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")
    bind = op.get_bind()
    op.execute("CREATE TEMP TABLE client_lead (contact_id uuid PRIMARY KEY, lead_id uuid NOT NULL) ON COMMIT DROP")
    op.execute("UPDATE deals d SET lead_id = l.id FROM leads l WHERE l.converted_deal_id = d.id AND d.lead_id IS NULL")
    _merge(bind)
    op.execute(STATUSES)
    op.execute("UPDATE leads SET converted_contact_id = NULL WHERE converted_contact_id IS NOT NULL")
    op.execute("""UPDATE workspaces w SET settings = jsonb_set(settings, '{lead_statuses}', (
        SELECT jsonb_agg(CASE WHEN s->>'key' = 'converted' AND s->>'label' IN ('Became a client', 'Converted') THEN s || '{"label": "Client"}' ELSE s END ORDER BY n)
        FROM jsonb_array_elements(w.settings->'lead_statuses') WITH ORDINALITY AS x(s, n)))
        WHERE jsonb_typeof(settings->'lead_statuses') = 'array' AND jsonb_array_length(settings->'lead_statuses') > 0""")
    op.execute("DROP TABLE client_lead")


def downgrade() -> None:
    pass  # joined people can't be told apart again: restore the backup instead
