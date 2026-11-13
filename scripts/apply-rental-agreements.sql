-- Safe to run more than once. Creates the rental agreements table (and the guided tour's table) if missing.
BEGIN;

-- Running upgrade 0016_merge_0015_heads -> 0017_training

CREATE TABLE IF NOT EXISTS training_progress (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    workspace_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    tutorial_id VARCHAR(40) NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    score INTEGER, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_training_progress_user_tutorial UNIQUE (workspace_id, user_id, tutorial_id), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_training_progress_workspace_id ON training_progress (workspace_id);

CREATE INDEX IF NOT EXISTS ix_training_progress_user_id ON training_progress (user_id);

ALTER TABLE training_progress ENABLE ROW LEVEL SECURITY;

ALTER TABLE training_progress FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON training_progress;
CREATE POLICY tenant_isolation ON training_progress USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on') WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on');


-- Running upgrade 0017_training -> 0018_rental_agreements

CREATE TABLE IF NOT EXISTS rental_agreements (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    workspace_id UUID NOT NULL, 
    unit_id UUID, 
    project_id UUID, 
    property_label VARCHAR(200), 
    tenant_name VARCHAR(160) NOT NULL, 
    tenant_contact_id UUID, 
    tenant_lead_id UUID, 
    landlord_name VARCHAR(160), 
    landlord_contact_id UUID, 
    monthly_rent NUMERIC(16, 2), 
    deposit NUMERIC(16, 2), 
    start_date DATE, 
    end_date DATE NOT NULL, 
    owner_id UUID, 
    created_by UUID, 
    renewal_status VARCHAR(15) DEFAULT 'pending' NOT NULL, 
    renewal_note VARCHAR(300), 
    decided_at TIMESTAMP WITH TIME ZONE, 
    decided_by UUID, 
    renewed_from_id UUID, 
    renewed_to_id UUID, 
    task_id UUID, 
    alerts JSONB DEFAULT '{}'::jsonb NOT NULL, 
    escalated_at TIMESTAMP WITH TIME ZONE, 
    notes TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE, 
    FOREIGN KEY(unit_id) REFERENCES units (id) ON DELETE SET NULL, 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL, 
    FOREIGN KEY(tenant_contact_id) REFERENCES contacts (id) ON DELETE SET NULL, 
    FOREIGN KEY(tenant_lead_id) REFERENCES leads (id) ON DELETE SET NULL, 
    FOREIGN KEY(landlord_contact_id) REFERENCES contacts (id) ON DELETE SET NULL, 
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    FOREIGN KEY(decided_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_renewal_status ON rental_agreements (renewal_status);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_owner_id ON rental_agreements (owner_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_tenant_contact_id ON rental_agreements (tenant_contact_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_tenant_lead_id ON rental_agreements (tenant_lead_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_end_date ON rental_agreements (end_date);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_project_id ON rental_agreements (project_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_workspace_id ON rental_agreements (workspace_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_unit_id ON rental_agreements (unit_id);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_deleted_at ON rental_agreements (deleted_at);

CREATE INDEX IF NOT EXISTS ix_rental_agreements_ws_status_end ON rental_agreements (workspace_id, renewal_status, end_date);

ALTER TABLE rental_agreements ENABLE ROW LEVEL SECURITY;

ALTER TABLE rental_agreements FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation ON rental_agreements;
CREATE POLICY tenant_isolation ON rental_agreements USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on') WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on');

UPDATE alembic_version SET version_num='0018_rental_agreements' WHERE version_num IN ('0016_merge_0015_heads', '0017_training');

COMMIT;

