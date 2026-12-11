import asyncio
import threading

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import system
from deeptutor.services import hardware
from deeptutor.services.embedding import retrieval_advice


def test_hardware_routes_require_admin_and_are_get_only():
    app = FastAPI()
    app.include_router(system.router, prefix="/api/system")

    def denied():
        raise HTTPException(status_code=403)

    app.dependency_overrides[system.require_admin] = denied
    with TestClient(app) as client:
        for route in ("hardware", "model-recommendations", "model-profile-registry"):
            assert client.get(f"/api/system/{route}").status_code == 403
            assert client.post(f"/api/system/{route}").status_code == 405


@pytest.mark.parametrize("available_gib", [None, 16])
def test_combined_route_uses_one_probe_and_validates_preferences(monkeypatch, available_gib):
    app = FastAPI()
    app.include_router(system.router, prefix="/api/system")
    app.dependency_overrides[system.require_admin] = lambda: None
    calls = []

    def probe(home, *, refresh=False):
        calls.append(refresh)
        report = {"status": "partial", "power": {"on_battery": None, "source": "unknown"}}
        if available_gib is not None:
            report["memory"] = {
                "installed_bytes": available_gib * 2**30,
                "available_bytes": available_gib * 2**30,
                "source": "system",
                "capacity_basis": "installed_physical",
            }
            report["disk"] = {"available_bytes": 35 * 2**30, "source": "filesystem"}
        return report

    monkeypatch.setattr(retrieval_advice, "get_hardware_report", probe)
    with TestClient(app) as client:
        response = client.get(
            "/api/system/model-recommendations?refresh=true&api_cost_tier=quality&preference=speed"
        )
        assert response.status_code == 200
        assert response.json()["configuration_changed"] is False
        assert calls == [True]
        assert response.json()["api_cost_tier"] == "quality"
        assert response.json()["preference"] == "speed"
        recommendation = response.json()["recommended"]
        if available_gib is None:
            assert recommendation is None
        else:
            assert (
                recommendation["profile_id"]
                and recommendation["resource_budget"]["ram_reserve_bytes"] > 0
            )
        assert (
            client.get("/api/system/model-recommendations?api_cost_tier=auto-paid").status_code
            == 422
        )


@pytest.mark.asyncio
async def test_probe_does_not_run_on_async_event_loop(monkeypatch):
    caller = threading.get_ident()
    seen = []

    def probe(home, **kwargs):
        seen.append(threading.get_ident())
        return {"schema_version": 1}

    monkeypatch.setattr(hardware, "get_hardware_report", probe)
    assert await system.get_hardware_snapshot() == {"schema_version": 1}
    assert seen and seen[0] != caller
