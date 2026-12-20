from types import SimpleNamespace

import pytest
from starlette.requests import Request

from deeptutor.api.main import app, health_live, health_ready
from tests.api.route_introspection import iter_effective_route_paths


def test_only_canonical_transport_and_resource_routes_are_registered() -> None:
    paths = set(iter_effective_route_paths(app))

    required = {
        "/api/knowledge-bases",
        "/api/mastery-paths/topics",
        "/api/notebooks",
        "/api/personas",
        "/api/sessions",
        "/api/system/runtime",
        "/api/reading/materials/{material_id}/pages/{locator}/auto-mask-boxes",
        "/api/reading/materials/{material_id}/pages/{locator}/bilingual",
        "/api/reading/materials/{material_id}/units/{locator}/render",
        "/api/reading/materials/{material_id}/pages/{locator}/region-patches",
        "/api/reading/materials/{material_id}/pages/{locator}/region-patches/refine",
        "/api/reading/materials/{material_id}/pages/{locator}/region-patches/{patch_id}/decision",
        "/files/attachments/{session_id}/{attachment_id}/{filename:path}",
        "/files/outputs/{output_path:path}",
        "/ws",
    }
    assert required <= paths

    legacy_unmounted = {
        "/api/documents",
        "/api/academic/rigor/presets",
        "/api/reading/materials/{material_id}/paper-skeleton",
        "/api/question-notebook/practice/ecosystem/zotero/detect",
        "/api/asset-studio/slides/from-paper",
        "/api/asset-studio/slides/from-cowriter/{doc_id}",
    }
    assert not (legacy_unmounted & paths)
    assert not any(path.startswith("/api/academic") for path in paths)
    assert not any(path.startswith("/api/asset-studio") for path in paths)

    side_questions = {
        "/api/chat/btw",
        "/api/chat/btw/stream",
        "/api/chat/btw/drill-tree",
        "/api/chat/btw/drill-tree/export-markdown",
        "/api/chat/btw/drill-tree/nodes",
        "/api/chat/btw/drill-tree/nodes/{node_id}",
        "/api/chat/btw/drill-tree/stream",
    }
    assert side_questions <= paths
    retired_prefixes = (
        "/api/v1",
        "/api/attachments",
        "/api/book",
        "/api/chat",
        "/api/co_writer",
        "/api/knowledge",
        "/api/learning",
        "/api/notebook",
        "/api/outputs",
    )
    assert not {
        path
        for path in paths
        if path not in side_questions
        and any(path == prefix or path.startswith(prefix + "/") for prefix in retired_prefixes)
    }
    assert "/api/system/runtime-topology" not in paths


def test_tool_consistency_and_reading_fts_preserved() -> None:
    from deeptutor.api.main import validate_tool_consistency
    from deeptutor.modules.catalog import contribution_enabled, manifests
    from deeptutor.runtime.registry.capability_registry import get_capability_registry
    from deeptutor.tools.builtin_specs import BUILTIN_TOOL_NAMES

    validate_tool_consistency()
    assert contribution_enabled("tools", "reading_fts_search") is True
    assert "reading_fts_search" in BUILTIN_TOOL_NAMES
    loaded_manifests = manifests()
    assert "co-writer" not in loaded_manifests
    assert "research" not in loaded_manifests
    assert "deep_research" not in get_capability_registry().list_capabilities()
    assert "paper_search" not in BUILTIN_TOOL_NAMES
    assert "zotero_search" not in BUILTIN_TOOL_NAMES


class _Coordinator:
    def __init__(self, healthy: bool) -> None:
        self.healthy = healthy

    async def health(self) -> bool:
        return self.healthy


@pytest.mark.asyncio
async def test_health_endpoints_distinguish_liveness_and_readiness() -> None:
    assert await health_live() == {"status": "alive"}
    state = SimpleNamespace(ready=False)
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/health/ready",
            "headers": [],
            "client": ("127.0.0.1", 1),
            "app": SimpleNamespace(state=state),
        }
    )

    not_started = await health_ready(request)
    assert not_started.status_code == 503

    state.ready = True
    state.application_container = SimpleNamespace(coordinator=_Coordinator(False))
    unavailable = await health_ready(request)
    assert unavailable.status_code == 503

    state.application_container.coordinator = _Coordinator(True)
    assert await health_ready(request) == {"status": "ready"}
