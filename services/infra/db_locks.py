"""并行初始化与后台线程对同一 SQLite 库的写操作串行化。

多个步骤并行下载时会写同一数据库（reference.db 有 items/implants/rigs/
industry/sde_data 五个写者）。WAL + busy_timeout 已缓解锁冲突，但大事务
并发写仍可能互相阻塞（database is locked）。

这里通过共享的底层 threading.Lock 桥接异步写锁（get_db_write_lock）与同步
可重入写锁（get_sync_db_write_lock），确保 asyncio 导入协程与后台同步线程
（如 QThread / 价格刷新 / 备份）对同一库的写操作真正互斥。
"""

import asyncio
import threading
import weakref


class _SyncReentrantWriteLock:
    """基于非重入底层 threading.Lock 的可重入同步写锁，可与异步桥接锁互斥。"""

    def __init__(self, base_lock: threading.Lock) -> None:
        self._base = base_lock
        self._guard = threading.Lock()
        self._owner: int | None = None
        self._depth = 0

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        tid = threading.get_ident()
        with self._guard:
            if self._owner == tid:
                self._depth += 1
                return True
        ok = self._base.acquire(blocking, timeout) if blocking else self._base.acquire(False)
        if not ok:
            return False
        with self._guard:
            self._owner = tid
            self._depth = 1
        return True

    def release(self) -> None:
        tid = threading.get_ident()
        with self._guard:
            if self._owner != tid or self._depth <= 0:
                raise RuntimeError("cannot release un-acquired lock")
            self._depth -= 1
            if self._depth == 0:
                self._owner = None
                self._base.release()

    def __enter__(self) -> "_SyncReentrantWriteLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


class _BridgedAsyncWriteLock:
    """按事件循环隔离的异步写锁，同时获取底层跨线程写锁实现异/同步互斥。"""

    def __init__(self, async_lock: asyncio.Lock, base_lock: threading.Lock) -> None:
        self._async_lock = async_lock
        self._base = base_lock
        self._base_held = False

    def locked(self) -> bool:
        return self._async_lock.locked() or self._base.locked()

    async def acquire(self) -> bool:
        await self._async_lock.acquire()
        if self._base.acquire(blocking=False):
            self._base_held = True
            return True
        loop = asyncio.get_running_loop()
        acquired_event = asyncio.Event()
        state = {"abandoned": False, "acquired": False}
        state_guard = threading.Lock()

        def _acquire_in_thread() -> None:
            self._base.acquire()
            with state_guard:
                if state["abandoned"]:
                    self._base.release()
                    return
                state["acquired"] = True
            try:
                loop.call_soon_threadsafe(acquired_event.set)
            except RuntimeError:
                with state_guard:
                    if state["acquired"]:
                        state["acquired"] = False
                        self._base.release()

        threading.Thread(target=_acquire_in_thread, daemon=True, name="db-write-lock").start()
        try:
            await acquired_event.wait()
        except BaseException:
            with state_guard:
                state["abandoned"] = True
                if state["acquired"]:
                    state["acquired"] = False
                    self._base.release()
            self._async_lock.release()
            raise
        self._base_held = True
        return True

    def release(self) -> None:
        try:
            if self._base_held:
                self._base_held = False
                self._base.release()
        finally:
            if self._async_lock.locked():
                self._async_lock.release()

    async def __aenter__(self) -> "_BridgedAsyncWriteLock":
        await self.acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self.release()


_base_locks: dict[str, threading.Lock] = {}
_base_locks_guard = threading.Lock()

_loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, _BridgedAsyncWriteLock]] = (
    weakref.WeakKeyDictionary()
)
_default_locks: dict[str, _BridgedAsyncWriteLock] = {}
_sync_locks: dict[str, _SyncReentrantWriteLock] = {}
_sync_locks_guard = threading.Lock()


def _get_base_lock(alias: str) -> threading.Lock:
    lock = _base_locks.get(alias)
    if lock is None:
        with _base_locks_guard:
            lock = _base_locks.get(alias)
            if lock is None:
                lock = threading.Lock()
                _base_locks[alias] = lock
    return lock


def get_db_write_lock(alias: str) -> _BridgedAsyncWriteLock:
    """返回指定库的异步写锁（按当前运行事件循环隔离，并与同步写锁互斥）。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        locks = _default_locks
    else:
        loop_locks = _loop_locks.get(loop)
        if loop_locks is None:
            loop_locks = {}
            _loop_locks[loop] = loop_locks
        locks = loop_locks
    lock = locks.get(alias)
    if lock is None:
        lock = _BridgedAsyncWriteLock(asyncio.Lock(), _get_base_lock(alias))
        locks[alias] = lock
    return lock


def get_sync_db_write_lock(alias: str) -> _SyncReentrantWriteLock:
    """返回指定库的进程内同步可重入写锁（线程安全惰性创建，并与异步写锁互斥）。"""
    lock = _sync_locks.get(alias)
    if lock is None:
        with _sync_locks_guard:
            lock = _sync_locks.get(alias)
            if lock is None:
                lock = _SyncReentrantWriteLock(_get_base_lock(alias))
                _sync_locks[alias] = lock
    return lock


def reset_db_locks() -> None:
    """清理未处于锁定状态的异步写锁，保留仍在途的锁避免破坏互斥。"""
    for alias in [k for k, lock in _default_locks.items() if not lock.locked()]:
        del _default_locks[alias]
    for loop in list(_loop_locks.keys()):
        locks = _loop_locks.get(loop)
        if not locks:
            continue
        for alias in [k for k, lock in locks.items() if not lock.locked()]:
            del locks[alias]
        if not locks or loop.is_closed():
            _loop_locks.pop(loop, None)
