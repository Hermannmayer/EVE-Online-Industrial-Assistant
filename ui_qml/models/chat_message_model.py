"""AI 对话消息的 QAbstractListModel：流式输出时仅触发末行 dataChanged，避免全量重建 QML delegate。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, Qt

__all__ = ["ChatMessageModel"]

_INVALID_INDEX = QModelIndex()


class ChatMessageModel(QAbstractListModel):
    """增量式聊天消息列表模型，供 `AiChatOverlay.qml` 的 `ListView` 绑定。"""

    RoleRole = Qt.ItemDataRole.UserRole + 1
    TextRole = Qt.ItemDataRole.UserRole + 2
    MetaRole = Qt.ItemDataRole.UserRole + 3
    ReasoningRole = Qt.ItemDataRole.UserRole + 4
    EvidenceRole = Qt.ItemDataRole.UserRole + 5
    PendingRole = Qt.ItemDataRole.UserRole + 6
    FailedRole = Qt.ItemDataRole.UserRole + 7
    ToolStepsRole = Qt.ItemDataRole.UserRole + 8
    ImageRole = Qt.ItemDataRole.UserRole + 9
    ModelDataRole = Qt.ItemDataRole.UserRole + 10

    _ROLE_NAMES: dict[int, bytes] = {
        RoleRole: b"role",
        TextRole: b"text",
        MetaRole: b"meta",
        ReasoningRole: b"reasoning",
        EvidenceRole: b"evidence",
        PendingRole: b"pending",
        FailedRole: b"failed",
        ToolStepsRole: b"toolSteps",
        ImageRole: b"image",
        ModelDataRole: b"modelData",
    }

    def __init__(self, initial: list[dict[str, Any]] | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._items: list[dict[str, Any]] = [dict(m) for m in (initial or [])]

    def roleNames(self) -> dict[int, bytes]:  # type: ignore[override]
        return dict(self._ROLE_NAMES)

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
        if role == self.RoleRole:
            return str(item.get("role") or "user")
        if role == self.TextRole:
            return str(item.get("text") or "")
        if role == self.MetaRole:
            return str(item.get("meta") or "")
        if role == self.ReasoningRole:
            return str(item.get("reasoning") or "")
        if role == self.EvidenceRole:
            return list(item.get("evidence") or [])
        if role == self.PendingRole:
            return bool(item.get("pending", False))
        if role == self.FailedRole:
            return bool(item.get("failed", False))
        if role == self.ToolStepsRole:
            return list(item.get("tool_steps") or [])
        if role == self.ImageRole:
            return str(item.get("image") or "")
        if role == self.ModelDataRole:
            return dict(item)
        return None

    # ── 增量变更接口 ──

    def reset_messages(self, messages: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._items = [dict(m) for m in messages]
        self.endResetModel()

    def append_message(self, message: dict[str, Any]) -> None:
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append(dict(message))
        self.endInsertRows()

    def trim_head(self, count: int) -> None:
        if count <= 0 or not self._items:
            return
        n = min(count, len(self._items))
        self.beginRemoveRows(QModelIndex(), 0, n - 1)
        del self._items[:n]
        self.endRemoveRows()

    def remove_pending(self) -> None:
        for idx in range(len(self._items) - 1, -1, -1):
            if self._items[idx].get("pending"):
                self.beginRemoveRows(QModelIndex(), idx, idx)
                del self._items[idx]
                self.endRemoveRows()

    def update_last_pending(
        self,
        *,
        reasoning_delta: str = "",
        content_delta: str = "",
        tool_steps: list[dict[str, Any]] | None = None,
        meta: str | None = None,
    ) -> None:
        """O(1) 更新末尾 pending 气泡，只触发该行受影响 role 的 dataChanged。"""
        if not self._items or not self._items[-1].get("pending"):
            return
        row = len(self._items) - 1
        item = self._items[row]
        roles: list[int] = []
        if reasoning_delta:
            item["reasoning"] = str(item.get("reasoning") or "") + reasoning_delta
            roles.append(self.ReasoningRole)
        if content_delta:
            item["text"] = str(item.get("text") or "") + content_delta
            roles.append(self.TextRole)
        if tool_steps is not None:
            item["tool_steps"] = list(tool_steps)
            roles.append(self.ToolStepsRole)
        if meta is not None:
            item["meta"] = meta
            roles.append(self.MetaRole)
        if roles:
            roles.append(self.ModelDataRole)
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, roles)
