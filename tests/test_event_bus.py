"""全局领域事件总线 AppEventBus 的最小回归测试。"""

from __future__ import annotations

from services.infra.event_bus import (
    EVENT_PRICES_UPDATED,
    AppEventBus,
    get_event_bus,
)


def test_event_bus_pubsub_isolation_unsubscribe_and_clear() -> None:
    bus = get_event_bus()
    assert bus is get_event_bus()
    bus.clear()
    try:
        received: list[dict] = []

        def _broken(_payload: dict) -> None:
            raise RuntimeError("boom")

        def _ok(payload: dict) -> None:
            received.append(payload)

        bus.subscribe(EVENT_PRICES_UPDATED, _broken)
        unsub = bus.subscribe(EVENT_PRICES_UPDATED, _ok)
        bus.publish(EVENT_PRICES_UPDATED, {"count": 2})
        assert received == [{"count": 2}]

        unsub()
        bus.publish(EVENT_PRICES_UPDATED, {"count": 3})
        assert received == [{"count": 2}]

        bus.clear()
        local_bus = AppEventBus()
        assert local_bus is not bus
    finally:
        bus.clear()
