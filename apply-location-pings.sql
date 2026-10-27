BEGIN;

-- Running upgrade 0012_attendance -> 0013_location_pings

CREATE TABLE location_pings (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    workspace_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    lat NUMERIC(9, 6), 
    lng NUMERIC(9, 6), 
    accuracy INTEGER, 
    status VARCHAR(12) DEFAULT 'ok' NOT NULL, 
    source VARCHAR(10) DEFAULT 'auto' NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_location_pings_workspace_id ON location_pings (workspace_id);

CREATE INDEX ix_location_pings_user_id ON location_pings (user_id);

CREATE INDEX ix_location_pings_ws_user_at ON location_pings (workspace_id, user_id, at);

ALTER TABLE location_pings ENABLE ROW LEVEL SECURITY;

ALTER TABLE location_pings FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON location_pings USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on') WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on');

UPDATE alembic_version SET version_num='0013_location_pings' WHERE alembic_version.version_num = '0012_attendance';

COMMIT;

