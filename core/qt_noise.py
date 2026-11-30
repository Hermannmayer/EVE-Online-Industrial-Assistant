"""退出期的 Qt 内建 QML 告警抑制。

完整说明见 docs/dev/module-notes.md 的 core/qt_noise.py 一节。
"""

from __future__ import annotations

__all__ = ["begin_shutdown", "is_qt_internal_qml", "shutting_down"]

#: Qt 自带 QML（样式、控件实现）的 URL 前缀
_QT_INTERNAL = "qrc:/qt-project.org/"

_shutting_down = False


def begin_shutdown() -> None:
    """标记「退出已经开始」。可重入（`closeEvent` 与 `aboutToQuit` 都会调）。"""
    global _shutting_down
    _shutting_down = True


def shutting_down() -> bool:
    return _shutting_down


def is_qt_internal_qml(message: str) -> bool:
    """该消息是否出自 Qt 自带的 QML 文件。"""
    return _QT_INTERNAL in message
