"""Settings read from the environment. Nothing secret has a default."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL", "sqlite:///./pmresearch.db")
    )
    # Used to sign session tokens. Must be set in any shared environment.
    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET", "dev-only-change-me"))
    jwt_ttl_hours: int = field(default_factory=lambda: int(_env("JWT_TTL_HOURS", "168")))
    cors_origins: list[str] = field(
        default_factory=lambda: (_env("CORS_ORIGINS", "http://localhost:3000") or "").split(",")
    )
    # "anthropic" calls the real API (needs ANTHROPIC_API_KEY or an `ant auth login` profile).
    # "fake" returns canned agent output so the whole app can be exercised for free.
    llm_backend: str = field(default_factory=lambda: _env("LLM_BACKEND", "fake"))
    # Run the worker loop inside the API process (handy for local dev).
    inline_worker: bool = field(default_factory=lambda: _env("INLINE_WORKER", "1") == "1")
    # Default monthly allowance for a new workspace, in US dollars of model + search spend.
    default_monthly_budget_usd: float = field(
        default_factory=lambda: float(_env("DEFAULT_MONTHLY_BUDGET_USD", "25"))
    )
    max_parallel_subagents: int = field(
        default_factory=lambda: int(_env("MAX_PARALLEL_SUBAGENTS", "8"))
    )


settings = Settings()
