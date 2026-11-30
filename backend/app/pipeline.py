"""Run lifecycle: research in parallel -> competitor checkpoint -> profiles -> synthesis.

State lives in the database after every stage, so a run survives a worker restart and the
user can close the tab. Agents share state only through findings (the evidence store).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.agents import modules
from app.agents.librarian import Librarian
from app.agents.llm import BudgetExhausted, Meter, get_llm
from app.agents.synthesizer import synthesize
from app.db import session_scope
from app.models import Finding, Report, Run, RunEvent, utcnow
from app.schemas import Brief, FindingIn
from app.tiers import TIERS

log = logging.getLogger(__name__)


class RunContext:
    def __init__(self, run: Run) -> None:
        self.run_id = run.id
        self.workspace_id = run.workspace_id
        self.brief = Brief.model_validate(run.brief)
        self.meter = Meter(
            workspace_id=run.workspace_id,
            run_id=run.id,
            budget_usd=run.budget_usd,
            llm=get_llm(),
            spent_usd=run.spent_usd,
        )
        self.librarian = Librarian(self.meter)
        self._lock = asyncio.Lock()

    def event(self, kind: str, message: str, **data: Any) -> None:
        with session_scope() as s:
            s.add(RunEvent(run_id=self.run_id, workspace_id=self.workspace_id, kind=kind, message=message, data=data))
            run = s.get(Run, self.run_id)
            if run is not None:
                run.heartbeat_at = utcnow()

    async def progress(self, module: str, message: str, findings: int = 0) -> None:
        async with self._lock:
            with session_scope() as s:
                run = s.get(Run, self.run_id)
                prog = dict(run.progress or {})
                entry = dict(prog.get(module) or {"status": "running", "findings": 0})
                entry["last"] = message
                entry["findings"] = int(entry.get("findings", 0)) + findings
                prog[module] = entry
                run.progress = prog
                run.heartbeat_at = utcnow()
                s.add(RunEvent(run_id=self.run_id, workspace_id=self.workspace_id, kind="progress", message=message, data={"module": module}))

    def set_module_status(self, module: str, status: str) -> None:
        with session_scope() as s:
            run = s.get(Run, self.run_id)
            prog = dict(run.progress or {})
            entry = dict(prog.get(module) or {"findings": 0})
            entry["status"] = status
            prog[module] = entry
            run.progress = prog

    def cancelled(self) -> bool:
        with session_scope() as s:
            return s.get(Run, self.run_id).status == "cancelled"

    def set_run(self, **fields: Any) -> None:
        with session_scope() as s:
            run = s.get(Run, self.run_id)
            if run.status == "cancelled":
                fields.pop("status", None)  # never un-cancel a run
                fields["locked_by"] = None
            for key, value in fields.items():
                setattr(run, key, value)

    def save_findings(self, module: str, items: list[tuple[str, FindingIn]]) -> None:
        with session_scope() as s:
            for agent, f in items:
                s.add(
                    Finding(
                        workspace_id=self.workspace_id,
                        run_id=self.run_id,
                        module=module,
                        claim=f.claim,
                        type=f.type,
                        entity=f.entity,
                        sources=[src.model_dump() for src in f.sources],
                        date_of_fact=f.date_of_fact,
                        confidence=f.confidence,
                        agent=agent,
                    )
                )


async def _research_stage(ctx: RunContext) -> list[dict[str, Any]] | None:
    """Market research and competitor discovery in parallel. Returns candidates (or None)."""
    brief = ctx.brief
    jobs: dict[str, Any] = {}
    if "market_research" in brief.modules:
        ctx.set_module_status("market_research", "running")
        jobs["market_research"] = modules.market_research(ctx.meter, ctx.librarian, brief, ctx.progress)
    if "competitors" in brief.modules:
        ctx.set_module_status("competitors", "running")
        jobs["competitors"] = modules.discover_competitors(ctx.meter, ctx.librarian, brief, ctx.progress)
    results = dict(zip(jobs, await asyncio.gather(*jobs.values(), return_exceptions=True)))
    mr = results.get("market_research")
    if isinstance(mr, BaseException):
        log.exception("market research failed", exc_info=mr)
        ctx.event("error", f"Market research hit a problem: {mr}")
    elif mr is not None:
        ctx.save_findings("market_research", mr)
    if "market_research" in jobs:
        ctx.set_module_status("market_research", "done")
    comp = results.get("competitors")
    if isinstance(comp, BaseException):
        log.exception("competitor discovery failed", exc_info=comp)
        ctx.event("error", f"Competitor discovery hit a problem: {comp}")
        return []
    return comp


async def execute_run(run_id: str) -> None:
    with session_scope() as s:
        run = s.get(Run, run_id)
        if run is None or run.status == "cancelled":
            return
        ctx = RunContext(run)
        stage, checkpoint = run.stage, run.checkpoint
        approved = list(run.approved_competitors or [])
        candidates = list(run.competitor_candidates or [])
        if run.started_at is None:
            run.started_at = utcnow()
        run.status = "running"
    tier = TIERS[ctx.brief.depth]
    if stage == "researching":
        # Picked up after a worker died mid-research: start the stage again cleanly.
        with session_scope() as s:
            for f in s.scalars(select(Finding).where(Finding.run_id == run_id)).all():
                s.delete(f)
        stage = "planned"
    try:
        if stage == "planned":
            ctx.set_run(stage="researching")
            ctx.event("stage", "Research started")
            found = await _research_stage(ctx)
            if found is not None:
                candidates = found
                ctx.set_run(competitor_candidates=candidates)
                if checkpoint and candidates:
                    ctx.set_run(status="awaiting_approval", stage="awaiting_approval", locked_by=None)
                    ctx.set_module_status("competitors", "awaiting_approval")
                    ctx.event("checkpoint", "Review the competitor list before deep profiles start")
                    return
                approved = [c["name"] for c in candidates[: tier.max_competitors]]
            stage = "profiling"
        if stage == "profiling" and "competitors" in ctx.brief.modules:
            with session_scope() as s:  # a resumed profiling stage starts clean
                for f in s.scalars(
                    select(Finding).where(Finding.run_id == run_id, Finding.module == "competitors")
                ).all():
                    s.delete(f)
            ctx.set_run(stage="profiling", approved_competitors=approved)
            ctx.set_module_status("competitors", "running")
            by_name = {c.get("name"): c for c in candidates}
            chosen = [by_name.get(n) or {"name": n, "website": ""} for n in approved]
            profiles = await modules.profile_competitors(ctx.meter, ctx.librarian, ctx.brief, chosen, ctx.progress)
            ctx.save_findings("competitors", profiles)
            ctx.set_module_status("competitors", "done")
        await _synthesis_stage(ctx, approved, candidates)
    except Exception as exc:  # keep the run's state honest for the user
        log.exception("run %s failed", run_id)
        ctx.event("error", f"Run failed: {exc}")
        ctx.set_run(status="failed", error=str(exc)[:2000], finished_at=utcnow(), locked_by=None)


async def _synthesis_stage(ctx: RunContext, approved: list[str], candidates: list[dict[str, Any]]) -> None:
    if ctx.cancelled():
        ctx.set_run(finished_at=utcnow())
        ctx.event("stage", "Run cancelled")
        return
    ctx.set_run(status="synthesizing", stage="synthesizing")
    ctx.set_module_status("summary", "running")
    ctx.event("stage", "Writing the report")
    with session_scope() as s:
        rows = s.scalars(select(Finding).where(Finding.run_id == ctx.run_id).order_by(Finding.created_at)).all()
        findings = [
            {
                "ref": f"F{i + 1}",
                "id": r.id,
                "module": r.module,
                "type": r.type,
                "entity": r.entity,
                "claim": r.claim,
                "confidence": r.confidence,
                "date_of_fact": r.date_of_fact,
                "sources": r.sources,
            }
            for i, r in enumerate(rows)
        ]
    refs = {f["ref"]: f["id"] for f in findings}
    if not findings:
        raise RuntimeError("No findings were collected, so there is nothing to report")
    chosen = [c for c in candidates if c.get("name") in set(approved)] or [{"name": n} for n in approved]
    try:
        out = await synthesize(ctx.meter, ctx.brief, findings, chosen)
    except BudgetExhausted:
        raise RuntimeError("The run budget ran out before the report could be written")
    with session_scope() as s:
        common = {"workspace_id": ctx.workspace_id, "run_id": ctx.run_id}
        s.add(Report(**common, module="summary", title=out.get("title") or ctx.brief.industry,
                     markdown=out.get("executive_summary_md", ""),
                     data={"refs": refs, "open_questions": out.get("open_questions", [])}))
        if "market_research" in ctx.brief.modules:
            s.add(Report(**common, module="market_research", title="Market research",
                         markdown=out.get("market_research_md", ""), data={"refs": refs}))
        if "competitors" in ctx.brief.modules:
            s.add(Report(**common, module="competitors", title="Competitor analysis",
                         markdown=out.get("competitors_md", ""),
                         data={"refs": refs, "matrix": out.get("competitor_matrix", []), "candidates": candidates}))
        run = s.get(Run, ctx.run_id)
        if run.status == "cancelled":
            s.rollback()
            return
        run.status = "done"
        run.stage = "done"
        run.finished_at = utcnow()
        run.locked_by = None
        run.budget_stopped = ctx.meter.research_should_stop
        prog = dict(run.progress or {})
        prog["summary"] = {"status": "done", "findings": len(findings), "last": "Report ready"}
        run.progress = prog
    ctx.event("done", f"Report ready: {len(findings)} findings, ${ctx.meter.spent_usd:.2f} spent")
