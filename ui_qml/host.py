"""`PageHost` —— 把 QML 页面嵌进 `QWidget` 的宿主控件（现服务于 QML 对话框与测试）。

迁移期（阶段 0–4）每个 QML 页面都装在一个 `QQuickWidget` 里，放进
`QStackedWidget#content_stack` 对应的位置；阶段 5 再整体换成 `QQuickWindow`。

**关键约束（H1）**：必须 `setClearColor(transparent)`。
`QQuickWidget` 默认把 QML 渲染到不透明的 FBO，会整块盖住 DWM 毛玻璃
（实测：默认 clear color 下空区 alpha=255；设为 transparent 后 alpha=0，Mica 才能透出）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine, QQmlError
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QWidget

from core.logger import log
from ui_qml.bridge import CONTEXT_NAME, theme_singleton
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider

__all__ = ["QML_ROOT", "PageHost"]

# QML 文件根目录：ui_qml/qml/
QML_ROOT = Path(__file__).resolve().parent / "qml"


class PageHost(QQuickWidget):
    """承载单个 QML 页面的宿主，复用共享 `QQmlEngine` 并隔离独立子 `QQmlContext`。"""

    load_failed = Signal(str)

    def __init__(
        self,
        qml_file: str,
        *,
        context: dict[str, QObject] | None = None,
        engine: QQmlEngine | None = None,
        parent: QWidget | None = None,
    ) -> None:
        if engine is None:
            # 延迟导入避免与 ui_qml.window_host 形成循环依赖（window_host 导入 QML_ROOT）。
            from ui_qml.window_host import get_shared_qml_engine

            engine = get_shared_qml_engine()

        super().__init__(engine, parent)  # type: ignore[arg-type]
        self._qml_file = qml_file
        self._engine: QQmlEngine = engine
        self._component: QQmlComponent | None = None
        self._component_errors: list[QQmlError] = []
        self._ready = False
        self._error_label: Any = None

        # H1：透明清屏，否则 QML 表面会盖住窗口级 Mica/Acrylic
        self.setClearColor(Qt.GlobalColor.transparent)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        import_path = QML_ROOT.as_posix()
        if import_path not in engine.importPathList():
            engine.addImportPath(import_path)

        # 共享引擎已注册 PhosphorIconProvider；仅在外部传入裸引擎且缺失时补注册。
        self._icon_provider: PhosphorIconProvider | None = None
        if engine.imageProvider(PROVIDER_ID) is None:
            self._icon_provider = PhosphorIconProvider()
            engine.addImageProvider(PROVIDER_ID, self._icon_provider)

        # 子上下文挂到 self 名下，随宿主销毁；严禁直接写共享引擎的 rootContext。
        self._context = QQmlContext(engine.rootContext(), self)
        if engine.rootContext().contextProperty(CONTEXT_NAME) is None:
            self._context.setContextProperty(CONTEXT_NAME, theme_singleton())

        # 注入的对象必须由宿主持有强引用：QML 的 context 不接管所有权，
        # 只传临时对象会被 GC 回收，表现为 contextProperty() 查不到（静默失效）。
        self._context_objects: dict[str, QObject] = {}
        for name, obj in (context or {}).items():
            self._context.setContextProperty(name, obj)
            self._context_objects[name] = obj

        ctx_objs = self._context_objects
        self.destroyed.connect(lambda *_, _d=ctx_objs: _d.clear())

        self.statusChanged.connect(self._on_status_changed)
        self._load_qml(self._resolve(qml_file))

    # ── 内部 ──

    @staticmethod
    def _resolve(qml_file: str) -> Path:
        path = Path(qml_file)
        return path if path.is_absolute() else QML_ROOT / path

    def _load_qml(self, path: Path) -> None:
        """通过共享引擎 + 子上下文实例化 QML 根对象并注入 `setContent`。"""
        url = QUrl.fromLocalFile(str(path))
        try:
            source_bytes = path.read_bytes()
        except OSError as exc:
            self._fail_load(f"无法读取 QML 文件 {path}: {exc}")
            return

        component = QQmlComponent(self._engine, self)
        self._component = component
        component.setData(source_bytes, url)
        if component.isError():
            self._component_errors = list(component.errors())
            errors = "; ".join(str(err).strip() for err in self._component_errors)
            self._fail_load(errors)
            return

        root_item = component.create(self._context)
        if root_item is None or component.isError():
            self._component_errors = list(component.errors())
            errors = "; ".join(str(err).strip() for err in self._component_errors) or "根对象创建失败"
            self._fail_load(errors)
            return

        if not isinstance(root_item, QQuickItem):
            root_item.deleteLater()
            self._fail_load(f"{self._qml_file} 的根元素不是 QQuickItem：{root_item!r}")
            return

        self.setContent(url, component, root_item)
        self._ready = self.status() == QQuickWidget.Status.Ready

    def _fail_load(self, errors: str) -> None:
        self._ready = False
        log.error("QML 页面加载失败 %s: %s", self._qml_file, errors)
        self._show_load_error(errors)
        self.load_failed.emit(errors)

    def _on_status_changed(self, status: QQuickWidget.Status) -> None:
        if status == QQuickWidget.Status.Error:
            errors = "; ".join(str(err).strip() for err in self.errors())
            self._fail_load(errors)

    def _show_load_error(self, errors: str) -> None:
        """加载失败时在宿主上盖一块**看得见**的错误面。

        原先只写日志 + 发信号，而宿主本身没有回退能力 —— 结果是「一块空白，什么都不说」，
        用户只会觉得软件坏了、也不知道去看日志。7.4 退役 Widgets 回退脚手架后，
        连注册表那份回退也没有了，这块错误面是**唯一的**失败可见性，必须留着。
        """
        from PySide6.QtWidgets import QLabel

        from ui_qml.theme import registry as theme

        label = QLabel(f"QML 加载失败：{self._qml_file}\n\n{errors}\n\n（详见日志）", self)
        label.setObjectName("qml_load_error")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(f"background: {theme.BG_DARK}; color: {theme.ACCENT_RED}; padding: 16px;")
        label.setGeometry(self.rect())
        label.show()
        label.raise_()
        self._error_label = label

    def resizeEvent(self, event: object) -> None:
        """错误面跟着宿主一起缩放（它是自绘覆盖层，不参与布局）。"""
        super().resizeEvent(event)  # type: ignore[arg-type]
        label = getattr(self, "_error_label", None)
        if label is not None:
            label.setGeometry(self.rect())

    # ── 公开 API ──

    @property
    def qml_file(self) -> str:
        return self._qml_file

    @property
    def context(self) -> QQmlContext:
        """本宿主隔离的子 QQmlContext（不污染共享引擎 rootContext）。"""
        return self._context

    def errors(self) -> list[QQmlError]:
        """返回组件编译/实例化阶段或 QQuickWidget 的错误列表。"""
        base = list(super().errors())
        return base if base else list(self._component_errors)

    def ok(self) -> bool:
        """QML 是否加载成功。"""
        return self._ready and self.status() == QQuickWidget.Status.Ready
