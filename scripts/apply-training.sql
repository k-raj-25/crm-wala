-- Training table (migration 0017_training) for a local DB that `flask db upgrade` can't reach. Safe to run twice.
CREATE TABLE IF NOT EXISTS training_progress (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tutorial_id varchar(40) NOT NULL,
    started_at timestamptz,
    completed_at timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    score integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_training_progress_user_tutorial UNIQUE (workspace_id, user_id, tutorial_id)
);
CREATE INDEX IF NOT EXISTS ix_training_progress_workspace_id ON training_progress (workspace_id);
CREATE INDEX IF NOT EXISTS ix_training_progress_user_id ON training_progress (user_id);
ALTER TABLE training_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE training_progress FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON training_progress;
CREATE POLICY tenant_isolation ON training_progress
  USING ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'))
  WITH CHECK ((workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on'));
GRANT SELECT, INSERT, UPDATE, DELETE ON training_progress TO crm_app;
-- mark the migration as applied so a later `flask db upgrade` doesn't try again
UPDATE alembic_version SET version_num = '0017_training' WHERE version_num = '0016_merge_0015_heads';
