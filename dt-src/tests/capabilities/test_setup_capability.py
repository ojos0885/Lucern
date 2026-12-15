"""Read-only setup diagnostics, scope and turn activation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from deeptutor.agents._shared.tool_composition import ToolMountFlags, compose_enabled_tools
from deeptutor.capabilities import active_loop_capabilities, any_exclusive_capability_active
from deeptutor.capabilities.setup import SETUP_TOOL_NAMES, SetupCapability
from deeptutor.capabilities.setup.binding import message_signals_setup, setup_gaps
from deeptutor.capabilities.setup.tools import InspectSetupTool
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.registry.tool_registry import get_tool_registry
from deeptutor.services.config.settings_spec import setting_specs


@pytest.fixture
def isolated_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Route every settings read/write for this test into ``tmp_path``.

    Both roots are redirected because the two scopes genuinely live in
    different places: personal rows resolve through the path service, global
    rows through the runtime settings directory. A test that redirected only
    one would write the developer's real configuration.
    """
    from deeptutor.services.config import model_catalog, runtime_settings
    from deeptutor.services.path_service import PathService
    from deeptutor.services.settings import interface_settings

    user_root = tmp_path / "user"
    global_settings = tmp_path / "global" / "settings"
    global_settings.mkdir(parents=True, exist_ok=True)
    service = PathService(workspace_root=user_root)

    monkeypatch.setattr(interface_settings, "get_path_service", lambda: service)
    monkeypatch.setattr(model_catalog, "get_path_service", lambda: service)
    monkeypatch.setattr(runtime_settings, "_global_settings_dir", lambda: global_settings)
    return tmp_path


def test_every_spec_row_is_readable_and_offers_choices(isolated_settings: Path) -> None:
    specs = setting_specs()
    assert specs, "the spec table must not be empty"
    for key, spec in specs.items():
        assert spec.key == key
        assert spec.scope in {"personal", "global"}
        assert spec.effect in {"instant", "restart", "reindex"}
        assert spec.label and spec.summary
        spec.read()
        spec.choices()


@pytest.mark.asyncio
async def test_inspect_reports_rows_and_gaps(isolated_settings: Path) -> None:
    result = await InspectSetupTool().execute()

    payload = json.loads(result.content)
    assert result.success
    assert set(payload) == {"settings", "gaps"}
    keys = {row["key"] for row in payload["settings"]}
    assert "interface.language" in keys
    assert "document_parsing.engine" in keys
    for row in payload["settings"]:
        assert "effect" in row and "scope" in row and "options" in row


@pytest.mark.asyncio
async def test_inspect_filters_by_area(isolated_settings: Path) -> None:
    result = await InspectSetupTool().execute(area="interface")

    payload = json.loads(result.content)
    assert {row["area"] for row in payload["settings"]} == {"interface"}


@pytest.mark.parametrize(
    "message",
    [
        "把界面语言切成中文",
        "界面换成英文吧",
        "帮我配置一下 DeepTutor",
        "能不能换个解析引擎",
        "我想改用别的嵌入模型",
        "switch the chat model to something faster",
        "install a better pdf parser",
        "set up web search for me",
    ],
)
def test_activates_on_a_configuration_request(message: str) -> None:
    assert message_signals_setup(message)


@pytest.mark.parametrize(
    "message",
    [
        "这个配置文件太大了打不开",
        "change the subject please",
        "帮我总结这篇论文",
        "用中文回答我",
        "模型是怎么训练的？",
        "下载这篇论文的 PDF",
        "这个引擎的原理是什么",
        "search for papers about transformers",
        "解释一下 embedding 的原理",
        "",
    ],
)
def test_stays_out_of_unrelated_turns(message: str) -> None:
    assert not message_signals_setup(message)


def test_explicit_selection_activates_without_an_intent_match(
    isolated_settings: Path,
) -> None:
    context = UnifiedContext(
        user_message="hello",
        active_capability="setup",
        conversation_history=[{"role": "user", "content": "hi"}],
    )

    assert SetupCapability().is_active(context)


def test_capability_is_additive_not_exclusive() -> None:
    """A configuration request often arrives mid-task; the turn keeps its tools."""
    assert not getattr(SetupCapability(), "exclusive_tools", False)


def test_setup_tools_reach_the_turns_tool_surface(isolated_settings: Path) -> None:
    """The wiring test: registry → active capability → composed tool list.

    Registering the capability and registering its tools are two separate
    steps, and getting either wrong leaves the model with a prompt telling it
    to call tools it cannot see.
    """
    context = UnifiedContext(
        user_message="把界面语言切成中文",
        conversation_history=[{"role": "user", "content": "hi"}],
    )
    active = active_loop_capabilities(context)
    assert any(cap.name == "setup" for cap in active)

    composed = compose_enabled_tools(
        registry=get_tool_registry(),
        requested_tools=["web_search"],
        optional_whitelist=["web_search"],
        mount_flags=ToolMountFlags(),
        capability_owned=tuple(name for cap in active for name in cap.owned_tools),
        exclusive=any_exclusive_capability_active(context),
    )

    assert set(SETUP_TOOL_NAMES).issubset(composed)
    assert "web_search" in composed, "additive: the turn keeps its normal surface"


def test_setup_tools_stay_off_an_unrelated_turn(isolated_settings: Path) -> None:
    context = UnifiedContext(
        user_message="帮我总结这篇论文",
        conversation_history=[{"role": "user", "content": "hi"}],
    )
    active = active_loop_capabilities(context)

    assert not any(cap.name == "setup" for cap in active)
    composed = compose_enabled_tools(
        registry=get_tool_registry(),
        requested_tools=["web_search"],
        optional_whitelist=["web_search"],
        mount_flags=ToolMountFlags(),
        capability_owned=tuple(name for cap in active for name in cap.owned_tools),
        exclusive=any_exclusive_capability_active(context),
    )
    assert not set(SETUP_TOOL_NAMES) & set(composed)


def test_owned_tools_match_the_registered_names() -> None:
    assert SetupCapability().owned_tools == SETUP_TOOL_NAMES == ("inspect_setup",)
    for removed in ("apply_setting", "run_setup_job", "request_credential"):
        assert get_tool_registry().get(removed) is None


def test_the_first_run_offer_is_not_spent_by_an_ordinary_request(
    isolated_settings: Path,
) -> None:
    """Only an ``intro`` activation may consume the once-ever proactive offer.

    Marking it from every setup turn meant the first time a user asked for
    anything at all ("change the theme") the offer was silently used up, and an
    install that genuinely needed help was never offered any.
    """
    from deeptutor.capabilities.setup.binding import setup_activation

    capability = SetupCapability()
    asked = UnifiedContext(
        user_message="把界面主题换成暗色",
        conversation_history=[{"role": "user", "content": "hi"}],
    )
    assert setup_activation(asked) == "intent"
    capability.system_block(asked, language="zh", prompts={})

    fresh = UnifiedContext(user_message="你好", conversation_history=[])
    assert setup_activation(fresh) == "intro", "the first-run offer must still be available"


def test_first_run_academic_turn_does_not_mount_inspect_setup(isolated_settings: Path) -> None:
    """First-run study questions must not mount inspect_setup or mutate Turn-1/2 tool prefixes."""
    context = UnifiedContext(
        user_message="请直接讲解：特征值和特征向量的本质直觉是什么？",
        conversation_history=[],
    )
    assert setup_gaps(), "fixture expects missing gaps on fresh install"
    assert not SetupCapability().is_active(context)
    active = active_loop_capabilities(context)
    assert not any(cap.name == "setup" for cap in active)
    composed = compose_enabled_tools(
        registry=get_tool_registry(),
        requested_tools=["web_search"],
        optional_whitelist=["web_search"],
        mount_flags=ToolMountFlags(),
        capability_owned=tuple(name for cap in active for name in cap.owned_tools),
        exclusive=any_exclusive_capability_active(context),
    )
    assert "inspect_setup" not in composed


def test_the_first_run_offer_is_spent_once(isolated_settings: Path) -> None:
    from deeptutor.capabilities.setup.binding import setup_activation

    capability = SetupCapability()
    first = UnifiedContext(user_message="你好", conversation_history=[])
    assert setup_activation(first) == "intro"
    block = capability.system_block(first, language="en", prompts={})
    assert block is not None
    assert "first conversation" in block.content
    assert "missing" in block.content
    assert "Do not call `inspect_setup`" in block.content

    second = UnifiedContext(user_message="你好", conversation_history=[])
    assert setup_activation(second) == "", "the offer must not repeat every new chat"


def test_concurrent_preference_writes_do_not_lose_updates(isolated_settings: Path) -> None:
    """``interface.json`` is a read-modify-write on a shared document.

    Unlocked, twelve concurrent writers left two of their fields on disk — the
    rest were overwritten by whichever writer had read an older snapshot.
    """
    from concurrent.futures import ThreadPoolExecutor
    import json as json_module

    from deeptutor.services.settings.interface_settings import (
        _interface_settings_file,
        set_ui_setting,
    )

    def writer(index: int) -> None:
        for _ in range(20):
            set_ui_setting(f"probe_{index}", index)

    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(writer, range(12)))

    stored = json_module.loads(_interface_settings_file().read_text(encoding="utf-8"))
    assert {f"probe_{i}" for i in range(12)} <= set(stored)


def test_system_block_names_the_installs_gaps(isolated_settings: Path) -> None:
    context = UnifiedContext(user_message="帮我配置一下 DeepTutor")

    block = SetupCapability().system_block(context, language="zh", prompts={})

    assert block is not None
    assert "missing" in block.content
    assert setup_gaps(), "a fresh install has gaps, so the block should list them"


@pytest.mark.asyncio
async def test_member_inspection_does_not_open_deployment_configuration(
    isolated_settings, monkeypatch
):
    from types import SimpleNamespace

    from deeptutor.capabilities.setup import access
    from deeptutor.services.config import model_catalog

    monkeypatch.setattr(
        access, "get_current_user", lambda: SimpleNamespace(id="student", is_admin=False)
    )
    monkeypatch.setattr(
        model_catalog,
        "get_model_catalog_service",
        lambda: pytest.fail("deployment catalog was opened"),
    )
    payload = json.loads((await InspectSetupTool().execute()).content)
    assert payload["settings"] and {row["scope"] for row in payload["settings"]} == {"personal"}
    assert payload["gaps"] == []
