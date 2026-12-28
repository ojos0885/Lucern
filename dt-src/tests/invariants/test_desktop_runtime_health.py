"""Leader election is a requirement only for a coordinated runtime."""

from types import SimpleNamespace

import pytest

from deeptutor.api.routers.system import get_runtime_status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "workers", "leader", "healthy"),
    [
        ("memory", 1, None, None),
        ("memory", 1, "local", None),
        ("memory", 2, None, False),
        ("redis", 1, None, False),
        ("redis", 2, None, False),
        ("redis", 2, "worker-b", True),
    ],
)
async def test_runtime_reports_election_only_when_required(
    mode: str, workers: int, leader: str | None, healthy: bool | None
) -> None:
    async def runtime_report():
        return {
            "worker_id": "worker-a",
            "worker_count": workers,
            "coordination_mode": mode,
            "redis_configured": mode == "redis",
            "redis_status": "ok" if mode == "redis" else "not_configured",
            "leader_id": leader,
            "lease_ttl_seconds": 30,
            "renew_interval_seconds": 10,
            "recovery_interval_seconds": 5,
        }

    state = SimpleNamespace(application_container=SimpleNamespace(runtime_report=runtime_report))
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    result = await get_runtime_status(request)
    assert result.leader_healthy is healthy
    assert result.leader_id == leader
