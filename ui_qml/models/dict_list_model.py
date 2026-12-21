"""通用字典列表模型（DictListModel）—— 替代高频刷新的 `Property(list)`。

解决问题：
- `Property(list)` 每次 emit 都会在 QML 侧整包替换 JS 数组，迫使 `ListView` / `Repeater`
  同步销毁并重建所有 delegate（既造成大列表卡顿，又容易在点击删除时触发 UAF 闪退）。
- `DictListModel` 继承 `QAbstractListModel`，暴露 `modelData` 角色（可直接兼容现有 QML
  delegate 的 `modelData.xxx` 写法），并在 `key_field` 序列一致时做 O(N) 增量 diff，
  只对内容真正变化的行发射 `dataChanged`。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, QObject, Qt, Signal, Slot

__all__ = ["DictListModel"]

_INVALID_INDEX = QModelIndex()


class DictListModel(QAbstractListModel):
    """通用 `list[dict]` 的增量 `QAbstractListModel`。"""

    ModelDataRole = Qt.ItemDataRole.UserRole + 1
    countChanged = Signal()

    def __init__(
        self,
        initial: list[dict[str, Any]] | None = None,
        *,
        role_fields: tuple[str, ...] = (),
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._items: list[dict[str, Any]] = [dict(x) for x in (initial or [])]
        self._role_names: dict[int, bytes] = {self.ModelDataRole: b"modelData"}
        self._role_to_field: dict[int, str] = {}
        for offset, field in enumerate(role_fields, start=1):
            role = self.ModelDataRole + offset
            self._role_names[role] = field.encode("utf-8")
            self._role_to_field[role] = field

    def roleNames(self) -> dict[int, bytes]:  # type: ignore[override]
        return dict(self._role_names)

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:  # type: ignore[override]
        if parent.isValid():
            return 0
        return len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # type: ignore[override]
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._items):
            return None
        item = self._items[row]
        if role == self.ModelDataRole:
            return dict(item)
        field = self._role_to_field.get(role)
        if field is not None:
            return item.get(field)
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    @Slot(int, result="QVariant")  # type: ignore[arg-type]
    def get(self, index: int) -> dict[str, Any] | None:
        if 0 <= index < len(self._items):
            return dict(self._items[index])
        return None

    def items(self) -> list[dict[str, Any]]:
        return [dict(x) for x in self._items]

    def set_items(self, new_items: list[dict[str, Any]], *, key_field: str | None = None) -> None:
        """更新列表数据。

        若指定 `key_field` 且新旧列表长度与主键顺序一致，则仅对内容变化的行发射
        `dataChanged`，避免销毁和重建 QML delegate。
        """
        normalized = [dict(x) for x in new_items]
        old_len = len(self._items)
        new_len = len(normalized)

        if key_field and old_len == new_len and old_len > 0:
            old_keys = [item.get(key_field) for item in self._items]
            new_keys = [item.get(key_field) for item in normalized]
            if old_keys == new_keys:
                all_roles = list(self._role_names.keys())
                for row in range(new_len):
                    if self._items[row] != normalized[row]:
                        self._items[row] = normalized[row]
                        idx = self.index(row, 0)
                        self.dataChanged.emit(idx, idx, all_roles)
                return

        self.beginResetModel()
        self._items = normalized
        self.endResetModel()
        if old_len != new_len:
            self.countChanged.emit()

    def append(self, item: dict[str, Any]) -> None:
        row = len(self._items)
        self.beginInsertRows(_INVALID_INDEX, row, row)
        self._items.append(dict(item))
        self.endInsertRows()
        self.countChanged.emit()

    def update_row(self, index: int, item: dict[str, Any]) -> bool:
        if not (0 <= index < len(self._items)):
            return False
        self._items[index] = dict(item)
        idx = self.index(index, 0)
        self.dataChanged.emit(idx, idx, list(self._role_names.keys()))
        return True

    def remove_row(self, index: int) -> bool:
        if not (0 <= index < len(self._items)):
            return False
        self.beginRemoveRows(_INVALID_INDEX, index, index)
        del self._items[index]
        self.endRemoveRows()
        self.countChanged.emit()
        return True

    def clear(self) -> None:
        if not self._items:
            return
        self.beginResetModel()
        self._items.clear()
        self.endResetModel()
        self.countChanged.emit()
