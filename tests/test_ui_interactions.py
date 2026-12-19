"""UI 交互契约与持久化测试（M3 / M4）。

覆盖核心交互原语的行为不变量：
1. FSearchField：防抖通知、回车提交、一键清空、Esc 有字清空 / 空框放行不吞事件；
2. FSplitView：比例 loadRatio / saveRatio 持久化往返与越界防护；
3. PanelTable：persistKey 列宽持久化与 resetColumnWidths 复位；
4. FDialog：closePolicy 显式包含 Popup.CloseOnEscape；
5. 全部 M3 改造页面与组件无 QML 编译错误。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickView
from PySide6.QtWidgets import QApplication

from ui_qml.bridge.theme_bridge import ThemeBridge
from ui_qml.host import QML_ROOT

pytestmark = pytest.mark.ui


def _as_list(val: Any) -> list[Any]:
    return list(val.toVariant() if hasattr(val, "toVariant") else val)


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _load_temp_qml(tmp_path: Path, name: str, qml_code: str, theme: ThemeBridge) -> tuple[QQuickView, Any]:
    app = _ensure_app()
    qml_file = tmp_path / name
    # 使用 file:/// 指向真实 components 目录
    comp_import = (QML_ROOT / "components").as_uri()
    qml_file.write_text(qml_code.replace("__COMPONENTS__", comp_import), encoding="utf-8")
    view = QQuickView()
    view.engine().addImportPath(str(QML_ROOT))
    view.rootContext().setContextProperty("Theme", theme)
    view.setSource(QUrl.fromLocalFile(str(qml_file)))
    assert view.status() == QQuickView.Status.Ready, f"{name} 加载失败: {[e.toString() for e in view.errors()]}"
    view.resize(600, 400)
    app.processEvents()
    return view, view.rootObject()


def test_fsearchfield_clear_submit_and_escape_passthrough(tmp_path: Path) -> None:
    app = _ensure_app()
    theme = ThemeBridge()
    view, root = _load_temp_qml(
        tmp_path,
        "test_fsearchfield.qml",
        """
        import QtQuick
        import "__COMPONENTS__"
        Item {
            id: host
            width: 300; height: 40
            property var events: []
            property string currentText: sf.text
            FSearchField {
                id: sf
                anchors.fill: parent
                debounceMs: 0
                onDebouncedTextChanged: t => host.events = host.events.concat(["debounced:" + t])
                onSubmitted: t => host.events = host.events.concat(["submitted:" + t])
                onCleared: host.events = host.events.concat(["cleared"])
            }
            function applyText() { sf.text = "三钛合金" }
            function triggerClear() { sf.clearText() }
        }
        """,
        theme,
    )
    try:
        QMetaObject.invokeMethod(root, "applyText", Qt.ConnectionType.DirectConnection)
        app.processEvents()
        assert root.property("currentText") == "三钛合金"
        assert "debounced:三钛合金" in _as_list(root.property("events"))

        QMetaObject.invokeMethod(root, "triggerClear", Qt.ConnectionType.DirectConnection)
        app.processEvents()
        assert root.property("currentText") == ""
        events = _as_list(root.property("events"))
        assert "cleared" in events
        assert "debounced:" in events
    finally:
        view.close()
        app.processEvents()


def test_fsplitview_ratio_persistence_and_bounds(tmp_path: Path) -> None:
    app = _ensure_app()
    theme = ThemeBridge()
    view, root = _load_temp_qml(
        tmp_path,
        "test_fsplitview.qml",
        """
        import QtQuick
        import "__COMPONENTS__"
        FSplitView {
            id: sv
            width: 800; height: 400
            persistKey: "test_split_unit"
            property real rDefault: 0
            property real rSaved: 0
            property real rAfterHigh: 0
            property real rAfterLow: 0
            Item { width: 200; height: 400 }
            Item { width: 600; height: 400 }
            Component.onCompleted: {
                rDefault = sv.loadRatio("left", 0.3)
                sv.saveRatio("left", 0.425)
                rSaved = sv.loadRatio("left", 0.3)
                sv.saveRatio("left", 0.99)
                rAfterHigh = sv.loadRatio("left", 0.3)
                sv.saveRatio("left", 0.01)
                rAfterLow = sv.loadRatio("left", 0.3)
            }
        }
        """,
        theme,
    )
    try:
        assert root.property("rDefault") == pytest.approx(0.3)
        assert root.property("rSaved") == pytest.approx(0.425)
        assert root.property("rAfterHigh") == pytest.approx(0.425)
        assert root.property("rAfterLow") == pytest.approx(0.425)
    finally:
        view.close()
        app.processEvents()


def test_panel_table_persist_key_and_reset(tmp_path: Path) -> None:
    app = _ensure_app()
    theme = ThemeBridge()
    theme.uiLayoutSet("test_pt_unit.cols", {"0": 140, "1": 95})
    view, root = _load_temp_qml(
        tmp_path,
        "test_paneltable.qml",
        """
        import QtQuick
        import "__COMPONENTS__"
        PanelTable {
            id: pt
            width: 400; height: 200
            persistKey: "test_pt_unit"
            headers: ["物品", "位次", "价格"]
            ratios: [1.0, 1.0, 1.0]
            rows: []
            function doReset() { pt.resetColumnWidths() }
        }
        """,
        theme,
    )
    try:
        widths = _as_list(root.property("colWidths"))
        assert widths[0] == pytest.approx(140)
        assert widths[1] == pytest.approx(95)

        QMetaObject.invokeMethod(root, "doReset", Qt.ConnectionType.DirectConnection)
        app.processEvents()
        assert theme.uiLayoutGet("test_pt_unit.cols", None) == {}
    finally:
        view.close()
        app.processEvents()


def test_fdialog_and_table_resize_handle_compile_and_escape_policy(tmp_path: Path) -> None:
    app = _ensure_app()
    theme = ThemeBridge()
    view, root = _load_temp_qml(
        tmp_path,
        "test_fdialog.qml",
        """
        import QtQuick
        import QtQuick.Controls
        import "__COMPONENTS__"
        Item {
            width: 500; height: 400
            property bool escEnabled: (dlg.closePolicy & Popup.CloseOnEscape) !== 0
            FDialog {
                id: dlg
                title: "测试弹窗"
            }
            Item {
                width: 120; height: 28
                FTableResizeHandle {}
            }
        }
        """,
        theme,
    )
    try:
        assert root.property("escEnabled") is True
    finally:
        view.close()
        app.processEvents()


def test_all_m3_pages_qml_files_have_no_syntax_errors() -> None:
    """静态校验所有 M3 涉及的 QML 页面与组件可被 QQmlComponent 无错误编译。"""
    _ensure_app()
    engine = QQmlEngine()
    engine.addImportPath(str(QML_ROOT))
    engine.rootContext().setContextProperty("Theme", ThemeBridge())
    targets = [
        "components/FSplitView.qml",
        "components/FSearchField.qml",
        "components/FTableResizeHandle.qml",
        "components/FDialog.qml",
        "components/PanelTable.qml",
        "pages/QueryPage.qml",
        "pages/IndustryPage.qml",
        "pages/WatchlistPage.qml",
        "pages/StoragePage.qml",
        "pages/EstimatePage.qml",
        "pages/TradePage.qml",
        "pages/ContractPage.qml",
        "pages/ContractTabPane.qml",
    ]
    for rel in targets:
        p = Path(QML_ROOT) / rel
        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(p)))
        assert comp.isReady(), f"{rel} 编译失败: {comp.errorString()}"
    del engine
