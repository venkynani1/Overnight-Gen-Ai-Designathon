"""Idempotent additive schema changes (used by Alembic revision 0002 and by the hosted /api/setup bootstrap)."""
STATEMENTS = [
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS pass_mark DOUBLE PRECISION NOT NULL DEFAULT 60",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS difficulty VARCHAR(20)",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS skill_tags JSONB NOT NULL DEFAULT '[]'",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS proctoring JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS deadline_at TIMESTAMPTZ",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS invite_valid_hours INTEGER NOT NULL DEFAULT 72",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS proctoring JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS consent_at TIMESTAMPTZ",
    """CREATE TABLE IF NOT EXISTS email_templates (id VARCHAR(32) PRIMARY KEY, org_id VARCHAR(32) NOT NULL REFERENCES organizations(id),
       name VARCHAR(120) NOT NULL, subject VARCHAR(300) NOT NULL, body TEXT NOT NULL, support_contact VARCHAR(200) NOT NULL DEFAULT '',
       footer TEXT NOT NULL DEFAULT '', is_default BOOLEAN NOT NULL DEFAULT false, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS invitations (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32) NOT NULL REFERENCES sessions(id),
       assessment_id VARCHAR(32) NOT NULL REFERENCES assessments(id), email VARCHAR(200) NOT NULL, candidate_name VARCHAR(200) NOT NULL DEFAULT '',
       status VARCHAR(20) NOT NULL, provider VARCHAR(40), provider_message_id VARCHAR(120), error TEXT, attempts INTEGER NOT NULL DEFAULT 0,
       sent_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    """ALTER TABLE assessments ADD COLUMN IF NOT EXISTS languages JSONB NOT NULL DEFAULT '["python"]'""",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS language VARCHAR(20) NOT NULL DEFAULT 'python'",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS identity_name VARCHAR(200)",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS identity_photo TEXT",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS prompt_limit INTEGER NOT NULL DEFAULT 50",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS prompt_limit INTEGER NOT NULL DEFAULT 50",
    "ALTER TABLE model_requests ADD COLUMN IF NOT EXISTS payload_hash VARCHAR(64)",
    "ALTER TABLE sessions DROP CONSTRAINT IF EXISTS ck_mode_enum",
    "ALTER TABLE sessions ADD CONSTRAINT ck_mode_enum CHECK (mode IN ('LIVE','SYNTHETIC','REPLAY','TEST'))",
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS token_target INTEGER",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS token_target INTEGER",
    "ALTER TABLE model_requests ADD COLUMN IF NOT EXISTS latency_ms INTEGER",
    "ALTER TABLE model_requests ADD COLUMN IF NOT EXISTS response_mode VARCHAR(20)",
    "CREATE TABLE IF NOT EXISTS org_settings (org_id VARCHAR(32) PRIMARY KEY, data JSON NOT NULL DEFAULT '{}', updated_at TIMESTAMPTZ NOT NULL DEFAULT now())",
    "CREATE INDEX IF NOT EXISTS ix_invitations_session_id ON invitations (session_id)",
    "CREATE INDEX IF NOT EXISTS ix_invitations_assessment_id ON invitations (assessment_id)",
    "CREATE INDEX IF NOT EXISTS ix_email_templates_org_id ON email_templates (org_id)",
    """CREATE TABLE IF NOT EXISTS proctor_snapshots (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32) NOT NULL REFERENCES sessions(id),
       kind VARCHAR(16) NOT NULL, event_type VARCHAR(40), image TEXT NOT NULL, meta JSON NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_proctor_snapshots_session_id ON proctor_snapshots (session_id)",
    "CREATE TABLE IF NOT EXISTS platform_state (key VARCHAR(64) PRIMARY KEY, data JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())",
    # Repeat attempts: the same person may be invited to the same assessment again (attempt 2, 3, …).
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS attempt INTEGER NOT NULL DEFAULT 1",
    """DO $$ DECLARE c text; BEGIN
         SELECT con.conname INTO c FROM pg_constraint con
          WHERE con.conrelid = 'sessions'::regclass AND con.contype = 'u'
            AND (SELECT array_agg(att.attname::text ORDER BY att.attname) FROM pg_attribute att
                  WHERE att.attrelid = con.conrelid AND att.attnum = ANY(con.conkey)) = ARRAY['assessment_id', 'candidate_id'];
         IF c IS NOT NULL THEN EXECUTE 'ALTER TABLE sessions DROP CONSTRAINT ' || quote_ident(c); END IF;
       END $$""",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_sessions_assessment_candidate_attempt ON sessions (assessment_id, candidate_id, attempt)",
]
