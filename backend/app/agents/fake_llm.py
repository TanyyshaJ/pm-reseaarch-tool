"""A free stand-in for the model, used in tests and in local dev (LLM_BACKEND=fake).

It returns clearly labelled demo output with realistic token counts, so the whole product
(intake, plan, live run, checkpoint, report, metering, limits) can be exercised without an
API key or any spend. It never claims real facts.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from app.agents.llm import LLMResponse

DEMO = "DEMO DATA"


def _text(messages: list[dict[str, Any]]) -> str:
    first = messages[0]["content"]
    return first if isinstance(first, str) else json.dumps(first)


def _industry(system: list[dict[str, Any]], messages: list[dict[str, Any]]) -> str:
    blob = " ".join(b.get("text", "") for b in system) + " " + _text(messages)
    m = re.search(r"Industry: ([^\n]+)", blob)
    return m.group(1).strip() if m else "this industry"


class FakeLLM:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[dict[str, Any]] = []

    async def create(self, *, purpose: str, model: str, system, messages, max_tokens, effort,
                     tools=None, output_schema=None) -> LLMResponse:
        self.calls.append({"purpose": purpose, "model": model})
        if self.delay:
            await asyncio.sleep(self.delay)
        industry = _industry(system, messages)
        handler = getattr(self, f"_{purpose}", self._research)
        content, searches = handler(industry, messages)
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        return LLMResponse(
            content=content,
            stop_reason=stop,
            model=model,
            input_tokens=6000 if purpose != "librarian" else 9000,
            output_tokens=1200,
            cache_read_tokens=2500 if purpose in ("research", "discovery") else 0,
            web_searches=searches,
        )

    # --- handlers ---------------------------------------------------------------------
    def _scout(self, industry: str, messages):
        scan = {
            "industry": industry,
            "summary": f"{DEMO}: a sample map of {industry}. Connect a real API key for live research.",
            "segments": [f"{industry} platforms", f"{industry} APIs and infrastructure",
                         f"{industry} for SMBs", f"Vertical {industry} solutions", f"{industry} tooling and QA"],
            "buyer_types": ["Product teams", "Engineering leaders", "Operations", "Procurement"],
            "use_cases": ["Automation", "Cost reduction", "New revenue", "Customer experience"],
            "notable_players": [{"name": f"Example{i} Inc", "description": f"{DEMO}: sample player {i}"} for i in range(1, 6)],
        }
        return [{"type": "text", "text": json.dumps(scan)}], 2

    def _librarian(self, industry: str, messages):
        return [{"type": "text", "text": f"TITLE: Sample page\nPUBLISHED: unknown\n> {DEMO}: sample passage."}], 0

    def _discovery(self, industry: str, messages):
        comps = [
            {"name": f"Example{i} Inc", "website": f"https://example{i}.com",
             "kind": ["direct", "direct", "indirect", "emerging"][i % 4],
             "why": f"{DEMO}: sample competitor in {industry}", "source_url": f"https://example.com/list#{i}"}
            for i in range(1, 7)
        ]
        return [{"type": "tool_use", "id": "toolu_discover", "name": "submit_competitors",
                 "input": {"competitors": comps}}], 4

    def _research(self, industry: str, messages):
        task = _text(messages)
        m = re.search(r"Profile the competitor ([^(]+)", task)
        entity = m.group(1).strip() if m else ""
        kinds = ["positioning", "pricing", "funding"] if entity else ["trend", "market_size", "funding"]
        findings = [
            {
                "claim": f"{DEMO}: sample {k} finding about {entity or industry}.",
                "type": k,
                "entity": entity,
                "sources": [{"url": f"https://example.com/{k}", "title": "Sample source", "quote": "sample quote"}],
                "date_of_fact": "2026-10",
                "confidence": ["high", "medium", "low"][i % 3],
            }
            for i, k in enumerate(kinds)
        ]
        return [{"type": "tool_use", "id": "toolu_submit", "name": "submit_findings",
                 "input": {"findings": findings}}], 3

    def _synthesis(self, industry: str, messages):
        body = _text(messages)
        refs = re.findall(r"^(F\d+) \|", body, flags=re.M)[:6] or ["F1"]
        cite = "".join(f"[{r}]" for r in refs[:2])
        comps = re.findall(r"\[(Example\d+ Inc)\]", body)
        out = {
            "title": f"{industry}: market and competitor brief ({DEMO})",
            "executive_summary_md": f"## What matters\n\n- {DEMO}: this report was produced by the free demo model. {cite}\n- Connect an API key to run live research.\n",
            "market_research_md": f"## Landscape\n\n{DEMO}: sample landscape paragraph. {cite}\n",
            "competitors_md": f"## Competitive landscape\n\n{DEMO}: sample competitor analysis. {cite}\n",
            "competitor_matrix": [
                {"competitor": c, "kind": "direct", "positioning": "sample", "icp": "sample",
                 "pricing": "unknown", "gtm": "sample", "strengths": "sample", "weaknesses": "sample",
                 "citations": refs[:1]}
                for c in dict.fromkeys(comps)
            ],
            "open_questions": ["What would a live run find?"],
        }
        return [{"type": "text", "text": json.dumps(out)}], 0
