import os
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://forgeiq:forgeiq_dev@127.0.0.1:5433/forgeiq"
    # Per-process pool on a long-running server. Keep workers x (db_pool_size + db_max_overflow) below Postgres
    # max_connections; when the pool is full a request waits up to db_pool_timeout_s instead of failing.
    db_pool_size: int = 8
    db_max_overflow: int = 8
    db_pool_timeout_s: int = 30
    # Proctoring stills: "" keeps them in the database (legacy), "s3" uses any S3-compatible private bucket
    # (Cloudflare R2, Backblaze B2, MinIO, Supabase Storage), "local" a directory (development only).
    object_store: str = ""
    s3_endpoint: str = ""        # e.g. https://<account>.r2.cloudflarestorage.com
    s3_bucket: str = ""
    s3_region: str = "auto"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    local_store_dir: str = "/tmp/forgeiq-objects"
    signed_url_ttl_s: int = 300  # reviewers' image links expire after five minutes
    # Face matching (128-D descriptors, Euclidean distance). Measured on our crops: same person 0.12-0.26, others 0.61-0.75;
    # a mismatch is review evidence only, so the threshold favours few false alarms.
    face_match_threshold: float = 0.5
    # Admission control (slots.py): concurrent sandbox runs and AI generations across the platform. Further jobs wait
    # their turn. Upstash Redis is used when the Marketplace integration has set its REST variables.
    # Live-update streams end cleanly before the hosting limit (Vercel: 300 s); browsers reconnect and resume
    # from the last event id, so nothing is lost. 0 = no limit (long-running servers).
    stream_max_s: int = 270
    aadhaar_qr_cert_pem: str = ""         # UIDAI's public certificate (PEM) for verifying Aadhaar Secure QR signatures
    cron_secret: str = ""                  # bearer token for scheduled jobs (/api/cron/*); Vercel Cron sends it automatically
    max_concurrent_sandboxes: int = 300
    max_concurrent_ai: int = 150
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    face_recheck_s: int = 600     # re-verify every 10 minutes (and when a face comes back into view)
    redis_url: str = "redis://127.0.0.1:6380/0"
    app_secret: str = ""
    key_encryption_secret: str = ""   # seals companies' own AI keys (option 1); falls back to app_secret
    public_url: str = "http://localhost:3000"
    allowed_origins: str = "http://localhost:3000"
    cookie_secure: bool = False
    demo_mode: bool = False

    # ai_mode: "live" (real provider; needs credentials + a passing connection check), "replay" (authored
    # deterministic responses, visibly labelled) or "test" (failure/usage fixtures; refused on hosted deployments).
    ai_mode: str = "live"
    ai_provider: str = "aicredits"            # "aicredits" (OpenAI-compatible gateway) or "anthropic"
    aicredits_api_key: str = ""
    aicredits_base_url: str = "https://api.aicredits.in/v1"
    aicredits_model: str = ""                 # candidate assistant, e.g. anthropic/claude-haiku-5.5 (explicit provider/model form)
    aicredits_eval_model: str = ""            # prompt-quality evaluator, e.g. openai/gpt-6-luna; empty = same model as the assistant
    ai_prompt_caching: bool = False           # sends the documented `cache: true` option; UNVERIFIED until a live check
    ai_stream_usage: bool = True              # ask for usage in the final stream chunk (OpenAI convention; unverified here)
    enable_javascript: bool = True
    toolchain_region: str = "iad1"         # region where the toolchain snapshot is stored
    sandbox_vcpus: int = 1                 # Python / JavaScript runs: 1 vCPU (2 GB) is enough and halves memory billing
    sandbox_vcpus_compiled: int = 2        # compiled languages: compilers benefit from a second core
    sandbox_egress: str = "deny-all"       # microVM-level network policy; "" leaves the Vercel default
    toolchain_snapshot_id: str = ""        # Vercel Sandbox snapshot with gcc, g++, javac, .NET 8, Go and their JSON libraries            # JavaScript uses the deterministic JS comparison mutation (no substitute exercise)
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    ai_max_output_tokens: int = 4000   # room for a complete C/C#/Java solution; only tokens actually produced are billed
    ai_timeout_s: int = 90
    token_estimate_margin: float = 0.10

    # Isolated runner. runner_kind: "forge" (services/runner) or "judge0".
    runner_kind: str = "forge"
    runner_url: str = ""
    runner_auth_token: str = ""
    judge0_language_id: int = 0

    # Email (Resend HTTP API). Without both values invitations are logged as NOT_CONFIGURED, never as sent.
    # Option A: SMTP (e.g. Gmail with an App Password). Option B: Resend HTTP API.
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    resend_api_key: str = ""
    email_from: str = ""
    company_name: str = "Hexaware Technologies"
    # Staff sign-in with Google or Microsoft (OpenID Connect). A provider appears only when its client id and secret are set.
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "organizations"
    sales_email: str = ""          # new sales and partnership enquiries are emailed here (when email is configured)
    support_email: str = ""        # new support and privacy requests are emailed here
    setup_token: str = ""          # enables POST /api/setup (one-time schema + seed on hosted deployments)
    tasks_eager: bool = False
    check_quota: int = 20
    public_run_quota: int = 60

    seed_admin_email: str = "admin@forgeiq.demo"
    seed_candidate_email: str = "candidate@forgeiq.demo"
    seed_evaluator_email: str = "evaluator@forgeiq.demo"
    enable_evaluator_role: bool = False       # HexaIQ has no evaluator persona; results are an administrator section
    seed_admin_password: str = ""
    seed_candidate_password: str = ""
    seed_evaluator_password: str = ""


def _normalise_pg(url: str) -> str:
    """Accept provider-style URLs (postgres://...?sslmode=require&supa=...) and keep only libpq-safe options."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k in ("sslmode", "connect_timeout")])
    return urlunsplit(("postgresql+psycopg", parts.netloc, parts.path, query, ""))


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if "DATABASE_URL" not in os.environ and not os.path.exists(".env"):
        hosted = os.environ.get("POSTGRES_URL") or os.environ.get("POSTGRES_URL_NON_POOLING")
        if hosted:  # e.g. the Vercel Supabase integration
            s.database_url = _normalise_pg(hosted)
    return s


def serverless() -> bool:
    return bool(os.environ.get("VERCEL"))
