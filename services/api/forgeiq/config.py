import os
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://forgeiq:forgeiq_dev@127.0.0.1:5433/forgeiq"
    redis_url: str = "redis://127.0.0.1:6380/0"
    app_secret: str = ""
    public_url: str = "http://localhost:3000"
    allowed_origins: str = "http://localhost:3000"
    cookie_secure: bool = False
    demo_mode: bool = False

    # AI provider. ai_mode: "live" (Anthropic API) or "replay" (scripted, visibly labelled).
    ai_mode: str = "live"
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    ai_max_output_tokens: int = 1500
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
    setup_token: str = ""          # enables POST /api/setup (one-time schema + seed on hosted deployments)
    tasks_eager: bool = False
    check_quota: int = 20
    public_run_quota: int = 60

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
