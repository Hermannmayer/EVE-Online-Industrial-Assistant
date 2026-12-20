"""统一受管后台线程基类（ManagedWorker）与槽位监督器（WorkerSupervisor）。

设计目标：
1. **强制连接回收**：所有 `ManagedWorker` 子类无论重写 `run()` 还是 `_execute()`，退出时都必然在
   `finally` 中调用 `get_db().close_thread_connections()`，杜绝线程级 SQLite 连接与 WAL 锁泄漏。
2. **统一协作取消**：内置 `cancel()` / `is_cancelled()`，同时检查标志位与 `isInterruptionRequested()`。
3. **安全退场与防重入**：`WorkerSupervisor` 按槽位托管活跃线程，启动新任务或销毁 Bridge 时自动调用
   `drop_worker` / `detach_worker`，杜绝 `QThread: Destroyed while thread is still running` 闪退。
"""

from __future__ import annotations

import functools
import logging
from typing import Any

from PySide6.QtCore import QObject, QThread

from ui_qml.workers.lifecycle import detach_worker, drop_worker

logger = logging.getLogger(__name__)

__all__ = ["ManagedWorker", "WorkerSupervisor", "close_worker_db_connections"]


def close_worker_db_connections() -> None:
    """安全释放当前工作线程持有的 SQLite 连接；退出阶段绝不向外抛异常。"""
    try:
        from services.database_manager import get_db

        get_db().close_thread_connections()
    except Exception:
        logger.debug("close_thread_connections cleanup skipped", exc_info=True)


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
    """按命名槽位托管后台 `QThread` 的轻量监督器。

    典型用法（在 Bridge `__init__` 中持有 `self._supervisor = WorkerSupervisor()`）：
    - 启动/替换同槽位任务：`self._supervisor.start("catalog_search", worker)`
    - 取消单槽位：`self._supervisor.retire("catalog_search")`
    - Bridge 退场：`self._supervisor.retire_all()`
    """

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
