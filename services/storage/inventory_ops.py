"""库存跨机库转移与批量导入事务操作。"""

from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime

from core.container import get_container
from core.sql_utils import chunked, in_placeholders
from domain.inventory_ledger import LedgerEntry, LedgerEventType, make_idempotency_key
from repositories.inventory_ledger_repo import append_ledger_entry_on_conn
from services.infra.database_manager import DatabaseManager


def _record_ledger(
    conn: sqlite3.Connection,
    hangar_id: int,
    type_id: int,
    event_type: LedgerEventType,
    qty_delta: int,
    unit_cost: float = 0.0,
    *,
    source: str = "inventory_ops",
    note: str = "",
) -> None:
    """在同一事务内追加一条库存账本事件并失效持仓重放缓存。"""
    entry = LedgerEntry(
        idempotency_key=make_idempotency_key(
            source,
            event_type.value,
            int(hangar_id),
            int(type_id),
            int(qty_delta),
            time.time_ns(),
        ),
        hangar_id=int(hangar_id),
        type_id=int(type_id),
        event_type=event_type,
        qty_delta=int(qty_delta),
        unit_cost=max(0.0, float(unit_cost)),
        source=source,
        note=note,
        occurred_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
    )
    append_ledger_entry_on_conn(conn, entry)


def _resolve_db(_db: DatabaseManager | None) -> DatabaseManager:
    """优先使用注入的 _db，否则从容器获取默认 DatabaseManager。"""
    return _db if _db is not None else get_container().db


def add_item(
    hangar_id: int,
    type_id: int,
    quantity: int,
    cost_price: float = 0,
    *,
    conn=None,
    _db: DatabaseManager | None = None,
) -> int:
    """把 quantity 件物品加入机库，按加权平均成本合并。"""
    if quantity <= 0:
        return -1
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

    def _do(c) -> int:
        row = c.execute(
            "SELECT id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
            (hangar_id, type_id),
        ).fetchone()
        if row:
            item_id, old_qty, old_cost = row
            old_cost = old_cost or 0
            total_qty = old_qty + quantity
            avg_cost = (old_qty * old_cost + quantity * cost_price) / total_qty if total_qty > 0 else 0
            c.execute(
                "UPDATE inventory_items SET quantity = ?, cost_price = ?, created_at = ? WHERE id = ?",
                (total_qty, round(avg_cost, 4), now, item_id),
            )
            _record_ledger(c, hangar_id, type_id, LedgerEventType.STOCK_IN, quantity, cost_price, note="add_item")
            return int(item_id)
        cur = c.execute(
            """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                     VALUES (?, ?, ?, ?, ?)""",
            (hangar_id, type_id, quantity, round(cost_price, 4), now),
        )
        _record_ledger(c, hangar_id, type_id, LedgerEventType.STOCK_IN, quantity, cost_price, note="add_item")
        return cur.lastrowid or 0

    if conn is not None:
        return _do(conn)
    with _resolve_db(_db).connect("user") as own_conn:
        return _do(own_conn)


def set_item_quantity(
    hangar_id: int,
    type_id: int,
    quantity: int,
    cost_price: float | None = None,
    *,
    conn=None,
    _db: DatabaseManager | None = None,
) -> int:
    """全量同步：把 (hangar_id, type_id) 的数量设为 quantity；quantity <= 0 时删除该行。"""
    if quantity < 0:
        return 0

    def _do(c) -> int:
        row = c.execute(
            "SELECT id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
            (hangar_id, type_id),
        ).fetchone()
        if quantity == 0:
            if row:
                old_qty = int(row[1] or 0)
                c.execute("DELETE FROM inventory_items WHERE id = ?", (row[0],))
                if old_qty > 0:
                    _record_ledger(c, hangar_id, type_id, LedgerEventType.STOCK_ADJUST, -old_qty, 0.0, note="set_zero")
                return int(row[0])
            return 0
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        if row:
            old_qty = int(row[1] or 0)
            old_cost = float(row[2] or 0.0)
            if cost_price is None:
                new_cost = old_cost
            elif old_cost > 0 and quantity <= old_qty:
                new_cost = old_cost
            elif old_cost > 0 and quantity > old_qty and cost_price > 0:
                delta = quantity - old_qty
                new_cost = (old_qty * old_cost + delta * float(cost_price)) / quantity
            elif old_cost > 0 and cost_price <= 0:
                new_cost = old_cost
            else:
                new_cost = float(cost_price)
            c.execute(
                "UPDATE inventory_items SET quantity = ?, cost_price = ?, created_at = ? WHERE id = ?",
                (quantity, round(new_cost, 4), now, row[0]),
            )
            _record_ledger(
                c, hangar_id, type_id, LedgerEventType.STOCK_ADJUST, quantity - old_qty, new_cost, note="set_qty"
            )
            return int(row[0])
        new_cost = float(cost_price) if cost_price is not None else 0.0
        cur = c.execute(
            """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                     VALUES (?, ?, ?, ?, ?)""",
            (hangar_id, type_id, quantity, new_cost, now),
        )
        _record_ledger(c, hangar_id, type_id, LedgerEventType.STOCK_IN, quantity, new_cost, note="set_qty_init")
        return cur.lastrowid or 0

    if conn is not None:
        return _do(conn)
    with _resolve_db(_db).connect("user") as own_conn:
        return _do(own_conn)


def deduct_item(
    hangar_id: int,
    type_id: int,
    quantity: int,
    *,
    conn=None,
    _db: DatabaseManager | None = None,
) -> int:
    """从机库扣减 quantity，返回实际扣减量（不足则扣到 0 并删除该行）。"""
    if quantity <= 0:
        return 0

    def _do(c) -> int:
        row = c.execute(
            "SELECT id, quantity FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
            (hangar_id, type_id),
        ).fetchone()
        if not row:
            return 0
        item_id, cur = row
        deducted = min(int(cur), quantity)
        remaining = int(cur) - deducted
        if remaining <= 0:
            c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        else:
            c.execute("UPDATE inventory_items SET quantity = ? WHERE id = ?", (remaining, item_id))
        if deducted > 0:
            _record_ledger(c, hangar_id, type_id, LedgerEventType.STOCK_OUT, -deducted, 0.0, note="deduct_item")
        return deducted

    if conn is not None:
        return _do(conn)
    with _resolve_db(_db).connect("user") as own_conn:
        deducted = _do(own_conn)
        own_conn.commit()
        return deducted


def move_items(item_ids: list[int], to_hangar_id: int, *, _db: DatabaseManager | None = None):
    """将指定库存行移动到目标机库，并按加权平均成本合并同物品（批量查询 + executemany）。"""
    clean_ids = list(dict.fromkeys(int(i) for i in item_ids if i is not None))
    if not clean_ids:
        return
    with _resolve_db(_db).connect("user") as conn:
        c = conn.cursor()
        src_rows: list[tuple[int, int, int, int, float]] = []
        for batch in chunked(clean_ids):
            ph = in_placeholders(len(batch))
            c.execute(
                f"SELECT id, hangar_id, type_id, quantity, cost_price FROM inventory_items WHERE id IN ({ph})",
                batch,
            )
            for rid, hangar_id, type_id, qty, cost in c.fetchall():
                if int(hangar_id) == int(to_hangar_id):
                    continue
                src_rows.append((int(rid), int(hangar_id), int(type_id), int(qty or 0), float(cost or 0.0)))

        if not src_rows:
            return

        delete_params = [(rid,) for rid, _hid, _tid, _qty, _cost in src_rows]
        move_type_ids = list(dict.fromkeys(tid for _rid, _hid, tid, _qty, _cost in src_rows))

        existing_map: dict[int, tuple[int, int, float]] = {}
        for batch in chunked(move_type_ids):
            ph = in_placeholders(len(batch))
            c.execute(
                f"SELECT id, type_id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id IN ({ph})",
                [to_hangar_id, *batch],
            )
            for eid, tid, old_q, old_c in c.fetchall():
                existing_map[int(tid)] = (int(eid), int(old_q or 0), float(old_c or 0.0))

        merged_existing: dict[int, tuple[int, int, float]] = dict(existing_map)
        new_items: dict[int, tuple[int, float]] = {}
        for _rid, src_hid, tid, qty, cost in src_rows:
            if qty > 0:
                _record_ledger(conn, src_hid, tid, LedgerEventType.TRANSFER_OUT, -qty, cost, note="move_items")
                _record_ledger(conn, to_hangar_id, tid, LedgerEventType.TRANSFER_IN, qty, cost, note="move_items")
            if tid in merged_existing:
                eid, old_q, old_c = merged_existing[tid]
                total_q = old_q + qty
                avg_cost = (old_q * old_c + qty * cost) / total_q if total_q > 0 else 0.0
                merged_existing[tid] = (eid, total_q, avg_cost)
            elif tid in new_items:
                old_q, old_c = new_items[tid]
                total_q = old_q + qty
                avg_cost = (old_q * old_c + qty * cost) / total_q if total_q > 0 else 0.0
                new_items[tid] = (total_q, avg_cost)
            else:
                new_items[tid] = (qty, cost)

        update_params = [
            (total_q, round(avg_cost, 2), eid)
            for tid, (eid, total_q, avg_cost) in merged_existing.items()
            if merged_existing[tid] != existing_map[tid]
        ]
        insert_params = [
            (to_hangar_id, tid, qty, round(cost, 2) if qty > 0 else cost) for tid, (qty, cost) in new_items.items()
        ]

        c.executemany("DELETE FROM inventory_items WHERE id = ?", delete_params)
        if update_params:
            c.executemany("UPDATE inventory_items SET quantity = ?, cost_price = ? WHERE id = ?", update_params)
        if insert_params:
            c.executemany(
                """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                   VALUES (?, ?, ?, ?, datetime('now'))""",
                insert_params,
            )


def _move_item_between_hangars(
    src_hangar: int,
    type_id: int,
    target_hangar: int,
    *,
    conn: sqlite3.Connection | None = None,
    _db: DatabaseManager | None = None,
) -> bool:
    """把源机库中 type_id 的物品**按数量整体**移到目标机库，返回是否移动。

    `conn` 非空时在同一事务内执行且不提交。
    """
    if conn is not None:
        return _move_item_row(conn, src_hangar, type_id, target_hangar)
    with _resolve_db(_db).connect("user") as own_conn:
        return _move_item_row(own_conn, src_hangar, type_id, target_hangar)


def _move_item_row(
    conn: sqlite3.Connection,
    src_hangar: int,
    type_id: int,
    target_hangar: int,
) -> bool:
    """`_move_item_between_hangars` 的实际搬运（在同一连接/事务内，由调用方提交）。"""
    row = conn.execute(
        "SELECT quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
        (src_hangar, type_id),
    ).fetchone()
    if not row:
        return False
    qty = int(row[0] or 0)
    cost = float(row[1] or 0)
    if qty <= 0:
        return False
    conn.execute(
        "DELETE FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
        (src_hangar, type_id),
    )
    _record_ledger(conn, src_hangar, type_id, LedgerEventType.TRANSFER_OUT, -qty, cost, note="move_hangar")
    _record_ledger(conn, target_hangar, type_id, LedgerEventType.TRANSFER_IN, qty, cost, note="move_hangar")
    existing = conn.execute(
        "SELECT quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
        (target_hangar, type_id),
    ).fetchone()
    if existing:
        old_q = int(existing[0] or 0)
        old_c = float(existing[1] or 0)
        total_q = old_q + qty
        avg_cost = (old_q * old_c + qty * cost) / total_q if total_q > 0 else 0
        conn.execute(
            "UPDATE inventory_items SET quantity = ?, cost_price = ? WHERE hangar_id = ? AND type_id = ?",
            (total_q, round(avg_cost, 2), target_hangar, type_id),
        )
    else:
        conn.execute(
            """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                     VALUES (?, ?, ?, ?, datetime('now'))""",
            (target_hangar, type_id, qty, cost),
        )
    return True


def apply_inventory_import(
    hangar_id: int,
    data: list[tuple[int, int, float, int | None]],
    mode: str,
    targets: dict[int, int] | None = None,
    clear_missing: dict[int, int] | None = None,
    *,
    _db: DatabaseManager | None = None,
) -> tuple[int, int]:
    """按导入数据应用库存变更，返回 (added, moved)。

    data: ``(type_id, delta_qty, cost_price, src_hangar_id)`` 列表。
    mode: ``"incremental"`` 增量累加；``"full"`` 全量同步。
    targets: full 模式下 ``{type_id: 最终数量}``；跨机库移动行保持移动语义。
    clear_missing: full 模式的反向差集（目标机库有、剪贴板没有），一律清零删行；
        与 ``targets`` 撞车时以 ``targets`` 为准。
    """
    added = 0
    moved = 0
    with _resolve_db(_db).connect("user") as conn:
        for type_id, delta, price, src_hangar in data:
            if src_hangar is not None:
                if _move_item_between_hangars(src_hangar, type_id, hangar_id, conn=conn):
                    moved += 1
                continue
            if mode == "full":
                final_qty = (targets or {}).get(type_id)
                if final_qty is None:
                    continue
                if set_item_quantity(hangar_id, type_id, final_qty, price, conn=conn):
                    added += 1
            else:
                if delta <= 0:
                    continue
                rid = add_item(hangar_id, type_id, delta, price, conn=conn)
                if rid != -1:
                    added += 1
        if mode == "full" and clear_missing:
            for type_id in clear_missing:
                if targets and type_id in targets:
                    continue
                if set_item_quantity(hangar_id, int(type_id), 0, None, conn=conn):
                    added += 1
    return added, moved
