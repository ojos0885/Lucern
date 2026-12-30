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
@pytest.mark.parametrize("cause", ["lost_lease", "failed_start"])
async def test_close_does_not_interrupt_or_repeat_an_in_progress_rollback(cause):
    coordinator = MemoryCoordinator()
    started = asyncio.Event()
    stopping = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def start_last():
        if cause == "failed_start":
            raise OSError("data directory unavailable")
        started.set()

    async def stop_last():
        calls.append("last")

    async def stop_middle():
        calls.append("middle")
        stopping.set()
        await release.wait()
        calls.append("released")

    async def stop_first():
        calls.append("first")

    leader = BackgroundLeaderSupervisor(
        coordinator,
        "desktop",
        start_callbacks=[lambda: asyncio.sleep(0), lambda: asyncio.sleep(0), start_last],
        stop_callbacks=[stop_first, stop_middle, stop_last],
        single_worker=cause == "failed_start",
    )
    opening = asyncio.create_task(leader.start())
    closing = None
    try:
        async with asyncio.timeout(2):
            if cause == "lost_lease":
                await started.wait()
                leader._leadership_lost.set()
            await stopping.wait()
            owner = leader._task
            assert owner is not None
            closing = asyncio.create_task(leader.close())
            while not owner.cancelling():
                await asyncio.sleep(0)
            release.set()
            await closing
        assert calls == ["last", "middle", "released", "first"]
        assert not leader._services_running
        assert not leader._started_service_count
        assert leader._heartbeat_task is None
        assert await coordinator.leader_id() is None
    finally:
        release.set()
        if closing is not None:
            await asyncio.gather(closing, return_exceptions=True)
        await leader.close()
        await asyncio.gather(opening, return_exceptions=True)
        await coordinator.close()


@pytest.mark.asyncio
async def test_lease_loss_racing_shutdown_does_not_restart_the_leader():
    coordinator = MemoryCoordinator()
    sleeping = asyncio.Event()
    restarted = asyncio.Event()
    steps = []

    class ObservedLoss(asyncio.Event):
        async def wait(self):
            if leader._services_running:
                sleeping.set()
            return await super().wait()

    async def start():
        steps.append("start")
        if len(steps) > 1:
            restarted.set()
        await asyncio.sleep(0)

    async def stop():
        steps.append("stop")

    leader = BackgroundLeaderSupervisor(
        coordinator, "desktop", start_callbacks=[start], stop_callbacks=[stop]
    )
    leader._leadership_lost = ObservedLoss()
    await leader.start()
    owner = leader._task
    assert owner is not None
    again = asyncio.create_task(restarted.wait())
    closing = None
    try:
        async with asyncio.timeout(2):
            await sleeping.wait()
        closing = asyncio.create_task(leader.close())
        # Queue the supervisor's shutdown and the failed lease notification
        # before the election loop can resume.
        await asyncio.sleep(0)
        leader._leadership_lost.set()
        done, _ = await asyncio.wait(
            {closing, again}, timeout=2, return_when=asyncio.FIRST_COMPLETED
        )
        assert closing in done and not restarted.is_set(), steps
        await closing
        assert steps == ["start", "stop"]
        assert owner.done() and leader._heartbeat_task is None
        assert await coordinator.leader_id() is None
    finally:
        again.cancel()
        owner.cancel()
        await asyncio.gather(owner, again, return_exceptions=True)
        if closing is not None:
            await closing
        await leader.close()
        await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("single_worker", [True, False])
async def test_cancelled_service_child_does_not_skip_other_shutdown_callbacks(single_worker):
    coordinator = MemoryCoordinator()
    ready = asyncio.Event()
    calls = []

    async def start():
        ready.set()

    async def stop_first():
        calls.append("first")

    async def stop_last():
        calls.append("last")
        child = asyncio.create_task(asyncio.sleep(3600))
        child.cancel()
        await child

    leader = BackgroundLeaderSupervisor(
        coordinator,
        "desktop",
        start_callbacks=[lambda: asyncio.sleep(0), start],
        stop_callbacks=[stop_first, stop_last],
        single_worker=single_worker,
    )
    await leader.start()
    try:
        await asyncio.wait_for(ready.wait(), timeout=2)
        await leader.close()
        assert calls == ["last", "first"]
        assert not leader._services_running
        assert leader._heartbeat_task is None
        assert await coordinator.leader_id() is None
    finally:
        leader.stop_callbacks = ()
        await leader.close()
        await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("swallow", [False, True])
@pytest.mark.parametrize("single_worker", [True, False])
async def test_shutdown_interrupts_partial_start_before_stopping_its_prefix(single_worker, swallow):
    entered = asyncio.Event()
    unlocked = asyncio.Event()
    complete = asyncio.Event()
    calls = []

    async def first():
        calls.append("starting")
        entered.set()
        try:
            await unlocked.wait()
            calls.append("running")
        except asyncio.CancelledError:
            if not swallow:
                raise
        finally:
            calls.append("returned")

    async def second():
        calls.append("second")
        complete.set()

    async def stop():
        calls.append("stopped")

    leader = BackgroundLeaderSupervisor(
        MemoryCoordinator(),
        "desktop",
        start_callbacks=[first, second],
        stop_callbacks=[stop, stop],
        single_worker=single_worker,
    )
    startup = asyncio.create_task(leader.start())
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        await asyncio.wait_for(leader.close(), timeout=2)
        unlocked.set()
        await asyncio.gather(startup, return_exceptions=True)
        assert calls == ["starting", "returned", "stopped"]
        assert not leader._services_running
        assert leader._started_service_count == 0
        await leader.start()
        await asyncio.wait_for(complete.wait(), timeout=2)
        await leader.close()
        assert calls[3:] == ["starting", "running", "returned", "second", "stopped", "stopped"]
    finally:
        unlocked.set()
        await asyncio.gather(startup, return_exceptions=True)
        await leader.close()


@pytest.mark.asyncio
async def test_two_desktop_starts_cannot_enter_the_same_service_twice():
    entered = asyncio.Event()
    unlocked = asyncio.Event()
    calls = []

    async def start():
        calls.append("start")
        entered.set()
        await unlocked.wait()

    async def stop():
        calls.append("stop")

    leader = BackgroundLeaderSupervisor(
        MemoryCoordinator(),
        "desktop",
        start_callbacks=[start],
        stop_callbacks=[stop],
        single_worker=True,
    )
    first = asyncio.create_task(leader.start())
    await asyncio.wait_for(entered.wait(), timeout=2)
    second = asyncio.create_task(leader.start())
    await asyncio.sleep(0)
    unlocked.set()
    await asyncio.wait_for(asyncio.gather(first, second), timeout=2)
    await leader.close()
    assert calls == ["start", "stop"]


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
        with pytest.raises(RuntimeError, match="stopping"):
            await leader.start()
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
