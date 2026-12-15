"""Provider, tool and capability effects for the Python turn scheduler.

This migration adapter owns conversation data, never loop scheduling decisions.
It runs inside the originating Python task to preserve account/workspace scopes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import time
from typing import TYPE_CHECKING, Any

from deeptutor.runtime.agentic.messages import (
    assistant_message_with_tool_calls,
    extend_transient_model_messages,
)
from deeptutor.runtime.agentic.tool_dispatch import DispatchOutcome
from deeptutor.services.llm import LLMReasoningBudgetExhausted, finish_was_truncated
from deeptutor.services.llm.local_concurrency import local_r1_slot
from deeptutor.services.llm.model_tier import (
    ThinkBudgetPolicy,
    load_local_compact_prompts,
    resolve_model_tier,
)
from deeptutor.services.llm.types import (
    CONTEXT_LENGTH_EXCEEDED_FINISH,
    complete_tool_arguments,
    finish_allows_tools,
)
from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

from . import loop_state as values
from .deterministic_audit import get_evidence_ledger

if TYPE_CHECKING:
    from .agent_loop import AgentLoop

_MATERIAL_LOOKUPS = {"read_material", "search_material", "material_outline"}


def _arguments(call: dict[str, Any]) -> dict[str, Any]:
    raw = call.get("arguments")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            return {}
    return raw if isinstance(raw, dict) else {}


@dataclass
class _ReadingLookup:
    """Evidence for one bound material revision, never a turn-wide ban."""

    material: str
    revision: int | None
    complete: bool = False
    pages: set[int] = field(default_factory=set)
    misses: set[str] = field(default_factory=set)
    unit_count: int | None = None

    def duplicates(self, calls: list[dict[str, Any]]) -> set[int]:
        from deeptutor.reading.models import ReadingError
        from deeptutor.reading.service import parse_locators

        repeated = set()
        seen = self.pages.copy()
        for i, call in enumerate(calls):
            name = call.get("name")
            if name not in _MATERIAL_LOOKUPS:
                continue
            args = _arguments(call)
            if self.complete:
                repeated.add(i)
            elif name == "search_material":
                if str(args.get("query") or "").strip().casefold() in self.misses:
                    repeated.add(i)
            elif name == "read_material":
                try:
                    pages = parse_locators(args.get("locators"), self.unit_count or 2**31)
                except (ReadingError, TypeError, ValueError):
                    continue  # Let the tool report a correctable locator error.
                if seen.issuperset(pages):
                    repeated.add(i)
                seen.update(pages)
        return repeated


def _int_page(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
        return num if num >= 1 else None
    return None


def _record_dispatch_evidence(
    context: Any,
    calls: list[dict[str, Any]],
    dispatch: DispatchOutcome,
) -> None:
    ledger = get_evidence_ledger(context)
    receipts = dispatch.tool_metadata_by_id or {}
    msg_text_by_id = {
        str(msg.get("tool_call_id") or ""): str(msg.get("content") or "")
        for msg in (dispatch.tool_messages or [])
        if isinstance(msg, dict)
    }

    for src in dispatch.sources or ():
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or src.get("id") or "").strip()
        if sid:
            ledger.record_source_ids([sid])
        mat_id = str(
            src.get("material_id") or src.get("document_id") or src.get("kb_name") or "default"
        ).strip() or "default"
        page = (
            _int_page(src.get("physical_page"))
            or _int_page(src.get("page"))
            or _int_page(src.get("page_number"))
        )
        snippet = str(src.get("content") or src.get("text") or src.get("snippet") or "").strip()
        score = src.get("score")
        if isinstance(score, (int, float)):
            ledger.update_confidence(float(score))
        max_units = _int_page(src.get("max_unit_count") or src.get("total_pages"))
        ledger.record_pages(
            mat_id,
            [page] if page is not None else (),
            texts=[snippet] if snippet else (),
            max_unit_count=max_units,
        )

    for call in calls or ():
        cid = str(call.get("id") or "")
        cname = str(call.get("name") or "")
        meta = receipts.get(cid)
        if not isinstance(meta, dict):
            continue
        mat_id = str(
            meta.get("material_id")
            or meta.get("document_id")
            or meta.get("kb_name")
            or meta.get("source_id")
            or "default"
        ).strip() or "default"
        pages: list[int] = []
        for key in ("physical_page", "page", "page_number"):
            p = _int_page(meta.get(key))
            if p is not None:
                pages.append(p)
        lo = _int_page(meta.get("start_page") or meta.get("page_from"))
        hi = _int_page(meta.get("end_page") or meta.get("page_to"))
        if lo is not None and hi is not None and lo <= hi and (hi - lo) <= 500:
            pages.extend(range(lo, hi + 1))
        for raw_p in meta.get("pages") or ():
            p = _int_page(raw_p)
            if p is not None:
                pages.append(p)
        for hit in meta.get("hits") or ():
            if isinstance(hit, dict):
                p = _int_page(hit.get("physical_page") or hit.get("page") or hit.get("page_number"))
                if p is not None:
                    pages.append(p)
        sid = str(meta.get("source_id") or "").strip()
        if sid:
            ledger.record_source_ids([sid])
        if cname == "read_source" and str(meta.get("id") or "").strip():
            ledger.record_source_ids([str(meta["id"]).strip()])
        if meta.get("whole_book_searched"):
            ledger.mark_whole_book_searched()
        max_units = _int_page(meta.get("max_unit_count") or meta.get("total_pages") or meta.get("unit_count"))
        content_text = msg_text_by_id.get(cid, "") or str(meta.get("content") or meta.get("text") or "")
        if pages or content_text or max_units is not None:
            ledger.record_pages(
                mat_id,
                pages,
                texts=[content_text] if content_text else (),
                max_unit_count=max_units,
            )


class AgentLoopHost:
    def __init__(
        self,
        loop: AgentLoop,
        messages: list[dict[str, Any]],
        state: values.AgentLoopState,
        checkpoint_boundary: int,
    ) -> None:
        self.loop = loop
        self.pipeline = loop.pipeline
        self.context = loop.context
        self.stream = loop.stream
        self.messages = messages
        self.state = state
        self.checkpoint_boundary = checkpoint_boundary
        # Project the original commands, never a model-authored summary of them.
        self._step_inputs: dict[str, str] = {}
        self._initial_user: dict[str, Any] | None = None
        self.continued: list[str] = []
        self.result: values.LLMCallResult | None = None
        self.dispatch: DispatchOutcome | None = None
        self.outcome: values.LoopOutcome | None = None
        self.redirect = ""
        self.override: str | None = None
        self.override_after_tools = False
        self.recovery_tools: frozenset[str] | None = None
        self.recovery_schemas: list[dict[str, Any]] | None = None
        self.round_max_tokens = self.pipeline.loop_max_tokens
        self.next_round_max_tokens: int | None = None
        self.next_round_reasoning_effort: str | None = None
        self._r1_pending_local_slot: bool = False
        self._reading_lookup: _ReadingLookup | None = None
        self._skipped_lookups: set[int] = set()
        self.repeated_reading_lookup = False

    async def invoke(self, operation: str, args: dict[str, Any], state: dict[str, Any]) -> Any:
        operations = {
            "prepare_recovery": self.prepare_recovery,
            "begin_settlement": self.begin_settlement,
            "call_round": self.call_round,
            "continue_truncated": self.continue_truncated,
            "raise_reasoning_budget": self.raise_reasoning_budget,
            "recover_empty": self.recover_empty,
            "check_finish": self.check_finish,
            "redirect_finish": self.redirect_finish,
            "reject_finish": self.reject_finish,
            "finish": self.finish,
            "dispatch_tools": self.dispatch_tools,
            "resolve_pause": self.resolve_pause,
            "after_tools": self.after_tools,
            "terminate": self.terminate,
            "forced_finish": self.forced_finish,
        }
        if operation not in operations or not isinstance(args, dict):
            raise ValueError("Unknown chat host operation")
        self.sync_state(state)
        return await operations[operation](**args)

    def sync_state(self, state: dict[str, Any]) -> None:
        for name in (
            "rounds",
            "exploration_rounds",
            "settlement_rounds",
            "tool_steps",
            "reasoning_budget_recoveries",
        ):
            value = state.get(name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError("Invalid chat loop state")
            setattr(self.state, name, value)

    async def warning(self, key: str, default: str) -> None:
        await self.stream.progress(
            self.pipeline._t(key, default=default),
            source=self.loop.source,
            stage=self.loop.stage,
            metadata={"trace_kind": "warning"},
        )

    async def prepare_recovery(self) -> dict[str, bool]:
        recovery = self.pipeline._capability_settlement_recovery(self.context)
        if recovery is None:
            return {"available": False, "rejected": False}
        instruction, names = recovery
        self.recovery_schemas = [
            schema
            for schema in self.loop.tool_schemas or []
            if (schema.get("function") or {}).get("name") in names
        ]
        self.recovery_tools = frozenset(
            schema["function"]["name"] for schema in self.recovery_schemas
        )
        if not self.recovery_tools:
            return {"available": False, "rejected": True}
        self.loop._append_loop_instruction(self.messages, instruction)
        return {"available": True, "rejected": False}

    async def begin_settlement(self) -> None:
        await self.loop._begin_settlement(self.messages)

    async def read_inbox(self) -> None:
        """Hand the model what the learner sent while the turn was running.

        Read at every step boundary — before each model call, so after the
        tool batch in flight — and appended as the learner's own words; the
        trace row puts the message in the transcript where it was read.
        """
        drain = self.context.runtime.drain_user_inputs
        inputs = []
        for item in drain() if drain is not None else ():
            command_id = item["command_id"]
            if command_id not in self._step_inputs:
                self._step_inputs[command_id] = str(item["content"])
                inputs.append(item)
        if not inputs:
            return
        self._reading_lookup = None
        if (
            self._initial_user is None
            and len(self.messages) == self.checkpoint_boundary
            and self.messages
            and self.messages[-1].get("role") == "user"
        ):
            # The first drain can merge into the original question. Restore
            # that question before folding so the command isn't copied twice.
            self._initial_user = self.messages[-1].copy()
        self._append_user_inputs([str(item["content"]) for item in inputs])
        await self.stream.progress(
            "",
            source=self.loop.source,
            stage=self.loop.stage,
            metadata={
                "trace_kind": "user_input",
                "user_inputs": [
                    {"command_id": item["command_id"], "content": item["content"]}
                    for item in inputs
                ],
            },
        )

    def _append_user_inputs(self, contents: list[str]) -> None:
        lead = self.pipeline._t(
            "loop.user_sent_while_working",
            default=(
                "[The user sent this while you were working. Take it into account from "
                "here on: answer it, or adjust what you are doing.]"
            ),
        )
        said = "\n\n".join(contents)
        self.loop._append_loop_instruction(self.messages, f"{lead}\n{said}")

    async def call_round(self, *, settling: bool, first: bool) -> dict[str, bool]:
        self.override_after_tools = False
        await self.read_inbox()
        self.round_max_tokens = self.next_round_max_tokens or self.pipeline.loop_max_tokens
        if (self.context.metadata or {}).get("_inline_visual_round_active"):
            # After `visualize_guide` runs in ordinary chat, the next round emits a
            # full interactive HTML/SVG payload inside `show_inline_visual`; raise the
            # floor to 16384 (clamped to context window downstream) so reasoning models
            # have headroom for both thinking and the complete widget payload.
            self.round_max_tokens = max(self.round_max_tokens, 16384)
        self.next_round_max_tokens = None
        effort_override = self.next_round_reasoning_effort
        self.next_round_reasoning_effort = None
        use_r1_slot = self._r1_pending_local_slot
        self._r1_pending_local_slot = False
        schemas = self.recovery_schemas if self.recovery_schemas is not None else self.loop.tool_schemas
        call_kwargs: dict[str, Any] = {
            "messages": self.messages,
            "label": (
                self.pipeline._t("labels.final_response", default="Final response")
                if settling
                else self.pipeline._t("labels.exploring", default="Exploring")
            ),
            "call_kind": "agent_loop_round",
            "trace_role": "response" if settling else "explore",
            "max_tokens": self.round_max_tokens,
            "tool_schemas": schemas,
            "defer_visible_output": (
                self.loop._answer_review
                or self.pipeline._capability_buffers_visible_output(self.context)
            ),
            "tool_choice": (
                "none"
                if str((self.context.metadata or {}).get("pedagogy_stage") or "").strip()
                == "feynman_invite"
                else (self.pipeline.initial_tool_choice if first else None)
            ),
        }
        if effort_override is not None:
            call_kwargs["reasoning_effort_override"] = effort_override
        if use_r1_slot:
            async with local_r1_slot(
                binding=getattr(self.pipeline, "binding", None),
                base_url=getattr(self.pipeline, "base_url", None),
            ):
                self.result = await self.loop._call_llm(**call_kwargs)
        else:
            self.result = await self.loop._call_llm(**call_kwargs)
        self.round_max_tokens = self.result.requested_max_tokens or self.round_max_tokens
        if str(self.result.finish_reason or "").strip().lower() == CONTEXT_LENGTH_EXCEEDED_FINISH:
            # The input context is full, so resuming (``continue_truncated``) would
            # resend the same history. Finish the round and tell the reader why.
            await self.warning(
                "notices.context_length_exceeded",
                (
                    "The conversation filled the model's context window, so the answer was cut "
                    "off. Start a new chat or shorten the history and try again."
                ),
            )
        rejected = self.recovery_tools is not None and any(
            str(call.get("name") or "").strip() not in self.recovery_tools
            for call in self.result.tool_calls
        )
        if rejected:
            await self.loop._discard_deferred_output(self.result)
        self._skipped_lookups = set()
        calls = self.result.tool_calls
        if any(call.get("name") == "reading_switch_tab" for call in calls):
            # Rebinding runs before every sibling in the dispatcher.
            self._reading_lookup = None
        if (calls and not rejected and any(c.get("name") in _MATERIAL_LOOKUPS for c in calls)
                and self.result.tool_arguments_complete and finish_allows_tools(self.result.finish_reason)):
            material, revision = self._reading_scope()
            lookup = self._reading_lookup
            if lookup and ((material and material != lookup.material)
                           or (revision is not None and revision != lookup.revision)):
                lookup = self._reading_lookup = None
            if not lookup and material:
                # Also suppress exact duplicate pages in the first batch.
                # No evidence persists until dispatch returns a receipt.
                lookup = _ReadingLookup(material, revision)
            if lookup:
                self._skipped_lookups = lookup.duplicates(calls)
        self.repeated_reading_lookup = bool(calls and len(self._skipped_lookups) == len(calls))
        if self.repeated_reading_lookup:
            # Some compatible providers emit text-encoded tool calls even when
            # their schemas are absent. Finish without dispatching another lookup.
            await self.loop._discard_deferred_output(self.result)
            return {"recoveryRejected": False, "hasTools": False, "hasText": True,
                    "truncated": False, "reasoningBudgetExhausted": False}
        tool_truncated_r1 = (
            values.tool_call_truncated_after_reasoning(self.result, self.round_max_tokens)
            and self.state.reasoning_budget_recoveries == 0
        )
        if tool_truncated_r1:
            await self.loop._discard_deferred_output(self.result)
            return {
                "recoveryRejected": False,
                "hasTools": False,
                "hasText": False,
                "truncated": True,
                "reasoningBudgetExhausted": True,
            }
        return {
            "recoveryRejected": rejected,
            "hasTools": bool(self.result.tool_calls),
            "hasText": bool(self.loop._clean(self.result.text)) and self.result.tool_arguments_complete,
            "truncated": finish_was_truncated(self.result.finish_reason),
            "reasoningBudgetExhausted": values._reasoning_budget_exhausted(
                self.result, self.round_max_tokens
            ),
        }

    async def raise_reasoning_budget(self) -> None:
        assert self.result is not None
        await self.loop._release_deferred_output(self.result)
        raise LLMReasoningBudgetExhausted(
            self.pipeline._t(
                "notices.reasoning_budget_exhausted",
                default=(
                    "The model exhausted its output budget on internal reasoning without "
                    "producing an answer or tool action. Please retry, lower reasoning effort, "
                    "or split the task into smaller steps."
                ),
            ),
            diagnostics={
                "rounds": self.state.rounds,
                "reasoning_chars": self.result.reasoning_chars,
                "completion_tokens": self.result.usage.get("completion_tokens"),
                "reasoning_tokens": self.result.usage.get("reasoning_tokens"),
                "requested_max_tokens": self.round_max_tokens,
                "recovery_strategy": self.pipeline.reasoning_budget_recovery.strategy,
                "usage": self.pipeline.usage.summary() if self.pipeline.usage is not None else {},
            },
        )

    async def continue_truncated(self) -> None:
        result = self.result
        assert result is not None
        is_tool_trunc_r1 = values.tool_call_truncated_after_reasoning(result, self.round_max_tokens)
        is_budget_r1 = values._reasoning_budget_exhausted(result, self.round_max_tokens) or getattr(
            result, "aborted_for_budget", False
        )
        if is_tool_trunc_r1 or is_budget_r1:
            policy = self.pipeline.reasoning_budget_recovery
            if policy.strategy == "stop" and not is_tool_trunc_r1:
                await self.raise_reasoning_budget()
            if policy.strategy == "increase_output_budget":
                next_budget = policy.max_tokens
            elif is_tool_trunc_r1 or getattr(result, "aborted_for_budget", False):
                tier_profile = resolve_model_tier(
                    getattr(self.pipeline, "binding", None),
                    getattr(self.pipeline, "model", None),
                    base_url=getattr(self.pipeline, "base_url", None),
                )
                next_budget = min(int(self.round_max_tokens * 1.5), tier_profile.effective_ctx)
            else:
                next_budget = self.pipeline.loop_max_tokens
            self.next_round_max_tokens = next_budget

            binding = getattr(self.pipeline, "binding", None)
            model = getattr(self.pipeline, "model", None)
            model_meta = getattr(getattr(self.pipeline, "llm_config", None), "metadata", None)
            meta_dict = model_meta if isinstance(model_meta, dict) else None
            cur_effort = str(getattr(self.pipeline, "reasoning_effort", "") or "").strip().lower()
            opts = supported_reasoning_efforts(
                str(binding or ""), str(model or ""), metadata=meta_dict
            )
            if cur_effort in {"high", "xhigh", "max", "medium"} and "low" in opts:
                self.next_round_reasoning_effort = "low"
            else:
                self.next_round_reasoning_effort = ThinkBudgetPolicy.lowest_non_thinking_effort(
                    binding, model, metadata=meta_dict
                )
            self._r1_pending_local_slot = True

            await self.stream.progress(
                self.pipeline._t(
                    "notices.reasoning_budget_increased"
                    if policy.strategy == "increase_output_budget"
                    else "notices.reasoning_budget_recovery",
                    previous_max_tokens=self.round_max_tokens,
                    next_max_tokens=next_budget,
                    default="Internal reasoning used the output budget; applying the configured recovery policy.",
                ),
                source=self.loop.source,
                stage=self.loop.stage,
                metadata={
                    "trace_kind": "warning",
                    "recovery_kind": "reasoning_budget",
                    "recovery_strategy": policy.strategy,
                    "previous_max_tokens": self.round_max_tokens,
                    "next_max_tokens": next_budget,
                    "reasoning_effort": self.next_round_reasoning_effort
                    or self.pipeline.reasoning_effort,
                    "recovery_attempt": self.state.reasoning_budget_recoveries,
                    "usage": self.pipeline.usage.summary() if self.pipeline.usage is not None else {},
                },
            )
            if (
                is_tool_trunc_r1
                or getattr(result, "aborted_for_budget", False)
                or bool(result.tool_calls)
            ):
                # Protocol-safe R1 rollback: never append truncated assistant(tool_calls),
                # partial reasoning_content, or synthetic role=tool receipts to messages.
                await self.loop._discard_deferred_output(result)
                lang_key = (
                    "zh"
                    if str(getattr(self.context, "language", "en") or "").lower().startswith("zh")
                    else "en"
                )
                prompts = load_local_compact_prompts()
                nudges = prompts.get("r1_checkpoint_nudge") if isinstance(prompts, dict) else {}
                nudge_text = str(
                    (nudges or {}).get(lang_key)
                    or (nudges or {}).get("en")
                    or "Previous step exhausted thinking budget. Proceed immediately with the action or answer."
                )[:400]
                self.loop._append_loop_instruction(self.messages, nudge_text)
                return
        else:
            await self.warning(
                "notices.output_truncated",
                "The model output reached its token limit; asked it to continue.",
            )
        if self.loop._answer_review:
            await self.loop._discard_deferred_output(result)
        else:
            await self.loop._release_deferred_output(result)
        if result.visible_text:
            self.continued.append(result.visible_text)
        if values._has_replayable_assistant_state(result):
            continuation = values._assistant_round_message(result)
            self.messages.append(continuation)
            if self.loop._answer_review:
                self.loop._withheld_answer_messages.append(continuation)
        if result.visible_text:
            instruction = self.pipeline._t(
                "loop.continue_truncated",
                default=(
                    "Your previous response stopped at the token limit. Continue from where it ended "
                    "without repeating it, and complete the user-facing answer."
                ),
            )
        else:
            instruction = self.pipeline._t(
                "loop.continue_truncated_reasoning",
                default=(
                    "Your previous round spent its entire output budget on internal reasoning and hit "
                    "the token limit before writing anything — so there is nothing to continue from, "
                    "and reasoning it through again will end the same way. Act now instead: make the "
                    "tool call, or write the answer with the judgement you already have. Good enough "
                    "is required; optimal is not. Do not redesign or second-guess what you had already settled on."
                ),
            )
        self.loop._append_loop_instruction(self.messages, instruction)

    async def recover_empty(self, *, force: bool) -> None:
        assert self.result is not None
        if not self.result.tool_arguments_complete:
            # A damaged text call without a native ID has no tool group
            # to close. Use the bounded empty-round correction path.
            self.loop._append_loop_instruction(
                self.messages,
                "工具未执行。请用完整的 JSON 对象重新提交参数，没有参数时使用 {}。"
                if str(self.context.language).lower().startswith("zh")
                else "Tool not executed. Re-emit arguments as a complete JSON object, "
                "using {} for no arguments.",
            )
            return
        await self.warning(
            "notices.empty_finish_nudged",
            "The round produced only internal reasoning; asked the model to continue.",
        )
        if values._has_replayable_assistant_state(self.result):
            self.messages.append(values._assistant_round_message(self.result))
        if force:
            instruction = self.pipeline._t(
                "loop.repeat_reasoning_only_nudge",
                default=(
                    "Your previous rounds produced only internal reasoning — no tool call and no "
                    "user-facing answer. Do not reason further. Select the most likely next action and produce it now."
                ),
            )
        else:
            instruction = self.pipeline._t(
                "loop.finish_empty_nudge",
                default=(
                    "Your previous round produced only internal reasoning — no tool call and no "
                    "user-facing answer. Continue now: either call the tools to execute your plan, "
                    "or write the final user-facing answer directly."
                ),
            )
        self.loop._append_loop_instruction(self.messages, instruction)

    async def check_finish(self) -> dict[str, bool]:
        assert self.result is not None
        if self.repeated_reading_lookup and not self.loop._clean(self.result.text):
            self.override = (
                "从已检查的原文中，我无法核实这一点。"
                if str(self.context.language).lower().startswith("zh")
                else "I could not verify this in the passages checked."
            )
            self.override_after_tools = True
            return {"redirect": False, "override": True}
        text = self.loop._clean(self.result.text)
        self.redirect = self.pipeline._capability_finish_instruction(self.context, text)
        if self.redirect:
            self.continued.clear()
            await self.loop._discard_deferred_output(self.result)
            return {"redirect": True, "override": False}
        self.override = self.pipeline._capability_final_text_override(self.context, text)
        return {"redirect": False, "override": self.override is not None}

    async def redirect_finish(self) -> None:
        assert self.result is not None
        if self.result.text:
            self.messages.append(values._assistant_round_message(self.result))
        self.loop._append_loop_instruction(self.messages, self.redirect)

    async def reject_finish(self) -> None:
        self.outcome = await self.loop._reject_capability_finish()
        # The incomplete SDK result describes the last published attempt.
        # The durable turn only adopts a completed result as its final answer.
        attempt = self.result.visible_text if self.redirect and self.result else ""
        self.outcome.final_text = values._join_answer_parts(self.continued, attempt)

    async def finish(self, *, override: bool) -> None:
        result = self.result
        assert result is not None
        if override:
            assert self.override is not None
            if not self.override_after_tools:
                if result.deferred_chunk_metadata is None and result.visible_text:
                    self.continued.append(result.visible_text)
                    self.messages.append(values._assistant_round_message(result))
                    # An additive notice may include the original answer. That
                    # answer is already on screen, so publish only the addition.
                    if result.visible_text in self.override:
                        before, _, after = self.override.partition(result.visible_text)
                        self.override = (before + after).strip()
                        if self.override:
                            self.override = "\n\n" + self.override
                await self.loop._discard_deferred_output(result)
            if not self.context.capability_output.answer_published:
                await self.pipeline._emit_protocol_fallback_final_response(
                    self.stream, self.override
                )
                self.context.capability_output.answer_published = True
            self.outcome = await self.loop._finalize_finish(
                self.override,
                visible_text=self.override,
                continued_answer_parts=self.continued,
                allow_empty=True,
            )
            return
        if self.loop._answer_review:
            result = await self.loop._review_answer(self.messages, result, self.continued)
            self.result = result
            self.continued.clear()
        await self.loop._release_deferred_output(result)
        self.messages.append(values._assistant_round_message(result))
        if not self.loop._answer_review:
            await self.loop._run_post_answer_audit(
                answer_text=values._join_answer_parts(
                    self.continued, self.loop._clean(result.text)
                )
            )
        self.outcome = await self.loop._finalize_finish(
            self.loop._clean(result.text),
            completed=values._answer_complete(result, self.loop._clean(result.text)),
            visible_text=result.visible_text,
            continued_answer_parts=self.continued,
            provider_response_state=values._provider_response_state(
                result.response_output_items, result.reasoning_content, result.thinking_blocks
            ),
        )

    async def dispatch_tools(self) -> dict[str, bool]:
        result = self.result
        assert result is not None
        # A truncated preamble continued into a tool request, not a final answer.
        self.continued.clear()
        if finish_was_truncated(result.finish_reason):
            await self.warning(
                "notices.tool_call_truncated",
                (
                    "The model reached its output token limit while writing a tool call, so the call "
                    "may be incomplete. If this repeats, raise this capability's max tokens or pick "
                    "a model that reasons less."
                ),
            )
        tool_names = tuple(str(call.get("name") or "") for call in result.tool_calls)
        policy = self.pipeline._capability_tool_round_output_policy(
            self.context, self.loop._clean(result.text), tool_names
        )
        discard = policy == "discard" or self.loop._answer_review
        if discard:
            await self.loop._discard_deferred_output(result)
        else:
            await self.loop._release_deferred_output(result)
        assistant = assistant_message_with_tool_calls(
            result.text,
            result.tool_calls,
            reasoning_content=result.reasoning_content or None,
            thinking_blocks=result.thinking_blocks or None,
        )
        provider_state = values._provider_response_state(
            result.response_output_items, result.reasoning_content, result.thinking_blocks
        )
        if provider_state is not None:
            assistant["_provider_response_state"] = provider_state
        self.messages.append(assistant)
        if self.loop._answer_review:
            self.loop._withheld_tool_messages.append(assistant)
        if not (
            finish_allows_tools(result.finish_reason)
            and result.tool_arguments_complete
            and all(complete_tool_arguments(call.get("arguments")) for call in result.tool_calls)
        ):
            # Reject the entire batch, including well-formed siblings. Keep
            # the original IDs so the next request has a closed tool group.
            reason = (
                "output limit truncated the batch. Retry the complete call."
                if finish_was_truncated(result.finish_reason)
                else "response or tool arguments were not complete. Supply a complete JSON object."
            )
            self.dispatch = DispatchOutcome(
                tool_messages=[
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": call["name"],
                        "content": f"Tool not executed: {reason}",
                    }
                    for call in result.tool_calls
                ]
            )
            if not finish_was_truncated(result.finish_reason):
                # A denied or malformed action must not prompt a second attempt.
                self.outcome = values.LoopOutcome(
                    final_text="" if discard else result.visible_text, completed=False
                )
        else:
            tool_t0 = time.perf_counter()
            active = [
                call for i, call in enumerate(result.tool_calls) if i not in self._skipped_lookups
            ]
            self.dispatch = await self.pipeline._dispatch_tool_calls(
                tool_calls=active,
                context=self.context,
                stream=self.stream,
                iteration_index=self.state.tool_steps,
                stage=self.loop.stage,
            )
            if self._skipped_lookups:
                # Keep a closed, ordered group including suppressed siblings.
                for i in sorted(self._skipped_lookups):
                    call = result.tool_calls[i]
                    self.dispatch.tool_messages.insert(i, {
                        "role": "tool", "tool_call_id": call["id"], "name": call["name"],
                        "content": "Lookup not repeated. Use the earlier receipt for this material.",
                    })
            tool_dt_ms = (time.perf_counter() - tool_t0) * 1000.0
            lat = self.context.extension("turn_latency")
            lat.setdefault("schema", "lucern.turn_latency.v1")
            lat["tool_rounds_ms"] = round(
                float(lat.get("tool_rounds_ms") or 0.0) + tool_dt_ms, 2
            )
            lat["tool_calls_count"] = int(lat.get("tool_calls_count") or 0) + len(
                active
            )
            _record_dispatch_evidence(self.context, active, self.dispatch)
        self.state.sources.extend(self.dispatch.sources)
        self.messages.extend(self.dispatch.tool_messages)
        if self.loop._answer_review and self.context.knowledge_bases:
            from deeptutor.services.rag.pipelines.native.source_context import remember_rag_passages

            remember_rag_passages(
                self.loop._rag_tool_references, self.dispatch.tool_messages, self.dispatch.tool_metadata_by_id,
            )
        extend_transient_model_messages(
            self.loop._transient_model_messages, self.dispatch.model_messages
        )
        return {"pause": self.dispatch.pause}

    async def resolve_pause(self) -> bool:
        assert self.dispatch is not None
        resumed = await self.pipeline._await_user_reply_and_resolve(
            context=self.context, stream=self.stream, dispatch=self.dispatch
        )
        if not resumed:
            self.outcome = values.LoopOutcome(final_text="", completed=False)
        return resumed

    def _reading_scope(self) -> tuple[str, int | None]:
        binding = self.context.extension("reading").get("tool_binding") or {}
        meta = self.context.metadata or {}
        material = binding.get("material_id") or meta.get("reading_material_id")
        revision = binding.get("material_revision")
        if revision is None and material == meta.get("reading_material_id"):
            revision = meta.get("reading_material_revision")
        return str(material or ""), revision

    def _remember_lookups(self, calls: list[dict[str, Any]]) -> bool:
        assert self.dispatch is not None
        short = self.context.extension("reading").get("short_lookup")
        current, revision = self._reading_scope()
        newly_complete = False
        for call in calls:
            row = self.dispatch.tool_metadata_by_id.get(call.get("id"))
            if (not row or call.get("name") not in _MATERIAL_LOOKUPS
                    or row.get("render_mode") in {"audio", "video"}):
                continue
            material = str(row.get("material_id") or current)
            observed = row.get("material_revision", revision)
            if (current and material != current) or (revision is not None and revision != observed):
                continue
            lookup = self._reading_lookup
            if not lookup or (lookup.material, lookup.revision) != (material, observed):
                lookup = self._reading_lookup = _ReadingLookup(material, observed)
            lookup.unit_count = _int_page(row.get("unit_count")) or lookup.unit_count
            if not lookup.complete and (
                (short and short == material) or row.get("no_further_page_reads") is True
            ):
                lookup.complete = newly_complete = True
            if call.get("name") == "search_material" and row.get("hits") == []:
                lookup.misses.add(str(_arguments(call).get("query") or "").strip().casefold())
            failed = row.get("page_failures") or {}
            checked = row.get("locators") if not row.get("truncated") else None
            for value in [*(checked or ()), *failed]:
                if page := _int_page(value):
                    lookup.pages.add(page)
        return newly_complete

    async def after_tools(self) -> dict[str, bool]:
        assert self.dispatch is not None
        if self.outcome is not None:
            return {"override": False, "terminate": True}
        # Stop repeated text lookups on this material. Navigation, annotations,
        # explicit external sources and other requested tool actions remain available.
        calls = self.result.tool_calls if self.result else []
        if self._remember_lookups(calls):
            directive = (
                "已获取当前阅读材料的完整/检索结果，请勿再次调用 read_material、search_material 或 material_outline；请直接基于已读文本作答。"
                if str(self.context.language).lower().startswith("zh")
                else "Material lookup for this source is complete. Do not call read_material, search_material, or material_outline again; answer directly from the retrieved passages."
            )
            self.loop._append_loop_instruction(self.messages, directive)
        previous_boundary = self.checkpoint_boundary
        self.checkpoint_boundary = self.loop._fold_context_checkpoint(
            messages=self.messages,
            dispatch=self.dispatch,
            checkpoint_boundary=self.checkpoint_boundary,
        )
        if self.checkpoint_boundary != previous_boundary and self._step_inputs:
            if self._initial_user is not None:
                self.messages[previous_boundary - 1] = self._initial_user
                self._initial_user = None
            self._append_user_inputs(list(self._step_inputs.values()))
        self.override = self.pipeline._capability_final_text_override(self.context, "")
        self.override_after_tools = True
        return {"override": self.override is not None, "terminate": self.dispatch.terminate}

    async def terminate(self) -> None:
        assert self.dispatch is not None
        if self.outcome is not None:
            return
        payload = self.dispatch.terminate_payload or {}
        await self.pipeline._emit_terminator_final_response(self.stream, payload)
        self.outcome = values.LoopOutcome(
            final_text=values._join_answer_parts(self.continued, str(payload.get("content") or "")),
            completed=True,
        )

    async def forced_finish(self, *, reason: str, error: str) -> dict[str, int]:
        before = self.state.rounds
        self.outcome = await self.loop._forced_finish(
            self.messages,
            self.state,
            reason=reason,
            error=error,
            continued_answer_parts=self.continued,
            max_tokens=self.next_round_max_tokens,
        )
        return {"extraRounds": self.state.rounds - before}


async def run_loop_with_host(
    loop: AgentLoop,
    *,
    messages: list[dict[str, Any]],
    state: values.AgentLoopState,
    checkpoint_boundary: int,
    config: dict[str, int],
) -> values.LoopOutcome:
    host = AgentLoopHost(loop, messages, state, checkpoint_boundary)
    from deeptutor.agents.loop.python_scheduler import run_loop

    final_state = await run_loop(host, config)
    host.sync_state(final_state)
    if host.outcome is None:
        raise RuntimeError("Chat scheduler completed without an outcome")
    return host.outcome
