from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    port: int = 8000
    harness_name: str = "verified-delivery-harness"
    harness_repo_url: str = ""
    database_url: str = "postgresql+asyncpg://harness:harness@localhost:5432/harness"
    redis_url: str = "redis://localhost:6379/0"

    simhours_signing_secret: str = ""  # whsec_..., HTTPS transport only
    simhours_relay_key: str = ""  # swrelay.v1..., Relay transport only
    simhours_relay_url: str = ""
    gemini_api_key: str = ""
    coding_harness: str = "gemini-cli"
    coding_model: str = "gemini-2.5-pro"
    anthropic_api_key: str = ""
    github_org_or_user: str = ""
    github_app_id: str = ""
    github_installation_id: str = ""
    github_private_key_path: str = ""
    public_base_url: str = ""  # our public https address, used in release records

    # Guardrails: defaults are the safe side.
    test_mode_only: bool = True
    run_budget_usd: float = 5.0
    approval_limit_usd: float = 250.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
