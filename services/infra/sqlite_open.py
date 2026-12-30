"""轻量 SQLite 连接、表存在性检查与幂等补列叶模块（零业务层依赖，供迁移与仓储共享）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH

DB_PATH_MAP: dict[str, str] = {
    "ref": REF_DB_PATH,
    "mkt": MKT_DB_PATH,
    "user": USR_DB_PATH,
    "bp": BP_DB_PATH,
}


def open_sqlite(db_path: str, *, timeout: float = 30.0) -> sqlite3.Connection:
    """打开带 busy_timeout=30000 的 SQLite 连接。"""
    conn = sqlite3.connect(db_path, timeout=timeout)
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def with_conn(db_path: str, conn: sqlite3.Connection | None) -> Iterator[tuple[sqlite3.Connection, bool]]:
    """复用传入连接或打开新连接；仅在自建连接时负责关闭。"""
    own_conn = conn is None
    c: sqlite3.Connection = open_sqlite(db_path) if conn is None else conn
    try:
        yield c, own_conn
    finally:
        if own_conn:
            c.close()


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """检查连接中是否存在指定表。"""
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return cur.fetchone() is not None


def exec_statements(conn: sqlite3.Connection, sql: str) -> None:
    """在当前事务内逐条执行分号分隔的 SQL 语句（避免 executescript 隐式提交）。"""
    for raw in sql.split(";"):
        stmt = raw.strip()
        if stmt:
            conn.execute(stmt)


def add_columns(
    db_path: str,
    table: str,
    columns: list[tuple[str, str]],
    conn: sqlite3.Connection | None = None,
) -> int:
    """批量 ADD COLUMN，忽略已存在的列；返回实际新增列数。"""
    added = 0
    own_conn = conn is None
    c: sqlite3.Connection = open_sqlite(db_path) if conn is None else conn
    try:
        if not table_exists(c, table):
            log.warning(
                "补列跳过：表 %s 不存在（待补 %d 列：%s）",
                table,
                len(columns),
                ",".join(name for name, _type in columns),
            )
            return 0
        for col_name, col_type in columns:
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                added += 1
            except sqlite3.OperationalError as e:
                if "duplicate" in str(e).lower():
                    continue
                raise
        if own_conn:
            c.commit()
        return added
    finally:
        if own_conn:
            c.close()


__all__ = ["DB_PATH_MAP", "add_columns", "exec_statements", "open_sqlite", "table_exists", "with_conn"]
