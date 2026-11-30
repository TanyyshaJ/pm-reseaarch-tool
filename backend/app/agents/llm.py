"""Model access with metering and hard budgets.

Every model call in the product goes through ``Meter.call``. It refuses the call once the
run's ceiling is reached, records a ``usage_entries`` row with tokens, searches and cost,
and keeps the run's ``spent_usd`` current so the UI and limits always agree.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.models import Run, UsageEntry
from app.tiers import MODEL_FAST, PRICES, STOP_RESEARCH_AT, cost_usd

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class BudgetExhausted(Exception):
    """Raised before a call that the run can no longer afford."""


class RunCancelled(BudgetExhausted):
    """The user cancelled the run: agents stop the same way they do at the budget."""


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]
    stop_reason: str | None
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0


class LLM(Protocol):
    async def create(
        self,
        *,
        purpose: str,
        model: str,
        system: list[dict[str, Any]],
        messages: list[dict[str, Any]],
        max_tokens: int,
        effort: str,
        tools: list[dict[str, Any]] | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> LLMResponse: ...


class AnthropicLLM:
    """Real backend. Credentials resolve from ANTHROPIC_API_KEY or an `ant auth login` profile."""

    def __init__(self) -> None:
        import os

        import anthropic

        # User-level keys aren't tied to a workspace; the API then needs the workspace named.
        workspace = os.environ.get("ANTHROPIC_WORKSPACE_ID")
        headers = {"anthropic-workspace-id": workspace} if workspace else None
        self._client = anthropic.AsyncAnthropic(max_retries=3, default_headers=headers)

    async def create(
        self,
        *,
        purpose: str,
        model: str,
        system: list[dict[str, Any]],
        messages: list[dict[str, Any]],
        max_tokens: int,
        effort: str,
        tools: list[dict[str, Any]] | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": model,
            "system": system,
            "messages": messages,
            "max_tokens": max_tokens,
            "output_config": {"effort": effort},
        }
        if tools:
            kwargs["tools"] = tools
        if output_schema:
            kwargs["output_config"]["format"] = {"type": "json_schema", "schema": output_schema}
        if model != MODEL_FAST:
            # Re-run a policy decline on a fallback model inside the same call.
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"
        async with self._client.beta.messages.stream(**kwargs) as stream:
            message = await stream.get_final_message()
        usage = message.usage
        server_tool_use = getattr(usage, "server_tool_use", None)
        return LLMResponse(
            content=[block.model_dump(exclude_none=True) for block in message.content],
            stop_reason=message.stop_reason,
            model=message.model,
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
            web_searches=getattr(server_tool_use, "web_search_requests", 0) or 0,
        )


@dataclass
class Meter:
    """Tracks one run's spend against its hard ceiling and persists usage rows."""

    workspace_id: str
    run_id: str | None
    budget_usd: float
    llm: LLM
    spent_usd: float = 0.0
    tokens: dict[str, int] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def remaining_usd(self) -> float:
        return max(self.budget_usd - self.spent_usd, 0.0)

    @property
    def research_should_stop(self) -> bool:
        return self.spent_usd >= self.budget_usd * STOP_RESEARCH_AT

    def max_affordable_output(self, model: str, est_input_tokens: int, cap: int) -> int:
        p_in, p_out, _ = PRICES[model]
        left = self.remaining_usd - est_input_tokens * p_in / 1_000_000
        return max(min(cap, int(left * 1_000_000 / p_out)), 0)

    async def call(self, *, agent: str, synthesis: bool = False, **kwargs: Any) -> LLMResponse:
        if self.remaining_usd <= 0 or (not synthesis and self.research_should_stop):
            raise BudgetExhausted(f"{agent}: run budget reached")
        if self.run_id and self._is_cancelled():
            raise RunCancelled(f"{agent}: run cancelled")
        response = await self.llm.create(**kwargs)
        self._record(agent, kwargs["model"], response)
        return response

    def _is_cancelled(self) -> bool:
        from app.db import session_scope

        with session_scope() as session:
            run = session.get(Run, self.run_id)
            return run is not None and run.status == "cancelled"

    def _record(self, agent: str, model: str, r: LLMResponse) -> None:
        from app.db import session_scope

        cost = cost_usd(
            model,
            r.input_tokens,
            r.output_tokens,
            r.cache_read_tokens,
            r.cache_write_tokens,
            r.web_searches,
        )
        with self._lock:
            self.spent_usd += cost
            for key, value in (
                ("input", r.input_tokens),
                ("output", r.output_tokens),
                ("cache_read", r.cache_read_tokens),
                ("cache_write", r.cache_write_tokens),
                ("web_searches", r.web_searches),
            ):
                self.tokens[key] = self.tokens.get(key, 0) + value
            spent = self.spent_usd
        with session_scope() as session:
            session.add(
                UsageEntry(
                    workspace_id=self.workspace_id,
                    run_id=self.run_id,
                    agent=agent,
                    model=model,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    cache_read_tokens=r.cache_read_tokens,
                    cache_write_tokens=r.cache_write_tokens,
                    web_searches=r.web_searches,
                    cost_usd=cost,
                )
            )
            if self.run_id:
                run = session.get(Run, self.run_id)
                if run is not None:
                    run.spent_usd = spent


_llm_singleton: LLM | None = None


def get_llm() -> LLM:
    global _llm_singleton
    if _llm_singleton is None:
        from app.config import settings

        if settings.llm_backend == "anthropic":
            _llm_singleton = AnthropicLLM()
        else:
            from app.agents.fake_llm import FakeLLM

            _llm_singleton = FakeLLM()
    return _llm_singleton


def set_llm(llm: LLM | None) -> None:
    """Test hook."""
    global _llm_singleton
    _llm_singleton = llm
