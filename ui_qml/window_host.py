"""共享 QQmlEngine 宿主与工具窗 QML 实例化辅助。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QObject, QUrl
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from shiboken6 import isValid

from ui_qml.bridge import CONTEXT_NAME, theme_singleton
from ui_qml.host import QML_ROOT
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider

__all__ = [
    "create_qml_window",
    "get_shared_qml_engine",
    "reset_shared_qml_engine",
]

_shared_engine: QQmlEngine | None = None
_shared_icon_provider: PhosphorIconProvider | None = None
_shared_app: QCoreApplication | None = None


def _on_engine_destroyed(*_args: Any) -> None:
    """引擎被 Qt 销毁时清空模块级引用，确保下次调用可安全重建。"""
    global _shared_engine, _shared_icon_provider, _shared_app
    _shared_engine = None
    _shared_icon_provider = None
    _shared_app = None


def get_shared_qml_engine() -> QQmlEngine:
    """获取进程级共享 QQmlEngine，自动注册 PhosphorIconProvider 与 QML 导入路径。

    Returns:
        当前 QApplication 生命周期内复用的 QQmlEngine 实例。
    """
    global _shared_engine, _shared_icon_provider, _shared_app
    app = QCoreApplication.instance()
    if (
        _shared_engine is None
        or not isValid(_shared_engine)
        or (app is not None and _shared_app is not app)
    ):
        engine = QQmlEngine(app)
        import_path = QML_ROOT.as_posix()
        if import_path not in engine.importPathList():
            engine.addImportPath(import_path)
        icon_provider = PhosphorIconProvider()
        engine.addImageProvider(PROVIDER_ID, icon_provider)
        engine.rootContext().setContextProperty(CONTEXT_NAME, theme_singleton())
        engine.destroyed.connect(_on_engine_destroyed)
        _shared_engine = engine
        _shared_icon_provider = icon_provider
        _shared_app = app
    return _shared_engine


def reset_shared_qml_engine() -> None:
    """清理并异步销毁共享 QQmlEngine，供测试隔离或显式重置使用。"""
    global _shared_engine, _shared_icon_provider, _shared_app
    engine = _shared_engine
    _shared_engine = None
    _shared_icon_provider = None
    _shared_app = None
    if engine is not None and isValid(engine):
        engine.deleteLater()


def create_qml_window(
    qml_file: str | Path,
    *,
    bridge: QObject | None = None,
    context: dict[str, QObject] | None = None,
) -> tuple[QQuickWindow, QQmlComponent, QQmlContext, QQmlEngine]:
    """基于共享 QQmlEngine 实例化顶层 QML Window，并为每个窗口隔离独立子上下文。

    Args:
        qml_file: 相对 QML_ROOT 的路径或绝对路径，根元素必须为 Window。
        bridge: 可选的窗口桥对象，将注入当前窗口子上下文的 ``bridge`` 属性。
        context: 可选的额外上下文属性映射。

    Returns:
        ``(window, component, context, engine)`` 四元组；``component`` 与 ``context``
        已挂到 ``window`` 名下随窗口销毁，共享 ``engine`` 保持存活。
    """
    engine = get_shared_qml_engine()
    ctx = QQmlContext(engine.rootContext())
    if bridge is not None:
        ctx.setContextProperty("bridge", bridge)
    for name, obj in (context or {}).items():
        ctx.setContextProperty(name, obj)

    path = Path(qml_file)
    if not path.is_absolute():
        path = QML_ROOT / path

    component = QQmlComponent(engine)
    component.setData(path.read_bytes(), QUrl.fromLocalFile(str(path)))
    if component.isError():
        err_msg = "; ".join(e.toString() for e in component.errors())
        component.deleteLater()
        ctx.deleteLater()
        raise RuntimeError(err_msg)

    window = component.create(ctx)
    if not isinstance(window, QQuickWindow):
        component.deleteLater()
        ctx.deleteLater()
        raise RuntimeError(f"{qml_file} 的根元素不是 Window：{window!r}")

    component.setParent(window)
    ctx.setParent(window)
    return window, component, ctx, engine
