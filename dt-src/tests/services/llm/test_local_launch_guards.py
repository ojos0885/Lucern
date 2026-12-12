import asyncio
import threading
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.runtime.heavy_engine_mutex import LocalHeavyEngineMutex
from deeptutor.services.llm import local_llama_supervisor as supervisor


@pytest.fixture
def launch(monkeypatch):
    mutex = LocalHeavyEngineMutex()
    monkeypatch.setattr(supervisor, "get_heavy_engine_mutex", lambda: mutex)
    monkeypatch.setattr(supervisor, "_find_free_loopback_port", lambda: 12345)
    monkeypatch.setattr(supervisor, "_process_rss_mb", lambda pid: 0)
    monkeypatch.setattr(supervisor.LocalLlamaSupervisor, "_ensure_hooks_registered", lambda self: None)
    sup = supervisor.LocalLlamaSupervisor()
    paths = NS(est_ram_bytes=1024, engine_pack_id="engine", model_alias="fixture", is_vlm=False, active_ctx=256)
    monkeypatch.setattr(sup, "_resolve_launch_paths", lambda *a, **kw: paths)
    monkeypatch.setattr(sup, "_build_launch_argv", lambda *a: [])
    monkeypatch.setattr(sup, "_check_memory_admission", Mock())
    monkeypatch.setattr(sup, "_ensure_watchdog_running", Mock())
    monkeypatch.setattr(sup, "_wait_for_health", AsyncMock())
    children = []

    def spawn(*args):
        child = Mock(pid=1234)
        child.poll.return_value = None
        child.terminate.side_effect = lambda: setattr(child.poll, "return_value", 0)
        children.append((child, Mock()))
        return children[-1]

    monkeypatch.setattr(sup, "_spawn_process", spawn)
    return sup, mutex, children


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["spawn", "health", "port"])
async def test_cancelled_launch_reaps_late_child_job_and_mutex(launch, monkeypatch, when):
    sup, mutex, children = launch
    entered = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    spawn = sup._spawn_process

    def delayed_spawn(*args):
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(3)
        return spawn(*args)

    async def health(*args):
        entered.set()
        await asyncio.Future()

    with monkeypatch.context() as mp:
        if when == "port":
            mp.setattr(supervisor, "_find_free_loopback_port", Mock(side_effect=OSError("busy")))
            with pytest.raises(supervisor.LlamaLaunchError):
                await sup.start("A")
        else:
            if when == "spawn":
                mp.setattr(sup, "_spawn_process", delayed_spawn)
            else:
                mp.setattr(sup, "_wait_for_health", health)
            task = asyncio.create_task(sup.start("A"))
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            await asyncio.sleep(0)
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
            proc, job = children[0]
            assert proc.poll() == 0
            job.close.assert_called_once()
    assert mutex.current_owner() is None and sup._proc is None and sup._win_job is None
    assert (await asyncio.wait_for(sup.start("A"), 2))["status"] == "ready"
    await sup.stop()


@pytest.mark.asyncio
async def test_rejected_swap_keeps_a_ready_and_c_cannot_deadlock(launch):
    sup, mutex, children = launch
    await sup.start("A")
    sup._check_memory_admission.side_effect = supervisor.LlamaLaunchError("memory", "busy")
    with pytest.raises(supervisor.LlamaLaunchError):
        await sup.start("B")
    assert sup.state == "ready" and mutex.current_owner() == "A"
    assert children[0][0].poll() is None
    sup._check_memory_admission.side_effect = None
    assert (await asyncio.wait_for(sup.start("C"), 2))["pack_id"] == "C"
    children[0][1].close.assert_called_once()
    await asyncio.gather(sup.stop(), sup._on_pack_uninstall("C"))
    children[1][1].close.assert_called_once()
    assert mutex.current_owner() is None


@pytest.mark.asyncio
async def test_stop_during_eviction_invalidates_waiting_launch(launch):
    sup, mutex, children = launch
    entered, finish = asyncio.Event(), asyncio.Event()

    async def previous():
        entered.set()
        await finish.wait()

    await mutex.acquire("other", 1, previous)
    task = asyncio.create_task(sup.start("A"))
    await asyncio.wait_for(entered.wait(), 2)
    await asyncio.wait_for(sup.stop(), 2)
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 2)
    assert not children and mutex.current_owner() is None
