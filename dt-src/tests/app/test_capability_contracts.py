"""The public SDK returns JSON-compatible capability availability contracts."""

import importlib.util
import json

import pytest

from deeptutor.app import DeepTutorApp


def test_startup_validates_and_executes_the_same_capability_registry(monkeypatch):
    from deeptutor.app.container import ApplicationContainer
    from deeptutor.runtime import capability_catalog
    from deeptutor.runtime.coordination import CoordinationSettings, MemoryCoordinator
    from deeptutor.runtime.registry import capability_registry

    catalog = capability_catalog.CapabilityCatalog()
    monkeypatch.setattr(capability_catalog, "_default_catalog", catalog)
    monkeypatch.setattr(capability_registry, "_default_registry", None)
    loads = []
    original = capability_registry.CapabilityRegistry.load_builtins

    def record_load(registry):
        loads.append(registry)
        return original(registry)

    monkeypatch.setattr(capability_registry.CapabilityRegistry, "load_builtins", record_load)
    registry = capability_registry.get_capability_registry()
    container = ApplicationContainer(
        settings=CoordinationSettings(), coordinator=MemoryCoordinator(), worker_id="test"
    )
    assert loads == [registry]
    assert container.turn_engine.capability_registry is registry
    assert registry.referenced_tools() == {
        tool for manifest in registry.get_manifests() for tool in manifest["tools_used"]
    }

    replacement = capability_catalog.CapabilityCatalog()
    monkeypatch.setattr(capability_catalog, "_default_catalog", replacement)
    assert capability_registry.get_capability_registry().catalog is replacement
    assert len(loads) == 2


def test_startup_still_rejects_missing_tools_in_enabled_plugin_manifests(monkeypatch):
    from deeptutor.api.main import validate_tool_consistency
    from deeptutor.core.capability_protocol import CapabilityManifest
    from deeptutor.runtime.registry import capability_registry, tool_registry

    registry = capability_registry.CapabilityRegistry()
    def factory():
        raise AssertionError("Startup validation must not execute the capability")

    registry.catalog.register(
        name="custom", kind="turn", factory=factory,
        manifest=CapabilityManifest(name="custom", description="", tools_used=["missing_tool"]),
    )
    monkeypatch.setattr(capability_registry, "get_capability_registry", lambda: registry)
    monkeypatch.setattr(tool_registry, "get_tool_registry", lambda: tool_registry.ToolRegistry())
    with pytest.raises(RuntimeError, match="missing_tool"):
        validate_tool_consistency()
    monkeypatch.setattr(factory, "_plugin_allowed", lambda: False, raising=False)
    validate_tool_consistency()


def test_single_capability_contract_serializes_availability() -> None:
    contract = DeepTutorApp().get_capability_contract("chat")

    assert contract["name"] == "chat"
    assert contract["availability"] == {
        "name": "chat",
        "available": True,
        "install_hint": "",
    }
    assert json.loads(json.dumps(contract))["availability"] == contract["availability"]


@pytest.mark.parametrize("visualize_available", [False, True])
def test_capability_list_preserves_optional_install_hint(
    monkeypatch: pytest.MonkeyPatch, visualize_available: bool
) -> None:
    from deeptutor.modules import catalog

    original_statuses = catalog.module_statuses

    def statuses():
        rows = original_statuses()
        for row in rows:
            if row["id"] == "visualize":
                row["ready"] = visualize_available
                row["issues"] = [] if visualize_available else ["Install visualize dependencies"]
        return rows

    monkeypatch.setattr(catalog, "module_statuses", statuses)
    contracts = DeepTutorApp().get_capability_contracts()
    by_name = {contract["name"]: contract for contract in json.loads(json.dumps(contracts))}

    assert by_name["chat"]["availability"]["available"] is True
    availability = by_name["visualize"]["availability"]
    assert availability["name"] == "visualize"
    assert availability["available"] is visualize_available
    if visualize_available:
        assert availability["install_hint"] == ""
    else:
        assert "visualize" in availability["install_hint"]
