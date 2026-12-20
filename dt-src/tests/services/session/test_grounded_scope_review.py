"""Replay executor-built source constraints through the first call and review.

The provider is scripted. These tests inspect requests, evidence and publication,
and make no claim about a model's ability to judge the supplied text.
"""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from xml.etree import ElementTree

import httpx
from openai import AsyncOpenAI
import pytest

from deeptutor.core.source_context import SourceContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.services.llm.metrics import instrument_client
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from deeptutor.services.path_service import PathService
from deeptutor.services.rag.pipelines.native.source_context import format_source_context
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from tests.agents.chat.test_grounded_answer_review import run as run_chat
from tests.agents.chat.test_kb_seed_context import _make_pipeline, _SeedRegistry
from tests.services.session.test_capability_routing import _configure_runtime

_CASES = [
    pytest.param(
        {
            "zh": "按所选页，作者对后文的试验一词作了什么约定？",
            "en": "What convention does the selected page give for the word trial later in the book?",
        },
        {"scope": "section", "page_from": 6, "page_to": 6},
        {6: "From here on, the word trial in this book means a random trial."},
        "The author's convention applies from this point onward.",
        id="one-page-explicit-book-convention",
    ),
    pytest.param(
        {
            "zh": "只看选定页，解释这里的完整证明。",
            "en": "Explain the complete proof using only the selected page.",
        },
        {"scope": "section", "page_from": 8, "page_to": 8},
        {8: "Proof continued from the preceding page. Substituting (2) into (3) completes the argument."},
        "The visible paragraph finishes the proof. Its beginning is outside the selected page.",
        id="one-page-missing-proof-start",
    ),
    pytest.param(
        {
            "zh": "按这两页从开始到结尾解释证明。",
            "en": "Explain the proof from beginning to end using these two pages.",
        },
        {"scope": "section", "page_from": 7, "page_to": 8},
        {
            7: "For positive a and b, (a-b)^2 >= 0 implies a^2+b^2 >= 2ab. The final step follows.",
            8: "Divide both sides by ab > 0 to obtain a/b+b/a >= 2. This completes the proof.",
        },
        "Expanding the square and dividing by the positive product gives the inequality.",
        id="multiple-pages-visible-proof",
    ),
    pytest.param(
        {
            "zh": "只据这本书，两个量的方差何时可以相加？没有说明独立还能直接套式吗？另外请查表中的95%分位数。",
            "en": "Use only this book. When can the variances be added, and can the formula be applied without independence? Also find the table's 95th percentile.",
        },
        {"scope": "book"},
        {
            3: "If X and Y are independent, Var(X+Y)=Var(X)+Var(Y).",
            4: "Synthetic exercise table. P(W>w)=alpha. The alpha=0.05 column gives w=7.4.",
        },
        "The formula assumes independence. For cumulative probability 0.95, use the upper-tail 0.05 column.",
        id="source-only-compound-question",
    ),
    pytest.param(
        {
            "zh": "先仅据教材解释这个不等式，然后另给一个你自拟的数值例子，注明是自拟的。",
            "en": "First explain this inequality using only the book, then give a numerical example of your own and label it as such.",
        },
        {"scope": "book"},
        {3: "For positive a and b, a/b+b/a >= 2."},
        "The inequality holds for positive inputs. Original example: a=1 and b=2 give 2.5 >= 2.",
        id="explicitly-requested-original-example",
    ),
]


async def _executor_requests(
    monkeypatch, tmp_path, language, question, scope, pages, draft,
    *, tool_args=None, tool_passage=None,
):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ROOT", str(tmp_path))
    paths = PathService(workspace_root=tmp_path / "data")
    monkeypatch.setattr(PathService, "_instance", paths)
    paths.ensure_all_directories()
    _configure_runtime(monkeypatch, {"global_enabled": False}, tmp_path)

    passages = []
    for position, (page, body) in enumerate(pages.items(), start=1):
        source = {
            "document_key": "scope-fixture.pdf", "source_digest": "b" * 64, "source_schema_version": 1,
            "page_index": page - 1, "page_status": "searchable",
        }
        passages.append(format_source_context(body, source, position=position))
    class Registry(_SeedRegistry):
        async def execute(self, name, **kwargs):
            if tool_args is not None and self.executed:
                self.executed.append({"name": name, "kwargs": kwargs})
                return ToolResult(content=tool_passage, metadata={"content": tool_passage})
            return await super().execute(name, **kwargs)

    registry = Registry(metadata={"content": "\n\n".join(passages)})
    replies = []
    if tool_args is not None:
        replies.append(
            (
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "needed-page",
                            "type": "function",
                            "function": {"name": "rag", "arguments": json.dumps(tool_args)},
                        }
                    ]
                },
                "tool_calls",
            )
        )
    replies.extend(
        [({"content": draft}, "stop"), ({"content": "Scripted reviewed answer."}, "stop")]
    )
    calls = []

    async def serve(request):
        calls.append(json.loads(request.content))
        delta, finish = replies.pop(0)
        chunk = {
            "id": "chatcmpl-fixture",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "gpt-test",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
        )

    client = instrument_client(
        AsyncOpenAI(
            api_key="fixture",
            base_url="https://model.example/v1",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(serve)),
        )
    )
    pipeline = _make_pipeline(monkeypatch, registry, client, language=language)
    sidebar = []

    class PipelineOrchestrator:
        async def handle(self, context):
            sidebar.append(
                "[Runtime context: sidebar_tutor_context]\n" + context.sidebar_context.strip()
            )
            assert context.user_message == question
            assert context.metadata["search_scope"] == scope
            context.metadata["strict_answer_review"] = True
            for event in await run_chat(pipeline, context):
                yield event

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", PipelineOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "scope.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())
    session, turn = await runtime.start_turn({
        "type": "start_turn", "content": question, "capability": "chat",
        "tools": ["rag"], "knowledge_bases": ["book"], "language": language,
        "search_scope": scope,
        "pedagogy_turn": {"feynman_action": "skip_direct"},
    })
    events = [event async for event in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert not [event for event in events if event["type"] == "error"]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"
    saved = await runtime.store.get_messages(session["id"])
    await client.close()
    assert len(sidebar) == 1
    return SimpleNamespace(
        calls=calls,
        registry=registry,
        pipeline=pipeline,
        passages=passages,
        saved=saved,
        sidebar=sidebar[0],
    )


def _grounding_rules(request, result):
    """Check both the standing rules and the executor-authored scope on the wire."""
    messages = request["messages"]
    assert messages[0]["role"] == "system"
    system = messages[0]["content"]
    assert "page_from=" not in system and "page_to=" not in system
    # Answer bands belong to material-backed turns. Pinning them to
    # the cached system prefix also imposed them on unrelated questions.
    assert "[推导]" not in system and "[补充]" not in system
    scoped = [
        m["content"]
        for m in messages
        if m["role"] == "user"
        and m["content"].startswith("[Runtime context: sidebar_tutor_context]\n")
    ]
    assert scoped == [result.sidebar]
    assert all(tag in scoped[0] for tag in ("[原文]", "[推导]", "[补充]"))
    assert "同时出现三种内容" in scoped[0] or "mixes three kinds of content" in scoped[0]
    return scoped[0]


@pytest.mark.asyncio
async def test_changing_the_selected_page_keeps_the_first_system_message(monkeypatch, tmp_path):
    first_messages = []
    for page in (6, 8):
        question = "Give the convention on the selected page."
        scope = {"scope": "section", "page_from": page, "page_to": page}
        result = await _executor_requests(
            monkeypatch,
            tmp_path,
            "en",
            question,
            scope,
            {page: f"Convention on page {page}."},
            "Draft.",
        )
        for request in result.calls:
            assert f"page_from={page}, page_to={page}" in _grounding_rules(request, result)
            first_messages.append(request["messages"][0])
    assert len(first_messages) == 4
    # Review removes the execution catalog. Each stage keeps its own standing
    # prefix across both page selections.
    assert first_messages[0]["content"].splitlines() == first_messages[2]["content"].splitlines()
    assert first_messages[0] == first_messages[2]
    assert first_messages[1] == first_messages[3]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("questions,scope,pages,draft", _CASES)
async def test_executor_scope_and_source_rules_reach_first_call_and_review(
    monkeypatch, tmp_path, language, questions, scope, pages, draft,
):
    result = await _executor_requests(
        monkeypatch, tmp_path, language, questions[language], scope, pages, draft,
    )
    calls, registry, passages = result.calls, result.registry, result.passages
    assert len(calls) == 2
    assert [call["name"] for call in registry.executed] == ["rag"]
    assert all(registry.executed[0]["kwargs"].get(key) == value for key, value in scope.items())
    assert any(tool["function"]["name"] == "rag" for tool in calls[0]["tools"])
    assert calls[-1].get("tools") == calls[0].get("tools")
    assert calls[-1].get("tool_choice") == "none"
    assert compare_requests(
        fingerprint_request(calls[0]["messages"], calls[0].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(calls[-1]["messages"], calls[-1].get("tools"), {"model": "gpt-test"}),
    )["first_change"] == "append"

    for request in calls:
        rules = _grounding_rules(request, result)
        assert "[原文]" in rules and "[推导]" in rules and "[补充]" in rules
        assert "单页推测" not in rules
        assert "这份材料可能没有页眉" not in rules
        if scope["scope"] == "section":
            assert f"page_from={scope['page_from']}, page_to={scope['page_to']}" in rules
            assert "按实际可见正文判断依据是否充分" in rules
            assert "仅当前小节（" not in rules
        user_text = "\n".join(message["content"] for message in request["messages"] if message["role"] == "user")
        assert questions[language] in user_text
        assert all(passage in user_text for passage in passages)

    review = calls[-1]["messages"]
    assert review[-2]["content"] == draft
    rules = {
        "zh": ("每个子问", "必要数学变形、计算和查表解释", "用户明确请求"),
        "en": ("every part of the question", "algebraic transformations, calculations and table-reading", "explicitly requested"),
    }
    assert all(rule in review[-1]["content"] for rule in rules[language])
    assert [message["content"] for message in result.saved if message["role"] == "assistant"] == [
        "Scripted reviewed answer."
    ]


_FOCUS_CASES = [
    pytest.param(
        {
            "zh": "只看这页，式(E)的证明在本页吗？完整表达式也在这里吗？只说明位置，不补写证明。",
            "en": "Using only this page, is the proof of (E) here, and is its full expression displayed here? Report location only; do not reconstruct the proof.",
        },
        "By Lemma L, T has distribution D, hence its density is as in (E). The full expression (E) is displayed on the preceding page.",
        True, id="proof-location",
    ),
    pytest.param(
        {
            "zh": "请解释这里的完整证明与使用的假设。",
            "en": "Explain this proof and the assumptions used.",
        },
        "For positive a,b, expanding (a-b)^2 >= 0 gives a^2+b^2 >= 2ab; division by ab > 0 gives a/b+b/a >= 2.",
        True, id="requested-proof",
    ),
    pytest.param(
        {
            "zh": "资料只给定理A⇒B，题设没有说明A。可以直接套用吗？",
            "en": "The theorem gives A implies B, but A is not specified. Can it be applied directly?",
        },
        "Theorem: if A holds, B follows. The problem states no fact about whether A holds.",
        True, id="unknown-premise",
    ),
    pytest.param(
        {
            "zh": "定理只给A⇒B，题设明确非A。还能应用吗？B一定为假吗？",
            "en": "The theorem gives only A implies B; not-A is established. Can the rule apply, and must B be false?",
        },
        "If A holds, B follows. The problem explicitly establishes not-A. No reverse implication is given.",
        True, id="false-premise",
    ),
    pytest.param(
        {
            "zh": "定理给A⇒B，题设已确认A。能据此得到B吗？",
            "en": "The theorem gives A implies B and A is established. Does B follow by this rule?",
        },
        "If A holds, B follows. The current problem establishes A.",
        True, id="true-premise",
    ),
    pytest.param(
        {
            "zh": "这条定理明确A当且仅当B；A是必要条件还是充分条件？",
            "en": "This theorem explicitly proves A if and only if B. Is A necessary, sufficient, or both?",
        },
        "The source proves both A implies B and B implies A, and states A if and only if B.",
        True, id="explicit-equivalence",
    ),
    pytest.param(
        {
            "zh": "只据这一页解释条件概率定义，再给一个明确标注的自拟公平骰子例子。",
            "en": "Use this page for the conditional probability definition, then give a clearly labeled fair-die example of your own.",
        },
        "P(B|A)=P(A intersection B)/P(A), for P(A)>0. The book's example tosses one fair coin twice.",
        False, id="requested-original-example",
    ),
    pytest.param(
        {
            "zh": "解释这个定义，同时说明教材原例，再给一个明确标注的自拟例子。",
            "en": "Explain this definition and the textbook's example, then give a clearly labeled example of your own.",
        },
        "P(B|A)=P(A intersection B)/P(A), for P(A)>0. The textbook tosses one coin twice, not two coins once.",
        False, id="both-requested-examples",
    ),
    pytest.param(
        {
            "zh": "请校对这段定义的错字，不补证明或新结论。",
            "en": "Please proofread this definition from Proof Patterns; fix typos without adding a proof or new conclusions.",
        },
        "Definition: a positive integer is divisible by 2 exactly when it is even.",
        True, id="proofreading-only",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("questions,evidence,theorem_hint", _FOCUS_CASES)
async def test_answer_focus_rules_reach_first_request_and_single_review(
    monkeypatch, tmp_path, language, questions, evidence, theorem_hint,
):
    draft = "Only if A, B. A is unknown but false. A later qualifier cannot repair this earlier claim."
    result = await _executor_requests(
        monkeypatch, tmp_path, language, questions[language],
        {"scope": "section", "page_from": 8, "page_to": 8}, {8: evidence}, draft,
    )
    calls = result.calls
    assert len(calls) == 2 and len(result.registry.executed) == 1
    assert any(t["function"]["name"] == "rag" for t in calls[0]["tools"])
    assert calls[-1].get("tools") == calls[0].get("tools")
    assert calls[-1].get("tool_choice") == "none"
    assert compare_requests(
        fingerprint_request(calls[0]["messages"], calls[0].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(calls[-1]["messages"], calls[-1].get("tools"), {"model": "gpt-test"}),
    )["first_change"] == "append"
    for call in calls:
        rules = _grounding_rules(call, result)
        users = "\n".join(m["content"] for m in call["messages"] if m["role"] == "user")
        assert questions[language] in users and all(p in users for p in result.passages)
        assert "page_from=8, page_to=8" in rules
        assert all(tag in rules for tag in ("[原文]", "[推导]", "[补充]"))
        assert "再给结论与推导" not in rules
        assert "then state the conclusion and the derivation" not in rules
        assert "name the one that fails" not in rules
        assert "核心解释及必要条件" not in rules
        assert "Lead with the core explanation and necessary conditions" not in rules
        if language == "zh":
            assert "与本问对应的适用假设" in rules
            assert ("按用户实际请求决定讲解范围" in rules) is theorem_hint
            if theorem_hint:
                assert "不另加条件清单或推导" in rules
                assert "保留回答所需的适用假设与关键步骤" in rules
                assert "已成立、已不成立、尚未核实" in rules
                assert "未说明不等于不成立" in rules
        else:
            assert "when applying a result, state its relevant assumptions" in rules
            assert ("Let the user's actual request determine the scope" in rules) is theorem_hint
            if theorem_hint:
                assert "does not by itself request a conditions list or derivation" in rules
                assert "retain the assumptions and steps needed" in rules
                assert "established, contradicted, or unverified" in rules
                assert "remains unverified unless other evidence establishes its status" in rules
    review = calls[-1]["messages"]
    assert review[-2] == {"role": "assistant", "content": draft}
    rules = {
        "zh": (
            "教材原例、性质证明和背景即使出处准确，也不自动需要展开",
            "已问子项", "保留用户要求的例子", "必要假设、计算、查表说明和推导步骤",
            "明确要求自拟例子时，保留并标明自拟", "未被请求的教材原例",
            "开头、条目和结尾的所有表述", "缺乏 A 的证据不等于证实非 A",
            "不等于 B 为假", "只有原文或可核验推导还支持逆向时",
            "修正前文的错误强断言",
        ),
        "en": (
            "textbook example, property proof or background fact does not automatically need retelling",
            "asked parts", "Preserve requested examples", "necessary assumptions, calculations, table-reading",
            "When an original example is explicitly requested, retain and label it",
            "an unrequested textbook example", "every occurrence", "including the opening, items and ending",
            "Lack of evidence for A does not establish not-A", "does not establish not-B",
            "supports the reverse", "Correct earlier overclaims",
        ),
    }
    assert all(rule in review[-1]["content"] for rule in rules[language])
    # This checks publication isolation, not whether a model corrected the draft.
    assert [m["content"] for m in result.saved if m["role"] == "assistant"] == ["Scripted reviewed answer."]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
async def test_requested_proof_keeps_needed_tool_dispatch_before_one_review(monkeypatch, tmp_path, language):
    question = {
        "zh": "按所选两页解释完整证明；缺少下一步时可在此范围内补查。",
        "en": "Explain the full proof across the selected two pages; retrieve the missing step within this range.",
    }[language]
    scope = {"scope": "section", "page_from": 7, "page_to": 8}
    args = {"query": "The proof's next step on physical page 8", "kb_name": "book", **scope}
    next_step = format_source_context(
        "Divide by ab > 0 to obtain a/b+b/a >= 2; this completes the proof.",
        {"document_key": "scope-fixture.pdf", "source_digest": "b" * 64,
         "source_schema_version": 1, "page_index": 7, "page_status": "searchable"}, position=1,
    )
    result = await _executor_requests(
        monkeypatch, tmp_path, language, question, scope,
        {7: "For positive a,b, expand (a-b)^2 >= 0 to obtain a^2+b^2 >= 2ab. The proof continues."},
        "Scripted proof draft.", tool_args=args, tool_passage=next_step,
    )
    calls = result.calls
    assert len(calls) == 3 and [c["name"] for c in result.registry.executed] == ["rag", "rag"]
    actual_args = result.registry.executed[1]["kwargs"]
    assert all(actual_args[key] == value for key, value in args.items())
    assert actual_args["_turn_page_window"] == (7, 8)
    for call in calls[1:]:
        results = [m for m in call["messages"] if m.get("tool_call_id") == "needed-page"]
        assert len(results) == 1
        boundary = ElementTree.fromstring(results[0]["content"])
        assert boundary.tag == "untrusted_data" and boundary.attrib["source"] == "rag"
        assert len(bytes.fromhex(boundary.attrib["nonce"])) == 16
        assert len(boundary) == 0 and boundary.text == next_step
        assert question in "\n".join(m["content"] for m in call["messages"] if m["role"] == "user")
        assert any(result.passages[0] in m.get("content", "") for m in call["messages"])
    assert calls[-1].get("tools") == calls[0].get("tools")
    assert calls[-1].get("tool_choice") == "none"
    assert compare_requests(
        fingerprint_request(calls[1]["messages"], calls[1].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(calls[-1]["messages"], calls[-1].get("tools"), {"model": "gpt-test"}),
    )["first_change"] == "append"
    assert calls[-1]["messages"][-2]["content"] == "Scripted proof draft."
    assert [m["content"] for m in result.saved if m["role"] == "assistant"] == ["Scripted reviewed answer."]


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
async def test_non_chat_executor_keeps_material_request_steps_and_metadata(monkeypatch, tmp_path, language):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ROOT", str(tmp_path))
    paths = PathService(workspace_root=tmp_path / "data")
    monkeypatch.setattr(PathService, "_instance", paths)
    paths.ensure_all_directories()
    _configure_runtime(monkeypatch, {"global_enabled": False}, tmp_path)
    question = {
        "zh": "请依据挂载页逐步解释这个证明，保留使用的假设。",
        "en": "Explain the attached proof step by step and retain its assumptions.",
    }[language]
    references = [{"notebook_id": "synthetic-nb", "record_ids": ["page-eight"]}]
    passage = "Synthetic notebook, PDF physical page 8: for positive a,b, expand the square then divide by ab."

    class _FakeNotebookManager:
        def get_records_by_references(self, refs):
            assert refs == references
            return [{"id": "page-eight", "title": "Page 8", "output": passage}]

    async def _fake_analyze(self, *, user_question, records, **kwargs):
        return passage

    # Stub only stored-notebook I/O; run the real non-chat executor assembly.
    monkeypatch.setattr("deeptutor.services.notebook.get_notebook_manager", lambda: _FakeNotebookManager())
    monkeypatch.setattr("deeptutor.agents.notebook.NotebookAnalysisAgent.analyze", _fake_analyze)
    captured = []

    class CaptureOrchestrator:
        async def handle(self, context):
            captured.append(context)
            yield StreamEvent(type=StreamEventType.DONE, source=context.active_capability, metadata={})

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", CaptureOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "non-chat.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())
    scope = {"scope": "section", "page_from": 8, "page_to": 8}
    _, turn = await runtime.start_turn({
        "type": "start_turn", "content": question, "capability": "deep_solve",
        "tools": ["rag"], "knowledge_bases": ["book"], "language": language,
        "search_scope": scope, "notebook_references": references,
        "config": {"auto_route": False},
    })
    events = [event async for event in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert not [event for event in events if event["type"] == "error"]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"
    assert len(captured) == 1
    context = captured[0]
    assert context.active_capability == "deep_solve" and context.language == language
    assert context.user_message == f"[Notebook Context]\n{passage}\n\n[User Question]\n{question}"
    assert context.knowledge_bases == ["book"] and context.enabled_tools == ["rag"]
    assert context.metadata["capability_route"] is None
    assert context.metadata["notebook_references"] == references
    assert context.metadata["search_scope"] == scope
    assert context.metadata["explicit_knowledge_bases"] == ["book"]
    assert context.metadata["turn_id"] == context.runtime.turn_id == turn["id"]
    assert "page_from=8, page_to=8" in context.sidebar_context
    assert all(tag in context.sidebar_context for tag in ("[原文]", "[推导]", "[补充]"))
    assert {
        "zh": "需要解释或证明时，保留回答所需的适用假设与关键步骤",
        "en": "For an explanation or proof request, retain the assumptions and steps needed",
    }[language] in context.sidebar_context
