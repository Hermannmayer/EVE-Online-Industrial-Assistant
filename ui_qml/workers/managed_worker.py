"""统一受管后台任务基类（ManagedWorker / ManagedRunnable）与监督器（WorkerSupervisor / TaskPoolSupervisor）。

设计目标：
1. **强制连接回收**：所有 `ManagedWorker` / `ManagedRunnable` 退出时必然在 `finally` 中调用
   `get_db().close_thread_connections()`，杜绝线程级 SQLite 连接与 WAL 锁泄漏。
2. **统一协作取消**：`ManagedWorker` 内置 `cancel()` / `is_cancelled()`；`QThreadPool` 短任务使用
   `CancelToken`（`threading.Event`），天然支持世代号（generation token）防乱序回写。
3. **安全退场与防重入**：
   - `WorkerSupervisor` 按槽位托管长生命周期 `QThread`，退场时自动 `drop_worker` / `detach_worker`；
   - `TaskPoolSupervisor` 按槽位托管 `QThreadPool` + `ManagedRunnable`，持有强引用直到完成信号投递，
     避免 PySide6 `QRunnable` 提前 GC，并在关闭时统一取消与 `wait_all()`。
"""

from __future__ import annotations

import functools
import logging
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, Signal

from ui_qml.workers.lifecycle import detach_worker, drop_worker

logger = logging.getLogger(__name__)

__all__ = [
    "CancelToken",
    "ManagedRunnable",
    "ManagedWorker",
    "TaskPoolSupervisor",
    "WorkerSupervisor",
    "close_worker_db_connections",
]


def close_worker_db_connections() -> None:
    """安全释放当前工作线程持有的 SQLite 连接；退出阶段绝不向外抛异常。"""
    try:
        from services.database_manager import get_db

        get_db().close_thread_connections()
    except Exception:
        logger.debug("close_thread_connections cleanup skipped", exc_info=True)


class CancelToken:
    """线程安全的协作取消令牌（供 QThreadPool 短任务使用）。"""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()


class _RunnableSignals(QObject):
    """`ManagedRunnable` 跨线程回传结果/错误/完成通知的信号载体（活在主线程）。"""

    result = Signal(int, object)
    error = Signal(int, str)
    finished = Signal(int)


class ManagedRunnable(QRunnable):
    """面向 `QThreadPool` 的受管短任务包装。

    - 关闭 `autoDelete`（由 `TaskPoolSupervisor` 在主线程收到 `finished` 后释放引用），
      防止 PySide6 跨线程释放 Python 包装器时产生悬空对象；
    - 退出时强制在 `finally` 释放当前线程池工作线程的 SQLite 缓存连接。
    """

    def __init__(
        self,
        fn: Callable[[CancelToken], Any],
        *,
        generation: int = 0,
        token: CancelToken | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self._fn = fn
        self.generation = int(generation)
        self.token = token if token is not None else CancelToken()
        self.signals = _RunnableSignals(parent)

    def run(self) -> None:
        try:
            if self.token.is_cancelled():
                return
            value = self._fn(self.token)
            if not self.token.is_cancelled():
                self.signals.result.emit(self.generation, value)
        except Exception as exc:
            if not self.token.is_cancelled():
                logger.debug("ManagedRunnable failed (gen=%s)", self.generation, exc_info=True)
                self.signals.error.emit(self.generation, str(exc))
        finally:
            close_worker_db_connections()
            try:
                self.signals.finished.emit(self.generation)
            except RuntimeError:
                # 宿主 QObject 已在退出期销毁，忽略信号投递
                pass


class TaskPoolSupervisor(QObject):
    """按命名槽位管理 `QThreadPool` 短任务的监督器（带世代号防乱序 + 强引用保活）。"""

    def __init__(self, parent: QObject | None = None, pool: QThreadPool | None = None) -> None:
        super().__init__(parent)
        self._pool = pool
        self._generations: dict[str, int] = {}
        self._tokens: dict[str, CancelToken] = {}
        self._inflight: dict[tuple[str, int], ManagedRunnable] = {}

    def _target_pool(self) -> QThreadPool:
        return self._pool if self._pool is not None else QThreadPool.globalInstance()

    def submit(
        self,
        slot: str,
        fn: Callable[[CancelToken], Any],
        *,
        on_result: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_finished: Callable[[], None] | None = None,
        cancel_previous: bool = True,
    ) -> CancelToken:
        """在指定槽位提交短任务，自动取消同槽位旧任务并忽略过期世代回调。"""
        if cancel_previous:
            old_token = self._tokens.get(slot)
            if old_token is not None:
                old_token.cancel()

        gen = self._generations.get(slot, 0) + 1
        self._generations[slot] = gen
        token = CancelToken()
        self._tokens[slot] = token

        runnable = ManagedRunnable(fn, generation=gen, token=token, parent=self)
        self._inflight[(slot, gen)] = runnable

        def _handle_result(g: int, payload: Any, _slot: str = slot) -> None:
            if self._generations.get(_slot) != g or token.is_cancelled():
                return
            if on_result is not None:
                on_result(payload)

        def _handle_error(g: int, message: str, _slot: str = slot) -> None:
            if self._generations.get(_slot) != g or token.is_cancelled():
                return
            if on_error is not None:
                on_error(message)

        def _handle_finished(g: int, _slot: str = slot) -> None:
            done_runnable = self._inflight.pop((_slot, g), None)
            if done_runnable is not None:
                done_runnable.signals.deleteLater()
            if self._generations.get(_slot) == g and on_finished is not None:
                on_finished()

        runnable.signals.result.connect(_handle_result)
        runnable.signals.error.connect(_handle_error)
        runnable.signals.finished.connect(_handle_finished)
        self._target_pool().start(runnable)
        return token

    def cancel(self, slot: str) -> None:
        """取消指定槽位当前任务并推进世代号，防止迟到回调落地。"""
        self._generations[slot] = self._generations.get(slot, 0) + 1
        token = self._tokens.pop(slot, None)
        if token is not None:
            token.cancel()

    def cancel_all(self) -> None:
        """取消所有槽位的在途短任务。"""
        for slot in list(self._tokens.keys()):
            self.cancel(slot)

    def wait_all(self, timeout_ms: int = 3000) -> bool:
        """取消所有任务并等待线程池清空。"""
        self.cancel_all()
        return bool(self._target_pool().waitForDone(timeout_ms))

    def is_running(self, slot: str) -> bool:
        return any(s == slot for s, _ in self._inflight)

    def active_slots(self) -> list[str]:
        return sorted({s for s, _ in self._inflight})


class ManagedWorker(QThread):
    """全仓后台工作线程统一基类。

    子类可直接实现 `_execute(self)`，也可保留既有的 `run(self)` 写法；
    `__init_subclass__` 会自动为覆写的 `run()` 织入 `finally: close_worker_db_connections()`。
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        own_run = cls.__dict__.get("run")
        if own_run is not None and not getattr(own_run, "_managed_run_wrapped", False):

            @functools.wraps(own_run)
            def _managed_run(self: ManagedWorker) -> None:
                try:
                    own_run(self)
                finally:
                    close_worker_db_connections()

            _managed_run._managed_run_wrapped = True  # type: ignore[attr-defined]
            cls.run = _managed_run  # type: ignore[method-assign]

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cancelled = False

    def cancel(self) -> None:
        """协作式取消当前线程。"""
        self._cancelled = True
        self.requestInterruption()

    def is_cancelled(self) -> bool:
        """是否已收到取消或 Qt 中断请求。"""
        return bool(self._cancelled or self.isInterruptionRequested())

    def _execute(self) -> None:
        """默认执行入口（子类未重写 `run()` 时可覆写此方法）。"""

    def run(self) -> None:  # type: ignore[override]
        try:
            self._execute()
        finally:
            close_worker_db_connections()


class WorkerSupervisor:
    """按命名槽位托管后台 `QThread` 的轻量监督器。"""

    def __init__(self) -> None:
        self._slots: dict[str, QThread] = {}

    def start(
        self,
        slot: str,
        worker: QThread,
        *,
        cancel_previous: bool = True,
        blocking: bool = False,
        wait_ms: int | None = None,
    ) -> QThread:
        """先安全退场同槽位旧线程，再登记并启动新线程。"""
        self.retire(slot, cancel=cancel_previous, blocking=blocking, wait_ms=wait_ms)
        self._slots[slot] = worker

        def _on_finished(_s: str = slot, _w: QThread = worker) -> None:
            if self._slots.get(_s) is _w:
                self._slots.pop(_s, None)

        finished_sig = getattr(worker, "finished", None)
        if finished_sig is not None and callable(getattr(finished_sig, "connect", None)):
            finished_sig.connect(_on_finished)
        worker.start()
        return worker

    def retire(
        self,
        slot: str,
        *,
        cancel: bool = True,
        blocking: bool = False,
        wait_ms: int | None = None,
    ) -> None:
        """安全停掉并摘除指定槽位的线程。"""
        old = self._slots.pop(slot, None)
        if old is None:
            return
        if blocking:
            detach_worker(old, cancel=cancel)
        elif wait_ms is not None:
            drop_worker(old, cancel=cancel, wait_ms=wait_ms)
        else:
            drop_worker(old, cancel=cancel)

    def retire_all(self, *, cancel: bool = True, blocking: bool = False) -> None:
        """安全退场所有槽位中的活跃线程（页面/对话框关闭时调用）。"""
        for slot in list(self._slots.keys()):
            self.retire(slot, cancel=cancel, blocking=blocking)

    def active(self, slot: str) -> QThread | None:
        """返回指定槽位当前登记的线程对象（可能已结束）。"""
        return self._slots.get(slot)

    def is_running(self, slot: str) -> bool:
        """检查指定槽位是否仍有运行中的线程。"""
        worker = self._slots.get(slot)
        if worker is None:
            return False
        is_run = getattr(worker, "isRunning", None)
        return bool(callable(is_run) and is_run())

    def active_slots(self) -> list[str]:
        """返回当前仍在运行的槽位名称列表。"""
        return [slot for slot in list(self._slots.keys()) if self.is_running(slot)]
