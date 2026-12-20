"""Pre-loop KB grounding (#532).

With knowledge bases attached, the pipeline must retrieve passages for the
user's question BEFORE the agent loop starts and inline them into the turn
context the model sees — so KB grounding never depends on the model emitting
a native ``rag`` tool_call. Models without reliable tool calling otherwise
answer from parametric memory with the KB silently unused.

The seed rides in the trailing user message of the loop conversation
(the system prompt stays cache-stable for the whole turn).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.runtime.stream_bus import StreamBus


async def _collect_bus_events(bus: StreamBus) -> tuple[list[StreamEvent], asyncio.Task[Any]]:
    events: list[StreamEvent] = []

    async def _consume() -> None:
        async for event in bus.subscribe():
            events.append(event)

    consumer = asyncio.create_task(_consume())
    await asyncio.sleep(0)
    return events, consumer  # type: ignore[return-value]


def _llm_chunk(*, content: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(content=content, tool_calls=None), finish_reason="stop"
            )
        ]
    )


async def _async_llm_stream(chunks: list[SimpleNamespace]):
    for chunk in chunks:
        yield chunk


class _ScriptedChatClient:
    def __init__(self, scripted: list[list[SimpleNamespace]]) -> None:
        self._script = list(scripted)
        self.call_count = 0
        self.calls: list[dict[str, Any]] = []

        class _Completions:
            def __init__(self, parent: _ScriptedChatClient) -> None:
                self.parent = parent

            async def create(self, **kwargs):
                self.parent.call_count += 1
                self.parent.calls.append({**kwargs, "messages": list(kwargs.get("messages") or [])})
                if not self.parent._script:
                    raise RuntimeError("Scripted client exhausted")
                return _async_llm_stream(self.parent._script.pop(0))

        class _Chat:
            def __init__(self, parent: _ScriptedChatClient) -> None:
                self.completions = _Completions(parent)

        self.chat = _Chat(self)


_PASSAGE = "This textbook targets senior undergraduate and beginning graduate students."


class _SeedRegistry:
    """Registry whose ``rag`` mirrors the real RAGTool result contract:
    passages live in ``ToolResult.metadata`` (the raw rag result dict)."""

    def __init__(self, *, metadata: dict[str, Any] | None = None, raise_exc: bool = False) -> None:
        self.executed: list[dict[str, Any]] = []
        self._metadata = metadata if metadata is not None else {"content": _PASSAGE}
        self._raise = raise_exc

    def deferred_tools(self) -> list[Any]:
        """No provider tools: keeps the turn on this registry (see view.py)."""
        return []

    def build_prompt_text(self, *_args, **_kwargs):
        return "- rag: retrieve from a knowledge base"

    def build_openai_schemas(self, _enabled_tools):
        return [
            {
                "type": "function",
                "function": {
                    "name": "rag",
                    "description": "Retrieve",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "kb_name": {"type": "string"},
                        },
                        "required": ["query", "kb_name"],
                    },
                },
            }
        ]

    async def execute(self, name: str, **kwargs):
        self.executed.append({"name": name, "kwargs": kwargs})
        if self._raise:
            raise RuntimeError("retrieval backend down")
        return ToolResult(
            content=str(self._metadata.get("content") or ""),
            sources=[
                {"type": "rag", "query": kwargs.get("query"), "kb_name": kwargs.get("kb_name")}
            ],
            metadata=self._metadata,
        )


def _make_pipeline(
    monkeypatch: pytest.MonkeyPatch,
    registry: _SeedRegistry,
    client: _ScriptedChatClient,
    *,
    language: str = "en",
) -> AgenticChatPipeline:
    # These tests check the model-visible seed, not tokenizer precision. A
    # fresh offline test HOME must not download tiktoken's BPE vocabulary.
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.count_tokens",
        lambda text: (len(text) + 3) // 4,
    )
    monkeypatch.setattr(
        "deeptutor.agents.loop.pipeline.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai", model="gpt-test", api_key="k", base_url="u", api_version=None
        ),
    )
    pipeline = AgenticChatPipeline(language=language)
    pipeline.registry = registry
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _context: ["rag"])
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    return pipeline


async def _run(pipeline: AgenticChatPipeline, context: UnifiedContext):
    bus = StreamBus()
    events, consumer = await _collect_bus_events(bus)
    await pipeline.run(context, bus)
    await asyncio.sleep(0)
    await bus.close()
    await consumer
    return events


@pytest.mark.asyncio
async def test_run_injects_kb_seed_into_turn_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Senior undergraduates.")], [_llm_chunk(content="Senior undergraduates.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    events = await _run(pipeline, context)

    # Seed retrieval ran once, server-side, with the user's message as query.
    assert [e["name"] for e in registry.executed] == ["rag"]
    kwargs = registry.executed[0]["kwargs"]
    assert kwargs["query"] == "Intended Audience"
    assert kwargs["kb_name"] == "uc_berkeley"

    # Passages landed in the turn context the very first LLM call saw.
    turn_context = client.calls[0]["messages"][-1]["content"]
    assert "[Knowledge Base Context]" in turn_context
    assert "## uc_berkeley" in turn_context
    assert _PASSAGE in turn_context

    result = [e for e in events if e.type == StreamEventType.RESULT][-1]
    assert result.metadata["completed"] is True
    assert result.metadata["response"] == "Senior undergraduates."

    # The seed surfaced in the trace like an in-loop rag call.
    retrieve_events = [
        e
        for e in events
        if e.type == StreamEventType.PROGRESS and e.metadata.get("trace_role") == "retrieve"
    ]
    assert any("Intended Audience" in e.content for e in retrieve_events)


@pytest.mark.asyncio
async def test_first_model_call_receives_verified_physical_page_not_only_body(monkeypatch):
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline as LlamaIndexPipeline

    node = SimpleNamespace(
        node=SimpleNamespace(text="Printed page 326: P(n)=P^n.", node_id="page-chunk",
                             metadata={"document_key": "textbook.pdf", "file_name": "textbook.pdf",
                                       "source_digest": "a" * 64, "source_schema_version": 1,
                                       "page_index": 335, "page_label": "326", "page_status": "searchable"}),
        score=0.9,
    )
    result = LlamaIndexPipeline._nodes_to_result(None, "transition matrix", [node])
    registry = _SeedRegistry(metadata=result)
    client = _ScriptedChatClient([[_llm_chunk(content="The verified PDF physical page is 336.")], [_llm_chunk(content="The verified PDF physical page is 336.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    context = UnifiedContext(session_id="page-context", user_message="transition matrix",
                             knowledge_bases=["selected"], language="en", metadata={"turn_id": "physical-page"})
    await _run(pipeline, context)
    actual_model_context = client.calls[0]["messages"][-1]["content"]
    assert "PDF physical page (1-based): 336" in actual_model_context
    assert "Printed page 326: P(n)=P^n." in actual_model_context
    assert "PDF physical page (1-based): 326" not in actual_model_context


@pytest.mark.asyncio
@pytest.mark.parametrize(("extra", "fallback"), [
    ("", ""), (" Also find the chapter title.", ""), (" Prove the dependent case.", ""),
    ("", " If you cannot find it, just say so."),
    (" Prove the dependent case.", " If you cannot find it, just say so."),
])
async def test_formula_seed_in_the_first_model_request_leaves_requested_lookups_available(monkeypatch, extra, fallback):
    import hashlib
    import json

    from deeptutor.services.rag.pipelines.native.source_context import format_source_context
    from tests.agents.chat.test_agent_loop import _llm_chunk as response
    from tests.services.rag.test_source_context import complete_page_row

    text = "Chi-square additivity for independent X and Y\n\n$$X+Y\\sim\\chi^2_{m+n}\\tag{17}$$"
    row = complete_page_row(9, text)
    row["evidence_window"]["matched_formula"] = {
        "start": 0, "end": len(text), "sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    block = format_source_context(text, row, position=1)

    class Registry(_SeedRegistry):
        async def execute(self, name, **kwargs):
            result = await super().execute(name, **kwargs)
            result.sources = [{"type": "rag", "kb_name": "book", **row}]
            return result

    question = "Where is the formula for the sum of independent chi-square variables?" + extra
    message = question + fallback
    registry = Registry(metadata={"provider": "llamaindex", "sources": [row], "content": block})
    script = []
    if extra:
        script.append([response(tool_calls=[{
            "id": "missing", "name": "rag",
            "arguments": json.dumps({"query": extra.strip(), "kb_name": "book"}),
        }], finish_reason="tool_calls")])
    final = "For independent variables the degrees of freedom add (PDF p. 9, eq. 17)."
    script.extend([[response(content=final, finish_reason="stop")]] * 2)
    client = _ScriptedChatClient(script)
    pipeline = _make_pipeline(monkeypatch, registry, client)
    ctx = UnifiedContext(session_id="formula-test", user_message=message, knowledge_bases=["book"], language="en")
    events = await _run(pipeline, ctx)

    first = client.calls[0]
    seed = first["messages"][-1]
    cue = "also asks about a derivation" if "Prove" in extra else "displayed equation (17) on physical PDF page 9"
    assert seed["role"] == "user" and cue in seed["content"] and block in seed["content"]
    assert not any(msg["role"] == "tool" for msg in first["messages"])
    assert first["tool_choice"] == "auto" and any(t["function"]["name"] == "rag" for t in first["tools"])
    assert ("The learner asks for a direct response" in seed["content"]) == bool(fallback)
    expected_queries = [question.rstrip("?.") if fallback else question]
    if extra:
        expected_queries.append(extra.strip())
    assert [call["kwargs"]["query"] for call in registry.executed] == expected_queries
    assert all(cue not in (event.content or "") for event in events)
    assert [event.metadata["response"] for event in events if event.type == StreamEventType.RESULT] == [final]


@pytest.mark.asyncio
async def test_run_seeds_each_attached_kb(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Done.")], [_llm_chunk(content="Done.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["kb-a", "kb-b"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    await _run(pipeline, context)

    assert sorted(e["kwargs"]["kb_name"] for e in registry.executed) == ["kb-a", "kb-b"]
    turn_context = client.calls[0]["messages"][-1]["content"]
    assert "## kb-a" in turn_context
    assert "## kb-b" in turn_context


@pytest.mark.asyncio
async def test_run_seeds_coexisting_kb_but_not_owned_vault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Issue #650: an Obsidian vault owning the turn must NOT suppress seeding of
    # a co-selected LlamaIndex KB. The vault itself is read via its own tools,
    # so it is excluded from rag seeding.
    def _fake_meta(ref: str):
        if ref == "myvault":
            return {"name": ref, "type": "obsidian", "vault_path": "/tmp/vault"}
        return {"name": ref, "type": None}

    monkeypatch.setattr("deeptutor.multi_user.knowledge_access.resolve_kb_metadata", _fake_meta)
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Done.")], [_llm_chunk(content="Done.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["myvault", "kb-plain"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    await _run(pipeline, context)

    seeded = {e["kwargs"]["kb_name"] for e in registry.executed if e["name"] == "rag"}
    assert seeded == {"kb-plain"}  # vault excluded, LlamaIndex KB seeded
    turn_context = client.calls[0]["messages"][-1]["content"]
    assert "## kb-plain" in turn_context
    assert "## myvault" not in turn_context


@pytest.mark.asyncio
async def test_run_skips_seed_without_kb(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Plain answer.")], [_llm_chunk(content="Plain answer.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=[],
        language="en",
        metadata={"turn_id": "t1"},
    )
    events = await _run(pipeline, context)

    assert registry.executed == []
    first_call_text = "\n".join(
        m["content"] for m in client.calls[0]["messages"] if isinstance(m.get("content"), str)
    )
    assert "[Knowledge Base Context]" not in first_call_text
    result = [e for e in events if e.type == StreamEventType.RESULT][-1]
    assert result.metadata["completed"] is True


@pytest.mark.asyncio
async def test_run_degrades_gracefully_when_seed_retrieval_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A broken retrieval backend must not break the turn — the loop runs
    exactly as before the seed seam existed."""
    registry = _SeedRegistry(raise_exc=True)
    client = _ScriptedChatClient([[_llm_chunk(content="Ungrounded answer.")], [_llm_chunk(content="Ungrounded answer.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    events = await _run(pipeline, context)

    assert len(registry.executed) == 1  # attempted
    first_call_text = "\n".join(
        m["content"] for m in client.calls[0]["messages"] if isinstance(m.get("content"), str)
    )
    assert "[Knowledge Base Context]" not in first_call_text
    result = [e for e in events if e.type == StreamEventType.RESULT][-1]
    assert result.metadata["completed"] is True


@pytest.mark.asyncio
async def test_run_skips_seed_result_that_needs_reindex(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A needs-reindex / error result must not masquerade as KB passages."""
    registry = _SeedRegistry(
        metadata={"content": "This knowledge base has no index.", "needs_reindex": True}
    )
    client = _ScriptedChatClient([[_llm_chunk(content="Done.")], [_llm_chunk(content="Done.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    await _run(pipeline, context)

    first_call_text = "\n".join(
        m["content"] for m in client.calls[0]["messages"] if isinstance(m.get("content"), str)
    )
    assert "[Knowledge Base Context]" not in first_call_text


@pytest.mark.asyncio
async def test_run_clips_oversized_seed_passages(monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.agents.chat.agentic_pipeline import KB_SEED_CHARS_PER_KB

    registry = _SeedRegistry(metadata={"content": "x" * (KB_SEED_CHARS_PER_KB + 500)})
    client = _ScriptedChatClient([[_llm_chunk(content="Done.")], [_llm_chunk(content="Done.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    await _run(pipeline, context)

    turn_context = client.calls[0]["messages"][-1]["content"]
    assert "...[truncated]" in turn_context
    # The block contributes at most the per-KB budget plus the header,
    # section title, truncation marker, and the trailing template line.
    seed_block = turn_context.split("[Knowledge Base Context]", 1)[1]
    assert len(seed_block) < KB_SEED_CHARS_PER_KB + 400


@pytest.mark.parametrize(("question", "expected"), [
    ("请只查这本教材，书中有没有讲过“某个术语”？", "某个术语"),
    ("我想查“磁通变化”。请核对所选的物理教材，有依据才引用。", "磁通变化"),
    ("请核对这本书是否提及‘供给弹性’。", "供给弹性"),
    ('Check the selected textbook for "gas exchange". Cite only if supported.', "gas exchange"),
    ("只查选中的会计教材。资产在什么时候确认？请说明能否找到讲解这一问题的原文。", "资产在什么时候确认"),
    ("仅依据这本书：什么叫独立性？请核实是否有讲解这个概念的原文。", "什么叫独立性"),
    ("Only use the selected textbook. Why does this relation hold? Is there a passage explaining this?", "Why does this relation hold"),
    ("只查教材。怎样计算样本方差？请同时解释两个公式并比较结果。", None),
    ("需要你查教材。资产在什么时候确认？请说明能否找到原文。", None),
    ("只查教材，并把结果存入另一份资料。什么叫独立性？请核实是否有原文。", None),
    ("Only use this book and write notes to the textbook. Why is it so? Is there evidence?", None),
    ("只查这本书。有几种模型？哪一种更好？能否找到支持这两个问题的原文？", None),
    ("只查这本书。什么是独立性？请说明能否找到原文，然后举一个现实例子。", None),
    ("请查教材有没有讲“供给弹性”；如果没有，请用课外知识举例。", None),
    ('Does the book cover "gas exchange"? Please use outside knowledge if it does not.', None),
    ("只查选中的教材。甲与乙的差别是什么？请说明能否找到原文。给教材库里的乙写一条笔记。", None),

    ('Does the textbook discuss "conditional independence"?', "conditional independence"),
    ("请分别回答条件概率是什么，以及书中有没有提到“黑洞蒸发”？", None),
    ("比较“条件概率”和“独立性”。", None),
    ("请解释这条公式“期望等于均值”的条件。", None),
])
def test_seed_preserves_topic_and_compound_questions(question, expected):
    from deeptutor.core.grounding import seed_lookup_query

    assert seed_lookup_query(question) == (expected or question)


@pytest.mark.parametrize(("question", "expected"), [
    ("请只依据本教材，发光光谱的拟合怎样处理时间漂移？若书里找不到，请直接说明。", "发光光谱的拟合怎样处理时间漂移"),
    ("只据本教材，怎样核实登记时点？没有相关原文的话，就直说没找到。", "怎样核实登记时点"),
    ("什么是本书所说的模拟控制？如未查到依据，请如实说明。", "什么是本书所说的模拟控制"),
    ("Only use the selected textbook. How does drift affect this fit? If you can't find it, just say so.", "How does drift affect this fit"),
    ("How does drift affect this fit? If you can't find it, just tell me.", "How does drift affect this fit"),
    ("拟合如何体现漂移？找不到就直说。", "拟合如何体现漂移"),
    ("How does this book handle drift? If it’s not in the book, please say so directly.", "How does this book handle drift"),
    ('Does this textbook compare “A” to “B”? If not, just say so.', 'Does this textbook compare “A” to “B”'),
    ("Is the density continuous? If not, just say so.", None),
    ("教材中的这个分布有均值吗？如果没有，就直接说。", None),
    ("教材如何介绍文件夹？找不到就直接说。", "教材如何介绍文件夹"),
    ("教材《初等运算》如何定义“加法”并证明其性质？若找不到就直接说。", "教材《初等运算》如何定义“加法”并证明其性质"),
    ("只查教材第2至4页，分别解释甲和乙，并查附表。若没有依据，请直接说明。", "只查教材第2至4页，分别解释甲和乙，并查附表"),
    ("教材中的书名《找不到就直说》有什么来历？", None),
    ("请解释这本书中的引语“先检索，若没找到就直说没找到”。", None),
    ("书里讲的反馈是什么？若没有，请在网上帮我找原文。", None),
    ("请只依据本教材，什么是甲？乙如何计算？找不到的那一项请直接说明。", "什么是甲？乙如何计算"),
    ("甲的原文在哪一页？乙的推导呢？未找到教材依据的部分请直接说明。", "甲的原文在哪一页？乙的推导呢"),
    ("Use only the textbook. What is A? Where is B? If you cannot find evidence for one part, just say so.", "What is A? Where is B"),
    ("只依据本教材，若书里找不到，请直接说明。", None),
    ("What does the textbook say? If you can't find a separate theorem about X, just say so.", None),
    ("我把文件放在哪个文件夹了？找不到就直说。", None),
])
def test_brief_book_lookup_keeps_the_requested_relationship(question, expected):
    from deeptutor.core.grounding import brief_book_lookup_query

    assert brief_book_lookup_query(question) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("usable", [False, True])
async def test_partial_lookup_identifies_every_unverified_rag_source(monkeypatch, usable):
    client = _ScriptedChatClient([])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)

    async def search(kb, *args, **kwargs):
        return ("A verified passage.", []) if usable and kb == "available" else None

    monkeypatch.setattr(pipeline, "_seed_search_one_kb", search)
    context = UnifiedContext(user_message='Does the book discuss "thermal motion"?',
                             knowledge_bases=["available", "empty", "offline", "deferred"], language="en")
    seed = await pipeline._retrieve_kb_seed_block(context, StreamBus())
    assert "No verified search result yet" in seed
    assert all(name in seed for name in ("empty", "offline", "deferred"))
    assert ("A verified passage." in seed) is usable
    assert bool(context.extension("kb_lookup").get("term")) is usable


@pytest.mark.asyncio
async def test_completed_miss_is_visible_without_citation_or_inherited_kb(monkeypatch):
    registry = _SeedRegistry(metadata={"evidence_status": "no_match", "sources": [], "content": ""})
    pipeline = _make_pipeline(monkeypatch, registry, _ScriptedChatClient([]))
    monkeypatch.setattr(pipeline, "_coexisting_rag_kbs", lambda ctx: ["a", "b", "c", "chosen"])
    ctx = UnifiedContext(session_id="s", user_message='Does the book mention "symmetry"?', language="en",
                         metadata={"search_scope": {"scope": "selected"}, "explicit_knowledge_bases": []})
    assert await pipeline._retrieve_kb_seed_block(ctx, StreamBus()) == ""
    assert not registry.executed
    ctx.metadata["explicit_knowledge_bases"] = ["chosen"]
    block = await pipeline._retrieve_kb_seed_block(ctx, StreamBus())
    assert "no citable passage" in block and "symmetry" in block
    assert [e["kwargs"]["kb_name"] for e in registry.executed] == ["chosen"]
    assert registry.executed[0]["kwargs"]["query"] == "symmetry"


class _PageSeedRegistry(_SeedRegistry):
    success = True

    async def execute(self, name, **kwargs):
        result = await super().execute(name, **kwargs)
        result.success = self.success
        result.sources = [
            {"type": "rag", "kb_name": kwargs["kb_name"], **row}
            for row in self._metadata.get("sources", [])
        ]
        return result


def _complete_page_seed(pages):
    from deeptutor.services.rag.pipelines.native.source_context import format_source_context
    from tests.services.rag.test_source_context import complete_page_row

    rows = [complete_page_row(page, body) for page, body in pages.items()]
    for row in rows:
        row["evidence_window"]["reference_tokens_with_header"] = len(row["evidence_text"]) // 4 + 100
    return {
        "provider": "llamaindex", "scope": {"page_from": min(pages), "page_to": max(pages)},
        "sources": rows,
        "content": "\n\n".join(
            format_source_context(row["evidence_text"], row, position=i)
            for i, row in enumerate(rows, start=1)
        ),
    }


_SHORT_PAGE = "For the rest of this book, a trial means a random trial. " * 4


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "zh"])
@pytest.mark.parametrize("layout", ["short", "long", "short-preview", "two-pages"])
async def test_verified_complete_page_hint_reaches_first_request(monkeypatch, language, layout):
    # Exercise both the initial request and the blocking review request.
    monkeypatch.setenv("DEEPTUTOR_ANSWER_REVIEW_MODE", "tier2_strict_blocking")
    from deeptutor.agents.loop.pipeline import KB_SEED_CHARS_PER_KB

    pages = {7: _SHORT_PAGE}
    if layout in {"long", "short-preview"}:
        pages = {7: "The indexed paragraph states its assumptions and result. " * 90 + "Last sentence."}
    elif layout == "two-pages":
        # Retrieval order need not be physical-page order.
        pages = {8: "Proof continued from the preceding page. Its conclusion follows here. " * 3, 7: _SHORT_PAGE}
    metadata = _complete_page_seed(pages)
    if layout == "short-preview":
        metadata["content"] = "A brief preview; full verified parents are available in sources."
    assert (len(metadata["content"]) > KB_SEED_CHARS_PER_KB) is (layout == "long")
    scope = {"scope": "section", **metadata["scope"]}
    registry = _PageSeedRegistry(metadata=metadata)
    client = _ScriptedChatClient([[_llm_chunk(content="Draft.")], [_llm_chunk(content="Reviewed.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client, language=language)
    context = UnifiedContext(
        session_id="complete-pages", user_message="Explain the selected text and identify any missing proof steps.",
        knowledge_bases=["book"], language=language, metadata={"search_scope": scope},
    )
    await _run(pipeline, context)

    # Inspect the actual scripted provider request, not a mock of the completeness checker.
    first = client.calls[0]
    seed = first["messages"][-1]["content"]
    note = pipeline._t("knowledge_base_seed.complete_pdf_pages", lo=min(pages), hi=max(pages))
    assert seed.count(note) == 1 and seed.endswith(note)
    assert "...[truncated]" not in seed
    assert all(body in seed for body in pages.values())
    assert [seed.index(pages[page]) for page in sorted(pages)] == sorted(seed.index(body) for body in pages.values())
    assert seed.count("[End evidence ") == len(pages)
    assert f"PDF physical page (1-based): {min(pages)}" in seed
    assert "PDF physical page (1-based): 326" not in seed  # The fixture's printed label differs.
    references = context.extension("kb_lookup")["page_references"]
    assert len(references) == len(pages) and all(block in seed for block in references)
    assert any(tool["function"]["name"] == "rag" for tool in first["tools"])
    assert len(client.calls) == 2  # The existing draft and review, with no added model call.
    assert len(registry.executed) == 1
    assert all(registry.executed[0]["kwargs"][key] == value for key, value in scope.items())


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "missing-page", "duplicate-page", "truncated", "partial-page", "unverified-parent",
    "wrong-extent", "old-evidence-hash", "old-parent-hash", "multiple-documents", "mixed-revisions",
    "unknown-page", "out-of-window", "scope-mismatch", "whole-book", "multiple-kbs",
    "character-budget", "token-budget", "window-token-budget", "too-many-pages", "visual-crop",
    "empty", "no-match", "needs-reindex", "scope-unavailable", "failed-result", "exception",
])
async def test_incomplete_or_unavailable_page_seed_has_no_complete_hint(monkeypatch, case):
    metadata = _complete_page_seed({7: _SHORT_PAGE, 8: "Second indexed physical page. " * 7})
    scope = {"scope": "section", **metadata["scope"]}
    kbs = ["book"]
    row = metadata["sources"][0]
    window = row["evidence_window"]
    if case == "missing-page":
        metadata["sources"].pop()
    elif case == "duplicate-page":
        metadata["sources"][1] = dict(row)
    elif case == "truncated":
        row["evidence_text_truncated"] = True
    elif case == "partial-page":
        window["original_page_complete"] = False
    elif case == "unverified-parent":
        window["parent_text_verified"] = False
    elif case == "wrong-extent":
        window["source_start_char_idx"] = 1
    elif case == "old-evidence-hash":
        row["evidence_sha256"] = "0" * 64
    elif case == "old-parent-hash":
        window["source_text_sha256"] = "0" * 64
    elif case == "multiple-documents":
        row["document_key"] = "another.pdf"
    elif case == "mixed-revisions":
        row["source_digest"] = "b" * 64
    elif case == "unknown-page":
        row.pop("page_index")
    elif case == "out-of-window":
        row["page_index"] = 8
    elif case == "scope-mismatch":
        metadata["scope"] = {"page_from": 6, "page_to": 8}
    elif case == "whole-book":
        scope = {"scope": "book"}
    elif case == "multiple-kbs":
        kbs.append("other-book")
    elif case == "character-budget":
        metadata = _complete_page_seed({7: "A long indexed paragraph. " * 520, 8: "Its ending."})
    elif case in {"token-budget", "window-token-budget"}:
        window["reference_tokens_with_header"] = 6001 if case == "token-budget" else 4097
    elif case == "too-many-pages":
        metadata = _complete_page_seed({page: _SHORT_PAGE for page in range(7, 13)})
        scope = {"scope": "section", **metadata["scope"]}
    elif case == "visual-crop":
        row["visual_asset_id"] = "synthetic-diagram"
    elif case == "empty":
        metadata["content"] = ""
    elif case == "no-match":
        metadata["evidence_status"] = "no_match"
    elif case == "needs-reindex":
        metadata["needs_reindex"] = True
    elif case == "scope-unavailable":
        metadata["error_type"] = "page_scope_unavailable"

    registry = _PageSeedRegistry(metadata=metadata, raise_exc=case == "exception")
    registry.success = case != "failed-result"
    client = _ScriptedChatClient([[_llm_chunk(content="Draft.")], [_llm_chunk(content="Reviewed.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    if case == "window-token-budget":
        pipeline.llm_config.context_window = 16384
    context = UnifiedContext(
        session_id="unverified-pages", user_message="Explain the selected evidence.",
        knowledge_bases=kbs, language="en", metadata={"search_scope": scope},
    )
    await _run(pipeline, context)
    seed = client.calls[0]["messages"][-1]["content"]
    assert "The verified indexed text of the displayed PDF" not in seed
    assert any(tool["function"]["name"] == "rag" for tool in client.calls[0]["tools"])
    if case in {"empty", "no-match", "needs-reindex", "scope-unavailable", "failed-result", "exception"}:
        assert _SHORT_PAGE not in seed
    if case == "no-match":
        assert "no citable passage" in seed and "only this lookup" in seed
        assert "Physical PDF pages 7–8 were searched" in seed
    if case == "scope-unavailable":
        assert "could not be searched" in seed and "no citable passage" not in seed
    if case == "character-budget":
        assert "...[truncated]" in seed


@pytest.mark.asyncio
@pytest.mark.parametrize("next_result", ["new-page", "new-revision", "no-match", "failed", "no-kb"])
async def test_complete_page_hint_and_anchors_are_current_turn_only(monkeypatch, next_result):
    # Exercise both the initial request and the blocking review request.
    monkeypatch.setenv("DEEPTUTOR_ANSWER_REVIEW_MODE", "tier2_strict_blocking")
    from copy import deepcopy

    registry = _PageSeedRegistry(metadata=_complete_page_seed({7: _SHORT_PAGE}))
    client = _ScriptedChatClient([[_llm_chunk(content="Scripted answer.")] for _ in range(4)])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    first = UnifiedContext(
        session_id="same-session", user_message="Explain this page.", knowledge_bases=["book"], language="en",
        metadata={"search_scope": {"scope": "section", "page_from": 7, "page_to": 7}},
    )
    await _run(pipeline, first)
    assert "The verified indexed text" in client.calls[0]["messages"][-1]["content"]
    old_anchors = first.extension("kb_lookup")["page_references"]
    assert old_anchors
    page = 7 if next_result == "new-revision" else 8
    new_body = "The newly selected source has different evidence and assumptions. " * 4
    registry._metadata = _complete_page_seed({page: new_body})
    if next_result == "new-revision":
        registry._metadata["sources"][0]["source_digest"] = "b" * 64
    if next_result == "no-match":
        registry._metadata["evidence_status"] = "no_match"
    registry.success = next_result != "failed"
    following = UnifiedContext(
        session_id=first.session_id, user_message="Now use the current selection.",
        knowledge_bases=[] if next_result == "no-kb" else ["book"], language="en",
        metadata={"search_scope": {"scope": "section", "page_from": page, "page_to": page}},
        extension_state={"kb_lookup": deepcopy(first.extension("kb_lookup"))},
    )
    following.runtime.model_history = first.runtime.model_turn["messages"]
    following.runtime.previous_model_turn = first.runtime.model_turn
    await _run(pipeline, following)
    # Old evidence may remain in history; it must not become the new seed or its anchors.
    current_seed = client.calls[2]["messages"][-1]["content"]
    assert _SHORT_PAGE not in current_seed
    complete = next_result in {"new-page", "new-revision"}
    assert ("The verified indexed text" in current_seed) is complete
    assert (new_body in current_seed) is complete
    current_anchors = following.extension("kb_lookup").get("page_references", {})
    assert not set(old_anchors).intersection(current_anchors)
    assert bool(current_anchors) is complete


@pytest.mark.asyncio
async def test_complete_indexed_text_does_not_block_an_original_page_tool_call(monkeypatch):
    import json

    from tests.agents.chat.test_agent_loop import _llm_chunk as response

    class Registry(_PageSeedRegistry):
        async def execute(self, name, **kwargs):
            if self.executed:
                self.executed.append({"name": name, "kwargs": kwargs})
                return ToolResult(content="Scripted additional source result.")
            return await super().execute(name, **kwargs)

    body = "The proof continues from the preceding page. This paragraph ends the argument; consult the original diagram for its labels. " * 2
    registry = Registry(metadata=_complete_page_seed({8: body}))
    args = {"query": "Inspect the diagram on the selected page", "kb_name": "book",
            "scope": "section", "page_from": 8, "page_to": 8, "page": 8, "presentation": "inspect"}
    client = _ScriptedChatClient([
        [response(tool_calls=[{"id": "inspect-original", "name": "rag", "arguments": json.dumps(args)}], finish_reason="tool_calls")],
        [_llm_chunk(content="The beginning is outside the selected page.")],
        [_llm_chunk(content="Reviewed answer.")],
    ])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    context = UnifiedContext(
        session_id="original-needed", user_message="Use only this page; inspect the diagram and explain the visible proof.",
        knowledge_bases=["book"], language="en",
        metadata={"search_scope": {"scope": "section", "page_from": 8, "page_to": 8}},
    )
    await _run(pipeline, context)
    seed = client.calls[0]["messages"][-1]["content"]
    assert body in seed and "The verified indexed text" in seed
    assert "Use the appropriate tool for requested images" in seed
    assert len(registry.executed) == 2
    actual_args = registry.executed[1]["kwargs"]
    assert all(actual_args[key] == value for key, value in args.items())
    assert actual_args["_turn_scope_kind"] == "section" and actual_args["_turn_page_window"] == (8, 8)
    assert any(message.get("tool_call_id") == "inspect-original" for message in client.calls[1]["messages"])


@pytest.mark.asyncio
async def test_new_turn_cannot_reuse_page_text_from_a_previous_scope(monkeypatch):
    context = UnifiedContext(session_id="resume", user_message="Follow up", knowledge_bases=[])
    context.extension("kb_lookup")["page_references"] = {"old passage": "old reference"}
    pipe = _make_pipeline(monkeypatch, _SeedRegistry(), _ScriptedChatClient([]))
    assert await pipe._retrieve_kb_seed_block(context, StreamBus()) == ""
    assert "page_references" not in context.extension("kb_lookup")


@pytest.mark.asyncio
async def test_failed_page_scope_is_not_seeded_as_a_negative_search(monkeypatch):
    registry = _SeedRegistry(metadata={
        "error_type": "invalid_page_scope", "answer": "Start at physical page 1.",
    })
    pipeline = _make_pipeline(monkeypatch, registry, _ScriptedChatClient([]))
    context = UnifiedContext(
        session_id="scope", user_message="Explain the result", knowledge_bases=["one"],
        metadata={"search_scope": {"scope": "section", "page_from": 1, "page_to": 2}},
    )
    block = await pipeline._retrieve_kb_seed_block(context, StreamBus())
    assert "could not be searched" in block and "no citable passage" not in block
    assert "Start at physical page 1." in block


class _SeedPolicyCapability:
    """A loop capability that only has an opinion on the KB seed."""

    name = "seed_policy"

    def __init__(self, skip: bool | None = None, raise_exc: bool = False) -> None:
        self._skip = skip
        self._raise = raise_exc

    def skip_kb_seed(self, _context: UnifiedContext) -> bool:
        if self._raise:
            raise RuntimeError("hook broke")
        return bool(self._skip)


@pytest.mark.asyncio
async def test_capability_can_skip_the_kb_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A quiz pick like "A" is not a query (#1624): the capability says so."""
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Correct.")], [_llm_chunk(content="Correct.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    monkeypatch.setattr(
        pipeline, "_active_loop_capabilities", lambda _ctx: (_SeedPolicyCapability(skip=True),)
    )

    context = UnifiedContext(
        session_id="s1",
        user_message="A",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    seed = await pipeline._retrieve_kb_seed_block(context, StreamBus())

    assert seed == ""
    assert registry.executed == []


@pytest.mark.asyncio
async def test_kb_seed_still_runs_when_the_hook_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = _SeedRegistry()
    client = _ScriptedChatClient([[_llm_chunk(content="Done.")], [_llm_chunk(content="Done.")]])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    monkeypatch.setattr(
        pipeline,
        "_active_loop_capabilities",
        lambda _ctx: (_SeedPolicyCapability(raise_exc=True), _SeedPolicyCapability(skip=False)),
    )

    context = UnifiedContext(
        session_id="s1",
        user_message="Intended Audience",
        knowledge_bases=["uc_berkeley"],
        language="en",
        metadata={"turn_id": "t1"},
    )
    seed = await pipeline._retrieve_kb_seed_block(context, StreamBus())

    assert "[Knowledge Base Context]" in seed
    assert [e["kwargs"]["query"] for e in registry.executed] == ["Intended Audience"]
