"""Accumulate OpenAI-compatible streaming tool-call deltas.

Three call sites replay the same provider wire protocol — the chat agent
loop, the explore capability, and the labeled step runner — so the rule for
each field is stated here once instead of being restated per site:

* ``id`` and ``name`` arrive **complete** on whichever delta carries them.
  A provider may repeat them on every subsequent chunk. Assign, never append.
* ``arguments`` arrives as **fragments** that must be concatenated.
* Provider extensions attached to the call arrive **complete** and must be
  preserved. Gemini thinking models put the opaque signature required by the
  next tool round in ``extra_content.google.thought_signature`` (#1181).

Appending a complete field is issue #937: a router that re-sent ``id`` on
every chunk grew it to 47241 characters, far past the 64-character limit the
provider itself enforces, so the round died with HTTP 400 and the user got
the "could not produce a useful response" fallback. The same append also
corrupted ``name`` into ``toolnametoolnametoolname``, which no registry can
resolve — latent for that reporter's gateway, fatal for any gateway that
repeats the name.

The services-layer provider keeps its own accumulator
(``openai_compat_provider._accum_tc``): it already applies these same rules
and reads deltas that may be plain dicts rather than SDK objects, so folding
it in here would widen the blast radius without fixing anything.
"""

from __future__ import annotations

import json
from typing import Any

from deeptutor.services.llm.types import complete_tool_arguments, finish_was_truncated

__all__ = ["ToolCallAccumulator"]


def _is_complete_json_object(raw: str) -> bool:
    """Return True when *raw* is already a complete JSON object string."""
    stripped = raw.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return False
    try:
        return isinstance(json.loads(stripped), dict)
    except ValueError:
        return False


class ToolCallAccumulator:
    """Fold a stream of ``delta.tool_calls`` entries into whole tool calls."""

    def __init__(self) -> None:
        self._parts: dict[int, dict[str, Any]] = {}
        self._index_to_slot: dict[int, int] = {}
        self._last_slot: int | None = None
        self._finish_reason: str | None = None
        self._raw_finish_reason: str | None = None

    @property
    def finish_reason(self) -> str | None:
        """Observed terminal finish reason, preserving truncation over later trailers (#3608)."""
        return self._finish_reason

    @property
    def raw_finish_reason(self) -> str | None:
        """Original provider finish reason before normalization (#3608)."""
        return self._raw_finish_reason or self._finish_reason

    @property
    def is_truncated(self) -> bool:
        return finish_was_truncated(self._finish_reason) or finish_was_truncated(
            self._raw_finish_reason
        )

    @property
    def has_incomplete_arguments(self) -> bool:
        for part in self._parts.values():
            if not part.get("name"):
                continue
            raw = str(part.get("arguments") or "")
            if raw.strip() and not complete_tool_arguments(raw):
                return True
        return False

    def observe_finish_reason(
        self,
        finish_reason: str | None,
        *,
        raw_finish_reason: str | None = None,
    ) -> None:
        """Record finish_reason without letting a non-truncated reason clobber truncation."""
        for attr, incoming in (
            ("_finish_reason", finish_reason),
            ("_raw_finish_reason", raw_finish_reason),
        ):
            cleaned = str(incoming or "").strip() or None
            if cleaned is None:
                continue
            current = getattr(self, attr)
            if finish_was_truncated(current) and not finish_was_truncated(cleaned):
                continue
            setattr(self, attr, cleaned)
        if finish_was_truncated(self._raw_finish_reason) and not finish_was_truncated(
            self._finish_reason
        ):
            self._finish_reason = self._raw_finish_reason

    @property
    def last_slot(self) -> int | None:
        """Most recently updated slot, independent of colliding provider indices."""
        return self._last_slot

    def _should_split_slot(
        self,
        existing: dict[str, Any],
        *,
        tc_id: str,
        fn_name: str,
        fn_args: str,
    ) -> bool:
        """Whether a delta targeting *existing* actually starts a distinct call.

        Gemini's OpenAI-compatible SSE stream omits ``index`` or sends
        ``index=0`` on every parallel tool call while giving each call a
        distinct ``id``. Putting distinct calls in the same slot overwrites
        ``id``/``name`` and concatenates their JSON objects into
        ``{...}{...}``, which breaks dispatch and causes Gemini to reject all
        subsequent rounds with HTTP 400 INVALID_ARGUMENT.
        """
        existing_id = str(existing.get("id") or "")
        if tc_id and existing_id and tc_id != existing_id:
            return True
        if not tc_id and fn_name and existing.get("name"):
            if fn_name != existing["name"]:
                return True
            if _is_complete_json_object(str(existing.get("arguments") or "")) and fn_args.lstrip().startswith("{"):
                return True
        return False

    def _resolve_slot(
        self,
        raw_index: Any,
        *,
        tc_id: str,
        fn_name: str,
        fn_args: str,
    ) -> int:
        if tc_id:
            for existing_slot, existing_part in self._parts.items():
                if existing_part.get("id") == tc_id:
                    if raw_index is not None:
                        self._index_to_slot[int(raw_index)] = existing_slot
                    self._last_slot = existing_slot
                    return existing_slot

        if raw_index is not None:
            idx = int(raw_index)
            candidate = self._index_to_slot.get(idx)
            if candidate is not None and candidate in self._parts:
                if self._should_split_slot(
                    self._parts[candidate], tc_id=tc_id, fn_name=fn_name, fn_args=fn_args
                ):
                    slot = max(self._parts) + 1
                else:
                    slot = candidate
            elif idx in self._parts:
                if self._should_split_slot(
                    self._parts[idx], tc_id=tc_id, fn_name=fn_name, fn_args=fn_args
                ):
                    slot = max(self._parts) + 1
                else:
                    slot = idx
            else:
                slot = idx
            self._index_to_slot[idx] = slot
            self._last_slot = slot
            return slot

        if not self._parts:
            slot = 0
        else:
            last = (
                self._last_slot
                if self._last_slot is not None and self._last_slot in self._parts
                else max(self._parts)
            )
            if self._should_split_slot(
                self._parts[last], tc_id=tc_id, fn_name=fn_name, fn_args=fn_args
            ):
                slot = max(self._parts) + 1
            else:
                slot = last
        self._last_slot = slot
        return slot

    def feed(self, tc_delta: Any) -> int:
        """Fold one tool-call delta in; return the characters it contributed.

        The count covers ``name`` and ``arguments`` only, matching what
        callers bill as provider output.
        """
        raw_index = getattr(tc_delta, "index", None)
        tcid_raw = getattr(tc_delta, "id", None)
        tc_id = str(tcid_raw) if tcid_raw else ""

        fn = getattr(tc_delta, "function", None)
        fn_name_raw = getattr(fn, "name", None) if fn is not None else None
        fn_name = str(fn_name_raw) if fn_name_raw else ""
        fn_args_raw = getattr(fn, "arguments", None) if fn is not None else None
        fn_args = str(fn_args_raw) if fn_args_raw else ""

        slot = self._resolve_slot(
            raw_index,
            tc_id=tc_id,
            fn_name=fn_name,
            fn_args=fn_args,
        )
        part = self._parts.setdefault(slot, {"id": "", "name": "", "arguments": ""})

        if tc_id:
            part["id"] = tc_id

        # Gemini's OpenAI-compatible endpoint adds ``extra_content`` to the
        # tool-call delta. The OpenAI SDK keeps unknown response fields on the
        # model, so preserve the extension as an opaque object and replay it on
        # the assistant tool-call message. Assign rather than merge: like the
        # id/name fields, the provider sends this metadata as a complete value.
        extra_content = getattr(tc_delta, "extra_content", None)
        if isinstance(extra_content, dict) and extra_content:
            part["extra_content"] = extra_content

        if fn is None:
            return 0

        chars = 0
        if fn_name:
            part["name"] = fn_name
            chars += len(fn_name)
        if fn_args:
            part["arguments"] += fn_args
            chars += len(fn_args)
        return chars

    def part_at(self, index: int) -> dict[str, Any] | None:
        """The part a provider index is folding into, if it exists yet.

        Lets a caller read one call's running ``name``/``arguments`` right
        after feeding a delta for it, without guessing that the provider's
        indices happen to line up with list positions.
        """
        return self._parts.get(int(index))

    def ordered(self) -> list[dict[str, Any]]:
        """Every accumulated part, in provider index order, unfiltered."""
        return [self._parts[key] for key in sorted(self._parts)]

    def collected(self) -> list[dict[str, Any]]:
        """Dispatchable tool calls: named parts only, with defaults applied.

        A provider that streams arguments but never an ``id`` still needs one
        to correlate the result message, hence the positional fallback.
        """
        calls: list[dict[str, Any]] = []
        for index, part in sorted(self._parts.items()):
            if not part.get("name"):
                continue
            call: dict[str, Any] = {
                "id": part.get("id") or f"call_{index}",
                "name": part.get("name", ""),
                "arguments": part.get("arguments") or "{}",
            }
            extra_content = part.get("extra_content")
            if isinstance(extra_content, dict) and extra_content:
                call["extra_content"] = extra_content
            calls.append(call)
        return calls
