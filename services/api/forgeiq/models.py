"""Data model. PostgreSQL is the authoritative store for sessions, immutable
versions, scores, audit events and the token ledger."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

J = JSON().with_variant(JSONB(), "postgresql")


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


def pk():
    return mapped_column(String(32), primary_key=True, default=uid)


def fk(target: str, **kw):
    return mapped_column(String(32), ForeignKey(target), **kw)


def ts(**kw):
    return mapped_column(DateTime(timezone=True), **kw)


def enum_check(col: str, e) -> CheckConstraint:
    vals = ",".join(f"'{m.value}'" for m in e)
    return CheckConstraint(f"{col} IN ({vals})", name=f"ck_{col}_enum")


class Role(str, enum.Enum):
    ADMIN = "ADMIN"; CANDIDATE = "CANDIDATE"; EVALUATOR = "EVALUATOR"; SUPER_ADMIN = "SUPER_ADMIN"


class Stage(str, enum.Enum):
    BUILD = "BUILD"; DEBUG = "DEBUG"


class Lifecycle(str, enum.Enum):
    READY = "READY"; ACTIVE = "ACTIVE"; TRANSITIONING = "TRANSITIONING"; SUBMITTED = "SUBMITTED"
    EXPIRED = "EXPIRED"; SCORING = "SCORING"; REVIEW_REQUIRED = "REVIEW_REQUIRED"
    COMPLETED = "COMPLETED"; INTERRUPTED = "INTERRUPTED"


class Mode(str, enum.Enum):
    LIVE = "LIVE"; SYNTHETIC = "SYNTHETIC"; REPLAY = "REPLAY"; TEST = "TEST"


class DebugState(str, enum.Enum):
    NOT_REACHED = "NOT_REACHED"; ATTEMPTED = "ATTEMPTED"; UNAVAILABLE = "UNAVAILABLE"


class Origin(str, enum.Enum):
    STARTER = "STARTER"; GENERATED = "GENERATED"; MANUAL = "MANUAL"; MUTATED = "MUTATED"
    PREPARED_VARIANT = "PREPARED_VARIANT"; RESTORED = "RESTORED"


class ReqState(str, enum.Enum):
    RESERVED = "RESERVED"; STREAMING = "STREAMING"; COMPLETED = "COMPLETED"
    FAILED_PRE_PROVIDER = "FAILED_PRE_PROVIDER"; PENDING_RECONCILIATION = "PENDING_RECONCILIATION"
    REJECTED = "REJECTED"


class LedgerType(str, enum.Enum):
    RESERVE = "RESERVE"; SETTLE = "SETTLE"; RELEASE = "RELEASE"; ADJUST = "ADJUST"


class RunStatus(str, enum.Enum):
    QUEUED = "QUEUED"; RUNNING = "RUNNING"; COMPLETED = "COMPLETED"; INFRA_ERROR = "INFRA_ERROR"


class Outcome(str, enum.Enum):
    PASS = "PASS"; FAIL = "FAIL"; RUNTIME_ERROR = "RUNTIME_ERROR"; TIMEOUT = "TIMEOUT"
    OUTPUT_LIMIT = "OUTPUT_LIMIT"; INVALID_OUTPUT = "INVALID_OUTPUT"; INFRA_ERROR = "INFRA_ERROR"


class CardStatus(str, enum.Enum):
    PROVISIONAL = "PROVISIONAL"; REVIEW_REQUIRED = "REVIEW_REQUIRED"; REVIEWED = "REVIEWED"


class Organization(Base):
    """A customer company (tenant). The platform owner's own organisation has is_platform=True."""
    __tablename__ = "organizations"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE", server_default="ACTIVE")       # ACTIVE | SUSPENDED
    is_platform: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_email: Mapped[str | None] = mapped_column(String(200))
    billing_address: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(String(20))
    plan: Mapped[dict] = mapped_column(J, default=dict, server_default="{}")
    # Option 1, the company's own AI account: base_url, model, eval_model, key_sealed (AES-GCM), key_hint, verified_at, check
    ai_settings: Mapped[dict] = mapped_column(J, default=dict, server_default="{}")
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = ts(default=now)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (enum_check("role", Role),)
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16))
    password_hash: Mapped[str | None] = mapped_column(String(300))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = ts()
    created_at: Mapped[datetime] = ts(default=now)


class JoinToken(Base):
    __tablename__ = "join_tokens"
    id: Mapped[str] = pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    session_id: Mapped[str] = fk("sessions.id", index=True)
    expires_at: Mapped[datetime] = ts()
    used_at: Mapped[datetime | None] = ts()


class Challenge(Base):  # noqa: D101
    __tablename__ = "challenges"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")   # HexaIQ library problem, usable by every company
    created_at: Mapped[datetime] = ts(default=now)
    versions: Mapped[list["ChallengeVersion"]] = relationship(back_populates="challenge", order_by="ChallengeVersion.version")
    role: Mapped[str | None] = mapped_column(String(60))      # question bank: e.g. Backend, Data, Full-stack
    level: Mapped[str | None] = mapped_column(String(20))     # question bank: junior | mid | senior


class ChallengeVersion(Base):
    __tablename__ = "challenge_versions"
    __table_args__ = (UniqueConstraint("challenge_id", "version"),
                      CheckConstraint("status IN ('DRAFT','PUBLISHED')", name="ck_cv_status"))
    id: Mapped[str] = pk()
    challenge_id: Mapped[str] = fk("challenges.id", index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")
    statement_md: Mapped[str] = mapped_column(Text)
    contract: Mapped[dict] = mapped_column(J, default=dict)
    starter_code: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(20), default="python")
    rubric: Mapped[dict] = mapped_column(J, default=dict)
    rubric_version: Mapped[str] = mapped_column(String(40), default="forgeiq-rubric-1")
    time_limit_s: Mapped[int] = mapped_column(Integer, default=2700)
    token_budget: Mapped[int] = mapped_column(Integer, default=15000)
    warn_thresholds: Mapped[list] = mapped_column(J, default=lambda: [0.7, 0.9])
    ai_policy: Mapped[dict] = mapped_column(J, default=dict)
    debug_policy: Mapped[dict] = mapped_column(J, default=dict)
    validation_report: Mapped[dict | None] = mapped_column(J)
    published_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = ts(default=now)
    challenge: Mapped[Challenge] = relationship(back_populates="versions")
    tests: Mapped[list["TestCase"]] = relationship(order_by="TestCase.ordinal", cascade="all, delete-orphan")
    bug_recipes: Mapped[list["BugRecipe"]] = relationship(order_by="BugRecipe.ordinal", cascade="all, delete-orphan")
    reference: Mapped["ReferenceSolution | None"] = relationship(uselist=False, cascade="all, delete-orphan")


class TestCase(Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("challenge_version_id", "suite", "key"),
                      CheckConstraint("weight > 0", name="ck_tc_weight"),
                      CheckConstraint("suite IN ('BUILD','DEBUG')", name="ck_tc_suite"),
                      CheckConstraint("visibility IN ('PUBLIC','HIDDEN')", name="ck_tc_vis"))
    id: Mapped[str] = pk()
    challenge_version_id: Mapped[str] = fk("challenge_versions.id", index=True)
    suite: Mapped[str] = mapped_column(String(8))
    visibility: Mapped[str] = mapped_column(String(8))
    key: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(200))
    input: Mapped[dict] = mapped_column(J)
    expected: Mapped[dict] = mapped_column(J)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    tags: Mapped[list] = mapped_column(J, default=list)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)


class ReferenceSolution(Base):
    __tablename__ = "reference_solutions"
    id: Mapped[str] = pk()
    challenge_version_id: Mapped[str] = fk("challenge_versions.id", unique=True)
    code: Mapped[str] = mapped_column(Text)


class BugRecipe(Base):
    __tablename__ = "bug_recipes"
    id: Mapped[str] = pk()
    challenge_version_id: Mapped[str] = fk("challenge_versions.id", index=True)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    operator: Mapped[str] = mapped_column(String(40))  # cmp_swap | prepared_variant
    params: Mapped[dict] = mapped_column(J, default=dict)
    description_private: Mapped[str] = mapped_column(Text, default="")
    variant_code: Mapped[str | None] = mapped_column(Text)


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    challenge_version_id: Mapped[str] = fk("challenge_versions.id", index=True)
    title: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str] = mapped_column(String(40))
    model_id: Mapped[str] = mapped_column(String(100))
    mode: Mapped[str] = mapped_column(String(12))
    token_budget: Mapped[int] = mapped_column(Integer)
    time_limit_s: Mapped[int] = mapped_column(Integer)
    warn_thresholds: Mapped[list] = mapped_column(J)
    retention_days: Mapped[int] = mapped_column(Integer, default=90)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    pass_mark: Mapped[float] = mapped_column(Float, default=60.0, server_default="60")
    difficulty: Mapped[str | None] = mapped_column(String(20))
    skill_tags: Mapped[list] = mapped_column(J, default=list, server_default="[]")
    proctoring: Mapped[dict] = mapped_column(J, default=dict, server_default="{}")
    deadline_at: Mapped[datetime | None] = ts()
    invite_valid_hours: Mapped[int] = mapped_column(Integer, default=72, server_default="72")
    archived_at: Mapped[datetime | None] = ts()
    prompt_limit: Mapped[int] = mapped_column(Integer, default=50, server_default="50")
    token_target: Mapped[int | None] = mapped_column(Integer)   # ADVISORY only: never blocks, never scores
    languages: Mapped[list] = mapped_column(J, default=lambda: ["python"], server_default='["python"]')
    # Several problems in one sitting (problem 1 = challenge_version_id). None = a single-problem assessment.
    problem_version_ids: Mapped[list | None] = mapped_column(J)
    # Admin-chosen scoring: {"weights": {component: points}, "anchors": {dimension: description}}. None = defaults.
    scoring: Mapped[dict | None] = mapped_column(J)
    created_by: Mapped[str | None] = fk("users.id")
    created_at: Mapped[datetime] = ts(default=now)


class Session(Base):
    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("assessment_id", "candidate_id", "attempt", "problem_index", name="uq_sessions_attempt_problem"),
                      enum_check("stage", Stage), enum_check("status", Lifecycle), enum_check("mode", Mode))
    id: Mapped[str] = pk()
    assessment_id: Mapped[str] = fk("assessments.id", index=True)
    candidate_id: Mapped[str] = fk("users.id", index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1, server_default="1")   # 1, 2, … when the same person is invited again
    # Multi-problem assessments: one session per problem, linked by group_id and sharing one timer.
    group_id: Mapped[str | None] = mapped_column(String(32), index=True)
    problem_index: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    problem_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    scoring: Mapped[dict | None] = mapped_column(J)     # the assessment's scoring, fixed when the attempt is created
    decision: Mapped[str | None] = mapped_column(String(16))   # hiring outcome set by the company: SHORTLISTED | HIRED | REJECTED | ON_HOLD
    decided_at: Mapped[datetime | None] = ts()
    challenge_version_id: Mapped[str] = fk("challenge_versions.id")
    stage: Mapped[str] = mapped_column(String(8), default=Stage.BUILD.value)
    status: Mapped[str] = mapped_column(String(20), default=Lifecycle.READY.value)
    mode: Mapped[str] = mapped_column(String(12))
    provider: Mapped[str] = mapped_column(String(40))
    model_id: Mapped[str] = mapped_column(String(100))
    runtime_snapshot: Mapped[dict] = mapped_column(J, default=dict)
    token_budget: Mapped[int] = mapped_column(Integer)
    warn_thresholds: Mapped[list] = mapped_column(J)
    time_limit_s: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = ts()
    deadline_at: Mapped[datetime | None] = ts()
    submitted_at: Mapped[datetime | None] = ts()
    current_snapshot_id: Mapped[str | None] = mapped_column(String(32))
    build_frozen_snapshot_id: Mapped[str | None] = mapped_column(String(32))
    final_snapshot_id: Mapped[str | None] = mapped_column(String(32))
    build_passed_at: Mapped[datetime | None] = ts()
    debug_state: Mapped[str] = mapped_column(String(16), default=DebugState.NOT_REACHED.value)
    code_revision: Mapped[int] = mapped_column(Integer, default=0)
    event_seq: Mapped[int] = mapped_column(Integer, default=0)
    ai_blocked_reason: Mapped[str | None] = mapped_column(String(200))
    reflection: Mapped[dict | None] = mapped_column(J)
    interruption_note: Mapped[str | None] = mapped_column(Text)
    proctoring: Mapped[dict] = mapped_column(J, default=dict, server_default="{}")
    consent_at: Mapped[datetime | None] = ts()
    prompt_limit: Mapped[int] = mapped_column(Integer, default=50, server_default="50")
    token_target: Mapped[int | None] = mapped_column(Integer)   # ADVISORY only: never blocks, never scores
    language: Mapped[str] = mapped_column(String(20), default="python", server_default="python")
    identity_name: Mapped[str | None] = mapped_column(String(200))
    identity_photo: Mapped[str | None] = mapped_column(Text)  # small JPEG data URL captured with consent, or "obj:<key>" in the store; staff-only
    identity_embedding: Mapped[str | None] = mapped_column(Text)   # 128-D face descriptor, AES-256-GCM sealed; never returned by any API
    identity_liveness: Mapped[dict | None] = mapped_column(J)      # which liveness challenges were passed at enrolment
    last_identity_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    id_check: Mapped[dict | None] = mapped_column(J)          # government ID check result (idcheck.py); never the full ID number
    id_image: Mapped[str | None] = mapped_column(Text)         # masked ID photo: "obj:<key>" or an inline data URL
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # last monitoring report from the page
    # Pre-aggregated integrity counters, updated in the same transaction as each signal (reports never scan the log)
    integrity_high: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    integrity_medium: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    integrity_low: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_signal_type: Mapped[str | None] = mapped_column(String(40))
    last_signal_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    integrity_review: Mapped[str | None] = mapped_column(String(12))   # reviewed / dismissed / escalated (latest staff action)
    created_at: Mapped[datetime] = ts(default=now)


class EmailTemplate(Base):
    __tablename__ = "email_templates"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    name: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    support_contact: Mapped[str] = mapped_column(String(200), default="")
    footer: Mapped[str] = mapped_column(Text, default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = ts(default=now)


class Invitation(Base):
    """Delivery log. status is SENT only when the provider accepted the message."""
    __tablename__ = "invitations"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    assessment_id: Mapped[str] = fk("assessments.id", index=True)
    email: Mapped[str] = mapped_column(String(200))
    candidate_name: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20))  # NOT_SENT | SENT | FAILED | NOT_CONFIGURED
    provider: Mapped[str | None] = mapped_column(String(40))
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = ts(default=now)


class PromptMessage(Base):
    __tablename__ = "prompt_messages"
    __table_args__ = (UniqueConstraint("session_id", "ordinal"),)
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(12))  # candidate | assistant
    kind: Mapped[str] = mapped_column(String(8), default="SENT")  # SENT | DRAFT
    stage: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    code_artifact: Mapped[str | None] = mapped_column(Text)
    model_request_id: Mapped[str | None] = mapped_column(String(32))
    parent_id: Mapped[str | None] = mapped_column(String(32))
    evidence: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class CodeSnapshot(Base):
    __tablename__ = "code_snapshots"
    __table_args__ = (UniqueConstraint("session_id", "revision"), enum_check("origin", Origin))
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    revision: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    parent_id: Mapped[str | None] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(20))
    stage: Mapped[str] = mapped_column(String(8))
    source_message_id: Mapped[str | None] = mapped_column(String(32))
    restored_from_id: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = ts(default=now)


class ContextSnapshot(Base):
    __tablename__ = "context_snapshots"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    code_sha: Mapped[str] = mapped_column(String(64))
    packer_version: Mapped[str] = mapped_column(String(40))
    retained_message_ids: Mapped[list] = mapped_column(J)
    omitted_message_ids: Mapped[list] = mapped_column(J)
    compact_state: Mapped[dict] = mapped_column(J)
    public_evidence: Mapped[dict] = mapped_column(J)
    counting_method: Mapped[str] = mapped_column(String(60))
    full_history_estimate: Mapped[int] = mapped_column(Integer)
    optimized_estimate: Mapped[int] = mapped_column(Integer)
    outbound: Mapped[dict] = mapped_column(J)
    outbound_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = ts(default=now)


class ModelRequest(Base):
    __tablename__ = "model_requests"
    __table_args__ = (UniqueConstraint("session_id", "idempotency_key"), enum_check("state", ReqState))
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    idempotency_key: Mapped[str] = mapped_column(String(80))
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    response_mode: Mapped[str | None] = mapped_column(String(20))     # FULL_REPLACEMENT | PATCH
    purpose: Mapped[str] = mapped_column(String(20), default="WORKSPACE")
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    settings: Mapped[dict] = mapped_column(J, default=dict)
    state: Mapped[str] = mapped_column(String(24))
    provider_request_id: Mapped[str | None] = mapped_column(String(100))
    context_snapshot_id: Mapped[str | None] = mapped_column(String(32))
    candidate_message_id: Mapped[str | None] = mapped_column(String(32))
    assistant_message_id: Mapped[str | None] = mapped_column(String(32))
    input_estimate: Mapped[int] = mapped_column(Integer, default=0)
    max_output: Mapped[int] = mapped_column(Integer, default=0)
    reserved_tokens: Mapped[int] = mapped_column(Integer, default=0)
    provisional_output: Mapped[int] = mapped_column(Integer, default=0)
    raw_usage: Mapped[dict | None] = mapped_column(J)
    processed_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_source: Mapped[str | None] = mapped_column(String(30))
    error: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = ts(default=now)
    completed_at: Mapped[datetime | None] = ts()


class TokenLedger(Base):
    """Append-only. Balances are always derived by summing this table."""
    __tablename__ = "token_ledger"
    __table_args__ = (
        enum_check("entry_type", LedgerType),
        Index("uq_ledger_once_per_request", "model_request_id", "entry_type", unique=True,
              postgresql_where=text("entry_type <> 'ADJUST'")),
    )
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    model_request_id: Mapped[str | None] = fk("model_requests.id")
    entry_type: Mapped[str] = mapped_column(String(10))
    purpose: Mapped[str] = mapped_column(String(20))
    reserved_delta: Mapped[int] = mapped_column(Integer, default=0)
    consumed_delta: Mapped[int] = mapped_column(Integer, default=0)
    raw_usage: Mapped[dict | None] = mapped_column(J)
    uncached_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    processed_tokens: Mapped[int] = mapped_column(Integer, default=0)
    usage_source: Mapped[str] = mapped_column(String(30), default="n/a")
    pricing_version: Mapped[str | None] = mapped_column(String(60))
    estimated_cost: Mapped[float | None] = mapped_column(Float)
    reconciliation_status: Mapped[str] = mapped_column(String(24), default="n/a")
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts(default=now)


class OrgSettings(Base):
    """Editable administrator assumptions (cost model, pricing profiles). Planning data, never measured usage."""
    __tablename__ = "org_settings"
    org_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    data: Mapped[dict] = mapped_column(J, default=dict)
    updated_at: Mapped[datetime] = ts(default=now)


class PricingVersion(Base):
    __tablename__ = "pricing_versions"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    currency: Mapped[str] = mapped_column(String(8))
    effective_date: Mapped[str] = mapped_column(String(10))
    input_per_mtok: Mapped[float] = mapped_column(Float)
    output_per_mtok: Mapped[float] = mapped_column(Float)
    cache_read_per_mtok: Mapped[float] = mapped_column(Float)
    cache_write_per_mtok: Mapped[float] = mapped_column(Float)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")


class ExecutionRun(Base):
    __tablename__ = "execution_runs"
    __table_args__ = (enum_check("status", RunStatus),
                      Index("uq_one_final_run", "session_id", unique=True, postgresql_where=text("kind = 'FINAL'")))
    id: Mapped[str] = pk()
    session_id: Mapped[str | None] = fk("sessions.id", index=True)
    snapshot_id: Mapped[str | None] = mapped_column(String(32))
    code_sha: Mapped[str] = mapped_column(String(64))
    challenge_version_id: Mapped[str] = fk("challenge_versions.id")
    suite: Mapped[str] = mapped_column(String(8))
    kind: Mapped[str] = mapped_column(String(12))  # PUBLIC | CHECK | FINAL | VALIDATION
    stage: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12), default=RunStatus.QUEUED.value)
    passed_weight: Mapped[float | None] = mapped_column(Float)
    total_weight: Mapped[float | None] = mapped_column(Float)
    passed_count: Mapped[int | None] = mapped_column(Integer)
    total_count: Mapped[int | None] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    infra_error: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=now)
    completed_at: Mapped[datetime | None] = ts()
    results: Mapped[list["TestResult"]] = relationship(cascade="all, delete-orphan")


class TestResult(Base):
    __tablename__ = "test_results"
    __table_args__ = (UniqueConstraint("run_id", "test_case_id"), enum_check("outcome", Outcome))
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("execution_runs.id", index=True)
    test_case_id: Mapped[str] = fk("test_cases.id")
    outcome: Mapped[str] = mapped_column(String(16))
    actual: Mapped[dict | None] = mapped_column(J)      # private for hidden tests
    stdout: Mapped[str] = mapped_column(Text, default="")  # private for hidden tests
    stderr: Mapped[str] = mapped_column(Text, default="")  # private for hidden tests
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class MutationEvent(Base):
    __tablename__ = "mutation_events"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", unique=True)
    seed: Mapped[int] = mapped_column(Integer)
    operator: Mapped[str] = mapped_column(String(40))
    recipe: Mapped[dict] = mapped_column(J)
    source_sha: Mapped[str] = mapped_column(String(64))
    mutated_sha: Mapped[str] = mapped_column(String(64))
    private_diff: Mapped[str] = mapped_column(Text)
    clean_validation: Mapped[dict] = mapped_column(J)
    mutated_validation: Mapped[dict] = mapped_column(J)
    fallback_type: Mapped[str] = mapped_column(String(24), default="NONE")
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    public_failing_key: Mapped[str | None] = mapped_column(String(12))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = ts(default=now)


class Scorecard(Base):
    __tablename__ = "scorecards"
    __table_args__ = (UniqueConstraint("session_id", "version"), enum_check("status", CardStatus),
                      CheckConstraint("total >= 0 AND total <= 100", name="ck_total_bounds"),
                      Index("uq_one_current_scorecard", "session_id", unique=True, postgresql_where=text("is_current")))
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    total: Mapped[float] = mapped_column(Float)
    rubric_version: Mapped[str] = mapped_column(String(40))
    evaluator_meta: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)
    criteria: Mapped[list["ScoreCriterion"]] = relationship(cascade="all, delete-orphan", order_by="ScoreCriterion.ordinal")


class ScoreCriterion(Base):
    __tablename__ = "score_criteria"
    __table_args__ = (CheckConstraint("points >= 0 AND points <= max_points", name="ck_points_bounds"),)
    id: Mapped[str] = pk()
    scorecard_id: Mapped[str] = fk("scorecards.id", index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    component: Mapped[str] = mapped_column(String(24))
    dimension: Mapped[str] = mapped_column(String(120))
    points: Mapped[float] = mapped_column(Float)
    max_points: Mapped[float] = mapped_column(Float)
    original_points: Mapped[float | None] = mapped_column(Float)
    rationale: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(J, default=list)  # [{type,id,excerpt,label}]
    state_label: Mapped[str] = mapped_column(String(40), default="")
    source: Mapped[str] = mapped_column(String(40), default="deterministic")
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)


class ReviewAction(Base):
    __tablename__ = "review_actions"
    id: Mapped[str] = pk()
    scorecard_id: Mapped[str] = fk("scorecards.id", index=True)
    session_id: Mapped[str] = fk("sessions.id", index=True)
    reviewer_id: Mapped[str] = fk("users.id")
    action: Mapped[str] = mapped_column(String(12))  # CONFIRM | OVERRIDE | COMMENT
    component: Mapped[str | None] = mapped_column(String(24))
    dimension: Mapped[str | None] = mapped_column(String(120))
    old_points: Mapped[float | None] = mapped_column(Float)
    new_points: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = ts(default=now)


class IntegrityEvent(Base):
    __tablename__ = "integrity_events"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    type: Mapped[str] = mapped_column(String(40))
    meta: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class IntegrityReview(Base):
    """A staff decision on an attempt's integrity signals, kept as history (the latest is mirrored on the session)."""
    __tablename__ = "integrity_reviews"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    user_id: Mapped[str] = fk("users.id")
    action: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts(default=now)


class SignalLabel(Base):
    """A reviewer's verdict on one detected signal: was it right? Feeds the detection-accuracy report."""
    __tablename__ = "signal_labels"
    __table_args__ = (UniqueConstraint("event_id", "user_id"),)
    id: Mapped[str] = pk()
    event_id: Mapped[str] = fk("integrity_events.id", index=True)
    session_id: Mapped[str] = fk("sessions.id", index=True)
    user_id: Mapped[str] = fk("users.id")
    verdict: Mapped[str] = mapped_column(String(12))   # correct | false_alarm
    created_at: Mapped[datetime] = ts(default=now)


class BlindGrade(Base):
    """A human score for an attempt's prompts, given without seeing the AI's score (scoring-agreement study)."""
    __tablename__ = "blind_grades"
    __table_args__ = (UniqueConstraint("session_id", "user_id"),)
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    user_id: Mapped[str] = fk("users.id")
    scores: Mapped[dict] = mapped_column(J, default=dict)   # {dimension: points}
    created_at: Mapped[datetime] = ts(default=now)


class WorkSlot(Base):
    """One running sandbox run or AI generation (admission control in slots.py, when Redis is not configured)."""
    __tablename__ = "work_slots"
    __table_args__ = (Index("ix_work_slots_kind", "kind", "expires_at"),)
    holder: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[datetime] = ts()


class ProctorSnapshot(Base):
    """One still camera frame kept as review evidence (periodic, or when a possible issue was detected)."""
    __tablename__ = "proctor_snapshots"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    kind: Mapped[str] = mapped_column(String(16))            # periodic | event
    event_type: Mapped[str | None] = mapped_column(String(40))
    image: Mapped[str | None] = mapped_column(Text, nullable=True)   # legacy: data:image/jpeg;base64,... (no object store)
    object_key: Mapped[str | None] = mapped_column(String(200), nullable=True)   # private bucket key
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)        # tamper evidence for the stored bytes
    meta: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class SessionEvent(Base):
    __tablename__ = "session_events"
    __table_args__ = (UniqueConstraint("session_id", "seq"),)
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class EmailOptOut(Base):
    """A person who asked not to receive assessment invitation emails. Only a hash of the address is kept."""
    __tablename__ = "email_optouts"
    email_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = ts(default=now)


class RateBucket(Base):
    """PostgreSQL-backed fixed-window rate limiter (authoritative even if Redis restarts)."""
    __tablename__ = "rate_buckets"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window_start: Mapped[int] = mapped_column(Integer, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class Invoice(Base):
    """A monthly bill for one company. Lines, totals and the plan are frozen when the invoice is generated."""
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("number"),)
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    number: Mapped[str] = mapped_column(String(40))
    period: Mapped[str] = mapped_column(String(7))                       # YYYY-MM
    status: Mapped[str] = mapped_column(String(10), default="DRAFT")     # DRAFT | ISSUED | PAID | VOID
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    plan: Mapped[dict] = mapped_column(J, default=dict)
    usage: Mapped[dict] = mapped_column(J, default=dict)
    lines: Mapped[list] = mapped_column(J, default=list)
    subtotal: Mapped[float] = mapped_column(Float, default=0.0)
    tax: Mapped[float] = mapped_column(Float, default=0.0)
    total: Mapped[float] = mapped_column(Float, default=0.0)
    created_by: Mapped[str | None] = fk("users.id")
    created_at: Mapped[datetime] = ts(default=now)
    issued_at: Mapped[datetime | None] = ts()
    due_at: Mapped[datetime | None] = ts()
    paid_at: Mapped[datetime | None] = ts()
    payment_ref: Mapped[str | None] = mapped_column(String(120))


class AuditEvent(Base):
    """Who did what in a company's HexaIQ: staff sign-ins and every change they make. Request bodies are never stored."""
    __tablename__ = "audit_events"
    id: Mapped[str] = pk()
    org_id: Mapped[str | None] = mapped_column(String(32), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(32))
    actor_email: Mapped[str | None] = mapped_column(String(200))
    actor_role: Mapped[str | None] = mapped_column(String(20))
    action: Mapped[str] = mapped_column(String(120))
    target: Mapped[dict] = mapped_column(J, default=dict)
    status_code: Mapped[int] = mapped_column(Integer, default=200)
    ip_hash: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = ts(default=now)


class DataRequest(Base):
    """A candidate's request to receive or erase their data, and what was done. The address is kept masked and hashed."""
    __tablename__ = "data_requests"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    email_masked: Mapped[str] = mapped_column(String(200))
    email_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(10))              # EXPORT | ERASE
    status: Mapped[str] = mapped_column(String(12), default="DONE")
    result: Mapped[dict] = mapped_column(J, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    handled_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = ts(default=now)


class WebhookDelivery(Base):
    """One attempt to deliver an event to a company's webhook, with the true outcome."""
    __tablename__ = "webhook_deliveries"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    event: Mapped[str] = mapped_column(String(60))
    url: Mapped[str] = mapped_column(String(500))
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    status_code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)
    attempts: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    next_attempt_at: Mapped[datetime | None] = ts()       # set while a failed delivery is waiting for its next retry
    last_attempt_at: Mapped[datetime | None] = ts()


class ShareLink(Base):
    """A read-only link to one candidate's scorecard, for people outside HexaIQ (for example in an ATS)."""
    __tablename__ = "share_links"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = mapped_column(String(32), index=True)
    session_id: Mapped[str] = fk("sessions.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = ts()
    revoked_at: Mapped[datetime | None] = ts()
    created_by: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = ts(default=now)


class StatusProbe(Base):
    """One health check of every component, used for the public status page and uptime figures."""
    __tablename__ = "status_probes"
    id: Mapped[str] = pk()
    ok: Mapped[bool] = mapped_column(Boolean)
    components: Mapped[dict] = mapped_column(J, default=dict)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = ts(default=now, index=True)


class Lead(Base):
    """A message from the contact form: a sales enquiry, support request, partnership or privacy request.
    The platform owner works each one through a simple pipeline; a won sales enquiry becomes a company account."""
    __tablename__ = "leads"
    id: Mapped[str] = pk()
    ref: Mapped[str] = mapped_column(String(16), unique=True)          # shown to the person, e.g. HXQ-7K3Q9P
    kind: Mapped[str] = mapped_column(String(12))                       # SALES | SUPPORT | PARTNERSHIP | PRIVACY
    status: Mapped[str] = mapped_column(String(16), default="NEW")      # NEW | CONTACTED | DEMO | PILOT | WON | LOST | RESOLVED
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))
    team_size: Mapped[str | None] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    org_id: Mapped[str | None] = mapped_column(String(32), index=True)  # the customer it came from, or the company it became
    user_id: Mapped[str | None] = mapped_column(String(32))
    notes: Mapped[list] = mapped_column(J, default=list)
    created_at: Mapped[datetime] = ts(default=now)
    updated_at: Mapped[datetime] = ts(default=now)


class LiveCall(Base):
    """A live check: the proctor joins the candidate's camera, microphone and screen (peer-to-peer WebRTC)."""
    __tablename__ = "live_calls"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    admin_id: Mapped[str] = fk("users.id")
    status: Mapped[str] = mapped_column(String(12), default="REQUESTED")   # REQUESTED | ACTIVE | ENDED
    signal_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    ended_at: Mapped[datetime | None] = ts(nullable=True)


class LiveSignal(Base):
    """Connection set-up messages (offer, answer, network candidates) and short proctor messages, in order."""
    __tablename__ = "live_signals"
    id: Mapped[str] = pk()
    call_id: Mapped[str] = fk("live_calls.id", index=True)
    seq: Mapped[int] = mapped_column(Integer)
    sender: Mapped[str] = mapped_column(String(10))      # admin | candidate
    kind: Mapped[str] = mapped_column(String(12))
    payload: Mapped[dict] = mapped_column(J, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class Alert(Base):
    """An in-app notice for one staff member (for example: a candidate's risk turned high)."""
    __tablename__ = "alerts"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id")
    user_id: Mapped[str] = fk("users.id", index=True)
    session_id: Mapped[str | None] = fk("sessions.id", nullable=True)
    assessment_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    read_at: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)


class DemoPortal(Base):
    """A sample "HR system" that receives a company's webhook events, so the integration can be tried end to end."""
    __tablename__ = "demo_portals"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organizations.id", index=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    session_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)   # the portal's own sign-in (not a HexaIQ login)
    session_expires: Mapped[datetime | None] = ts(nullable=True)
    created_at: Mapped[datetime] = ts(default=now)


class PortalEvent(Base):
    __tablename__ = "portal_events"
    id: Mapped[str] = pk()
    portal_id: Mapped[str] = fk("demo_portals.id", index=True)
    event: Mapped[str] = mapped_column(String(40))
    delivery_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signature_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[dict] = mapped_column(J, default=dict)
    received_at: Mapped[datetime] = ts(default=now)


class SebLaunch(Base):
    """A Safe Exam Browser file made for one attempt: its start page signs the candidate in inside SEB (the invitation
    link only works once, in the normal browser), and its Config Key is accepted for that attempt."""
    __tablename__ = "seb_launches"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    config_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = ts(default=now)
    expires_at: Mapped[datetime] = ts()


class MobileCheckin(Base):
    """Phone check-in before an attempt: the candidate scans a QR code and their phone takes the ID photo and a
    room scan (four sides and the desk). The phone needs no login: the link carries a one-attempt token."""
    __tablename__ = "mobile_checkins"
    id: Mapped[str] = pk()
    session_id: Mapped[str] = fk("sessions.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="WAITING")   # WAITING | OPENED | DONE
    id_check: Mapped[dict | None] = mapped_column(J, nullable=True)     # the same masked result the laptop ID check makes
    photos: Mapped[dict] = mapped_column(J, default=dict)              # kind -> {snapshot_id, people, devices, ok}
    device: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = ts(default=now)
    expires_at: Mapped[datetime] = ts()
    completed_at: Mapped[datetime | None] = ts(nullable=True)
