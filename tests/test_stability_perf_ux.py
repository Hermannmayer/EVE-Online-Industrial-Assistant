"""稳定性、启动防白屏、设置弹窗防卡顿/防截断、转场遮罩与后台日志降噪回归测试。"""

from __future__ import annotations

import logging
import weakref
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_QML_ROOT = _ROOT / "ui_qml" / "qml"


def test_theme_listener_remove_has_no_strong_reference_cycle() -> None:
    """回归：add_theme_listener 返回的移除句柄不得强引用绑定方法，否则 QmlDialog 会落入循环 GC。"""
    from ui_qml.theme import registry as theme

    class _DummyDialog:
        def __init__(self) -> None:
            self.called = 0
            self._remove = theme.add_theme_listener(self._on_theme)

        def _on_theme(self) -> None:
            self.called += 1

    dlg = _DummyDialog()
    ref = weakref.ref(dlg)
    assert ref() is not None
    # 无循环引用时，删掉唯一强引用即可立即按引用计数回收（不依赖后台线程触发循环 GC）
    del dlg
    assert ref() is None


def test_splash_qml_no_blinding_white_flash() -> None:
    """回归：启动画面不得再使用纯白高不透明过曝幕布（避免主窗构建期冻结成白屏）。"""
    src = (_QML_ROOT / "shell" / "Splash.qml").read_text(encoding="utf-8")
    assert "color: Theme.isDark ? Theme.textBright : Theme.primary" not in src
    assert "to: 0.72" not in src


def test_char_config_missing_logs_debug_not_info(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """回归：角色配置文件不存在属于常态，不得在 INFO 级别刷屏。"""
    from services.char_config_validator import load_char_config

    missing = tmp_path / "no_such_char.json"
    with caplog.at_level(logging.DEBUG, logger="eve-assistant"):
        cfg = load_char_config(str(missing))
    assert isinstance(cfg, dict)
    info_msgs = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.INFO and "配置文件不存在" in r.getMessage()
    ]
    debug_msgs = [
        r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG and "配置文件不存在" in r.getMessage()
    ]
    assert not info_msgs
    assert debug_msgs


def test_getprices_empty_history_logged_at_debug_not_warning() -> None:
    """回归：市场历史单条为空/404 降级为 debug，汇总行上报跳过总数。"""
    src = (_ROOT / "services" / "importers" / "getprices.py").read_text(encoding="utf-8")
    assert 'log.warning("市场历史为空/404' not in src
    assert 'log.debug("市场历史为空/404，跳过 type=%s region=%s", tid, rid)' in src
    assert "空/404 跳过 %s 条" in src


@pytest.mark.ui
def test_rhine_transition_overlay_snaps_opaque_curtain_on_trigger(qapp) -> None:
    """回归：切页转场 trigger() 必须在第 0 帧立即拉起不透明幕布遮罩，再揭幕露出新页面。"""
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    from ui_qml.bridge.theme_bridge import CONTEXT_NAME, ThemeBridge
    from ui_qml.theme import registry as theme

    orig = theme.current_theme()
    try:
        theme.apply_theme("rhine-lab-dark")
        theme.set_rhine_option("transition", "iris")
        engine = QQmlEngine()
        bridge = ThemeBridge()
        engine.rootContext().setContextProperty(CONTEXT_NAME, bridge)

        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(_QML_ROOT / "shell" / "RhineTransitionOverlay.qml")))
        assert not comp.isError(), [e.toString() for e in comp.errors()]
        item: Any = comp.create()
        assert item is not None
        item.setProperty("width", 1200)
        item.setProperty("height", 760)

        item.trigger("query")
        assert bool(item.property("active")) is True
        assert item.property("statusLabel") == "RHINE LAB · QUERY"

        item.deleteLater()
        bridge.detach()
        qapp.processEvents()
    finally:
        theme.apply_theme(orig)


@pytest.mark.ui
def test_settings_dialog_lazy_tabs_and_ai_buttons_not_clipped(qapp) -> None:
    """回归：设置弹窗默认惰性装载非当前页签，且 AI 页签右侧按钮在默认尺寸下完全可见不截断。"""
    from PySide6.QtQuick import QQuickItem

    from ui_qml.bridge.settings_bridge import SettingsQmlDialog

    mw = SimpleNamespace(
        _update_interval_minutes=30,
        _auto_update_enabled=False,
        _on_theme_changed=lambda: None,
    )

    # 1) 默认打开 Tab 0：非当前页签（外观/备份/AI）尚未装载
    dlg0 = SettingsQmlDialog(mw, initial_tab=0)
    try:
        assert dlg0.width() >= 680
        assert dlg0.height() >= 580
        root0 = dlg0._host.rootObject()
        assert root0 is not None
        assert bool(root0.property("appearanceLoaded")) is False
        assert bool(root0.property("backupLoaded")) is False
        assert bool(root0.property("aiLoaded")) is False
    finally:
        dlg0.close()
        dlg0.deleteLater()
        qapp.processEvents()

    # 2) 直接打开 Tab 4（AI 页签）：AI 页签已装载，且「检测本地模型」「获取模型」按钮均不超出右边界
    dlg_ai = SettingsQmlDialog(mw, initial_tab=4)
    try:
        dlg_ai.show()
        qapp.processEvents()
        root_ai = dlg_ai._host.rootObject()
        assert root_ai is not None
        assert bool(root_ai.property("aiLoaded")) is True
        qapp.processEvents()

        detect_btn = root_ai.findChild(QQuickItem, "aiDetectLocal")
        fetch_btn = root_ai.findChild(QQuickItem, "aiFetchModels")
        assert detect_btn is not None, "未找到 aiDetectLocal 按钮"
        assert fetch_btn is not None, "未找到 aiFetchModels 按钮"

        root_w = float(root_ai.width())
        for name, btn in (("aiDetectLocal", detect_btn), ("aiFetchModels", fetch_btn)):
            pos = btn.mapToItem(root_ai, 0.0, 0.0)
            right_edge = float(pos.x()) + float(btn.width())
            assert right_edge <= root_w + 1.0, f"{name} 右边界 {right_edge:.1f} 超出弹窗宽度 {root_w:.1f}"
    finally:
        dlg_ai.close()
        dlg_ai.deleteLater()
        qapp.processEvents()
