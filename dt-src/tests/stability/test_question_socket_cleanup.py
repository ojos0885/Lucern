"""A broken question progress channel must not leave a producer or task ID running."""

import asyncio
from contextlib import nullcontext
from types import SimpleNamespace

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
import pytest
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect


class Socket:
    def __init__(self, fail_at="", failure=None):
        self.fail_at = fail_at
        self.failure = failure or WebSocketDisconnect(code=1006)
        self.closed = 0
        self.sent = []
        self.sending = asyncio.Event()
        self.resume = asyncio.Event()
        self.disconnected = asyncio.Event()

    async def accept(self):
        pass

    async def receive_json(self):
        return {"requirement": {"knowledge_point": "algebra"}}

    async def receive(self):
        await self.disconnected.wait()
        return {"type": "websocket.disconnect", "code": 1001}

    async def send_json(self, payload):
        kind = payload["type"]
        if kind == self.fail_at:
            raise self.failure
        if kind == "progress" and self.fail_at == "block":
            self.sending.set()
            await self.resume.wait()
        self.sent.append(kind)

    async def close(self):
        self.closed += 1


@pytest.fixture
def generation(monkeypatch, tmp_path):
    from deeptutor.agents import question as agents
    from deeptutor.api.routers import auth, question
    from deeptutor.api.utils.task_id_manager import TaskIDManager
    from deeptutor.multi_user import context
    from deeptutor.services.llm import config

    identity = object()
    reset = []
    manager = TaskIDManager()
    manager._task_ids = {}
    manager._task_metadata = {}
    state = SimpleNamespace(
        run=question.websocket_question_generate,
        manager=manager,
        running=asyncio.Event(),
        stopped=asyncio.Event(),
        stall=False,
        error=None,
        reset=reset,
    )

    async def authenticate(ws):
        return identity

    class Coordinator:
        def __init__(self, **kwargs):
            pass

        def set_ws_callback(self, callback):
            self.callback = callback

        async def generate_from_topic(self, **kwargs):
            state.running.set()
            try:
                if state.error is not None:
                    raise state.error
                await self.callback({"type": "progress"})
                await self.callback({"type": "progress"})
                if state.stall:
                    await asyncio.Event().wait()
                return {"success": True, "completed": 1}
            finally:
                await asyncio.sleep(0)
                state.stopped.set()

    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(context, "reset_current_user", reset.append)
    monkeypatch.setattr(TaskIDManager, "_instance", manager)
    monkeypatch.setitem(vars(agents), "AgentCoordinator", Coordinator)
    monkeypatch.setattr(config, "get_llm_config", lambda: SimpleNamespace(api_key="", base_url=""))
    monkeypatch.setattr(
        question,
        "get_path_service",
        lambda: SimpleNamespace(get_question_batch_dir=lambda key: tmp_path / key),
    )
    monkeypatch.setattr(question, "get_response_language", lambda **kw: "en")
    monkeypatch.setattr(question, "load_config_with_main", lambda *args: {})
    monkeypatch.setattr(question, "capture_process_logs", lambda *args, **kw: nullcontext())
    monkeypatch.setattr(question, "bind_log_context", lambda **kw: nullcontext())
    yield state
    assert reset and all(item is identity for item in reset)


def _status(generation):
    (record,) = generation.manager._task_metadata.values()
    return record["status"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("frame", "failure", "stall"),
    [
        ("task_id", ClientDisconnect(), False),
        ("status", BrokenPipeError(), False),
        ("progress", WebSocketDisconnect(code=1006), False),
        ("progress", TimeoutError("writer stopped"), True),
        ("batch_summary", ConnectionResetError(), False),
        ("complete", ClientDisconnect(), False),
    ],
)
async def test_failed_send_unblocks_generation_and_retires_task(
    generation, frame, failure, stall, caplog
):
    socket = Socket(frame, failure)
    generation.stall = stall
    await asyncio.wait_for(generation.run(socket), 1)
    assert _status(generation) == "cancelled"
    assert socket.closed == 1
    assert len(generation.reset) == 1
    if generation.running.is_set():
        assert generation.stopped.is_set()
    assert "error" not in socket.sent and "complete" not in socket.sent
    assert not [record for record in caplog.records if record.levelno >= 40]


@pytest.mark.asyncio
async def test_summary_and_completion_wait_for_the_last_inflight_progress_frame(generation):
    socket = Socket("block")
    task = asyncio.create_task(generation.run(socket))
    try:
        await asyncio.wait_for(socket.sending.wait(), 1)
        await asyncio.wait_for(generation.stopped.wait(), 1)
        await asyncio.sleep(0)
        assert socket.sent == ["task_id", "status"]
    finally:
        socket.resume.set()
        await asyncio.wait_for(task, 1)

    assert socket.sent == ["task_id", "status", "progress", "progress", "batch_summary", "complete"]
    assert socket.closed == 1
    assert _status(generation) == "completed"


@pytest.mark.asyncio
async def test_storage_error_during_generation_is_reported_to_the_live_peer(generation):
    socket = Socket()
    generation.error = OSError("disk full")
    await generation.run(socket)
    assert socket.sent == ["task_id", "status", "error"]
    assert _status(generation) == "error"
    assert socket.closed == 1


@pytest.mark.asyncio
async def test_shutdown_awaits_generator_and_progress_writer(generation):
    socket = Socket("block")
    generation.stall = True
    task = asyncio.create_task(generation.run(socket))
    await asyncio.wait_for(socket.sending.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 1)
    assert generation.stopped.is_set()
    assert _status(generation) == "cancelled"
    assert socket.closed == 1


@pytest.mark.asyncio
async def test_disconnect_cannot_cancel_a_task_id_still_used_by_another_generation(generation):
    first = Socket("block")
    task = asyncio.create_task(generation.run(first))
    try:
        await asyncio.wait_for(first.sending.wait(), 1)
        await generation.run(Socket("task_id"))
        assert _status(generation) == "running"
    finally:
        first.resume.set()
        await asyncio.wait_for(task, 1)
    assert _status(generation) == "completed"
    assert len(generation.reset) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generate", "mimic", "judge"])
@pytest.mark.parametrize("loss", ["idle", "send", "shutdown"])
async def test_one_request_socket_drains_idle_work_on_peer_loss(
    generation, route, loss, monkeypatch, tmp_path, caplog
):
    from deeptutor.api.routers import question, quiz_judge

    socket = Socket()
    started = generation.running
    stopped = generation.stopped
    if loss == "send":
        socket.fail_at = "text" if route == "judge" else "progress"
        socket.failure = ClientDisconnect()
    if route == "generate":
        generation.stall = True
        endpoint = generation.run
    elif route == "mimic":
        (tmp_path / "paper").mkdir()

        async def config():
            return {"mode": "parsed", "paper_path": "paper"}

        async def mimic(**kwargs):
            started.set()
            try:
                await kwargs["ws_callback"]("progress", {"message": "first"})
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                stopped.set()

        socket.receive_json = config
        monkeypatch.setattr(question, "_mimic_output_dir", lambda: tmp_path)
        monkeypatch.setattr(question, "mimic_exam_questions", mimic)
        endpoint = question.websocket_mimic_generate
    else:

        async def config():
            return {"question": "Explain", "user_answer": "answer", "language": "en"}

        async def stream(**kwargs):
            started.set()
            try:
                yield "first"
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                stopped.set()

        socket.receive_json = config
        monkeypatch.setattr(quiz_judge, "llm_stream", stream)
        monkeypatch.setattr(quiz_judge, "evaluate_deterministic_quiz_grade", lambda **kw: None)
        monkeypatch.setattr(quiz_judge, "operation_usage_scope", lambda **kw: nullcontext())
        endpoint = quiz_judge.websocket_quiz_judge

    task = asyncio.create_task(endpoint(socket))
    try:
        await asyncio.wait_for(started.wait(), 2)
        if loss == "shutdown":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        else:
            if loss == "idle":
                socket.disconnected.set()
            await asyncio.wait_for(task, 1)
        assert stopped.is_set()
        assert socket.closed == 1
        assert len(generation.reset) == 1
        assert "error" not in socket.sent and "complete" not in socket.sent
        if route == "generate":
            assert _status(generation) == "cancelled"
        assert not [record for record in caplog.records if record.levelno >= 40]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generate", "mimic", "judge"])
@pytest.mark.parametrize(
    "failure", [ClientDisconnect, BrokenResourceError, ClosedResourceError, EndOfStream]
)
async def test_transport_failure_reading_config_never_sends_an_error_frame(
    generation, route, caplog, failure
):
    from deeptutor.api.routers import question, quiz_judge

    socket = Socket()

    async def lost_request():
        raise failure()

    socket.receive_json = lost_request
    endpoint = {
        "generate": generation.run,
        "mimic": question.websocket_mimic_generate,
        "judge": quiz_judge.websocket_quiz_judge,
    }[route]
    await endpoint(socket)
    assert socket.sent == []
    assert socket.closed == 1
    assert len(generation.reset) == 1
    assert not [record for record in caplog.records if record.levelno >= 40]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [BrokenResourceError, ClosedResourceError, EndOfStream])
async def test_mimic_channel_closes_during_error_delivery(generation, caplog, failure):
    from deeptutor.api.routers import question

    socket = Socket("error", failure())

    async def bad_payload():
        raise ValueError("invalid config")

    socket.receive_json = bad_payload
    await question.websocket_mimic_generate(socket)
    assert socket.closed == 1
    assert len(generation.reset) == 1
    assert [r.getMessage() for r in caplog.records if r.exc_info] == ["Mimic generation error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["generate", "mimic", "judge"])
@pytest.mark.parametrize("shutdown", [False, True])
async def test_stuck_close_after_peer_loss_releases_identity(
    generation, monkeypatch, route, shutdown
):
    from deeptutor.api.routers import _websocket, question, quiz_judge

    socket = Socket()
    closing = asyncio.Event()
    stopped = asyncio.Event()

    async def lost_request():
        raise WebSocketDisconnect(1006)

    async def stuck_close():
        closing.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    socket.receive_json = lost_request
    socket.close = stuck_close
    endpoint = {
        "generate": generation.run,
        "mimic": question.websocket_mimic_generate,
        "judge": quiz_judge.websocket_quiz_judge,
    }[route]
    if not shutdown:
        monkeypatch.setattr(_websocket, "_CLOSE_TIMEOUT_SECONDS", 0.01)
    task = asyncio.create_task(endpoint(socket))
    try:
        await asyncio.wait_for(closing.wait(), timeout=2)
        if shutdown:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=1)
        else:
            await asyncio.wait_for(task, timeout=1)
        assert stopped.is_set()
        assert len(generation.reset) == 1
        assert socket.sent == []
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
