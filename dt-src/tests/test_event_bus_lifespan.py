"""Successive desktop lifespans must not strand the server on a closed loop."""

import asyncio

from deeptutor.events.event_bus import Event, EventBus, EventType


def test_restart_preserves_subscriptions_and_deliveries_across_loops(monkeypatch):
    monkeypatch.setattr(EventBus, "_instance", None)
    monkeypatch.setattr(EventBus, "_initialized", False)
    bus = EventBus()
    delivered = []

    async def handler(event):
        delivered.append(event.task_id)

    async def lifespan(name):
        await bus.start()
        await asyncio.sleep(0.01)
        await bus.publish(Event(EventType.SOLVE_COMPLETE, name, "", ""))
        await asyncio.wait_for(bus._task_queue.join(), 2)
        await bus.stop()

    bus.subscribe(EventType.SOLVE_COMPLETE, handler)
    asyncio.run(lifespan("first"))
    bus._task_queue.put_nowait(Event(EventType.SOLVE_COMPLETE, "between", "", ""))
    asyncio.run(lifespan("second"))
    assert delivered == ["first", "between", "second"]
