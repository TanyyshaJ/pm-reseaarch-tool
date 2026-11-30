import asyncio

from sqlalchemy import func, select

from app.db import session_scope
from app.models import UsageEntry, Workspace
from app.pipeline import execute_run
from tests.conftest import signup

BRIEF = {
    "industry": "Voice AI",
    "segment": "Contact-center voice agents",
    "depth": "quick",
    "modules": ["market_research", "competitors"],
    "known_competitors": ["PolyAI"],
}


def test_signup_login_me(client):
    headers = signup(client)
    me = client.get("/api/me", headers=headers).json()
    assert me["user"]["email"] == "pm@example.com"
    assert me["usage"]["monthly_budget_usd"] == 25.0
    assert client.post("/api/auth/signup", json={"email": "PM@example.com", "password": "another one"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "pm@example.com", "password": "wrong pass"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "pm@example.com", "password": "correct horse"}).status_code == 200
    assert client.get("/api/me").status_code == 401


def test_scout_uses_shared_cache_across_workspaces(client, fresh_db):
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    first = client.post("/api/intake/scout", json={"industry": "Voice AI"}, headers=a).json()
    assert first["from_cache"] is False and first["spent_usd"] > 0
    assert first["options"]["segments"] and first["options"]["angles"]
    second = client.post("/api/intake/scout", json={"industry": "voice  ai!"}, headers=b).json()
    assert second["from_cache"] is True and second["spent_usd"] == 0
    assert [c["purpose"] for c in fresh_db.calls] == ["scout"]


def test_full_run_with_checkpoint(client, fresh_db):
    headers = signup(client)
    plan = client.post("/api/plan", json={"brief": BRIEF, "checkpoint": True}, headers=headers).json()
    assert plan["affordable"] and plan["plan"]["checkpoint"] is True
    run = client.post("/api/runs", json={"brief": BRIEF, "checkpoint": True}, headers=headers).json()
    assert run["status"] == "queued"

    asyncio.run(execute_run(run["id"]))
    state = client.get(f"/api/runs/{run['id']}", headers=headers).json()
    assert state["status"] == "awaiting_approval"
    names = [c["name"] for c in state["competitor_candidates"]]
    assert names[0] == "PolyAI"  # user-named competitors come first
    assert len(names) == 7

    approved = names[:3]
    r = client.post(f"/api/runs/{run['id']}/approve", json={"competitors": approved}, headers=headers)
    assert r.json()["status"] == "queued"
    asyncio.run(execute_run(run["id"]))

    report = client.get(f"/api/runs/{run['id']}/report", headers=headers).json()
    assert report["run"]["status"] == "done"
    modules = {r["module"] for r in report["reports"]}
    assert modules == {"summary", "market_research", "competitors"}
    entities = {f["entity"] for f in report["findings"] if f["module"] == "competitors"}
    assert entities == set(approved)
    assert all(f["sources"] for f in report["findings"])
    assert report["run"]["spent_usd"] > 0
    with session_scope() as s:
        metered = s.scalar(select(func.sum(UsageEntry.cost_usd)).where(UsageEntry.run_id == run["id"]))
    assert abs(metered - report["run"]["spent_usd"]) < 1e-4  # API rounds to 4 decimals
    events = client.get(f"/api/runs/{run['id']}/events", headers=headers).json()
    assert events[-1]["kind"] == "done"


def test_competitor_profiles_cached_for_next_run(client, fresh_db):
    headers = signup(client)
    for _ in range(2):
        run = client.post("/api/runs", json={"brief": {**BRIEF, "modules": ["competitors"]}, "checkpoint": False},
                          headers=headers).json()
        asyncio.run(execute_run(run["id"]))
        assert client.get(f"/api/runs/{run['id']}", headers=headers).json()["status"] == "done"
    research_calls = [c for c in fresh_db.calls if c["purpose"] == "research"]
    assert len(research_calls) == 5  # second run reused all five profiles from the shared cache


def test_workspace_isolation(client):
    a = signup(client, "a@example.com")
    b = signup(client, "b@example.com")
    run = client.post("/api/runs", json={"brief": BRIEF}, headers=a).json()
    assert client.get(f"/api/runs/{run['id']}", headers=b).status_code == 404
    assert client.get(f"/api/runs/{run['id']}/report", headers=b).status_code == 404
    assert client.post(f"/api/runs/{run['id']}/cancel", headers=b).status_code == 404
    assert client.get("/api/runs", headers=b).json() == []


def test_usage_limit_blocks_run_before_it_starts(client):
    headers = signup(client)
    with session_scope() as s:
        s.scalar(select(Workspace)).monthly_budget_usd = 1.0
    r = client.post("/api/runs", json={"brief": BRIEF}, headers=headers)
    assert r.status_code == 402
    assert client.post("/api/plan", json={"brief": BRIEF}, headers=headers).json()["affordable"] is False


def test_active_runs_reserve_budget(client):
    headers = signup(client)
    with session_scope() as s:
        s.scalar(select(Workspace)).monthly_budget_usd = 3.0
    assert client.post("/api/runs", json={"brief": BRIEF}, headers=headers).status_code == 201
    # The first queued run holds its $2 ceiling, so a second one no longer fits.
    assert client.post("/api/runs", json={"brief": BRIEF}, headers=headers).status_code == 402


def test_cancel_stops_run(client):
    headers = signup(client)
    run = client.post("/api/runs", json={"brief": BRIEF, "checkpoint": False}, headers=headers).json()
    assert client.post(f"/api/runs/{run['id']}/cancel", headers=headers).json()["status"] == "cancelled"
    asyncio.run(execute_run(run["id"]))
    assert client.get(f"/api/runs/{run['id']}", headers=headers).json()["status"] == "cancelled"
