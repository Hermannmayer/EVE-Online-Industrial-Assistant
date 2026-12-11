"""回归验证 ShellWindow 细粒度信号、后台备份、定时器/线程清理与 SplashWindow 兜底淡出属性。"""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QObject, QTimer

from ui_qml.constants import NAV_TREE
from ui_qml.shell_window import ShellWindow, ShellWindowBridge
from ui_qml.splash_window import SplashScreen, _FallbackSplash

pytestmark = pytest.mark.ui


class _StubWindow(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._status_text = "就绪"
        self._progress_visible = False
        self._progress_value = 0
        self._progress_maximum = 0
        self._price_age_text = "价格: —"
        self._price_age_color = None
        self._update_regions = ["Jita"]
        self._auto_update_enabled = True
        self._pinned = False
        self._current_key = NAV_TREE[0][0]

    def current_page_key(self) -> str:
        return self._current_key

    def region_text(self) -> str:
        return "区域: Jita"

    def auto_update_text(self) -> str:
        return "每 30 分钟"

    def is_pinned(self) -> bool:
        return self._pinned


def test_bridge_fine_grained_signals_and_logo_cache(app, monkeypatch) -> None:
    stub = _StubWindow()
    bridge = ShellWindowBridge(stub)  # type: ignore[arg-type]

    counts = {"progress": 0, "status": 0, "nav": 0, "theme": 0, "state": 0}
    bridge.progressChanged.connect(lambda: counts.__setitem__("progress", counts["progress"] + 1))
    bridge.statusChanged.connect(lambda: counts.__setitem__("status", counts["status"] + 1))
    bridge.navChanged.connect(lambda: counts.__setitem__("nav", counts["nav"] + 1))
    bridge.themeChanged.connect(lambda: counts.__setitem__("theme", counts["theme"] + 1))
    bridge.stateChanged.connect(lambda: counts.__setitem__("state", counts["state"] + 1))

    bridge.notify_progress()
    assert counts == {"progress": 1, "status": 0, "nav": 0, "theme": 0, "state": 0}

    bridge.notify_status()
    bridge.notify_nav()
    assert counts == {"progress": 1, "status": 1, "nav": 1, "theme": 0, "state": 0}

    exists_calls = 0
    orig_exists = Path.exists

    def _counting_exists(path_obj: Path) -> bool:
        nonlocal exists_calls
        exists_calls += 1
        return orig_exists(path_obj)

    monkeypatch.setattr(Path, "exists", _counting_exists)
    first = bridge.logoSource
    second = bridge.logoSource
    assert first == second
    assert exists_calls == 1


def test_daily_backup_runs_in_background_thread(app, monkeypatch) -> None:
    done = threading.Event()
    caller_threads: list[int] = []

    monkeypatch.setattr("services.user_settings.get_backup_enabled", lambda: True)
    monkeypatch.setattr("services.user_settings.get_backup_keep", lambda: 5)

    def _fake_backup(*, keep: int) -> None:
        caller_threads.append(threading.get_ident())
        done.set()

    monkeypatch.setattr("services.db_backup.maybe_daily_backup", _fake_backup)

    win = ShellWindow.__new__(ShellWindow)
    from PySide6.QtQuick import QQuickView

    QQuickView.__init__(win)
    win._closing = False
    win._backup_worker = None

    win._maybe_daily_backup()
    assert done.wait(timeout=3.0)
    assert caller_threads and caller_threads[0] != threading.main_thread().ident
    if win._backup_worker is not None:
        win._backup_worker.wait(2000)
    app.processEvents()
    win.deleteLater()


def test_price_timer_delete_later_on_replace_and_stop(app) -> None:
    from PySide6.QtQuick import QQuickView

    win = ShellWindow.__new__(ShellWindow)
    QQuickView.__init__(win)
    win._price_timer = None
    win._update_interval_minutes = 30

    win._start_price_timer()
    first_timer = win._price_timer
    assert isinstance(first_timer, QTimer)

    with patch.object(first_timer, "deleteLater", wraps=first_timer.deleteLater) as mock_del:
        win._start_price_timer()
        assert mock_del.call_count == 1

    second_timer = win._price_timer
    assert second_timer is not None and second_timer is not first_timer
    with patch.object(second_timer, "deleteLater", wraps=second_timer.deleteLater) as mock_del2:
        win._stop_price_timer()
        assert mock_del2.call_count == 1
    assert win._price_timer is None
    win.deleteLater()


def test_splash_fallback_fade_uses_window_opacity(app) -> None:
    splash = SplashScreen.__new__(SplashScreen)
    from PySide6.QtCore import QObject

    QObject.__init__(splash)
    fallback = _FallbackSplash()
    splash._window = fallback
    splash._fade = None
    splash._on_done = lambda: None

    splash._fade_out()
    assert splash._fade is not None
    assert splash._fade.propertyName() == b"windowOpacity"
    splash._fade.stop()
    fallback.deleteLater()
    splash.deleteLater()
