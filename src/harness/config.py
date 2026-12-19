import os
import pathlib
from functools import lru_cache

from pydantic import model_validator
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
    # Routing: difficulty=model,model (first that answers). Agents ask for a difficulty, never for a model: see
    # factory/agents.py for who asks for what and why. "review" must not start with the model "hard" starts with:
    # the examiner and the referee are a second opinion on the builder's work.
    # "agy:<model>" goes through the Antigravity CLI where it is installed. It is OFF: measured 2026-12-17, one
    # build on agy used 91% of the account's weekly allowance.
    model_routes: str = ("easy=or:anthropic/claude-haiku-5.5,gemini-3.5-flash-lite,gemini-3.1-flash-lite;"
                         "medium=or:openai/gpt-5.6-luna,gemini-3.5-flash,gemini-3.8-flash;"
                         "hard=or:anthropic/claude-sonnet-5.5,gemini-4-hydrogen,gemini-3.1-pro-preview;"
                         "review=or:openai/gpt-5.6-terra,gemini-3.1-pro-preview,gemini-3.8-flash")
    # "or:<model>" goes to OpenRouter when OPENROUTER_API_KEY is set (dropped otherwise), so OpenRouter is the
    # first choice of every difficulty and Gemini the second. hard and review are different vendors on both:
    # the examiner, the mold reviewer and the referee never share a model with the analyst and builder they check.
    # Measured 2026-12-17: gemini-4-carbon did not answer an examiner batch in 180 s, so it is not on a route.
    # gemini-3.1-pro-preview is allowed 250 requests a day on this key (about 30 are used per build).
    run_token_budget: int = 6_000_000    # kill switch in tokens: holds even when no price is configured
    model_timeout_s: float = 240.0
    model_prices: str = ""               # model=in/out in USD per million tokens; empty = the free tier bills 0
    build_mode: str = "generated"        # generated: the stage loop builds the app | hand_desk: the interim's desk
    workdir: str = "workdir"             # product repositories and working files (SIMHOURS_WORKDIR in the sandbox)
    ledger_dir: str = "ledger"
    examiner_dir: str = "examiner"       # the checks and gate records: never given to a builder stage
    git_remote: str = ""                 # overrides SIMHOURS_GIT_REMOTE; {product} is replaced when present
    github_private: bool = False         # public, so Render can build the product's backend from the repository
    render_api_key: str = ""             # the product console's backend (factory/deploy.py)
    render_region: str = "oregon"
    render_postgres_name: str = "delivery-harness-products"   # one instance; a database in it per product
    netlify_auth_token: str = ""         # the product console's frontend
    web_deploy: bool = True              # off: releases are not put on Render and Netlify
    max_questions: int = 56              # of the 60 an order allows
    gate_rounds: int = 6                 # build, then up to this many repairs
    gate_min_pass: float = 0.85          # share of checks that must pass to release; failing ones are listed as known gaps
    # Any other service that speaks the OpenAI chat protocol (a paid key, a free tier elsewhere). When both are
    # set they are used instead of the Gemini key; name its models in MODEL_ROUTES.
    model_base_url: str = ""
    model_api_key: str = ""
    # OpenRouter beside the main provider: route entries "or:<model>" go to it. The cap is per order (a run has
    # two: the product and its change order), set so three runs fit in the key's weekly allowance of $3.
    openrouter_api_key: str = ""
    openrouter_order_usd: float = 0.5
    reuse_last_release: bool = True      # an order already built for this client starts from its last release
    openrouter_live_usd: float = 0.25    # kept for reading tickets while the app serves; the build cannot spend it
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
    sandbox: bool = False            # set by itself when SIMHOURS_WORKDIR is present (the Sim Hours sandbox run)
    front_door_auth: str = ""        # signed | open. Empty: signed, or open in the sandbox when no secret is given

    @model_validator(mode="after")
    def _sandbox_defaults(self):
        """In the sandbox the harness is one container: no Postgres, no Redis, files under SIMHOURS_WORKDIR."""
        work = os.environ.get("SIMHOURS_WORKDIR")
        if not work:
            return self
        self.sandbox = True
        if "WORKDIR" not in os.environ:
            self.workdir = work
        if "DATABASE_URL" not in os.environ:
            self.database_url = f"sqlite+aiosqlite:///{pathlib.Path(work).resolve() / 'harness.db'}"
        if "REDIS_URL" not in os.environ:
            self.redis_url = ""
        if os.environ.get("PORT", "").isdigit():
            self.port = int(os.environ["PORT"])
        return self

    @property
    def open_door(self) -> bool:
        """True when calls are taken without a signature: only by choice, or in the sandbox (a closed network)
        when Sim Hours gave no secret to check against."""
        if self.front_door_auth:
            return self.front_door_auth == "open"
        return self.sandbox and not self.simhours_signing_secret


@lru_cache
def get_settings() -> Settings:
    return Settings()
