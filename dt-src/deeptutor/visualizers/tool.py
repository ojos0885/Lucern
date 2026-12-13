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
    "Inline Interactive Visual Contract (keep HTML compact: ~80-160 lines total):\n"
    "- Put `title`, `visualizer`, and 1-3 short `loading_messages` BEFORE `payload` so the learner sees a calm loading skeleton while code streams.\n"
    "- For interactive `html`: self-contained `<!doctype html>` document with `<html>`, `<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">`, `<body>`, and `<script>` (zero external CDN URLs); use modern system fonts (never `Microsoft YaHei`/`SimSun`), `<label>`/`aria-label` on controls, a `Reset` button, and host CSS vars (`--dt-bg`, `--dt-surface`, `--dt-fg`, `--dt-border`, `--dt-accent` with light fallbacks); `window.LUCERN_VIZ_KIT` + offline KaTeX are pre-injected.\n"
    "- Stateful follow-up bridge (REQUIRED when interactive controls exist): wire at least one button with the 2-argument form `window.sendPrompt(\"Concise question\", { paramName: currentNumericOrStringValue })` so the learner's live slider state travels back to the chat composer.\n"
    "- Precision geometry: for Euclidean/solid/analytic geometry figures, pass `visualizer=\"html\"` with a `motherboard_id` or `lucern.geom.v1` JSON payload so the deterministic solver compiles an exact SVG."
)

_INLINE_VISUAL_BRIDGE_GUIDE_ZH = (
    "内嵌交互图解规范（保持紧凑精简：整段 HTML 约 80–160 行，勿过度堆砌）：\n"
    "- 调用 `show_inline_visual` 时先填 `title`、`visualizer` 和 1–3 条简短 `loading_messages`，再输出 `payload`，前端会在生成期间显示轻骨架。\n"
    "- 交互式 `html` 必须自包含完整 `<!doctype html>` 文档（含 `<html>`、`<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">`、`<body>`、`<script>`，禁外部 CDN URL），用现代无衬线字体（禁 `Microsoft YaHei`/`SimSun`）、控件 `<label>`/`aria-label` 与一个「重置 / Reset」按钮；配色用 `--dt-bg`/`--dt-surface`/`--dt-fg`/`--dt-border`/`--dt-accent`（带浅色回退值），沙箱已预置 `window.LUCERN_VIZ_KIT` 与离线 KaTeX。\n"
    "- 状态回传追问（有滑块/控件时必配）：至少配 1 个追问按钮并务必传双参数 `window.sendPrompt(\"具体追问问题\", { 参数名: 当前实时数值 })`，把当前调参状态带回聊天框。\n"
    "- 精确几何图：平面/立体/解析几何直接用 `visualizer=\"html\"` 提交 `motherboard_id` 或 `lucern.geom.v1` JSON，由几何主板拦截器确定性求解编译。"
)

_LEGACY_CJK_FONT_TOKEN_RE = re.compile(
    r"""(?:\s*,\s*)?["']?(?:Microsoft YaHei|SimSun|STSong)["']?(?:\s*,\s*)?""",
    re.IGNORECASE,
)
_FONT_FAMILY_DECL_RE = re.compile(r"(font-family\s*:\s*)([^;{}]+)", re.IGNORECASE)
_HEAD_OPEN_RE = re.compile(r"<head(?:\s[^>]*)?>", re.IGNORECASE)
_HTML_OPEN_RE = re.compile(r"<html(?:\s[^>]*)?>", re.IGNORECASE)


def _normalize_inline_html_payload(raw_payload: str) -> str:
    """Deterministically repair trivial HTML boilerplate omissions for inline visuals.

    Leaves JSON geometry/motherboard payloads untouched, injects missing
    ``<meta name="viewport">``, and strips legacy CJK font names inside
    ``font-family`` declarations so otherwise valid interactive widgets pass on
    attempt 1 without wasting an extra full-HTML regeneration round.
    """
    text = str(raw_payload or "").strip()
    if not text or text.startswith("{"):
        return text
    lowered = text.lower()
    if 'name="viewport"' not in lowered and "name='viewport'" not in lowered:
        viewport_tag = '<meta name="viewport" content="width=device-width, initial-scale=1">'
        if _HEAD_OPEN_RE.search(text):
            text = _HEAD_OPEN_RE.sub(lambda m: f"{m.group(0)}\n{viewport_tag}", text, count=1)
        elif _HTML_OPEN_RE.search(text):
            text = _HTML_OPEN_RE.sub(
                lambda m: f"{m.group(0)}\n<head>{viewport_tag}</head>", text, count=1
            )

    def _clean_font_decl(match: re.Match[str]) -> str:
        prefix, value = match.group(1), match.group(2)
        cleaned = _LEGACY_CJK_FONT_TOKEN_RE.sub(", ", value)
        cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned).strip(" ,")
        if not cleaned:
            cleaned = 'system-ui, "PingFang SC", "Noto Sans CJK SC", sans-serif'
        return f"{prefix}{cleaned}"

    text = _FONT_FAMILY_DECL_RE.sub(_clean_font_decl, text)
    return text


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
            "\n\n### 内嵌交互 HTML 精简配方 (`visualizer=\"html\"`)\n"
            "- 用简洁的 `<canvas>` 或内联 `<svg>` + 1–3 个滑块/切换按钮 + 1 个「重置」按钮 + 1 个带状态的追问按钮；代码尽量控制在 80–160 行，直接开工不要过度设计。\n"
            "- 按钮示例：`btn.onclick = () => window.sendPrompt('当前参数下为什么会这样？', { zeta: +slider.value });`\n"
            "- 仅需画几何图时直接调 `visualize_guide(kind=\"geometry\")` 获取主板 ID，不必手写复杂几何坐标。"
            if zh
            else "\n\n### Compact Inline HTML Recipe (`visualizer=\"html\"`)\n"
            "- Build a crisp `<canvas>` or inline `<svg>` + 1–3 sliders/toggles + 1 `Reset` button + 1 stateful follow-up button; keep total HTML concise (~80–160 lines).\n"
            "- Button snippet: `btn.onclick = () => window.sendPrompt('Why does this happen here?', { zeta: +slider.value });`\n"
            "- For geometry figures, call `visualize_guide(kind=\"geometry\")` to pick a deterministic motherboard ID instead of hand-computing coordinates."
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
