from deeptutor.capabilities.registry import all_loop_capabilities, capability_tool_owners


def test_enabled_loop_capabilities_are_unique_and_resolve_tool_ownership():
    capabilities = all_loop_capabilities()
    names = [item.name for item in capabilities]
    assert len(names) == len(set(names)) > 0
    assert set(capability_tool_owners().values()) <= set(names)
