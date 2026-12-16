from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    port: int = 8000
    harness_name: str = "verified-delivery-harness"
    harness_repo_url: str = ""
    database_url: str = "postgresql+asyncpg://harness:harness@localhost:5433/harness"
    redis_url: str = "redis://localhost:6380/0"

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
    pipeline_enabled: bool = True   # run orders in the background (off in tests that only check the front door)
    deliver_timeout_s: float = 50.0
    deliveries_dir: str = "deliveries"
    # Tickets tried on the PRACTICE copy before the build is reported complete (ids that do not exist are skipped)
    practice_tickets: str = "TK-101,TK-102,TK-103,TK-104,TK-105,TK-106,TK-107,TK-108,TK-109,TK-110"
    approval_poll_s: float = 4.0     # how often a waiting approval is looked up in team chat (0 = never)
    approval_watch_s: float = 1800.0  # stop looking after this long
    test_mode_only: bool = True
    run_budget_usd: float = 5.0
    approval_limit_usd: float = 250.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
