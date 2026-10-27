BEGIN;

-- Running upgrade 0011_reminder_logs -> 0012_attendance

CREATE TABLE attendance_days (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    workspace_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    day DATE NOT NULL, 
    check_in_at TIMESTAMP WITH TIME ZONE, 
    check_out_at TIMESTAMP WITH TIME ZONE, 
    check_in_loc JSONB, 
    check_out_loc JSONB, 
    mode VARCHAR(10) DEFAULT 'office' NOT NULL, 
    note VARCHAR(300), 
    status VARCHAR(12), 
    edited_by UUID, 
    edited_at TIMESTAMP WITH TIME ZONE, 
    data JSONB DEFAULT '{}'::jsonb NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_attendance_ws_user_day UNIQUE (workspace_id, user_id, day), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(edited_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_attendance_days_day ON attendance_days (day);

CREATE INDEX ix_attendance_days_workspace_id ON attendance_days (workspace_id);

CREATE INDEX ix_attendance_days_user_id ON attendance_days (user_id);

CREATE TABLE leave_requests (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    workspace_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    kind VARCHAR(12) NOT NULL, 
    start_date DATE NOT NULL, 
    end_date DATE NOT NULL, 
    half_day BOOLEAN DEFAULT false NOT NULL, 
    days NUMERIC(5, 1) NOT NULL, 
    reason VARCHAR(500), 
    status VARCHAR(10) DEFAULT 'pending' NOT NULL, 
    decided_by UUID, 
    decided_at TIMESTAMP WITH TIME ZONE, 
    decision_note VARCHAR(300), 
    PRIMARY KEY (id), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(decided_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_leave_requests_user_id ON leave_requests (user_id);

CREATE INDEX ix_leave_requests_workspace_id ON leave_requests (workspace_id);

CREATE INDEX ix_leave_requests_ws_user_dates ON leave_requests (workspace_id, user_id, start_date);

ALTER TABLE attendance_days ENABLE ROW LEVEL SECURITY;

ALTER TABLE attendance_days FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON attendance_days USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on') WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on');

ALTER TABLE leave_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE leave_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON leave_requests USING (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on') WITH CHECK (workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid OR current_setting('app.bypass_rls', true) = 'on');

UPDATE alembic_version SET version_num='0012_attendance' WHERE alembic_version.version_num = '0011_reminder_logs';

COMMIT;

