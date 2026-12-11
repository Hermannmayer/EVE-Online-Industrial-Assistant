"""验证共享 QQmlEngine 宿主与工业页关机及心跳守卫的回归测试。"""

from __future__ import annotations

from PySide6.QtCore import QThread
from shiboken6 import isValid

from ui_qml.host import QML_ROOT
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider
from ui_qml.views.industry.production_launcher import ProductionLauncher
from ui_qml.views.industry_view import IndustryPage
from ui_qml.views.procurement_tab import ProcurementDialog
from ui_qml.views.trade_cart_window import TradeCartController
from ui_qml.window_host import get_shared_qml_engine, reset_shared_qml_engine


def test_shared_qml_engine_singleton_and_icon_provider(app) -> None:
    """共享 QQmlEngine 为单例，自动注册 PhosphorIconProvider 与 QML_ROOT 导入路径。"""
    reset_shared_qml_engine()
    app.processEvents()

    e1 = get_shared_qml_engine()
    e2 = get_shared_qml_engine()
    assert e1 is e2
    assert isinstance(e1.imageProvider(PROVIDER_ID), PhosphorIconProvider)
    assert QML_ROOT.as_posix() in e1.importPathList()

    reset_shared_qml_engine()
    app.processEvents()
    e3 = get_shared_qml_engine()
    assert isValid(e3)
    assert e3 is not e1


def test_tool_windows_share_engine_with_isolated_context(app, mock_db) -> None:
    """三个独立工具窗复用同一个共享 QQmlEngine，且各自 bridge 上下文互不覆盖。"""
    reset_shared_qml_engine()
    app.processEvents()

    launcher = ProductionLauncher()
    procurement = ProcurementDialog()
    cart = TradeCartController()
    cart._build_window()
    try:
        shared = get_shared_qml_engine()
        assert launcher._engine is shared
        assert procurement._engine is shared
        assert cart._engine is shared
        assert launcher._context is not None
        assert procurement._context is not None
        assert cart._context is not None
        assert launcher._context.contextProperty("bridge") is launcher._bridge
        assert procurement._context.contextProperty("bridge") is procurement._bridge
        assert cart._context.contextProperty("bridge") is cart._bridge
    finally:
        launcher.dispose()
        procurement.dispose()
        cart.dispose()
        app.processEvents()

    assert isValid(get_shared_qml_engine())


class _DummyMain:
    def __init__(self, key: str = "industry", visible: bool = True) -> None:
        self._key = key
        self._visible = visible

    def current_page_key(self) -> str:
        return self._key

    def isVisible(self) -> bool:
        return self._visible


class _SlowWorker(QThread):
    def run(self) -> None:
        while not self.isInterruptionRequested():
            self.msleep(10)


def test_industry_page_shutdown_stops_timer_and_drops_workers(app, mock_db, monkeypatch) -> None:
    """IndustryPage.shutdown() 停掉 30s 心跳定时器并通过 drop_worker() 收尾在途线程。"""
    page = IndustryPage(_DummyMain())
    assert page._countdown_timer.isActive()

    dropped: list[QThread] = []
    import ui_qml.workers.lifecycle as lifecycle

    orig_drop = lifecycle.drop_worker

    def _spy_drop(worker, *, cancel=False, wait_ms=lifecycle.DEFAULT_WAIT_MS):
        dropped.append(worker)
        return orig_drop(worker, cancel=cancel, wait_ms=wait_ms)

    monkeypatch.setattr(lifecycle, "drop_worker", _spy_drop)

    worker = _SlowWorker()
    worker.start()
    page._recalc_worker = worker

    page.shutdown()

    assert not page._countdown_timer.isActive()
    assert page._recalc_worker is None
    assert worker in dropped
    assert not worker.isRunning()


def test_industry_page_countdown_skips_when_inactive(app, mock_db, monkeypatch) -> None:
    """页面不可见或非激活页时，30s 心跳跳过主线程同步重算。"""
    main = _DummyMain(key="warehouse", visible=True)
    page = IndustryPage(main)
    try:
        called = False

        def _fail_if_called():
            nonlocal called
            called = True
            return ()

        monkeypatch.setattr(page, "_recalc_settings_fp", _fail_if_called)

        page._on_countdown_tick()
        assert not called

        main._key = "industry"
        main._visible = False
        page._on_countdown_tick()
        assert not called
    finally:
        page.shutdown()
