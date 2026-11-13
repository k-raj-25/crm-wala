-- First-call speed (PR "First-call speed SLA"): the first_calls table, for a local DB that `flask db upgrade` can't reach.
-- PowerShell: Get-Content apply-first-calls.sql | docker exec -i crm-pg psql -U crm_app -d crm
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
