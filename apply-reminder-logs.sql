-- Creates the reminder_logs table by hand (same as migration 0011_reminder_logs).
-- Only needed if `flask db upgrade` refuses to run on your local database. Safe to run twice.
CREATE TABLE IF NOT EXISTS reminder_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_type varchar(15) NOT NULL,
    item_id uuid NOT NULL,
    due_at timestamptz NOT NULL,
    title varchar(240) NOT NULL,
    action varchar(12) NOT NULL,
    seconds_open integer,
    snooze_until timestamptz,
    data jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_reminder_logs_workspace_id ON reminder_logs (workspace_id);
CREATE INDEX IF NOT EXISTS ix_reminder_logs_user_id ON reminder_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_reminder_logs_created_at ON reminder_logs (created_at);
CREATE INDEX IF NOT EXISTS ix_reminder_logs_ws_user_item ON reminder_logs (workspace_id, user_id, item_id);
ALTER TABLE reminder_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminder_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON reminder_logs;
CREATE POLICY tenant_isolation ON reminder_logs
  USING ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'))
  WITH CHECK ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'));
ALTER TABLE reminder_logs OWNER TO crm_app;
