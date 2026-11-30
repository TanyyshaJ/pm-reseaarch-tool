"""Module playbooks for the MVP: Market Research and Competitor Analysis."""

from __future__ import annotations

import asyncio
from typing import Any

from app.agents.librarian import Librarian
from app.agents.llm import Meter
from app.agents.planner import MARKET_ANGLES
from app.agents.subagent import parse_findings, run_subagent
from app.agents.prompts import today
from app.cache import cache_get, cache_put, normalize
from app.config import settings
from app.schemas import Brief, FindingIn
from app.tiers import TIERS

PROFILE_TTL_DAYS = 14

SUBMIT_COMPETITORS_TOOL = {
    "name": "submit_competitors",
    "description": "Return the competitor set. Call exactly once, at the end.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "competitors": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "website": {"type": "string"},
                        "kind": {"type": "string", "enum": ["direct", "indirect", "emerging"]},
                        "why": {"type": "string"},
                        "source_url": {"type": "string"},
                    },
                    "required": ["name", "website", "kind", "why", "source_url"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["competitors"],
        "additionalProperties": False,
    },
}


def _limited(n: int):
    return asyncio.Semaphore(n)


async def market_research(
    meter: Meter, librarian: Librarian, brief: Brief, on_progress
) -> list[tuple[str, FindingIn]]:
    tier = TIERS[brief.depth]
    sem = _limited(settings.max_parallel_subagents)
    out: list[tuple[str, FindingIn]] = []

    async def one(key: str, question: str) -> None:
        async with sem:
            await on_progress("market_research", f"Researching {key}")
            raw = await run_subagent(
                meter=meter,
                librarian=librarian,
                brief=brief,
                agent=f"market_research/{key}",
                task=f"Research angle for the brief above: {question}",
                max_searches=tier.searches_per_agent,
                max_pages=tier.pages_per_agent,
            )
            found = parse_findings(raw, today())
            out.extend((f"market_research/{key}", f) for f in found)
            await on_progress("market_research", f"{key}: {len(found)} findings", findings=len(found))

    await asyncio.gather(*(one(k, q) for k, q in MARKET_ANGLES[: tier.research_angles]))
    return out


async def discover_competitors(
    meter: Meter, librarian: Librarian, brief: Brief, on_progress
) -> list[dict[str, Any]]:
    tier = TIERS[brief.depth]
    await on_progress("competitors", "Finding competitors")
    known = ", ".join(brief.known_competitors) or "none given"
    raw = await run_subagent(
        meter=meter,
        librarian=librarian,
        brief=brief,
        agent="competitors/discovery",
        purpose="discovery",
        task=(
            "Find the competitor set for the brief above. Use several discovery strategies so no "
            "important company is missed: category searches, '<leader> alternatives' and "
            "'<leader> vs' queries, review-site category pages (G2, Capterra), recent funding news "
            "for emerging startups. Classify each as direct (same buyer, same job), indirect "
            "(different approach to the same job) or emerging (young, fast-growing). "
            f"Competitors the user already knows: {known}. Return up to {tier.max_competitors + 5} "
            "candidates, most relevant first, each with its website and the URL where you found it."
        ),
        max_searches=tier.searches_per_agent + 2,
        max_pages=max(tier.pages_per_agent // 2, 2),
        submit_tool=SUBMIT_COMPETITORS_TOOL,
    )
    candidates = (raw or {}).get("competitors", []) if isinstance(raw, dict) else []
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for name in brief.known_competitors:
        if normalize(name) not in seen:
            seen.add(normalize(name))
            merged.append({"name": name, "website": "", "kind": "direct", "why": "Named by you", "source_url": ""})
    for c in candidates:
        key = normalize(str(c.get("name", "")))
        if key and key not in seen:
            seen.add(key)
            merged.append(c)
    await on_progress("competitors", f"Found {len(merged)} candidate competitors")
    return merged


async def profile_competitors(
    meter: Meter, librarian: Librarian, brief: Brief, competitors: list[dict[str, Any]], on_progress
) -> list[tuple[str, FindingIn]]:
    tier = TIERS[brief.depth]
    sem = _limited(settings.max_parallel_subagents)
    out: list[tuple[str, FindingIn]] = []

    async def one(comp: dict[str, Any]) -> None:
        name = str(comp.get("name", "")).strip()
        agent = f"competitors/{normalize(name).replace(' ', '-')[:60]}"
        cache_key = f"profile:{normalize(name)}"
        cached = cache_get(cache_key)
        if cached is not None:
            found = [FindingIn.model_validate(f) for f in cached]
            out.extend((agent, f) for f in found)
            await on_progress("competitors", f"{name}: {len(found)} findings (from cache)", findings=len(found))
            return
        async with sem:
            await on_progress("competitors", f"Profiling {name}")
            raw = await run_subagent(
                meter=meter,
                librarian=librarian,
                brief=brief,
                agent=agent,
                task=(
                    f"Profile the competitor {name} ({comp.get('website') or 'website unknown'}). "
                    "Cover: positioning and core offer, target customers (ICP), pricing and packaging, "
                    "go-to-market, funding and ownership, notable launches in the last 12 months, and "
                    "review sentiment (strengths and complaints). Start from their own website, "
                    "pricing page and changelog, then reviews and news. Use the competitor's name "
                    "as `entity` on every finding."
                ),
                max_searches=max(tier.searches_per_agent - 1, 2),
                max_pages=max(tier.pages_per_agent - 2, 3),
            )
        found = parse_findings(raw, today())
        if found:
            # Public data only, so it can serve the next workspace researching this company.
            cache_put(cache_key, "competitor_profile", [f.model_dump() for f in found], PROFILE_TTL_DAYS)
        out.extend((agent, f) for f in found)
        await on_progress("competitors", f"{name}: {len(found)} findings", findings=len(found))

    await asyncio.gather(*(one(c) for c in competitors[: tier.max_competitors]))
    return out
