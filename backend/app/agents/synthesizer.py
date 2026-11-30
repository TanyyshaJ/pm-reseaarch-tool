"""Synthesizer: writes the module reports and executive summary from findings only."""

from __future__ import annotations

import json
from typing import Any

from app.agents.llm import Meter
from app.agents.prompts import SYNTH_SYSTEM, today
from app.schemas import Brief
from app.tiers import MODEL_MID, MODEL_TOP

_row = {
    "type": "object",
    "properties": {
        "competitor": {"type": "string"},
        "kind": {"type": "string"},
        "positioning": {"type": "string"},
        "icp": {"type": "string"},
        "pricing": {"type": "string"},
        "gtm": {"type": "string"},
        "strengths": {"type": "string"},
        "weaknesses": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "competitor", "kind", "positioning", "icp", "pricing", "gtm", "strengths", "weaknesses", "citations",
    ],
    "additionalProperties": False,
}

SYNTH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "executive_summary_md": {"type": "string"},
        "market_research_md": {"type": "string"},
        "competitors_md": {"type": "string"},
        "competitor_matrix": {"type": "array", "items": _row},
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "title", "executive_summary_md", "market_research_md", "competitors_md",
        "competitor_matrix", "open_questions",
    ],
    "additionalProperties": False,
}


def findings_block(findings: list[dict[str, Any]]) -> str:
    lines = []
    for f in findings:
        src = "; ".join(s.get("url", "") for s in f["sources"][:3])
        when = f" ({f['date_of_fact']})" if f.get("date_of_fact") else ""
        entity = f" [{f['entity']}]" if f.get("entity") else ""
        lines.append(
            f"{f['ref']} | {f['module']} | {f['type']}{entity} | conf={f['confidence']} | "
            f"{f['claim']}{when} | src: {src}"
        )
    return "\n".join(lines)


async def synthesize(
    meter: Meter, brief: Brief, findings: list[dict[str, Any]], competitors: list[dict[str, Any]]
) -> dict[str, Any]:
    block = findings_block(findings)
    est_input = len(block) // 3 + 3000
    comp_names = ", ".join(c.get("name", "") for c in competitors) or "none"
    model = MODEL_TOP
    max_out = meter.max_affordable_output(MODEL_TOP, est_input, 24000)
    if max_out < 6000:  # not enough budget left for the top model: use the mid model instead
        model = MODEL_MID
        max_out = meter.max_affordable_output(MODEL_MID, est_input, 24000)
    response = await meter.call(
        agent="synthesizer",
        synthesis=True,
        purpose="synthesis",
        model=model,
        system=[{"type": "text", "text": f"{SYNTH_SYSTEM}\nToday is {today()}."}],
        messages=[
            {
                "role": "user",
                "content": (
                    f"<brief>\n{brief.as_prompt()}\n</brief>\n\n"
                    f"Modules run: {', '.join(brief.modules)}. Competitors profiled: {comp_names}.\n\n"
                    f"<findings>\n{block}\n</findings>\n\n"
                    "Write the deliverable. Leave a module's Markdown empty if it was not run."
                ),
            }
        ],
        output_schema=SYNTH_SCHEMA,
        max_tokens=max(max_out, 2000),
        effort="high" if model == MODEL_TOP else "medium",
    )
    text = "".join(b.get("text", "") for b in response.content if b.get("type") == "text")
    return json.loads(text[text.find("{") : text.rfind("}") + 1])
