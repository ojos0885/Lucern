"""Select catalog model references without retaining secrets or provider clients."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from enum import StrEnum
from threading import RLock
from time import monotonic
from typing import Callable, Iterable


class Tier(StrEnum):
    LOCAL = "T0_LOCAL"
    FAST = "T1_FAST"
    BALANCED = "T2_BALANCED"
    REASONING = "T3_REASONING"
    VISION = "T4_VISION"
    EMBED = "M_EMBED"
    RERANK = "M_RERANK"
    MEDIA = "M_MEDIA"


class Strategy(StrEnum):
    SINGLE = "single"
    SMART_SAVER = "smart_saver"
    CUSTOM = "custom"
    FREE_FAILOVER = "free_failover"


_TASK_TIERS = {
    Tier.LOCAL: {"session_title", "mastery_goal_name", "subtitle_cleanup", "tag_normalization"},
    Tier.FAST: {
        "chat_starters",
        "chat_ask_hint",
        "mastery_ask_hint",
        "reading_ask_hint",
        "reading_vocabulary",
        "reading_translation",
        "reading_guidance",
        "memory_consolidation",
        "question_tool_summarizer",
        "research_note_summarizer",
        "tutor_guard",
        "explore_context",
        "notebook_analysis",
        "notebook_summary",
        "quiz_format_repair",
        "quiz_content_repair",
        "visualize_analysis",
        "practice_closed_loop_helper",
        "grounded_fast_check",
        "document_tree_plan",
        "query_rewrite",
    },
    Tier.REASONING: {
        "deep_solve",
        "research_outline",
        "research_synthesis",
        "step_verifier",
        "question_blind_solver",
        "visualize",
    },
    Tier.VISION: {
        "vision_ocr",
        "formula_repair",
        "ink_lasso_ai",
        "screenshot_question",
        "figure_view",
        "image_caption_batch",
    },
    Tier.EMBED: {"embedding"},
    Tier.RERANK: {"rerank"},
    Tier.MEDIA: {"stt", "tts", "voice", "imagegen", "videogen", "audio_overview", "media"},
}
_BY_TASK = {task: tier for tier, tasks in _TASK_TIERS.items() for task in tasks}
_TEXT = {Tier.LOCAL, Tier.FAST, Tier.BALANCED, Tier.REASONING, Tier.VISION}


def task_tier(task: str) -> Tier:
    return _BY_TASK.get(task, Tier.BALANCED)


@dataclass(frozen=True)
class ModelReference:
    provider_id: str
    model_id: str
    tier: Tier
    local: bool = False
    supports_vision: bool = False
    linked_provider_id: str | None = None

    @property
    def circuit_id(self):
        return self.linked_provider_id or self.provider_id

    @property
    def key(self):
        return self.provider_id, self.model_id


@dataclass(frozen=True)
class RoutePlan:
    tier: Tier
    attempts: tuple[ModelReference, ...]
    reason: str = ""
    retry_after_seconds: float | None = None


class ModelRouter:
    """Keep successful session choices and transient failures scoped to one account."""

    def __init__(self, clock: Callable[[], float] = monotonic, capacity: int = 1024):
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.clock = clock
        self.capacity = capacity
        self._sticky = OrderedDict()
        self._failures = OrderedDict()
        self._lock = RLock()

    def _remember(self, table, key, value):
        table[key] = value
        table.move_to_end(key)
        while len(table) > self.capacity:
            table.popitem(last=False)

    def plan(
        self,
        *,
        owner: str,
        session_id: str,
        task: str,
        strategy: Strategy,
        primary: ModelReference | None,
        candidates: Iterable[ModelReference],
        override: Tier | None = None,
        budget_level: int = 0,
        interactive: bool = True,
    ) -> RoutePlan:
        tier = override if strategy == Strategy.CUSTOM and override else task_tier(task)
        items = tuple(candidates)
        if primary and primary not in items:
            items += (primary,)
        if tier not in _TEXT:
            items = tuple(ref for ref in items if ref.tier == tier)
        else:
            items = tuple(ref for ref in items if ref.tier in _TEXT)
            if tier == Tier.VISION:
                items = tuple(ref for ref in items if ref.supports_vision)
                if not items:
                    return RoutePlan(tier, (), "vision_required")
        if budget_level >= 3:
            items = tuple(ref for ref in items if ref.local)
            if not items:
                return RoutePlan(tier, (), "budget_exceeded")

        if (
            strategy == Strategy.SINGLE
            and tier in _TEXT
            and budget_level < 2
            and (tier != Tier.VISION or (primary and primary.supports_vision))
        ):
            items = tuple(ref for ref in items if primary and ref.key == primary.key)
        target = tier
        if budget_level >= 2 and tier in {Tier.REASONING, Tier.BALANCED}:
            target = Tier.FAST

        order = {
            Tier.LOCAL: (Tier.LOCAL, Tier.FAST, Tier.BALANCED),
            Tier.FAST: (Tier.FAST, Tier.LOCAL, Tier.BALANCED),
            Tier.BALANCED: (Tier.BALANCED, Tier.FAST, Tier.LOCAL),
            Tier.REASONING: (Tier.REASONING, Tier.BALANCED, Tier.FAST),
            Tier.VISION: (Tier.VISION, Tier.BALANCED, Tier.REASONING),
        }.get(target, (target,))
        priority = {v: i for i, v in enumerate(order)}
        now = self.clock()
        stick_key = owner, session_id, target
        with self._lock:
            sticky = self._sticky.get(stick_key)
            if sticky and sticky[0] <= now:
                del self._sticky[stick_key]
                sticky = None
            available = []
            earliest = None
            for ref in items:
                failure = self._failures.get((owner, ref.circuit_id))
                if failure and failure[1] > now:
                    earliest = failure[1] if earliest is None else min(earliest, failure[1])
                    continue
                available.append(ref)
            if sticky:
                self._sticky.move_to_end(stick_key)
        preferred = sticky[1] if sticky else None
        if strategy == Strategy.FREE_FAILOVER:
            primary_key = primary.key if primary else None
            available.sort(
                key=lambda ref: (
                    0 if ref.key == primary_key else 1,
                    1 if ref.local else 0,
                    0 if ref.key == preferred else 1,
                    priority.get(ref.tier, len(order)),
                )
            )
        else:
            available.sort(
                key=lambda ref: (priority.get(ref.tier, len(order)), ref.key != preferred)
            )
        seen = set()
        unique = []
        for ref in available:
            if ref.key not in seen:
                seen.add(ref.key)
                unique.append(ref)
        reason = "" if unique else ("provider_cooldown" if items else "model_required")
        delay = earliest - now if not unique and earliest is not None else None
        return RoutePlan(target, tuple(unique), reason, delay)

    def health(self, owner):
        """Report only this account's provider identities and remaining cooldown."""
        now = self.clock()
        with self._lock:
            return [
                {
                    "provider_id": provider,
                    "retry_after_seconds": max(0, until - now),
                    "failures": count,
                }
                for (account, provider), (count, until) in self._failures.items()
                if account == owner and until > now
            ]

    def succeeded(self, owner: str, session_id: str, tier: Tier, ref: ModelReference):
        with self._lock:
            self._failures.pop((owner, ref.circuit_id), None)
            if session_id:
                self._remember(
                    self._sticky, (owner, session_id, tier), (self.clock() + 300, ref.key)
                )

    def transient_failure(
        self,
        owner: str,
        provider_id: str,
        *,
        retry_after: float | None = None,
        backoff_schedule: tuple[float, ...] | None = None,
    ):
        """Call only for a transient transport failure, a rate limit, or a 5xx."""
        now = self.clock()
        try:
            retry_after = float(retry_after)
        except (ValueError, TypeError):
            retry_after = None
        with self._lock:
            previous, until = self._failures.get((owner, provider_id), (0, 0))
            count = min(8, previous + 1) if now - until < 300 else 1
            if retry_after is not None:
                base_delay = retry_after
            elif backoff_schedule:
                idx = min(len(backoff_schedule) - 1, max(0, count - 1))
                base_delay = float(backoff_schedule[idx])
            else:
                base_delay = float(2 ** (count - 1))
            delay = min(300.0, max(1.0, base_delay))
            self._remember(self._failures, (owner, provider_id), (count, now + delay))
