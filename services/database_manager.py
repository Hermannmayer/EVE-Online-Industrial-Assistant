"""
DatabaseManager — 多库连接管理器（连接复用版）

封装三个独立数据库的连接管理，支持 ATTACH DATABASE 跨库查询。
同一线程内相同配置的连接自动复用，避免重复打开和 ATTACH 开销。

用法:
    db = DatabaseManager()
    with db.connect('user', 'ref', 'mkt') as conn:
        cursor = conn.execute("SELECT * FROM ref.item i JOIN mkt.market_prices mp ...")
"""

import os
import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal

from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH

# 数据库标识符
DB_ALIAS = Literal["ref", "mkt", "user", "bp"]
DB_PATH_MAP = {
    "ref": REF_DB_PATH,
    "mkt": MKT_DB_PATH,
    "user": USR_DB_PATH,
    "bp": BP_DB_PATH,
}

# 各库的 WAL 模式初始化 SQL
_DB_INIT_SQL = {
    "ref": """
        PRAGMA busy_timeout=30000;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-32000;
    """,
    "mkt": """
        PRAGMA busy_timeout=30000;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-32000;
    """,
    "user": """
        PRAGMA busy_timeout=30000;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-8000;
        PRAGMA foreign_keys=ON;
    """,
    "bp": """
        PRAGMA busy_timeout=30000;
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        PRAGMA temp_store=MEMORY;
        PRAGMA cache_size=-32000;
    """,
}

_MMAP_DB_ALIASES = frozenset({"ref", "mkt", "bp"})
_MMAP_SIZE_BYTES = 67108864  # 64 MB


def _apply_mmap_safe(conn: sqlite3.Connection, db_alias: str) -> None:
    """为只读/重读库尝试启用 64MB mmap；不支持时静默忽略。"""
    if db_alias not in _MMAP_DB_ALIASES:
        return
    try:
        conn.execute(f"PRAGMA mmap_size={_MMAP_SIZE_BYTES}")
    except sqlite3.OperationalError:
        pass


class DatabaseManager:
    """线程安全的多数据库连接管理器（连接复用版）

    同一线程内，相同 (primary, attach) 配置的连接会自动复用，
    避免重复打开物理连接和执行 ATTACH DATABASE。
    """

    def __init__(self):
        self._local = threading.local()
        self._registry_lock = threading.Lock()
        self._barrier_cond = threading.Condition(self._registry_lock)
        self._active_checkouts: int = 0
        self._closing: bool = False
        self._all_connections: list[sqlite3.Connection] = []
        self._thread_caches: list[dict[str, sqlite3.Connection]] = []
        self._thread_depths: list[dict[str, int]] = []

    # ---- 内部：按线程缓存连接 ----

    def _get_cache(self) -> dict[str, sqlite3.Connection]:
        """获取当前线程的连接缓存字典"""
        if not hasattr(self._local, "connections"):
            cache: dict[str, sqlite3.Connection] = {}
            self._local.connections = cache
            with self._registry_lock:
                self._thread_caches.append(cache)
        caches: dict[str, sqlite3.Connection] = self._local.connections
        return caches

    def _get_depths(self) -> dict[str, int]:
        """获取当前线程按连接 key 维护的事务嵌套深度字典。"""
        if not hasattr(self._local, "depths"):
            depths: dict[str, int] = {}
            self._local.depths = depths
            with self._registry_lock:
                self._thread_depths.append(depths)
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
        # 校验别名有效性
        valid_aliases = set(DB_PATH_MAP.keys())
        if primary not in valid_aliases:
            raise ValueError(f"Unknown database alias: {primary}")
        for alias in attach:
            if alias not in valid_aliases:
                raise ValueError(f"Unknown database alias: {alias}")

        key = self._cache_key(primary, attach)

        if key in cache:
            return cache[key]

        db_path = DB_PATH_MAP[primary]
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)

        # 初始化 PRAGMA（首次连接时设置，后续复用跳过）
        init_sql = _DB_INIT_SQL.get(primary, "")
        if init_sql:
            conn.executescript(init_sql)
        _apply_mmap_safe(conn, primary)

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
        with self._registry_lock:
            self._all_connections.append(conn)
        return conn

    # ---- 公开 API ----

    @contextmanager
    def connect(self, primary: DB_ALIAS, *attach: DB_ALIAS) -> Generator[sqlite3.Connection]:
        """获取连接（自动复用），ATTACH 需要的辅助库。

        同一线程内相同配置的连接会自动复用，无需重复 ATTACH。
        连接在 with 块结束时 commit/rollback 但不关闭，留给后续复用。

        用法:
            with db.connect('user', 'ref', 'mkt') as conn:
                conn.execute("SELECT * FROM ref.item ...")
                conn.execute("SELECT * FROM mkt.market_prices ...")

        参数:
            primary: 主数据库 ('ref', 'mkt', 'user', 'bp')
            attach:  需要 ATTACH 的辅助库列表（自动去重）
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

    def direct_connect(self, db_alias: DB_ALIAS) -> sqlite3.Connection:
        """直接连接（不经过 context manager，不走缓存），用于 Worker/后台线程等简单场景。

        注意：调用方负责 close()，此连接不会被缓存。
        """
        db_path = DB_PATH_MAP[db_alias]
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        mode_row = conn.execute("PRAGMA journal_mode").fetchone()
        if not mode_row or str(mode_row[0]).lower() != "wal":
            conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        cache_size = -8000 if db_alias == "user" else -32000
        conn.execute(f"PRAGMA cache_size={cache_size}")
        _apply_mmap_safe(conn, db_alias)
        if db_alias == "user":
            conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def close_thread_connections(self) -> None:
        """关闭并清理当前线程的缓存连接（Worker 线程退出时调用，防止 FD 泄漏）。"""
        cache = getattr(self._local, "connections", None)
        depths = getattr(self._local, "depths", None)
        if not cache:
            return
        conns = list(cache.values())
        with self._registry_lock:
            cache.clear()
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
            for cache in self._thread_caches:
                cache.clear()
            for depths in self._thread_depths:
                depths.clear()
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

    def close_all(self, timeout: float = 10.0):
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
