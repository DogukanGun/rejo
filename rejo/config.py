"""Settings from the environment (and `.env`). One place, read once."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://rejo:rejo@localhost:5434/rejo"

    # Public deployment. Locally auth is off: everything runs as the owner workspace (user 0).
    auth_required: bool = False
    domain: str = "investrejo.com"
    app_url: str = "http://127.0.0.1:3000"        # https://app.investrejo.com in production
    site_url: str = "https://investrejo.com"
    owner_email: str | None = None                # this admin works in the owner workspace (all pre-account data)
    secret_key: str = "dev-only-change-me"
    collab_secret: str | None = None              # signs collab tokens (shared with the collab server); default: from secret_key
    collab_url: str = "ws://127.0.0.1:1234"       # wss://app.investrejo.com/collab in production
    resend_api_key: str | None = None
    mail_from: str = "rejo <login@investrejo.com>"
    admin_notify_email: str | None = None         # where new access requests are announced
    sales_from: str = "Doğukan Gündoğan <dogukan@investrejo.com>"   # outreach sender (Resend, investrejo.com domain)
    sales_reply_to: str = "dogukangundogan5@gmail.com"
    sales_daily_cap: int = 25                     # outreach emails per day, spaced out
    demo_youtube_url: str | None = "https://youtu.be/r7CV-5rpgnk"   # the tour, also public on YouTube
    booking_url: str | None = None                # calendar booking page (Google appointment schedule, Calendly, Cal.com)
    resend_webhook_secret: str | None = None      # Svix secret of the Resend webhook (delivered / bounced / complained)
    session_days: int = 30
    user_daily_actions: int = 20                  # costly actions (build thesis, research, prep) per user per day

    # LLM provider: xAI Grok (OpenAI-compatible API). Anthropic is not used.
    llm_provider: str = "xai"
    model_bulk: str = "grok-4.20-non-reasoning"   # extraction, falsifier judging ($1.25/$2.50 per M)
    model_reason: str = "grok-4.20-reasoning"     # query planning, thesis drafting
    model_audit: str = "grok-4.5"                 # one adversarial audit per thesis ($2/$6 per M)
    llm_daily_budget_usd: float = 15.0             # hard cap; extraction stops for the day when reached
    # chain: Aurora Intents (key from studio.aurora.dev; public by design), Solana RPC, and hard trading limits
    aurora_api_key: str | None = None
    aurora_base_url: str = "https://intents-api.aurora.dev"
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    chain_max_trade_usd: float = 25.0             # one intent may not exceed this
    chain_max_day_usd: float = 100.0              # all intents of one user per UTC day
    chain_slippage_bps: int = 100
    chain_trading_enabled: bool = True            # kill switch: False blocks every new quote
    x_daily_budget_usd: float = 2.0               # hard cap on xAI x_search spend per day
    research_daily_budget_usd: float = 25.0       # deep supply-chain research; its own ledger, outside the LLM cap
    research_company_cap_usd: float = 1.2         # per company research run (tier 1 + tier 2)
    research_concurrency: int = 1                 # companies researched in parallel
    db_pool_size: int = 10                        # per process; Postgres max_connections must cover every service
    db_max_overflow: int = 10
    research_separate: bool = False               # supply research runs in its own `research` service, not in realtime
    research_refresh_days: int = 90
    research_enabled: bool = True
    notes_daily_budget_usd: float = 5.0           # living notes (company + edge), inside the LLM daily budget
    notes_enabled: bool = True
    auto_thesis_enabled: bool = True             # write theses by itself when a topic has enough evidence
    auto_thesis_per_day: int = 8                  # new + revised auto-theses per day (~$0.08 each)
    xai_base_url: str = "https://api.x.ai/v1"
    # Evidence harness (rejo/harness): verify claims against their original sources before they move theses.
    verify_enabled: bool = True
    verify_daily_budget_usd: float = 8.0          # own ledger ("verify"): model calls + web_search
    verify_gate: bool = False                      # off = shadow mode (verdicts recorded, nothing gated)
    verify_concurrency: int = 2
    verify_max_queries: int = 5                    # per claim (experimental starting limits from the research note)
    verify_max_pages: int = 8
    verify_job_usd: float = 0.30                   # web_search is ~$0.02-0.05 a call: the bulk of the cost
    verify_job_seconds: int = 240
    verify_fresh_days: int = 90                    # a verification this recent with the same scope is reused

    # Company signals (rejo/signals): SEC ownership filings, no model calls. Thresholds of the rules.
    signals_enabled: bool = True
    signals_exec_buy_usd: float = 100_000         # a CEO/CFO open-market purchase worth a signal
    signals_cluster_n: int = 3                    # distinct insiders buying ...
    signals_cluster_days: int = 30                # ... within this many days ...
    signals_cluster_min_usd: float = 10_000       # ... each at least this much (drops dividend reinvestment)
    signals_sale_min_usd: float = 1_000_000       # discretionary sales below this are ignored
    signals_sale_fraction: float = 0.20           # share of the holding sold
    signals_sale_multiple: float = 10.0           # times the insider's own 12-month median sale
    signals_planned_min_usd: float = 20_000_000   # Form 144 without a trading plan

    openai_api_key: str | None = None
    embedding_model: str = "text-embedding-3-large"
    embedding_dims: int = 3072

    user_agent: str = "Mozilla/5.0 (compatible; rejo/0.1; +research feed reader)"
    sec_user_agent: str = "rejo research dogukangundogan5@gmail.com"
    http_timeout: float = 20.0
    fetch_concurrency: int = 12
    fetch_window_days: int = 7
    # Free live ingestion (rejo/feeds): one process polls every source on its own cadence with conditional GET,
    # takes WebSub pushes, and listens to the free streams. While it runs, the hourly worker fetches X only.
    feed_poller: bool = False
    feeds_websub: bool = True
    feeds_bluesky: bool = True
    feeds_polymarket: bool = True
    feeds_hn: bool = True
    websub_secret: str | None = None           # HMAC for WebSub pushes; WebSub stays off without it
    public_hook_url: str | None = None         # e.g. https://app.investrejo.com/hooks (where hubs can reach us)
    bluesky_daily_cap: int = 60                # posts stored per account per day (safety valve)

    x_bearer_token: str | None = None          # official X API v2 (optional, expensive)
    # X backend: twitterapi (cheapest, ~$0.15/1k tweets) | xai (x_search, ~$5/1k posts + tokens)
    x_provider: str = "auto"                   # auto = twitterapi if TWITTERAPI_KEY is set, else xai
    twitterapi_key: str | None = None
    x_mode: str = "auto"                       # stream | poll | auto (= stream when TWITTERAPI_KEY is set)
    xai_api_key: str | None = None             # xAI: all LLM calls, and X fallback via x_search
    xai_model: str = "grok-4.20-non-reasoning"  # cheapest x_search-capable Grok ($1.25/$2.50 per M tokens)
    x_max_calls_per_run: int = 80              # spend cap: 10 handles per call
    youtube_api_key: str | None = None
    github_token: str | None = None
    eia_api_key: str | None = None
    firecrawl_api_key: str | None = None


@lru_cache
def settings() -> Settings:
    return Settings()
