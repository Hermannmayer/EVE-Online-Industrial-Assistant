"""贸易购物车 —— 窗口宿主控制器（业务逻辑已下沉至 `services.trade_cart_service`）。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
from PySide6.QtQuick import QQuickWindow

from services.trade_cart_service import MODE_LABELS, TradeCartService, group_key_of, group_label_of
from ui_qml.icon_cache import icon_url
from ui_qml.pin_utils import apply_window_pin, reassert_pin

__all__ = ["MODE_LABELS", "TradeCartController", "group_key_of", "group_label_of"]

_QML_FILE = "pages/TradeCartWindow.qml"


class TradeCartController(QObject):
    """购物车窗口宿主，业务状态与持久化委托给 `TradeCartService`。"""

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._window: QQuickWindow | None = None
        self._engine: QQmlEngine | None = None
        self._component: QQmlComponent | None = None
        self._context: QQmlContext | None = None
        self._bridge: Any = None
        self._service = TradeCartService(icon_resolver=icon_url)
        self._pinned = False
        self._hint = ""
        self._service.load()

    @property
    def _items(self) -> list[dict]:
        return self._service._items

    @property
    def _groups(self) -> list[dict]:
        return self._service._groups

    def groups(self) -> list[dict]:
        return self._service.groups()

    def totals(self) -> dict:
        return self._service.totals()

    def count(self) -> int:
        return self._service.count()

    def add(self, row: dict) -> str:
        changed, message = self._service.add(row)
        if changed:
            self.changed.emit()
        return message

    def set_qty(self, group_index: int, row_index: int, qty: int) -> None:
        if self._service.set_qty(group_index, row_index, qty):
            self.changed.emit()

    def toggle_purchased(self, group_index: int, row_index: int) -> None:
        if self._service.toggle_purchased(group_index, row_index):
            self.changed.emit()

    def remove(self, group_index: int, row_index: int) -> None:
        name = self._service.remove(group_index, row_index)
        if name is None:
            return
        self._hint = f"已移除 {name}"
        self.changed.emit()

    def clear_purchased(self) -> None:
        removed = self._service.clear_purchased()
        if removed <= 0:
            return
        self._hint = f"已清理 {removed} 项已购买"
        self.changed.emit()

    def copy_name(self, group_index: int, row_index: int) -> None:
        item = self._service.locate(group_index, row_index)
        if item is None:
            return
        text = item.get("zh") or item.get("en") or str(item.get("type_id"))
        QGuiApplication.clipboard().setText(str(text))
        self._hint = f"已复制: {text}"
        self.changed.emit()

    def _load(self) -> None:
        self._service.load()

    def _save(self) -> None:
        self._service.save()

    def _rebuild(self) -> None:
        self._service.rebuild(icon_resolver=icon_url)

    def show(self) -> None:
        if self._window is None:
            self._build_window()
        if self._window is not None:
            self._window.show()
            self._window.raise_()
            self._window.requestActivate()
            reassert_pin(self._window, self._pinned)

    def _build_window(self) -> None:
        """实例化 `TradeCartWindow.qml`（根元素是 `Window`）。"""
        from ui_qml.bridge.trade_cart_bridge import TradeCartBridge
        from ui_qml.window_host import create_qml_window

        bridge = TradeCartBridge(self, self)
        window, component, ctx, engine = create_qml_window(_QML_FILE, bridge=bridge)
        self._engine = engine
        self._component = component
        self._context = ctx
        self._window = window
        self._bridge = bridge

    def is_visible(self) -> bool:
        return self._window is not None and bool(self._window.isVisible())

    def hint(self) -> str:
        return self._hint

    def dispose(self) -> None:
        """退出时拆掉 QML 场景（不是关窗）。"""
        window = self._window
        if window is None:
            return
        self._window = None
        self._component = None
        self._context = None
        self._engine = None
        self._bridge = None
        window.close()
        window.deleteLater()

    def pinned(self) -> bool:
        return bool(self._pinned)

    def set_pinned(self, checked: bool) -> None:
        self._pinned = bool(checked)
        if self._window is not None:
            apply_window_pin(self._window, self._pinned)

    def window_visibility_changed(self, visible: bool) -> None:
        if visible:
            reassert_pin(self._window, self._pinned)
