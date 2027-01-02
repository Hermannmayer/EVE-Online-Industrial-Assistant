"""商业机库追加式幂等账本写入与重放仓储。"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from core.cache import TtlLRUCache
from core.cache_generation import register_cache_invalidator
from domain.inventory_ledger import (
    TERMINAL_ORDER_EVENTS,
    InventoryPosition,
    LedgerEntry,
    LedgerEventType,
    replay_ledger,
)
from repositories.uow import UnitOfWork

_LEDGER_POSITIONS_CACHE = TtlLRUCache(max_size=256, ttl_seconds=60)
_LEDGER_CACHE_LOCK = threading.Lock()


def invalidate_ledger_cache(hangar_id: int | None = None) -> None:
    """写路径提交后失效账本持仓重放缓存（传 None 全清）。"""
    with _LEDGER_CACHE_LOCK:
        _LEDGER_POSITIONS_CACHE.invalidate()


def ensure_ledger_table(conn: sqlite3.Connection) -> None:
    """确保当前连接存在 ``inventory_ledger`` 表与重放复合索引。"""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS inventory_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            idempotency_key TEXT NOT NULL UNIQUE,
            hangar_id INTEGER NOT NULL,
            type_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            qty_delta INTEGER NOT NULL DEFAULT 0,
            frozen_delta INTEGER NOT NULL DEFAULT 0,
            unit_cost REAL NOT NULL DEFAULT 0,
            sale_price REAL NOT NULL DEFAULT 0,
            realized_profit REAL NOT NULL DEFAULT 0,
            order_id INTEGER,
            char_id INTEGER NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'esi',
            note TEXT NOT NULL DEFAULT '',
            occurred_at TEXT NOT NULL DEFAULT (datetime('now'))
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_inv_ledger_hangar_type_id ON inventory_ledger(hangar_id, type_id, id)")


def append_ledger_entry_on_conn(conn: sqlite3.Connection, entry: LedgerEntry) -> bool:
    """在现有事务连接上幂等追加单条账本条目并失效重放缓存。"""
    ensure_ledger_table(conn)
    cur = conn.execute(_INSERT_LEDGER_SQL, _entry_to_params(entry))
    inserted = cur.rowcount == 1
    if inserted:
        invalidate_ledger_cache(entry.hangar_id)
    return inserted


_INSERT_LEDGER_SQL = """
INSERT OR IGNORE INTO inventory_ledger (
    idempotency_key, hangar_id, type_id, event_type,
    qty_delta, frozen_delta, unit_cost, sale_price, realized_profit,
    order_id, char_id, source, note, occurred_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _entry_to_params(entry: LedgerEntry) -> tuple[object, ...]:
    """将领域账本条目转换为 SQL 绑定参数元组。"""
    return (
        entry.idempotency_key,
        int(entry.hangar_id),
        int(entry.type_id),
        entry.event_type.value,
        int(entry.qty_delta),
        int(entry.frozen_delta),
        float(entry.unit_cost),
        float(entry.sale_price),
        float(entry.realized_profit),
        entry.order_id,
        int(entry.char_id),
        entry.source,
        entry.note,
        entry.occurred_at,
    )


def _row_to_entry(row: tuple[object, ...]) -> LedgerEntry:
    """将数据库查询行还原为领域 LedgerEntry 对象。"""
    return LedgerEntry(
        idempotency_key=str(row[0]),
        hangar_id=int(str(row[1])),
        type_id=int(str(row[2])),
        event_type=LedgerEventType(str(row[3])),
        qty_delta=int(str(row[4])),
        frozen_delta=int(str(row[5])),
        unit_cost=float(str(row[6])),
        sale_price=float(str(row[7])),
        realized_profit=float(str(row[8])),
        order_id=int(str(row[9])) if row[9] is not None else None,
        char_id=int(str(row[10])),
        source=str(row[11]),
        note=str(row[12]),
        occurred_at=str(row[13]),
    )


class InventoryLedgerRepository:
    """封装 ``inventory_ledger`` 表的幂等追加、终态查询与守恒重放。"""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)

    def append_entry(self, entry: LedgerEntry, *, conn: sqlite3.Connection | None = None) -> bool:
        """幂等追加单条账本条目；重复 ``idempotency_key`` 静默忽略并返回 False。"""
        return self.append_entries([entry], conn=conn) == 1

    def append_entries(self, entries: Sequence[LedgerEntry], *, conn: sqlite3.Connection | None = None) -> int:
        """单事务批量幂等追加账本条目，返回实际新增行数。"""
        if not entries:
            return 0
        if conn is not None:
            inserted = 0
            for entry in entries:
                cur = conn.execute(_INSERT_LEDGER_SQL, _entry_to_params(entry))
                if cur.rowcount == 1:
                    inserted += 1
            if inserted > 0:
                invalidate_ledger_cache()
            return inserted
        with UnitOfWork(self._db_path) as uow:
            inserted = self.append_entries(entries, conn=uow.conn)
        if inserted > 0:
            invalidate_ledger_cache()
        return inserted

    def get_terminal_order_ids(
        self,
        order_ids: Sequence[int],
        *,
        conn: sqlite3.Connection | None = None,
    ) -> set[int]:
        """查询已进入终态（完全成交或撤单回库）的 ``order_id`` 集合。"""
        clean_ids = sorted({int(oid) for oid in order_ids if int(oid) > 0})
        if not clean_ids:
            return set()
        term_values = [et.value for et in TERMINAL_ORDER_EVENTS]
        placeholders = ",".join("?" for _ in clean_ids)
        term_placeholders = ",".join("?" for _ in term_values)
        sql = (
            f"SELECT DISTINCT order_id FROM inventory_ledger "
            f"WHERE order_id IN ({placeholders}) AND event_type IN ({term_placeholders})"
        )
        own_conn = conn is None
        c = sqlite3.connect(self._db_path, timeout=30.0) if conn is None else conn
        try:
            rows = c.execute(sql, (*clean_ids, *term_values)).fetchall()
            return {int(r[0]) for r in rows if r[0] is not None}
        finally:
            if own_conn:
                c.close()

    def list_entries(
        self,
        hangar_id: int | None = None,
        type_id: int | None = None,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> list[LedgerEntry]:
        """按插入顺序读取账本事件列表（可选按机库与物品过滤）。"""
        clauses: list[str] = []
        params: list[object] = []
        if hangar_id is not None:
            clauses.append("hangar_id = ?")
            params.append(int(hangar_id))
        if type_id is not None:
            clauses.append("type_id = ?")
            params.append(int(type_id))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT idempotency_key, hangar_id, type_id, event_type, "
            "qty_delta, frozen_delta, unit_cost, sale_price, realized_profit, "
            "order_id, char_id, source, note, occurred_at "
            f"FROM inventory_ledger {where_sql} ORDER BY id ASC"
        )
        own_conn = conn is None
        c = sqlite3.connect(self._db_path, timeout=30.0) if conn is None else conn
        try:
            rows = c.execute(sql, params).fetchall()
            return [_row_to_entry(r) for r in rows]
        finally:
            if own_conn:
                c.close()

    def compute_positions(
        self,
        hangar_id: int | None = None,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> dict[tuple[int, int], InventoryPosition]:
        """重放账本事件计算守恒持仓快照（无外部连接时复用 60s 写失效缓存）。"""
        if conn is not None:
            return replay_ledger(self.list_entries(hangar_id=hangar_id, conn=conn))
        cache_key = f"{self._db_path}|{hangar_id if hangar_id is not None else '*'}"
        with _LEDGER_CACHE_LOCK:
            cached = _LEDGER_POSITIONS_CACHE.get(cache_key)
            if isinstance(cached, dict):
                return dict(cached)
        positions = replay_ledger(self.list_entries(hangar_id=hangar_id))
        with _LEDGER_CACHE_LOCK:
            _LEDGER_POSITIONS_CACHE.set(cache_key, positions)
        return dict(positions)


register_cache_invalidator(invalidate_ledger_cache)
