"""Assigning tools preserves the ordinary built-in tool catalog."""

import pytest

from deeptutor.api.utils import tool_options as tool_options_mod


@pytest.mark.asyncio
async def test_optional_tool_filter_is_explicit_and_does_not_change_default() -> None:
    """Partner policy must not leak into the shared admin grant catalog."""

    complete = await tool_options_mod.build_tool_options()
    restricted = await tool_options_mod.build_tool_options(optional_tools={"reason"})

    complete_names = {row["name"] for row in complete["tools"]}
    assert "reason" in complete_names
    assert "web_search" in complete_names
    assert {row["name"] for row in restricted["tools"]} == {"reason"}
