"""Phase 1 全局领域事件总线 AppEventBus 与跨页联动的最小回归测试。"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

from PySide6.QtWidgets import QApplication

from services.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    AppEventBus,
    get_event_bus,
)


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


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


def test_shell_char_settings_accepted_emits_event_and_refreshes_pages(monkeypatch) -> None:
    _ensure_app()
    from ui_qml.shell_window import ShellWindow

    bus = get_event_bus()
    bus.clear()
    try:
        events: list[str] = []
        bus.subscribe(EVENT_CHAR_CONFIG_CHANGED, lambda _p: events.append(EVENT_CHAR_CONFIG_CHANGED))

        active_hooks = SimpleNamespace(on_shown=MagicMock(), refresh=MagicMock())
        industry_hooks = SimpleNamespace(refresh_display=MagicMock())
        estimate_hooks = SimpleNamespace(characterChanged=SimpleNamespace(emit=MagicMock()))
        ai_bridge = SimpleNamespace(refresh=MagicMock())

        fake_shell = SimpleNamespace(
            _current_key="query",
            _pages={
                "query": SimpleNamespace(hooks=active_hooks),
                "industry": SimpleNamespace(hooks=industry_hooks),
                "estimate": SimpleNamespace(hooks=estimate_hooks),
            },
            _ai_bridge=ai_bridge,
            _on_char_settings_accepted=lambda: ShellWindow._on_char_settings_accepted(fake_shell),
        )

        class _FakeCharDialog:
            def __init__(self, _parent=None) -> None:
                self.accepted = SimpleNamespace(connect=lambda fn: setattr(self, "_cb", fn))
                self._cb = None

            def exec(self) -> int:
                if self._cb is not None:
                    self._cb()
                return 1

        monkeypatch.setattr("ui_qml.bridge.char_settings_bridge.CharSettingsQmlDialog", _FakeCharDialog)
        ShellWindow.show_char_settings(fake_shell)

        assert events == [EVENT_CHAR_CONFIG_CHANGED]
        active_hooks.on_shown.assert_called_once_with()
        active_hooks.refresh.assert_called_once_with()
        industry_hooks.refresh_display.assert_called_once_with()
        estimate_hooks.characterChanged.emit.assert_called_once_with()
        ai_bridge.refresh.assert_called_once_with()
    finally:
        bus.clear()


def test_shell_price_update_done_emits_event() -> None:
    from ui_qml.shell_window import ShellWindow

    bus = get_event_bus()
    bus.clear()
    try:
        events: list[dict] = []
        bus.subscribe(EVENT_PRICES_UPDATED, lambda payload: events.append(payload))

        fake_shell = SimpleNamespace(
            _price_active=None,
            hide_progress=MagicMock(),
            _fire_price_callbacks=MagicMock(),
            _drain_price_queue=MagicMock(),
            _refresh_price_age=MagicMock(),
            _refresh_pages_after_price_update=MagicMock(),
            _check_and_notify_price_changes=MagicMock(),
        )
        ShellWindow._on_price_update_done(fake_shell, True, "done")
        assert events == [{"message": "done"}]
    finally:
        bus.clear()


def test_ai_bridge_subscribes_events_and_marshals_cross_thread(monkeypatch) -> None:
    app = _ensure_app()
    from services import inventory_manager
    from ui_qml.bridge.ai_bridge import AiBridge

    bus = get_event_bus()
    bus.clear()
    bridge = None
    try:
        hangar_calls: list[int] = []

        def _fake_hangars() -> list[dict]:
            hangar_calls.append(1)
            return [{"id": 1, "name": "主基地"}]

        monkeypatch.setattr(inventory_manager, "get_hangars", _fake_hangars)
        bridge = AiBridge()
        refreshes: list[int] = []
        monkeypatch.setattr(bridge, "refresh", lambda: refreshes.append(1))

        bus.publish(EVENT_HANGAR_CONFIG_CHANGED, {})
        bus.publish(EVENT_INVENTORY_CHANGED, {})
        bus.publish(EVENT_PLANS_CHANGED, {})

        worker = threading.Thread(target=lambda: bus.publish(EVENT_PRICES_UPDATED, {}))
        worker.start()
        worker.join()
        app.processEvents()

        assert len(hangar_calls) == 1
        assert len(refreshes) == 4
    finally:
        if bridge is not None:
            bridge.shutdown()
        bus.clear()


def test_inventory_and_industry_bridges_cross_page_events(monkeypatch) -> None:
    _ensure_app()
    from ui_qml.bridge.industry_bridge import IndustryBridge
    from ui_qml.bridge.inventory_bridge import InventoryBridge

    bus = get_event_bus()
    bus.clear()
    inv_bridge = None
    ind_bridge = None
    try:
        inv_bridge = InventoryBridge()
        bp_reloads: list[int] = []
        monkeypatch.setattr(inv_bridge, "loadBlueprints", lambda: bp_reloads.append(1))

        fake_page = SimpleNamespace(load_plans=MagicMock(), complete_all=MagicMock(), add_plan=MagicMock())
        ind_bridge = IndustryBridge(fake_page)

        plan_events: list[dict] = []
        bus.subscribe(EVENT_PLANS_CHANGED, lambda payload: plan_events.append(payload))

        # U4: 只读统计更新不发布变更事件；真正的写操作 addPlan 才发布 EVENT_PLANS_CHANGED
        ind_bridge.update_stats([{"status": "pending", "parallels": 1, "materials_ready": 1}])
        assert len(plan_events) == 0
        assert len(bp_reloads) == 0

        ind_bridge.addPlan("Tritanium")
        assert len(plan_events) == 1
        assert len(bp_reloads) == 1

        inv_events: list[dict] = []
        bus.subscribe(EVENT_INVENTORY_CHANGED, lambda payload: inv_events.append(payload))
        inv_bridge._items.set_rows([{"id": 99, "type_id": 34, "quantity": 10}])
        monkeypatch.setattr("services.inventory_manager.remove_item", lambda _item_id: None)
        inv_bridge.deleteItems([0])
        assert len(inv_events) == 1

        bus.publish(EVENT_CHAR_CONFIG_CHANGED, {})
        bus.publish(EVENT_HANGAR_CONFIG_CHANGED, {})
        assert fake_page.load_plans.call_count == 2
    finally:
        if ind_bridge is not None:
            ind_bridge.shutdown()
        if inv_bridge is not None:
            inv_bridge.shutdown()
        bus.clear()
