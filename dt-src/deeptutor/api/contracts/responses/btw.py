"""Strictly typed request and response contracts for ephemeral /btw side-questions."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BtwRequest(BaseModel):
    """Input payload for a zero-pollution ephemeral /btw side-question."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Side-question asked by the learner without mutating active session state.",
    )
    context_excerpt: str | None = Field(
        default=None,
        max_length=3000,
        description="Optional read-only excerpt from the current learning view or selection.",
    )
    parent_session_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional parent chat session ID for read-only last-4-turns context.",
    )
    material_id: str | None = Field(
        default=None,
        max_length=160,
        description="Optional reading material ID for read-only page context lookup.",
    )
    locator: str | None = Field(
        default=None,
        max_length=64,
        description="Optional page or locator reference (e.g. '12', 'p.12', '[p.12]').",
    )
    step_scaffold_session_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional active step-scaffold session ID to enforce #3 V2 spoiler firewall.",
    )
    frame_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional active whiteboard frame ID for anchor jump-back.",
    )
    language: Literal["zh", "en"] = Field(
        default="zh",
        description="Preferred reply language.",
    )

    @field_validator("locator", mode="before")
    @classmethod
    def _coerce_locator_to_str(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("locator must be a string or integer, not a boolean")
        if isinstance(value, int):
            return str(value)
        return value


class BtwResponse(BaseModel):
    """Strictly typed response payload for ephemeral /btw side-questions."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(
        default="",
        description="Semantic-Wave short answer, guarded conceptual hint, or fallback notice.",
    )
    spoiler_guarded: bool = Field(
        default=False,
        description="True when #3 V2 spoiler firewall intercepted potential step/answer leakage.",
    )
    spoiler_notice: str = Field(
        default="",
        description="Localized explanation shown when spoiler firewall is triggered.",
    )
    status: Literal["ok", "no_llm_configured", "error"] = Field(
        ...,
        description="Execution status; unconfigured LLM degrades gracefully with HTTP 200.",
    )
    copyable_prompt: str = Field(
        default="",
        description="Structured spoiler-safe prompt ready to copy to external web AI on fallback.",
    )
    latency_ms: int = Field(
        default=0,
        ge=0,
        description="Server-side processing duration in milliseconds.",
    )
    source: Literal["llm", "prebaked_offline", "fallback"] = Field(
        default="llm",
        description="Origin of the side-question answer ('prebaked_offline' for <10ms offline pack hits).",
    )
    jump_anchor_id: str | None = Field(
        default=None,
        description="Whiteboard frame/block anchor ID to jump back to.",
    )
    core_memory_card_text: str = Field(
        default="",
        description="<=120-char distilled learner memory card attached read-only.",
    )


class BtwPrereqConcept(BaseModel):
    """Clickable prerequisite concept capsule returned at the end of a fast /btw stream."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=120)
    question: str = Field(..., min_length=1, max_length=400)


class BtwReadingScope(BaseModel):
    """Bounded source selection for the zero-tool reading stream."""

    model_config = ConfigDict(extra="forbid")
    scope: Literal["book", "section"]
    page_from: int | None = Field(default=None, ge=1, le=99999, strict=True)
    page_to: int | None = Field(default=None, ge=1, le=99999, strict=True)
    recent_pages: list[Annotated[int, Field(ge=1, le=99999, strict=True)]] | None = Field(
        default=None, max_length=4
    )


class BtwStreamRequest(BtwRequest):
    """Input payload for true-streaming fast-intuition /api/chat/btw/stream."""

    search_scope: BtwReadingScope | None = None

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    step_index: int | None = Field(
        default=None,
        ge=1,
        le=200,
        description="Optional 1-based derivation step index being branched.",
    )
    derivation_anchor: str | None = Field(
        default=None,
        max_length=240,
        description="Optional derivation step label or equation anchor.",
    )
    anchor_excerpt: str | None = Field(
        default=None,
        max_length=1500,
        description="Optional focused excerpt of the anchored derivation step or equation.",
    )
    analogy_directive: str | None = Field(
        default=None,
        max_length=600,
        description="Optional analogy directive reserved for upstream analogy module integration.",
    )
    image_base64: str | None = Field(
        default=None,
        max_length=4_500_000,
        description="Optional base64-encoded image snip for formula/diagram fast-intuition ask.",
    )
    image_mime_type: Literal["image/png", "image/jpeg", "image/webp"] = Field(
        default="image/png",
        description="MIME type for image_base64 when supplied.",
    )

    @field_validator("step_index", mode="before")
    @classmethod
    def _reject_non_int_step_index(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("step_index must be a positive integer, not a boolean or float")
        return value
