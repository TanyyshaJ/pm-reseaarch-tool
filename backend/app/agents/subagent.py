"""The research sub-agent loop shared by every module.

One sub-agent = one focused job (a research angle, or one competitor). It has three tools:
Claude's server-side web search, ``fetch_page`` (served by the Source Librarian) and
``submit_findings`` (its only way to return results, schema-checked). It stops when it
submits, when its page allowance is used, or when the run nears its budget.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import ValidationError

from app.agents.librarian import Librarian
from app.agents.llm import BudgetExhausted, Meter
from app.agents.prompts import RESEARCH_SYSTEM, today
from app.schemas import Brief, FindingIn
from app.tiers import MODEL_MID

log = logging.getLogger(__name__)
MAX_TURNS = 14

SOURCE_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string"},
        "title": {"type": "string"},
        "quote": {"type": "string"},
    },
    "required": ["url", "quote"],
    "additionalProperties": False,
}

FINDING_SCHEMA = {
    "type": "object",
    "properties": {
        "claim": {"type": "string"},
        "type": {
            "type": "string",
            "enum": [
                "market_size",
                "trend",
                "funding",
                "acquisition",
                "launch",
                "pricing",
                "positioning",
                "icp",
                "gtm",
                "product",
                "sentiment",
                "regulation",
                "buyer",
                "other",
            ],
        },
        "entity": {"type": "string"},
        "sources": {"type": "array", "items": SOURCE_SCHEMA},
        "date_of_fact": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["claim", "type", "entity", "sources", "date_of_fact", "confidence"],
    "additionalProperties": False,
}

SUBMIT_FINDINGS_TOOL = {
    "name": "submit_findings",
    "description": "Return your final findings. Call exactly once, at the end.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"findings": {"type": "array", "items": FINDING_SCHEMA}},
        "required": ["findings"],
        "additionalProperties": False,
    },
}

FETCH_PAGE_TOOL = {
    "name": "fetch_page",
    "description": (
        "Read a web page you found. Returns only the passages relevant to `question`, "
        "extracted verbatim. Use it on the most promising URLs only."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "url": {"type": "string"},
            "question": {"type": "string", "description": "What you need from this page"},
        },
        "required": ["url", "question"],
        "additionalProperties": False,
    },
}


def research_system(brief: Brief) -> list[dict[str, Any]]:
    # Identical for every sub-agent in a run, so it is cached once and read cheaply after.
    return [
        {
            "type": "text",
            "text": f"{RESEARCH_SYSTEM}\n\nToday is {today()}.\n\n<brief>\n{brief.as_prompt()}\n</brief>",
            "cache_control": {"type": "ephemeral"},
        }
    ]


def parse_findings(raw: Any, fetched_at: str) -> list[FindingIn]:
    out: list[FindingIn] = []
    for item in (raw or {}).get("findings", []) if isinstance(raw, dict) else []:
        try:
            finding = FindingIn.model_validate(item)
        except ValidationError:
            continue
        for source in finding.sources:
            source.fetched_at = source.fetched_at or fetched_at
        out.append(finding)
    return out


async def run_subagent(
    *,
    meter: Meter,
    librarian: Librarian,
    brief: Brief,
    agent: str,
    task: str,
    max_searches: int,
    max_pages: int,
    extra_tools: list[dict[str, Any]] | None = None,
    submit_tool: dict[str, Any] = SUBMIT_FINDINGS_TOOL,
    purpose: str = "research",
) -> dict[str, Any] | None:
    """Run one sub-agent to completion and return the submit tool's input (or None)."""
    tools: list[dict[str, Any]] = [
        {"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches},
        FETCH_PAGE_TOOL,
        *(extra_tools or []),
        submit_tool,
    ]
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                f"{task}\n\nYou may run up to {max_searches} web searches and read up to "
                f"{max_pages} pages. Finish by calling {submit_tool['name']}."
            ),
        }
    ]
    pages_read = 0
    nudged = False
    wrap_up = False  # past 90% of budget: one last call allowed, to submit what it has
    for _ in range(MAX_TURNS):
        try:
            response = await meter.call(
                agent=agent,
                synthesis=wrap_up,
                purpose=purpose,
                model=MODEL_MID,
                system=research_system(brief),
                messages=messages,
                tools=tools,
                max_tokens=12000,
                effort="medium",
            )
        except BudgetExhausted:
            log.info("%s stopped: budget", agent)
            return None
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "pause_turn":
            continue  # server-side search loop paused; resend and it resumes
        tool_uses = [b for b in response.content if b.get("type") == "tool_use"]
        if not tool_uses:
            if nudged or response.stop_reason == "refusal":
                return None
            nudged = True
            messages.append(
                {"role": "user", "content": f"Call {submit_tool['name']} now with what you found."}
            )
            continue
        results: list[dict[str, Any]] = []
        submitted: dict[str, Any] | None = None
        for block in tool_uses:
            name, args = block.get("name"), block.get("input") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if name == submit_tool["name"]:
                submitted = args
                results.append({"type": "tool_result", "tool_use_id": block["id"], "content": "Received."})
            elif name == "fetch_page":
                if pages_read >= max_pages:
                    text = f"Page allowance used. Call {submit_tool['name']} now."
                    is_error = True
                else:
                    pages_read += 1
                    try:
                        text = await librarian.extract(
                            str(args.get("url", "")), str(args.get("question", task)), agent
                        )
                    except BudgetExhausted:
                        text = f"Budget used up. Call {submit_tool['name']} now."
                    is_error = text.startswith("ERROR")
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block["id"],
                        "content": text,
                        "is_error": is_error,
                    }
                )
            else:
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block["id"],
                        "content": f"Unknown tool {name}",
                        "is_error": True,
                    }
                )
        if submitted is not None:
            return submitted
        if wrap_up:
            return None
        if meter.research_should_stop:
            if wrap_up:
                return None
            wrap_up = True
            results.append(
                {"type": "text", "text": f"The run budget is nearly used. Call {submit_tool['name']} now."}
            )
        messages.append({"role": "user", "content": results})
    return None
