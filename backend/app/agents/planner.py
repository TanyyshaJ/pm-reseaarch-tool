"""Research Lead, planning half: expands the brief into a task graph with a cost estimate.

Plain code, not a model call: the MVP's two modules have fixed recipes, so a model would add
cost without adding judgement. The plan is shown to the user before anything is spent.
"""

from __future__ import annotations

from app.schemas import Brief, Plan, PlanTask
from app.tiers import SCOUT_EST_USD, SYNTH_EST_USD, TIERS

MARKET_ANGLES = [
    (
        "landscape",
        "Who serves this market today: the main solution categories, the leading products in each, and how buyers choose between them.",
    ),
    (
        "trends",
        "What is changing: technology shifts, new and upcoming solutions (launches in the last 12 months, notable startups), and where the market is heading over the time horizon.",
    ),
    (
        "money",
        "Market size estimates (with method and source), growth rates, and recent funding rounds and acquisitions (amount, date, investors).",
    ),
    (
        "buyers",
        "Buyer behaviour and constraints: who buys, budgets, adoption barriers, regulation and compliance that shape the market.",
    ),
    (
        "economics",
        "Pricing models and unit economics across the market: typical price points, packaging, and how vendors monetise.",
    ),
    (
        "voices",
        "What practitioners say: recurring complaints, unmet needs and praise in reviews, forums and communities (G2, Capterra, Reddit, Hacker News).",
    ),
]


def build_plan(brief: Brief, checkpoint: bool) -> Plan:
    tier = TIERS[brief.depth]
    tasks: list[PlanTask] = []
    added: list[str] = []
    modules = list(dict.fromkeys(brief.modules))
    if "market_research" in modules:
        for key, _ in MARKET_ANGLES[: tier.research_angles]:
            tasks.append(
                PlanTask(
                    id=f"mr:{key}",
                    module="market_research",
                    kind="research_angle",
                    label=f"Market research: {key}",
                    est_usd=tier.est_subagent_usd,
                )
            )
    if "competitors" in modules:
        tasks.append(
            PlanTask(
                id="comp:discover",
                module="competitors",
                kind="competitor_discovery",
                label="Find direct, indirect and emerging competitors",
                est_usd=tier.est_subagent_usd,
            )
        )
        for i in range(tier.max_competitors):
            tasks.append(
                PlanTask(
                    id=f"comp:profile:{i}",
                    module="competitors",
                    kind="competitor_profile",
                    label=f"Profile competitor {i + 1}",
                    est_usd=tier.est_subagent_usd * 0.8,
                )
            )
    tasks.append(
        PlanTask(
            id="synth",
            module="summary",
            kind="synthesis",
            label="Write reports and executive summary",
            est_usd=SYNTH_EST_USD[brief.depth],
        )
    )
    estimate = round(sum(t.est_usd for t in tasks) + SCOUT_EST_USD, 2)
    return Plan(
        modules=modules,
        added=added,
        tasks=tasks,
        estimate_usd=estimate,
        budget_usd=max(tier.budget_usd, round(estimate * 1.3, 2)),
        minutes=tier.minutes,
        checkpoint=checkpoint and "competitors" in modules,
    )
