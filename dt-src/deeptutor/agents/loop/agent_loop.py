"""Single-loop chat agent.

One chat turn = ONE agent loop over a single growing conversation:

* each round is one LLM call; its text streams to the user as a ``content``
  block, and its tool calls are dispatched with their ``role=tool`` results
  appended back into the conversation;
* a round that calls tools may narrate its work in the live trace. The durable
  assistant message uses the accepted finish response;
* a round that calls NO tools is the ``finish``: its text closes the answer and
  the loop ends (the model deciding it is done; a first round without tool
  calls is the "no exploration needed" fast path);
* if the exploration budget runs out while work is still in protocol, a
  small bounded settlement phase keeps tools available for already-started
  follow-up (including user input); one final tool-less round is forced only
  after that settlement allowance is exhausted.

``ask_user`` pauses the turn for a reply and resumes in-protocol; an
unresolved pause (or a terminator tool) halts the turn.

There is no separate respond pass and no text destination has to be guessed:
every round's text streams to the user as it is generated and stays there. The
``call_status`` marker a completed round emits describes its phase —
``call_role`` (``narration`` = more work follows, ``finish`` = terminal) says
where the turn is. ``answer_visible`` remains true for compatibility; published
answer text is never retracted by a finish check.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
import inspect
import json
import logging
from time import monotonic
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.agents.loop.answer_review import (
    AnswerReviewMode,
    cache_preserving_review_messages,
    extract_physical_page_from_source,
    format_grounding_review_summary,
    formula_absence_conflicts,
    has_reading_material,
    needs_answer_review,
    resolve_answer_review_mode,
    sync_turn_evidence_ledger,
)
from deeptutor.agents.loop.ask_user_drafts import AskUserDraftEmitter
from deeptutor.agents.loop.inline_visual_drafts import InlineVisualDraftEmitter
from deeptutor.agents.loop.context_budget import LLMRequestSnapshot
from deeptutor.agents.loop.deterministic_audit import (
    _deterministic_summary,
    emit_grounding_correction_observation,
    get_evidence_ledger,
    run_tier0_audit,
    run_tier1_fast_check,
)
from deeptutor.agents.loop.dsml_tool_calls import DSMLStreamFilter, has_dsml_tool_calls
from deeptutor.agents.loop.loop_state import (
    AgentLoopState,
    LLMCallResult,
    LoopOutcome,
    _answer_complete,
    _assistant_round_message,
    _join_answer_parts,
    _provider_response_state,
    _reasoning_budget_exhausted,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.trace import build_trace_metadata, merge_trace_metadata, new_call_id
from deeptutor.runtime.agentic.messages import (
    extend_transient_model_messages,
    image_content_hashes,
    with_transient_model_messages,
)
from deeptutor.runtime.agentic.think_stream import InlineThinkFilter
from deeptutor.runtime.agentic.tool_call_stream import ToolCallAccumulator
from deeptutor.runtime.agentic.tool_dispatch import DispatchOutcome
from deeptutor.runtime.agentic.usage import message_content_chars, record_streamed_usage
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm import (
    LLMProviderTransportError,
    LLMReasoningBudgetExhausted,
    clean_thinking_tags,
    supports_streaming,
)
from deeptutor.services.llm import finish_was_truncated as _finish_was_truncated
from deeptutor.services.llm.exceptions import ProviderContextWindowError
from deeptutor.services.llm.image_replay import deduplicate_user_images
from deeptutor.services.llm.multimodal import (
    has_image_parts,
    should_degrade_to_text,
    strip_image_parts_inplace,
)
from deeptutor.services.llm.prompt_cache import create_with_cache_fallback
from deeptutor.services.llm.request_compat import (
    close_rejected_response,
    is_forced_tool_choice_unsupported,
    is_image_input_unsupported,
    is_stream_options_unsupported,
    is_tool_schema_unsupported,
    is_transient_transport_error,
)
from deeptutor.services.llm.stream_progress import (
    DEFAULT_STREAM_IDLE_TIMEOUT_S,
    DEFAULT_STREAM_OPEN_TIMEOUT_S,
    StreamProgressBudget,
    effective_stream_base_timeouts,
    extract_reasoning_effort,
    resolve_stream_timeouts,
)
from deeptutor.services.llm.turn_errors import failure_text
from deeptutor.services.llm.types import complete_tool_arguments, finish_allows_tools
from deeptutor.services.llm.usage_frame import usage_breakdown
from deeptutor.services.llm.utils import local_endpoint_address

if TYPE_CHECKING:  # pragma: no cover
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline

logger = logging.getLogger(__name__)

# The loop runs over a single conversation. Its configured round budget covers
# exploration; bounded settlement and the emergency hard finish are separate.
LOOP_STAGE = "responding"
# Settlement is deliberately small but large enough for the longest built-in
# interaction boundary: register state -> ask/resume -> record result -> reply.
# A single additional tool-less hard finish follows if all of these rounds
# still request tools. A receipt-backed capability delivery can use that final
# round instead, with a restricted tool surface: the bound stays exploration + 4.
MAX_SETTLEMENT_ROUNDS = 3
# Reasoning-only completions can recur when a model rewrites its plan instead
# of acting. Give it a stronger directive on the second miss, then use the
# forced tool-less finish instead of spending the full exploration budget on
# the same failure.
MAX_REASONING_ONLY_RECOVERIES = 2
# The shared client disables SDK retries; this single short retry also covers
# SSE connections that fail before yielding any
# user-visible output. Once output is visible, replay is unsafe because it can
# duplicate prose or tool calls.
_PROVIDER_RETRY_DELAYS = (0.5,)
_STREAM_OPEN_TIMEOUT_SECONDS = DEFAULT_STREAM_OPEN_TIMEOUT_S
_STREAM_IDLE_TIMEOUT_SECONDS = DEFAULT_STREAM_IDLE_TIMEOUT_S


async def _bounded_stream_chunks(stream: Any, progress: StreamProgressBudget):
    """Headers and empty heartbeats do not reset the first-output deadline."""
    iterator = stream.__aiter__()
    try:
        while True:
            try:
                chunk = await asyncio.wait_for(iterator.__anext__(), progress.remaining())
            except StopAsyncIteration:
                return
            except TimeoutError:
                raise LLMProviderTransportError("The model provider stream timed out.") from None
            progress.observe(chunk)
            yield chunk
    finally:
        if iterator is not stream:
            from deeptutor.core.stream_cleanup import close_stream

            await close_stream(iterator)


def _append_directive_to_parts(parts: list[Any], instruction: str) -> list[Any]:
    """Extend a multimodal user message with a text directive, keeping its parts.

    The trailing user message can carry content parts: a chat PDF's embedded
    images arrive as ``image_url`` blocks beside the text that references them.
    Text is appended to the message's own text part (the parts-list analogue of
    the plain-string branch in :meth:`AgentLoop._append_loop_instruction`), and
    a message holding nothing but images gets a text part of its own.

    Only the directive is added. Rebuilding the message as a string instead
    would fold every ``data:...;base64,`` payload into prompt text and send the
    image bytes to the provider as language tokens on the next round.
    """
    updated = list(parts)
    for index in range(len(updated) - 1, -1, -1):
        part = updated[index]
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            prior = part["text"].rstrip()
            merged = f"{prior}\n\n{instruction}" if prior else instruction
            updated[index] = {**part, "text": merged}
            return updated
    updated.append({"type": "text", "text": instruction})
    return updated


def _reasoning_item_text(item: dict[str, Any]) -> str:
    """Extract display-safe text from a Responses reasoning output item."""
    parts: list[str] = []
    for block in item.get("content") or []:
        if not isinstance(block, dict):
            continue
        text = block.get("text")
        if text:
            parts.append(str(text))
    for summary in item.get("summary") or []:
        if not isinstance(summary, dict):
            continue
        text = summary.get("text")
        if text:
            parts.append(str(text))
    return "".join(parts)


class AgentLoop:
    """Run one chat turn as a single agent loop over one conversation."""

    def __init__(
        self,
        *,
        pipeline: "AgenticLoopPipeline",
        context: UnifiedContext,
        stream: StreamBus,
        client: Any,
        enabled_tools: list[str],
        tool_schemas: list[dict[str, Any]] | None,
    ) -> None:
        self.pipeline = pipeline
        self.context = context
        self.stream = stream
        self.client = client
        self.enabled_tools = enabled_tools
        self.tool_schemas = tool_schemas
        # Keep the schema catalog even if a provider rejects native ``tools``
        # and subsequent calls switch to DSML fallback. The parser still needs
        # the declared parameter types to decode string-marked containers.
        self._tool_schema_catalog = tool_schemas
        self._last_request: LLMRequestSnapshot | None = None
        self._request_tools: list[dict[str, Any]] | None = tool_schemas
        # #1611: retrieved pixels belong to this turn's requests, never to
        # durable history. Both loop engines share the same ordering/budget.
        self._transient_model_messages: list[dict[str, Any]] = []
        context.extension("source_visual_evidence")["image_hashes"] = []
        self._request_fingerprint = (context.runtime.previous_model_turn or {}).get(
            "request_fingerprint"
        )
        self.source = pipeline.event_source
        self.stage = pipeline.event_stage
        self._turn_t0 = monotonic()
        self._review_mode: AnswerReviewMode = resolve_answer_review_mode(context)
        self._answer_review = self._review_mode == "tier2_strict_blocking" or bool(
            needs_answer_review(context) and self._review_mode == "tier2_strict_blocking"
        )
        ledger = get_evidence_ledger(context)
        meta = context.metadata if isinstance(context.metadata, dict) else {}
        has_img_att = any(
            getattr(att, "type", "") == "image"
            and not str(getattr(att, "id", "") or "").startswith("rv-")
            for att in (getattr(context, "attachments", None) or ())
        )
        if has_img_att and (
            bool(meta.get("auto_reading_action"))
            or bool(meta.get("reading_material_id"))
        ):
            ledger.has_snip_image = True
        lat = context.extension("turn_latency")
        lat.setdefault("schema", "lucern.turn_latency.v1")
        lat["review_tier"] = self._review_mode
        lat.setdefault("llm_calls_count", 0)
        lat.setdefault("tool_calls_count", 0)
        lat.setdefault("prompt_tokens", 0)
        lat.setdefault("cache_hit_tokens", 0)
        lat.setdefault("reasoning_tokens", 0)
        self._rag_tool_references: dict[str, dict[str, str]] = {}
        self._withheld_answer_messages: list[dict[str, Any]] = []
        self._withheld_tool_messages: list[dict[str, Any]] = []
        self._active_messages: list[dict[str, Any]] = []
        self._active_state: AgentLoopState | None = None

    async def _timed_pre_loop(
        self, label: str, coro: Any
    ) -> str:
        t0 = monotonic()
        try:
            return str(await coro or "")
        finally:
            dt_ms = round((monotonic() - t0) * 1000.0, 2)
            lat = self.context.extension("turn_latency")
            lat.setdefault("schema", "lucern.turn_latency.v1")
            if label == "retrieval":
                lat["retrieval_ms"] = dt_ms
            elif label == "explore" and "explore_ms" not in lat:
                lat["explore_ms"] = dt_ms

    async def run(self) -> dict[str, Any]:
        state = AgentLoopState()
        # Optional async pre-pass briefings (e.g. explore_context) run BEFORE
        # the answer stage so they form their own preceding activity group and
        # their grounding can ride in the loop's user-message seed.
        # Partial ordering (M10-Fast §4.2): Reading runs first so scope and
        # fresh_source_ids exist, then ExploreContext and KB seed search run in parallel.
        briefing_fn = self.pipeline._capability_pre_loop_briefings
        briefing_params = inspect.signature(briefing_fn).parameters
        if "include_names" in briefing_params and "exclude_names" in briefing_params:
            reading_names = ("reading", "immersive_reading")
            reading_briefing = await briefing_fn(
                self.context, self.stream, include_names=reading_names
            )
            other_briefing, seed_block = await asyncio.gather(
                self._timed_pre_loop(
                    "explore",
                    briefing_fn(self.context, self.stream, exclude_names=reading_names),
                ),
                self._timed_pre_loop(
                    "retrieval",
                    self.pipeline._retrieve_kb_seed_block(self.context, self.stream),
                ),
            )
            capability_briefing = "\n\n".join(
                part
                for part in (
                    str(reading_briefing or "").strip(),
                    str(other_briefing or "").strip(),
                )
                if part
            )
        else:
            capability_briefing = await self._timed_pre_loop(
                "explore",
                briefing_fn(self.context, self.stream),
            )
            # Retrieval is its own stage, and it runs BEFORE the answer stage: the
            # seed search over mounted knowledge bases can dominate a first answer,
            # so its measured time belongs to 「检索」 rather than hiding inside
            # 「作答」.
            seed_block = await self._timed_pre_loop(
                "retrieval",
                self.pipeline._retrieve_kb_seed_block(self.context, self.stream),
            )
        seed_transient = self.context.extension("kb_lookup").pop("transient_model_messages", None)
        if isinstance(seed_transient, list) and seed_transient:
            extend_transient_model_messages(
                self._transient_model_messages,
                [msg for msg in seed_transient if isinstance(msg, dict) and msg.get("content")],
            )
        async with self.stream.stage(self.stage, source=self.source):
            capability_seed = self.pipeline._capability_pre_loop_seed(self.context)
            seed_block = "\n\n".join(
                block
                for block in (
                    seed_block.strip(),
                    capability_seed.strip(),
                    capability_briefing.strip(),
                )
                if block
            )
            messages = self.pipeline._build_loop_messages(
                context=self.context,
                enabled_tools=self.enabled_tools,
                kb_seed=seed_block,
                include_tool_manifest=bool(self.tool_schemas),
            )
            # Stage-2 arbitration inside `_build_loop_messages` (post `pre_loop()`)
            # may set `skip_answer_review = True` (e.g. `brief_page_answer`).
            self._review_mode = resolve_answer_review_mode(self.context)
            self._answer_review = self._review_mode == "tier2_strict_blocking"
            self.context.extension("turn_latency")["review_tier"] = self._review_mode
            try:
                outcome = await self._run_loop(
                    messages=messages,
                    state=state,
                    checkpoint_boundary=len(messages),
                )
                if outcome.final_text and (
                    messages[-1].get("role") != "assistant" or not messages[-1].get("content")
                ):
                    # Terminator tools and capability overrides can produce the
                    # visible answer without a final model message.
                    messages.append({"role": "assistant", "content": outcome.final_text})
            finally:
                # Failed/cancelled checks must not leave withheld truncated
                # drafts in model history for a later retry or follow-up.
                withheld = {id(message) for message in self._withheld_answer_messages}
                messages[:] = [message for message in messages if id(message) not in withheld]
                self._withheld_answer_messages.clear()
                # Keep tool-call/result linkage, but never retain unchecked
                # tool-round prose as an accepted conversational answer.
                for message in self._withheld_tool_messages:
                    message["content"] = ""
                self._withheld_tool_messages.clear()
                from deeptutor.services.session.model_history import (
                    complete_tool_results,
                    normalize_model_turn,
                )

                # Keep the prepared input (including attachments and briefings)
                # and every model/tool message, independently of display repair.
                self.context.runtime.model_turn = normalize_model_turn(
                    {
                        "version": 1,
                        "messages": complete_tool_results(
                            [
                                m
                                for m in messages[self.pipeline._model_turn_start :]
                                if not m.get("_ephemeral_turn")
                            ]
                        ),
                        "system": messages[0]["content"],
                        "tools": self._request_tools,
                        "route": {"provider": self.pipeline.binding, "model": self.pipeline.model},
                        "request_fingerprint": self._request_fingerprint,
                    }
                )
        if outcome.provider_response_state is not None:
            self.context.runtime.provider_response_state = outcome.provider_response_state

        if state.sources:
            render_modes = self.context.extension("reading").get("material_render_modes")
            await self.stream.sources(
                _normalize_emitted_sources(
                    state.sources,
                    render_modes=render_modes if isinstance(render_modes, dict) else None,
                ),
                source=self.source,
                stage=self.stage,
                metadata={"trace_kind": "sources"},
            )
        lat = self.context.extension("turn_latency")
        lat.setdefault("schema", "lucern.turn_latency.v1")
        lat["total_ms"] = round((monotonic() - self._turn_t0) * 1000.0, 2)
        payload: dict[str, Any] = {
            "response": outcome.final_text,
            "completed": outcome.completed,
            "engine": "agent_loop",
            "scheduler": "python",
            "rounds": state.rounds,
            "settlement_rounds": state.settlement_rounds,
            "tool_steps": state.tool_steps,
        }
        metadata_out: dict[str, Any] = {"turn_latency": dict(lat)}
        if "grounding_audit" in self.context.runtime.loop_extensions:
            metadata_out["grounding_audit"] = dict(self.context.extension("grounding_audit"))
        if self._last_request is not None:
            budget = self.pipeline.measure_context_budget(self._last_request)
            if budget is not None:
                metadata_out["context_budget"] = budget
        payload["metadata"] = metadata_out
        if self.pipeline.emit_result:
            await emit_capability_result(
                self.stream,
                payload,
                source=self.source,
                usage=self.pipeline.usage,
            )
        return payload

    def _clean(self, text: str) -> str:
        return clean_thinking_tags(text, self.pipeline.binding, self.pipeline.model).strip()

    # ---- agent loop --------------------------------------------------------

    async def _run_loop(
        self,
        *,
        messages: list[dict[str, Any]],
        state: AgentLoopState,
        checkpoint_boundary: int,
    ) -> LoopOutcome:
        from deeptutor.agents.loop.loop_host import run_loop_with_host

        self._active_messages = messages
        self._active_state = state
        return await run_loop_with_host(
            self,
            messages=messages,
            state=state,
            checkpoint_boundary=checkpoint_boundary,
            config={
                "explorationBudget": max(1, self.pipeline.effective_max_rounds(self.context)),
                "settlementBudget": MAX_SETTLEMENT_ROUNDS,
                "emptyRecoveryBudget": MAX_REASONING_ONLY_RECOVERIES,
            },
        )

    async def _begin_settlement(self, messages: list[dict[str, Any]]) -> None:
        """Enter the bounded post-budget phase without dropping tool state."""
        await self.stream.progress(
            self.pipeline._t(
                "notices.loop_settlement",
                default=(
                    "Exploration budget reached; completing required follow-up "
                    "before the final answer."
                ),
            ),
            source=self.source,
            stage=self.stage,
            metadata={"trace_kind": "warning"},
        )
        self._append_loop_instruction(
            messages,
            self.pipeline._settle_exhausted_instruction(),
        )

    @staticmethod
    def _append_loop_instruction(messages: list[dict[str, Any]], instruction: str) -> None:
        """Append a loop directive without creating consecutive user roles."""
        if messages and messages[-1].get("role") == "user":
            content = messages[-1].get("content")
            if isinstance(content, list):
                messages[-1]["content"] = _append_directive_to_parts(content, instruction)
                return
            prior = str(content or "").rstrip()
            messages[-1]["content"] = f"{prior}\n\n{instruction}" if prior else instruction
            return
        messages.append({"role": "user", "content": instruction})

    def _fold_context_checkpoint(
        self,
        *,
        messages: list[dict[str, Any]],
        dispatch: DispatchOutcome,
        checkpoint_boundary: int,
    ) -> int:
        summary, state = _last_context_checkpoint(dispatch)
        if not summary:
            return checkpoint_boundary
        prefix = messages[:checkpoint_boundary]
        prefix.append(
            {
                "role": "system",
                "content": f"[Context checkpoint]\n{summary}",
            }
        )
        boundary = len(prefix)
        if state:
            # State sits past the boundary, so the next fold replaces it rather
            # than leaving a stale copy beside every summary.
            prefix.append({"role": "system", "content": state})
        messages[:] = prefix
        return boundary

    async def _reject_capability_finish(self) -> LoopOutcome:
        """Fail a turn whose required interaction could not be completed."""
        await self.stream.progress(
            self.pipeline._t(
                "notices.capability_finish_rejected",
                default=(
                    "The model did not complete the required interactive step. "
                    "Please retry the turn."
                ),
            ),
            source=self.source,
            stage=self.stage,
            metadata={"trace_kind": "warning"},
        )
        return LoopOutcome(final_text="", completed=False)

    async def _forced_finish(
        self,
        messages: list[dict[str, Any]],
        state: AgentLoopState,
        *,
        reason: str = "budget",
        error: str = "",
        continued_answer_parts: list[str] | None = None,
        max_tokens: int | None = None,
    ) -> LoopOutcome:
        output_budget = max_tokens or self.pipeline.loop_max_tokens
        # A tool-free salvage reply cannot satisfy an outstanding interaction.
        # Empty text asks capabilities about state, without inventing prose to
        # validate or giving the model another chance to claim completion.
        if self.pipeline._capability_finish_instruction(self.context, ""):
            outcome = await self._reject_capability_finish()
            outcome.final_text = _join_answer_parts(continued_answer_parts or [], "")
            return outcome
        if reason == "error":
            # Never interpolate a provider's diagnostic body in public progress.
            zh = self.pipeline.language.startswith("zh")
            notice = self.pipeline._t(
                "notices.loop_error_finish",
                error="模型请求未完成" if zh else "model request incomplete",
                default="某步执行失败，将根据已有材料作答。" if zh
                else "A step failed. Answering with the material gathered so far.",
            )
        else:
            notice = self.pipeline._t(
                "notices.loop_budget_exhausted",
                default="Exploration budget reached; answering with what has been gathered.",
            )
        await self.stream.progress(
            notice,
            source=self.source,
            stage=self.stage,
            metadata={"trace_kind": "warning"},
        )
        self._append_loop_instruction(messages, self.pipeline._finish_exhausted_instruction())
        try:
            result = await self._call_llm(
                messages=messages,
                label=self.pipeline._t("labels.final_response", default="Final response"),
                call_kind="llm_final_response",
                trace_role="response",
                max_tokens=output_budget,
                tool_schemas=None,  # tools disabled so the model must finish
                defer_visible_output=self._answer_review,
            )
        except (LLMProviderTransportError, ProviderContextWindowError):
            # Preserve the structured retryable error. Treating an unavailable
            # provider as a successful empty answer hides the real failure and
            # prevents callers from offering an accurate retry action.
            raise
        except Exception as exc:
            from deeptutor.core.capability_protocol import CapabilityPrerequisiteError

            if (
                isinstance(exc, CapabilityPrerequisiteError)
                or getattr(exc, "error_code", None) == "provider_cooldown"
                or getattr(exc, "status_code", None)
                or getattr(exc, "partial_response", False)
                or getattr(exc, "stream_opened", False)
            ):
                raise
            if self._answer_review:
                # Never turn withheld partial drafts into a successful answer
                # when the bounded finishing call itself failed.
                raise
            # The salvage call itself failed (e.g. the provider is still
            # returning unusable data). Don't bubble up and lose the turn —
            # emit the graceful fallback answer instead.
            logger.warning("forced-finish LLM call failed: %s", type(exc).__name__)
            return await self._finalize_finish(
                "",
                completed=False,
                continued_answer_parts=continued_answer_parts,
            )
        state.rounds += 1
        # Two readings of one scene, at different precisions. The budget
        # check fires only when this round demonstrably hit its cap — that is
        # a configuration the user can act on (lower the effort, split the
        # task), so it is worth failing the turn with the counters that prove
        # it. Everything else that reasoned without answering is a softer
        # miss: the turn still ends, but it says which kind of empty it was
        # rather than reporting an opaque model failure.
        output_budget = getattr(result, "requested_max_tokens", None) or output_budget
        if _reasoning_budget_exhausted(result, output_budget):
            message = self.pipeline._t(
                "notices.reasoning_budget_exhausted",
                default=(
                    "The model exhausted its output budget on internal reasoning "
                    "without producing an answer or tool action. Please retry, "
                    "lower reasoning effort, or split the task into smaller steps."
                ),
            )
            raise LLMReasoningBudgetExhausted(
                message,
                diagnostics={
                    "rounds": state.rounds,
                    "reasoning_chars": result.reasoning_chars,
                    "completion_tokens": result.usage.get("completion_tokens"),
                    "reasoning_tokens": result.usage.get("reasoning_tokens"),
                    "requested_max_tokens": output_budget,
                },
            )
        reasoning_without_answer = bool(result.reasoning_content) or bool(
            result.text.strip() and not self._clean(result.text)
        )
        if self._answer_review:
            if _answer_complete(result, self._clean(result.text)):
                result = await self._review_answer(messages, result, continued_answer_parts or [])
            else:
                await self._discard_deferred_output(result)
                raise LLMProviderTransportError(self.pipeline._t(
                    "grounded_answer_review.failed",
                    default="The textbook answer check did not complete. Please retry.",
                ))
            continued_answer_parts = []
        await self._release_deferred_output(result)
        messages.append(_assistant_round_message(result))
        completed = _answer_complete(result, self._clean(result.text))
        if not self._answer_review and completed:
            await self._run_post_answer_audit(
                answer_text=_join_answer_parts(
                    continued_answer_parts or [], self._clean(result.text)
                )
            )
        return await self._finalize_finish(
            result.text,
            completed=completed,
            visible_text=result.visible_text,
            continued_answer_parts=continued_answer_parts,
            empty_response_kind=("reasoning_only" if reasoning_without_answer else None),
            provider_response_state=_provider_response_state(
                result.response_output_items,
                result.reasoning_content,
                result.thinking_blocks,
            ),
        )

    async def _run_post_answer_audit(self, *, answer_text: str) -> None:
        text = str(answer_text or "").strip()
        if not text:
            return
        review_t0 = monotonic()
        lat = self.context.extension("turn_latency")
        lat.setdefault("schema", "lucern.turn_latency.v1")
        ledger = get_evidence_ledger(self.context)
        active_state = getattr(self, "_active_state", None)
        sync_turn_evidence_ledger(
            self.context,
            messages=getattr(self, "_active_messages", ()),
            sources=active_state.sources if active_state is not None else (),
        )
        has_grounding = bool(
            getattr(self.context, "knowledge_bases", None)
            or has_reading_material(self.context)
            or (self.context.metadata or {}).get("reading_materials")
            or (self.context.metadata or {}).get("knowledge_bases")
            or ledger.has_evidence()
        )
        has_user_snip_image = bool(ledger.has_snip_image) or any(
            getattr(att, "type", "") == "image"
            and not str(getattr(att, "id", "") or "").startswith("rv-")
            for att in (getattr(self.context, "attachments", None) or ())
        )
        tier0 = run_tier0_audit(
            text,
            ledger,
            has_grounding=has_grounding,
            has_user_snip_image=has_user_snip_image,
        )
        audit_ext = self.context.extension("grounding_audit")
        audit_ext["schema"] = "lucern.grounding_audit.v1"
        audit_ext["tier0_passed"] = tier0.passed
        audit_ext["has_hard_violation"] = tier0.has_hard_violation
        audit_ext["violations"] = [
            {"code": v.code, "severity": v.severity, "message": v.message}
            for v in tier0.violations
        ]
        audit_ext["invalid_pages"] = list(tier0.invalid_pages)
        audit_ext["review_mode"] = self._review_mode
        allow_strict_retry = self._review_mode != "tier2_strict_blocking"
        if not tier0.passed:
            if self._review_mode == "tier1_async_patch":
                sanitizing_stream = _SanitizingGroundingStream(
                    self.stream, language=self.pipeline.language
                )
                obs = await run_tier1_fast_check(
                    text,
                    ledger,
                    tier0,
                    context=self.context,
                    stream=sanitizing_stream,
                    source=self.source,
                    stage=self.stage,
                    language=self.pipeline.language,
                    can_strict_retry=allow_strict_retry,
                )
                audit_ext["observation_emitted"] = obs is not None
            elif tier0.has_hard_violation:
                friendly_summary = format_grounding_review_summary(
                    _deterministic_summary(tier0, language=self.pipeline.language),
                    invalid_pages=tier0.invalid_pages,
                    allowed_pages=tier0.allowed_pages,
                    violation_codes=[v.code for v in tier0.violations],
                    language=self.pipeline.language,
                )
                obs = await emit_grounding_correction_observation(
                    self.stream,
                    tier0=tier0,
                    summary=friendly_summary,
                    source=self.source,
                    stage=self.stage,
                    can_strict_retry=allow_strict_retry,
                )
                audit_ext["observation_emitted"] = obs is not None
        lat["review_ms"] = round(
            float(lat.get("review_ms") or 0.0) + (monotonic() - review_t0) * 1000.0,
            2,
        )

    async def _review_answer(
        self, messages: list[dict[str, Any]], draft: LLMCallResult, parts: list[str]
    ) -> LLMCallResult:
        """Revise once, without tools or recursive retries of rejected prose.

        _call_llm retains normal provider recovery and usage attribution. Only
        the accepted revision reaches CONTENT/RESULT/history. A failed, empty,
        tool-calling or truncated review cannot silently publish the draft.
        """
        review_t0 = monotonic()
        instruction = self.pipeline._t("grounded_answer_review.instruction")
        failure = self.pipeline._t(
            "grounded_answer_review.failed",
            default="The textbook answer check did not complete. Please retry.",
        )
        await self._discard_deferred_output(draft)
        if not instruction:
            raise LLMProviderTransportError(failure)
        reading = has_reading_material(self.context)
        if reading:
            # Reader-specific evidence/citation rules must not silently replace
            # the established KB-chat prompt. An absent override keeps custom
            # prompt bundles compatible; an explicitly empty override fails.
            instruction = self.pipeline._t(
                "grounded_answer_review.reading_instruction", default=instruction,
            )
            reading_citations = self.pipeline._t("grounded_answer_review.reading_citations")
            if not instruction or not reading_citations:
                raise LLMProviderTransportError(failure)
            instruction += "\n\n" + reading_citations
        lookup = self.context.extension("kb_lookup")
        if lookup.get("brief_lookup"):
            instruction += "\n\n" + lookup["brief_lookup"]
        elif not reading and lookup.get("term"):
            instruction += "\n\n" + self.pipeline._t(
                "grounded_answer_review.lookup_instruction",
                default="For an unsuccessful topic lookup, give just the scoped search result, without unrelated citations.",
            )
        meta = self.context.metadata or {}
        _lookup_active = bool(
            lookup.get("brief_lookup")
            or (not reading and lookup.get("term"))
            or self.context.extension("reading").get("brief_page_answer")
            or meta.get("explanation_move") == "lookup"
            or meta.get("pedagogy_stage") == "lookup"
        )
        _strict_textbook = bool(
            meta.get("explanation_move") == "strict_textbook"
            or meta.get("material_kind") == "paper"
            or meta.get("video_study_task")
        )
        if "preserve_scaffolds_in_grounded_review" in meta:
            _preserve_scaffolds = (
                bool(meta.get("preserve_scaffolds_in_grounded_review"))
                and not _lookup_active
                and not _strict_textbook
            )
        else:
            # Bare synthetic strict_answer_review=True contexts without pedagogy metadata
            # preserve exact review instruction equality for legacy contract tests.
            _has_pedagogy_ctx = bool(
                meta.get("turn_pedagogy_snapshot")
                or meta.get("explanation_move")
                or meta.get("pedagogy_stage")
                or meta.get("effective_pedagogy")
                or not meta.get("strict_answer_review")
            )
            _preserve_scaffolds = bool(
                _has_pedagogy_ctx and not _lookup_active and not _strict_textbook
            )
        if _preserve_scaffolds:
            preserve_directive = (
                "保持草稿自然口语的老师声线与短段节奏，不要把通顺讲解洗成公文清单；保留教学所需的 1 个类比（含边界）或 3 行同类短例题（同时保留清晰标注的大白话直觉 <=50 字、1 个小数字或生活类比及类比失效边界、1 组最小差异正反例与 1 段概念动机桥），仅删减编造页码、将类比冒充教材原结论或错误推导。"
                if self.pipeline.language.startswith("zh")
                else "Keep the draft's natural conversational tutor voice and short-paragraph flow—never rewrite prose into bureaucratic checklists. Preserve pedagogical scaffolds needed for teaching: plain-language intuition (<=50 chars), 1 small-number/real-life analogy (with its explicit analogy failure boundary note), 1 minimal-difference positive/counterexample pair, 1 conceptual motivation bridge, or a 3-line analogous worked example (clearly separated from verbatim textbook claims); remove only fabricated page numbers, analogies masquerading as textbook theorems, or flawed derivations."
            )
            instruction += "\n\n" + preserve_directive
        await self.stream.progress(
            self.pipeline._t("grounded_answer_review.progress", default="Checking explanation and citations"),
            source=self.source, stage=self.stage, metadata={"trace_kind": "notice"},
        )
        review_tools = list(self._request_tools) if self._request_tools else None
        try:
            reviewed = await self._call_llm(
                messages=cache_preserving_review_messages(
                    messages,
                    _join_answer_parts(parts, self._clean(draft.text)),
                    instruction,
                ),
                label=self.pipeline._t("grounded_answer_review.label", default="Check explanation and citations"),
                # Keep the existing answer-bearing event kind understood by the
                # installed Glacier frontend and durable session reducer.
                call_kind="llm_final_response", trace_role="response",
                max_tokens=self.pipeline.loop_max_tokens,
                tool_schemas=review_tools,
                defer_visible_output=True,
                tool_choice="none" if review_tools else None,
            )
        finally:
            lat = self.context.extension("turn_latency")
            lat.setdefault("schema", "lucern.turn_latency.v1")
            lat["review_ms"] = round(
                float(lat.get("review_ms") or 0.0) + (monotonic() - review_t0) * 1000.0,
                2,
            )
        if (not _answer_complete(reviewed, self._clean(reviewed.text))
                or formula_absence_conflicts(self._clean(reviewed.text))):
            await self._discard_deferred_output(reviewed)
            raise LLMProviderTransportError(failure)
        # The review used a private draft/directive conversation, which is not
        # durable answer history. Do not attach its provider continuation state
        # to a different public conversation on the next user turn.
        reviewed.response_output_items = []
        reviewed.reasoning_content = ""
        reviewed.thinking_blocks = []
        for metadata in (reviewed.completion_metadata, reviewed.deferred_completion_metadata,
                         reviewed.deferred_chunk_metadata):
            if metadata is not None:
                metadata["grounded_answer_review"] = True
        withheld = {id(message) for message in self._withheld_answer_messages}
        messages[:] = [message for message in messages if id(message) not in withheld]
        self._withheld_answer_messages.clear()
        return reviewed

    async def _finalize_finish(
        self,
        raw_text: str,
        *,
        visible_text: str | None = None,
        continued_answer_parts: list[str] | None = None,
        allow_empty: bool = False,
        completed: bool = True,
        empty_response_kind: str | None = None,
        provider_response_state: dict[str, Any] | None = None,
    ) -> LoopOutcome:
        cleaned_text = self._clean(raw_text)
        if continued_answer_parts:
            final_text = _join_answer_parts(
                continued_answer_parts,
                visible_text if visible_text is not None else cleaned_text,
            )
        else:
            final_text = cleaned_text
        if not final_text and not allow_empty:
            completed = False
            # The finish round produced no usable text; nothing streamed to
            # the user, so emit a fallback answer here.
            if empty_response_kind == "reasoning_only":
                final_text = self.pipeline._t(
                    "notices.reasoning_only_final_response",
                    default=(
                        "The model produced internal reasoning but no usable "
                        "answer. Please try again or narrow the request."
                    ),
                )
            else:
                final_text = self.pipeline._t(
                    "notices.empty_final_response",
                    default=(
                        "I could not produce a useful response from the model "
                        "output. Please try again or narrow the request."
                    ),
                )
            await self.pipeline._emit_protocol_fallback_final_response(self.stream, final_text)
        return LoopOutcome(
            final_text=final_text,
            completed=completed,
            provider_response_state=provider_response_state if completed else None,
        )

    async def _release_deferred_output(self, result: LLMCallResult) -> None:
        """Publish a buffered capability round only after its protocol accepts it."""
        if result.deferred_chunk_metadata is not None and result.visible_text:
            await self.stream.content(
                result.visible_text,
                source=self.source,
                stage=self.stage,
                metadata=result.deferred_chunk_metadata,
            )
        if result.deferred_completion_metadata is not None:
            await self.stream.progress(
                "",
                source=self.source,
                stage=self.stage,
                metadata=result.deferred_completion_metadata,
            )
        result.deferred_chunk_metadata = None
        result.deferred_completion_metadata = None

    async def _discard_deferred_output(self, result: LLMCallResult) -> None:
        """Discard only unpublished protocol payloads, never public answer text."""
        if result.deferred_completion_metadata is not None:
            metadata = dict(result.deferred_completion_metadata)
            metadata["call_role"] = "narration"
            await self.stream.progress("", source=self.source, stage=self.stage, metadata=metadata)
        result.deferred_chunk_metadata = None
        result.deferred_completion_metadata = None

    # ---- LLM call ----------------------------------------------------------

    def _apply_prompt_caching(self, kwargs: dict[str, Any]) -> None:
        from deeptutor.services.llm.prompt_cache import apply_prompt_cache_policy

        apply_prompt_cache_policy(kwargs, self.pipeline.binding, session_id=self.context.session_id)

    async def _call_llm(
        self,
        *,
        messages: list[dict[str, Any]],
        label: str,
        call_kind: str,
        trace_role: str,
        max_tokens: int,
        tool_schemas: list[dict[str, Any]] | None = None,
        defer_visible_output: bool = False,
        tool_choice: str | None = None,
        reasoning_effort_override: str | None = None,
    ) -> LLMCallResult:
        prepare = getattr(self.pipeline, "prepare_model_request", None)
        lesson_messages = await prepare(self.context, self.stream, messages) if prepare else []
        request_messages = with_transient_model_messages(messages, self._transient_model_messages)
        # Keep lesson pages even when a tool returns images: Mastery anchors
        # them right after the lesson packet so prompt-cache prefixes stay
        # intact, lesson and tool images carry separate budgets, and
        # deduplicate_user_images folds any overlap. Neither belongs in the
        # durable dialogue; the hook runs again on forced finish.
        if lesson_messages:
            request_messages = [*request_messages, *lesson_messages]
        project = getattr(self.pipeline, "project_model_request", None)
        if project is not None:
            request_messages = project(request_messages)
        from deeptutor.services.session.model_history import close_pending_tool_groups

        projected_messages = close_pending_tool_groups(request_messages)
        page_references = self.context.extension("kb_lookup").get("page_references")

        def project_request(retained: list[dict[str, Any]]) -> list[dict[str, Any]]:
            projected = deduplicate_user_images([
                {
                    key: value
                    for key, value in message.items()
                    if key not in {"_context_snapshot", "_lesson_packet", "_ephemeral_turn"}
                }
                for message in retained
            ])
            if page_references or self._rag_tool_references:
                from deeptutor.services.rag.pipelines.native.source_context import (
                    compact_repeated_page_text,
                )

                compact_repeated_page_text(projected, page_references or {}, self._rag_tool_references)
            return projected

        cap = await self.pipeline._guard_context_window(
            projected_messages, self.stream, tool_schemas=tool_schemas,
            max_tokens=max_tokens, project=project_request,
        )
        if cap is not None:
            max_tokens = cap
        stage = self.stage
        call_id = new_call_id(f"{self.source}-{stage}")
        # Runtime-only invocation identity: reviewed mutations can require a
        # subsequent model call, rather than trust an LLM-supplied argument.
        self.context.extension("agent_loop")["model_call_id"] = call_id
        trace_meta = build_trace_metadata(
            call_id=call_id,
            phase=stage,
            label=label,
            call_kind=call_kind,
            trace_id=call_id,
            trace_role=trace_role,
            trace_group="stage",
        )
        await self.stream.progress(
            label,
            source=self.source,
            stage=stage,
            metadata=merge_trace_metadata(
                trace_meta,
                {"trace_kind": "call_status", "call_state": "running"},
            ),
        )

        from deeptutor.services.llm.model_tier import ThinkBudgetPolicy, resolve_model_tier

        llm_cfg = getattr(self.pipeline, "llm_config", None)
        model_meta = getattr(llm_cfg, "metadata", None)
        tier_profile = resolve_model_tier(
            self.pipeline.binding,
            self.pipeline.model,
            base_url=getattr(self.pipeline, "base_url", None),
            metadata=model_meta if isinstance(model_meta, dict) else None,
        )
        ctx_meta = self.context.metadata if isinstance(self.context.metadata, dict) else None
        has_sources = bool(
            getattr(self.context, "knowledge_bases", None)
            or getattr(self.context, "attachments", None)
            or (ctx_meta or {}).get("knowledge_bases")
            or (ctx_meta or {}).get("reading_materials")
            or (ctx_meta or {}).get("uploaded_files")
        )
        task_mode = (
            "heavy_tool"
            if (call_kind == "agent_loop_round" and (bool(tool_schemas) or defer_visible_output))
            else "chat"
        )
        budget_decision = ThinkBudgetPolicy.resolve_turn_budget(
            self.context.user_message or "",
            self.pipeline.binding,
            self.pipeline.model,
            task_mode=task_mode,
            requested_max_tokens=max_tokens,
            explicit_effort=reasoning_effort_override or getattr(self.pipeline, "reasoning_effort", None),
            base_url=getattr(self.pipeline, "base_url", None),
            metadata=ctx_meta,
            model_metadata=model_meta if isinstance(model_meta, dict) else None,
            has_sources=has_sources,
            is_r1_retry=bool(reasoning_effort_override is not None),
            visualizer_mode=(
                self.source == "visualize"
                or bool((ctx_meta or {}).get("_inline_visual_round_active"))
            ),
            language=str(getattr(self.context, "language", "en") or "en"),
        )

        completion_fn = self.pipeline._completion_kwargs
        completion_kwargs = (
            completion_fn(max_tokens=max_tokens, context=self.context)
            if "context" in inspect.signature(completion_fn).parameters
            else completion_fn(max_tokens=max_tokens)
        )
        if reasoning_effort_override is not None:
            from deeptutor.runtime.agentic.client import build_provider_extra_kwargs

            override_extra = build_provider_extra_kwargs(
                binding=self.pipeline.binding,
                model=self.pipeline.model,
                reasoning_effort=reasoning_effort_override,
                base_url=getattr(self.pipeline, "base_url", None),
            )
            completion_kwargs = dict(completion_kwargs)
            completion_kwargs.pop("reasoning_effort", None)
            if "extra_body" in completion_kwargs and isinstance(completion_kwargs["extra_body"], dict):
                eb = dict(completion_kwargs["extra_body"])
                for k in ("enable_thinking", "thinking", "reasoning_split", "reasoning"):
                    eb.pop(k, None)
                if eb:
                    completion_kwargs["extra_body"] = eb
                else:
                    completion_kwargs.pop("extra_body", None)
            if "reasoning_effort" in override_extra:
                completion_kwargs["reasoning_effort"] = override_extra["reasoning_effort"]
            if "extra_body" in override_extra:
                merged_eb = dict(completion_kwargs.get("extra_body") or {})
                merged_eb.update(override_extra["extra_body"])
                completion_kwargs["extra_body"] = merged_eb

        kwargs: dict[str, Any] = {
            "model": self.pipeline.model,
            "messages": projected_messages,
            "stream": True,
            **completion_kwargs,
        }
        if self.pipeline.usage is not None:
            kwargs["stream_options"] = {"include_usage": True}
        if tool_schemas:
            kwargs["tools"] = tool_schemas
            available_tools = {
                str((schema.get("function") or {}).get("name") or "")
                for schema in tool_schemas
                if isinstance(schema, dict)
            }
            if tool_choice == "none":
                kwargs["tool_choice"] = "none"
            elif tool_choice and tool_choice in available_tools:
                kwargs["tool_choice"] = {
                    "type": "function",
                    "function": {"name": tool_choice},
                }
            else:
                kwargs["tool_choice"] = "auto"
        forced_tool_choice = isinstance(kwargs.get("tool_choice"), dict)
        self._request_tools = tool_schemas
        from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request

        fingerprint = fingerprint_request(
            kwargs["messages"],
            kwargs.get("tools"),
            {
                "provider": self.pipeline.binding,
                "model": self.pipeline.model,
                "base_url": getattr(self.pipeline.llm_config, "base_url", None),
                "wire_api": getattr(self.pipeline.llm_config, "wire_api", None),
            },
        )
        request_cache = compare_requests(self._request_fingerprint, fingerprint)
        self._request_fingerprint = fingerprint
        trace_meta = merge_trace_metadata(trace_meta, {"request_cache": request_cache})
        lat = self.context.extension("turn_latency")
        lat.setdefault("schema", "lucern.turn_latency.v1")
        lat["llm_calls_count"] = int(lat.get("llm_calls_count") or 0) + 1
        lat["request_cache_first_change"] = request_cache.get("first_change")
        # What this request actually carried, pinned now: the loop keeps
        # appending to ``messages`` and the deferred loader keeps appending to
        # ``tool_schemas``, so the turn's context budget is read off the last
        # snapshot rather than off the lists' end state.
        #
        # The forced-finish round deliberately ships no ``tools`` so the model
        # must answer. That absence is a loop mechanic, not a turn that ran
        # without tools, so the last non-empty schema list stands — otherwise a
        # turn that spent eight rounds calling tools would report zero tokens
        # for the schemas that sat in its window the whole time.
        carried = list(tool_schemas or [])
        if not carried and self._last_request is not None:
            carried = self._last_request.tool_schemas
        self._last_request = LLMRequestSnapshot(
            messages=list(kwargs["messages"]), tool_schemas=carried
        )

        self._apply_prompt_caching(kwargs)

        chunk_meta = merge_trace_metadata(trace_meta, {"trace_kind": "llm_chunk"})

        for attempt in range(len(_PROVIDER_RETRY_DELAYS) + 1):
            # Providers (esp. Gemini OpenAI-compat) may attach ``usage`` to
            # more than one stream chunk. Keep the latest frame and record it
            # once, only after a successful attempt.
            usage_seen: Any = None
            text_parts: list[str] = []
            reasoning_parts: list[str] = []
            response_output_items: list[dict[str, Any]] = []
            thinking_blocks: list[dict[str, Any]] = []
            tool_acc = ToolCallAccumulator()
            native_seen = False
            arguments_complete = True
            raw_finish_reason = None
            # ``ask_user``'s arguments are the card the reader is waiting on,
            # so they are previewed as they stream. Deferred rounds are the
            # one exception: their whole output is withheld until the
            # capability has ruled on it, and a card is output.
            ask_user_drafts = (
                None
                if defer_visible_output
                else AskUserDraftEmitter(
                    stream=self.stream,
                    source=self.source,
                    stage=stage,
                    metadata=trace_meta,
                )
            )
            # Unlike deferred prose drafts, ``show_inline_visual`` executes live
            # even when grounded answer review defers text output (e.g. Reading /
            # KB-grounded turns), so keep its loading skeleton active unless the
            # capability itself buffers visible output (standalone visualize mode).
            inline_visual_drafts = (
                None
                if (
                    not tool_schemas
                    or tool_choice == "none"
                    or self.pipeline._capability_buffers_visible_output(self.context)
                )
                else InlineVisualDraftEmitter(
                    stream=self.stream,
                    source=self.source,
                    stage=stage,
                    metadata=trace_meta,
                )
            )
            output_chars = 0
            reasoning_chars = 0
            content_chars = 0
            tool_call_chars = 0
            cjk_chars = 0
            non_cjk_chars = 0
            call_started_at = monotonic()
            last_reasoning_progress_at = call_started_at
            action_started = False
            finish_reason = ""
            watchdog_warned = False
            aborted_for_budget = False
            reasoning_progress_task: asyncio.Task[None] | None = None
            req_max = max(1, int(max_tokens))
            if tier_profile.orphan_close_think_guard and (
                defer_visible_output or bool(tool_schemas)
            ):
                if budget_decision.strict_payload_reserve:
                    ratio_cap = max(1, int(req_max * budget_decision.hard_ratio))
                    hard_tokens = (
                        min(ratio_cap, req_max - budget_decision.payload_reserve)
                        if req_max > budget_decision.payload_reserve
                        else ratio_cap
                    )
                    orphan_holdback = max(
                        min(req_max * 3, 24000),
                        min(int(hard_tokens * 3.6) + 64, 131072),
                    )
                else:
                    orphan_holdback = min(req_max * 3, 24000)
            else:
                orphan_holdback = 0
            think_filter = InlineThinkFilter(orphan_close_holdback=orphan_holdback)
            # DeepSeek's Anthropic-compatible endpoint can interleave
            # user-facing prose and DSML calls in one content stream.
            text_schemas = tool_schemas
            if tool_schemas is None and self.tool_schemas is None:
                text_schemas = self._tool_schema_catalog  # Native schemas were rejected.
            dsml_filter = DSMLStreamFilter(
                text_schemas,
                enabled=bool(text_schemas)
                and call_kind == "agent_loop_round"
                and tool_choice != "none",
                suppress_invalid=True,
            )
            visible_text_parts: list[str] = []
            output_emitted = False
            hint_body = None
            if (self.context.metadata or {}).get("reply_scope") == "hint":
                from deeptutor.services.cognition.response_scope import HintBodyStream

                hint_body = HintBodyStream(
                    str(self.context.user_message or ""),
                    group_language=self.context.metadata.get("group_step_language", ""),
                )

            def _replay_text() -> str:
                if hint_body is not None and (hint_body.ended or hint_body.pending):
                    return "".join(visible_text_parts).rstrip()
                return "".join(text_parts)

            def _add_think_chars(text_piece: str) -> None:
                nonlocal cjk_chars, non_cjk_chars
                for ch in text_piece:
                    o = ord(ch)
                    if (
                        0x4E00 <= o <= 0x9FFF
                        or 0x3400 <= o <= 0x4DBF
                        or 0xF900 <= o <= 0xFAFF
                        or 0x3040 <= o <= 0x30FF
                        or 0xAC00 <= o <= 0xD7AF
                    ):
                        cjk_chars += 1
                    else:
                        non_cjk_chars += 1

            def _current_think_estimate() -> tuple[int, int]:
                held_back = (
                    think_filter._buffer
                    if (
                        not think_filter._in_think
                        and not think_filter._seen_any_tag
                        and think_filter._orphan_close_holdback > 0
                        and think_filter._emitted_content_chars == 0
                    )
                    else ""
                )
                hb_cjk = 0
                hb_non_cjk = 0
                for ch in held_back:
                    o = ord(ch)
                    if (
                        0x4E00 <= o <= 0x9FFF
                        or 0x3400 <= o <= 0x4DBF
                        or 0xF900 <= o <= 0xFAFF
                        or 0x3040 <= o <= 0x30FF
                        or 0xAC00 <= o <= 0xD7AF
                    ):
                        hb_cjk += 1
                    else:
                        hb_non_cjk += 1
                tot_cjk = cjk_chars + hb_cjk
                tot_non_cjk = non_cjk_chars + hb_non_cjk
                est = int(tot_cjk / 1.5 + tot_non_cjk / 3.5)
                return est, tot_cjk + tot_non_cjk

            async def _check_think_watchdog() -> bool:
                nonlocal watchdog_warned, aborted_for_budget, finish_reason
                if action_started:
                    return False
                est_tokens, raw_think_chars = _current_think_estimate()
                if raw_think_chars <= 0:
                    return False
                req_max = max(1, int(max_tokens))
                soft_threshold = max(1, int(req_max * budget_decision.soft_ratio))
                if not watchdog_warned and est_tokens >= soft_threshold:
                    watchdog_warned = True
                    await self.stream.progress(
                        self.pipeline._t(
                            "notices.reasoning_budget_warning",
                            default="Internal reasoning is approaching the token budget limit.",
                        ),
                        source=self.source,
                        stage=stage,
                        metadata=merge_trace_metadata(
                            trace_meta,
                            {
                                "trace_kind": "reasoning_budget_warning",
                                "est_think_tokens": est_tokens,
                                "soft_threshold": soft_threshold,
                            },
                        ),
                    )
                if budget_decision.strict_payload_reserve:
                    ratio_cap = max(1, int(req_max * budget_decision.hard_ratio))
                    hard_threshold = (
                        min(ratio_cap, req_max - budget_decision.payload_reserve)
                        if req_max > budget_decision.payload_reserve
                        else ratio_cap
                    )
                    if est_tokens >= max(1, hard_threshold):
                        aborted_for_budget = True
                        finish_reason = "length"
                        return True
                return False

            async def _emit_segments(
                segments: list[tuple[str, str]],
                *,
                final: bool = False,
            ) -> None:
                nonlocal action_started, content_chars, output_emitted
                nonlocal reasoning_chars
                for kind, segment in segments:
                    if kind == "thinking":
                        # Reasoning goes to the trace on every round shape.
                        # A forced tool round used to skip this whole function,
                        # which discarded the model's own inline ``<think>``
                        # block along with the prose it was written around.
                        reasoning_chars += len(segment)
                        _add_think_chars(segment)
                        output_emitted = True
                        await _ensure_reasoning_progress_task()
                        await self.stream.thinking(
                            segment, source=self.source, stage=stage, metadata=chunk_meta
                        )
                        await _maybe_emit_reasoning_progress()
                        continue
                    if hint_body is not None:
                        segment = hint_body.feed(segment, visible_text_parts, final=final)
                        if not segment:
                            continue
                    if segment.strip():
                        action_started = True
                        content_chars += len(segment)
                        lat_ttft = self.context.extension("turn_latency")
                        if "first_llm_ttft_ms" not in lat_ttft:
                            lat_ttft["first_llm_ttft_ms"] = round(
                                (monotonic() - self._turn_t0) * 1000.0, 2
                            )
                    output_emitted = True
                    visible_text_parts.append(segment)
                    if not defer_visible_output:
                        await self.stream.content(
                            segment, source=self.source, stage=stage, metadata=chunk_meta
                        )

            async def _disable_orphan_holdback_on_native_reasoning() -> None:
                if think_filter._orphan_close_holdback > 0:
                    released = think_filter.disable_orphan_holdback()
                    if released:
                        await _emit_segments(released)

            async def _consume_text(chunk: str, *, final: bool = False) -> None:
                for piece, literal_tag in dsml_filter.scan(chunk, final=final):
                    if not piece:
                        continue
                    text_parts.append(piece)
                    if literal_tag:
                        # A quoted "<think>" is part of the example itself.
                        await _emit_segments(think_filter.flush())
                        await _emit_segments([("content", piece)])
                    else:
                        await _emit_segments(think_filter.feed(piece))

            async def _maybe_emit_reasoning_progress() -> None:
                nonlocal last_reasoning_progress_at
                if action_started or reasoning_chars <= 0:
                    return
                now = monotonic()
                if now - last_reasoning_progress_at < 15.0:
                    return
                last_reasoning_progress_at = now
                await self.stream.progress(
                    self.pipeline._t(
                        "notices.reasoning_progress",
                        default=(
                            "The model is still reasoning; it has not produced an "
                            "answer or tool action yet."
                        ),
                    ),
                    source=self.source,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        trace_meta,
                        {
                            "trace_kind": "reasoning_progress",
                            "reasoning_chars": reasoning_chars,
                            "elapsed_s": round(now - call_started_at, 1),
                        },
                    ),
                )

            async def _reasoning_progress_loop() -> None:
                """Keep progress visible while a provider is between chunks."""
                while True:
                    await asyncio.sleep(15.0)
                    if action_started or reasoning_chars <= 0:
                        return
                    await _maybe_emit_reasoning_progress()

            async def _ensure_reasoning_progress_task() -> None:
                nonlocal reasoning_progress_task
                if reasoning_progress_task is None or reasoning_progress_task.done():
                    reasoning_progress_task = asyncio.create_task(_reasoning_progress_loop())

            async def _stop_reasoning_progress_task() -> None:
                nonlocal reasoning_progress_task
                task = reasoning_progress_task
                reasoning_progress_task = None
                if task is None or task.done():
                    return
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

            response_stream = None
            bounded_chunks = None
            effective_effort = extract_reasoning_effort(
                kwargs,
                fallback=(
                    reasoning_effort_override
                    or getattr(getattr(self.pipeline, "llm_config", None), "reasoning_effort", None)
                ),
            )
            base_open_s, base_idle_s = effective_stream_base_timeouts(
                _STREAM_OPEN_TIMEOUT_SECONDS,
                _STREAM_IDLE_TIMEOUT_SECONDS,
            )
            open_timeout_s, idle_timeout_s = resolve_stream_timeouts(
                base_open_s,
                base_idle_s,
                reasoning_effort=effective_effort,
            )
            progress = StreamProgressBudget(open_timeout_s, idle_timeout_s)
            try:
                sent_content = [message.get("content") for message in kwargs["messages"]]
                sent_had_images = has_image_parts(kwargs["messages"])
                # The loop owns retries. Bound both connection setup and idle
                # reads so cold-start failures cannot park a durable turn.
                response_stream = await asyncio.wait_for(
                    self._create_response_stream(kwargs, trace_meta, stage),
                    progress.remaining(),
                )
                # A declared vision capability is not evidence of delivered
                # pixels when the provider actually falls back to text.
                self.context.extension("source_visual_evidence")["image_hashes"] = (
                    image_content_hashes(kwargs["messages"])
                )
                # Retain an actual provider fallback for later rounds. The
                # request-only image deduplication must never overwrite history.
                if sent_had_images and not has_image_parts(kwargs["messages"]):
                    # Degrade all canonical copies too, including duplicates
                    # replaced only on the wire. Otherwise the next round would
                    # retry images the provider has already rejected.
                    strip_image_parts_inplace(messages)
                    strip_image_parts_inplace(self._transient_model_messages)
                else:
                    for original, accepted, sent in zip(
                        request_messages, kwargs["messages"], sent_content
                    ):
                        if "content" in accepted and accepted["content"] is not sent:
                            original["content"] = accepted["content"]
                bounded_chunks = _bounded_stream_chunks(response_stream, progress)
                async for chunk in bounded_chunks:
                    usage = getattr(chunk, "usage", None)
                    if usage is not None:
                        usage_seen = usage
                    if getattr(chunk, "error", None):
                        finish_reason = "error"
                        break
                    choices = getattr(chunk, "choices", None) or []
                    if not choices:
                        continue
                    choice = choices[0]
                    if getattr(choice, "finish_reason", None) and (
                        not finish_reason or finish_allows_tools(finish_reason)
                    ):
                        finish_reason = str(choice.finish_reason)
                        if finish_reason.strip().lower() in {"error", "failed"}:
                            break
                    provider_fields = getattr(choice, "provider_specific_fields", None)
                    if isinstance(provider_fields, dict):
                        if provider_fields.get("incomplete_tool_arguments"):
                            arguments_complete = False
                        if "raw_finish_reason" in provider_fields:
                            raw_finish_reason = provider_fields["raw_finish_reason"]
                        # A native-provider adapter reports in-flight tool
                        # arguments here; a plain OpenAI-compatible stream
                        # reports them as ``delta.tool_calls`` fragments,
                        # handled below. Both end at the same emitter.
                        preview = provider_fields.get("tool_args_preview")
                        if preview:
                            native_seen = True
                        if isinstance(preview, dict) and preview.get("arguments"):
                            output_emitted = True
                        if isinstance(preview, dict) and (
                            ask_user_drafts is not None or inline_visual_drafts is not None
                        ):
                            if str(preview.get("arguments") or ""):
                                action_started = True
                            preview_call_id = str(preview.get("id") or "")
                            preview_name = str(preview.get("name") or "")
                            preview_args = str(preview.get("arguments") or "")
                            if ask_user_drafts is not None:
                                await ask_user_drafts.observe(
                                    call_id=preview_call_id,
                                    tool_name=preview_name,
                                    arguments=preview_args,
                                )
                            if inline_visual_drafts is not None:
                                await inline_visual_drafts.observe(
                                    call_id=preview_call_id,
                                    tool_name=preview_name,
                                    arguments=preview_args,
                                )
                        signed_blocks = provider_fields.get("thinking_blocks")
                        if isinstance(signed_blocks, list) and signed_blocks:
                            thinking_blocks = [
                                dict(block) for block in signed_blocks if isinstance(block, dict)
                            ]
                            await _disable_orphan_holdback_on_native_reasoning()
                        native_items = provider_fields.get("native_output_items")
                        if isinstance(native_items, list) and any(
                            isinstance(item, dict) and item.get("type") == "reasoning"
                            for item in native_items
                        ):
                            response_output_items = [
                                dict(item) for item in native_items if isinstance(item, dict)
                            ]
                            await _disable_orphan_holdback_on_native_reasoning()
                        provider_reasoning = provider_fields.get("reasoning_content")
                        if (
                            not reasoning_parts
                            and isinstance(provider_reasoning, str)
                            and provider_reasoning
                        ):
                            await _disable_orphan_holdback_on_native_reasoning()
                            reasoning_parts.append(provider_reasoning)
                            reasoning_chars += len(provider_reasoning)
                            output_chars += len(provider_reasoning)
                            output_emitted = True
                            await _ensure_reasoning_progress_task()
                            await self.stream.thinking(
                                provider_reasoning,
                                source=self.source,
                                stage=stage,
                                metadata=chunk_meta,
                            )
                            await _maybe_emit_reasoning_progress()
                        if not reasoning_parts:
                            for item in native_items or []:
                                if not isinstance(item, dict) or item.get("type") != "reasoning":
                                    continue
                                item_reasoning = _reasoning_item_text(item)
                                if not item_reasoning:
                                    continue
                                reasoning_parts.append(item_reasoning)
                                reasoning_chars += len(item_reasoning)
                                output_chars += len(item_reasoning)
                                output_emitted = True
                                await _ensure_reasoning_progress_task()
                                await self.stream.thinking(
                                    item_reasoning,
                                    source=self.source,
                                    stage=stage,
                                    metadata=chunk_meta,
                                )
                                await _maybe_emit_reasoning_progress()
                    delta = getattr(choice, "delta", None)
                    if delta is None:
                        continue

                    reasoning_text = getattr(delta, "reasoning_content", None) or getattr(
                        delta,
                        "reasoning",
                        None,
                    )
                    if reasoning_text:
                        await _disable_orphan_holdback_on_native_reasoning()
                        reasoning_parts.append(reasoning_text)
                        reasoning_chars += len(reasoning_text)
                        _add_think_chars(reasoning_text)
                        output_chars += len(reasoning_text)
                        output_emitted = True
                        await _ensure_reasoning_progress_task()
                        await self.stream.thinking(
                            reasoning_text, source=self.source, stage=stage, metadata=chunk_meta
                        )
                        await _maybe_emit_reasoning_progress()

                    content = getattr(delta, "content", None)
                    if content:
                        output_chars += len(content)
                        # A buffered protocol fragment still counts as output
                        # for the no-replay rule, even before it becomes visible.
                        output_emitted = True
                        await _consume_text(content)

                    for tc_delta in getattr(delta, "tool_calls", None) or []:
                        native_seen = True
                        fed_chars = tool_acc.feed(tc_delta)
                        tool_call_chars += fed_chars
                        output_chars += fed_chars
                        if fed_chars:
                            action_started = True
                            output_emitted = True
                        if ask_user_drafts is not None or inline_visual_drafts is not None:
                            slot = tool_acc.last_slot
                            if slot is None:
                                slot = int(getattr(tc_delta, "index", 0) or 0)
                            part = tool_acc.part_at(slot)
                            if part is not None:
                                part_call_id = str(part.get("id") or f"call_{slot}")
                                part_name = str(part.get("name") or "")
                                part_args = str(part.get("arguments") or "")
                                if ask_user_drafts is not None:
                                    await ask_user_drafts.observe(
                                        call_id=part_call_id,
                                        tool_name=part_name,
                                        arguments=part_args,
                                    )
                                if inline_visual_drafts is not None:
                                    await inline_visual_drafts.observe(
                                        call_id=part_call_id,
                                        tool_name=part_name,
                                        arguments=part_args,
                                    )

                    if await _check_think_watchdog():
                        break
            except asyncio.CancelledError:
                if text_parts or reasoning_parts:
                    messages.append(
                        _assistant_round_message(
                            LLMCallResult(
                                text=_replay_text(),
                                reasoning_content="".join(reasoning_parts),
                                thinking_blocks=thinking_blocks,
                            )
                        )
                    )
                raise
            except Exception as exc:
                if not is_transient_transport_error(exc):
                    if text_parts or reasoning_parts:
                        messages.append(
                            _assistant_round_message(
                                LLMCallResult(
                                    text=_replay_text(),
                                    reasoning_content="".join(reasoning_parts),
                                    thinking_blocks=thinking_blocks,
                                )
                            )
                        )
                    raise
                can_retry = not output_emitted and attempt < len(_PROVIDER_RETRY_DELAYS)
                if can_retry:
                    logger.warning(
                        "provider stream failed before output (attempt %d/%d); retrying: %s",
                        attempt + 1,
                        len(_PROVIDER_RETRY_DELAYS) + 1,
                        type(exc).__name__,
                    )
                    await self.stream.progress(
                        self.pipeline._t(
                            "notices.provider_retry",
                            default="The model provider connection was interrupted; retrying.",
                        ),
                        source=self.source,
                        stage=stage,
                        metadata=merge_trace_metadata(
                            trace_meta,
                            {
                                "trace_kind": "warning",
                                "error_code": "provider_transport",
                                "retry_attempt": attempt + 1,
                            },
                        ),
                    )
                    await asyncio.sleep(_PROVIDER_RETRY_DELAYS[attempt])
                    continue

                partial_response = output_emitted
                if text_parts or reasoning_parts:
                    messages.append(
                        _assistant_round_message(
                            LLMCallResult(
                                text=_replay_text(),
                                reasoning_content="".join(reasoning_parts),
                                thinking_blocks=thinking_blocks,
                            )
                        )
                    )
                await self.stream.progress(
                    "",
                    source=self.source,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        trace_meta,
                        {
                            "trace_kind": "call_status",
                            "call_state": "failed",
                            "error_code": "provider_transport",
                            "retryable": True,
                            "partial_response": partial_response,
                        },
                    ),
                )
                address = "" if partial_response else local_endpoint_address(self.pipeline.base_url)
                message = failure_text(
                    self.pipeline.language,
                    {
                        "error_code": "provider_transport",
                        "partial_response": partial_response,
                        "local_endpoint": address,
                    },
                )
                failure = LLMProviderTransportError(message, partial_response=partial_response)
                if address:
                    failure.local_endpoint = address
                raise failure from exc
            finally:
                from deeptutor.core.stream_cleanup import close_stream

                try:
                    await _stop_reasoning_progress_task()
                finally:
                    await close_stream(bounded_chunks)
                    await close_stream(response_stream)
            break

        await _consume_text("", final=True)
        if aborted_for_budget and think_filter._buffer and (
            think_filter._in_think
            or (
                not think_filter._seen_any_tag
                and think_filter._orphan_close_holdback > 0
                and think_filter._emitted_content_chars == 0
            )
        ):
            held = think_filter._buffer
            think_filter._buffer = ""
            await _emit_segments([("thinking", held)])
        await _emit_segments(think_filter.flush())
        if hint_body is not None:
            if hint_body.pending:
                await _emit_segments([("content", "")], final=True)
            if hint_body.ended:
                # Raw provider items may include the discarded appendix.
                response_output_items = []
        text = _replay_text()
        usage_details = usage_breakdown(usage_seen)
        record_streamed_usage(
            self.pipeline.usage,
            usage_seen,
            input_chars=sum(message_content_chars(message) for message in messages),
            output_chars=output_chars,
        )
        if self.pipeline.usage is not None and hasattr(self.pipeline.usage, "record_char_breakdown"):
            self.pipeline.usage.record_char_breakdown(
                reasoning_chars=reasoning_chars,
                content_chars=content_chars,
                tool_call_chars=tool_call_chars,
            )
        if not aborted_for_budget and finish_reason.strip().lower() in {
            "", "error", "failed", "interrupted", "aborted", "cancelled", "canceled",
        }:
            # Preserve already displayed deltas but never repair or execute a
            # partial tool invocation (including a forced ask_user fallback).
            if text or reasoning_parts:
                messages.append(_assistant_round_message(LLMCallResult(
                    text=text, reasoning_content="".join(reasoning_parts), thinking_blocks=thinking_blocks,
                )))
            raise LLMProviderTransportError(
                self.pipeline._t(
                    "notices.provider_unavailable",
                    default="Unable to reach the model provider. Please retry.",
                ),
                partial_response=bool(output_emitted or text or reasoning_parts or tool_call_chars),
            )
        lat_usage = self.context.extension("turn_latency")
        if isinstance(usage_details.get("prompt_tokens"), int):
            lat_usage["prompt_tokens"] = (
                int(lat_usage.get("prompt_tokens") or 0) + usage_details["prompt_tokens"]
            )
        if isinstance(usage_details.get("reasoning_tokens"), int):
            lat_usage["reasoning_tokens"] = (
                int(lat_usage.get("reasoning_tokens") or 0) + usage_details["reasoning_tokens"]
            )
        if usage_seen is not None:
            details_obj = getattr(usage_seen, "prompt_tokens_details", None)
            if details_obj is None and isinstance(usage_seen, dict):
                details_obj = usage_seen.get("prompt_tokens_details")
            cached_raw = (
                getattr(details_obj, "cached_tokens", None)
                if details_obj is not None and not isinstance(details_obj, dict)
                else (details_obj.get("cached_tokens") if isinstance(details_obj, dict) else None)
            )
            if cached_raw is None:
                cached_raw = (
                    usage_seen.get("cache_read_input_tokens")
                    if isinstance(usage_seen, dict)
                    else getattr(usage_seen, "cache_read_input_tokens", None)
                )
            if isinstance(cached_raw, int) and cached_raw > 0:
                lat_usage["cache_hit_tokens"] = (
                    int(lat_usage.get("cache_hit_tokens") or 0) + cached_raw
                )

        tool_calls = tool_acc.collected()
        if ask_user_drafts is not None:
            # Give the previewed card its finished text before the dispatch
            # that replaces it (or, for a call that is never dispatched,
            # instead of it).
            await ask_user_drafts.settle(tool_calls)
        if inline_visual_drafts is not None:
            await inline_visual_drafts.settle(tool_calls)

        # Commit once, after native deltas and the response terminal have
        # arrived. Never re-scan the raw transcript with a looser parser.
        if dsml_filter.calls or dsml_filter.invalid_arguments:
            text = text.strip()
            if not native_seen:
                tool_calls = dsml_filter.calls
                arguments_complete = arguments_complete and not dsml_filter.invalid_arguments
        if native_seen:
            arguments_complete = arguments_complete and all(
                part.get("name") and complete_tool_arguments(part.get("arguments"))
                for part in tool_acc.ordered()
            )

        if (
            forced_tool_choice
            and tool_choice == "ask_user"
            and not tool_calls
            and not native_seen
            and not dsml_filter.invalid_arguments
            and not has_dsml_tool_calls(text)
            and finish_allows_tools(finish_reason)
        ):
            # A few OpenAI-compatible providers either reject tool schemas or
            # accept ``tool_choice`` and then ignore it. Ask Questions is an
            # explicit UI mode, so preserve its contract by turning the
            # model's buffered question into a local ask_user card instead of
            # silently degrading to an ordinary prose answer.
            question = clean_thinking_tags(text, self.pipeline.binding, self.pipeline.model).strip()
            if not question:
                question = self.pipeline._t(
                    "notices.ask_questions_fallback_prompt",
                    default="What is the most important goal or constraint I should account for?",
                )
            tool_calls = [
                {
                    "id": new_call_id("ask-user-fallback"),
                    "name": "ask_user",
                    "arguments": json.dumps(
                        {
                            "questions": [
                                {
                                    "id": "clarification",
                                    "prompt": question,
                                    "allow_free_text": True,
                                }
                            ]
                        },
                        ensure_ascii=False,
                    ),
                }
            ]

        truncated_round = _finish_was_truncated(finish_reason)
        visible_text = "".join(visible_text_parts)
        reasoning_budget_exhausted = bool(
            call_kind == "agent_loop_round"
            and not tool_calls
            and not visible_text.strip()
            and (
                reasoning_chars > 0
                or bool(reasoning_parts)
                or any(
                    isinstance(item, dict) and item.get("type") == "reasoning"
                    for item in response_output_items
                )
            )
            and str(finish_reason or "").strip().lower() != "content_filter"
            and (
                truncated_round
                or (usage_details.get("completion_tokens", 0) >= max(1, int(max_tokens)))
            )
        )
        completion_metadata: dict[str, Any] = {
            "trace_kind": "call_status",
            "call_state": "complete",
            # ``call_role`` states this round's PHASE, not whether its text is
            # shown: ``narration`` is mid-turn commentary (more work follows),
            # ``finish`` is the terminal round. Token-truncated output is
            # visible but not terminal, so it stays ``narration``.
            "call_role": "narration" if tool_calls or truncated_round else "finish",
            # Tool narration remains visible in the live trace. Its completion
            # classification lets the turn store omit it from the settled answer.
            "answer_visible": True,
            "finish_reason": finish_reason or "stop",
            "raw_finish_reason": raw_finish_reason or finish_reason,
            "requested_max_tokens": int(max_tokens),
            "usage_reported": bool(usage_details),
            "output_chars": output_chars,
            "reasoning_chars": reasoning_chars,
            "content_chars": content_chars,
            "tool_call_chars": tool_call_chars,
            "tool_call_count": len(tool_calls),
        }
        for key in ("prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens"):
            completion_metadata[key] = usage_details.get(key, "unavailable")
        if reasoning_budget_exhausted:
            completion_metadata["reasoning_budget_exhausted"] = True
        log_line = (
            "agent_loop_round_complete model=%s call_id=%s finish_reason=%s "
            "requested_max_tokens=%d usage_reported=%s prompt_tokens=%s "
            "completion_tokens=%s reasoning_tokens=%s output_chars=%d "
            "reasoning_chars=%d content_chars=%d tool_call_chars=%d tool_call_count=%d"
        )
        log_args = (
            self.pipeline.model,
            call_id,
            finish_reason or "stop",
            int(max_tokens),
            bool(usage_details),
            usage_details.get("prompt_tokens", "unavailable"),
            usage_details.get("completion_tokens", "unavailable"),
            usage_details.get("reasoning_tokens", "unavailable"),
            output_chars,
            reasoning_chars,
            content_chars,
            tool_call_chars,
            len(tool_calls),
        )
        if (
            truncated_round
            or reasoning_budget_exhausted
            or (not tool_calls and not visible_text.strip())
        ):
            logger.warning(log_line, *log_args)
        else:
            logger.info(log_line, *log_args)

        completion_event_metadata = merge_trace_metadata(trace_meta, completion_metadata)
        if not defer_visible_output:
            await self.stream.progress(
                "",
                source=self.source,
                stage=stage,
                metadata=completion_event_metadata,
            )
        return LLMCallResult(
            text=text,
            visible_text=visible_text,
            response_output_items=response_output_items,
            reasoning_content="".join(reasoning_parts),
            tool_calls=tool_calls,
            thinking_blocks=thinking_blocks,
            usage=usage_details,
            output_chars=output_chars,
            reasoning_chars=reasoning_chars,
            content_chars=content_chars,
            tool_call_chars=tool_call_chars,
            finish_reason=finish_reason,
            tool_arguments_complete=arguments_complete,
            requested_max_tokens=max_tokens,
            aborted_for_budget=aborted_for_budget,
            completion_metadata=completion_event_metadata,
            deferred_chunk_metadata=chunk_meta if defer_visible_output else None,
            deferred_completion_metadata=(
                completion_event_metadata if defer_visible_output else None
            ),
        )

    async def _single_shot_stream(self, kwargs: dict[str, Any]) -> Any:
        """Serve a non-streaming endpoint through the streaming consumer.

        The round loses its typing effect and nothing else: tool-call deltas,
        usage and finish reason are all reported through the same shapes the
        consumer already reads, so one chunk carrying the whole completion is
        indistinguishable from a stream that happened to arrive at once.
        """
        request = dict(kwargs)
        request["stream"] = False
        request.pop("stream_options", None)
        response = await create_with_cache_fallback(self.client.chat.completions.create, request)
        return _single_chunk_stream(response)

    async def _create_response_stream(
        self,
        kwargs: dict[str, Any],
        trace_meta: dict[str, Any],
        stage: str,
    ) -> Any:
        if kwargs.get("stream") and not supports_streaming(
            self.pipeline.binding, self.pipeline.model
        ):
            # An endpoint declared as non-streaming used to be sent
            # ``stream: True`` anyway — the capability flag existed but nothing
            # ever read it — so such a provider failed the turn outright
            # instead of answering in one piece.
            return await self._single_shot_stream(kwargs)
        try:
            return await create_with_cache_fallback(self.client.chat.completions.create, kwargs)
        except Exception as exc:
            if (
                kwargs.get("tools")
                and kwargs.get("tool_choice") == "none"
                and (
                    is_forced_tool_choice_unsupported(exc)
                    or is_tool_schema_unsupported(exc)
                )
            ):
                # IRON RULE (M10-Fast §3.2): if tool_choice="none" returns a 400
                # rejection, strip BOTH tools and tool_choice — NEVER fall back to "auto".
                logger.warning(
                    "provider rejected tool_choice='none' for model=%s; stripping tools and tool_choice. error=%s",
                    kwargs.get("model"),
                    type(exc).__name__,
                )
                await close_rejected_response(exc)
                retry_kwargs = {
                    k: v for k, v in kwargs.items() if k not in ("tools", "tool_choice")
                }
                return await self._create_response_stream(retry_kwargs, trace_meta, stage)
            if (
                kwargs.get("tools")
                and kwargs.get("tool_choice") != "auto"
                and is_forced_tool_choice_unsupported(exc)
            ):
                # Some thinking models reject a forced choice while supporting
                # the schemas themselves. Keep the tool surface and its cache.
                await close_rejected_response(exc)
                retry_kwargs = {**kwargs, "tool_choice": "auto"}
                return await self._create_response_stream(retry_kwargs, trace_meta, stage)
            if kwargs.get("tools") and is_tool_schema_unsupported(exc):
                # Record the failing adapter class without logging an upstream body.
                logger.warning(
                    "provider rejected tool schemas for model=%s; retrying without tools. error=%s",
                    kwargs.get("model"),
                    type(exc).__name__,
                )
                await self.stream.progress(
                    self.pipeline._t(
                        "notices.tool_schema_fallback",
                        default="Provider rejected native tool schemas; retrying without tools.",
                    ),
                    source=self.source,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        trace_meta,
                        {"trace_kind": "warning", "tool_schema_fallback": True},
                    ),
                )
                retry_kwargs = dict(kwargs)
                retry_kwargs.pop("tools", None)
                retry_kwargs.pop("tool_choice", None)
                self.tool_schemas = None
                self._request_tools = None
                return await create_with_cache_fallback(
                    self.client.chat.completions.create, retry_kwargs
                )
            if "stream_options" in kwargs and is_stream_options_unsupported(exc):
                retry_kwargs = dict(kwargs)
                retry_kwargs.pop("stream_options", None)
                return await create_with_cache_fallback(
                    self.client.chat.completions.create, retry_kwargs
                )
            if is_image_input_unsupported(exc) and should_degrade_to_text(
                self.pipeline.binding,
                self.pipeline.model,
                kwargs.get("messages") or [],
            ):
                strip_image_parts_inplace(kwargs["messages"])
                await self.stream.progress(
                    self.pipeline._t(
                        "notices.image_fallback",
                        default="Model does not support image input; retrying without images.",
                    ),
                    source=self.source,
                    stage=stage,
                    metadata=merge_trace_metadata(
                        trace_meta,
                        {"trace_kind": "warning", "image_fallback": True},
                    ),
                )
                return await create_with_cache_fallback(self.client.chat.completions.create, kwargs)
            raise


async def _single_chunk_stream(response: Any) -> Any:
    """Replay one completion as the single chunk of a stream."""
    choices = getattr(response, "choices", None) or []
    choice = choices[0] if choices else None
    message = getattr(choice, "message", None)
    tool_calls = [
        SimpleNamespace(
            index=index,
            id=getattr(call, "id", ""),
            extra_content=getattr(call, "extra_content", None),
            function=SimpleNamespace(
                name=getattr(getattr(call, "function", None), "name", ""),
                arguments=getattr(getattr(call, "function", None), "arguments", "") or "",
            ),
        )
        for index, call in enumerate(getattr(message, "tool_calls", None) or [])
    ]
    yield SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(
                    content=getattr(message, "content", None),
                    reasoning_content=getattr(message, "reasoning_content", None),
                    tool_calls=tool_calls or None,
                ),
                finish_reason=getattr(choice, "finish_reason", None),
                provider_specific_fields=getattr(message, "provider_specific_fields", None),
            )
        ],
        usage=getattr(response, "usage", None),
    )


def _normalize_emitted_sources(
    sources: list[dict[str, Any]],
    *,
    render_modes: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Backfill citation identity/revision/physical-page fields on reading tool sources."""
    normalized: list[dict[str, Any]] = []
    known_modes: dict[str, str] = {
        str(k).strip(): str(v or "").strip().lower()
        for k, v in (render_modes or {}).items()
        if str(k).strip()
    }
    store_lookup_cache: dict[str, str] = {}

    def _resolve_render_mode(raw: dict[str, Any], mat_id: str) -> str:
        explicit = str(raw.get("render_mode") or "").strip().lower()
        if explicit:
            return explicit
        if not mat_id:
            return ""
        if mat_id in known_modes:
            return known_modes[mat_id]
        if raw.get("type") != "reading":
            return ""
        if mat_id not in store_lookup_cache:
            try:
                from deeptutor.reading import ReadingStore

                manifest = ReadingStore().manifest(mat_id)
                store_lookup_cache[mat_id] = str(
                    getattr(manifest, "render_mode", "") or ""
                ).strip().lower()
            except Exception:
                store_lookup_cache[mat_id] = ""
        return store_lookup_cache[mat_id]

    for raw in sources:
        if not isinstance(raw, dict):
            continue
        mat_id = str(raw.get("material_id") or "").strip()
        render_mode = _resolve_render_mode(raw, mat_id)
        if render_mode in {"video", "audio"}:
            if (
                ("revision" not in raw or raw.get("revision") is None)
                and raw.get("material_revision") is not None
            ):
                item = dict(raw)
                item["revision"] = item["material_revision"]
                normalized.append(item)
            else:
                normalized.append(raw)
            continue
        if mat_id and (
            raw.get("type") == "reading"
            or (not raw.get("doc_id") and not raw.get("source_document_id"))
        ):
            item = dict(raw)
            item.setdefault("doc_id", mat_id)
            item.setdefault("source_document_id", mat_id)
            item.setdefault("source_digest", mat_id)
            if not item.get("document_key") and item.get("title"):
                item["document_key"] = item["title"]
            if (
                ("revision" not in item or item.get("revision") is None)
                and item.get("material_revision") is not None
            ):
                item["revision"] = item["material_revision"]
            page = extract_physical_page_from_source(item)
            if page is not None:
                if "physical_page" not in item:
                    item["physical_page"] = page
                item.setdefault("locator", page)
                item.setdefault("page", page)
            normalized.append(item)
        elif (
            ("revision" not in raw or raw.get("revision") is None)
            and raw.get("material_revision") is not None
        ):
            item = dict(raw)
            item["revision"] = item["material_revision"]
            normalized.append(item)
        else:
            normalized.append(raw)
    return normalized


class _SanitizingGroundingStream:
    """Thin StreamBus proxy that formats ``grounding_correction`` summaries before emission."""

    def __init__(self, inner: StreamBus, *, language: str) -> None:
        self._inner = inner
        self._language = language

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def emit(self, event: Any) -> Any:
        meta = getattr(event, "metadata", None)
        if isinstance(meta, dict) and meta.get("trace_kind") == "grounding_correction":
            raw_summary = str(meta.get("summary") or "")
            violations = meta.get("violations") or ()
            codes = [
                str(v.get("code") or "")
                for v in violations
                if isinstance(v, dict) and v.get("code")
            ]
            meta["summary"] = format_grounding_review_summary(
                raw_summary,
                invalid_pages=meta.get("invalid_pages") or (),
                allowed_pages=meta.get("allowed_pages") or (),
                violation_codes=codes,
                language=self._language,
            )
        return await self._inner.emit(event)


def _last_context_checkpoint(dispatch: DispatchOutcome) -> tuple[str, str]:
    """``(summary, state)`` of the round's last checkpoint.

    ``summary`` is history the fold keeps; ``state`` is the optional current
    state that replaces the previous fold's copy instead of stacking with it.
    """
    summary, state = "", ""
    for tool_message in dispatch.tool_messages:
        tool_call_id = str(tool_message.get("tool_call_id") or "")
        metadata = dispatch.tool_metadata_by_id.get(tool_call_id) or {}
        checkpoint = metadata.get("_context_checkpoint")
        if not isinstance(checkpoint, dict):
            continue
        candidate = str(checkpoint.get("summary") or "").strip()
        if candidate:
            summary = candidate
            state = str(checkpoint.get("state") or "").strip()
    return summary, state


__all__ = [
    "AgentLoop",
    "AgentLoopState",
    "InlineThinkFilter",
    "LLMCallResult",
    "LOOP_STAGE",
    "LoopOutcome",
]
