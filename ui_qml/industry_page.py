"""工业页的 QML 组装规格（阶段 5 / 批次 5；批次 7.4 退役了 Widgets 回退宿主）。

完整说明见 docs/dev/module-notes.md 的 ui_qml/industry_page.py 一节。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ui_qml.registry import PageSpec

if TYPE_CHECKING:
    from ui_qml.views.industry_view import IndustryPage

__all__ = [
    "INDUSTRY_QML",
    "build_industry_spec",
    "industry_spec",
]

#: QML 页面路径（相对 ui_qml/qml/）
INDUSTRY_QML = "pages/IndustryPage.qml"


def industry_spec(controller: IndustryPage) -> PageSpec:
    """工业页的组装规格：两个 context property + 控制器作为钩子实现者。"""
    return PageSpec(
        INDUSTRY_QML,
        {"bridge": controller.bridge, "planTableBridge": controller.plan_table_bridge},
        object_name="industry_page_qml",
        hooks=controller,
    )


def build_industry_spec(shell: Any) -> PageSpec:
    """注册表页工厂：造控制器，返回组装规格 —— **不碰宿主**。

    QML 外壳把规格实例化成 `Item`（`build_qml_page`），控制器只提供两个桥与钩子实现。
    """
    from ui_qml.views.industry_view import IndustryPage

    return industry_spec(IndustryPage(shell))
