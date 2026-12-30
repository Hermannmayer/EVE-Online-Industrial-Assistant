"""SQLite 显式写事务工作单元（UnitOfWork），统一 timeout=30.0 与 BEGIN IMMEDIATE。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import TracebackType


class UnitOfWork:
    """管理单条 SQLite 写连接的原子事务上下文管理器。"""

    def __init__(self, db_path: str | Path, *, timeout: float = 30.0) -> None:
        self._db_path = str(db_path)
        self._timeout = timeout
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        """返回当前活跃连接；未进入上下文时抛出 RuntimeError。"""
        if self._conn is None:
            raise RuntimeError("UnitOfWork 尚未进入 with 上下文")
        return self._conn

    def __enter__(self) -> UnitOfWork:
        conn = sqlite3.connect(self._db_path, timeout=self._timeout)
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("BEGIN IMMEDIATE")
        self._conn = conn
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        conn = self._conn
        self._conn = None
        if conn is None:
            return
        try:
            if exc_type is None:
                conn.commit()
            else:
                conn.rollback()
        finally:
            conn.close()
