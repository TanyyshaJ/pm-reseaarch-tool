"""Industry Scout: a fast map of the industry that becomes the intake option chips.
Served from the shared industry cache when someone researched the same industry recently."""

from __future__ import annotations

import json
from typing import Any

from app.agents.llm import Meter
from app.agents.prompts import SCOUT_SYSTEM, today
from app.cache import cache_get, cache_put, normalize
from app.tiers import MODEL_FAST

SCOUT_TTL_DAYS = 14

_player = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "description": {"type": "string"}},
    "required": ["name", "description"],
    "additionalProperties": False,
}

SCOUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "industry": {"type": "string"},
        "summary": {"type": "string"},
        "segments": {"type": "array", "items": {"type": "string"}},
        "buyer_types": {"type": "array", "items": {"type": "string"}},
        "use_cases": {"type": "array", "items": {"type": "string"}},
        "notable_players": {"type": "array", "items": _player},
    },
    "required": ["industry", "summary", "segments", "buyer_types", "use_cases", "notable_players"],
    "additionalProperties": False,
}

# Fixed chips that don't depend on the industry.
ANGLES = [
    {"id": "building_product", "label": "Building a product here"},
    {"id": "evaluating_entry", "label": "Evaluating entry"},
    {"id": "competitive_review", "label": "Competitive review"},
    {"id": "investor_prep", "label": "Investor or board prep"},
]
CUSTOMER_SIZES = ["SMB", "Mid-market", "Enterprise"]
REGIONS = ["Global", "North America", "Europe", "APAC", "India", "LATAM"]


def to_options(scan: dict[str, Any]) -> dict[str, Any]:
    return {
        **scan,
        "angles": ANGLES,
        "customer_sizes": CUSTOMER_SIZES,
        "regions": REGIONS,
        "depths": [
            {"id": "quick", "label": "Quick", "hint": "5-10 min, top 5 competitors"},
            {"id": "standard", "label": "Standard", "hint": "15-25 min, up to 12 competitors"},
            {"id": "deep", "label": "Deep", "hint": "30-60 min, up to 25 competitors"},
        ],
    }


async def scout(meter: Meter, industry: str) -> tuple[dict[str, Any], bool]:
    """Return (options, from_cache)."""
    key = f"scout:{normalize(industry)}"
    cached = cache_get(key)
    if cached is not None:
        return to_options(cached), True
    response = await meter.call(
        agent="industry_scout",
        synthesis=True,
        purpose="scout",
        model=MODEL_FAST,
        system=[{"type": "text", "text": f"{SCOUT_SYSTEM}\nToday is {today()}."}],
        messages=[{"role": "user", "content": f"Industry: {industry}"}],
        tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 3}],
        output_schema=SCOUT_SCHEMA,
        max_tokens=4000,
        effort="low",
    )
    text = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    scan = json.loads(text[text.find("{") : text.rfind("}") + 1])
    cache_put(key, "scout", scan, SCOUT_TTL_DAYS)
    return to_options(scan), False
