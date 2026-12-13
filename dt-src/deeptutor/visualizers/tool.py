"""Agent-loop visualization tools: standalone canvas commit + inline chat visuals."""

from __future__ import annotations

import os
from typing import Any

from deeptutor.core.context import UnifiedContext
from deeptutor.core.tool_protocol import BaseTool, ToolDefinition, ToolParameter, ToolResult
from deeptutor.tools.prompting import load_prompt_hints

from .protocol import (
    REQUESTED_VISUALIZER_KEY,
    VISUALIZATION_RESULT_KEY,
    RendererRef,
    VisualizationEnvelope,
    VisualizationInteraction,
    VisualizationPayload,
    VisualizationPresentation,
)
from .registry import VisualizerRegistry, get_visualizer_registry

_INLINE_VISUAL_BRIDGE_GUIDE_EN = (
    "Inline Interactive Visual Contract:\n"
    "- Put `title`, `visualizer`, and 1-3 short `loading_messages` before `payload` so the learner sees a calm loading skeleton while code streams.\n"
    "- For interactive `html`: self-contained HTML/CSS/JS only (zero external CDN URLs); theme CSS vars (`--bg`, `--surface`, `--text`, `--border`, `--accent`) auto-sync with light/dark mode; `window.LUCERN_VIZ_KIT` + offline KaTeX are pre-injected.\n"
    "- Stateful follow-up bridge: interactive buttons can call `window.sendPrompt(question, { paramName: currentValue })` to send both a follow-up question and the live slider/control state back to the chat composer.\n"
    "- Precision geometry: for Euclidean/solid/analytic geometry figures, pass `visualizer=\"html\"` with a `lucern.geom.v1` or `motherboard_id` JSON payload so the deterministic solver compiles an exact SVG."
)

_INLINE_VISUAL_BRIDGE_GUIDE_ZH = (
    "内嵌交互图解规范要点：\n"
    "- 调用 `show_inline_visual` 时先填 `title`、`visualizer` 和 1–3 条简短 `loading_messages`，再输出 `payload`，前端会在生成期间显示轻骨架提示。\n"
    "- 交互式 `html` 必须自包含（禁止外部 CDN URL），使用语义色变量适配明暗主题；沙箱已预置 `window.LUCERN_VIZ_KIT` 与离线 KaTeX。\n"
    "- 状态回传追问：交互控件的追问按钮可调用 `window.sendPrompt(问题文本, { 参数名: 当前值 })`，把当前滑块/参数快照一并回传给聊天框，形成「调参→追问→老师接着讲」闭环。\n"
    "- 精确几何图：平面/立体/解析几何优先用 `visualizer=\"html\"` 提交 `lucern.geom.v1` 或 `motherboard_id` JSON，由几何主板拦截器确定性求解编译，避免手算坐标错位。"
)


def _is_offline_mode() -> bool:
    return os.environ.get("LUCERN_OFFLINE_MODE", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _validate_and_build_envelope(
    *,
    context: UnifiedContext,
    registry: VisualizerRegistry,
    visualizer_id: str,
    raw_payload: str,
    title: str,
    description: str,
    alt_text: str,
    attempt_key: str,
    allowed_visualizers: tuple[str, ...] = (),
    language: str = "",
) -> tuple[VisualizationEnvelope | None, dict[str, Any], ToolResult | None]:
    """Shared validation, geom_interceptor repair audit, and envelope builder."""
    if _is_offline_mode() and visualizer_id == "geogebra":
        return (
            None,
            {},
            ToolResult(
                content=(
                    "Visualizer 'geogebra' is disabled in offline mode. "
                    "Use an offline visualizer such as 'html' (lucern.geom.v1) or 'svg'."
                ),
                success=False,
            ),
        )
    if allowed_visualizers and visualizer_id not in allowed_visualizers:
        allowed_csv = ", ".join(allowed_visualizers)
        return (
            None,
            {},
            ToolResult(
                content=(
                    f"Visualizer '{visualizer_id}' is not enabled for the current model tier. "
                    f"Use one of: {allowed_csv}."
                ),
                success=False,
            ),
        )

    plugin = registry.get(visualizer_id)
    if plugin is None or not plugin.manifest.agentic:
        available = ", ".join(
            item.manifest.id
            for item in registry.agentic()
            if not allowed_visualizers or item.manifest.id in allowed_visualizers
        )
        return (
            None,
            {},
            ToolResult(
                content=f"Visualizer '{visualizer_id}' is unavailable. Available: {available}",
                success=False,
            ),
        )

    from deeptutor.agents.visualize.utils import validate_and_audit_visualization

    attempt = int(context.metadata.get(attempt_key, 0) or 0) + 1
    context.metadata[attempt_key] = attempt
    eff_lang = str(
        language
        or context.metadata.get("lang")
        or context.metadata.get("language")
        or getattr(context, "language", "")
        or "zh"
    )
    report = validate_and_audit_visualization(
        visualizer_id,
        str(raw_payload or ""),
        attempt=attempt,
        lang=eff_lang,
        registry=registry,
        plugin=plugin,
    )
    geom_intercepted = bool(getattr(report, "geom_intercepted", False))
    motherboard_id = getattr(report, "motherboard_id", None)
    honest_degradation = bool(getattr(report, "honest_degradation", False))
    audit = {
        "attempts": attempt,
        "auto_repaired": report.auto_repaired,
        "warnings": list(report.soft_warnings),
        "geom_intercepted": geom_intercepted,
        "motherboard_id": motherboard_id,
        "honest_degradation": honest_degradation,
    }
    context.metadata["_visualizer_audit"] = audit
    if not report.ok:
        return (
            None,
            audit,
            ToolResult(
                content=(
                    f"{plugin.manifest.display_name} payload validation failed: {report.error}. "
                    "Repair the concrete issue and submit the complete payload again."
                ),
                success=False,
                metadata={
                    "visualizer": visualizer_id,
                    "validation_error": report.error,
                    "attempt": attempt,
                    "geom_intercepted": geom_intercepted,
                    "motherboard_id": motherboard_id,
                    "honest_degradation": honest_degradation,
                },
            ),
        )

    entry_url = ""
    if plugin.manifest.render_target == "iframe":
        entry_url = (
            f"/api/visualizers/{plugin.manifest.id}/assets/{plugin.manifest.renderer_entry}"
        )
    envelope = VisualizationEnvelope(
        render_type=plugin.manifest.id,
        renderer=RendererRef(
            id=plugin.manifest.id,
            version=plugin.manifest.version,
            target=plugin.manifest.render_target,
            native_renderer=plugin.manifest.native_renderer,
            entry_url=entry_url,
        ),
        payload=VisualizationPayload(format=plugin.manifest.payload_format, data=report.data),
        presentation=VisualizationPresentation(
            title=str(title or "").strip()[:160],
            description=str(description or "").strip()[:1000],
            alt_text=str(alt_text or "").strip()[:2000],
        ),
        interaction=VisualizationInteraction(
            events=["prompt", "resize"] if plugin.manifest.render_target == "iframe" else [],
        ),
        fallback={"renderer": "svg"} if visualizer_id != "svg" else {},
    )
    return envelope, audit, None


class SubmitVisualizationTool(BaseTool):
    """The only commit point from the standalone visualize loop into the canvas protocol."""

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="submit_visualization",
            description=(
                "Validate and submit one complete visualization to DeepTutor's canvas. "
                "Call this after choosing an installed visualizer and generating its exact "
                "payload. If validation fails, repair the payload and call again."
            ),
            parameters=[
                ToolParameter(
                    name="visualizer",
                    type="string",
                    description=(
                        "Installed visualization type to render. Use one exact id "
                        "from the visualization protocol in the system prompt."
                    ),
                ),
                ToolParameter(
                    name="payload",
                    type="string",
                    description=(
                        "Complete raw payload in the selected type's declared format. "
                        "Do not wrap it in Markdown fences."
                    ),
                ),
                ToolParameter(name="title", type="string", description="Short title."),
                ToolParameter(
                    name="description",
                    type="string",
                    description="One sentence explaining what to explore or notice.",
                ),
                ToolParameter(
                    name="alt_text",
                    type="string",
                    description="Accessible description of the important visual content.",
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        context = kwargs.get("_visualize_context")
        if not isinstance(context, UnifiedContext):
            return ToolResult(content="Visualization context is unavailable.", success=False)
        registry = kwargs.get("_visualizer_registry")
        if not isinstance(registry, VisualizerRegistry):
            registry = get_visualizer_registry()

        visualizer_id = str(kwargs.get("visualizer") or "").strip().lower()
        requested = (
            str(
                kwargs.get("_requested_visualizer")
                or context.metadata.get(REQUESTED_VISUALIZER_KEY)
                or "auto"
            )
            .strip()
            .lower()
        )
        if requested != "auto" and visualizer_id != requested:
            return ToolResult(
                content=(
                    f"The user fixed the visualization type to '{requested}', but the "
                    f"submission used '{visualizer_id}'. Regenerate it as '{requested}'."
                ),
                success=False,
            )

        envelope, audit, error_result = _validate_and_build_envelope(
            context=context,
            registry=registry,
            visualizer_id=visualizer_id,
            raw_payload=str(kwargs.get("payload") or ""),
            title=str(kwargs.get("title") or ""),
            description=str(kwargs.get("description") or ""),
            alt_text=str(kwargs.get("alt_text") or ""),
            attempt_key="_viz_repair_attempts",
        )
        if error_result is not None or envelope is None:
            return error_result or ToolResult(
                content="Visualization validation failed.", success=False
            )

        context.metadata[VISUALIZATION_RESULT_KEY] = envelope.model_dump(mode="json")
        return ToolResult(
            content=(
                f"Visualization accepted as {visualizer_id}. The canvas payload is committed. "
                "Finish without repeating the payload."
            ),
            metadata={
                "visualizer": visualizer_id,
                "schema_version": envelope.schema_version,
                "visualization_submitted": True,
                "geom_intercepted": audit["geom_intercepted"],
                "motherboard_id": audit["motherboard_id"],
                "honest_degradation": audit["honest_degradation"],
            },
        )


class VisualizeGuideTool(BaseTool):
    """On-demand authoring spec loader (lazy-loads rules to keep normal chat lean)."""

    untrusted_output: bool = False

    def get_prompt_hints(self, language: str = "en"):
        return load_prompt_hints(self.name, language=language)

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="visualize_guide",
            description=(
                "Load on-demand authoring specs for inline interactive visuals "
                "(available visualizers, sandbox bridge API, and deterministic geometry motherboards). "
                "Call right before `show_inline_visual`."
            ),
            parameters=[
                ToolParameter(
                    name="kind",
                    type="string",
                    description=(
                        "Target visual kind: 'auto' (overview + interactive html rules), "
                        "'geometry' (lucern.geom.v1 + 35 motherboard IDs), or a specific "
                        "visualizer id such as 'html', 'svg', 'chartjs', 'mermaid', 'mindmap'."
                    ),
                    required=False,
                    default="auto",
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        registry = kwargs.get("_visualizer_registry")
        if not isinstance(registry, VisualizerRegistry):
            registry = get_visualizer_registry()
        raw_allowed = kwargs.get("_allowed_visualizers")
        allowed: tuple[str, ...] = (
            tuple(str(item).strip().lower() for item in raw_allowed if str(item).strip())
            if isinstance(raw_allowed, (list, tuple, set))
            else ()
        )
        lang = str(kwargs.get("_language") or "en").lower()
        zh = lang.startswith("zh")
        kind = str(kwargs.get("kind") or "auto").strip().lower() or "auto"
        offline = _is_offline_mode()

        bridge_guide = _INLINE_VISUAL_BRIDGE_GUIDE_ZH if zh else _INLINE_VISUAL_BRIDGE_GUIDE_EN

        if kind == "geometry":
            from deeptutor.learning.atlas.kit_v2.geom_motherboards import LIST_MOTHERBOARD_IDS

            ids = ", ".join(LIST_MOTHERBOARD_IDS)
            content = (
                f"{bridge_guide}\n\n"
                "### Geometry Motherboards (`visualizer=\"html\"` with JSON payload)\n"
                "Pass a raw JSON object containing `\"motherboard_id\": \"<id>\"` (plus optional `params` / `title` / `caption`) "
                "or a full `\"schema_version\": \"lucern.geom.v1\"` scene to `show_inline_visual(visualizer=\"html\", payload=...)`.\n"
                f"Installed motherboard_ids ({len(LIST_MOTHERBOARD_IDS)}): {ids}"
            )
            return ToolResult(
                content=content,
                metadata={"kind": "geometry", "motherboard_count": len(LIST_MOTHERBOARD_IDS)},
            )

        plugins = [
            plugin
            for plugin in registry.agentic()
            if (not offline or plugin.manifest.id != "geogebra")
            and (not allowed or plugin.manifest.id in allowed)
        ]
        plugin_ids = [plugin.manifest.id for plugin in plugins]

        if kind != "auto":
            selected = next((p for p in plugins if p.manifest.id == kind), None)
            if selected is None:
                return ToolResult(
                    content=(
                        f"Unknown or unavailable visual kind '{kind}'. "
                        f"Available: auto, geometry, {', '.join(plugin_ids)}"
                    ),
                    success=False,
                )
            spec = registry.prompt_catalog(kind)
            return ToolResult(
                content=f"{bridge_guide}\n\n{spec}",
                metadata={"kind": kind, "available_visualizers": plugin_ids},
            )

        overview_lines = [
            f"- `{p.manifest.id}` ({p.manifest.display_name}): {p.manifest.description}"
            for p in plugins
        ]
        html_plugin = next((p for p in plugins if p.manifest.id == "html"), None)
        html_rules = ""
        if html_plugin is not None:
            html_rules = (
                "\n\n### Default Interactive HTML Rules (`visualizer=\"html\"`)\n"
                + html_plugin.manifest.prompt.strip()
            )
        content = (
            f"{bridge_guide}\n\n"
            "### Available Visualizers\n"
            + "\n".join(overview_lines)
            + "\n\nCall `visualize_guide(kind=\"geometry\")` for deterministic geometry motherboards, "
            "or `visualize_guide(kind=\"<id>\")` for any specific format's full schema."
            + html_rules
        )
        return ToolResult(
            content=content,
            metadata={"kind": "auto", "available_visualizers": plugin_ids},
        )


class ShowInlineVisualTool(BaseTool):
    """Embed one validated interactive visual alongside prose in ordinary chat."""

    untrusted_output: bool = False

    def get_prompt_hints(self, language: str = "en"):
        return load_prompt_hints(self.name, language=language)

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="show_inline_visual",
            description=(
                "Validate and embed an interactive visual card inline alongside your explanation. "
                "Call `visualize_guide` first if you have not read the authoring specs yet. "
                "Fill `title`, `visualizer`, and `loading_messages` before `payload` so a skeleton "
                "renders immediately while the payload streams."
            ),
            parameters=[
                ToolParameter(
                    name="title",
                    type="string",
                    description="Short descriptive title shown above the inline visual.",
                ),
                ToolParameter(
                    name="visualizer",
                    type="string",
                    description="Visualizer id (e.g. 'html', 'svg', 'chartjs', 'mermaid', 'mindmap').",
                ),
                ToolParameter(
                    name="loading_messages",
                    type="array",
                    items={"type": "string"},
                    max_items=4,
                    required=False,
                    description=(
                        "Optional 1-3 short status phrases displayed in the streaming skeleton "
                        "while the visual payload is being generated."
                    ),
                ),
                ToolParameter(
                    name="description",
                    type="string",
                    required=False,
                    default="",
                    description="One sentence guiding what the learner can tweak or notice.",
                ),
                ToolParameter(
                    name="alt_text",
                    type="string",
                    required=False,
                    default="",
                    description="Accessible text summary of the visual content.",
                ),
                ToolParameter(
                    name="payload",
                    type="string",
                    description=(
                        "Complete raw payload in the selected visualizer's format (or lucern.geom.v1 / "
                        "motherboard JSON when visualizer='html'). Do not wrap in Markdown fences."
                    ),
                ),
            ],
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        context = kwargs.get("_visualize_context")
        if not isinstance(context, UnifiedContext):
            return ToolResult(content="Visualization context is unavailable.", success=False)
        registry = kwargs.get("_visualizer_registry")
        if not isinstance(registry, VisualizerRegistry):
            registry = get_visualizer_registry()
        raw_allowed = kwargs.get("_allowed_visualizers")
        allowed: tuple[str, ...] = (
            tuple(str(item).strip().lower() for item in raw_allowed if str(item).strip())
            if isinstance(raw_allowed, (list, tuple, set))
            else ()
        )

        visualizer_id = str(kwargs.get("visualizer") or "").strip().lower()
        envelope, audit, error_result = _validate_and_build_envelope(
            context=context,
            registry=registry,
            visualizer_id=visualizer_id,
            raw_payload=str(kwargs.get("payload") or ""),
            title=str(kwargs.get("title") or ""),
            description=str(kwargs.get("description") or ""),
            alt_text=str(kwargs.get("alt_text") or ""),
            attempt_key="_inline_viz_repair_attempts",
            allowed_visualizers=allowed,
            language=str(kwargs.get("_language") or ""),
        )
        if error_result is not None or envelope is None:
            return error_result or ToolResult(
                content="Inline visual validation failed.", success=False
            )

        # Reset the per-visual repair counter once a visual commits so a
        # subsequent inline visual in the same turn gets its own repair budget.
        context.metadata["_inline_viz_repair_attempts"] = 0
        envelope_dict = envelope.model_dump(mode="json")
        inline_list = context.metadata.setdefault("_inline_visuals", [])
        if isinstance(inline_list, list):
            inline_list.append(envelope_dict)

        return ToolResult(
            content=(
                f"Inline visual '{envelope.presentation.title or visualizer_id}' rendered as "
                f"{visualizer_id}. Continue your natural explanation briefly without repeating "
                "the code or payload."
            ),
            metadata={
                "visualizer": visualizer_id,
                "schema_version": envelope.schema_version,
                "inline_visual": envelope_dict,
                "geom_intercepted": audit["geom_intercepted"],
                "motherboard_id": audit["motherboard_id"],
                "honest_degradation": audit["honest_degradation"],
            },
        )


VISUALIZER_TOOL_TYPES: tuple[type[BaseTool], ...] = (
    SubmitVisualizationTool,
    VisualizeGuideTool,
    ShowInlineVisualTool,
)

__all__ = [
    "ShowInlineVisualTool",
    "SubmitVisualizationTool",
    "VISUALIZER_TOOL_TYPES",
    "VisualizeGuideTool",
]
