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
    coding_harness: str = "stage-loop"   # our own loop of stages; each stage is one or more direct model calls
    coding_model: str = "gemini-3.5-flash-lite"
    # Routing: tier=model,model (first that answers). builder and examiner are kept on different first choices.
    # "agy:<model>" goes through the Antigravity CLI where it is installed; elsewhere those entries are dropped.
    # The examiner's first choice differs from the builder's (another effort level of the same family here,
    # another model on the API), so a check is a second opinion and not a copy.
    # MEASURED 2026-12-17: one build with strong=agy:gemini-4-hydrogen-medium and examiner=agy:...-high used
    # 91% of the account's WEEKLY allowance (about 560,000 output and thinking tokens in implement + examine).
    # So the CLI is off by default. To use it, name it in MODEL_ROUTES for chosen tiers only, at low effort.
    model_routes: str = ("strong=gemini-3.5-flash-lite,gemini-3.1-flash-lite;"
                         "examiner=gemini-3.1-flash-lite,gemini-3.5-flash-lite;"
                         "cheap=gemini-3.5-flash-lite,gemini-3.1-flash-lite")
    model_timeout_s: float = 240.0
    model_prices: str = ""               # model=in/out in USD per million tokens; empty = the free tier bills 0
    build_mode: str = "generated"        # generated: the stage loop builds the app | hand_desk: the interim's desk
    workdir: str = "workdir"             # product repositories and working files (SIMHOURS_WORKDIR in the sandbox)
    ledger_dir: str = "ledger"
    examiner_dir: str = "examiner"       # the checks and gate records: never given to a builder stage
    git_remote: str = ""                 # overrides SIMHOURS_GIT_REMOTE; {product} is replaced when present
    github_private: bool = True
    max_questions: int = 56              # of the 60 an order allows
    gate_rounds: int = 6                 # build, then up to this many repairs
    gate_min_pass: float = 1.0           # share of checks that must pass to release (1.0 = all)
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
