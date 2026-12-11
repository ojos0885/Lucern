"""Agentic chat capability."""

from __future__ import annotations

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.capability_protocol import TurnCapability
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.bootstrap.builtin_capabilities import builtin_capability_manifest
from deeptutor.runtime.stream_bus import StreamBus


class ChatCapability(TurnCapability):
    manifest = builtin_capability_manifest("chat")

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        meta = context.metadata or {}
        raw_temp = meta.get("temperature_override")
        temp_override: float | None = None
        if raw_temp is not None:
            try:
                temp_override = float(raw_temp)
            except (TypeError, ValueError):
                temp_override = None
        raw_effort = meta.get("reasoning_effort_override")
        effort_override = str(raw_effort).strip() if isinstance(raw_effort, str) and raw_effort.strip() else None
        pipeline = AgenticChatPipeline(
            language=context.language,
            temperature=temp_override,
            omit_temperature=bool(meta.get("omit_temperature")),
            reasoning_effort=effort_override,
        )
        await pipeline.run(context, stream)
