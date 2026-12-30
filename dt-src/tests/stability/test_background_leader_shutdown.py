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


@pytest.mark.asyncio
@pytest.mark.parametrize("single_worker", [True, False])
@pytest.mark.parametrize("interrupt", ["cancel", "second_close"])
async def test_shutdown_finishes_each_cleanup_once_before_releasing_the_lease(
    single_worker, interrupt
):
    coordinator = MemoryCoordinator()
    started = asyncio.Event()
    stopping = asyncio.Event()
    unlock = asyncio.Event()
    calls = []

    async def start():
        started.set()

    async def stop_first():
        calls.append("first")

    async def stop_last():
        calls.append("last")
        stopping.set()
        await unlock.wait()
        calls.append("unlocked")

    leader = BackgroundLeaderSupervisor(
        coordinator,
        "desktop",
        start_callbacks=[lambda: asyncio.sleep(0), start],
        stop_callbacks=[stop_first, stop_last],
        single_worker=single_worker,
    )
    await leader.start()
    await asyncio.wait_for(started.wait(), timeout=2)
    closing = asyncio.create_task(leader.close())
    other = None
    try:
        await asyncio.wait_for(stopping.wait(), timeout=2)
        if interrupt == "cancel":
            closing.cancel()
            await asyncio.sleep(0)
            closing.cancel()
        else:
            other = asyncio.create_task(leader.close())
        await asyncio.sleep(0)
        assert not closing.done()
        if not single_worker:
            assert await coordinator.leader_id() == "desktop"
        unlock.set()
        if interrupt == "cancel":
            with pytest.raises(asyncio.CancelledError):
                await closing
        else:
            await asyncio.wait_for(asyncio.gather(closing, other), timeout=2)
        assert calls == ["last", "unlocked", "first"]
        assert await coordinator.leader_id() is None
        assert leader._heartbeat_task is None
    finally:
        unlock.set()
        pending = [task for task in (closing, other) if task is not None]
        await asyncio.gather(*pending, return_exceptions=True)
        await leader.close()
        await coordinator.close()
