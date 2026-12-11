"""build_tool_view: what a turn actually ends up with, end to end."""

from __future__ import annotations

from typing import Any

import pytest

from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolResult
from deeptutor.runtime.providers.scope import ToolScope
from deeptutor.runtime.providers.view import build_tool_view
from deeptutor.runtime.registry.scoped_registry import ScopedToolRegistry
from deeptutor.runtime.registry.tool_registry import ToolRegistry


class _DeferredTool(BaseTool):
    deferred = True

    def __init__(self, name: str, provider: str) -> None:
        self._name = name
        self.provider_id = provider
        self.provider_kind = provider

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self._name,
            description=f"desc {self._name}",
            raw_parameters={"type": "object", "properties": {}},
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        return ToolResult(content="ok")


@pytest.mark.asyncio
async def test_attach_is_a_no_op_without_a_loader() -> None:
    view = await build_tool_view(base_registry=ToolRegistry(), scope=ToolScope(session_id="s"))
    live: list[dict[str, Any]] = []
    view.attach(live)
    assert live == []


@pytest.mark.asyncio
async def test_session_cache_only_loads_current_resource_overlay(monkeypatch) -> None:
    base = ToolRegistry()
    stale = _DeferredTool("old_server_search", "mcp")
    base.register(stale)
    search = _DeferredTool("pageindex_search", "pageindex")
    pages = _DeferredTool("pageindex_pages", "pageindex")
    monkeypatch.setattr(
        "deeptutor.services.session.loaded_tools.load_loaded_tools",
        lambda session_id: {stale.name, search.name},
    )
    view = await build_tool_view(
        base_registry=base,
        scope=ToolScope(session_id="s"),
        overlay_tools=[search, pages],
    )
    assert isinstance(view.registry, ScopedToolRegistry)
    assert {tool.name for tool in view.pool} == {search.name, pages.name}
    assert not (await view.registry.execute(stale.name)).success
    assert (await view.registry.execute(search.name)).success
    schemas = []
    view.attach(schemas)
    assert [schema["function"]["name"] for schema in schemas] == [search.name]
    assert view.loader is not None
    assert view.loader.load([stale.name])["unknown"] == [stale.name]
    view.loader.load([pages.name])
    assert [schema["function"]["name"] for schema in schemas] == [search.name, pages.name]
