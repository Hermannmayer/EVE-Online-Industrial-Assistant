"""后台线程收尾 —— 「QThread 在运行中被析构会让 Qt 直接 abort()」的统一兜底。

本仓真实崩过（退出码 127，`ui_snapshot.py --dialog contract_detail` 可复现）。
各桥原先各自内联实现这段收尾逻辑（5 处逐字重复的 `_DETACHED` + 3 个 `stop()`），
这里汇总成一份。

两种语义，按**等不等得到**选：

- `drop_worker(worker)` —— 等满 `wait_ms` 仍没结束才摘出去保活。用于 `run()` 会查
  中断标志、正常远小于超时的 worker（如评分线程）。
- `detach_worker(worker)` —— 超时短、`cancel()` 对阻塞式 ESI 请求无效时用，语义是
  「中断不了就别让它随对话框一起销毁」。

`_DETACHED` 必须是模块级强引用：线程被摘出对话树后若没人持有，`QThread` 的析构
就会在中止进程。线程自己 `finished` 后从集合里放掉。
"""

from __future__ import annotations

from typing import Any

__all__ = ["DEFAULT_WAIT_MS", "detach_worker", "drop_worker", "wait_detached"]

#: 默认等待时长（ms）。会响应中断的 worker 正常远小于它。
DEFAULT_WAIT_MS = 2000

#: 阻塞式请求（ESI 拉单等）用的短超时 —— `requestInterruption()` 对它无效。
BLOCKING_WAIT_MS = 500

_DETACHED: set[Any] = set()


def _is_running(worker: Any) -> bool:
    """安全检查 worker 是否处于运行态。"""
    is_running = getattr(worker, "isRunning", None)
    return worker is not None and callable(is_running) and bool(is_running())


def _request_cancel(worker: Any, *, cancel: bool = False) -> None:
    """统一执行协作取消：按需调用 cancel()，并请求 Qt 线程中断。"""
    if cancel:
        cancel_fn = getattr(worker, "cancel", None)
        if callable(cancel_fn):
            cancel_fn()
    req_fn = getattr(worker, "requestInterruption", None)
    if callable(req_fn):
        req_fn()


def _finalize_detached(worker: Any) -> None:
    """从保活集合移除已结束的摘除线程并触发 deleteLater()。"""
    if worker in _DETACHED:
        _DETACHED.discard(worker)
        delete_later = getattr(worker, "deleteLater", None)
        if callable(delete_later):
            delete_later()


def _detach(worker: Any) -> None:
    """把 worker 摘出对话树并挂到模块级集合上保活，结束后自动释放。"""
    _DETACHED.add(worker)
    set_parent = getattr(worker, "setParent", None)
    if callable(set_parent):
        set_parent(None)
    finished = getattr(worker, "finished", None)
    if finished is not None and callable(getattr(finished, "connect", None)):
        finished.connect(lambda: _finalize_detached(worker))
    if not _is_running(worker):
        _finalize_detached(worker)


def drop_worker(worker: Any, *, cancel: bool = False, wait_ms: int = DEFAULT_WAIT_MS) -> None:
    """停掉后台线程；超时就摘出对话树保活。

    Args:
        worker: 目标线程；None 或已结束直接返回（调用方不必先判空）。
        cancel: 调不调 `worker.cancel()`（worker 自带这个方法时才生效）。
        wait_ms: 等待上限，超过就摘出去保活。
    """
    if not _is_running(worker):
        return
    _request_cancel(worker, cancel=cancel)
    wait_fn = getattr(worker, "wait", None)
    if callable(wait_fn) and wait_fn(wait_ms):
        return
    _detach(worker)


def detach_worker(worker: Any, *, cancel: bool = False) -> None:
    """中断不了就直接保活（阻塞式请求专用）。

    与 `drop_worker` 的区别：短超时（`BLOCKING_WAIT_MS`）。
    还会跳过非 QThread 的对象（`getattr` 守卫，见 `price_chart_bridge` 的历史写法）。
    """
    if not _is_running(worker):
        return
    _request_cancel(worker, cancel=cancel)
    wait_fn = getattr(worker, "wait", None)
    if callable(wait_fn) and wait_fn(BLOCKING_WAIT_MS):
        return
    _detach(worker)


def wait_detached(timeout_ms: int = 15_000) -> int:
    """等所有被摘出的线程结束（工具脚本退场前用）。

    Args:
        timeout_ms: 最长等待时长；到点仍不结束就放弃（不阻塞进程退出）。

    Returns:
        超时后仍在运行的线程数（0 表示已全部收干净）。
    """
    import time

    app = None
    try:
        from PySide6.QtCore import QCoreApplication

        app = QCoreApplication.instance()
    except ImportError:
        pass

    deadline = time.monotonic() + timeout_ms / 1000
    for worker in list(_DETACHED):
        remaining_ms = int((deadline - time.monotonic()) * 1000)
        if remaining_ms <= 0:
            break
        wait_fn = getattr(worker, "wait", None)
        if callable(wait_fn):
            if wait_fn(remaining_ms):
                _finalize_detached(worker)
        elif not _is_running(worker):
            _finalize_detached(worker)

    if app is not None:
        app.processEvents()

    for worker in list(_DETACHED):
        if not _is_running(worker):
            _finalize_detached(worker)

    return len(_DETACHED)
