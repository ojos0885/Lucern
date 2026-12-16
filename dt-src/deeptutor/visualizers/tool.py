"""Agent-loop visualization tools: standalone canvas commit + inline chat visuals."""

from __future__ import annotations

import os
import re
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
    "Inline Interactive Visual Contract (~80-160 lines total):\n"
    "- Put `title`, `visualizer`, and 1-3 short `loading_messages` BEFORE `payload` for a calm streaming skeleton.\n"
    "- Interactive `html`: self-contained `<!doctype html>` (`<html>`, viewport meta, `<body>`, `<script>`, zero CDN URLs), modern sans font (no `Microsoft YaHei`/`SimSun`), `<label>`/`aria-label`, a `Reset` button, and `--dt-bg`/`--dt-surface`/`--dt-fg`/`--dt-border`/`--dt-accent` vars (`LUCERN_VIZ_KIT` + KaTeX pre-injected).\n"
    "- Canvas 2D: pass two finite numeric args to `ctx.moveTo(x, y)` / `ctx.lineTo(x, y)` (never single `[x,y]`/`{x,y}`) and call `ctx.beginPath()` before stroke/fill.\n"
    "- Stateful bridge (when interactive): wire a button with 2-arg `window.sendPrompt(\"Concise question\", { param: value })`.\n"
    "- Exact geometry: pass `visualizer=\"html\"` with `motherboard_id` or `lucern.geom.v1` JSON."
)

_INLINE_VISUAL_BRIDGE_GUIDE_ZH = (
    "内嵌交互图解规范（整段约 80–160 行，精简不堆砌）：\n"
    "- 先填 `title`、`visualizer`、1–3 条 `loading_messages`，再输出 `payload`。\n"
    "- 交互 `html`：完整 `<!doctype html>`（含 viewport、`<body>`、`<script>`，禁外部 CDN），现代无衬线字体（禁 `Microsoft YaHei`/`SimSun`）、控件 `<label>`/`aria-label` 与「重置 / Reset」按钮；配色用 `--dt-bg`/`--dt-surface`/`--dt-fg`/`--dt-border`/`--dt-accent`（预置 `LUCERN_VIZ_KIT` 与离线 KaTeX）。\n"
    "- Canvas 2D：`ctx.moveTo(x, y)` 与 `ctx.lineTo(x, y)` 必须传两个有限数值参数（禁单参数组/对象），路径前必调用 `ctx.beginPath()`。\n"
    "- 状态追问（有交互控件时必配）：至少 1 按钮传双参数 `window.sendPrompt(\"追问问题\", { 参数名: 当前值 })`。\n"
    "- 精确几何图：直接用 `visualizer=\"html\"` 提交 `motherboard_id` 或 `lucern.geom.v1` JSON。"
)

def _normalize_inline_html_payload(raw_payload: str) -> str:
    """Deterministically repair trivial HTML boilerplate omissions for inline visuals."""
    from deeptutor.agents.visualize.utils import normalize_html_boilerplate

    return normalize_html_boilerplate(raw_payload, inject_viewport=True)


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
        context = kwargs.get("_visualize_context")
        if isinstance(context, UnifiedContext) and isinstance(context.metadata, dict):
            context.metadata["_inline_visual_round_active"] = True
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
        inline_recipe = (
            "\n\n### 优先路由：确定性几何 / 物理主板（推荐，避免手写长 SVG 耗尽推理预算）\n"
            "- 凡涉及立体几何、解析几何、斜面/滑轮受力、电磁洛伦兹圆周运动、凸透镜光路、闭合直流电路，**务必先调 `visualize_guide(kind=\"geometry\")`**，直接向 `show_inline_visual(visualizer=\"html\", payload='{\"motherboard_id\": ...}')` 传入 10 行 JSON（本地 SymPy 自动验真 + 3D 隐线与五视角交互）。\n\n"
            "### 通用内嵌交互 HTML 精简配方 (`visualizer=\"html\"`)\n"
            "- `<canvas>` 或 `<svg>` + 1–3 个滑块/按钮 +「重置」+ 带状态追问按钮（80–160 行）；Canvas 路径：`ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();`。\n"
            "- 配色必须使用浅色暖纸底（`transparent` 或 `#faf8f4`）+ 深色墨水文字（`#2b2723`），严禁深蓝/深黑底配深色字；正文严禁输出 `Visual card via show_inline_visual.` 等内部草稿句。\n"
            "- 示例：`btn.onclick = () => window.sendPrompt('当前参数下为什么会这样？', { zeta: +slider.value });`"
            if zh
            else "\n\n### Priority Route: Deterministic Geometry & Physics Motherboards\n"
            "- For 3D solid geometry, conics, inclined plane/pulley FBD, Lorentz EM motion, convex-lens optics, or DC circuits, **always call `visualize_guide(kind=\"geometry\")` first** and pass a concise JSON payload (`{\"motherboard_id\": ...}`) to `show_inline_visual(visualizer=\"html\")` for instant SymPy-verified interactive rendering.\n\n"
            "### Compact Inline HTML Recipe (`visualizer=\"html\"`)\n"
            "- `<canvas>` or `<svg>` + 1–3 sliders/toggles + `Reset` + stateful follow-up button (~80–160 lines); Canvas paths: `ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();`.\n"
            "- Always use light warm-paper surfaces (`transparent` or `#faf8f4`) with dark ink text (`#2b2723`); never place dark text on dark navy/blue backgrounds, and never emit meta prose like `Visual card via show_inline_visual.`.\n"
            "- Snippet: `btn.onclick = () => window.sendPrompt('Why does this happen here?', { zeta: +slider.value });`"
        )
        content = (
            f"{bridge_guide}\n\n"
            "### Available Visualizers\n"
            + "\n".join(overview_lines)
            + "\n\nCall `visualize_guide(kind=\"geometry\")` for deterministic geometry motherboards, "
            "or `visualize_guide(kind=\"<id>\")` for another format's full schema."
            + inline_recipe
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
        raw_payload = str(kwargs.get("payload") or "")
        if visualizer_id == "html":
            raw_payload = _normalize_inline_html_payload(raw_payload)
        envelope, audit, error_result = _validate_and_build_envelope(
            context=context,
            registry=registry,
            visualizer_id=visualizer_id,
            raw_payload=raw_payload,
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
        context.metadata.pop("_inline_visual_round_active", None)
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
