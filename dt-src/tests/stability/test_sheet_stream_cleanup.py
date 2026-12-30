"""A reading sheet producer is shared only by clients that have started reading."""

import asyncio
from types import SimpleNamespace

import pytest


async def _idle():
    await asyncio.Event().wait()


@pytest.fixture
def sheet_stream(monkeypatch, tmp_path):
    from deeptutor.api.routers import reading_knowledge_sheet as sheets

    flights = {}
    started = []
    store = SimpleNamespace(
        _validate_id=lambda mid: mid,
        manifest=lambda mid: SimpleNamespace(unit_count=1, revision=1),
        outline=lambda mid: [],
    )

    async def connected():
        return False

    async def run(flight, **kwargs):
        started.append(flight)
        try:
            await flight.publish("skeleton", {"deck_id": flight.deck_id})
            await flight.cancel_event.wait()
        finally:
            await flight.finish()
            if flights.get(flight.key) is flight:
                flights.pop(flight.key)

    monkeypatch.setattr(sheets, "_INFLIGHT", flights)
    monkeypatch.setattr(sheets, "_INFLIGHT_LOCK", asyncio.Lock())
    monkeypatch.setattr(sheets, "_run_flight", run)
    monkeypatch.setattr(sheets, "_store", lambda: store)
    monkeypatch.setattr(sheets, "_db_path", lambda: tmp_path / "sheets.db")
    monkeypatch.setattr(sheets, "resolve_workspace_id", lambda: "workspace")
    monkeypatch.setattr(sheets, "current_account_id", lambda: "account")
    for check in (
        "assert_learning_surface",
        "assert_learning_material",
        "assert_learning_material_mutation",
    ):
        monkeypatch.setattr(sheets, check, lambda key: None)

    async def subscribe(request=None):
        return await sheets.stream_knowledge_sheet_endpoint(
            "mat_1234567890abcdef",
            sheets.StreamKnowledgeSheetRequest(),
            request if request is not None else SimpleNamespace(is_disconnected=connected),
            x_idempotency_key="subscriber",
        )

    return subscribe, flights, started


@pytest.mark.asyncio
async def test_sheet_does_not_register_or_start_a_producer_before_headers(sheet_stream):
    subscribe, flights, started = sheet_stream

    async def reject(message):
        assert message["type"] == "http.response.start"
        raise ConnectionResetError("left the page")

    response = await subscribe()
    try:
        await asyncio.wait_for(response({"type": "http"}, _idle, reject), 1)
        assert not flights
        assert not started
    finally:
        for flight in list(flights.values()):
            flight.cancel_event.set()
            await asyncio.wait_for(flight.task, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("spec", ["2.3", "2.4"])
async def test_shutdown_as_first_sheet_event_arrives_drains_the_last_reader(sheet_stream, spec):
    from starlette.requests import Request

    subscribe, flights, started = sheet_stream
    scope = {"type": "http", "asgi": {"spec_version": spec}, "headers": []}
    response = await subscribe(Request(scope, _idle))
    bodies = []

    async def send(message):
        if message.get("body"):
            bodies.append(message["body"])

    owner = asyncio.create_task(response(scope, _idle, send))
    try:
        async with asyncio.timeout(2):
            while not started:
                await asyncio.sleep(0)
        # On Python 3.11 wait_for(queue.get()) can return its completed item
        # while the response task is being cancelled by server shutdown.
        before_shutdown = list(bodies)
        owner.cancel()
        done, _ = await asyncio.wait([owner], timeout=1)
        assert done and owner.cancelled()
        assert bodies == before_shutdown
        assert not started[0].subscribers
        await asyncio.wait_for(started[0].task, 1)
        assert not flights
    finally:
        for flight in list(flights.values()):
            flight.cancel_event.set()
            await asyncio.wait_for(flight.task, 1)
        owner.cancel()
        await asyncio.wait_for(asyncio.gather(owner, return_exceptions=True), 2)


@pytest.mark.asyncio
async def test_failed_second_reader_keeps_first_until_last_disconnect(sheet_stream):
    subscribe, flights, started = sheet_stream
    first_chunk = asyncio.Event()
    disconnect = asyncio.Event()
    chunks = []

    async def receive():
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body":
            chunks.append(message["body"])
            first_chunk.set()

    async def fail_replay(message):
        if message["type"] == "http.response.body":
            assert b"skeleton" in message["body"]
            assert len(started[0].subscribers) == 2
            raise TimeoutError("failed replay")

    first = await subscribe()
    task = asyncio.create_task(first({"type": "http"}, receive, send))
    try:
        await asyncio.wait_for(first_chunk.wait(), 1)
        first_chunk.clear()
        second = await subscribe()
        await asyncio.wait_for(second({"type": "http"}, _idle, fail_replay), 1)
        assert len(started) == 1
        flight = started[0]
        assert len(flight.subscribers) == 1
        assert not flight.cancel_event.is_set()
        await flight.publish("progress", {"percent": 40})
        await asyncio.wait_for(first_chunk.wait(), 1)
        assert b"progress" in chunks[-1]
        disconnect.set()
        await asyncio.wait_for(task, 1)
        assert flight.cancel_event.is_set()
        assert not flight.subscribers
        await asyncio.wait_for(flight.task, 1)
        assert not flights
    finally:
        disconnect.set()
        await asyncio.wait_for(task, 1)
        for flight in list(flights.values()):
            flight.cancel_event.set()
            await asyncio.wait_for(flight.task, 1)
