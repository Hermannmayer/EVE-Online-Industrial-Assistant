"""Phase 0 UI 壳层、桥接、跨页行情联动与快捷键守卫的最小回归测试。"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_complete_one_plan_uses_fmessage_dialog(monkeypatch) -> None:
    import ui_qml.bridge.complete_guard as complete_guard
    import ui_qml.bridge.complete_plans_bridge as complete_plans_bridge
    import ui_qml.views.industry.complete_plans_dialog as mod

    assert not hasattr(mod, "QMessageBox")

    class _FakeDialog:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_hangar_id(self) -> int:
            return 1

    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(complete_plans_bridge, "CompletePlansQmlDialog", _FakeDialog)
    monkeypatch.setattr(complete_guard, "confirm_bp_shortfall", lambda *_args: False)
    monkeypatch.setattr("services.inventory_manager.get_hangars", lambda: [])
    monkeypatch.setattr("services.user_settings.get_default_hangar_id", lambda *_args: 1)
    monkeypatch.setattr(
        mod.FMessageDialog,
        "warning",
        staticmethod(lambda _parent, title, detail: calls.append(("warning", f"{title}:{detail}"))),
    )
    monkeypatch.setattr(
        mod.FMessageDialog,
        "information",
        staticmethod(lambda _parent, title, detail: calls.append(("information", f"{title}:{detail}"))),
    )

    monkeypatch.setattr(
        mod,
        "complete_plans",
        lambda *_args, **_kwargs: {"completed": 0, "failed": ["A"], "failed_reasons": ["库存不足"]},
    )
    assert mod.complete_one_plan(None, {"id": 1}) is None
    assert calls[-1] == ("warning", "下线失败:库存不足")

    monkeypatch.setattr(
        mod,
        "complete_plans",
        lambda *_args, **_kwargs: {"completed": 1, "shortfalls": [{"name": "A", "gap": 2}], "notices": ["缺口 2"]},
    )
    assert mod.complete_one_plan(None, {"id": 1}) is not None
    assert calls[-1] == ("information", "下线完成（有流程缺口）:缺口 2")


def test_qml_page_holds_context_and_binds_destroyed_shutdown(monkeypatch, tmp_path) -> None:
    _ensure_app()
    import ui_qml.registry as reg

    qml_dir = tmp_path / "qml"
    qml_dir.mkdir()
    (qml_dir / "Dummy.qml").write_text("import QtQuick\nItem {}\n", encoding="utf-8")
    monkeypatch.setattr(reg, "QML_ROOT", qml_dir)

    shutdown_calls: list[str] = []

    class _Hooks(QObject):
        def shutdown(self) -> None:
            shutdown_calls.append("called")

    hooks = _Hooks()
    bridge_obj = QObject()
    spec = reg.PageSpec(
        qml_file="Dummy.qml",
        context={"bridge": bridge_obj},
        object_name="dummy_page",
        hooks=hooks,
    )
    monkeypatch.setattr(reg, "build_page_spec", lambda _key, _shell: spec)

    engine = QQmlEngine()
    parent_item = QQuickItem()
    page = reg.build_qml_page("dummy", object(), engine, parent_item)
    assert page is not None
    assert page.qml_context is not None
    assert page.qml_context.parent() is page.item
    assert page.context_objects == {"bridge": bridge_obj}

    page.item.destroyed.emit()
    assert shutdown_calls == ["called"]


def test_replace_order_groups_rolls_back_delete_on_insert_failure(monkeypatch) -> None:
    import ui_qml.bridge.query_dashboard_bridge as mod

    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE open_orders ("
        "order_id INTEGER PRIMARY KEY, is_buy INTEGER, price REAL, volume_total INTEGER, "
        "volume_remain INTEGER, location_id INTEGER, location_name TEXT, type_id INTEGER, "
        "type_name TEXT, issued TEXT, duration INTEGER, char_id INTEGER, is_corp INTEGER, imported_at TEXT)"
    )
    db.execute(
        "INSERT INTO open_orders VALUES (101, 1, 10.0, 5, 5, 60003760, 'Jita', 34, 'Tritanium', '2026-01-01', 90, 1, 0, '2026-01-01')"
    )
    db.commit()

    @contextmanager
    def _fake_conn():
        with db:
            yield db

    monkeypatch.setattr(mod, "_user_conn", _fake_conn)
    bridge = mod.QueryDashboardBridge.__new__(mod.QueryDashboardBridge)

    bad_records = [{"order_id": 202}]
    try:
        bridge._replace_order_groups({(1, 0)}, bad_records)
    except KeyError:
        pass

    rows = db.execute("SELECT order_id FROM open_orders").fetchall()
    assert rows == [(101,)]


def test_wait_worker_queued_connection_completes_cleanly() -> None:
    _ensure_app()
    from ui_qml.bridge.review_bridge import _wait_worker

    class _FastWorker(QThread):
        finished_signal = Signal(dict)
        error_signal = Signal(str)

        def run(self) -> None:
            self.finished_signal.emit({"ok": True, "count": 3})

    worker = _FastWorker()
    payload = _wait_worker(worker, None, "测试解析")
    assert payload == {"ok": True, "count": 3}


def test_save_refreshed_prices_uses_lock_and_invalidates_scoring_cache(monkeypatch, tmp_path) -> None:
    import services.price_refresh_service as prs
    import services.scoring_service as scoring_mod

    db_file = tmp_path / "market.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(prs, "MKT_DB", str(db_file))

    lock_entered = False

    class _FakeLock:
        async def __aenter__(self):
            nonlocal lock_entered
            lock_entered = True
            return self

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(prs, "get_db_write_lock", lambda alias: _FakeLock() if alias == "market" else None)

    invalidated: list[str] = []
    monkeypatch.setattr(scoring_mod, "invalidate_cache", lambda: invalidated.append("module"))
    fake_scoring = SimpleNamespace(invalidate_cache=lambda: invalidated.append("instance"))
    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(scoring_service=lambda: fake_scoring))

    written = asyncio.run(
        prs.save_refreshed_prices({34: {"buy_price": 4.5, "sell_price": 5.0, "buy_volume": 100, "sell_volume": 200}})
    )
    assert written == 1
    assert lock_entered is True
    assert invalidated == ["module", "instance"]


def test_shell_on_price_update_done_refreshes_all_linked_pages(monkeypatch) -> None:
    from ui_qml.shell_window import ShellWindow

    detail = SimpleNamespace(reload=MagicMock())
    dashboard = SimpleNamespace(refresh=MagicMock())
    query_hooks = SimpleNamespace(detail=detail, dashboard=dashboard)

    pulse_bridge = SimpleNamespace(refresh=MagicMock())
    watchlist_hooks = SimpleNamespace(refresh=MagicMock(), _pulse=pulse_bridge)
    industry_hooks = SimpleNamespace(refresh_display=MagicMock())
    ai_bridge = SimpleNamespace(refresh=MagicMock())

    fake_shell = SimpleNamespace(
        _price_active=None,
        _ai_bridge=ai_bridge,
        _pages={
            "query": SimpleNamespace(hooks=query_hooks),
            "watchlist": SimpleNamespace(hooks=watchlist_hooks),
            "industry": SimpleNamespace(hooks=industry_hooks),
        },
        hide_progress=MagicMock(),
        _fire_price_callbacks=MagicMock(),
        _drain_price_queue=MagicMock(),
        _refresh_price_age=MagicMock(),
        _check_and_notify_price_changes=MagicMock(),
        _refresh_pages_after_price_update=lambda: ShellWindow._refresh_pages_after_price_update(fake_shell),
    )

    monkeypatch.setattr("services.scoring_service.invalidate_cache", lambda: None)
    monkeypatch.setattr(
        "ui_qml.shell_window.get_container",
        lambda: SimpleNamespace(scoring_service=lambda: SimpleNamespace(invalidate_cache=lambda: None)),
    )

    ShellWindow._on_price_update_done(fake_shell, True, "ok")

    detail.reload.assert_called_once_with()
    dashboard.refresh.assert_called_once_with()
    watchlist_hooks.refresh.assert_called_once_with()
    pulse_bridge.refresh.assert_called_once_with(force=True)
    industry_hooks.refresh_display.assert_called_once_with()
    ai_bridge.refresh.assert_called_once_with()


def test_qml_shortcuts_have_visible_guard() -> None:
    pulse_qml = Path("ui_qml/qml/pages/MarketPulsePane.qml").read_text(encoding="utf-8")
    detail_qml = Path("ui_qml/qml/pages/watchlist/WatchlistDetailPane.qml").read_text(encoding="utf-8")
    assert "enabled: page.visible &&" in pulse_qml
    assert "enabled: pane.visible && pane.expandedChart !== \"\"" in detail_qml
