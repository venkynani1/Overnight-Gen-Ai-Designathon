from functools import lru_cache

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

    tasks_eager: bool = False
    check_quota: int = 20
    public_run_quota: int = 60

    seed_admin_password: str = ""
    seed_candidate_password: str = ""
    seed_evaluator_password: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
