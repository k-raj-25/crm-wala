-- Catch-up for a local crm-pg that `flask db upgrade` can't reach: adds what migrations 0014 (lead areas),
-- 0015_first_call_sla and 0015_auto_welcome create. Safe to run more than once.
-- Mac:        docker exec -i crm-pg psql -U crm_app -d crm < catch-up-0014-0015.sql
-- PowerShell: Get-Content catch-up-0014-0015.sql | docker exec -i crm-pg psql -U crm_app -d crm

-- 0014_lead_areas
BEGIN;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS locations varchar[] NOT NULL DEFAULT '{}';
ALTER TABLE leads ALTER COLUMN location TYPE varchar(1300);
UPDATE leads SET locations = ARRAY(
    SELECT btrim(a) FROM unnest(regexp_split_to_array(location, E'[;|\\n]+')) AS a WHERE btrim(a) <> '')
WHERE location IS NOT NULL AND btrim(location) <> '' AND locations = '{}';
COMMIT;

-- 0015_first_call_sla
CREATE TABLE IF NOT EXISTS first_calls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  lead_id uuid NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
  user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  trigger varchar(10) NOT NULL,
  arrived_at timestamptz NOT NULL,
  started_at timestamptz NOT NULL,
  due_at timestamptz NOT NULL,
  status varchar(10) NOT NULL DEFAULT 'pending',
  called_at timestamptz,
  called_by uuid REFERENCES users(id) ON DELETE SET NULL,
  call_id uuid,
  reason varchar(120),
  alerted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_first_calls_workspace_id ON first_calls (workspace_id);
CREATE INDEX IF NOT EXISTS ix_first_calls_lead_id ON first_calls (lead_id);
CREATE INDEX IF NOT EXISTS ix_first_calls_user_id ON first_calls (user_id);
CREATE INDEX IF NOT EXISTS ix_first_calls_due_at ON first_calls (due_at);
CREATE INDEX IF NOT EXISTS ix_first_calls_status ON first_calls (status);
CREATE INDEX IF NOT EXISTS ix_first_calls_created_at ON first_calls (created_at);
CREATE INDEX IF NOT EXISTS ix_first_calls_ws_status_due ON first_calls (workspace_id, status, due_at);
CREATE INDEX IF NOT EXISTS ix_first_calls_ws_user_started ON first_calls (workspace_id, user_id, started_at);
ALTER TABLE first_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE first_calls FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON first_calls;
CREATE POLICY tenant_isolation ON first_calls
  USING ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'))
  WITH CHECK ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'));

-- 0015_auto_welcome
CREATE TABLE IF NOT EXISTS welcome_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  lead_id uuid NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
  channel varchar(10) NOT NULL,
  status varchar(10) NOT NULL DEFAULT 'pending',
  via varchar(20),
  detail varchar(300),
  sent_at timestamptz,
  data jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_welcome_messages_lead_channel UNIQUE (lead_id, channel)
);
CREATE INDEX IF NOT EXISTS ix_welcome_messages_workspace_id ON welcome_messages (workspace_id);
CREATE INDEX IF NOT EXISTS ix_welcome_messages_lead_id ON welcome_messages (lead_id);
CREATE INDEX IF NOT EXISTS ix_welcome_messages_status ON welcome_messages (status);
ALTER TABLE welcome_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE welcome_messages FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON welcome_messages;
CREATE POLICY tenant_isolation ON welcome_messages
  USING ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'))
  WITH CHECK ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'));
