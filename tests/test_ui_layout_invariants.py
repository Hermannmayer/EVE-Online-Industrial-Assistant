"""UI 布局几何守卫与核心底座契约测试。

用离屏场景图自动守住以下硬不变量，避免易用性退化靠肉眼发现：
1. 1280×720 最小标准窗口下，全部 7 个主页面零非滚动横向溢出、零按钮文字纵向裁切、零控件被压扁。
2. PanelTable 在 250px 窄栏 + 6 列挂单场景下，每列宽度均 >= minColW 且自动启用横向滚动。
3. PulseIndexCards 注入 5 张含两位数涨跌幅与长提示的大盘卡片时，卡片高度自适应且零文字越界。
4. ThemeBridge.uiLayoutGet / uiLayoutSet 持久化读写分栏比例与侧栏折叠态。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem

from ui_qml.bridge.theme_bridge import ThemeBridge, theme_singleton

QML_ROOT = Path(__file__).resolve().parent.parent / "ui_qml" / "qml"


def _pump(ms: int = 120) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _safe_prop(item: QObject, name: str, default=None):
    try:
        return item.property(name)
    except Exception:
        return default


def _scan_geometry(item: QQuickItem, findings: list[tuple[str, str]]) -> None:
    if not isinstance(item, QQuickItem) or not item.isVisible() or item.opacity() == 0:
        return
    cls = item.metaObject().className()
    w, h = item.width(), item.height()
    parent = item.parentItem()
    pcls = parent.metaObject().className() if parent else ""

    # 跳过 MultiEffect 内部着色器扩散节点（阴影模糊天然超出源尺寸）
    if "MultiEffect" in pcls or "ShaderEffect" in cls or "QGfxSourceProxy" in cls:
        return

    if "Text" in cls and "TextInput" not in cls and "TextEdit" not in cls:
        ch = _safe_prop(item, "contentHeight")
        txt = str(_safe_prop(item, "text", "") or "").strip().replace("\n", " ")[:36]
        if txt and w > 0 and h > 0 and isinstance(ch, (int, float)) and ch > h + 3 and not item.clip():
            findings.append(("TEXT_V_OVERFLOW", f"'{txt}' ch={ch:.0f}>h={h:.0f} in {pcls.split('_')[0]}"))

    if any(k in cls for k in ("Button", "ComboBox", "CheckBox")) and w > 0:
        iw = item.implicitWidth()
        txt = str(_safe_prop(item, "text", "") or "").strip()[:24]
        if iw > w + 6 and txt:
            findings.append(("CTRL_SQUISHED", f"{cls.split('_')[0]} '{txt}' w={w:.0f}<iw={iw:.0f}"))

    gp = parent.parentItem() if parent is not None else None
    gpcls = gp.metaObject().className() if gp is not None else ""
    if parent and not any(
        k in pcls for k in ("Flickable", "ListView", "TableView", "ScrollView", "ContentItem", "Viewport", "Root")
    ) and not any(
        k in gpcls for k in ("Flickable", "ListView", "TableView")
    ):
        pw = parent.width()
        x = item.x()
        if pw > 20 and w > 8 and (x + w > pw + 6) and not parent.clip():
            obj = item.objectName() or cls.split("_")[0]
            findings.append(("CHILD_H_OVERFLOW", f"{obj} x+w={x + w:.0f}>pw={pw:.0f} in {pcls.split('_')[0]}"))

    for ch in item.childItems():
        _scan_geometry(ch, findings)


def test_theme_bridge_ui_layout_roundtrip():
    """uiLayoutGet / uiLayoutSet 能将分栏比例与折叠状态持久化到隔离的 settings.json。"""
    tb = ThemeBridge()
    assert tb.uiLayoutGet("query_dashboard.left", 0.22) == pytest.approx(0.22)
    tb.uiLayoutSet("query_dashboard.left", 0.275)
    tb.uiLayoutSet("shell.nav_collapsed", True)

    tb2 = ThemeBridge()
    assert tb2.uiLayoutGet("query_dashboard.left", 0.22) == pytest.approx(0.275)
    assert tb2.uiLayoutGet("shell.nav_collapsed", False) is True


@pytest.mark.ui
def test_all_pages_have_zero_layout_overflow_or_clipping_at_1280x720(app, mock_db):
    """1280×720 最小标准屏下，全部 7 个页面（按需懒加载）无横向溢出、无按钮文字纵向裁切、无控件挤压。"""
    from services import inventory_manager
    from ui_qml.constants import NAV_TREE
    from ui_qml.shell_window import ShellWindow

    with (
        patch.object(ShellWindow, "_init_price_check", lambda self: None),
        patch.object(inventory_manager, "init_db", lambda: None),
        patch.object(inventory_manager, "get_hangars", lambda: [{"id": 1, "name": "通用仓库"}]),
        patch.object(inventory_manager, "get_inventory_rows", lambda *_a, **_kw: []),
    ):
        win = ShellWindow()
        try:
            win.resize(1280, 720)
            win.show()
            _pump(200)

            nav_keys = [k for k, _label, _icon, _color in NAV_TREE]
            assert len(nav_keys) == 7, f"预期 7 个导航页，实际 {nav_keys}"
            all_issues: dict[str, list[tuple[str, str]]] = {}
            for key in nav_keys:
                assert win.navigate_to(key) is True, f"无法导航到页面 {key}"
                _pump(100)
                page_obj = win._pages[key]
                qitem = getattr(page_obj, "item", page_obj)
                findings: list[tuple[str, str]] = []
                if isinstance(qitem, QQuickItem):
                    _scan_geometry(qitem, findings)
                uniq = list(dict.fromkeys(findings))
                if uniq:
                    all_issues[key] = uniq

            assert len(win._pages) == 7, f"应装载全部 7 个页面，实际 {list(win._pages.keys())}"
            assert not all_issues, f"1280×720 布局几何不变量失败: {all_issues}"
        finally:
            win.close()
            _pump(80)


@pytest.mark.ui
def test_panel_table_narrow_pane_preserves_all_column_widths(app):
    """PanelTable 在 250px 窄栏 + 6 列挂单场景下，所有列宽 >= minColW 且自动启用横向滚动。"""
    engine = QQmlEngine()
    engine.addImportPath(str(QML_ROOT))
    engine.rootContext().setContextProperty("Theme", theme_singleton())

    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_ROOT / "components" / "PanelTable.qml")))
    assert not comp.isError(), [e.toString() for e in comp.errors()]

    obj = comp.createWithInitialProperties(
        {
            "width": 250,
            "height": 220,
            "headers": ["物品", "位次", "价格", "剩余·总量", "位置", "角色"],
            "ratios": [2.0, 1.3, 1.5, 1.3, 1.6, 1.6],
            "fitTexts": ["", "不在首位", "", "", "", ""],
        }
    )
    assert obj is not None
    try:
        min_col = int(obj.property("minColW"))
        raw_cw = obj.property("colWidths")
        col_widths = list(raw_cw.toVariant() if hasattr(raw_cw, "toVariant") else raw_cw)
        total_w = float(obj.property("totalContentW"))

        assert len(col_widths) == 6
        assert all(w >= min_col for w in col_widths), f"窄栏下存在列宽跌破保底 {min_col}: {col_widths}"
        assert total_w > 250, f"6 列总宽应触发横向滚动，实际 totalContentW={total_w}"
    finally:
        obj.deleteLater()


@pytest.mark.ui
def test_pulse_index_cards_no_text_overflow_with_long_data(app):
    """大盘指数卡片注入两位数涨跌幅与长提示时，卡片高度自适应且零文字越界。"""
    engine = QQmlEngine()
    engine.addImportPath(str(QML_ROOT))
    engine.rootContext().setContextProperty("Theme", theme_singleton())

    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_ROOT / "pages" / "market_pulse" / "PulseIndexCards.qml")))
    assert not comp.isError(), [e.toString() for e in comp.errors()]

    sample_cards = [
        {
            "key": f"idx_{i}",
            "label": "初级生产者价格指数 (MPPI)",
            "subtitle": "官方 MER 初级生产者篮子 · 成交额加权 · 42 种材料",
            "valueText": "1,284.56",
            "baseDate": "2026-09-01",
            "days": 90,
            "selected": i == 0,
            "hint": "样本覆盖率偏低（近 7 日缺 3 种低流动矿石）",
            "toolTipText": "完整说明",
            "chgs": [
                {"label": "1日", "text": "+12.3%", "token": "ACCENT_GREEN"},
                {"label": "7日", "text": "-15.8%", "token": "ACCENT_RED"},
                {"label": "30日", "text": "+24.1%", "token": "ACCENT_GREEN"},
                {"label": "90日", "text": "-8.4%", "token": "ACCENT_RED"},
            ],
        }
        for i in range(5)
    ]

    from PySide6.QtQuick import QQuickWindow

    win = QQuickWindow()
    win.resize(1000, 500)
    win.show()
    obj = comp.createWithInitialProperties(
        {
            "parent": win.contentItem(),
            "width": 1000,
            "pulse": {"cards": sample_cards},
        }
    )
    assert obj is not None
    try:
        _pump(120)
        findings: list[tuple[str, str]] = []
        _scan_geometry(obj, findings)
        assert not findings, f"大盘指数卡片存在文字溢出或挤压: {findings}"
    finally:
        obj.deleteLater()
        win.close()
