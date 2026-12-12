from __future__ import annotations

import asyncio

from jarvis.events import Event, EventBus


def test_event_has_id_and_timestamp() -> None:
    event = Event(type="ping")
    assert event.id and len(event.id) == 32
    assert event.ts.endswith("+00:00")


async def test_publish_reaches_every_subscriber() -> None:
    bus = EventBus()
    async with bus.subscribe() as first, bus.subscribe() as second:
        bus.publish("chat.completed", content="hi")
        for queue in (first, second):
            event = queue.get_nowait()
            assert event.type == "chat.completed"
            assert event.payload == {"content": "hi"}


async def test_unsubscribe_stops_delivery() -> None:
    bus = EventBus()
    async with bus.subscribe() as queue:
        assert bus.subscriber_count == 1
    assert bus.subscriber_count == 0
    bus.publish("ignored")
    assert queue.empty()


async def test_slow_subscriber_drops_instead_of_blocking() -> None:
    bus = EventBus(queue_size=1)
    async with bus.subscribe() as queue:
        bus.publish("one")
        bus.publish("two")
        assert queue.qsize() == 1
        assert bus.dropped == 1
        assert queue.get_nowait().type == "one"  # oldest kept, newest dropped


async def test_publisher_works_without_subscribers() -> None:
    bus = EventBus()
    event = bus.publish("noop")
    assert event.type == "noop"
    assert bus.dropped == 0


async def test_subscribe_is_awaitable_after_fanout() -> None:
    bus = EventBus()
    async with bus.subscribe() as queue:
        bus.publish("first")
        event = await asyncio.wait_for(queue.get(), timeout=1)
        assert event.type == "first"
