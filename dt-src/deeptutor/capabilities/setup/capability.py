"""Attach read-only setup diagnostics to configuration and first-run conversations."""

from __future__ import annotations

from importlib import resources
from typing import Any

from deeptutor.capabilities.protocol import PromptBlock
from deeptutor.capabilities.setup.binding import (
    SETUP_CAPABILITY_NAME,
    cached_gaps,
    mark_intro_shown,
    setup_activation,
)
from deeptutor.capabilities.setup.tools import SETUP_TOOL_NAMES
from deeptutor.core.context import UnifiedContext
from deeptutor.services.prompt.lookup import prompt_text as _prompt_text


class SetupCapability:
    """Inspect settings available to this account."""

    name = SETUP_CAPABILITY_NAME
    owned_tools = SETUP_TOOL_NAMES

    def is_active(self, context: UnifiedContext) -> bool:
        # Intentionally exclude "intro" from automatic loop mounting so Turn-1
        # academic chats never inject volatile setup blocks or inspect_setup
        # tools ahead of Turn-2, preserving provider prompt-cache prefix stability.
        return setup_activation(context) in {"explicit", "intent"}

    def system_block(
        self,
        context: UnifiedContext,
        *,
        language: str,
        prompts: dict[str, Any],
    ) -> PromptBlock | None:
        reason = setup_activation(context)
        if not reason:
            return None
        if reason == "intro":
            # Proactive intro already embeds all detected gaps below; do not
            # inject tool-calling instructions ("Use inspect_setup...") that
            # would lure reasoning models into an extra uncached round-trip on
            # unrelated Turn-1 study questions.
            content = ""
        else:
            override = _prompt_text(prompts, ("setup", "system"))
            content = override or _load_system_prompt(language)

        gaps = cached_gaps(context)
        if gaps:
            lines = "\n".join(f"- {gap.summary} {gap.remedy}".strip() for gap in gaps)
            gaps_section = f"## What this install is currently missing\n{lines}"
        else:
            gaps_section = "## What this install is currently missing\n- Nothing."
        content = f"{content}\n\n{gaps_section}".strip() if content else gaps_section

        if reason == "intro":
            # The user did not raise this subject, so the opening has to earn its
            # place: name the one thing that is missing, offer to fix it, and
            # drop it if they would rather do something else.
            content = (
                f"{content}\n\n## This is the user's first conversation\n"
                "They have not asked about configuration. Answer whatever they "
                "actually said first. Do not call `inspect_setup` or any "
                "configuration tool on this turn. Then, in one or two sentences "
                "at the end, mention the single most important gap above and "
                "explain where they can set it up. Do not list every gap, do not "
                "open with it, and do not raise it again if they move on."
            )
            # Spent only here: an explicit or intent-driven turn must not consume
            # the one proactive offer an unconfigured install gets.
            mark_intro_shown()
        return PromptBlock(SETUP_CAPABILITY_NAME, content)

    def augment_kwargs(
        self,
        tool_name: str,
        kwargs: dict[str, Any],
        context: UnifiedContext,
    ) -> dict[str, Any]:
        # Nothing server-owned to inject: these tools address settings by key
        # and resolve scope from the caller's own identity, so there is no
        # turn-scoped handle the model could otherwise forge.
        _ = (tool_name, context)
        return kwargs

    def pre_loop_seed(self, context: UnifiedContext) -> str:
        _ = context
        return ""


def _load_system_prompt(language: str) -> str:
    lang = "zh" if str(language or "en").lower().startswith("zh") else "en"
    prompt = resources.files(__package__).joinpath("prompts", lang, "system.md")
    return prompt.read_text(encoding="utf-8").strip()


__all__ = ["SetupCapability"]
