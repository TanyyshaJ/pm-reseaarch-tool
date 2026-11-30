"""Phase 0 measurement: run the real pipeline on the two test industries and print cost.

This SPENDS MONEY (roughly $2-6 per industry at Standard depth). It needs
ANTHROPIC_API_KEY (or an `ant auth login` profile). Usage:

    cd backend
    LLM_BACKEND=anthropic DATABASE_URL=sqlite:///./phase0.db python -m scripts.phase0_measure --depth quick

It writes usage by agent to stdout and the reports to ./phase0-out/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("INLINE_WORKER", "0")

from sqlalchemy import select  # noqa: E402

from app.db import init_db, session_scope  # noqa: E402
from app.models import Membership, Report, Run, UsageEntry, User, Workspace  # noqa: E402
from app.agents.planner import build_plan  # noqa: E402
from app.pipeline import execute_run  # noqa: E402
from app.schemas import Brief  # noqa: E402

BRIEFS = [
    Brief(industry="Voice AI", segment="Contact-center voice agents", customer={"size": ["mid-market", "enterprise"]}),
    Brief(industry="Test management platforms", segment="Test case management for QA teams"),
]


async def main(depth: str) -> None:
    init_db()
    out = Path("phase0-out")
    out.mkdir(exist_ok=True)
    with session_scope() as s:
        user = User(email="phase0@local", password_hash="x")
        ws = Workspace(name="phase0", monthly_budget_usd=100)
        s.add_all([user, ws])
        s.flush()
        s.add(Membership(user_id=user.id, workspace_id=ws.id))
        uid, wid = user.id, ws.id
    for brief in BRIEFS:
        brief.depth = depth
        plan = build_plan(brief, checkpoint=False)
        with session_scope() as s:
            run = Run(workspace_id=wid, created_by=uid, depth=depth, brief=brief.model_dump(),
                      plan=plan.model_dump(), checkpoint=False, estimate_usd=plan.estimate_usd,
                      budget_usd=plan.budget_usd)
            s.add(run)
            s.flush()
            run_id = run.id
        print(f"\n=== {brief.industry} ({depth}) estimate ${plan.estimate_usd} budget ${plan.budget_usd}")
        await execute_run(run_id)
        with session_scope() as s:
            run = s.get(Run, run_id)
            print(f"status={run.status} spent=${run.spent_usd:.3f} error={run.error}")
            by_agent: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0, 0, 0.0])
            for u in s.scalars(select(UsageEntry).where(UsageEntry.run_id == run_id)):
                row = by_agent[u.agent.split("/")[0]]
                row[0] += u.input_tokens + u.cache_read_tokens + u.cache_write_tokens
                row[1] += u.output_tokens
                row[2] += u.web_searches
                row[3] += 1
                row[4] += u.cost_usd
            for agent, (tin, tout, searches, calls, cost) in sorted(by_agent.items()):
                print(f"  {agent:28s} calls={calls:3d} in={tin:8d} out={tout:7d} searches={searches:3d} ${cost:.3f}")
            reports = s.scalars(select(Report).where(Report.run_id == run_id)).all()
            slug = brief.industry.lower().replace(" ", "-")
            (out / f"{slug}.json").write_text(json.dumps(
                [{"module": r.module, "title": r.title, "markdown": r.markdown, "data": r.data} for r in reports],
                indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--depth", default="quick", choices=["quick", "standard", "deep"])
    asyncio.run(main(parser.parse_args().depth))
