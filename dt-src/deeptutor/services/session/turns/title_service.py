"""Generated behavior slice of the unified turn runtime."""

from __future__ import annotations

import asyncio
from functools import cached_property
import logging
import re
from typing import TYPE_CHECKING, Any

from deeptutor.core.stream import StreamEvent, StreamEventType

from .._turn_runtime_shared import (
    _clip_generated_title,
    _clip_text,
    _looks_like_error_payload,
    _sanitize_session_title,
    _TurnExecution,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from deeptutor.services.session.protocol import SessionStoreProtocol


_HEURISTIC_FILLER_PREFIX_RE = re.compile(
    r"^(?:"
    r"请问一下|请问|请教一下|请教|麻烦帮我|麻烦|请帮我|帮我|帮忙|"
    r"我想问一下|我想问|我想知道|我想了解|我想|你能帮我|能帮我|可以帮我|"
    r"怎么理解|如何理解|能告诉我|能否告诉我|您好|你好|"
    r"could\s+you\s+please|can\s+you\s+please|could\s+you|can\s+you|"
    r"please|help\s+me(?:\s+to)?|i\s+want\s+to\s+ask|i(?:'d|\s+would)\s+like\s+to\s+know|"
    r"how\s+(?:to|do\s+i)\s+understand|explain(?:\s+to\s+me)?|tell\s+me"
    r")[\s,，:：、]*",
    re.IGNORECASE,
)


def _heuristic_session_title(first_user: str) -> str:
    """Build a clean, concise fallback title from the first user message."""
    text = re.sub(r"\s+", " ", str(first_user or "")).strip()
    if not text:
        return ""
    for _ in range(4):
        stripped = _HEURISTIC_FILLER_PREFIX_RE.sub("", text).strip(" \t,，:：、?？!！")
        if len(stripped) >= 2 and stripped != text:
            text = stripped
        else:
            break
    text = _sanitize_session_title(text) or text
    text = text.strip(" \t,，:：、?？!！。.")
    if not text:
        return ""
    return _clip_generated_title(text, 50)


class SessionTitleService:
    if TYPE_CHECKING:
        store: SessionStoreProtocol

        async def _publish_live_event(
            self,
            execution: _TurnExecution,
            event: StreamEvent,
        ) -> dict[str, Any]: ...

    @cached_property
    def _titles_in_progress(self) -> set[str]:
        # Each runtime belongs to one store/account/workspace. Only active calls are kept.
        return set()

    async def _maybe_generate_session_title(
        self,
        *,
        execution: _TurnExecution,
        session_id: str,
        ui_language: str,
        allow_llm: bool = True,
    ) -> None:
        if not session_id or session_id in self._titles_in_progress:
            return
        self._titles_in_progress.add(session_id)
        try:
            await self._generate_session_title(
                execution, session_id, ui_language, allow_llm=allow_llm
            )
        finally:
            self._titles_in_progress.discard(session_id)

    async def _generate_session_title(
        self,
        execution: _TurnExecution,
        session_id: str,
        ui_language: str,
        *,
        allow_llm: bool = True,
    ) -> None:
        """Generate a short LLM-written title for a freshly-named session.

        Runs only when the session still carries the ``New conversation``
        sentinel — once a user manually renames the chat (or this method
        has already filled in a title), it short-circuits. Runs on the task
        model when one is configured, and otherwise on the LLM scope already
        active on the calling task, which is the user's currently selected
        model.
        """
        session = await self.store.get_session(session_id)
        if not session or session.get("is_deleted"):
            return
        current_title = str(session.get("title") or "").strip()
        if current_title and current_title != "New conversation":
            return

        messages = await self.store.get_messages(session_id)
        first_user = ""
        first_assistant = ""
        for m in messages:
            role = str(m.get("role") or "")
            content = str(m.get("content") or "").strip()
            if not content:
                continue
            if role == "user" and not first_user:
                first_user = content
            elif role == "assistant" and not first_assistant:
                first_assistant = content
            if first_user and first_assistant:
                break
        if not first_user or not first_assistant:
            return

        title = ""
        if allow_llm:
            try:
                from deeptutor.services.llm import stream as llm_stream

                zh = str(ui_language or "").lower().startswith("zh")
                if zh:
                    sys_prompt = (
                        "你需要为一段对话生成一个简洁的标题。"
                        "直接输出标题文本，不要引号、不要 Markdown 格式、"
                        '不要末尾标点、不要 "标题：" 这类前缀。'
                        "标题控制在 4-10 个汉字以内。"
                    )
                    user_prompt = (
                        "请基于以下对话生成标题：\n\n"
                        f"[用户]\n{_clip_text(first_user, 800)}\n\n"
                        f"[助手]\n{_clip_text(first_assistant, 1500)}"
                    )
                else:
                    sys_prompt = (
                        "You generate a concise, descriptive title for a "
                        "conversation. Output only the title as plain text "
                        "— no quotes, no markdown, no trailing punctuation, "
                        'no "Title:" prefix. Keep it 4-8 words.'
                    )
                    user_prompt = (
                        "Generate a title for this conversation:\n\n"
                        f"[User]\n{_clip_text(first_user, 800)}\n\n"
                        f"[Assistant]\n{_clip_text(first_assistant, 1500)}"
                    )

                async def _collect_title() -> str:
                    buf: list[str] = []
                    async for c in llm_stream(
                        prompt=user_prompt,
                        system_prompt=sys_prompt,
                        temperature=0.3,
                        max_tokens=256,
                        reasoning_effort="none",
                    ):
                        buf.append(c)
                    return "".join(buf)

                from deeptutor.services.llm.attribution import call_attribution_scope
                from deeptutor.services.llm.metrics import TurnUsage, current_usage
                from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope

                # DONE has already frozen the answer's usage summary. A separate
                # collector retains the real owning turn in the ledger without
                # mutating that already-published summary. wait_for copies scope.
                usage_token = current_usage.set(
                    TurnUsage(
                        session_id=session_id, turn_id=execution.turn_id, source="session_title"
                    )
                )
                try:
                    with (
                        task_llm_scope(TaskKind.SESSION_TITLE),
                        call_attribution_scope(
                            operation_id=execution.turn_id,
                            prompt_version="session-title-v1",
                        ),
                    ):
                        raw_title = await asyncio.wait_for(_collect_title(), timeout=20.0)
                finally:
                    current_usage.reset(usage_token)
                if _looks_like_error_payload(raw_title):
                    logger.debug("Title model streamed an error payload — falling back")
                    raw_title = ""
                title = _sanitize_session_title(raw_title)
            except asyncio.TimeoutError:
                logger.debug("Title LLM call timed out — falling back")
            except Exception:
                logger.debug("Title LLM call failed", exc_info=True)

        if not title:
            mastery_path_id = str(
                (session.get("metadata") or {}).get("mastery_path_id") or ""
            ).strip()
            if mastery_path_id:
                try:
                    from deeptutor.learning import policy as learning_policy
                    from deeptutor.learning.storage import LearningStore

                    progress = await asyncio.to_thread(LearningStore().load, mastery_path_id)
                    if progress is not None:
                        topic_name = learning_policy.path_display_name(progress).strip()
                        nxt = learning_policy.next_objective(progress)
                        obj_name = str(nxt.knowledge_point_name or nxt.module_name or "").strip()
                        if topic_name and obj_name:
                            title = _clip_generated_title(f"{topic_name} · {obj_name}")
                        elif topic_name or obj_name:
                            title = _clip_generated_title(topic_name or obj_name)
                except Exception:
                    pass
        if not title:
            # Fallback: clean and truncate the first user message so the sidebar
            # doesn't sit on "New conversation" indefinitely when the
            # title model errors out.
            title = _heuristic_session_title(first_user)

        if not title:
            return

        try:
            stored = await self.store.update_session_title(session_id, title, only_if_untitled=True)
            if not stored:
                return
        except Exception:
            # Not debug: the conversation keeps its placeholder title forever
            # and nothing else reports it. A silent failure here is how the
            # sidebar ends up permanently wrong.
            logger.warning(
                "Could not store generated title for session %s", session_id, exc_info=True
            )
            return

        await self._publish_live_event(
            execution,
            StreamEvent(
                type=StreamEventType.SESSION_META,
                source="turn_runtime",
                stage="title",
                content=title,
                metadata={"title": title, "session_id": session_id},
            ),
        )
