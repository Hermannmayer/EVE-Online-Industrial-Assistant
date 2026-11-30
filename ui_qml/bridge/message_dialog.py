"""消息对话框 —— `QMessageBox` 的 QML 替代（批次 7.1）。

完整说明见 docs/dev/module-notes.md 的 ui_qml/bridge/message_dialog.py 一节。
"""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import Property, Signal, Slot

from ui_qml.dialog_host import DialogBridge, QmlDialog

__all__ = ["KIND_INFO", "KIND_QUESTION", "KIND_WARN", "FMessageDialog", "MessageBridge"]

_QML_FILE = "components/FMessageDialog.qml"

KIND_INFO = "info"
KIND_WARN = "warn"
KIND_QUESTION = "question"


class MessageBridge(DialogBridge):
    """一条消息对话框的后端：正文 + 种类（决定徽标颜色）+ 要不要「取消」按钮。"""

    textChanged = Signal()

    def __init__(self, title: str, text: str, kind: str, *, show_cancel: bool, default_reject: bool = False) -> None:
        super().__init__()
        self.set_title(title)
        self._text = str(text)
        self._kind = kind
        self._show_cancel = bool(show_cancel)
        self._default_reject = bool(default_reject)
        #: 只有点肯定按钮才置 True；取消 / Esc / 关闭一律保持 False
        self._answer = False

    # ── QML 读的属性 ──────────────────────────────────────────

    @Property(str, notify=textChanged)
    def text(self) -> str:
        return self._text

    @Property(str, constant=True)
    def kind(self) -> str:
        return self._kind

    @Property(bool, constant=True)
    def showCancel(self) -> bool:
        return self._show_cancel

    @Property(bool, constant=True)
    def defaultReject(self) -> bool:
        """危险确认的默认项：置真时焦点落在「取消」，回车不会误触发破坏性动作。"""
        return self._default_reject

    @Slot()
    def accept(self) -> None:
        """点「确定」/「是」。**先定格再 emit** —— 宿主收到 `accepted` 就 `exec()` 返回，
        读取方立刻取值，晚一步就是 False。"""
        self._answer = True
        self.accepted.emit()

    # ── 给 Python 调用方取值 ──────────────────────────────────

    def answer(self) -> bool:
        """是否点了肯定按钮（取消 / 关闭 / Esc 一律 False）。"""
        return self._answer


class FMessageDialog(QmlDialog):
    """QML 版消息框。静态方法对齐 `QMessageBox` 的签名。

    每个静态方法都**把对话框留在局部变量里直到读完桥**：桥是对话框的子对象
    （`QmlDialog.__init__` 里的 `bridge.setParent(self)`），对话框先一步被回收会连带
    销毁桥的 C++ 对象，读它就是一个悬空包装器 —— 见 `DialogBridge.host_widget` 里
    记的那次 `Fatal Python error: Aborted`。
    """

    def __init__(self, bridge: MessageBridge, parent: Any = None, size: tuple[int, int] = (440, 210)) -> None:
        super().__init__(_QML_FILE, bridge, parent=parent, size=size)

    @staticmethod
    def _open(bridge: MessageBridge, parent: Any, size: tuple[int, int]) -> QmlDialog:
        dlg = FMessageDialog(bridge, parent=parent, size=size)
        dlg.exec()
        return dlg

    @staticmethod
    def information(parent: Any, title: str, text: str) -> None:
        """对齐 `QMessageBox.information(parent, title, text)`。"""
        FMessageDialog._open(MessageBridge(title, text, KIND_INFO, show_cancel=False), parent, (440, 190))

    @staticmethod
    def warning(parent: Any, title: str, text: str) -> None:
        """对齐 `QMessageBox.warning(parent, title, text)`。"""
        FMessageDialog._open(MessageBridge(title, text, KIND_WARN, show_cancel=False), parent, (440, 190))

    @staticmethod
    def about(parent: Any, title: str, text: str) -> None:
        """对齐 `QMessageBox.about(parent, title, text)`（只有「确定」）。"""
        FMessageDialog._open(MessageBridge(title, text, KIND_INFO, show_cancel=False), parent, (460, 320))

    @staticmethod
    def question(parent: Any, title: str, text: str, *, default_yes: bool = True) -> bool:
        """对齐 `QMessageBox.question(parent, title, text, Yes | No)`，但返回 `bool`。

        `True` = 点了「是」；「否」/ Esc / 关闭按钮一律 `False`。

        `default_yes=False` 对应原版构造里的 `defaultButton=No`：**危险确认必须传它**。
        不传时「是」会拿到初始焦点，回车即放行 —— 而原版那种「默认落在否」的写法
        正是为了挡住「手快回车把不该放行的放行了」。调用方原来写
        `QMessageBox.question(..., Yes | No, QMessageBox.StandardButton.No)` 的，一律
        改成 `default_yes=False`。
        """
        dlg = FMessageDialog._open(
            MessageBridge(title, text, KIND_QUESTION, show_cancel=True, default_reject=not default_yes),
            parent,
            (440, 210),
        )
        return cast(MessageBridge, dlg.bridge).answer()
