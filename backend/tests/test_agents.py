import asyncio

import pytest

from app.agents.librarian import Librarian, html_to_text
from app.agents.llm import BudgetExhausted, LLMResponse, Meter
from app.agents.planner import build_plan
from app.agents.subagent import run_subagent
from app.db import session_scope
from app.models import Workspace
from app.schemas import Brief
from app.tiers import MODEL_MID, cost_usd


def _workspace() -> str:
    with session_scope() as s:
        ws = Workspace(name="t")
        s.add(ws)
        s.flush()
        return ws.id


class ScriptedLLM:
    """Research agent that reads pages until told to stop, then submits."""

    def __init__(self, pages_wanted: int = 5) -> None:
        self.pages_wanted = pages_wanted
        self.purposes: list[str] = []
        self.turn = 0

    async def create(self, *, purpose, model, system, messages, max_tokens, effort, tools=None, output_schema=None):
        self.purposes.append(purpose)
        if purpose == "librarian":
            return LLMResponse([{"type": "text", "text": "> passage"}], "end_turn", model, 9000, 300)
        self.turn += 1
        last = messages[-1]["content"]
        told_to_stop = isinstance(last, list) and any(
            "allowance used" in str(b.get("content", "")) for b in last if isinstance(b, dict)
        )
        if self.turn <= self.pages_wanted and not told_to_stop:
            block = {"type": "tool_use", "id": f"t{self.turn}", "name": "fetch_page",
                     "input": {"url": f"https://example.com/{self.turn}", "question": "q"}}
            return LLMResponse([block], "tool_use", model, 5000, 200)
        finding = {"claim": "c", "type": "trend", "entity": "", "date_of_fact": "", "confidence": "high",
                   "sources": [{"url": "https://example.com/1", "quote": "q"}]}
        block = {"type": "tool_use", "id": "done", "name": "submit_findings", "input": {"findings": [finding]}}
        return LLMResponse([block], "tool_use", model, 5000, 400)


async def fake_fetch(url):
    return "Title", "relevant text " * 50


def test_subagent_respects_page_allowance():
    llm = ScriptedLLM(pages_wanted=10)
    meter = Meter(workspace_id=_workspace(), run_id=None, budget_usd=5.0, llm=llm)
    out = asyncio.run(run_subagent(meter=meter, librarian=Librarian(meter, fetcher=fake_fetch),
                                   brief=Brief(industry="Voice AI"), agent="t", task="task",
                                   max_searches=2, max_pages=3))
    assert out["findings"][0]["claim"] == "c"
    assert llm.purposes.count("librarian") == 3  # 4th fetch was refused, agent then submitted


def test_meter_stops_research_at_90_percent_but_allows_synthesis():
    llm = ScriptedLLM()
    meter = Meter(workspace_id=_workspace(), run_id=None, budget_usd=1.0, llm=llm)
    meter.spent_usd = 0.91
    kwargs = dict(purpose="research", model=MODEL_MID, system=[], messages=[{"role": "user", "content": "x"}],
                  max_tokens=10, effort="low")
    with pytest.raises(BudgetExhausted):
        asyncio.run(meter.call(agent="r", **kwargs))
    asyncio.run(meter.call(agent="s", synthesis=True, **kwargs))
    meter.spent_usd = 1.0
    with pytest.raises(BudgetExhausted):
        asyncio.run(meter.call(agent="s", synthesis=True, **kwargs))


def test_cost_model():
    assert cost_usd(MODEL_MID, 1_000_000, 0) == pytest.approx(2.0)
    assert cost_usd(MODEL_MID, 0, 0, web_searches=100) == pytest.approx(1.0)


def test_haiku_gets_the_basic_search_tool():
    from app.tiers import MODEL_FAST, web_search_tool

    assert web_search_tool(MODEL_FAST, 2)["type"] == "web_search_20250305"
    assert web_search_tool(MODEL_MID, 2)["type"] == "web_search_20260209"


def test_plan_scales_with_depth():
    quick = build_plan(Brief(industry="xy", depth="quick"), True)
    deep = build_plan(Brief(industry="xy", depth="deep"), True)
    assert quick.estimate_usd < deep.estimate_usd
    assert quick.estimate_usd <= quick.budget_usd
    assert not build_plan(Brief(industry="xy", modules=["market_research"]), True).checkpoint


def test_html_to_text_drops_chrome():
    title, text = html_to_text(
        "<html><head><title>Pricing</title><script>x()</script></head>"
        "<body><nav>menu</nav><main><h1>Plans</h1><p>$38 per seat</p></main><footer>f</footer></body></html>"
    )
    assert title == "Pricing"
    assert "$38 per seat" in text and "menu" not in text and "x()" not in text
