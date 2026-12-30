"""Turn coordination must release blocked readers during disconnect and shutdown."""

from __future__ import annotations

import asyncio

import pytest

from deeptutor.runtime.coordination import MemoryCoordinator


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["submit", "shutdown"])
@pytest.mark.parametrize("detach", ["none", "cancel", "timeout"])
async def test_overlapping_command_waiters_are_independent(action: str, detach: str):
    coordinator = MemoryCoordinator()

    async def wait(timeout: float = 30) -> None:
        await coordinator.wait_for_commands("turn", "0-0", timeout=timeout)

    first = asyncio.create_task(wait())
    await asyncio.sleep(0)
    second = asyncio.create_task(wait(0 if detach == "timeout" else 30))
    await asyncio.sleep(0)
    try:
        live = {first, second}
        if detach == "cancel":
            second.cancel()
            with pytest.raises(asyncio.CancelledError):
                await second
            live.remove(second)
        if detach == "timeout":
            await second
            live.remove(second)

        assert not first.done()
        if action == "submit":
            await coordinator.submit_command("turn", "cancel", command_id="cmd")
        else:
            await coordinator.close()
        _, pending = await asyncio.wait(live, timeout=0.5)
        assert not pending, "a newer waiter displaced an earlier subscriber"
        await asyncio.gather(*live)
        assert not coordinator._command_waiters
        if action == "submit":
            rows = await coordinator.read_commands("turn")
            assert [(cursor, cmd.command_id) for cursor, cmd in rows] == [("1-0", "cmd")]
    finally:
        first.cancel()
        second.cancel()
        await asyncio.gather(first, second, return_exceptions=True)
        await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["events", "commands"])
async def test_disconnect_wins_over_a_notification_in_the_same_tick(channel: str):
    coordinator = MemoryCoordinator()
    pending = (
        coordinator.wait_for_events("turn", 0, timeout=30)
        if channel == "events"
        else coordinator.wait_for_commands("turn", "0-0", timeout=30)
    )
    reader = asyncio.create_task(pending)
    try:
        # Let the reader and any inner Event.wait() register before publication.
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if channel == "events":
            await coordinator.publish_event("turn", {"type": "done"})
        else:
            await coordinator.submit_command("turn", "cancel", command_id="cmd")
        assert reader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reader

        assert not coordinator._event_waiters
        assert not coordinator._command_waiters
        if channel == "events":
            assert [row["type"] for row in await coordinator.read_events("turn")] == ["done"]
        else:
            rows = await coordinator.read_commands("turn")
            assert [cmd.command_id for _, cmd in rows] == ["cmd"]
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        await coordinator.close()
