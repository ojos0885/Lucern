"""Plugin-driven visualization capability built on the shared chat loop."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.agents.visualize.utils import (
    build_fallback_html,
    validate_and_audit_visualization,
)
from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.core.trace import merge_trace_metadata
from deeptutor.i18n import StatusI18n
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.request_contracts import (
    VisualizeRequestConfig,
    validate_visualize_request_config,
)
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.config.capabilities_settings import get_visualize_params
from deeptutor.utils.json_parser import parse_json_response
from deeptutor.visualizers.protocol import (
    REQUESTED_VISUALIZER_KEY,
    VISUALIZATION_RESULT_KEY,
    VISUALIZE_MODE_KEY,
    RendererRef,
    VisualizationEnvelope,
    VisualizationInteraction,
    VisualizationPayload,
    VisualizationPresentation,
)
from deeptutor.visualizers.registry import get_visualizer_registry
from deeptutor.visualizers.store import VisualizerStoreError

logger = logging.getLogger(__name__)

# Default (English) copy for the tool-calling diagnosis, kept beside the code
# that emits it. StatusI18n prefers the localized strings in this capability's
# prompt files and falls back to these.
_TOOL_CALLING_DISABLED_WARNING = (
    "Tool calling is disabled for {target}, but a visualization only reaches "
    "the canvas through the submit_visualization tool call. Enable it in "
    "Settings → Language models → Model capabilities → Tool calling → Supported."
)
_NO_PAYLOAD_TOOL_CALLING_DISABLED = (
    "No visualization was committed: tool calling is disabled for {target}, so "
    "the model could not call submit_visualization. Unknown local models (LM Studio, "
    "Ollama, vLLM, llama.cpp) without declared tool calling fall back to constrained "
    "JSON; to enable native tool submission, declare the model as tool-capable in "
    "Settings → Language models → Model capabilities → Tool calling → Supported, "
    "then run the visualization again."
)
_NO_PAYLOAD = (
    "The visualization agent finished without a valid canvas payload. A "
    "reasoning model can spend most of its output budget on internal "
    "thinking before the submit_visualization call is even written, which "
    "cuts the call off mid-argument. If this repeats, raise Max tokens for "
    "Visualize in Settings → Capabilities → Visualize."
)

# Stages exposed in the manifest. The first three cover the text-emitting
# path (svg/chartjs/mermaid/html); the rest cover the manim subprocess
# path. A given turn only streams a subset of these.
_VISUALIZE_STAGES = [
    "analyzing",
    "generating",
    "reviewing",
    "concept_analysis",
    "concept_design",
    "code_generation",
    "code_retry",
    "summary",
    "render_output",
]

_MANIM_RENDER_TYPES = {"manim_video", "manim_image"}

# Visualizer packages contribute model-facing payload documentation. Keep the
# reused chat loop's read/grounding surface, but never let package instructions
# unlock state-changing built-ins such as exec, write_memory, write_note, cron,
# github or deferred tool loading.
_VISUALIZE_SAFE_BUILTINS = (
    "rag",
    "kb_files",
    "read_source",
    "read_memory",
    "list_notebook",
    "read_skill",
    "web_fetch",
    "ask_user",
)

_DECLARATIVE_PREROUTE_ORDER = ("chartjs", "mindmap", "mermaid", "svg", "html")
_CHARTJS_HINT_RE = re.compile(
    r"(?:\b(?:chart|plot|histogram|bar\s+chart|line\s+chart|scatter|pie\s+chart|distribution|trend|metric)\b|"
    r"柱状图|折线图|散点图|饼图|直方图|统计图|数据分布|对比曲线)",
    re.I,
)
_MINDMAP_HINT_RE = re.compile(
    r"(?:\b(?:mind\s*map|concept\s*map|taxonomy|hierarchy|brainstorm)\b|"
    r"思维导图|脑图|知识树|概念图|知识结构图)",
    re.I,
)
_MERMAID_HINT_RE = re.compile(
    r"(?:\b(?:flowchart|sequence\s*diagram|state\s*diagram|workflow|pipeline|architecture|timeline|er\s*diagram)\b|"
    r"流程图|时序图|状态图|状态机|架构图|工作流|时间线)",
    re.I,
)
_SVG_HINT_RE = re.compile(
    r"(?:\b(?:svg|diagram|schematic|geometry|vector|illustration|free\s*body)\b|"
    r"示意图|矢量图|结构图|几何图|受力图)",
    re.I,
)


def _preroute_single_visualizer(
    user_message: str,
    history_context: str,
    registry: Any,
) -> str:
    """0-Token deterministic pre-router selecting a single declarative plugin."""
    text = f"{user_message or ''}\n{(history_context or '')[:400]}".strip()

    def _avail(vid: str) -> bool:
        plugin = registry.get(vid)
        return plugin is not None and bool(plugin.manifest.agentic)

    if _CHARTJS_HINT_RE.search(text) and _avail("chartjs"):
        return "chartjs"
    if _MINDMAP_HINT_RE.search(text) and _avail("mindmap"):
        return "mindmap"
    if _MERMAID_HINT_RE.search(text) and _avail("mermaid"):
        return "mermaid"
    if _SVG_HINT_RE.search(text) and _avail("svg"):
        return "svg"
    for candidate in _DECLARATIVE_PREROUTE_ORDER:
        if _avail(candidate):
            return candidate
    agentic = registry.agentic()
    return agentic[0].manifest.id if agentic else "html"


def _resolve_visualize_tier(context: UnifiedContext) -> tuple[str, bool, bool]:
    """Return ``(tier, is_reasoning, can_native_tools)`` cleanly without raising."""
    try:
        from deeptutor.runtime.agentic.client import can_use_native_tool_calling
        from deeptutor.services.llm.config import get_llm_config

        cfg = get_llm_config()
        binding = str(getattr(cfg, "binding", None) or "openai")
        model = str(getattr(cfg, "model", None) or "")
        base_url = getattr(cfg, "base_url", None)
        can_tools = can_use_native_tool_calling(binding=binding, model=model or None)
        try:
            from deeptutor.services.llm.model_tier import resolve_model_tier

            profile = resolve_model_tier(
                binding,
                model or None,
                base_url=base_url,
                metadata=context.metadata,
            )
            return str(profile.tier), bool(profile.is_reasoning), bool(can_tools)
        except Exception:
            return "frontier", False, bool(can_tools)
    except Exception:
        return "frontier", False, True


def _build_envelope_dict(
    *,
    visualizer_id: str,
    data: Any,
    registry: Any,
    title: str = "",
    description: str = "",
    alt_text: str = "",
) -> dict[str, Any]:
    plugin = registry.get(visualizer_id)
    if plugin is not None:
        m = plugin.manifest
        entry_url = (
            f"/api/visualizers/{m.id}/assets/{m.renderer_entry}"
            if m.render_target == "iframe" and m.renderer_entry
            else ""
        )
        renderer = RendererRef(
            id=m.id,
            version=m.version,
            target=m.render_target,
            native_renderer=m.native_renderer,
            entry_url=entry_url,
        )
        payload_format = m.payload_format
        events = ["prompt", "resize"] if m.render_target == "iframe" else []
    else:
        renderer = RendererRef(
            id=visualizer_id,
            version="1.0.0",
            target="iframe" if visualizer_id == "html" else "native",
            native_renderer="" if visualizer_id == "html" else visualizer_id,
            entry_url="",
        )
        payload_format = visualizer_id
        events = ["prompt", "resize"] if visualizer_id == "html" else []

    envelope = VisualizationEnvelope(
        render_type=visualizer_id,
        renderer=renderer,
        payload=VisualizationPayload(format=payload_format, data=data),
        presentation=VisualizationPresentation(
            title=str(title or "").strip()[:160],
            description=str(description or "").strip()[:1000],
            alt_text=str(alt_text or "").strip()[:2000],
        ),
        interaction=VisualizationInteraction(events=events),
        fallback={"renderer": "svg"} if visualizer_id != "svg" else {},
    )
    return envelope.model_dump(mode="json")


class VisualizeCapability(TurnCapability):
    manifest = builtin_capability_manifest("visualize")

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        request_config = validate_visualize_request_config(context.config_overrides)
        render_mode = request_config.render_mode
        i18n = StatusI18n(self.name, context.language, module="visualize")
        registry = get_visualizer_registry()

        history_context = str(context.metadata.get("conversation_context_text", "") or "").strip()
        async with stream.stage("analyzing", source=self.name):
            await stream.progress(
                i18n.t("analyzing", "Analyzing visualization requirements..."),
                source=self.name,
                stage="analyzing",
            )
            if render_mode != "auto" and registry.get(render_mode) is None:
                available = ", ".join(plugin.manifest.id for plugin in registry.installed())
                raise VisualizerStoreError(
                    f"visualizer '{render_mode}' is not installed or is disabled. "
                    f"Available: {available or 'none'}"
                )

        # Artifact renderers retain their specialized subprocess pipeline.
        if render_mode in _MANIM_RENDER_TYPES:
            from deeptutor.services.llm.config import get_llm_config

            llm_config = get_llm_config()
            await self._run_manim_path(
                context=context,
                stream=stream,
                render_type=render_mode,
                visualize_config=request_config,
                history_context=history_context,
                usage=UsageTracker(model=getattr(llm_config, "model", None)),
                i18n=i18n,
            )
            return

        # The generic capability only marks the turn and owns the final
        # envelope. Generation, retrieval, repair and tool dispatch all run in
        # the shared Chat Engine through VisualizationLoopCapability.
        from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline

        # A visualization only reaches the canvas through the
        # submit_visualization tool call, so a provider that is never handed
        # tool schemas has no way to commit one: it answers in prose, and the
        # loop capability's output policy discards that prose. Local
        # OpenAI-compatible servers (LM Studio, Ollama, vLLM, llama.cpp) are
        # opted out of native tools by default, which used to surface only as
        # a bare "no valid canvas payload" error after a full five-round loop.
        # Say so up front, and keep the finding for the failure message.
        #
        # This deliberately does not abort the turn: the DSML fallback still
        # recovers text-format tool calls from some local DeepSeek
        # deployments, so a run without native tools can still succeed.
        tool_calling_disabled_for = self._tool_calling_disabled_for()
        tier, is_reasoning, can_native_tools = _resolve_visualize_tier(context)
        context.metadata["_model_tier"] = tier
        context.metadata["_is_reasoning_model"] = is_reasoning

        effective_mode = render_mode
        if render_mode == "auto" and tier in {"mid", "local_7b_14b"}:
            effective_mode = _preroute_single_visualizer(
                context.user_message, history_context, registry
            )

        if tool_calling_disabled_for:
            await stream.progress(
                i18n.t(
                    "tool_calling_disabled",
                    _TOOL_CALLING_DISABLED_WARNING,
                    target=tool_calling_disabled_for,
                ),
                source=self.name,
                stage="generating",
                metadata={"trace_kind": "warning"},
            )

        context.metadata[VISUALIZE_MODE_KEY] = True
        context.metadata[REQUESTED_VISUALIZER_KEY] = effective_mode
        context.metadata.pop(VISUALIZATION_RESULT_KEY, None)
        context.metadata.pop("_viz_repair_attempts", None)
        context.metadata.pop("_visualizer_audit", None)

        if tier == "local_7b_14b":
            context.allowed_builtin_tools = []
            tier_max_rounds = 2
            tier_cap_tokens = 6144 if is_reasoning else 4096
        elif tier == "mid":
            mid_builtins = ("rag", "read_source")
            if context.allowed_builtin_tools is None:
                context.allowed_builtin_tools = list(mid_builtins)
            else:
                allowed = set(context.allowed_builtin_tools)
                context.allowed_builtin_tools = [name for name in mid_builtins if name in allowed]
            tier_max_rounds = 3
            tier_cap_tokens = 8192
        else:
            if context.allowed_builtin_tools is None:
                context.allowed_builtin_tools = list(_VISUALIZE_SAFE_BUILTINS)
            else:
                allowed = set(context.allowed_builtin_tools)
                context.allowed_builtin_tools = [
                    name for name in _VISUALIZE_SAFE_BUILTINS if name in allowed
                ]
            tier_max_rounds = 5
            tier_cap_tokens = 16000

        try:
            params = get_visualize_params()
        except Exception as exc:  # pragma: no cover - defensive config read
            logger.warning("Failed to load visualize params, using defaults: %s", exc)
            params = {}
        configured_max_tokens = int(params.get("max_tokens", 16000) or 16000)
        eff_max_tokens = (
            min(configured_max_tokens, tier_cap_tokens)
            if tier in {"mid", "local_7b_14b"}
            else configured_max_tokens
        )
        pipeline = AgenticChatPipeline(
            language=context.language,
            max_rounds=tier_max_rounds,
            temperature=params.get("temperature", 0.15),
            max_tokens=eff_max_tokens,
            event_source=self.name,
            event_stage="generating",
            emit_result=False,
        )
        loop_result = await pipeline.run(context, stream)
        envelope = context.metadata.get(VISUALIZATION_RESULT_KEY)

        if not isinstance(envelope, dict) and (
            tool_calling_disabled_for
            or (tier == "local_7b_14b" and not can_native_tools)
        ):
            envelope = await self._run_constrained_json_fallback(
                context=context,
                effective_mode=effective_mode,
                registry=registry,
                max_tokens=eff_max_tokens,
                history_context=history_context,
            )

        if not isinstance(envelope, dict):
            if tool_calling_disabled_for:
                diag_note = i18n.t(
                    "no_payload_tool_calling_disabled",
                    _NO_PAYLOAD_TOOL_CALLING_DISABLED,
                    target=tool_calling_disabled_for,
                )
            else:
                diag_note = i18n.t("no_payload", _NO_PAYLOAD)
            fallback_title = (context.user_message or "Visualization").strip()[:80] or "Visualization"
            fallback_html = build_fallback_html(
                title=fallback_title,
                summary=history_context[:240] if history_context else "",
                note=diag_note,
            )
            envelope = _build_envelope_dict(
                visualizer_id="html",
                data=fallback_html,
                registry=registry,
                title=fallback_title,
                description=diag_note[:300],
                alt_text=diag_note[:300],
            )
            context.metadata[VISUALIZATION_RESULT_KEY] = envelope
            context.metadata["_visualizer_audit"] = {
                "attempts": int(context.metadata.get("_viz_repair_attempts", 1) or 1),
                "auto_repaired": False,
                "fallback": True,
                "diagnostic_note": diag_note,
            }

        payload = envelope.get("payload") if isinstance(envelope.get("payload"), dict) else {}
        data = payload.get("data")
        plugin = registry.get(str(envelope.get("render_type") or ""))
        language_tag = plugin.manifest.language_tag if plugin is not None else "text"
        serialized = (
            data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
        )
        content_md = f"```{language_tag}\n{serialized}\n```"
        await stream.content(content_md, source=self.name, stage="reviewing")

        audit_meta = context.metadata.get("_visualizer_audit")
        if isinstance(audit_meta, dict):
            attempts = int(audit_meta.get("attempts", 1) or 1)
            auto_repaired = bool(audit_meta.get("auto_repaired", False))
        else:
            attempts = 1
            auto_repaired = False
        review_changed = attempts > 1 or auto_repaired
        if review_changed:
            reasons: list[str] = []
            if attempts > 1:
                reasons.append(f"repaired after {attempts} attempts")
            if auto_repaired:
                reasons.append("auto-escaped KaTeX '<' hazards")
            review_notes = "Accepted after targeted repair (" + ", ".join(reasons) + ")."
        else:
            review_notes = "Accepted by the installed visualizer validator."

        result = {
            **envelope,
            # Legacy compatibility for existing consumers while they migrate
            # to renderer/payload/presentation.
            "response": content_md,
            "code": {"language": language_tag, "content": serialized},
            "analysis": {
                "render_type": envelope.get("render_type"),
                "description": (envelope.get("presentation") or {}).get("description", ""),
                "engine": "chat_agent_loop",
                "requested_type": render_mode,
            },
            "review": {
                "changed": review_changed,
                "review_notes": review_notes,
            },
            "engine": "chat_agent_loop",
            "loop": loop_result,
        }
        await emit_capability_result(
            stream,
            result,
            source=self.name,
            usage=pipeline.usage,
        )

    async def _run_constrained_json_fallback(
        self,
        *,
        context: UnifiedContext,
        effective_mode: str,
        registry: Any,
        max_tokens: int,
        history_context: str,
    ) -> dict[str, Any] | None:
        """Constrained JSON channel for models without native tool calling (Patch #1 & #11)."""
        target_vid = (
            effective_mode
            if effective_mode != "auto"
            else _preroute_single_visualizer(context.user_message, history_context, registry)
        )
        # Patch #11: NEVER enable portable_gbnf for HTML visualizers.
        allow_gbnf = target_vid != "html"
        schema: dict[str, Any] = {
            "type": "object",
            "properties": {
                "visualizer": {"type": "string"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "alt_text": {"type": "string"},
                "payload": {"type": "string"},
            },
            "required": ["visualizer", "title", "payload"],
            "additionalProperties": False,
        }
        try:
            from deeptutor.services.llm.config import get_llm_config
            from deeptutor.services.llm.structured_output import generate_structured_json

            llm_cfg = get_llm_config()
            cfg_binding = str(getattr(llm_cfg, "binding", None) or "openai")
            cfg_model = str(getattr(llm_cfg, "model", None) or "") or None
            cfg_base_url = getattr(llm_cfg, "base_url", None)
        except Exception:
            return None

        sys_prompt = (
            f"Return ONLY a JSON object with keys: visualizer ('{target_vid}'), title, "
            "description, alt_text, and payload (string). Do not wrap payload in markdown fences."
        )
        user_prompt = context.user_message or ""
        if history_context:
            user_prompt = f"Context:\n{history_context[:1500]}\n\nRequest:\n{user_prompt}"

        purpose_tag = "visualizer_html" if not allow_gbnf else f"visualizer_{target_vid}"
        last_err = ""
        for attempt in (1, 2):
            prompt_text = user_prompt
            if attempt == 2 and last_err:
                prompt_text = (
                    f"{user_prompt}\n\nPrevious attempt failed validation: {last_err}\n"
                    "Fix the reported error and return valid JSON."
                )
            try:
                res = await generate_structured_json(
                    prompt_text,
                    schema=schema,
                    binding=cfg_binding,
                    model=cfg_model,
                    base_url=cfg_base_url,
                    system_prompt=sys_prompt,
                    max_tokens=max_tokens,
                    temperature=0.0 if attempt == 2 else 0.15,
                    purpose=purpose_tag,
                    metadata={"language": context.language},
                    max_repairs=1,
                )
            except Exception:
                return None
            obj = getattr(res, "data", None)
            if not isinstance(obj, dict):
                raw_text = str(getattr(res, "raw_text", "") or "")
                parsed = parse_json_response(raw_text, fallback=None) if raw_text else None
                obj = parsed if isinstance(parsed, dict) else None
            if not isinstance(obj, dict):
                last_err = "Response did not parse into a JSON object."
                continue

            vid = str(obj.get("visualizer") or target_vid).strip().lower()
            if effective_mode != "auto":
                vid = effective_mode
            raw_payload = obj.get("payload")
            payload_str = (
                raw_payload
                if isinstance(raw_payload, str)
                else json.dumps(raw_payload, ensure_ascii=False)
                if raw_payload is not None
                else ""
            )
            # Patch #1: ALWAYS route through validate_and_audit_visualization(), never bypass audit.
            report = validate_and_audit_visualization(
                vid,
                payload_str,
                attempt=attempt,
                registry=registry,
            )
            if report.ok:
                envelope = _build_envelope_dict(
                    visualizer_id=vid,
                    data=report.data,
                    registry=registry,
                    title=str(obj.get("title") or ""),
                    description=str(obj.get("description") or ""),
                    alt_text=str(obj.get("alt_text") or ""),
                )
                context.metadata[VISUALIZATION_RESULT_KEY] = envelope
                context.metadata["_viz_repair_attempts"] = attempt
                context.metadata["_visualizer_audit"] = {
                    "attempts": attempt,
                    "auto_repaired": report.auto_repaired,
                    "soft_warnings": list(report.soft_warnings),
                    "channel": "constrained_json",
                }
                return envelope
            last_err = report.error or "Validation failed"
        return None

    @staticmethod
    def _tool_calling_disabled_for() -> str:
        """``"binding/model"`` when this turn gets no tool schemas, else ``""``.

        Mirrors the resolution ``AgenticChatPipeline`` performs for the same
        LLM config, so the warning and the failure message describe the loop
        that actually ran. Probing must never be why a visualization fails, so
        an unreadable config reports "enabled" and leaves the generic
        diagnosis in place.
        """
        try:
            from deeptutor.runtime.agentic.client import can_use_native_tool_calling
            from deeptutor.services.llm.config import get_llm_config

            llm_config = get_llm_config()
            binding = str(getattr(llm_config, "binding", None) or "openai")
            model = str(getattr(llm_config, "model", None) or "")
            if can_use_native_tool_calling(binding=binding, model=model or None):
                return ""
            return f"{binding}/{model}" if model else binding
        except Exception:  # pragma: no cover - defensive: never block a turn
            logger.debug("Tool-calling probe unavailable for visualize", exc_info=True)
            return ""

    async def _run_manim_path(
        self,
        *,
        context: UnifiedContext,
        stream: StreamBus,
        render_type: str,
        visualize_config: VisualizeRequestConfig,
        history_context: str,
        usage: UsageTracker | None = None,
        i18n: StatusI18n | None = None,
    ) -> None:
        """
        Manim sub-pipeline. Mirrors ``MathAnimatorCapability.run`` but emits
        the final result with ``render_type`` as the discriminator so the
        unified frontend dispatcher can route to ``MathAnimatorViewer``.
        """
        _ = (
            context,
            stream,
            visualize_config,
            render_type,
            history_context,
            usage,
            i18n,
        )
        raise RuntimeError(
            "Manim math_animator renderer has been moved to branch side/media-generators."
        )

    def _build_trace_bridge(self, stream: StreamBus, i18n: StatusI18n | None = None):
        async def _trace_bridge(update: dict[str, Any]) -> None:
            event = str(update.get("event", "") or "")
            stage = str(update.get("phase") or update.get("stage") or "analyzing")
            base_metadata = {
                key: value
                for key, value in update.items()
                if key
                not in {"event", "state", "response", "chunk", "result", "tool_name", "tool_args"}
            }

            if event != "llm_call":
                return

            state = str(update.get("state", "running"))
            label = str(base_metadata.get("label", "") or stage.replace("_", " ").title())
            if state == "running":
                await stream.progress(
                    message=label,
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "running"},
                    ),
                )
                return
            if state == "streaming":
                chunk = str(update.get("chunk", "") or "")
                if chunk:
                    await stream.thinking(
                        chunk,
                        source=self.name,
                        stage=stage,
                        metadata=merge_trace_metadata(
                            base_metadata,
                            {"trace_kind": "llm_chunk"},
                        ),
                    )
                return
            if state == "complete":
                was_streaming = update.get("streaming", False)
                if not was_streaming:
                    response = str(update.get("response", "") or "")
                    if response:
                        await stream.thinking(
                            response,
                            source=self.name,
                            stage=stage,
                            metadata=merge_trace_metadata(
                                base_metadata,
                                {"trace_kind": "llm_output"},
                            ),
                        )
                await stream.progress(
                    message=label,
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "complete"},
                    ),
                )
                return
            if state == "error":
                fallback = (
                    i18n.t("llm_call_failed", "LLM call failed.")
                    if i18n is not None
                    else "LLM call failed."
                )
                await stream.error(
                    str(update.get("response", "") or fallback),
                    source=self.name,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        base_metadata,
                        {"trace_kind": "call_status", "call_state": "error"},
                    ),
                )

        return _trace_bridge
