"""FastAPI 后台任务管理器：统一线程池执行、CancelToken 协作取消与进度广播。"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db


class CancelToken:
    """线程安全的协作式任务取消令牌。"""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """请求取消当前任务。"""
        self._event.set()

    @property
    def cancelled(self) -> bool:
        """是否已收到取消请求。"""
        return self._event.is_set()


@dataclass
class JobRecord:
    """单个后台任务的运行期快照。"""

    id: str
    kind: str
    title: str
    status: str = "pending"
    current: int = 0
    total: int = 0
    message: str = ""
    result: Any = None
    error: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    dedup_key: str | None = None
    token: CancelToken = field(default_factory=CancelToken, repr=False)

    def to_dict(self) -> dict[str, Any]:
        """序列化为可安全 JSON 传输的任务快照字典。"""
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "status": self.status,
            "current": self.current,
            "total": self.total,
            "message": self.message,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "cancelled": self.token.cancelled,
        }


ProgressReporter = Callable[[int, int, str], None]
JobFunc = Callable[[CancelToken, ProgressReporter], Any]


class JobManager:
    """进程级后台任务池，统一广播进度事件并在任务退出时回收线程 DB 连接。"""

    def __init__(self, max_workers: int = 6) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="eve-api-job")
        self._lock = threading.RLock()
        self._jobs: dict[str, JobRecord] = {}
        self._dedup: dict[str, str] = {}
        self._listeners: list[Callable[[str, dict[str, Any]], None]] = []

    def subscribe(self, listener: Callable[[str, dict[str, Any]], None]) -> Callable[[], None]:
        """订阅任务状态/进度事件，返回取消订阅回调。"""
        with self._lock:
            self._listeners.append(listener)

        def _unsub() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return _unsub

    def _emit(self, event_name: str, payload: dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(event_name, payload)
            except Exception:
                log.debug("任务事件监听执行失败: %s", event_name, exc_info=True)

    def submit(
        self,
        kind: str,
        title: str,
        fn: JobFunc,
        *,
        dedup_key: str | None = None,
    ) -> JobRecord:
        """提交后台任务并立即返回任务记录；同 `dedup_key` 已有运行中任务时直接复用。"""
        with self._lock:
            if dedup_key:
                existing_id = self._dedup.get(dedup_key)
                if existing_id is not None:
                    existing = self._jobs.get(existing_id)
                    if existing is not None and existing.status == "running":
                        return existing
                    self._dedup.pop(dedup_key, None)

            job_id = uuid.uuid4().hex[:12]
            rec = JobRecord(id=job_id, kind=kind, title=title, status="running", dedup_key=dedup_key)
            self._jobs[job_id] = rec
            if dedup_key:
                self._dedup[dedup_key] = job_id
            if len(self._jobs) > 200:
                oldest = sorted(self._jobs.values(), key=lambda j: j.created_at)[:50]
                for item in oldest:
                    if item.status in ("completed", "failed", "cancelled"):
                        self._jobs.pop(item.id, None)

        self._emit("job_progress", rec.to_dict())

        def _report(current: int, total: int, message: str = "") -> None:
            with self._lock:
                rec.current = int(current)
                rec.total = int(total)
                if message:
                    rec.message = str(message)
                rec.updated_at = time.time()
                snap = rec.to_dict()
            self._emit("job_progress", snap)

        def _runner() -> None:
            if rec.token.cancelled:
                snap = None
                with self._lock:
                    if rec.status == "running":
                        rec.status = "cancelled"
                        rec.updated_at = time.time()
                        if dedup_key and self._dedup.get(dedup_key) == job_id:
                            self._dedup.pop(dedup_key, None)
                        snap = rec.to_dict()
                if snap is not None:
                    self._emit("job_done", snap)
                return
            try:
                res = fn(rec.token, _report)
                snap = None
                with self._lock:
                    if rec.status == "running":
                        rec.result = res
                        rec.status = "cancelled" if rec.token.cancelled else "completed"
                        rec.updated_at = time.time()
                        if dedup_key and self._dedup.get(dedup_key) == job_id:
                            self._dedup.pop(dedup_key, None)
                        snap = rec.to_dict()
                if snap is not None:
                    self._emit("job_done", snap)
            except Exception as exc:
                log.exception("后台任务执行失败: kind=%s id=%s", kind, job_id)
                snap = None
                with self._lock:
                    if rec.status == "running":
                        rec.status = "cancelled" if rec.token.cancelled else "failed"
                        rec.error = str(exc)
                        rec.message = str(exc)
                        rec.updated_at = time.time()
                        if dedup_key and self._dedup.get(dedup_key) == job_id:
                            self._dedup.pop(dedup_key, None)
                        snap = rec.to_dict()
                if snap is not None:
                    self._emit("job_done", snap)
            finally:
                try:
                    get_db().close_thread_connections()
                except Exception:
                    log.debug("回收任务线程 DB 连接失败", exc_info=True)

        self._executor.submit(_runner)
        return rec

    def get(self, job_id: str) -> dict[str, Any] | None:
        """查询单个任务快照。"""
        with self._lock:
            rec = self._jobs.get(job_id)
            return rec.to_dict() if rec is not None else None

    def list_recent(self, limit: int = 30) -> list[dict[str, Any]]:
        """列出最近的后台任务记录。"""
        with self._lock:
            items = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)[:limit]
            return [item.to_dict() for item in items]

    def cancel(self, job_id: str) -> bool:
        """向指定运行中任务发送取消信号。"""
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return False
            rec.token.cancel()
            rec.updated_at = time.time()
            snap = rec.to_dict()
        self._emit("job_progress", snap)
        return True

    def shutdown(self, *, wait: bool = True, cancel_futures: bool = True, timeout: float | None = 5.0) -> bool:
        """取消全部运行中任务并有界超时关闭后台线程池；返回是否已完整排空。"""
        cancelled_snaps: list[dict[str, Any]] = []
        now = time.time()
        with self._lock:
            for rec in self._jobs.values():
                if rec.status == "running":
                    rec.token.cancel()
                    rec.status = "cancelled"
                    rec.updated_at = now
                    if rec.dedup_key and self._dedup.get(rec.dedup_key) == rec.id:
                        self._dedup.pop(rec.dedup_key, None)
                    cancelled_snaps.append(rec.to_dict())
        for snap in cancelled_snaps:
            self._emit("job_done", snap)
        if not wait or timeout is None:
            self._executor.shutdown(wait=wait, cancel_futures=cancel_futures)
            return bool(wait)
        done = threading.Event()

        def _do_shutdown() -> None:
            try:
                self._executor.shutdown(wait=True, cancel_futures=cancel_futures)
            finally:
                done.set()

        t = threading.Thread(target=_do_shutdown, daemon=True, name="eve-job-shutdown")
        t.start()
        if not done.wait(timeout=max(0.1, float(timeout))):
            log.warning("JobManager shutdown 等待 %.1fs 超时，继续推进关库流程", timeout)
            self._executor.shutdown(wait=False, cancel_futures=cancel_futures)
            return False
        return True


_job_manager = JobManager()


def get_job_manager() -> JobManager:
    """获取进程级全局 JobManager 单例。"""
    return _job_manager
