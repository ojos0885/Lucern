"""Split a provider's inline ``<think>`` blocks out of a content stream.

Reasoning models differ in *where* they put their reasoning. Some report it on
a dedicated channel (``delta.reasoning_content``), and some — Qwen's thinking
models, DeepSeek-R1 through several proxies, a number of local builds — simply
write it into the content channel wrapped in ``<think>`` tags.

That second group has to be split at streaming time, in one place, because
every consumer downstream is wrong otherwise: the live bubble shows the
model's private deliberation, the persisted message keeps it, and the loop's
finish detection reads it as an answer. Splitting here routes it to the trace
instead, where a reader can open it deliberately.

The raw text — tags included — still goes back into the LLM conversation
untouched, because that is the transcript the model expects to see.

This lives in the runtime layer rather than beside the chat loop so the other
executors (labeled steps, the exploration pre-pass, the notebook and CoWriter
agents) can route reasoning the same way instead of discarding it.
"""

from __future__ import annotations

import re

__all__ = [
    "THINK_CLOSE_RE",
    "THINK_OPEN_RE",
    "InlineThinkFilter",
    "split_inline_think",
]

THINK_OPEN_RE = re.compile(
    r"(?:<\s*(?:think(?:ing)?|thought|reasoning)\b[^>]*>|<\|begin_of_thought\|>)",
    re.IGNORECASE,
)
THINK_CLOSE_RE = re.compile(
    r"(?:<\s*/\s*(?:think(?:ing)?|thought|reasoning)\s*>|<\|end_of_thought\|>)",
    re.IGNORECASE,
)
# Longest partial tag worth waiting a chunk for (e.g. "<|begin_of_thought|>" + slack).
_TAG_HOLDBACK_CHARS = 32


class InlineThinkFilter:
    """Incremental extended ``<think>``/``<thinking>``/``<thought>``/``<reasoning>``
    splitter for streamed content, including template-prefilled orphan close-tag recovery."""

    def __init__(
        self,
        *,
        initial_in_think: bool = False,
        orphan_close_holdback: int = 0,
    ) -> None:
        self._buffer = ""
        self._in_think = bool(initial_in_think)
        self._seen_any_tag = bool(initial_in_think)
        self._orphan_close_holdback = max(0, int(orphan_close_holdback))
        self._emitted_content_chars = 0

    def feed(self, chunk: str) -> list[tuple[str, str]]:
        """Consume *chunk*; return ``(kind, text)`` segments, kind in
        ``{"content", "thinking"}``. May hold back a partial trailing tag
        until the next chunk (``flush`` releases it at stream end)."""
        self._buffer += chunk
        segments: list[tuple[str, str]] = []
        while True:
            if self._in_think:
                match = THINK_CLOSE_RE.search(self._buffer)
                if match is None:
                    break
                if match.start() > 0:
                    segments.append(("thinking", self._buffer[: match.start()]))
                self._buffer = self._buffer[match.end() :]
                self._in_think = False
                self._seen_any_tag = True
                continue

            open_m = THINK_OPEN_RE.search(self._buffer)
            close_m = THINK_CLOSE_RE.search(self._buffer)
            if open_m is not None and (close_m is None or open_m.start() < close_m.start()):
                if open_m.start() > 0:
                    segments.append(("content", self._buffer[: open_m.start()]))
                    self._emitted_content_chars += open_m.start()
                self._buffer = self._buffer[open_m.end() :]
                self._in_think = True
                self._seen_any_tag = True
                continue
            if close_m is not None:
                # Template-prefilled orphan close tag (e.g. Ollama/vLLM prefilling "<think>\n")
                # before any explicit open tag: reclassify prefix as thinking and drop the tag.
                if close_m.start() > 0:
                    seg_kind = "thinking" if not self._seen_any_tag else "content"
                    segments.append((seg_kind, self._buffer[: close_m.start()]))
                    if seg_kind == "content":
                        self._emitted_content_chars += close_m.start()
                self._buffer = self._buffer[close_m.end() :]
                self._seen_any_tag = True
                continue
            break

        if (
            not self._in_think
            and not self._seen_any_tag
            and self._orphan_close_holdback > 0
            and self._emitted_content_chars == 0
            and len(self._buffer) <= self._orphan_close_holdback
        ):
            return segments

        segments.extend(self._drain_buffer())
        return segments

    def disable_orphan_holdback(self) -> list[tuple[str, str]]:
        """Disable orphan ``</think>`` holdback once native reasoning arrives.

        Immediately releases any non-tag-partial buffered text as
        ``("content", ...)`` segments while preserving partial-tag holdback.
        """
        self._orphan_close_holdback = 0
        if self._in_think or not self._buffer:
            return []
        return self._drain_buffer()

    def _drain_buffer(self) -> list[tuple[str, str]]:
        segments: list[tuple[str, str]] = []
        emit_upto = len(self._buffer)
        tag_start = self._buffer.rfind("<")
        if (
            tag_start != -1
            and len(self._buffer) - tag_start <= _TAG_HOLDBACK_CHARS
            and ">" not in self._buffer[tag_start:]
        ):
            emit_upto = tag_start
        if emit_upto > 0:
            kind = self._kind()
            segments.append((kind, self._buffer[:emit_upto]))
            if kind == "content":
                self._emitted_content_chars += emit_upto
            self._buffer = self._buffer[emit_upto:]
        return segments

    def flush(self) -> list[tuple[str, str]]:
        """Release whatever is still buffered (stream ended)."""
        if not self._buffer:
            return []
        kind = self._kind()
        segments = [(kind, self._buffer)]
        if kind == "content":
            self._emitted_content_chars += len(self._buffer)
        self._buffer = ""
        return segments

    def _kind(self) -> str:
        return "thinking" if self._in_think else "content"


def split_inline_think(text: str) -> list[tuple[str, str]]:
    """Split a complete (non-streamed) string into content/thinking segments.

    For executors that collect a whole response before reporting it: the same
    routing rule as the streaming filter, applied once, including orphan
    leading ``</think>`` recovery.
    """
    inline = InlineThinkFilter(orphan_close_holdback=len(text or ""))
    return [*inline.feed(text), *inline.flush()]
