"""
DatabaseManager — 多库连接管理器（连接复用 + WAL 并发加固版）

封装四个独立数据库的连接管理，支持 ATTACH DATABASE 跨库查询。
同一线程内相同配置的连接自动复用，避免重复打开和 ATTACH 开销。

加固特性（v19）：
- 首次建连仅在非 WAL 模式时切换 `PRAGMA journal_mode=WAL`，避免新建连接触发排他锁竞争；
- 统一设置 `PRAGMA journal_size_limit=67108864`（64MB 上限），防止 900MB+ 大库 WAL 无限膨胀；
- 提供 `write_transaction()`（按库 RLock + `BEGIN IMMEDIATE`），杜绝并发写入 `DEFERRED -> RESERVED`
  升级触发的 `SQLITE_BUSY`；
- 提供 `checkpoint(db_name, mode)` 与 `checkpoint_all(mode)`，支持后台 `PASSIVE` 与退出期 `TRUNCATE`。

用法:
    db = DatabaseManager()
    with db.connect('user', 'ref', 'mkt') as conn:
        cursor = conn.execute("SELECT * FROM ref.item i JOIN mkt.market_prices mp ...")
    with db.write_transaction('user') as conn:
        conn.execute("INSERT INTO ...")
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from typing import Any, Literal

from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH
from core.paths import db_path as resolve_db_path
from core.sql_utils import SQLITE_IN_CHUNK, chunked, in_placeholders

# 数据库标识符
DB_ALIAS = Literal["ref", "mkt", "user", "bp"]
CHECKPOINT_MODE = Literal["PASSIVE", "FULL", "RESTART", "TRUNCATE"]
_VALID_CHECKPOINT_MODES = frozenset({"PASSIVE", "FULL", "RESTART", "TRUNCATE"})

_INITIAL_DB_DEFAULTS: dict[str, str] = {
    "ref": REF_DB_PATH,
    "mkt": MKT_DB_PATH,
    "user": USR_DB_PATH,
    "bp": BP_DB_PATH,
}


class _DynamicDbPathMap(dict[str, str]):
    """兼容 dict API 的动态数据库路径映射：未显式覆写时实时读取 core.paths.db_path。"""

    def __init__(self, defaults: dict[str, str]) -> None:
        super().__init__(defaults)
        self._defaults = dict(defaults)
        self._overrides: dict[str, str] = {}

    def _resolve(self, alias: str) -> str:
        if alias in self._overrides:
            return self._overrides[alias]
        if alias in self._defaults:
            return resolve_db_path(alias)
        raise KeyError(alias)

    def __getitem__(self, key: str) -> str:
        return self._resolve(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self._resolve(key)
        except KeyError:
            return default

    def __setitem__(self, key: str, value: str) -> None:
        if key in self._defaults and value == self._defaults[key]:
            self._overrides.pop(key, None)
        else:
            self._overrides[key] = value
        super().__setitem__(key, value)

    def __delitem__(self, key: str) -> None:
        self._overrides.pop(key, None)
        super().__delitem__(key)

    def pop(self, key: str, *args: Any) -> Any:
        self._overrides.pop(key, None)
        if key in self:
            val = self._resolve(key)
            super().__delitem__(key)
            return val
        if args:
            return args[0]
        raise KeyError(key)

    def clear(self) -> None:
        self._overrides.clear()
        super().clear()

    def update(self, *args: Any, **kwargs: Any) -> None:
        for k, v in dict(*args, **kwargs).items():
            self[k] = v

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and (key in self._overrides or super().__contains__(key))

    def __iter__(self):
        return super().__iter__()

    def keys(self):
        return super().keys()

    def values(self):
        return [self._resolve(k) for k in super().__iter__()]

    def items(self):
        return [(k, self._resolve(k)) for k in super().__iter__()]

    def copy(self) -> dict[str, str]:
        return {k: self._resolve(k) for k in super().__iter__()}


DB_PATH_MAP: dict[str, str] = _DynamicDbPathMap(_INITIAL_DB_DEFAULTS)

_BUSY_TIMEOUT_MS = 30000
_JOURNAL_SIZE_LIMIT_BYTES = 67108864  # 64 MB
_MMAP_DB_ALIASES = frozenset({"ref", "mkt", "bp"})
_MMAP_SIZE_BYTES = 64 * 1024 * 1024  # 64 MB
_MAX_CONNS_PER_THREAD = 4
_CACHE_SIZE_MAP = {
    "ref": -32000,
    "mkt": -32000,
    "user": -8000,
    "bp": -16000,
}


def _apply_mmap_safe(conn: sqlite3.Connection, db_alias: str) -> None:
    """为只读/重读库尝试启用 64MB mmap；不支持时静默忽略。"""
    if db_alias not in _MMAP_DB_ALIASES:
        return
    try:
        conn.execute(f"PRAGMA mmap_size={_MMAP_SIZE_BYTES}")
    except sqlite3.OperationalError:
        pass


def _configure_connection(conn: sqlite3.Connection, db_alias: str) -> None:
    """为新建立的 SQLite 连接统一应用并发与 WAL 参数。

    仅在当前 journal_mode 非 WAL 时才执行 `PRAGMA journal_mode=WAL`，
    避免每次新建连接都向 SQLite 申请写/排他锁，防止与后台线程关连/checkpoint 互斥卡死主线程。
    """
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    mode_row = conn.execute("PRAGMA journal_mode").fetchone()
    if not mode_row or str(mode_row[0]).lower() != "wal":
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute(f"PRAGMA journal_size_limit={_JOURNAL_SIZE_LIMIT_BYTES}")
    cache_size = _CACHE_SIZE_MAP.get(db_alias, -16000)
    conn.execute(f"PRAGMA cache_size={cache_size}")
    _apply_mmap_safe(conn, db_alias)
    if db_alias == "user":
        conn.execute("PRAGMA foreign_keys=ON")


class DatabaseManager:
    """线程安全的多数据库连接管理器（连接复用 + 写事务串行化版）

    同一线程内，相同 (primary, attach) 配置的连接会自动复用，
    避免重复打开物理连接和执行 ATTACH DATABASE。
    """

    def __init__(self) -> None:
        self._local = threading.local()
        self._registry_lock = threading.Lock()
        self._barrier_cond = threading.Condition(self._registry_lock)
        self._write_locks: dict[str, threading.RLock] = {alias: threading.RLock() for alias in DB_PATH_MAP}
        self._active_checkouts: int = 0
        self._closing: bool = False
        self._all_connections: list[sqlite3.Connection] = []
        self._thread_caches: list[tuple[int, dict[str, sqlite3.Connection]]] = []
        self._thread_paths: list[tuple[int, dict[str, tuple[str, ...]]]] = []
        self._thread_depths: list[tuple[int, dict[str, int]]] = []

    def _reap_dead_threads_locked(self) -> None:
        """清理已退出线程遗留的连接缓存与深度表，避免短命线程导致连接与内存泄漏。"""
        alive = {t.ident for t in threading.enumerate() if t.ident is not None}
        if not alive:
            return
        surviving_caches: list[tuple[int, dict[str, sqlite3.Connection]]] = []
        dead_conns: list[sqlite3.Connection] = []
        for tid, cache in self._thread_caches:
            if tid in alive:
                surviving_caches.append((tid, cache))
            else:
                dead_conns.extend(cache.values())
                cache.clear()
        self._thread_caches = surviving_caches
        self._thread_paths = [(tid, paths) for tid, paths in self._thread_paths if tid in alive]
        self._thread_depths = [(tid, depths) for tid, depths in self._thread_depths if tid in alive]
        if dead_conns:
            dead_ids = {id(c) for c in dead_conns}
            self._all_connections = [c for c in self._all_connections if id(c) not in dead_ids]
            for conn in dead_conns:
                try:
                    conn.close()
                except Exception:
                    log.debug("回收已退出线程 SQLite 连接失败", exc_info=True)

    # ---- 内部：按线程缓存连接 ----

    def _get_cache(self) -> dict[str, sqlite3.Connection]:
        """获取当前线程的连接缓存字典"""
        if not hasattr(self._local, "connections"):
            cache: dict[str, sqlite3.Connection] = {}
            self._local.connections = cache
            tid = threading.get_ident()
            with self._registry_lock:
                self._reap_dead_threads_locked()
                self._thread_caches.append((tid, cache))
        caches: dict[str, sqlite3.Connection] = self._local.connections
        return caches

    def _get_conn_paths(self) -> dict[str, tuple[str, ...]]:
        """获取当前线程按连接 key 记录的物理路径元组字典。"""
        if not hasattr(self._local, "conn_paths"):
            conn_paths: dict[str, tuple[str, ...]] = {}
            self._local.conn_paths = conn_paths
            tid = threading.get_ident()
            with self._registry_lock:
                self._thread_paths.append((tid, conn_paths))
        paths_map: dict[str, tuple[str, ...]] = self._local.conn_paths
        return paths_map

    def _get_depths(self) -> dict[str, int]:
        """获取当前线程按连接 key 维护的事务嵌套深度字典。"""
        if not hasattr(self._local, "depths"):
            depths: dict[str, int] = {}
            self._local.depths = depths
            tid = threading.get_ident()
            with self._registry_lock:
                self._thread_depths.append((tid, depths))
        depths_map: dict[str, int] = self._local.depths
        return depths_map

    @staticmethod
    def _cache_key(primary: str, attach: tuple[str, ...]) -> str:
        """生成连接配置的唯一缓存 key：primary:sorted_unique_attach"""
        unique_attach = tuple(sorted({a for a in attach if a != primary}))
        return f"{primary}:{','.join(unique_attach)}"

    def _get_or_create(self, primary: DB_ALIAS, attach: tuple[str, ...]) -> sqlite3.Connection:
        """从缓存获取连接，不存在则创建并缓存"""
        cache = self._get_cache()
        valid_aliases = set(DB_PATH_MAP.keys())
        if primary not in valid_aliases:
            raise ValueError(f"Unknown database alias: {primary}")
        for alias in attach:
            if alias not in valid_aliases:
                raise ValueError(f"Unknown database alias: {alias}")

        key = self._cache_key(primary, attach)
        unique_attach = tuple(sorted({a for a in attach if a != primary}))
        target_paths = (DB_PATH_MAP[primary], *(DB_PATH_MAP[a] for a in unique_attach))
        conn_paths = self._get_conn_paths()

        if key in cache:
            if conn_paths.get(key) == target_paths:
                conn = cache.pop(key)
                cache[key] = conn
                return conn
            stale_conn = cache.pop(key)
            conn_paths.pop(key, None)
            with self._registry_lock:
                self._all_connections = [c for c in self._all_connections if c is not stale_conn]
            try:
                stale_conn.close()
            except Exception:
                log.debug("路径变更关闭旧 SQLite 连接失败 key=%s", key, exc_info=True)

        depths = self._get_depths()
        while len(cache) >= _MAX_CONNS_PER_THREAD:
            evict_key = next((k for k in cache if depths.get(k, 0) == 0), None)
            if evict_key is None:
                break
            old_conn = cache.pop(evict_key)
            conn_paths.pop(evict_key, None)
            with self._registry_lock:
                self._all_connections = [c for c in self._all_connections if c is not old_conn]
            try:
                old_conn.close()
            except Exception:
                log.debug("LRU 淘汰关闭 SQLite 连接失败 key=%s", evict_key, exc_info=True)

        db_path = DB_PATH_MAP[primary]
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)

        _configure_connection(conn, primary)

        # ATTACH 辅助库
        attached = set()
        for alias in attach:
            if alias == primary or alias in attached:
                continue
            attached.add(alias)
            other_path = DB_PATH_MAP[alias]
            safe_path = other_path.replace("\\", "/").replace("'", "''")
            conn.execute(f"ATTACH DATABASE '{safe_path}' AS {alias}")
        if "user" in attached:
            conn.execute("PRAGMA foreign_keys=ON")

        conn.row_factory = sqlite3.Row
        cache[key] = conn
        conn_paths[key] = target_paths
        with self._registry_lock:
            self._all_connections.append(conn)
        return conn

    def shrink_memory(self) -> None:
        """对当前线程缓存的空闲 SQLite 连接执行 shrink_memory，释放页缓存。"""
        cache = self._get_cache()
        depths = self._get_depths()
        for k, conn in list(cache.items()):
            if depths.get(k, 0) != 0:
                continue
            try:
                conn.execute("PRAGMA shrink_memory")
            except Exception:
                log.debug("SQLite shrink_memory 失败 key=%s", k, exc_info=True)

    # ---- 公开 API ----

    @contextmanager
    def connect(self, primary: DB_ALIAS, *attach: DB_ALIAS) -> Generator[sqlite3.Connection]:
        """获取连接（自动复用），ATTACH 需要的辅助库。

        同一线程内相同配置的连接会自动复用，无需重复 ATTACH。
        连接在 with 块结束时 commit/rollback 但不关闭，留给后续复用。
        """
        key = self._cache_key(primary, tuple(attach))
        depths = self._get_depths()
        prev_depth = depths.get(key, 0)
        with self._barrier_cond:
            # 仅在顶层新事务等待维护屏障；嵌套调用已持有活跃计数，避免自死锁
            if prev_depth == 0:
                while self._closing:
                    self._barrier_cond.wait()
            self._active_checkouts += 1
        try:
            conn = self._get_or_create(primary, tuple(attach))
            depth = prev_depth + 1
            depths[key] = depth
            sp_name = f"sp_{depth}"
            if prev_depth > 0:
                conn.execute(f"SAVEPOINT {sp_name}")
            try:
                yield conn
                if prev_depth > 0:
                    conn.execute(f"RELEASE SAVEPOINT {sp_name}")
                else:
                    conn.commit()
            except Exception:
                if prev_depth > 0:
                    conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                    conn.execute(f"RELEASE SAVEPOINT {sp_name}")
                else:
                    conn.rollback()
                raise
            finally:
                depths[key] = prev_depth
        finally:
            with self._barrier_cond:
                self._active_checkouts = max(0, self._active_checkouts - 1)
                if self._closing and self._active_checkouts == 0:
                    self._barrier_cond.notify_all()

    @contextmanager
    def write_transaction(self, primary: DB_ALIAS, *attach: DB_ALIAS) -> Generator[sqlite3.Connection]:
        """进程内按库串行化 + `BEGIN IMMEDIATE` 写事务。

        解决并发读升级为写（DEFERRED → RESERVED）时触发 `SQLITE_BUSY` 的问题；
        使用可重入 `RLock`，允许同线程嵌套调用（内层自动退化为 `SAVEPOINT`）。
        """
        if primary not in self._write_locks:
            raise ValueError(f"Unknown database alias: {primary}")
        lock = self._write_locks[primary]
        with lock, self.connect(primary, *attach) as conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            yield conn

    def query_all(
        self,
        primary: DB_ALIAS,
        sql: str,
        params: Sequence[Any] = (),
        *attach: DB_ALIAS,
    ) -> list[sqlite3.Row]:
        """执行只读查询并返回全部结果行。"""
        with self.connect(primary, *attach) as conn:
            return list(conn.execute(sql, params).fetchall())

    def query_one(
        self,
        primary: DB_ALIAS,
        sql: str,
        params: Sequence[Any] = (),
        *attach: DB_ALIAS,
    ) -> sqlite3.Row | None:
        """执行只读查询并返回首行，无匹配时返回 None。"""
        with self.connect(primary, *attach) as conn:
            row: sqlite3.Row | None = conn.execute(sql, params).fetchone()
            return row

    def query_by_ids(
        self,
        primary: DB_ALIAS,
        sql_template: str,
        ids: Iterable[Any],
        *,
        prefix_params: Sequence[Any] = (),
        suffix_params: Sequence[Any] = (),
        attach: tuple[DB_ALIAS, ...] = (),
        chunk_size: int = SQLITE_IN_CHUNK,
    ) -> list[sqlite3.Row]:
        """按 ID 列表去重保序分块执行 IN 查询，合并返回全部结果行；空输入不建连。"""
        unique_ids = list(dict.fromkeys(ids))
        if not unique_ids:
            return []
        rows: list[sqlite3.Row] = []
        with self.connect(primary, *attach) as conn:
            for batch in chunked(unique_ids, chunk_size):
                sql = sql_template.format(placeholders=in_placeholders(len(batch)))
                params = (*prefix_params, *batch, *suffix_params)
                rows.extend(conn.execute(sql, params).fetchall())
        return rows

    def execute_write(
        self,
        primary: DB_ALIAS,
        sql: str,
        params: Sequence[Any] = (),
        *attach: DB_ALIAS,
    ) -> int:
        """在按库串行化写事务中执行单条写 SQL，返回受影响行数。"""
        with self.write_transaction(primary, *attach) as conn:
            cur = conn.execute(sql, params)
            return int(cur.rowcount)

    def checkpoint(
        self,
        db_name: DB_ALIAS,
        mode: CHECKPOINT_MODE = "PASSIVE",
    ) -> tuple[int, int, int]:
        """执行指定库的 WAL checkpoint，返回 `(busy, log_frames, checkpointed_frames)`。"""
        if db_name not in DB_PATH_MAP:
            raise ValueError(f"Unknown database alias: {db_name}")
        norm_mode = str(mode).upper()
        if norm_mode not in _VALID_CHECKPOINT_MODES:
            raise ValueError(f"Invalid checkpoint mode: {mode}")
        db_path = DB_PATH_MAP[db_name]
        if not os.path.exists(db_path):
            return (0, 0, 0)

        lock = self._write_locks[db_name]
        with lock:
            conn = self.direct_connect(db_name)
            try:
                row = conn.execute(f"PRAGMA wal_checkpoint({norm_mode})").fetchone()
                if row is None:
                    return (0, 0, 0)
                return (int(row[0]), int(row[1]), int(row[2]))
            finally:
                conn.close()

    def checkpoint_all(
        self,
        mode: CHECKPOINT_MODE = "TRUNCATE",
    ) -> dict[str, tuple[int, int, int]]:
        """对所有已存在的数据库执行 WAL checkpoint（退出收尾用，单项失败不阻断其余库）。"""
        results: dict[str, tuple[int, int, int]] = {}
        for alias in DB_PATH_MAP:
            try:
                results[alias] = self.checkpoint(alias, mode=mode)  # type: ignore[arg-type]
            except Exception:
                log.debug("WAL checkpoint(%s, %s) 跳过", alias, mode, exc_info=True)
        return results

    def direct_connect(self, db_alias: DB_ALIAS) -> sqlite3.Connection:
        """直接连接（不经过 context manager，不走缓存），用于 Worker/后台线程等简单场景。

        注意：调用方负责 close()，此连接不会被缓存。
        """
        db_path = DB_PATH_MAP[db_alias]
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        _configure_connection(conn, db_alias)
        return conn

    def close_thread_connections(self) -> None:
        """关闭并清理当前线程的缓存连接（Worker 线程退出时调用，防止 FD 泄漏）。"""
        cache = getattr(self._local, "connections", None)
        conn_paths = getattr(self._local, "conn_paths", None)
        depths = getattr(self._local, "depths", None)
        if not cache:
            return
        conns = list(cache.values())
        with self._registry_lock:
            cache.clear()
            if conn_paths is not None:
                conn_paths.clear()
            if depths is not None:
                depths.clear()
            conn_ids = {id(c) for c in conns}
            self._all_connections = [c for c in self._all_connections if id(c) not in conn_ids]
        for conn in conns:
            try:
                conn.close()
            except Exception:
                log.debug("线程连接关闭失败（忽略）", exc_info=True)

    @contextmanager
    def suspend_for_maintenance(self, timeout: float = 10.0) -> Generator[None]:
        """等待所有在途事务结束后关闭全部缓存连接，并在退出块前阻塞新的顶层连接。"""
        import time

        deadline = time.monotonic() + max(0.0, timeout)
        with self._barrier_cond:
            self._closing = True
            while self._active_checkouts > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    log.warning(
                        "close_all 等待在途事务超时（剩余 %d 个活跃连接），将强制关闭",
                        self._active_checkouts,
                    )
                    break
                self._barrier_cond.wait(timeout=remaining)
            conns = list(self._all_connections)
            self._all_connections.clear()
            for _tid, cache in self._thread_caches:
                cache.clear()
            for _tid, paths in self._thread_paths:
                paths.clear()
            for _tid, depths in self._thread_depths:
                depths.clear()
            self._reap_dead_threads_locked()
        for conn in conns:
            try:
                conn.close()
            except Exception:
                # 吞的是 sqlite 连接关闭异常：退出清理阶段，连接随进程释放
                log.debug("连接关闭失败（忽略，避免退出期抛错）", exc_info=True)
        try:
            yield
        finally:
            with self._barrier_cond:
                self._closing = False
                self._barrier_cond.notify_all()

    def close_all(self, timeout: float = 10.0) -> None:
        """安全关闭所有线程的缓存连接（等待在途事务完成后关库，应用退出或还原时调用）。"""
        with self.suspend_for_maintenance(timeout=timeout):
            pass


# 全局单例
_db_manager = None
_db_lock = threading.Lock()


def get_db() -> DatabaseManager:
    """获取全局 DatabaseManager 单例"""
    global _db_manager
    if _db_manager is None:
        with _db_lock:
            if _db_manager is None:
                _db_manager = DatabaseManager()
    return _db_manager
