"""Business-call attribution through the real metrics/ledger path, with fake providers."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

from deeptutor.services.llm import factory, metrics, usage_ledger
from deeptutor.services.llm.attribution import call_attribution_scope, current_call_attribution
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse


@pytest.fixture(autouse=True)
def isolated_ledger(monkeypatch, tmp_path):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")


def response(model="provider-revision-2"):
    return NS(usage={"prompt_tokens": 4, "completion_tokens": 2}, model=model, finish_reason="stop")


def measure(model="requested-alias", **fields):
    with call_attribution_scope(**fields):
        meter = metrics.CallMeasurement(
            model=model, messages=[{"role": "user", "content": "PRIVATE TEXT"}]
        )
        meter.finish(response())
        return meter


def test_independent_http_operation_has_receipt_and_no_fabricated_turn():
    assert metrics.current_usage.get() is None
    with metrics.operation_usage_scope(
        task_kind="reading_quiz",
        session_id="verified-session",
        prompt_version="quiz-v1",
        source_reference={"material_id": "material-1", "locator": 130, "revision": 2},
    ) as operation:
        measure(
            profile_id="p1", model_id="m1", service_name="task", selection_origin="task_default"
        )
    receipt = operation.receipt()
    assert receipt["status"] == "completed"
    assert receipt["session_id"] == "verified-session"
    assert receipt["source_reference"] == {
        "material_id": "material-1",
        "locator": 130,
        "revision": 2,
    }
    assert receipt["requested_model"] == "requested-alias"
    assert receipt["reported_model"] == "provider-revision-2"
    assert receipt["total_calls"] == 1
    assert receipt["usage"]["total_tokens"] == 6
    call = receipt["call_details"][0]
    assert call["model"] == call["requested_model"]
    assert call["profile_id"] == "p1" and call["model_id"] == "m1"
    rows = usage_ledger.usage_records(0, 9999999999)
    assert rows[0]["turn_id"] == ""
    assert rows[0]["activity_id"] == receipt["operation_id"]
    assert rows[0]["session_id"] == "verified-session"
    assert rows[0]["summaries"][0]["call_details"] == receipt["call_details"]
    assert metrics.current_usage.get() is None and metrics.current_operation.get() is None
    receipt["source_reference"]["locator"] = 999
    receipt["call_details"].clear()
    assert operation.receipt()["total_calls"] == 1
    assert operation.receipt()["source_reference"]["locator"] == 130


def test_nested_operations_keep_real_turn_and_do_not_double_count():
    turn = metrics.TurnUsage(session_id="real-session", turn_id="real-turn")
    token = metrics.current_usage.set(turn)
    try:
        with metrics.operation_usage_scope(task_kind="outer", session_id="wrong-session") as outer:
            measure()
            with metrics.operation_usage_scope(task_kind="inner") as inner:
                measure()
            assert current_call_attribution()["operation_id"] == outer.operation_id
        assert len(turn.calls) == 2
        assert outer.receipt()["total_calls"] == inner.receipt()["total_calls"] == 1
        assert outer.session_id == inner.session_id == "real-session"
        assert {r["turn_id"] for r in usage_ledger.usage_records(0, 9999999999)} == {"real-turn"}
    finally:
        metrics.current_usage.reset(token)


def test_missing_task_kind_uses_real_turn_source_but_explicit_value_wins():
    turn = metrics.TurnUsage(turn_id="real", source="deep_question")
    token = metrics.current_usage.set(turn)
    try:
        measure()
        measure(task_kind="reading_quiz")
        measure(task_kind=None)
        turn.source = "PRIVATE FREE TEXT"
        measure()
    finally:
        metrics.current_usage.reset(token)
    assert turn.calls[0]["task_kind"] == "deep_question"
    assert turn.calls[1]["task_kind"] == "reading_quiz"
    assert turn.calls[2]["task_kind"] is None
    assert turn.calls[3].get("task_kind") is None
    assert all(call.get("operation_id") is None for call in turn.calls)


@pytest.mark.asyncio
async def test_concurrent_operations_keep_their_own_material_model_and_session():
    async def run(name):
        with metrics.operation_usage_scope(
            task_kind="reading_quiz",
            session_id=name,
            source_reference={"material_id": name, "locator": 1},
        ) as operation:
            with call_attribution_scope(profile_id=name, model_id="m-" + name):
                meter = metrics.CallMeasurement(model="alias-" + name)
                await asyncio.sleep(0)
                meter.finish(response("reported-" + name))
        return operation.receipt()

    receipts = await asyncio.gather(run("alice"), run("bob"))
    assert receipts[0]["operation_id"] != receipts[1]["operation_id"]
    for name, receipt in zip(("alice", "bob"), receipts, strict=True):
        call = receipt["call_details"][0]
        assert receipt["session_id"] == name
        assert call["source_reference"]["material_id"] == call["profile_id"] == name
        assert call["requested_model"] == "alias-" + name
        assert call["reported_model"] == "reported-" + name
    assert current_call_attribution() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error,status,call_status",
    [
        (RuntimeError, "failed", "failed"),
        (TimeoutError, "failed", "failed"),
        (asyncio.CancelledError, "cancelled", "interrupted"),
    ],
)
async def test_errors_and_cancellation_finalize_without_swallowing(error, status, call_status):
    async def fail(**kwargs):
        raise error("PRIVATE EXCEPTION BODY")

    with pytest.raises(error):
        with metrics.operation_usage_scope(task_kind="mastery_semantic_grade") as operation:
            await metrics.measure_provider_call(fail, model="grader")
    receipt = operation.receipt()
    assert receipt["status"] == status
    assert receipt["call_details"][0]["status"] == call_status
    assert "PRIVATE" not in json.dumps(receipt)
    assert current_call_attribution() == {} and metrics.current_operation.get() is None


@pytest.mark.asyncio
async def test_failed_attempt_and_retry_remain_distinct_without_double_measurement():
    class Retrying(LLMProvider):
        attempts = 0

        async def chat(self, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                return LLMResponse(content="HTTP 503 temporary error", finish_reason="error")
            return LLMResponse(
                content="answer",
                usage={"prompt_tokens": 4, "completion_tokens": 2},
                reported_model="reported",
            )

        def get_default_model(self):
            return "requested"

    provider = Retrying()
    with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
        await provider.chat_with_retry(messages=[], retry_delays=(0.001,))
    calls = operation.receipt()["call_details"]
    assert [call["status"] for call in calls] == ["failed", "completed"]
    assert len({call["call_id"] for call in calls}) == 2
    assert all(call["requested_model"] == "requested" for call in calls)
    assert calls[0]["reported_model"] is None and calls[1]["reported_model"] == "reported"
    assert operation.receipt()["reported_model"] is None
    assert len(usage_ledger.usage_records(0, 9999999999)) == 2


def test_allowlist_drops_secrets_text_urls_and_unstable_source_metadata():
    with metrics.operation_usage_scope(
        task_kind="reading_quiz",
        source_reference={
            "material_id": "stable-id",
            "locator": 4,
            "revision": 2,
            "text": "PRIVATE EXCERPT",
            "api_key": "sk-SECRET",
            "path": "C:/private/book.pdf",
        },
    ) as operation:
        with call_attribution_scope(
            profile_id="https://private.example/api?token=secret",
            fallback_reason="PRIVATE EXCEPTION",
            extra_headers={"Authorization": "SECRET"},
            prompt="PRIVATE PROMPT",
        ):
            measure()
    receipt = operation.receipt()
    call = receipt["call_details"][0]
    assert call["profile_id"] is None and call["fallback_reason"] is None
    assert call["source_reference"] == {"material_id": "stable-id", "locator": 4, "revision": 2}
    raw = json.dumps(usage_ledger.usage_records(0, 9999999999))
    assert all(
        value not in raw for value in ("PRIVATE", "SECRET", "Authorization", "private.example")
    )
    # Ledger applies the allowlist again even when a caller bypasses CallMeasurement.
    usage_ledger.record_call(
        usage_ledger.ledger_path(),
        {
            **call,
            "call_id": "extra",
            "api_key": "SECRET",
            "source_reference": {"material_id": "ok", "content": "PRIVATE"},
        },
        started_at=1,
    )
    assert "PRIVATE" not in json.dumps(usage_ledger.usage_records(0, 9999999999))


def test_unknown_model_is_null_and_normalized_response_does_not_invent_report():
    with metrics.operation_usage_scope(task_kind="grading") as operation:
        metrics.CallMeasurement().finish(
            LLMResponse(content="ok", usage={"prompt_tokens": 1, "completion_tokens": 1})
        )
    call = operation.calls[0]
    assert call["model"] == ""
    assert call["requested_model"] is None and call["reported_model"] is None
    assert operation.receipt()["requested_model"] is None


def test_no_model_call_returns_empty_receipt_without_touching_ledger():
    with metrics.operation_usage_scope(task_kind="answer_key_comparison") as operation:
        pass
    assert operation.receipt()["usage"] is None
    assert operation.receipt()["total_calls"] == 0
    assert not usage_ledger.ledger_path().exists()


def test_old_schema_migrates_additively_and_old_rows_remain_byte_exact():
    path = usage_ledger.ledger_path()
    legacy = json.dumps(
        {
            "call_id": "legacy",
            "model": "old",
            "estimated": False,
            "prompt_tokens": 3,
            "completion_tokens": 1,
            "total_tokens": 4,
        }
    )
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE llm_calls (call_id TEXT PRIMARY KEY, started_at REAL NOT NULL, session_id TEXT NOT NULL, turn_id TEXT NOT NULL, source TEXT NOT NULL, usage_json TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO llm_calls VALUES (?, ?, ?, ?, ?, ?)",
            ("legacy", 1, "session", "turn", "chat", legacy),
        )
    assert len(usage_ledger.usage_records(0, 10)) == 1  # Read old schema before migration.
    with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
        measure()
    with sqlite3.connect(path) as conn:
        assert conn.execute(
            "SELECT usage_json FROM llm_calls WHERE call_id='legacy'"
        ).fetchone() == (legacy,)
        assert (
            conn.execute(
                "SELECT json_extract(usage_json, '$.operation_id') FROM llm_calls WHERE call_id != 'legacy'"
            ).fetchone()[0]
            == operation.operation_id
        )
        assert len(conn.execute("PRAGMA table_info(llm_calls)").fetchall()) == 6
        # This is the positional INSERT used by the rollback release.
        legacy_after = legacy.replace('"legacy"', '"rollback"')
        conn.execute(
            "INSERT INTO llm_calls VALUES (?, ?, ?, ?, ?, ?)",
            ("rollback", 2, "session", "turn", "chat", legacy_after),
        )
        plan = conn.execute(
            "EXPLAIN QUERY PLAN SELECT call_id FROM llm_calls WHERE json_extract(usage_json, '$.operation_id') = ?",
            (operation.operation_id,),
        ).fetchall()
        assert "idx_llm_calls_operation_json" in str(plan)
    assert len(usage_ledger.usage_records(0, 9999999999)) == 3


def test_concurrent_first_writers_share_one_migration_and_ledger():
    path = usage_ledger.ledger_path()

    def record(i):
        usage_ledger.record_call(
            path, {"call_id": str(i), "operation_id": "op", "model": "m"}, started_at=i
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, range(8)))
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone()[0] == 8
        assert len(conn.execute("PRAGMA table_info(llm_calls)").fetchall()) == 6


@pytest.mark.asyncio
async def test_factory_carries_resolved_profile_but_clears_explicit_override(monkeypatch):
    class Provider(LLMProvider):
        async def chat(self, **kwargs):
            return LLMResponse(content="answer", reported_model="wire-model")

        def get_default_model(self):
            return "alias"

    config = LLMConfig(
        model="alias",
        api_key="test",
        binding="openai",
        provider_name="openai",
        profile_id="p",
        model_id="m",
        service_name="llm",
        selection_origin="active_default",
    )
    monkeypatch.setattr(factory, "get_llm_config", lambda: config)
    monkeypatch.setattr(factory, "get_runtime_provider", lambda _: Provider())
    with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
        await factory.complete("private", max_retries=0)
        await factory.complete("private", model="different-alias", max_retries=0)
    first, second = operation.calls
    assert first["profile_id"] == "p" and first["model_id"] == "m"
    assert first["selection_origin"] == "active_default"
    assert second["profile_id"] is None and second["model_id"] is None
    assert second["selection_origin"] == "explicit_override"
    assert second["requested_model"] == "different-alias"


@pytest.mark.asyncio
async def test_instrumented_stream_preserves_request_and_reported_models():
    async def chunks():
        yield NS(model="reported", choices=[], usage={"prompt_tokens": 2, "completion_tokens": 3})

    async def create(**kwargs):
        return chunks()

    client = metrics.instrument_client(
        NS(chat=NS(completions=NS(create=create))), model="requested"
    )
    with metrics.operation_usage_scope(task_kind="chat") as operation:
        stream = await client.chat.completions.create(stream=True)
        async for _ in stream:
            pass
    assert len(operation.calls) == 1
    assert operation.calls[0]["reported_model"] == "reported"
    assert operation.calls[0]["requested_model"] == "requested"


def test_provider_parsers_preserve_only_wire_reported_model():
    from deeptutor.services.llm.attribution import reported_model
    from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
    from deeptutor.services.llm.provider_core.openai_responses.parsing import parse_response_output
    from deeptutor.services.llm.types import TutorResponse

    provider = object.__new__(OpenAICompatProvider)
    parsed = provider._parse(
        NS(
            model="wire-openai",
            choices=[NS(message=NS(content="ok"), finish_reason="stop")],
            usage=None,
        )
    )
    assert parsed.reported_model == "wire-openai"
    chunks = [
        NS(model="wire-stream", choices=[], usage={"prompt_tokens": 1, "completion_tokens": 1})
    ]
    assert provider._parse_chunks(chunks).reported_model == "wire-stream"
    anthropic = AnthropicProvider._parse_response(
        NS(model="wire-anthropic", content=[], usage=None, stop_reason="end_turn")
    )
    assert anthropic.reported_model == "wire-anthropic"
    assert (
        parse_response_output(
            {"model": "wire-responses", "status": "completed", "output": []}
        ).reported_model
        == "wire-responses"
    )
    assert reported_model(TutorResponse(content="ok", model="configured-label")) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_native_facade_forwards_report_without_duplicate_measurement(streaming):
    from deeptutor.runtime.agentic.client import _ProviderOpenAIAdapter

    class Native(LLMProvider):
        async def chat(self, **kwargs):
            return LLMResponse(
                content="ok",
                reported_model="native-wire",
                usage={"prompt_tokens": 1, "completion_tokens": 1},
            )

        def get_default_model(self):
            return "requested"

    client = metrics.instrument_client(_ProviderOpenAIAdapter(Native()), model="alias")
    with metrics.operation_usage_scope(task_kind="chat") as operation:
        result = await client.chat.completions.create(stream=streaming, messages=[])
        if streaming:
            async for _ in result:
                pass
    assert operation.receipt()["total_calls"] == 1
    assert operation.calls[0]["requested_model"] == "alias"
    assert operation.calls[0]["reported_model"] == "native-wire"


def test_receipt_marks_in_flight_worker_then_captures_late_completion():
    from contextvars import copy_context

    with pytest.raises(TimeoutError):
        with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
            context = copy_context()
            meter = context.run(metrics.CallMeasurement, model="requested")
            raise TimeoutError()
    partial = operation.receipt()
    assert partial["status"] == "failed"
    assert partial["pending_calls"] == 1 and partial["complete"] is False
    assert partial["total_calls"] == 0
    # A non-cancellable sync worker retains the captured context after HTTP exit.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(context.run, meter.finish, response()).result()
    final = operation.receipt()
    assert final["status"] == "failed"  # Does not rewrite the already failed operation.
    assert final["pending_calls"] == 0 and final["complete"] is True
    assert final["call_details"][0]["operation_id"] == partial["operation_id"]
    assert usage_ledger.usage_records(0, 9999999999)[0]["operation_id"] == partial["operation_id"]


def test_pending_worker_preprocessing_is_not_mistaken_for_no_model_call():
    from concurrent.futures import Future
    from contextvars import copy_context

    future = Future()
    with pytest.raises(TimeoutError):
        with metrics.operation_usage_scope(task_kind="reading_quiz") as operation:
            operation.track_worker(future)
            context = copy_context()
            raise TimeoutError()
    receipt = operation.receipt()
    assert receipt["pending_calls"] == receipt["total_calls"] == 0
    assert receipt["complete"] is False
    context.run(measure)
    future.set_result(None)
    assert operation.receipt()["complete"] is True
    assert operation.receipt()["total_calls"] == 1


def test_raw_transport_override_does_not_retain_selected_catalog_identity():
    with metrics.operation_usage_scope(task_kind="chat") as operation:
        with call_attribution_scope(
            requested_model="catalog-alias",
            profile_id="selected-profile",
            model_id="selected-model",
            service_name="llm",
            selection_origin="explicit_selection",
        ):
            measure(model="direct-override")
    call = operation.calls[0]
    assert call["requested_model"] == "direct-override"
    assert call["profile_id"] is None and call["model_id"] is None
    assert call["selection_origin"] == "explicit_override"
