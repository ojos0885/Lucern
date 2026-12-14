"""Unit & integration tests for Lucern v1.1.0 inline interactive visuals and gating."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.agents._shared.tool_composition import ToolMountFlags, compose_enabled_tools
from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.inline_visual_drafts import (
    INLINE_VISUAL_DRAFT_TRACE_KIND,
    InlineVisualDraftEmitter,
    build_inline_visual_preview,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.services.session.event_preview import compact_trace_preview
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.visualizers.inline_gating import (
    LOCAL_ALLOWED_VISUALIZERS,
    has_explicit_visual_request,
    is_pure_text_lookup_query,
    resolve_inline_visuals_gate,
)
from deeptutor.visualizers.protocol import VISUALIZE_MODE_KEY
from deeptutor.visualizers.registry import get_visualizer_registry
from deeptutor.visualizers.tool import ShowInlineVisualTool, VisualizeGuideTool


class _FakeStream:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def progress(
        self,
        content: str,
        *,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "type": "progress",
                "content": content,
                "source": source,
                "stage": stage,
                "metadata": dict(metadata or {}),
            }
        )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("帮我画个图解释弹簧振子的阻尼变化", True),
        ("Draw an interactive diagram of Fourier series convergence", True),
        ("请做一个可视化滑块演示正态分布均值和方差", True),
        ("What is the definition of conditional probability on page 12?", False),
        ("请帮我翻译这段摘要", False),
    ],
)
def test_explicit_visual_request_detection(text: str, expected: bool) -> None:
    assert has_explicit_visual_request(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("这个定理在第几页？", True),
        ("Please proofread this paragraph for typos.", True),
        ("帮我翻译一下这句话成英文", True),
        ("不要画图，直接用文字讲清楚贝叶斯定理", True),
        ("解释一下为什么共振频率下振幅最大", False),
    ],
)
def test_pure_text_lookup_detection(text: str, expected: bool) -> None:
    assert is_pure_text_lookup_query(text) is expected


def test_model_tier_gating_matrix() -> None:
    # Frontier default ON for conceptual/mechanism queries
    ctx_frontier = UnifiedContext(
        user_message="为什么阻尼系数增大时振荡会从欠阻尼变成过阻尼？",
        metadata={"_model_tier": "frontier"},
    )
    dec_frontier = resolve_inline_visuals_gate(ctx_frontier)
    assert dec_frontier.enabled is True
    assert dec_frontier.tier == "frontier"
    assert dec_frontier.allowed_visualizers == ()

    # Mid tier default ON for conceptual queries
    ctx_mid = UnifiedContext(
        user_message="Explain how learning rate affects gradient descent convergence.",
        metadata={"_model_tier": "mid"},
    )
    dec_mid = resolve_inline_visuals_gate(ctx_mid)
    assert dec_mid.enabled is True
    assert dec_mid.tier == "mid"

    # Local 7B-14B default OFF to avoid context bloat & mis-triggering
    ctx_local_default = UnifiedContext(
        user_message="为什么傅里叶级数在间断点附近会有吉布斯现象？",
        metadata={"_model_tier": "local_7b_14b"},
    )
    dec_local_off = resolve_inline_visuals_gate(ctx_local_default)
    assert dec_local_off.enabled is False
    assert dec_local_off.reason == "disabled_local_default"

    # Local 7B-14B turns ON only on explicit visual request, limited to light formats
    ctx_local_explicit = UnifiedContext(
        user_message="帮我画个交互图演示正弦波叠加",
        metadata={"_model_tier": "local_7b_14b"},
    )
    dec_local_on = resolve_inline_visuals_gate(ctx_local_explicit)
    assert dec_local_on.enabled is True
    assert dec_local_on.reason == "local_explicit_request"
    assert dec_local_on.allowed_visualizers == LOCAL_ALLOWED_VISUALIZERS

    # Pure text lookup blocked even on frontier
    ctx_lookup = UnifiedContext(
        user_message="条件概率的定义在教材第几页？",
        metadata={"_model_tier": "frontier"},
    )
    dec_lookup = resolve_inline_visuals_gate(ctx_lookup)
    assert dec_lookup.enabled is False
    assert dec_lookup.reason == "disabled_lookup"

    # Explicit user text-only opt-out overrides even visual words
    ctx_opt_out = UnifiedContext(
        user_message="不要画图，只用文字解释一下傅里叶变换",
        metadata={"_model_tier": "frontier"},
    )
    dec_opt_out = resolve_inline_visuals_gate(ctx_opt_out)
    assert dec_opt_out.enabled is False
    assert dec_opt_out.reason == "disabled_user_text_only"

    # Standalone visualize mode, partner, and quiz capabilities stay disabled
    assert (
        resolve_inline_visuals_gate(
            UnifiedContext(user_message="Explain waves", metadata={VISUALIZE_MODE_KEY: True})
        ).enabled
        is False
    )
    assert (
        resolve_inline_visuals_gate(
            UnifiedContext(user_message="Explain waves", metadata={"partner_id": "p1"})
        ).enabled
        is False
    )
    assert (
        resolve_inline_visuals_gate(
            UnifiedContext(user_message="Explain waves", active_capability="quiz")
        ).enabled
        is False
    )


@pytest.mark.asyncio
async def test_visualize_guide_lazy_loads_specs_and_geometry_motherboards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = VisualizeGuideTool()
    reg = get_visualizer_registry()

    res_auto = await tool.execute(kind="auto", _visualizer_registry=reg, _language="zh")
    assert res_auto.success is True
    assert "window.sendPrompt" in res_auto.content
    assert "loading_messages" in res_auto.content
    assert "html" in res_auto.content

    res_geom = await tool.execute(kind="geometry", _visualizer_registry=reg, _language="en")
    assert res_geom.success is True
    assert "lucern.geom.v1" in res_geom.content
    assert res_geom.metadata["motherboard_count"] >= 35
    assert "mb_normal_distribution_sigma" in res_geom.content

    # Offline mode omits geogebra
    monkeypatch.setenv("LUCERN_OFFLINE_MODE", "1")
    res_offline = await tool.execute(kind="auto", _visualizer_registry=reg, _language="en")
    assert "geogebra" not in res_offline.metadata["available_visualizers"]

    # Local tier allowed_visualizers restricts list
    res_local = await tool.execute(
        kind="auto",
        _visualizer_registry=reg,
        _allowed_visualizers=list(LOCAL_ALLOWED_VISUALIZERS),
    )
    assert set(res_local.metadata["available_visualizers"]).issubset(set(LOCAL_ALLOWED_VISUALIZERS))


@pytest.mark.asyncio
async def test_show_inline_visual_html_and_geometry_motherboard_and_repair() -> None:
    tool = ShowInlineVisualTool()
    defn = tool.get_definition()
    param_names = [p.name for p in defn.parameters]
    # Streaming skeleton fields MUST precede payload in schema order
    assert param_names.index("title") < param_names.index("payload")
    assert param_names.index("loading_messages") < param_names.index("payload")

    reg = get_visualizer_registry()
    ctx = UnifiedContext(user_message="解释正弦波相位变化", metadata={"lang": "zh"})

    # 1) Valid interactive HTML widget commits inline_visual envelope
    html_payload = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>body{font-family:system-ui;padding:12px;}#val{font-weight:600;}</style>"
        "</head><body><div id='app'><h2>Sine Wave</h2>"
        "<label for='amp'>Amplitude</label>"
        "<input id='amp' aria-label='Amplitude' type='range' min='1' max='5' value='2'>"
        "<span id='val'>2</span>"
        "<button id='reset' type='button'>Reset</button>"
        "<button id='ask' type='button'>Ask</button></div>"
        "<script>"
        "const amp=document.getElementById('amp');const val=document.getElementById('val');"
        "amp.addEventListener('input',()=>{val.textContent=amp.value;});"
        "document.getElementById('reset').addEventListener('click',()=>{amp.value='2';val.textContent='2';});"
        "document.getElementById('ask').addEventListener('click',()=>{"
        "window.sendPrompt('为什么振幅变大周期不变？',{amp:Number(amp.value)});});"
        "</script></body></html>"
    )
    res_ok = await tool.execute(
        visualizer="html",
        title="正弦波振幅与周期",
        description="拖动滑块观察振幅变化",
        alt_text="交互式正弦波演示",
        loading_messages=["正在建立坐标系..."],
        payload=html_payload,
        _visualize_context=ctx,
        _visualizer_registry=reg,
    )
    assert res_ok.success is True
    env = res_ok.metadata.get("inline_visual")
    assert isinstance(env, dict)
    assert env["render_type"] == "html"
    assert env["presentation"]["title"] == "正弦波振幅与周期"
    assert len(ctx.metadata.get("_inline_visuals") or []) == 1

    # 2) Geometry motherboard JSON passes through geom_interceptor
    from deeptutor.learning.atlas.kit_v2.geom_motherboards import LIST_MOTHERBOARD_IDS

    ctx_geom = UnifiedContext(user_message="画一个几何图", metadata={"lang": "zh"})
    mb_id = LIST_MOTHERBOARD_IDS[0]
    res_geom = await tool.execute(
        visualizer="html",
        title="确定性几何主板图",
        description="几何约束精确求解",
        alt_text="几何图形",
        payload=json.dumps({"motherboard_id": mb_id}, ensure_ascii=False),
        _visualize_context=ctx_geom,
        _visualizer_registry=reg,
    )
    assert res_geom.success is True
    assert res_geom.metadata["geom_intercepted"] is True
    assert res_geom.metadata["motherboard_id"] == mb_id
    assert "<svg" in res_geom.metadata["inline_visual"]["payload"]["data"]

    # 3) Local tier rejects disallowed heavy visualizers
    res_blocked = await tool.execute(
        visualizer="geogebra",
        title="Blocked",
        description="Blocked",
        alt_text="Blocked",
        payload="A=(0,0)",
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _allowed_visualizers=list(LOCAL_ALLOWED_VISUALIZERS),
    )
    assert res_blocked.success is False
    assert "not enabled for the current model tier" in res_blocked.content

    # 4) 2-round repair -> Round 3 honest degradation via geom_interceptor
    ctx_deg = UnifiedContext(user_message="画一个非法几何图", metadata={"lang": "zh"})
    bad_geom = json.dumps({"schema_version": "lucern.geom.v1", "nodes": [{"id": "A", "op": "nope"}]})
    r1 = await tool.execute(
        visualizer="html",
        title="Bad Geom",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx_deg,
        _visualizer_registry=reg,
    )
    assert r1.success is False
    r2 = await tool.execute(
        visualizer="html",
        title="Bad Geom",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx_deg,
        _visualizer_registry=reg,
    )
    assert r2.success is False
    r3 = await tool.execute(
        visualizer="html",
        title="Bad Geom",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx_deg,
        _visualizer_registry=reg,
    )
    assert r3.success is True
    assert r3.metadata["honest_degradation"] is True
    assert 'data-honest-degradation="true"' in r3.metadata["inline_visual"]["payload"]["data"]


@pytest.mark.asyncio
async def test_inline_visual_draft_emitter_streams_skeleton_and_dedupes() -> None:
    stream = _FakeStream()
    emitter = InlineVisualDraftEmitter(
        stream=stream,
        source="chat",
        stage="exploring",
        metadata={"turn_id": "t1"},
    )
    # Non-visual tool ignored
    await emitter.observe(call_id="c0", tool_name="rag", arguments='{"query":"x"}')
    assert stream.events == []

    # Partial JSON with title + visualizer + loading_messages emits skeleton
    chunk1 = '{"title": "阻尼振动曲线", "visualizer": "html", "loading_messages": ["正在建立相位坐标"'
    await emitter.observe(call_id="c1|item1", tool_name="show_inline_visual", arguments=chunk1)
    assert len(stream.events) == 1
    ev1 = stream.events[0]["metadata"]
    assert ev1["trace_kind"] == INLINE_VISUAL_DRAFT_TRACE_KIND
    assert ev1["draft_call_id"] == "c1"
    assert ev1["inline_visual_draft"]["title"] == "阻尼振动曲线"
    assert ev1["inline_visual_draft"]["loading_messages"] == ["正在建立相位坐标"]

    # Adding payload bytes without changing skeleton fields does NOT emit duplicate progress spam
    chunk2 = (
        chunk1
        + ', "正在绑定阻尼滑块"], "description": "拖动阻尼系数", "payload": "<div>'
        + ("a" * 300)
    )
    await emitter.observe(
        call_id="c1|item1", tool_name="show_inline_visual", arguments=chunk2, force=True
    )
    assert len(stream.events) == 2
    assert len(stream.events[1]["metadata"]["inline_visual_draft"]["loading_messages"]) == 2

    chunk3 = chunk2 + ("b" * 400)
    await emitter.observe(
        call_id="c1|item1", tool_name="show_inline_visual", arguments=chunk3, force=True
    )
    assert len(stream.events) == 2  # deduped!

    assert build_inline_visual_preview("{") is None


@pytest.mark.asyncio
async def test_inline_visual_persists_in_trace_preview_and_sqlite_reload(tmp_path: Path) -> None:
    envelope = {
        "schema_version": "deeptutor.visualization/v1",
        "render_type": "svg",
        "renderer": {
            "id": "svg",
            "version": "1.0.0",
            "target": "native",
            "native_renderer": "svg",
            "entry_url": "",
        },
        "payload": {"format": "svg", "data": "<svg viewBox='0 0 100 100'><circle cx='50' cy='50' r='30'/></svg>"},
        "presentation": {"title": "Unit Circle", "description": "Explore angles", "alt_text": "Unit circle"},
        "interaction": {"events": []},
        "fallback": {},
    }
    tool_result_event = {
        "type": "tool_result",
        "seq": 2,
        "source": "chat",
        "stage": "exploring",
        "content": "Inline visual rendered.",
        "metadata": {
            "tool_name": "show_inline_visual",
            "tool_call_id": "call_viz_1",
            "tool_metadata": {"inline_visual": envelope},
        },
    }
    done_event = {"type": "done", "seq": 3, "source": "chat", "stage": "done", "content": "", "metadata": {}}

    preview, omitted = compact_trace_preview([tool_result_event, done_event])
    assert not omitted
    assert any(
        ((ev.get("metadata") or {}).get("tool_metadata") or {}).get("inline_visual")
        for ev in preview
    )

    store = SQLiteSessionStore(tmp_path / "inline_viz_reload.db")
    session = await store.create_session(title="Viz Reload")
    await store.add_message(session["id"], "user", "画单位圆")
    turn = await store.create_turn(session["id"], "chat")
    await store.append_turn_event(
        turn["id"],
        {
            "type": "tool_result",
            "source": "chat",
            "stage": "exploring",
            "content": "Inline visual rendered.",
            "metadata": tool_result_event["metadata"],
        },
    )
    await store.append_turn_event(
        turn["id"],
        {
            "type": "done",
            "source": "chat",
            "stage": "done",
            "content": "",
            "metadata": {},
        },
    )
    asst_msg_id = await store.add_message(
        session["id"], "assistant", "先看单位圆的定义，再拖动角度观察。"
    )
    await store.link_turn_message(turn["id"], asst_msg_id)
    await store.update_turn_status(turn["id"], "completed")

    reloaded = await store.get_messages(session["id"])
    reloaded_asst = [m for m in reloaded if m["role"] == "assistant"][-1]
    events = reloaded_asst.get("events") or []
    assert any(
        ((ev.get("metadata") or {}).get("tool_metadata") or {}).get("inline_visual", {}).get("render_type") == "svg"
        for ev in events
    )


def test_kv_cache_zone_a_prefix_invariant_when_inline_visuals_toggle() -> None:
    """Mounting or unmounting inline visuals must NEVER mutate Zone A messages[0] SHA-256."""
    pipeline = AgenticChatPipeline(language="zh")

    ctx_with_viz = UnifiedContext(
        session_id="kv-viz-1",
        user_message="解释一下阻尼振动为什么会有临界阻尼？",
        metadata={"_model_tier": "frontier"},
    )
    ctx_without_viz = UnifiedContext(
        session_id="kv-viz-1",
        user_message="临界阻尼在教材第几页？",
        metadata={"_model_tier": "local_7b_14b"},
    )

    tools_on = compose_enabled_tools(
        registry=pipeline.tool_lookup,
        requested_tools=[],
        optional_whitelist=[],
        mount_flags=ToolMountFlags(has_inline_visuals=True),
    )
    tools_off = compose_enabled_tools(
        registry=pipeline.tool_lookup,
        requested_tools=[],
        optional_whitelist=[],
        mount_flags=ToolMountFlags(has_inline_visuals=False),
    )
    assert "visualize_guide" in tools_on and "show_inline_visual" in tools_on
    assert "visualize_guide" not in tools_off and "show_inline_visual" not in tools_off

    msgs_on = pipeline._build_loop_messages(context=ctx_with_viz, enabled_tools=tools_on)
    msgs_off = pipeline._build_loop_messages(context=ctx_without_viz, enabled_tools=tools_off)

    h_on = hashlib.sha256(str(msgs_on[0]["content"]).encode("utf-8")).hexdigest()
    h_off = hashlib.sha256(str(msgs_off[0]["content"]).encode("utf-8")).hexdigest()
    assert h_on == h_off


def test_inline_visual_draft_handles_brackets_inside_loading_messages() -> None:
    """Partial streaming JSON with math intervals like [0, 2π] must not truncate loading_messages."""
    partial = (
        '{"title": "定积分演示", "visualizer": "html", '
        '"loading_messages": ["绘制区间 [0, 2π] 上的曲线", "绑定分割数 n 滑块"], '
        '"payload": "<!doctype html><html'
    )
    preview = build_inline_visual_preview(partial)
    assert preview is not None
    assert preview["title"] == "定积分演示"
    assert preview["loading_messages"] == [
        "绘制区间 [0, 2π] 上的曲线",
        "绑定分割数 n 滑块",
    ]


def test_stamp_content_offset_marks_inline_visual_tool_result() -> None:
    """Reload interleaving requires assistant_content_offset on inline_visual tool_result events."""
    from deeptutor.services.session._turn_runtime_shared import _stamp_content_offset

    intro = "先看阻尼比对曲线的影响。\n\n"
    payload_event = {
        "type": "tool_result",
        "content": "Inline visual rendered.",
        "metadata": {
            "tool_name": "show_inline_visual",
            "tool_metadata": {
                "inline_visual": {
                    "schema_version": "deeptutor.visualization/v1",
                    "render_type": "svg",
                    "payload": {"format": "svg", "data": "<svg></svg>"},
                }
            },
        },
    }
    _stamp_content_offset(payload_event, intro)
    assert payload_event["metadata"]["assistant_content_offset"] == len(intro)


@pytest.mark.asyncio
async def test_show_inline_visual_resets_repair_attempts_between_visuals_and_respects_english() -> None:
    """Visual 2 gets a fresh repair budget after Visual 1 commits; English context degrades in English."""
    tool = ShowInlineVisualTool()
    reg = get_visualizer_registry()
    ctx = UnifiedContext(user_message="Draw two geometry diagrams", language="en", metadata={})
    bad_geom = json.dumps({"schema_version": "lucern.geom.v1", "nodes": [{"id": "A", "op": "nope"}]})
    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 60">'
        "<title>Line</title><desc>Horizontal segment</desc>"
        '<line x1="0" y1="30" x2="120" y2="30" stroke="currentColor" /></svg>'
    )

    # Visual 1: fails twice, then commits cleanly -> counter MUST reset to 0.
    r1 = await tool.execute(
        visualizer="html",
        title="Geom 1",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert r1.success is False
    r2 = await tool.execute(
        visualizer="html",
        title="Geom 1",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert r2.success is False
    r_ok = await tool.execute(
        visualizer="svg",
        title="Clean SVG 1",
        description="test",
        alt_text="test",
        payload=valid_svg,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert r_ok.success is True
    assert ctx.metadata.get("_inline_viz_repair_attempts") == 0

    # Visual 2: first failure must be Attempt 1 (NOT immediate Round 3 degradation!)
    v2_r1 = await tool.execute(
        visualizer="html",
        title="Geom 2",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert v2_r1.success is False
    assert v2_r1.metadata["attempt"] == 1
    assert v2_r1.metadata["honest_degradation"] is False

    # Drive Visual 2 to Round 3 degradation and confirm English text (not Chinese fallback)
    v2_r2 = await tool.execute(
        visualizer="html",
        title="Geom 2",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert v2_r2.success is False
    v2_r3 = await tool.execute(
        visualizer="html",
        title="Geom 2",
        description="test",
        alt_text="test",
        payload=bad_geom,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert v2_r3.success is True
    assert v2_r3.metadata["honest_degradation"] is True
    degraded_html = str(v2_r3.metadata["inline_visual"]["payload"]["data"])
    assert "几何验证未通过" not in degraded_html


@pytest.mark.asyncio
async def test_inline_visual_tools_are_trusted_internal_outputs_and_do_not_taint_turn() -> None:
    """visualize_guide and show_inline_visual must never falsely taint TurnTrust on clean turns."""
    from deeptutor.runtime.agentic.tool_dispatch import (
        dispatch_tool_calls,
        is_trusted_internal_output_tool,
    )
    from deeptutor.runtime.registry import ToolRegistry
    from deeptutor.runtime.stream_bus import StreamBus

    guide_tool = VisualizeGuideTool()
    show_tool = ShowInlineVisualTool()
    assert guide_tool.untrusted_output is False
    assert show_tool.untrusted_output is False
    assert is_trusted_internal_output_tool("visualize_guide", guide_tool) is True
    assert is_trusted_internal_output_tool("show_inline_visual", show_tool) is True
    assert is_trusted_internal_output_tool("visualize_guide") is True
    assert is_trusted_internal_output_tool("show_inline_visual") is True

    reg = ToolRegistry()
    reg.register(guide_tool)
    reg.register(show_tool)
    ctx = UnifiedContext(user_message="Draw a damped oscillator", language="en", metadata={})
    stream = StreamBus()
    viz_reg = get_visualizer_registry()

    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 60">'
        "<title>Line</title><desc>Segment</desc>"
        '<line x1="0" y1="30" x2="120" y2="30" stroke="currentColor" /></svg>'
    )
    outcome = await dispatch_tool_calls(
        tool_calls=[
            {"id": "call_vg_1", "name": "visualize_guide", "arguments": '{"kind": "auto"}'},
            {
                "id": "call_iv_1",
                "name": "show_inline_visual",
                "arguments": json.dumps(
                    {
                        "title": "Trust Test SVG",
                        "visualizer": "svg",
                        "payload": valid_svg,
                    }
                ),
            },
        ],
        registry=reg,
        context=ctx,
        stream=stream,
        source="chat",
        stage="exploring",
        iteration_index=1,
        kwarg_augmenter=lambda _name, kwargs, _ctx: {
            **kwargs,
            "_visualize_context": ctx,
            "_visualizer_registry": viz_reg,
            "_language": "en",
        },
    )
    assert ctx.runtime.trust.turn_tainted_by_untrusted_data is False
    assert len(outcome.tool_messages) == 2
    assert "_untrusted_nonce" not in outcome.tool_messages[0]
    assert "_untrusted_nonce" not in outcome.tool_messages[1]
    assert "<!doctype html>" in outcome.tool_messages[0]["content"].lower()
    assert "rendered as svg" in outcome.tool_messages[1]["content"].lower()


def test_chinese_bie_in_qubie_is_not_falsely_blocked() -> None:
    """'区别...画个交互图' contains '别' inside '区别' and must NOT trigger opt-out."""
    from deeptutor.visualizers.inline_gating import has_explicit_visual_request

    prompt = "欠阻尼、临界阻尼和过阻尼的振动曲线有什么区别？可以边讲边画个交互图让我调阻尼系数吗？"
    assert has_explicit_visual_request(prompt) is True
    decision = resolve_inline_visuals_gate(
        UnifiedContext(user_message=prompt, metadata={"_model_tier": "frontier"})
    )
    assert decision.enabled is True
    assert decision.reason == "frontier_default"


@pytest.mark.parametrize(
    "prompt",
    [
        "别给我画图，直接讲原理",
        "不用配图，纯文字解释一下",
        "don't draw a diagram, just explain gradient descent",
        "do not visualize this, keep it in plain text",
        "without any diagram, explain Bayes theorem",
    ],
)
@pytest.mark.parametrize("tier", ["frontier", "local_7b_14b"])
def test_negated_visual_requests_never_trigger_inline_visuals(prompt: str, tier: str) -> None:
    """Explicit negations override both frontier default and local explicit-request triggers."""
    from deeptutor.visualizers.inline_gating import has_explicit_visual_request

    assert has_explicit_visual_request(prompt) is False
    decision = resolve_inline_visuals_gate(
        UnifiedContext(user_message=prompt, metadata={"_model_tier": tier})
    )
    assert decision.enabled is False
    assert decision.reason == "disabled_user_text_only"


def test_why_dont_we_draw_is_not_falsely_blocked() -> None:
    """Conversational suggestion 'Why don't we draw a diagram?' still counts as explicit request."""
    from deeptutor.visualizers.inline_gating import has_explicit_visual_request

    prompt = "Why don't we draw a diagram to compare damped vs critically damped oscillations?"
    assert has_explicit_visual_request(prompt) is True
    decision = resolve_inline_visuals_gate(
        UnifiedContext(user_message=prompt, metadata={"_model_tier": "local_7b_14b"})
    )
    assert decision.enabled is True
    assert decision.reason == "local_explicit_request"


@pytest.mark.asyncio
async def test_show_inline_visual_allows_optional_metadata_and_blocks_geogebra_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """description/alt_text are optional in schema, and offline mode rejects geogebra consistently."""
    tool = ShowInlineVisualTool()
    schema = tool.get_definition().to_openai_schema()
    required_fields = set(schema["function"]["parameters"]["required"])
    assert {"title", "visualizer", "payload"}.issubset(required_fields)
    assert "description" not in required_fields
    assert "alt_text" not in required_fields

    reg = get_visualizer_registry()
    ctx = UnifiedContext(user_message="Show triangle", language="en", metadata={})
    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 60">'
        "<title>Line</title><desc>Segment</desc>"
        '<line x1="0" y1="30" x2="120" y2="30" stroke="currentColor" /></svg>'
    )
    ok_res = await tool.execute(
        visualizer="svg",
        title="Minimal SVG",
        payload=valid_svg,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert ok_res.success is True

    monkeypatch.setenv("LUCERN_OFFLINE_MODE", "1")
    offline_res = await tool.execute(
        visualizer="geogebra",
        title="Offline GGB",
        payload='{"commands":["A=(0,0)"]}',
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="en",
    )
    assert offline_res.success is False
    assert "offline mode" in offline_res.content.lower()


@pytest.mark.asyncio
async def test_show_inline_visual_auto_repairs_missing_viewport_and_legacy_cjk_fonts() -> None:
    """Live-probe regression: missing viewport meta and Microsoft YaHei auto-repair on attempt 1."""
    tool = ShowInlineVisualTool()
    reg = get_visualizer_registry()
    ctx = UnifiedContext(user_message="画个阻尼振子交互图", language="zh", metadata={})
    raw_html = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <style>
    body { font-family: "PingFang SC", "Microsoft YaHei", SimSun, sans-serif; margin: 0; }
  </style>
</head>
<body>
  <label for="z">阻尼比</label>
  <input id="z" type="range" min="0" max="2" step="0.1" value="0.5">
  <button type="button" id="rst">重置</button>
  <button type="button" onclick="window.sendPrompt('为什么？', { zeta: 0.5 })">追问</button>
  <script>document.getElementById('rst').onclick = () => {};</script>
</body>
</html>"""
    res = await tool.execute(
        visualizer="html",
        title="阻尼演示",
        payload=raw_html,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="zh",
    )
    assert res.success is True, res.content
    envelope = (res.metadata or {}).get("inline_visual") or {}
    rendered = str((envelope.get("payload") or {}).get("data") or "")
    assert 'name="viewport"' in rendered
    assert "Microsoft YaHei" not in rendered
    assert "SimSun" not in rendered
    assert ctx.metadata.get("_visualizer_audit", {}).get("attempts") == 1


@pytest.mark.asyncio
async def test_visualize_guide_auto_stays_compact_with_two_arg_sendprompt() -> None:
    """visualize_guide(kind='auto') must not emit conflicting 1-arg sendPrompt examples."""
    guide = VisualizeGuideTool()
    reg = get_visualizer_registry()
    res = await guide.execute(kind="auto", _visualizer_registry=reg, _language="zh")
    assert res.success is True
    assert "window.sendPrompt(" in res.content
    assert 'sendPrompt("short follow-up")' not in res.content
    assert len(res.content) < 2200


def test_stateful_visual_followup_gates_off_visual_redraw_unless_explicit() -> None:
    """Follow-ups carrying [当前图解参数...] / [Visual state...] stay verbal unless user asks to redraw."""
    d_zh = resolve_inline_visuals_gate(
        UnifiedContext(
            user_message="为什么阻尼变大后不振荡了？\n[当前图解参数（阻尼振动对比）: zeta=1.4, omega0=2.0]",
            metadata={"_model_tier": "mid"},
        )
    )
    assert d_zh.enabled is False
    assert d_zh.reason == "disabled_stateful_followup"

    d_en = resolve_inline_visuals_gate(
        UnifiedContext(
            user_message="Why did it stop oscillating?\n[Visual state (Oscillator): zeta=1.4]",
            metadata={"_model_tier": "frontier"},
        )
    )
    assert d_en.enabled is False
    assert d_en.reason == "disabled_stateful_followup"

    d_explicit = resolve_inline_visuals_gate(
        UnifiedContext(
            user_message="帮我再画一张相平面图\n[当前图解参数（阻尼振动对比）: zeta=1.4]",
            metadata={"_model_tier": "mid"},
        )
    )
    assert d_explicit.enabled is True


@pytest.mark.asyncio
async def test_siliconflow_reasoning_recovery_and_inline_visual_round_flag() -> None:
    """SiliconFlow maps off/minimal recovery effort to enable_thinking=False and visual round flag toggles cleanly."""
    from deeptutor.runtime.agentic.client import build_provider_extra_kwargs

    off_kwargs = build_provider_extra_kwargs(
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        reasoning_effort="none",
    )
    assert off_kwargs == {"extra_body": {"enable_thinking": False}}

    default_kwargs = build_provider_extra_kwargs(
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        reasoning_effort=None,
    )
    assert default_kwargs == {}

    ctx = UnifiedContext(user_message="画个图", language="zh", metadata={})
    reg = get_visualizer_registry()
    guide = VisualizeGuideTool()
    res_g = await guide.execute(
        kind="auto", _visualize_context=ctx, _visualizer_registry=reg, _language="zh"
    )
    assert res_g.success is True
    assert ctx.metadata.get("_inline_visual_round_active") is True

    show = ShowInlineVisualTool()
    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 60">'
        "<title>Line</title><desc>Segment</desc>"
        '<line x1="0" y1="30" x2="120" y2="30" stroke="currentColor" /></svg>'
    )
    res_s = await show.execute(
        visualizer="svg",
        title="Line",
        payload=valid_svg,
        _visualize_context=ctx,
        _visualizer_registry=reg,
        _language="zh",
    )
    assert res_s.success is True
    assert "_inline_visual_round_active" not in ctx.metadata


def test_negated_redraw_phrases_never_bypass_text_only_or_stateful_followup_gate() -> None:
    """Live-cloud regression: '不用重新画图' must disable visual tools instead of matching '画图'."""
    negated_cases = (
        "不用重新画图，直接结合当前参数给我讲一下。",
        "[当前图解参数: 阻尼比 ζ=0.15, 固有频率 ω0=2.0 rad/s]\n为什么曲线还在震荡？不用重新画图，直接讲一下。",
        "不要再给我重新画个交互图，只用文字说明结论。",
        "别另画新图了，继续解释刚才的公式。",
        "Please don't redraw the diagram; just explain the current state.",
    )
    for msg in negated_cases:
        assert has_explicit_visual_request(msg) is False, msg
        dec = resolve_inline_visuals_gate(
            UnifiedContext(user_message=msg, metadata={"_model_tier": "frontier"})
        )
        assert dec.enabled is False, msg
        assert dec.reason == "disabled_user_text_only", msg

    # Positive controls must still trigger visual tools
    for msg in ("帮我重新画个交互图演示阻尼振动", "别的问题先放一边，帮我画个图看看"):
        assert has_explicit_visual_request(msg) is True, msg
        dec = resolve_inline_visuals_gate(
            UnifiedContext(user_message=msg, metadata={"_model_tier": "frontier"})
        )
        assert dec.enabled is True, msg


def test_validate_and_audit_visualization_auto_strips_legacy_cjk_fonts_on_attempt_1() -> None:
    """Live-cloud regression: valid HTML widgets with fallback 'Microsoft YaHei' pass Attempt 1 cleanly."""
    from deeptutor.agents.visualize.utils import validate_and_audit_visualization

    html_with_yahei = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <style>
    body { font-family: system-ui, "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--dt-bg, #f7f5f0); }
  </style>
</head>
<body>
  <label for="z">阻尼比 ζ</label>
  <input id="z" type="range" min="0.1" max="2" step="0.05" value="0.5">
  <button type="button" id="rst">重置</button>
  <svg viewBox="0 0 400 200"><path d="M0,100 L400,100" stroke="#222" /></svg>
  <script>document.getElementById('rst').onclick = () => {};</script>
</body>
</html>"""
    report = validate_and_audit_visualization("html", html_with_yahei, attempt=1, lang="zh")
    assert report.ok is True, report.error
    assert report.auto_repaired is True
    assert "Microsoft YaHei" not in report.normalized_payload
    assert 'name="viewport"' in report.normalized_payload
