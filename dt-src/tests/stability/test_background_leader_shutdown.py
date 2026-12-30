"""Faults during worker shutdown must not leave a live leader or restart services."""

import asyncio

import pytest

from deeptutor.runtime.background_leader import BackgroundLeaderSupervisor
from deeptutor.runtime.coordination import MemoryCoordinator


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["start", "recovery"])
async def test_failure_while_cancelling_does_not_resume_election_or_leak_the_loss_waiter(phase):
    coordinator = MemoryCoordinator()
    entered = asyncio.Event()
    restarted = asyncio.Event()
    before = asyncio.all_tasks()
    steps = []

    async def work():
        if entered.is_set():
            restarted.set()
            await asyncio.Event().wait()
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            raise OSError("store is locked during teardown")

    async def start():
        steps.append("start")
        if phase == "start":
            await work()

    async def stop():
        steps.append("stop")

    leader = BackgroundLeaderSupervisor(
        coordinator,
        "desktop",
        start_callbacks=[start],
        stop_callbacks=[stop],
        recovery_callback=work if phase == "recovery" else None,
        election_interval_seconds=0.01,
    )
    await leader.start()
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        closing = asyncio.create_task(leader.close())
        again = asyncio.create_task(restarted.wait())
        done, _ = await asyncio.wait(
            {closing, again}, timeout=2, return_when=asyncio.FIRST_COMPLETED
        )
        assert closing in done and not restarted.is_set(), steps
        await closing
        again.cancel()
        await asyncio.gather(again, return_exceptions=True)

        assert steps == ["start", "stop"]
        assert not (asyncio.all_tasks() - before)
        assert await coordinator.leader_id() is None
        assert await coordinator.acquire_leader("successor") is not None
    finally:
        pending = asyncio.all_tasks() - before
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await leader.close()
        await coordinator.close()
