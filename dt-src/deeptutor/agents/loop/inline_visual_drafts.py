"""Publish lightweight loading skeletons while ``show_inline_visual`` streams.

Mirrors :mod:`deeptutor.agents.loop.ask_user_drafts` so the reader sees a calm
placeholder card (title, visualizer badge, and ``loading_messages``) while a
large interactive HTML/SVG/geometry payload is still streaming, then replaces
that skeleton in place once ``show_inline_visual`` returns its validated
envelope.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import time
from typing import Any

from deeptutor.core.trace import merge_trace_metadata

__all__ = [
    "INLINE_VISUAL_DRAFT_TRACE_KIND",
    "InlineVisualDraftEmitter",
    "build_inline_visual_preview",
]

INLINE_VISUAL_DRAFT_TRACE_KIND = "inline_visual_draft"
_TOOL_NAME = "show_inline_visual"
_MIN_GROWTH_CHARS = 32
_MIN_INTERVAL_S = 0.20

_TITLE_RE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"')
_VISUALIZER_RE = re.compile(r'"visualizer"\s*:\s*"((?:[^"\\]|\\.)*)"')
_DESC_RE = re.compile(r'"description"\s*:\s*"((?:[^"\\]|\\.)*)"')
_LOADING_ARRAY_START_RE = re.compile(r'"loading_messages"\s*:\s*\[')


def _extract_partial_string_array(text: str, start_idx: int, *, limit: int = 6) -> list[str]:
    """Quote-aware extractor for partial JSON string arrays (handles brackets like ``[0, 1]``)."""
    out: list[str] = []
    n = len(text)
    i = start_idx
    while i < n and len(out) < limit:
        ch = text[i]
        if ch == "]":
            break
        if ch != '"':
            i += 1
            continue
        i += 1
        buf: list[str] = []
        escaped = False
        closed = False
        while i < n:
            c = text[i]
            if escaped:
                buf.append("\\" + c)
                escaped = False
                i += 1
                continue
            if c == "\\":
                escaped = True
                i += 1
                continue
            if c == '"':
                closed = True
                i += 1
                break
            buf.append(c)
            i += 1
        if closed:
            cleaned = _unescape_json_fragment("".join(buf)).strip()[:120]
            if cleaned:
                out.append(cleaned)
    return out


def _call_key(call_id: str) -> str:
    return (call_id or "").split("|", 1)[0]


def _unescape_json_fragment(raw: str) -> str:
    try:
        return str(json.loads(f'"{raw}"'))
    except Exception:
        return raw.replace('\\"', '"').replace("\\n", " ").strip()


def build_inline_visual_preview(arguments_text: str) -> dict[str, Any] | None:
    """Extract a renderable draft preview from partial ``show_inline_visual`` JSON."""
    text = str(arguments_text or "").strip()
    if not text or not text.startswith("{"):
        return None

    title = ""
    visualizer = ""
    description = ""
    loading_messages: list[str] = []

    parsed: dict[str, Any] | None = None
    try:
        candidate = json.loads(text)
        if isinstance(candidate, dict):
            parsed = candidate
    except Exception:
        parsed = None

    if parsed is not None:
        title = str(parsed.get("title") or "").strip()[:160]
        visualizer = str(parsed.get("visualizer") or "").strip().lower()[:40]
        description = str(parsed.get("description") or "").strip()[:300]
        raw_msgs = parsed.get("loading_messages")
        if isinstance(raw_msgs, list):
            loading_messages = [
                str(item).strip()[:120]
                for item in raw_msgs
                if isinstance(item, str) and str(item).strip()
            ][:6]
    else:
        m_title = _TITLE_RE.search(text)
        if m_title:
            title = _unescape_json_fragment(m_title.group(1)).strip()[:160]
        m_viz = _VISUALIZER_RE.search(text)
        if m_viz:
            visualizer = _unescape_json_fragment(m_viz.group(1)).strip().lower()[:40]
        m_desc = _DESC_RE.search(text)
        if m_desc:
            description = _unescape_json_fragment(m_desc.group(1)).strip()[:300]
        m_msgs = _LOADING_ARRAY_START_RE.search(text)
        if m_msgs:
            loading_messages = _extract_partial_string_array(text, m_msgs.end(), limit=6)

    if not (title or visualizer or loading_messages):
        return None

    return {
        "title": title,
        "visualizer": visualizer or "html",
        "description": description,
        "loading_messages": loading_messages,
        "bytes_streamed": len(text),
    }


@dataclass
class _DraftState:
    published_length: int = 0
    published_at: float = 0.0
    published_signature: str = ""


@dataclass
class InlineVisualDraftEmitter:
    """Turn streamed ``show_inline_visual`` arguments into skeleton progress events."""

    stream: Any
    source: str
    stage: str
    metadata: dict[str, Any]
    _calls: dict[str, _DraftState] = field(default_factory=dict)

    async def observe(
        self,
        *,
        call_id: str,
        tool_name: str,
        arguments: str,
        force: bool = False,
    ) -> None:
        if tool_name != _TOOL_NAME:
            return
        text = arguments or ""
        key = _call_key(call_id)
        state = self._calls.setdefault(key, _DraftState())
        now = time.monotonic()
        grown = len(text) - state.published_length
        if (
            not force
            and state.published_length
            and (grown < _MIN_GROWTH_CHARS or now - state.published_at < _MIN_INTERVAL_S)
        ):
            return

        payload = build_inline_visual_preview(text)
        if payload is None:
            return
        # Dedupe on semantic fields so payload HTML tokens streaming after title/loading_messages
        # don't spam redundant UI updates.
        signature = json.dumps(
            {
                "title": payload["title"],
                "visualizer": payload["visualizer"],
                "description": payload["description"],
                "loading_messages": payload["loading_messages"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if signature == state.published_signature:
            state.published_length = len(text)
            state.published_at = now
            return

        state.published_length = len(text)
        state.published_at = now
        state.published_signature = signature
        await self.stream.progress(
            "",
            source=self.source,
            stage=self.stage,
            metadata=merge_trace_metadata(
                self.metadata,
                {
                    "trace_kind": INLINE_VISUAL_DRAFT_TRACE_KIND,
                    "tool_name": _TOOL_NAME,
                    "draft_call_id": key,
                    "inline_visual_draft": payload,
                },
            ),
        )

    async def settle(self, tool_calls: list[dict[str, Any]]) -> None:
        for call in tool_calls:
            call_id = str(call.get("id") or "")
            if _call_key(call_id) not in self._calls:
                continue
            await self.observe(
                call_id=call_id,
                tool_name=str(call.get("name") or ""),
                arguments=str(call.get("arguments") or ""),
                force=True,
            )
