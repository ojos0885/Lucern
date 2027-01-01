"""Races between an agent request leaving and its tool finishing."""

import asyncio
from types import SimpleNamespace

import pytest

from deeptutor.runtime.agentic.tool_dispatch import execute_tool_call


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "offline", "failure"])
@pytest.mark.parametrize("timeout", [None, 5])
@pytest.mark.parametrize("when", ["completion", "drain"])
async def test_tool_completion_cannot_erase_caller_cancellation(outcome, when, timeout):
    entered = asyncio.Event()
    attempts = []
    finished = []

    class Registry:
        async def execute(self, name, **kwargs):
            attempts.append(name)
            try:
                if len(attempts) == 1:
                    if when == "completion":
                        owner.cancel()
                    else:
                        entered.set()
                        try:
                            await asyncio.Future()
                        except asyncio.CancelledError:
                            # The transport finishes teardown and reports a terminal result.
                            await asyncio.sleep(0)
                    if outcome == "offline":
                        raise ConnectionError("closed by peer")
                    if outcome == "failure":
                        raise ValueError("tool failed during shutdown")
                return SimpleNamespace(content="done", success=True, sources=[], metadata={})
            finally:
                finished.append(name)

    owner = asyncio.create_task(
        execute_tool_call(
            registry=Registry(),
            tool_name="example",
            tool_args={},
            stream=None,
            source="test",
            stage="call",
            retrieve_meta=None,
            tool_timeout=timeout,
            tool_max_retries=1,
        )
    )
    if when == "drain":
        await asyncio.wait_for(entered.wait(), 2)
        owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    assert attempts == finished == ["example"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "timeout, expected_calls, success",
    [(0, 0, False), (-1, 0, False), (0.01, 2, True), (None, 2, True), (1, 2, True)],
)
async def test_tool_timeout_and_retry_policy_after_an_already_handled_cancel(
    timeout, expected_calls, success
):
    calls = []

    class Registry:
        async def execute(self, name, **kwargs):
            calls.append(name)
            if len(calls) == 1:
                if timeout == 0.01:
                    await asyncio.Future()
                raise ConnectionError("temporary")
            return SimpleNamespace(content="done", success=True, sources=[], metadata={})

    async def run():
        task = asyncio.current_task()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.sleep(0)
        try:
            return await execute_tool_call(
                registry=Registry(),
                tool_name="example",
                tool_args={},
                stream=None,
                source="test",
                stage="call",
                retrieve_meta=None,
                tool_timeout=timeout,
                tool_max_retries=1,
            )
        finally:
            task.uncancel()

    result = await asyncio.wait_for(asyncio.create_task(run()), 2)
    assert calls == ["example"] * expected_calls
    assert result["success"] is success
    if not success:
        assert "timed out" in result["result_text"]


@pytest.mark.asyncio
async def test_timed_tool_drains_transport_error_during_cancellation():
    import gc

    entered = asyncio.Event()
    errors = []

    class Registry:
        async def execute(self, name, **kwargs):
            entered.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                await asyncio.sleep(0)
                raise ConnectionError("draining tool transport") from None

    async def cancel():
        owner = asyncio.create_task(
            execute_tool_call(
                registry=Registry(),
                tool_name="example",
                tool_args={},
                stream=None,
                source="test",
                stage="call",
                retrieve_meta=None,
                tool_timeout=5,
            )
        )
        await asyncio.wait_for(entered.wait(), 2)
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner

    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    try:
        loop.set_exception_handler(lambda loop, context: errors.append(context["message"]))
        await cancel()
        await asyncio.sleep(0)
        # A cancelled wait_for can retain the child's traceback until cyclic GC.
        gc.collect()
        assert errors == []
    finally:
        loop.set_exception_handler(previous)
