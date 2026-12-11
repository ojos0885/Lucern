"""Unit and contract tests for M10 structured_output, Fix 6C, B3/B10/B13/B14, Patch #1/#11, and heavy capabilities."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from pydantic import BaseModel
import pytest

from deeptutor.agents._shared.json_output import extract_json_object
from deeptutor.agents.visualize import capability as viz_cap
from deeptutor.agents.visualize import utils as viz_utils
from deeptutor.core.context import UnifiedContext
from deeptutor.eval.judges import binary_vote
from deeptutor.reading import ink_lasso_ai, socratic_drill
from deeptutor.runtime.agentic.labeled_step import run_labeled_step
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm import capabilities as cap_mod
from deeptutor.services.llm import model_tier as mt_mod
from deeptutor.services.llm import portable_gbnf, structured_output
from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider


@pytest.fixture(autouse=True)
def _clean_runtime_caches():
    with cap_mod._runtime_rf_lock:
        cap_mod._RUNTIME_DISABLED_RESPONSE_FORMAT.clear()
    mt_mod.get_model_tier_circuit_breaker().reset()
    yield
    with cap_mod._runtime_rf_lock:
        cap_mod._RUNTIME_DISABLED_RESPONSE_FORMAT.clear()
    mt_mod.get_model_tier_circuit_breaker().reset()


def test_fix6c_supports_vision_text_only_vs_vl_models() -> None:
    text_only_models = (
        "Pro/deepseek-ai/DeepSeek-V3",
        "deepseek/deepseek-chat",
        "deepseek-flash",
        "deepseek-chat",
        "deepseek-reasoner",
        "deepseek-r1",
        "Pro/Qwen/Qwen2.5-72B-Instruct",
        "alibaba/qwen-turbo",
        "qwq-32b",
    )
    for binding in ("openai", "openrouter", "custom", "siliconflow"):
        for model in text_only_models:
            assert cap_mod.supports_vision(binding, model) is False, (
                f"Expected supports_vision({binding!r}, {model!r}) == False"
            )
        assert cap_mod.supports_vision(binding, "Pro/Qwen/Qwen2.5-VL-7B-Instruct") is True


def test_b10_mode_granular_response_format_cache_and_local_gemma_deepseek() -> None:
    # Mode-granular runtime disable: disabling json_object on lm_studio does NOT block json_schema
    cap_mod.disable_response_format_at_runtime(
        "lm_studio",
        "qwen2.5-7b-instruct",
        mode="json_object",
        base_url="http://127.0.0.1:1234/v1",
    )
    assert (
        cap_mod.supports_response_format(
            "lm_studio",
            "qwen2.5-7b-instruct",
            mode="json_object",
            base_url="http://127.0.0.1:1234/v1",
        )
        is False
    )
    assert (
        cap_mod.supports_response_format(
            "lm_studio",
            "qwen2.5-7b-instruct",
            mode="json_schema",
            base_url="http://127.0.0.1:1234/v1",
        )
        is True
    )

    # Local ollama allows response_format for deepseek-r1:14b & gemma3:12b
    assert cap_mod.supports_response_format("ollama", "deepseek-r1:14b") is True
    assert cap_mod.supports_response_format("ollama", "gemma3:12b") is True

    # Legacy 2-arg call for lm_studio + gemma-4-e2b stays False, while json_schema is True
    assert cap_mod.supports_response_format("lm_studio", "gemma-4-e2b") is False
    assert cap_mod.supports_response_format("lm_studio", "gemma-4-e2b", mode="json_schema") is True


def test_b3_ollama_native_http400_fallback_and_labeled_step_catch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = OpenAICompatProvider(
        api_key="ollama",
        api_base="http://127.0.0.1:11434/v1",
        default_model="qwen3:8b",
        provider_name="ollama",
    )

    seen_payloads: list[dict[str, Any]] = []
    import json

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        seen_payloads.append(body)
        if len(seen_payloads) == 1:
            return httpx.Response(400, text="unknown field: think")
        if len(seen_payloads) == 2:
            return httpx.Response(400, text="invalid format schema")
        if len(seen_payloads) == 3:
            return httpx.Response(400, text="json format unsupported")
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"ok": true}'},
                "prompt_eval_count": 10,
                "eval_count": 5,
                "done_reason": "stop",
            },
        )

    transport = httpx.MockTransport(_handler)
    orig_async_client = httpx.AsyncClient

    def _patched_http(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    # Patch httpx.AsyncClient inside _call_ollama_native's `import httpx`
    monkeypatch.setattr(httpx, "AsyncClient", _patched_http)

    # Note: _call_ollama_native loops for 3 attempts; test 2-step think->format->ok (3 attempts total)
    seen_payloads.clear()
    step_count = [0]

    def _handler_3steps(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8"))
        seen_payloads.append(body)
        step_count[0] += 1
        if step_count[0] == 1:
            return httpx.Response(400, text="unknown field: think")
        if step_count[0] == 2:
            return httpx.Response(400, text="invalid format schema")
        return httpx.Response(
            200,
            json={
                "message": {"content": '{"ok": true}'},
                "prompt_eval_count": 10,
                "eval_count": 5,
                "done_reason": "stop",
            },
        )

    transport2 = httpx.MockTransport(_handler_3steps)

    def _patched_http2(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport2
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_http2)
    resp = asyncio.run(
        provider._call_ollama_native(
            {
                "model": "qwen3:8b",
                "messages": [{"role": "user", "content": "hi"}],
                "extra_body": {"enable_thinking": False},
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "t", "schema": {"type": "object", "properties": {"ok": {"type": "boolean"}}}},
                },
            },
            stream=False,
        )
    )
    assert resp is not None
    assert resp.content == '{"ok": true}'
    assert "think" in seen_payloads[0] and "think" not in seen_payloads[1]
    assert isinstance(seen_payloads[1]["format"], dict) and seen_payloads[2]["format"] == "json"
    assert cap_mod.is_response_format_disabled_at_runtime("ollama", "qwen3:8b", mode="json_schema", base_url="http://127.0.0.1:11434/v1") is True

    # labeled_step catches is_response_format_unsupported, disables mode, and retries without response_format
    calls: list[dict[str, Any]] = []

    class _FakeRespErr(Exception):
        def __init__(self) -> None:
            super().__init__("BadRequestError: 'response_format' json_object is not supported by this model")
            self.status_code = 400

    class _Stream:
        def __init__(self, chunks):
            self._it = iter(chunks)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._it)
            except StopIteration as exc:
                raise StopAsyncIteration from exc

    async def _create(**kw: Any):
        calls.append(dict(kw))
        if len(calls) == 1:
            raise _FakeRespErr()
        return _Stream([
            SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="``FINISH``\nDone", reasoning_content=None, tool_calls=None), finish_reason="stop", provider_specific_fields=None)],
                usage=None,
            )
        ])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
    res = asyncio.run(
        run_labeled_step(
            client=fake_client,
            model="gemma-4-e2b",
            binding="lm_studio",
            messages=[{"role": "user", "content": "hi"}],
            completion_kwargs={"response_format": {"type": "json_object"}},
            tool_schemas=None,
            allowed_labels=("FINISH",),
            final_labels=frozenset({"FINISH"}),
            tool_label=None,
            stream=StreamBus(),
            source="test",
            stage="test",
            iter_meta={"call_id": "c1", "phase": "test", "label": "test", "call_kind": "test", "trace_id": "t1"},
        )
    )
    assert res.label == "FINISH"
    assert len(calls) == 2
    assert "response_format" in calls[0] and "response_format" not in calls[1]
    assert cap_mod.is_response_format_disabled_at_runtime("lm_studio", "gemma-4-e2b", mode="json_object") is True


def test_patch11_portable_gbnf_loc_and_guards() -> None:
    gbnf_path = Path(portable_gbnf.__file__)
    loc = len(gbnf_path.read_text(encoding="utf-8").splitlines())
    assert loc < 150

    flat_schema = {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": ["solid", "partial"]},
            "score": {"type": "integer"},
            "notes": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["verdict", "score"],
    }
    assert portable_gbnf.is_portable_gbnf_eligible(flat_schema, purpose="socratic_drill") is True
    grammar = portable_gbnf.compile_json_schema_to_gbnf(flat_schema)
    assert "root ::=" in grammar
    assert "ws ::=" in grammar

    # Patch #11: rejects Visualizer/HTML purposes
    for bad_purpose in ("visualizer_html", "html", "visualizer_svg", "mermaid", "notebook"):
        assert portable_gbnf.is_portable_gbnf_eligible(flat_schema, purpose=bad_purpose) is False

    # Rejects depth > 3
    deep_schema = {
        "type": "object",
        "properties": {
            "a": {
                "type": "object",
                "properties": {
                    "b": {
                        "type": "object",
                        "properties": {
                            "c": {
                                "type": "object",
                                "properties": {"d": {"type": "string"}},
                            }
                        },
                    }
                },
            }
        },
    }
    assert portable_gbnf.is_portable_gbnf_eligible(deep_schema, purpose="slide_spec", max_depth=3) is False


def test_structured_output_normalization_single_repair_and_breaker() -> None:
    class _NestedItem(BaseModel):
        name: str
        count: int | None = None

    class _RootModel(BaseModel):
        title: str
        items: list[_NestedItem]

    norm = structured_output.normalize_portable_json_schema(_RootModel, max_depth=3)
    assert "$defs" not in norm
    assert "$ref" not in str(norm)
    assert norm["additionalProperties"] is False

    # Stage 1 -> Stage 2 single-round repair (max_repairs=1) on LOCAL_7B_14B
    prompts_seen: list[str] = []
    call_idx = [0]

    async def _repair_llm(**kwargs: Any) -> str:
        prompts_seen.append(str(kwargs.get("prompt") or ""))
        call_idx[0] += 1
        if call_idx[0] == 1:
            return '{"title": "Broken", "items": "not_a_list"}'
        return '{"title": "Fixed", "items": [{"name": "ok", "count": 2}]}'

    res_ok = asyncio.run(
        structured_output.generate_structured_json(
            "VERY_LONG_ORIGINAL_PROMPT " * 100,
            schema=_RootModel,
            binding="ollama",
            model="qwen2.5:7b",
            llm_call=_repair_llm,
        )
    )
    assert res_ok.ok is True
    assert res_ok.repairs_used == 1
    assert res_ok.data["title"] == "Fixed"
    # Stage 2 repair prompt does NOT re-send the huge original prompt
    assert "VERY_LONG_ORIGINAL_PROMPT" not in prompts_seen[1]

    # Stage 3: repeated failure triggers ModelTierCircuitBreaker demotion (2 consecutive failures)
    async def _always_bad(**_kw: Any) -> str:
        return "not json at all"

    for _ in range(2):
        res_fail = asyncio.run(
            structured_output.generate_structured_json(
                "Prompt",
                schema=_RootModel,
                binding="openai",
                model="gpt-5",
                llm_call=_always_bad,
            )
        )
        assert res_fail.ok is False and res_fail.used_fallback is True

    demoted_prof = mt_mod.resolve_model_tier("openai", "gpt-5")
    assert demoted_prof.tier == mt_mod.TIER_MID
    assert demoted_prof.demoted_from == mt_mod.TIER_FRONTIER


def test_heavy_capabilities_visualizer_socratic_and_b13_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Visualizer: 0-token preroute, 1-tool on local_7b_14b, constrained JSON calls validate_and_audit_visualization [Patch #1], fallback emits html envelope
    from deeptutor.visualizers.registry import get_visualizer_registry

    reg = get_visualizer_registry()
    assert viz_cap._preroute_single_visualizer("Draw a bar chart comparing 7B vs 14B", "", reg) == "chartjs"
    assert viz_cap._preroute_single_visualizer("Draw a flowchart of the pipeline", "", reg) == "mermaid"

    audit_spy: list[str] = []
    orig_validate_audit = viz_cap.validate_and_audit_visualization

    def _spy_validate(vid: str, payload: str, **kw: Any):
        audit_spy.append(vid)
        return orig_validate_audit(vid, payload, **kw)

    monkeypatch.setattr(viz_cap, "validate_and_audit_visualization", _spy_validate)
    monkeypatch.setattr(viz_cap, "_resolve_visualize_tier", lambda _ctx: ("local_7b_14b", False, False))
    monkeypatch.setattr(viz_cap.VisualizeCapability, "_tool_calling_disabled_for", staticmethod(lambda: "lm_studio/custom-local"))
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(binding="lm_studio", model="custom-local", base_url="http://127.0.0.1:1234/v1"),
    )

    class _FakeAgenticPipeline:
        def __init__(self, **_kw: Any) -> None:
            self.usage = SimpleNamespace(summary=lambda: None)

        async def run(self, _ctx: Any, _stream: Any) -> dict[str, Any]:
            return {"final_text": "", "completed": True}

    monkeypatch.setattr("deeptutor.agents.chat.agentic_pipeline.AgenticChatPipeline", _FakeAgenticPipeline)

    # 2a. Constrained JSON succeeds and MUST route through validate_and_audit_visualization (Patch #1)
    async def _fake_gen_json_ok(*_a: Any, **_kw: Any):
        return SimpleNamespace(
            data={
                "visualizer": "mermaid",
                "title": "Pipeline",
                "payload": "flowchart LR\n  A --> B",
            },
            raw_text="",
        )

    monkeypatch.setattr(structured_output, "generate_structured_json", _fake_gen_json_ok)
    ctx_ok = UnifiedContext(session_id="viz_ok", user_message="Draw a flowchart", language="en")
    bus_ok = StreamBus()
    asyncio.run(viz_cap.VisualizeCapability().run(ctx_ok, bus_ok))
    assert ctx_ok.allowed_builtin_tools == []  # 1-tool (submit_visualization only)
    assert "mermaid" in audit_spy
    assert ctx_ok.metadata[viz_cap.VISUALIZATION_RESULT_KEY]["render_type"] == "mermaid"

    # 2b. Constrained JSON fails -> fallback emits XSS-escaped html envelope WITHOUT raising RuntimeError
    async def _fake_gen_json_fail(*_a: Any, **_kw: Any):
        return SimpleNamespace(data=None, raw_text="broken")

    monkeypatch.setattr(structured_output, "generate_structured_json", _fake_gen_json_fail)
    ctx_fb = UnifiedContext(session_id="viz_fb", user_message="Draw <script>alert(1)</script>", language="en")
    asyncio.run(viz_cap.VisualizeCapability().run(ctx_fb, StreamBus()))
    fb_env = ctx_fb.metadata[viz_cap.VISUALIZATION_RESULT_KEY]
    assert fb_env["render_type"] == "html"
    assert "<script>alert(1)</script>" not in fb_env["payload"]["data"]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in fb_env["payload"]["data"]

    # 3. SocraticDrill tiered timeout (25/35/45/60s) + <think> parsing (B14)
    recorded_timeouts: list[float] = []

    async def _fake_complete(prompt: str, **_kw: Any) -> str:
        return '</think>{"items": [{"question": "Q1?", "locator": 1, "expected_key_points": ["k1"]}]}'

    async def _spy_wait_for(coro: Any, timeout: float):
        recorded_timeouts.append(timeout)
        return await coro

    import deeptutor.services.llm as llm_pkg

    monkeypatch.setattr(llm_pkg, "complete", _fake_complete)
    monkeypatch.setattr(socratic_drill.asyncio, "wait_for", _spy_wait_for)
    svc = socratic_drill.SocraticDrillService(db_path=tmp_path / "drill.db")

    for tier_tuple, exp_timeout in (
        (("frontier", False, False), 25.0),
        (("mid", False, False), 35.0),
        (("local_7b_14b", False, False), 45.0),
        (("local_7b_14b", True, False), 60.0),
    ):
        monkeypatch.setattr(socratic_drill, "_resolve_drill_tier", lambda t=tier_tuple: t)
        out_drill = asyncio.run(svc._call_llm_json(system_prompt="s", user_prompt="u"))
        assert out_drill is not None and out_drill["items"][0]["question"] == "Q1?"
        assert recorded_timeouts[-1] == exp_timeout

    # 4. B13 parse_json_response unification across ink_lasso_ai, eval/judges, agents/_shared/json_output
    lasso_parsed = ink_lasso_ai._parse_json_lenient('draft</think>```json\n{"status": "correct", "transcription_latex": "$\\frac{1}{2}$"}\n```')
    assert lasso_parsed["status"] == "correct"

    assert binary_vote('thought</think>{"pass": true}') is True
    assert extract_json_object('orphan</think>{"a": 1, "b": "\\alpha"}')["a"] == 1


def test_local_max_depth_2_preserves_array_item_properties_and_gemma3_vision_parity() -> None:
    from deeptutor.eval.local_smoke_matrix import _drill_gen_schema, _matrix_schema
    from deeptutor.services.local_runtime_probe import classify_local_model_slots

    # Challenge 1: LOCAL_7B_14B (max_depth=2) keeps object properties inside array-of-objects
    norm_mat = structured_output.normalize_portable_json_schema(_matrix_schema(), max_depth=2)
    cell_items = norm_mat["properties"]["cells"]["items"]
    assert set(cell_items["properties"].keys()) == {"key", "value", "quote_snippet", "page"}
    assert cell_items["required"] == ["key", "value", "quote_snippet", "page"]
    assert cell_items["additionalProperties"] is False

    norm_drill = structured_output.normalize_portable_json_schema(_drill_gen_schema(), max_depth=2)
    drill_items = norm_drill["properties"]["items"]["items"]
    assert set(drill_items["properties"].keys()) == {"question", "locator", "expected_key_points"}
    assert drill_items["required"] == ["question", "locator", "expected_key_points"]
    assert drill_items["additionalProperties"] is False

    # Portable GBNF compiles normalized schemas cleanly
    mat_grammar = portable_gbnf.compile_json_schema_to_gbnf(norm_mat)
    assert "root ::=" in mat_grammar
    drill_grammar = portable_gbnf.compile_json_schema_to_gbnf(norm_drill, max_depth=4)
    assert "root ::=" in drill_grammar

    # Challenge 4: gemma3 vision parity with local_runtime_probe while gemma3-1b & gemma stay False
    assert cap_mod.supports_vision("ollama", "gemma3:12b") is True
    assert "vision" in classify_local_model_slots("gemma3:12b")
    assert cap_mod.supports_vision("ollama", "gemma-3-4b") is True
    assert cap_mod.supports_vision("ollama", "gemma3:1b") is False
    assert cap_mod.supports_vision("ollama", "gemma3-1b") is False
    assert cap_mod.supports_vision("ollama", "gemma-3-1b") is False
    assert cap_mod.supports_vision("ollama", "gemma-2-9b") is False
    assert cap_mod.supports_response_format("lm_studio", "gemma-4-e2b") is False
    assert cap_mod.supports_response_format("ollama", "gemma3:12b") is True
