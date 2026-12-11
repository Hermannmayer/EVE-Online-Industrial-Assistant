"""并行初始化时对同一 SQLite 库的写操作串行化。

多个步骤并行下载时会写同一数据库（reference.db 有 items/implants/rigs/
industry/sde_data 五个写者）。WAL + busy_timeout 已缓解锁冲突，但大事务
并发写仍可能互相阻塞（database is locked）。这里提供 per-DB 的
asyncio.Lock，下载器在写库阶段显式获取，网络拉取 / YAML 解析保持并行。

注意：asyncio.Lock 惰性绑定首次使用的事件循环。初始化重试会新建
asyncio.run()，跨循环复用同一把锁会抛 "bound to a different event loop"。
因此每次 asyncio.run 前必须调 reset_db_locks()（由 InitService.start 负责）。
"""

import asyncio
import threading
import weakref

_loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)
_default_locks: dict[str, asyncio.Lock] = {}
_sync_locks: dict[str, threading.RLock] = {}
_sync_locks_guard = threading.Lock()


def get_db_write_lock(alias: str) -> asyncio.Lock:
    """返回指定库的异步写锁（按当前运行事件循环隔离，无运行循环时使用默认表）。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        locks = _default_locks
    else:
        locks = _loop_locks.get(loop)
        if locks is None:
            locks = {}
            _loop_locks[loop] = locks
    lock = locks.get(alias)
    if lock is None:
        lock = asyncio.Lock()
        locks[alias] = lock
    return lock


def get_sync_db_write_lock(alias: str) -> threading.RLock:
    """返回指定库的进程内同步可重入写锁（线程安全惰性创建）。"""
    lock = _sync_locks.get(alias)
    if lock is None:
        with _sync_locks_guard:
            lock = _sync_locks.get(alias)
            if lock is None:
                lock = threading.RLock()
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
