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
    # (The old one-row-per-attempt index is no longer created: multi-problem attempts have one row per problem, and
    #  re-creating it here would fail on any database that has one. uq_sessions_attempt_problem below replaces it.)
    # Companies (tenants), the super admin and billing
    "ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_role_enum",
    "ALTER TABLE users ADD CONSTRAINT ck_role_enum CHECK (role IN ('ADMIN','CANDIDATE','EVALUATOR','SUPER_ADMIN'))",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS status VARCHAR(12) NOT NULL DEFAULT 'ACTIVE'",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS is_platform BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS contact_name VARCHAR(200)",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS contact_email VARCHAR(200)",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS billing_address TEXT",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS gstin VARCHAR(20)",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS plan JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS ai_settings JSONB NOT NULL DEFAULT '{}'",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS notes TEXT",
    "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT now()",
    "ALTER TABLE challenges ADD COLUMN IF NOT EXISTS shared BOOLEAN NOT NULL DEFAULT false",
    """CREATE TABLE IF NOT EXISTS invoices (id VARCHAR(32) PRIMARY KEY, org_id VARCHAR(32) NOT NULL REFERENCES organizations(id),
       number VARCHAR(40) NOT NULL UNIQUE, period VARCHAR(7) NOT NULL, status VARCHAR(10) NOT NULL DEFAULT 'DRAFT', currency VARCHAR(8) NOT NULL DEFAULT 'INR',
       plan JSONB NOT NULL DEFAULT '{}', usage JSONB NOT NULL DEFAULT '{}', lines JSONB NOT NULL DEFAULT '[]', subtotal DOUBLE PRECISION NOT NULL DEFAULT 0,
       tax DOUBLE PRECISION NOT NULL DEFAULT 0, total DOUBLE PRECISION NOT NULL DEFAULT 0, created_by VARCHAR(32) REFERENCES users(id),
       created_at TIMESTAMPTZ NOT NULL DEFAULT now(), issued_at TIMESTAMPTZ, due_at TIMESTAMPTZ, paid_at TIMESTAMPTZ, payment_ref VARCHAR(120))""",
    "CREATE INDEX IF NOT EXISTS ix_invoices_org_id ON invoices (org_id)",
    # Multi-problem assessments
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS problem_version_ids JSONB",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS group_id VARCHAR(32)",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS problem_index INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS problem_count INTEGER NOT NULL DEFAULT 1",
    "CREATE INDEX IF NOT EXISTS ix_sessions_group_id ON sessions (group_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_sessions_attempt_problem ON sessions (assessment_id, candidate_id, attempt, problem_index)",
    "DROP INDEX IF EXISTS uq_sessions_assessment_candidate_attempt",
    # Editable scoring weights and rubric wording
    "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS scoring JSONB",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS scoring JSONB",
    # Invitation unsubscribe list (hashed addresses only)
    "CREATE TABLE IF NOT EXISTS email_optouts (email_hash VARCHAR(64) PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now())",
    # Question bank, hiring decisions
    "ALTER TABLE challenges ADD COLUMN IF NOT EXISTS role VARCHAR(60)",
    "ALTER TABLE challenges ADD COLUMN IF NOT EXISTS level VARCHAR(20)",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS decision VARCHAR(16)",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS decided_at TIMESTAMPTZ",
    # Monitoring heartbeat (server-side check that the page's monitoring is still running)
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_heartbeat_at TIMESTAMPTZ",
    # Proctoring stills in object storage: the row keeps metadata and the object key only
    "ALTER TABLE proctor_snapshots ALTER COLUMN image DROP NOT NULL",
    "ALTER TABLE proctor_snapshots ADD COLUMN IF NOT EXISTS object_key VARCHAR(200)",
    "ALTER TABLE proctor_snapshots ADD COLUMN IF NOT EXISTS size_bytes INTEGER",
    "ALTER TABLE proctor_snapshots ADD COLUMN IF NOT EXISTS sha256 VARCHAR(64)",
    # Report queries: integrity counts per session and type, snapshots per session in time order
    "CREATE INDEX IF NOT EXISTS ix_integrity_events_session_type ON integrity_events (session_id, type, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_proctor_snapshots_session_created ON proctor_snapshots (session_id, created_at)",
    # Pre-aggregated integrity counters per attempt and the staff review state (live proctoring wall)
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS integrity_high INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS integrity_medium INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS integrity_low INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_signal_type VARCHAR(40)",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_signal_at TIMESTAMPTZ",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS integrity_review VARCHAR(12)",
    "CREATE INDEX IF NOT EXISTS ix_sessions_assessment_signal ON sessions (assessment_id, last_signal_at)",
    # Face matching: sealed enrolment descriptor, liveness result, time of the last re-verification
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS identity_embedding TEXT",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS identity_liveness JSONB",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_identity_check_at TIMESTAMPTZ",
    # Government ID check at entry
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS id_check JSONB",
    "ALTER TABLE sessions ADD COLUMN IF NOT EXISTS id_image TEXT",
    # Webhook retries
    "ALTER TABLE webhook_deliveries ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE webhook_deliveries ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ",
    "ALTER TABLE webhook_deliveries ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ",
    "CREATE INDEX IF NOT EXISTS ix_webhook_deliveries_retry ON webhook_deliveries (next_attempt_at) WHERE next_attempt_at IS NOT NULL",
    # Admission control for sandbox runs and AI generations when Redis is not configured
    "CREATE TABLE IF NOT EXISTS work_slots (holder VARCHAR(40) PRIMARY KEY, kind VARCHAR(12) NOT NULL, expires_at TIMESTAMPTZ NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ix_work_slots_kind ON work_slots (kind, expires_at)",
    """CREATE TABLE IF NOT EXISTS live_calls (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32) NOT NULL REFERENCES sessions(id),
       admin_id VARCHAR(32) NOT NULL REFERENCES users(id), status VARCHAR(12) NOT NULL DEFAULT 'REQUESTED', signal_seq INTEGER NOT NULL DEFAULT 0,
       note TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), ended_at TIMESTAMPTZ)""",
    "CREATE INDEX IF NOT EXISTS ix_live_calls_session_id ON live_calls (session_id)",
    """CREATE TABLE IF NOT EXISTS live_signals (id VARCHAR(32) PRIMARY KEY, call_id VARCHAR(32) NOT NULL REFERENCES live_calls(id) ON DELETE CASCADE,
       seq INTEGER NOT NULL, sender VARCHAR(10) NOT NULL, kind VARCHAR(12) NOT NULL, payload JSONB NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_live_signals_call_id ON live_signals (call_id, seq)",
    """CREATE TABLE IF NOT EXISTS alerts (id VARCHAR(32) PRIMARY KEY, org_id VARCHAR(32) NOT NULL REFERENCES organizations(id),
       user_id VARCHAR(32) NOT NULL REFERENCES users(id), session_id VARCHAR(32) REFERENCES sessions(id), assessment_id VARCHAR(32),
       kind VARCHAR(24) NOT NULL, title VARCHAR(200) NOT NULL, body TEXT NOT NULL DEFAULT '', read_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_alerts_user_id ON alerts (user_id, created_at)",
    """CREATE TABLE IF NOT EXISTS demo_portals (id VARCHAR(32) PRIMARY KEY, org_id VARCHAR(32) NOT NULL REFERENCES organizations(id),
       username VARCHAR(80) NOT NULL UNIQUE, password_hash VARCHAR(300) NOT NULL, session_hash VARCHAR(64), session_expires TIMESTAMPTZ,
       created_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_demo_portals_org_id ON demo_portals (org_id)",
    """CREATE TABLE IF NOT EXISTS portal_events (id VARCHAR(32) PRIMARY KEY, portal_id VARCHAR(32) NOT NULL REFERENCES demo_portals(id) ON DELETE CASCADE,
       event VARCHAR(40) NOT NULL, delivery_id VARCHAR(64), signature_ok BOOLEAN NOT NULL DEFAULT false, body JSONB NOT NULL DEFAULT '{}',
       received_at TIMESTAMPTZ NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_portal_events_portal_id ON portal_events (portal_id, received_at)",
    """CREATE TABLE IF NOT EXISTS seb_launches (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32) NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
       token_hash VARCHAR(64) NOT NULL UNIQUE, config_key VARCHAR(64) NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS ix_seb_launches_session_id ON seb_launches (session_id)",
    """CREATE TABLE IF NOT EXISTS mobile_checkins (id VARCHAR(32) PRIMARY KEY, session_id VARCHAR(32) NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
       token_hash VARCHAR(64) NOT NULL UNIQUE, status VARCHAR(12) NOT NULL DEFAULT 'WAITING', id_check JSONB, photos JSONB NOT NULL DEFAULT '{}',
       device VARCHAR(200), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL, completed_at TIMESTAMPTZ)""",
    "CREATE INDEX IF NOT EXISTS ix_mobile_checkins_session_id ON mobile_checkins (session_id)",
]


def _late() -> list[str]:
    from .integrity_guard import backfill_sql   # imported lazily: the guard imports the models
    return backfill_sql()


class _Statements(list):
    """STATEMENTS plus the counter backfill, which is generated from the severity map."""
    def __iter__(self):
        yield from list.__iter__(self)
        yield from _late()

    def __len__(self):
        return list.__len__(self) + len(_late())


STATEMENTS = _Statements(STATEMENTS)
