"""Standalone FastAPI router for Lucern v1.4.0 Boost #7A: Motion Scene DSL v2,
OpenMAIC 5-dimension board rubric scoring, and offline self-contained interactive HTML export.

Endpoints (mounted under ``/api/whiteboard``):
- ``POST /api/whiteboard/motion-compile``
- ``POST /api/whiteboard/rubric-score``
- ``POST /api/whiteboard/export-offline-html``

Mount note:
- Exports ``router`` (includes ``/api/whiteboard`` prefix for direct app mounting) AND
  ``motion_router`` (bare router for ``deeptutor/api/module_routes.py`` with
  ``prefix="/api/whiteboard"``, matching ``numeric_curve:closure_router``).
- Intentionally standalone; does NOT modify ``deeptutor/api/main.py``.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any, Literal
from xml.etree import ElementTree as StdET

import defusedxml.ElementTree as SafeET
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.learning.board_rubric_evaluator import (
    BoardRubricReport,
    evaluate_board_rubric,
)
from deeptutor.learning.motion_scene_dsl import (
    MotionSceneDeck,
    compile_motion_scene,
)
from deeptutor.learning.whiteboard_compiler import (
    BoardMarkdownBlock,
    ConceptHeadingBlock,
    DiagramSvgBlock,
    FormulaAnatomyCardSpec,
    KitLabBlock,
    MicroChartBlock,
    PendingQuickChecks,
    QuickCheckAnchorBlock,
    WhiteboardLessonDeck,
)
from deeptutor.learning.whiteboard_conflicts import (
    DEFAULT_CANVAS_HEIGHT,
    DEFAULT_CANVAS_WIDTH,
)

PaperSurfaceLiteral = Literal["warm-parchment", "warm-grid", "dark-study-grid"]

motion_router = APIRouter()
router = APIRouter(tags=["whiteboard-motion"])

_EXTERNAL_URL_RE = re.compile(
    r"(?:https?|wss?)://[^\s\"'<>()]+|(?<![A-Za-z0-9_:/])//[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}(?::\d+)?(?:/[^\s\"'<>()]*)?",
    re.IGNORECASE,
)
_LOOPBACK_PROBE_RE = re.compile(
    r"(?:https?://|ws://|wss://)?(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\])(?::\d+)?(?:/[^\s\"'<>()]*)?",
    re.IGNORECASE,
)
_WINDOWS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:\\(?:"
    r"(?:[^\s\"'<>|*?$}{^\\]+\\)+[^\s\"'<>|*?$}{^\\]*"
    r"|[^\s\"'<>|*?$}{^\\]+\.[A-Za-z0-9]{1,8}(?![A-Za-z0-9_])"
    r"|(?:Users|Windows|ProgramData|AppData|Temp|PerfLogs)(?![A-Za-z0-9_])"
    r")",
    re.IGNORECASE,
)
_POSIX_LOCAL_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_:/])(?:/(?:Users|home|var|tmp|private|etc|opt|mnt)/[^\s\"'<>()]+|file://[^\s\"'<>()]+)",
    re.IGNORECASE,
)
_SCRIPT_TAG_RE = re.compile(
    r"<\s*script\b[^>]*>[\s\S]*?<\s*/\s*script\s*>|<\s*/?\s*script\b[^>]*>", re.IGNORECASE
)
_FILENAME_SAFE_RE = re.compile(r"[^a-zA-Z0-9_-]+")

_SVG_ALLOWED_TAGS = frozenset(
    {
        "svg",
        "g",
        "path",
        "line",
        "polyline",
        "polygon",
        "rect",
        "circle",
        "ellipse",
        "text",
        "tspan",
        "textpath",
        "defs",
        "clippath",
        "marker",
        "lineargradient",
        "radialgradient",
        "stop",
        "title",
        "desc",
    }
)
_SVG_CANONICAL_TAGS: dict[str, str] = {
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "clippath": "clipPath",
    "textpath": "textPath",
}
_SVG_CANONICAL_ATTRS: dict[str, str] = {
    "viewbox": "viewBox",
    "preserveaspectratio": "preserveAspectRatio",
    "markerwidth": "markerWidth",
    "markerheight": "markerHeight",
    "markerunits": "markerUnits",
    "refx": "refX",
    "refy": "refY",
    "gradientunits": "gradientUnits",
    "gradienttransform": "gradientTransform",
    "spreadmethod": "spreadMethod",
    "clippathunits": "clipPathUnits",
    "startoffset": "startOffset",
    "textlength": "textLength",
}
_SVG_SAFE_ATTRS = frozenset(
    {
        "id",
        "viewbox",
        "preserveaspectratio",
        "width",
        "height",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "fx",
        "fy",
        "fr",
        "d",
        "points",
        "transform",
        "fill",
        "fill-opacity",
        "fill-rule",
        "stroke",
        "stroke-width",
        "stroke-opacity",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-dasharray",
        "stroke-dashoffset",
        "stroke-miterlimit",
        "opacity",
        "font-size",
        "font-weight",
        "font-family",
        "letter-spacing",
        "text-anchor",
        "dominant-baseline",
        "startoffset",
        "textlength",
        "dx",
        "dy",
        "offset",
        "stop-color",
        "stop-opacity",
        "gradientunits",
        "gradienttransform",
        "spreadmethod",
        "clip-path",
        "clip-rule",
        "clippathunits",
        "href",
        "markerwidth",
        "markerheight",
        "markerunits",
        "refx",
        "refy",
        "orient",
        "marker-end",
        "marker-mid",
        "marker-start",
        "class",
        "role",
        "aria-label",
    }
)
_SVG_NS_URI = "http://www.w3.org/2000/svg"
_XLINK_NS_URI = "http://www.w3.org/1999/xlink"
_SVG_LOCAL_HREF_RE = re.compile(r"^#[\w.:-]+$")


class MotionCompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deck: MotionSceneDeck | WhiteboardLessonDeck
    cue_timings: dict[str, Any] | list[dict[str, Any]] | None = None
    layout_overrides: dict[str, dict[str, Any]] | None = None
    canvas_width: float = Field(default=DEFAULT_CANVAS_WIDTH, gt=200.0, le=3840.0)
    canvas_height: float = Field(default=DEFAULT_CANVAS_HEIGHT, gt=200.0, le=2160.0)


class RubricScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deck: MotionSceneDeck | WhiteboardLessonDeck
    layout_elements_by_frame: dict[str, list[dict[str, Any]]] | None = None
    canvas_width: float = Field(default=DEFAULT_CANVAS_WIDTH, gt=200.0, le=3840.0)
    canvas_height: float = Field(default=DEFAULT_CANVAS_HEIGHT, gt=200.0, le=2160.0)


class ExportOfflineHtmlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deck: MotionSceneDeck | WhiteboardLessonDeck
    title: str | None = None
    paper_theme: PaperSurfaceLiteral = "warm-parchment"
    include_answer_mask: bool = True
    language: Literal["zh", "en"] = "zh"


def _scrub_sensitive_text(raw: Any) -> str:
    """Redact loopback probes, external CDN links, script tags, and local filesystem paths."""
    text = str(raw or "")
    if not text:
        return ""
    text = _SCRIPT_TAG_RE.sub("", text)
    text = _LOOPBACK_PROBE_RE.sub("[local-redacted]", text)
    text = _EXTERNAL_URL_RE.sub("[external-link-removed]", text)
    text = _WINDOWS_PATH_RE.sub("[path-redacted]", text)
    text = _POSIX_LOCAL_PATH_RE.sub("[path-redacted]", text)
    return text


def _sanitize_svg_for_offline_html(raw_svg: str, pending: PendingQuickChecks) -> str:
    """Strictly allowlist safe SVG geometry tags and attributes with zero external refs/scripts."""
    cleaned = str(raw_svg or "").strip()
    if not cleaned or "<svg" not in cleaned.lower():
        return ""
    try:
        root = SafeET.fromstring(cleaned)
    except Exception:  # noqa: BLE001
        return ""

    def _local(tag: str) -> str:
        return tag.split("}", 1)[-1].lower() if isinstance(tag, str) else ""

    if _local(root.tag) != "svg":
        return ""

    uses_xlink = False

    def _rebuild(node: Any) -> StdET.Element | None:
        nonlocal uses_xlink
        tag = _local(node.tag)
        if tag in {"text", "tspan", "title", "desc"} and pending.discloses(
            "".join(node.itertext())
        ):
            return None
        if tag == "a":
            # Unwrap <a> into neutral <g> so safe nested geometry survives while links are stripped
            safe_el = StdET.Element("g")
        elif tag in _SVG_ALLOWED_TAGS:
            safe_el = StdET.Element(_SVG_CANONICAL_TAGS.get(tag, tag))
        else:
            return None
        for attr_name, attr_val in node.attrib.items():
            if attr_name.startswith("{"):
                attr_ns, raw_local = attr_name[1:].split("}", 1)
                if attr_ns not in {_SVG_NS_URI, _XLINK_NS_URI}:
                    continue
                is_xlink_ns = attr_ns == _XLINK_NS_URI
                low_attr = raw_local.lower()
            else:
                is_xlink_ns = False
                low_attr = attr_name.lower()
            if low_attr.startswith("on") or low_attr not in _SVG_SAFE_ATTRS:
                continue
            if tag == "a" and low_attr == "href":
                continue
            val_str = _scrub_sensitive_text(str(attr_val or "")).strip()
            low_val = val_str.lower()
            if (
                "javascript:" in low_val
                or "vbscript:" in low_val
                or "data:" in low_val
                or "http://" in low_val
                or "https://" in low_val
            ):
                continue
            if low_attr == "href":
                if not _SVG_LOCAL_HREF_RE.fullmatch(val_str):
                    continue
                if is_xlink_ns:
                    uses_xlink = True
                    safe_el.set("xlink:href", val_str)
                else:
                    safe_el.set("href", val_str)
                continue
            if "url(" in low_val and not re.fullmatch(
                r"url\(\s*['\"]?#[\w.:-]+['\"]?\s*\)", val_str, re.IGNORECASE
            ):
                continue
            # Restore canonical camelCase for viewBox/marker/gradient/clipPath attributes
            canon_attr = _SVG_CANONICAL_ATTRS.get(low_attr, low_attr)
            safe_el.set(canon_attr, val_str)
        if node.text:
            safe_el.text = _scrub_sensitive_text(node.text)
        for child in list(node):
            rebuilt_child = _rebuild(child)
            if rebuilt_child is not None:
                if child.tail:
                    rebuilt_child.tail = _scrub_sensitive_text(child.tail)
                safe_el.append(rebuilt_child)
        return safe_el

    safe_root = _rebuild(root)
    if safe_root is None:
        return ""
    if "xmlns" not in safe_root.attrib:
        safe_root.set("xmlns", "http://www.w3.org/2000/svg")
    if uses_xlink and "xmlns:xlink" not in safe_root.attrib:
        safe_root.set("xmlns:xlink", _XLINK_NS_URI)
    return StdET.tostring(safe_root, encoding="unicode")


def _safe_json_for_script_tag(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _render_block_to_offline_payload(block: Any, pending: PendingQuickChecks) -> dict[str, Any]:
    def visible(text: str) -> str:
        return pending.visible(_scrub_sensitive_text(text))

    safe_id = _scrub_sensitive_text(getattr(block, "id", "blk"))
    if isinstance(block, ConceptHeadingBlock):
        return {
            "id": safe_id,
            "kind": "concept_heading",
            "title": visible(block.title),
            "subtitle": visible(block.subtitle),
        }
    if isinstance(block, BoardMarkdownBlock):
        return {
            "id": safe_id,
            "kind": "board_markdown",
            "tone": block.tone,
            "markdown": visible(block.markdown),
        }
    if isinstance(block, DiagramSvgBlock):
        return {
            "id": safe_id,
            "kind": "diagram_svg",
            "caption": visible(block.caption),
            "svg": _sanitize_svg_for_offline_html(block.svg, pending),
        }
    if isinstance(block, MicroChartBlock):
        spec = block.normalized_spec
        formula_items: list[dict[str, str]] = []
        hero_formula = ""
        trap_zh = ""
        if isinstance(spec, FormulaAnatomyCardSpec):
            hero_formula = visible(spec.hero_formula_latex)
            for idx, item in enumerate(spec.symbol_breakdowns):
                formula_items.append(
                    {
                        "token_id": _scrub_sensitive_text(
                            item.byrne_ref.strip() or f"{safe_id}:sym:{idx}"
                        ),
                        "symbol": visible(item.symbol_latex),
                        "role": visible(item.role_label_zh),
                        "explanation": visible(item.explanation_zh),
                    }
                )
            if spec.top_trap:
                trap_zh = visible(spec.top_trap.trap_zh)
        return {
            "id": safe_id,
            "kind": "micro_chart",
            "title": visible(block.title_zh),
            "subtitle": visible(block.subtitle_zh),
            "hero_formula": hero_formula,
            "formula_items": formula_items,
            "trap_zh": trap_zh,
        }
    if isinstance(block, KitLabBlock):
        return {
            "id": safe_id,
            "kind": "kit_lab",
            "title": visible(block.title or block.template_id),
            "scene_id": _scrub_sensitive_text(block.scene_id),
            "template_id": _scrub_sensitive_text(block.template_id),
            "params": {
                _scrub_sensitive_text(str(k)): visible(v) if isinstance(v, str) else v
                for k, v in (block.params or {}).items()
            },
        }
    if isinstance(block, QuickCheckAnchorBlock):
        return {
            "id": safe_id,
            "kind": "quick_check_anchor",
            "prompt": visible(block.prompt),
        }
    return {"id": safe_id, "kind": "unknown"}


def build_offline_interactive_html(
    deck_or_scene: MotionSceneDeck | WhiteboardLessonDeck,
    *,
    title: str | None = None,
    paper_theme: PaperSurfaceLiteral = "warm-parchment",
    include_answer_mask: bool = True,
    language: Literal["zh", "en"] = "zh",
) -> str:
    """Build a strictly self-contained offline interactive HTML lecture file.

    Zero external CDN links, zero localhost probes, zero local filesystem paths,
    strict CSP, Warm Paper styling, frame navigation, karaoke playback & whole-page
    answer-layer eye toggle.
    """
    scene = (
        deck_or_scene
        if isinstance(deck_or_scene, MotionSceneDeck)
        else compile_motion_scene(deck_or_scene)
    )
    is_en = language == "en"
    raw_title = (
        title
        or (scene.frames[0].keypoint_zh if scene.frames else "")
        or ("Lucern Offline Whiteboard" if is_en else "Lucern 离线白板精讲")
    )
    # This export has no grading state. The entire document, including later
    # frames and the embedded JSON, is readable regardless of the eye toggle.
    pending = PendingQuickChecks([f.quick_check for f in scene.frames if f.quick_check])
    safe_title = pending.visible(_scrub_sensitive_text(raw_title)).strip() or "Lucern Whiteboard"
    safe_title_html = html.escape(safe_title)

    export_frames: list[dict[str, Any]] = []
    for frame in scene.frames:
        qc_payload = None
        if frame.quick_check is not None:
            qc_payload = {
                "question": pending.visible(_scrub_sensitive_text(frame.quick_check.question_zh)),
            }
        spoken = _scrub_sensitive_text(frame.narration.spoken_narration_zh)
        subtitle = _scrub_sensitive_text(frame.narration.subtitle_zh)
        timings = frame.word_timings
        if any(pending.discloses(s) for s in (spoken, subtitle, "".join(w.word for w in timings))):
            # Token-by-token filtering could reassemble a split answer or keep
            # stale highlighting after a sentence was removed.
            timings = []
        export_frames.append(
            {
                "frame_id": _scrub_sensitive_text(frame.frame_id),
                "frame_index": frame.frame_index,
                "keypoint": pending.visible(_scrub_sensitive_text(frame.keypoint_zh)),
                "duration_ms": frame.duration_ms,
                "spoken": pending.visible(spoken),
                "subtitle": pending.visible(subtitle),
                "blocks": [_render_block_to_offline_payload(b, pending) for b in frame.blocks],
                "word_timings": [
                    {
                        "word": _scrub_sensitive_text(w.word),
                        "start_ms": w.start_ms,
                        "end_ms": w.end_ms,
                        "formula_token_id": _scrub_sensitive_text(w.formula_token_id)
                        if w.formula_token_id
                        else None,
                    }
                    for w in timings
                ],
                "svg_stroke_reveals": [
                    {
                        "element_id": _scrub_sensitive_text(s.element_id),
                        "start_ms": s.start_ms,
                        "duration_ms": s.duration_ms,
                        "path_length_hint": s.path_length_hint,
                    }
                    for s in frame.svg_stroke_reveals
                ],
                "kit_param_interpolations": [
                    {
                        "kit_id": _scrub_sensitive_text(k.kit_id),
                        "param_name": _scrub_sensitive_text(k.param_name),
                        "from_value": k.from_value,
                        "to_value": k.to_value,
                        "start_ms": k.start_ms,
                        "end_ms": k.end_ms,
                        "easing": k.easing,
                        "block_id": _scrub_sensitive_text(k.block_id) if k.block_id else None,
                    }
                    for k in frame.kit_param_interpolations
                ],
                "quick_check": qc_payload,
            }
        )

    export_payload = {
        "title": safe_title,
        "paper_theme": paper_theme,
        "include_answer_mask": include_answer_mask,
        "language": language,
        "feynman_intuition": pending.visible(_scrub_sensitive_text(scene.feynman_intuition_zh)),
        "frames": export_frames,
    }
    json_blob = _safe_json_for_script_tag(export_payload)

    labels = {
        "prev": "Previous" if is_en else "上一幕",
        "next": "Next" if is_en else "下一幕",
        "play": "Play" if is_en else "播放讲稿",
        "pause": "Pause" if is_en else "暂停",
        "voice": "Local Voice" if is_en else "本地朗读",
        "eye_hide": "Hide Answers" if is_en else "遮隐答案层",
        "eye_show": "Reveal Answers" if is_en else "掀开答案层",
        "parchment": "Parchment" if is_en else "暖羊皮纸",
        "grid": "Warm Grid" if is_en else "细方格本",
        "dark": "Dark Study" if is_en else "护眼深灰格",
        "offline_badge": "Offline Self-Contained Board" if is_en else "离线自包含板书",
        "pitfall_label": "Pitfall Note" if is_en else "避坑便签",
    }
    labels_json = _safe_json_for_script_tag(labels)
    lang_attr = "en" if is_en else "zh-CN"
    eye_btn_html = (
        f'  <button type="button" id="btn-eye" aria-pressed="false">{html.escape(labels["eye_hide"])}</button>\n'
        if include_answer_mask
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{lang_attr}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:;">
<title>{safe_title_html}</title>
<style>
:root {{
  --bg: #f7f5f0;
  --paper-tonal: #eae5da;
  --card: #ffffff;
  --fg: #1e1b18;
  --muted: #6e665d;
  --border: #e3ddd1;
  --primary: #a84b18;
  --ochre: #8f5b0a;
  --ochre-wash: #fbf3e0;
  --warn-bg: #fdf5e1;
  --warn-fg: #6b3b00;
  --radius: 12px;
  --font-ui: system-ui, -apple-system, "PingFang SC", "Noto Sans CJK SC", sans-serif;
  --font-serif: Georgia, "Source Han Serif SC", "Noto Serif CJK SC", serif;
  --font-mono: ui-monospace, "Cascadia Code", Menlo, Consolas, monospace;
}}
body {{
  margin: 0;
  min-height: 100vh;
  font-family: var(--font-ui);
  color: var(--fg);
  background-color: var(--bg);
  transition: background-color 180ms ease, color 180ms ease;
}}
body[data-paper="warm-parchment"] {{
  background-color: #f7f5f0;
  background-image: radial-gradient(circle at 20% 20%, rgba(168, 75, 24, 0.04), transparent 55%),
    radial-gradient(circle, rgba(30, 27, 24, 0.06) 1px, transparent 1px);
  background-size: 100% 100%, 24px 24px;
}}
body[data-paper="warm-grid"] {{
  background-color: #f7f5f0;
  background-image:
    linear-gradient(to right, rgba(110, 102, 93, 0.14) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(110, 102, 93, 0.14) 1px, transparent 1px);
  background-size: 24px 24px;
}}
body[data-paper="dark-study-grid"] {{
  --bg: #16181d;
  --card: #20232b;
  --fg: #e8e5df;
  --muted: #a39b90;
  --border: #323744;
  --primary: #e0834f;
  --ochre: #e6b450;
  --ochre-wash: #332612;
  --warn-bg: #382a14;
  --warn-fg: #fde68a;
  background-color: #16181d;
  background-image:
    linear-gradient(to right, rgba(232, 229, 223, 0.08) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(232, 229, 223, 0.08) 1px, transparent 1px);
  background-size: 24px 24px;
}}
.shell {{ max-width: 980px; margin: 0 auto; padding: 20px 18px 96px; }}
.topbar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }}
.title {{ font-family: var(--font-serif); font-size: 22px; font-weight: 600; margin: 0; }}
.badge {{ font-size: 12px; color: var(--muted); border: 1px solid var(--border); background: var(--card); border-radius: 999px; padding: 4px 10px; }}
.stage {{ display: grid; gap: 14px; }}
.card {{ background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px 18px; }}
.card h2 {{ font-family: var(--font-serif); font-size: 18px; margin: 0 0 6px; }}
.card p {{ margin: 6px 0; line-height: 1.65; white-space: pre-wrap; }}
.formula-hero {{ font-family: var(--font-mono); font-size: 15px; padding: 10px 12px; border-radius: 8px; background: rgba(168, 75, 24, 0.06); border: 1px dashed var(--border); margin: 8px 0; }}
.formula-tokens {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }}
.formula-pill {{ border: 1px solid var(--border); border-radius: 8px; padding: 5px 10px; font-size: 13px; background: var(--card); }}
.formula-pill[data-active="true"] {{ background: var(--ochre-wash); border-color: var(--ochre); box-shadow: inset 0 -2px 0 var(--ochre); }}
.svg-wrap svg {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
.pitfall {{ background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--border); border-left: 3px solid var(--primary); border-radius: 10px; padding: 10px 14px; }}
.divider {{ border-top: 1px dashed var(--border); margin-top: 12px; padding-top: 10px; }}
.answer-body {{ transition: filter 160ms ease, opacity 160ms ease; }}
body[data-answers-hidden="true"] .answer-body:not([data-local-reveal="true"]) {{ filter: blur(7px); user-select: none; opacity: 0.42; }}
.kit-params {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
.kit-param-chip {{ font-family: var(--font-mono); font-size: 12px; padding: 3px 8px; border-radius: 6px; border: 1px solid var(--border); background: var(--ochre-wash); }}
.karaoke-bar {{ margin-top: 16px; background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 14px; }}
.karaoke-words {{ display: flex; flex-wrap: wrap; gap: 4px; line-height: 1.8; font-size: 14px; margin-bottom: 10px; }}
.k-word {{ padding: 1px 4px; border-radius: 4px; }}
.k-word[data-active="true"] {{ background: var(--ochre-wash); box-shadow: inset 0 -2px 0 var(--ochre); font-weight: 600; }}
.controls-row {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
.pill {{ position: fixed; right: 16px; bottom: 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 6px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--card); box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12); }}
button {{ font: inherit; font-size: 12.5px; color: var(--fg); background: transparent; border: 1px solid var(--border); border-radius: 999px; padding: 5px 10px; min-height: 28px; cursor: pointer; }}
button[aria-pressed="true"] {{ border-color: var(--primary); color: var(--primary); background: var(--ochre-wash); font-weight: 600; }}
input[type="range"] {{ flex: 1; min-width: 140px; accent-color: var(--primary); }}
@media (prefers-reduced-motion: reduce) {{
  body, .answer-body {{ transition: none; }}
}}
</style>
</head>
<body data-paper="{html.escape(paper_theme)}" data-answers-hidden="false">
<main class="shell">
  <header class="topbar">
    <h1 class="title" id="deck-title">{safe_title_html}</h1>
    <span class="badge" id="frame-indicator">{html.escape(labels["offline_badge"])}</span>
  </header>
  <section class="stage" id="frame-stage" aria-live="polite"></section>
  <section class="karaoke-bar">
    <div class="karaoke-words" id="karaoke-words"></div>
    <div class="controls-row">
      <button type="button" id="btn-prev">{html.escape(labels["prev"])}</button>
      <button type="button" id="btn-play" aria-pressed="false">{html.escape(labels["play"])}</button>
      <button type="button" id="btn-voice" aria-pressed="false">{html.escape(labels["voice"])}</button>
      <button type="button" id="btn-next">{html.escape(labels["next"])}</button>
      <input type="range" id="scrubber" min="0" max="1000" value="0" aria-label="Timeline">
      <span id="time-readout" style="font-family:var(--font-mono);font-size:12px;color:var(--muted);">0.0s</span>
    </div>
  </section>
</main>
<aside class="pill" role="toolbar" aria-label="Canvas Controls">
{eye_btn_html}  <button type="button" data-paper-btn="warm-parchment">{html.escape(labels["parchment"])}</button>
  <button type="button" data-paper-btn="warm-grid">{html.escape(labels["grid"])}</button>
  <button type="button" data-paper-btn="dark-study-grid">{html.escape(labels["dark"])}</button>
</aside>
<script type="application/json" id="lucern-scene-data">{json_blob}</script>
<script type="application/json" id="lucern-ui-labels">{labels_json}</script>
<script>
(function() {{
  var scene = JSON.parse(document.getElementById("lucern-scene-data").textContent || "{{}}");
  var labels = JSON.parse(document.getElementById("lucern-ui-labels").textContent || "{{}}");
  var frames = Array.isArray(scene.frames) ? scene.frames : [];
  var frameIdx = 0;
  var currentMs = 0;
  var playing = false;
  var voiceEnabled = false;
  var timerId = null;
  var lastTick = 0;
  var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var stage = document.getElementById("frame-stage");
  var indicator = document.getElementById("frame-indicator");
  var wordsEl = document.getElementById("karaoke-words");
  var scrubber = document.getElementById("scrubber");
  var timeReadout = document.getElementById("time-readout");
  var btnPlay = document.getElementById("btn-play");
  var btnVoice = document.getElementById("btn-voice");
  var btnEye = document.getElementById("btn-eye");

  function setPaper(theme) {{
    document.body.setAttribute("data-paper", theme);
    document.querySelectorAll("[data-paper-btn]").forEach(function(btn) {{
      btn.setAttribute("aria-pressed", btn.getAttribute("data-paper-btn") === theme ? "true" : "false");
    }});
  }}
  function stopPlay() {{
    playing = false;
    if (timerId) {{ clearInterval(timerId); timerId = null; }}
    btnPlay.setAttribute("aria-pressed", "false");
    btnPlay.textContent = labels.play;
    if (window.speechSynthesis) {{ try {{ window.speechSynthesis.cancel(); }} catch (e) {{}} }}
  }}
  function easeKit(t, mode) {{
    var c = Math.max(0, Math.min(1, t));
    if (mode === "linear") return c;
    if (mode === "ease_out") return 1 - Math.pow(1 - c, 3);
    return c < 0.5 ? 4 * c * c * c : 1 - Math.pow(-2 * c + 2, 3) / 2;
  }}
  function syncTimeline() {{
    var f = frames[frameIdx];
    if (!f) return;
    var dur = Math.max(1, f.duration_ms || 1000);
    scrubber.max = String(dur);
    scrubber.value = String(Math.min(dur, Math.round(currentMs)));
    timeReadout.textContent = (currentMs / 1000).toFixed(1) + "s / " + (dur / 1000).toFixed(1) + "s";
    var activeFormulaId = null;
    var wordNodes = Array.from(wordsEl.querySelectorAll(".k-word"));
    var activeIdx = -1;
    for (var wi = 0; wi < wordNodes.length; wi += 1) {{
      var ws = Number(wordNodes[wi].getAttribute("data-start") || 0);
      var we = Number(wordNodes[wi].getAttribute("data-end") || 0);
      var isLast = wi === wordNodes.length - 1;
      if ((isLast && currentMs >= ws && currentMs <= we) || (!isLast && currentMs >= ws && currentMs < we)) {{
        activeIdx = wi;
        break;
      }}
    }}
    if (activeIdx < 0) {{
      for (var wj = 0; wj < wordNodes.length; wj += 1) {{
        var s2 = Number(wordNodes[wj].getAttribute("data-start") || 0);
        var e2 = Number(wordNodes[wj].getAttribute("data-end") || 0);
        if (currentMs >= s2 && currentMs <= e2) {{ activeIdx = wj; break; }}
      }}
    }}
    wordNodes.forEach(function(node, idx) {{
      var active = idx === activeIdx;
      node.setAttribute("data-active", active ? "true" : "false");
      if (active && node.getAttribute("data-formula")) {{
        activeFormulaId = node.getAttribute("data-formula");
      }}
    }});
    stage.querySelectorAll(".formula-pill").forEach(function(pill) {{
      pill.setAttribute("data-active", activeFormulaId && pill.getAttribute("data-token-id") === activeFormulaId ? "true" : "false");
    }});
    var kitInterps = f.kit_param_interpolations || [];
    if (kitInterps.length) {{
      stage.querySelectorAll(".kit-params").forEach(function(prow) {{
        var bid = prow.getAttribute("data-block-id") || "";
        var sid = prow.getAttribute("data-scene-id") || "";
        var tid = prow.getAttribute("data-template-id") || "";
        var matching = kitInterps.filter(function(it) {{
          return it.block_id ? it.block_id === bid : (it.kit_id === sid || it.kit_id === tid || it.kit_id === bid);
        }});
        if (!matching.length) return;
        var byParam = {{}};
        matching.forEach(function(it) {{
          if (!byParam[it.param_name]) byParam[it.param_name] = [];
          byParam[it.param_name].push(it);
        }});
        Object.keys(byParam).forEach(function(pName) {{
          var segs = byParam[pName].slice().sort(function(a, b) {{ return (a.start_ms - b.start_ms) || (a.end_ms - b.end_ms); }});
          var first = segs[0], last = segs[segs.length - 1], val;
          if (reducedMotion || currentMs >= last.end_ms) {{
            val = last.to_value;
          }} else if (currentMs <= first.start_ms) {{
            val = first.from_value;
          }} else {{
            var activeSeg = first;
            for (var si = 0; si < segs.length; si += 1) {{
              if (segs[si].start_ms <= currentMs) activeSeg = segs[si]; else break;
            }}
            if (currentMs >= activeSeg.end_ms || activeSeg.end_ms <= activeSeg.start_ms) {{
              val = activeSeg.to_value;
            }} else {{
              var r = (currentMs - activeSeg.start_ms) / Math.max(1, activeSeg.end_ms - activeSeg.start_ms);
              val = activeSeg.from_value + (activeSeg.to_value - activeSeg.from_value) * easeKit(r, activeSeg.easing);
            }}
          }}
          var rounded = Math.round(val * 100) / 100;
          var found = false;
          prow.querySelectorAll(".kit-param-chip").forEach(function(chip) {{
            if (chip.getAttribute("data-param-name") === pName) {{
              chip.textContent = pName + " = " + String(rounded);
              found = true;
            }}
          }});
          if (!found) {{
            var newChip = document.createElement("span");
            newChip.className = "kit-param-chip";
            newChip.setAttribute("data-param-name", pName);
            newChip.textContent = pName + " = " + String(rounded);
            prow.appendChild(newChip);
          }}
        }});
      }});
    }}
    var idNodes = Array.from(stage.querySelectorAll("svg [id]"));
    var drawableShapes = Array.from(stage.querySelectorAll("svg path, svg line, svg polyline, svg polygon, svg circle, svg ellipse, svg rect")).filter(function(el) {{
      return !el.closest("defs, clipPath, mask, marker, pattern, symbol");
    }});
    (f.svg_stroke_reveals || []).forEach(function(rev) {{
      var targetId = String(rev.element_id || "");
      var el = idNodes.find(function(n) {{ return n.getAttribute("id") === targetId; }});
      if (!el) {{
        var m = /_stroke_(\\d+)$/.exec(targetId);
        if (m) {{
          var idx = Number(m[1]) - 1;
          if (idx >= 0 && idx < drawableShapes.length) el = drawableShapes[idx];
        }}
      }}
      if (!el) return;
      var len = Number(rev.path_length_hint || 320);
      if (typeof el.getTotalLength === "function") {{
        try {{
          var measured = el.getTotalLength();
          if (Number.isFinite(measured) && measured > 0) len = measured;
        }} catch (e) {{}}
      }}
      var p = reducedMotion ? 1 : Math.max(0, Math.min(1, (currentMs - rev.start_ms) / Math.max(1, rev.duration_ms)));
      el.setAttribute("stroke-dasharray", String(Math.round(len * 100) / 100));
      el.setAttribute("stroke-dashoffset", String(Math.round(len * (1 - p) * 100) / 100));
    }});
  }}
  function renderFrame() {{
    var f = frames[frameIdx];
    stage.textContent = "";
    wordsEl.textContent = "";
    if (!f) return;
    indicator.textContent = (frameIdx + 1) + " / " + frames.length + " · " + (f.keypoint || "");
    (f.blocks || []).forEach(function(b) {{
      var card = document.createElement("article");
      card.className = "card";
      if (b.kind === "concept_heading") {{
        var h = document.createElement("h2");
        h.textContent = b.title || "";
        card.appendChild(h);
        if (b.subtitle) {{
          var sub = document.createElement("p");
          sub.textContent = b.subtitle;
          sub.style.color = "var(--muted)";
          card.appendChild(sub);
        }}
      }} else if (b.kind === "board_markdown") {{
        if (b.tone === "pitfall") {{
          card.className = "pitfall";
          var tag = document.createElement("strong");
          tag.textContent = labels.pitfall_label;
          card.appendChild(tag);
        }}
        var p = document.createElement("p");
        p.textContent = b.markdown || "";
        card.appendChild(p);
      }} else if (b.kind === "diagram_svg" && b.svg) {{
        var wrap = document.createElement("div");
        wrap.className = "svg-wrap";
        var parser = new DOMParser();
        var doc = parser.parseFromString(b.svg, "image/svg+xml");
        if (doc.documentElement && doc.documentElement.nodeName.toLowerCase() === "svg" && !doc.querySelector("parsererror")) {{
          wrap.appendChild(document.importNode(doc.documentElement, true));
        }}
        card.appendChild(wrap);
        if (b.caption) {{
          var cap = document.createElement("p");
          cap.textContent = b.caption;
          cap.style.color = "var(--muted)";
          card.appendChild(cap);
        }}
      }} else if (b.kind === "micro_chart") {{
        var mh = document.createElement("h2");
        mh.textContent = b.title || "";
        card.appendChild(mh);
        if (b.hero_formula) {{
          var fh = document.createElement("div");
          fh.className = "formula-hero";
          fh.textContent = b.hero_formula;
          card.appendChild(fh);
        }}
        if (Array.isArray(b.formula_items) && b.formula_items.length) {{
          var row = document.createElement("div");
          row.className = "formula-tokens";
          b.formula_items.forEach(function(item) {{
            var pill = document.createElement("span");
            pill.className = "formula-pill";
            pill.setAttribute("data-token-id", item.token_id || "");
            pill.textContent = (item.symbol || "") + " · " + (item.role || "");
            row.appendChild(pill);
          }});
          card.appendChild(row);
        }}
        if (b.trap_zh) {{
          var tp = document.createElement("div");
          tp.className = "pitfall divider";
          tp.textContent = b.trap_zh;
          card.appendChild(tp);
        }}
      }} else if (b.kind === "kit_lab") {{
        var kh = document.createElement("h2");
        kh.textContent = b.title || "Interactive Lab";
        card.appendChild(kh);
        var entries = b.params ? Object.entries(b.params) : [];
        var hasInterp = (f.kit_param_interpolations || []).some(function(it) {{
          return it.block_id ? it.block_id === (b.id || "") : (it.kit_id === (b.scene_id || "") || it.kit_id === (b.template_id || "") || it.kit_id === (b.id || ""));
        }});
        if (entries.length || hasInterp) {{
          var prow = document.createElement("div");
          prow.className = "kit-params";
          prow.setAttribute("data-block-id", b.id || "");
          prow.setAttribute("data-scene-id", b.scene_id || "");
          prow.setAttribute("data-template-id", b.template_id || "");
          entries.forEach(function(pair) {{
            var chip = document.createElement("span");
            chip.className = "kit-param-chip";
            chip.setAttribute("data-param-name", pair[0]);
            chip.textContent = pair[0] + " = " + String(pair[1]);
            prow.appendChild(chip);
          }});
          card.appendChild(prow);
        }}
      }} else if (b.kind === "quick_check_anchor") {{
        var qp = document.createElement("p");
        qp.textContent = b.prompt || "";
        card.appendChild(qp);
      }}
      stage.appendChild(card);
    }});
    if (f.quick_check) {{
      var qc = document.createElement("article");
      qc.className = "card";
      var q = document.createElement("p");
      q.textContent = f.quick_check.question || "";
      qc.appendChild(q);
      stage.appendChild(qc);
    }}
    (f.word_timings || []).forEach(function(wt) {{
      var sp = document.createElement("span");
      sp.className = "k-word";
      sp.textContent = wt.word || "";
      sp.setAttribute("data-start", String(wt.start_ms || 0));
      sp.setAttribute("data-end", String(wt.end_ms || 0));
      if (wt.formula_token_id) sp.setAttribute("data-formula", wt.formula_token_id);
      wordsEl.appendChild(sp);
    }});
    currentMs = 0;
    syncTimeline();
  }}
  document.getElementById("btn-prev").addEventListener("click", function() {{
    stopPlay();
    if (frameIdx > 0) {{ frameIdx -= 1; renderFrame(); }}
  }});
  document.getElementById("btn-next").addEventListener("click", function() {{
    stopPlay();
    if (frameIdx < frames.length - 1) {{ frameIdx += 1; renderFrame(); }}
  }});
  scrubber.addEventListener("input", function() {{
    currentMs = Number(scrubber.value || 0);
    syncTimeline();
  }});
  btnPlay.addEventListener("click", function() {{
    if (playing) {{ stopPlay(); return; }}
    var f = frames[frameIdx];
    if (!f) return;
    var dur = Math.max(1, f.duration_ms || 1000);
    if (currentMs >= dur) {{
      currentMs = 0;
      syncTimeline();
    }}
    playing = true;
    btnPlay.setAttribute("aria-pressed", "true");
    btnPlay.textContent = labels.pause;
    lastTick = Date.now();
    if (voiceEnabled && window.speechSynthesis && f.spoken) {{
      try {{
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(f.spoken);
        u.lang = scene.language === "en" ? "en-US" : "zh-CN";
        window.speechSynthesis.speak(u);
      }} catch (e) {{}}
    }}
    timerId = setInterval(function() {{
      var now = Date.now();
      currentMs += (now - lastTick);
      lastTick = now;
      var frameDur = Math.max(1, f.duration_ms || 1000);
      if (currentMs >= frameDur) {{
        currentMs = frameDur;
        syncTimeline();
        stopPlay();
      }} else {{
        syncTimeline();
      }}
    }}, 80);
  }});
  btnVoice.addEventListener("click", function() {{
    voiceEnabled = !voiceEnabled;
    btnVoice.setAttribute("aria-pressed", voiceEnabled ? "true" : "false");
  }});
  if (btnEye) {{
    btnEye.addEventListener("click", function() {{
      var hidden = document.body.getAttribute("data-answers-hidden") === "true";
      var next = !hidden;
      document.body.setAttribute("data-answers-hidden", next ? "true" : "false");
      btnEye.setAttribute("aria-pressed", next ? "true" : "false");
      btnEye.textContent = next ? labels.eye_show : labels.eye_hide;
    }});
  }}
  document.querySelectorAll("[data-paper-btn]").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      setPaper(btn.getAttribute("data-paper-btn") || "warm-parchment");
    }});
  }});
  window.addEventListener("keydown", function(ev) {{
    var active = document.activeElement;
    if (active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName)) return;
    if (ev.key === "ArrowLeft") {{ stopPlay(); if (frameIdx > 0) {{ frameIdx -= 1; renderFrame(); }} }}
    if (ev.key === "ArrowRight") {{ stopPlay(); if (frameIdx < frames.length - 1) {{ frameIdx += 1; renderFrame(); }} }}
  }});
  setPaper(scene.paper_theme || "warm-parchment");
  renderFrame();
}})();
</script>
</body>
</html>
"""


@motion_router.post(
    "/motion-compile",
    response_model=MotionSceneDeck,
    operation_id="compile_whiteboard_motion_scene",
    summary="Compile a WhiteboardLessonDeck into a 2D-deconflicted MotionSceneDeck (v2)",
)
async def compile_whiteboard_motion_endpoint(
    payload: MotionCompileRequest,
) -> MotionSceneDeck:
    """Compile a whiteboard lesson deck with karaoke spans, camera keyframes, and 2D auto-deconfliction."""
    try:
        return compile_motion_scene(
            payload.deck,
            cue_timings=payload.cue_timings,
            layout_overrides=payload.layout_overrides,
            canvas_width=payload.canvas_width,
            canvas_height=payload.canvas_height,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@motion_router.post(
    "/rubric-score",
    response_model=BoardRubricReport,
    operation_id="score_whiteboard_openmaic_rubric",
    summary="Evaluate a whiteboard deck across the OpenMAIC 5-dimension quality rubric",
)
async def score_whiteboard_rubric_endpoint(
    payload: RubricScoreRequest,
) -> BoardRubricReport:
    """Return a 0-100 OpenMAIC 5-dimension rubric report with actionable Chinese feedback."""
    try:
        return evaluate_board_rubric(
            payload.deck,
            layout_elements_by_frame=payload.layout_elements_by_frame,
            canvas_width=payload.canvas_width,
            canvas_height=payload.canvas_height,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@motion_router.post(
    "/export-offline-html",
    response_class=WireResponse,
    responses=media_response("text/html"),
    operation_id="export_whiteboard_offline_html",
    summary="Export a self-contained zero-network interactive HTML whiteboard lecture",
)
async def export_whiteboard_offline_html_endpoint(
    payload: ExportOfflineHtmlRequest,
) -> HTMLResponse:
    """Return a sanitized offline-capable single-file HTML lecture with inline styles and zero external CDN."""
    html_doc = build_offline_interactive_html(
        payload.deck,
        title=payload.title,
        paper_theme=payload.paper_theme,
        include_answer_mask=payload.include_answer_mask,
        language=payload.language,
    )
    safe_stem = (
        _FILENAME_SAFE_RE.sub("-", str(payload.deck.deck_id or "lucern-board")).strip("-")
        or "lucern-board"
    )
    return HTMLResponse(
        content=html_doc,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_stem[:48]}.html"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


router.include_router(motion_router, prefix="/api/whiteboard")


__all__ = [
    "ExportOfflineHtmlRequest",
    "MotionCompileRequest",
    "PaperSurfaceLiteral",
    "RubricScoreRequest",
    "build_offline_interactive_html",
    "motion_router",
    "router",
]
