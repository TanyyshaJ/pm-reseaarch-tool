"""Usage metering and limits. A run is refused before it starts if it could overspend."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Run, UsageEntry, Workspace


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_this_month(session: Session, workspace_id: str) -> float:
    total = session.scalar(
        select(func.coalesce(func.sum(UsageEntry.cost_usd), 0.0)).where(
            UsageEntry.workspace_id == workspace_id,
            UsageEntry.created_at >= month_start(),
        )
    )
    return float(total or 0.0)


def reserved_by_active_runs(session: Session, workspace_id: str) -> float:
    """Budget still held by runs that haven't finished (their ceiling minus what they spent)."""
    rows = session.execute(
        select(Run.budget_usd, Run.spent_usd).where(
            Run.workspace_id == workspace_id,
            Run.status.in_(("queued", "running", "awaiting_approval", "synthesizing")),
        )
    ).all()
    return float(sum(max(budget - spent, 0.0) for budget, spent in rows))


def usage_summary(session: Session, workspace: Workspace) -> dict:
    spent = spent_this_month(session, workspace.id)
    reserved = reserved_by_active_runs(session, workspace.id)
    return {
        "plan": workspace.plan,
        "monthly_budget_usd": workspace.monthly_budget_usd,
        "spent_usd": round(spent, 4),
        "reserved_usd": round(reserved, 4),
        "available_usd": round(max(workspace.monthly_budget_usd - spent - reserved, 0.0), 4),
        "period_start": month_start().isoformat(),
    }


def can_afford(session: Session, workspace: Workspace, run_budget_usd: float) -> tuple[bool, dict]:
    summary = usage_summary(session, workspace)
    return summary["available_usd"] >= run_budget_usd, summary
