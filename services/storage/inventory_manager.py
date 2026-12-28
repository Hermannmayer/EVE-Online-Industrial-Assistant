"""
库存管理数据层 — 物品入库 / 加权平均成本 / 移动 / 估值 / 计划占用（机库与蓝图委托对应服务）
"""

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from core.constants import PLAN_LOCKED_STATUSES
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain.market_depth import sell_price_reliable
from services.infra.database_manager import DatabaseManager
from services.infra.terminology import term
from services.storage import blueprint_inventory_service as _blueprint_service
from services.storage import hangar_service as _hangar_service
from services.storage.blueprint_inventory_service import (  # noqa: F401
    _CATEGORY_STATUS,
    _IN_BATCH_SIZE,
    _RUNNING_PLAN_STATUSES,
    BLUEPRINT_STATUS_COPYING,
    BLUEPRINT_STATUS_INVENTION,
    BLUEPRINT_STATUS_MANUFACTURING,
    BLUEPRINT_STATUS_ORDERED,
    BLUEPRINT_STATUS_STOCKED,
    BLUEPRINT_STATUSES,
    STATE_BPC_INVENTABLE,
    STATE_BPO,
    STATE_IN_PLAN,
    STATE_NO_BLUEPRINT,
    STATE_STOCKED,
    _in_batches,
    _listed_type_ids,
    _stocked_type_ids,
    format_blueprint_status,
)
from services.storage.hangar_service import (  # noqa: F401
    _DEFAULT_HANGAR_SETTING_KEYS,
    DEFAULT_HANGARS,
)


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。"""
    return get_container().db


SCHEMA = """
CREATE TABLE IF NOT EXISTS hangars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    notes TEXT DEFAULT '',
    solar_system_id INTEGER DEFAULT NULL,
    facility_type TEXT DEFAULT NULL,
    facility_tax REAL DEFAULT NULL,
    rigs TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hangar_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    cost_price REAL DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY (hangar_id) REFERENCES hangars(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_inv_item ON inventory_items(hangar_id, type_id);

CREATE TABLE IF NOT EXISTS user_blueprints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hangar_id INTEGER NOT NULL,
    blueprint_type_id INTEGER NOT NULL,
    is_bpo INTEGER NOT NULL DEFAULT 1,
    me_level INTEGER NOT NULL DEFAULT 0,
    te_level INTEGER NOT NULL DEFAULT 0,
    runs INTEGER NOT NULL DEFAULT 1,
    quantity INTEGER NOT NULL DEFAULT 1,
    notes TEXT DEFAULT '',
    cost_per_run REAL DEFAULT 0,
    FOREIGN KEY (hangar_id) REFERENCES hangars(id) ON DELETE CASCADE
);
"""


_INIT_DB_PATHS: set[str] = set()


def _db_file_key(conn) -> str:
    """Resolve the underlying DB file path for once-only DDL guarding (empty for in-memory)."""
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if len(row) >= 3 and row[1] == "main" and row[2]:
                return str(row[2])
    except Exception:
        log.debug("services/inventory_manager.py:98 suppressed exception", exc_info=True)
        return ""
    return ""


def init_db(*, force: bool = False):
    """初始化用户库库存相关表结构并填充默认机库（按 DB 路径幂等执行一次）。"""
    with _default_db().connect("user") as conn:
        db_key = _db_file_key(conn)
        if not force and db_key and db_key in _INIT_DB_PATHS:
            return
        for stmt in SCHEMA.split(";"):
            s = stmt.strip()
            if s:
                conn.execute(s)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM hangars")
        if c.fetchone()[0] == 0:
            for name in DEFAULT_HANGARS:
                c.execute("INSERT INTO hangars (name) VALUES (?)", (name,))
        if db_key:
            _INIT_DB_PATHS.add(db_key)


def get_hangars() -> list[dict]:
    """委托 hangar_service.get_hangars。"""
    return _hangar_service.get_hangars(_db=_default_db())


def create_hangar(name: str, solar_system_id: int | None = None) -> int:
    """委托 hangar_service.create_hangar。"""
    return _hangar_service.create_hangar(name, solar_system_id, _db=_default_db())


def rename_hangar(hangar_id: int, name: str) -> bool:
    """委托 hangar_service.rename_hangar。"""
    return _hangar_service.rename_hangar(hangar_id, name, _db=_default_db())


def update_hangar_system(hangar_id: int, solar_system_id: int | None) -> bool:
    """委托 hangar_service.update_hangar_system。"""
    return _hangar_service.update_hangar_system(hangar_id, solar_system_id, _db=_default_db())


def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None = None) -> int | None:
    """委托 hangar_service.get_hangar_system_id。"""
    return _hangar_service.get_hangar_system_id(hangar_id, _db=_db or _default_db())


def get_hangar_name(hangar_id: int | None) -> str:
    """委托 hangar_service.get_hangar_name。"""
    return _hangar_service.get_hangar_name(hangar_id, _db=_default_db())


def get_default_mat_hangar_and_system() -> tuple[int | None, int | None]:
    """委托 hangar_service.get_default_mat_hangar_and_system。"""
    return _hangar_service.get_default_mat_hangar_and_system(_db=_default_db())


def get_default_mat_hangar_system_id() -> int | None:
    """委托 hangar_service.get_default_mat_hangar_system_id。"""
    return _hangar_service.get_default_mat_hangar_system_id(_db=_default_db())


def update_hangar_config(
    hangar_id: int,
    facility_type: str | None,
    facility_tax: float | None,
    rigs: list[int] | None,
) -> bool:
    """委托 hangar_service.update_hangar_config。"""
    return _hangar_service.update_hangar_config(hangar_id, facility_type, facility_tax, rigs, _db=_default_db())


def get_hangar_config(hangar_id: int | None) -> dict:
    """委托 hangar_service.get_hangar_config。"""
    return _hangar_service.get_hangar_config(hangar_id, _db=_default_db())


def hangar_references(hangar_id: int) -> list[str]:
    """委托 hangar_service.hangar_references。"""
    return _hangar_service.hangar_references(hangar_id, _db=_default_db())


def repoint_hangar_references(old_id: int, new_id: int) -> int:
    """委托 hangar_service.repoint_hangar_references。"""
    return _hangar_service.repoint_hangar_references(old_id, new_id, _db=_default_db())


def delete_hangar(hangar_id: int, *, repoint_to: int | None = None) -> bool:
    """委托 hangar_service.delete_hangar。"""
    return _hangar_service.delete_hangar(hangar_id, repoint_to=repoint_to, _db=_default_db())


def get_items(
    hangar_id: int,
    *,
    include_derived: bool = True,
    need_ids: set[int] | None = None,
) -> list[dict]:
    """机库物品列表。

    include_derived=False 只取基础字段（数量/成本/名称/卖单价），跳过计划占用聚合 ——
    供「粘贴导入预览」这类只用数量/名称的调用方（那个聚合要额外的跨库查询，
    且对同机库会重复算）。
    need_ids 非空时只返回这些 type_id 的行（预览只关心剪贴板里出现过的物品）。
    """
    with _default_db().connect("user", "ref", "mkt", "bp") as conn:
        c = conn.cursor()
        base_sql = """
            SELECT ii.id, ii.type_id, ii.quantity, ii.cost_price,
                   i.zh_name, i.en_name,
                   mp.sell_price, mp.buy_price, mp.buy_volume, mp.sell_volume
            FROM inventory_items ii
            LEFT JOIN ref.item i ON ii.type_id = i.type_id
            LEFT JOIN mkt.market_prices mp ON mp.type_id = i.type_id
                AND mp.region_id = 10000002
            WHERE ii.hangar_id = ?
            """
        if need_ids:
            rows = []
            for batch in chunked(sorted(need_ids)):
                placeholders = in_placeholders(len(batch))
                c.execute(f"{base_sql} AND ii.type_id IN ({placeholders})", [hangar_id, *batch])
                rows.extend(c.fetchall())
        else:
            c.execute(base_sql, [hangar_id])
            rows = c.fetchall()
        type_ids = list(dict.fromkeys(r[1] for r in rows))
        usage_map: dict[int, tuple[int, int]] = {}
        if include_derived and type_ids:
            locked_placeholders = in_placeholders(len(PLAN_LOCKED_STATUSES))
            for batch in chunked(type_ids):
                placeholders = in_placeholders(len(batch))
                c.execute(
                    f"""
                    SELECT bm.material_type_id,
                        COALESCE(SUM(CASE WHEN pp.status = 'pending'
                                         THEN bm.quantity * pp.runs * pp.parallels ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN pp.status IN ({locked_placeholders})
                                         THEN bm.quantity * pp.runs * pp.parallels ELSE 0 END), 0)
                    FROM production_plans pp
                    JOIN (SELECT product_type_id, activity, MIN(blueprint_type_id) AS blueprint_type_id
                          FROM bp.blueprint_products GROUP BY product_type_id, activity) bp
                        ON bp.product_type_id = pp.product_type_id AND bp.activity = COALESCE(NULLIF(pp.activity, ''), 'manufacturing')
                    JOIN bp.blueprint_materials bm ON bm.blueprint_type_id = bp.blueprint_type_id AND bm.activity = bp.activity
                    WHERE bm.material_type_id IN ({placeholders})
                    GROUP BY bm.material_type_id
                """,
                    (*PLAN_LOCKED_STATUSES, *batch),
                )
                for row in c.fetchall():
                    usage_map[int(row[0])] = (int(row[1] or 0), int(row[2] or 0))

        items = []
        for r in rows:
            tid = r[1]
            override = term.item_override(tid)
            display_name = override or (r[4] or r[5]) or str(tid)
            plan_qty, plan_active = usage_map.get(tid, (0, 0))

            stock_qty = r[2]
            remain = max(0, stock_qty - plan_qty)

            items.append(
                {
                    "id": r[0],
                    "type_id": tid,
                    "quantity": stock_qty,
                    "cost_price": r[3] or 0,
                    "zh_name": r[4] or "",
                    "en_name": r[5] or "",
                    "display_name": display_name,
                    "sell_price": r[6],
                    "buy_price": r[7],
                    "buy_volume": r[8],
                    "sell_volume": r[9],
                    "price_credible": sell_price_reliable(
                        {
                            "sell_price": r[6],
                            "buy_price": r[7],
                            "buy_volume": r[8],
                            "sell_volume": r[9],
                        }
                    ),
                    "plan_usage": plan_qty,
                    "plan_active": plan_active,
                    "plan_remain": remain,
                }
            )
        items.sort(key=lambda it: it["display_name"])
        return items


def get_item_price(type_id: int) -> float | None:
    """获取 Jita 星域物品最低卖单价，无数据时返回 None。"""
    with _default_db().connect("mkt") as conn:
        c = conn.cursor()
        c.execute("SELECT sell_price FROM market_prices WHERE type_id = ? AND region_id = 10000002 LIMIT 1", (type_id,))
        r = c.fetchone()
        return r[0] if r else None


def get_inventory_cost_map(_db: DatabaseManager | None = None) -> dict[int, tuple[int, float]]:
    """跨机库汇总各物品库存数量与加权平均成本（成本按数量加权）。

    零成本库存（cost_price 为 0 或 NULL）也计入库存，加权成本按 0 处理；
    quantity <= 0 的行不计入（视为无库存）。

    Args:
        _db: 可选注入的 DatabaseManager（便于测试）；None 时用模块级单例。

    Returns:
        {type_id: (总数量, 加权平均成本)}，仅含 quantity > 0 的物品。
    """
    conn_mgr = _db or _default_db()
    result: dict[int, tuple[int, float]] = {}
    with conn_mgr.connect("user") as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT type_id,
                   SUM(quantity) AS total_qty,
                   SUM(quantity * COALESCE(cost_price, 0)) / NULLIF(SUM(quantity), 0) AS avg_cost
            FROM inventory_items
            WHERE quantity > 0
            GROUP BY type_id
            """
        )
        for tid, qty, cost in c.fetchall():
            result[int(tid)] = (int(qty), float(cost or 0))
    return result


def add_item(hangar_id: int, type_id: int, quantity: int, cost_price: float = 0, *, conn=None) -> int:
    """把 quantity 件物品加入机库，按加权平均成本合并。

    conn: 可选注入的连接——调用方持有事务时传入，在同一连接上执行且**不提交**，
    由调用方统一 commit/rollback；None 时用缓存连接并自动提交。
    """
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
                (total_qty, round(avg_cost, 2), now, item_id),
            )
            return int(item_id)
        cur = c.execute(
            """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                     VALUES (?, ?, ?, ?, ?)""",
            (hangar_id, type_id, quantity, cost_price, now),
        )
        return cur.lastrowid or 0

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as conn:
        return _do(conn)


def set_item_quantity(
    hangar_id: int,
    type_id: int,
    quantity: int,
    cost_price: float | None = None,
    *,
    conn=None,
) -> int:
    """全量同步：把 (hangar_id, type_id) 的数量设为 quantity。

    quantity <= 0 时删除该行；cost_price 传入则覆盖单位成本，否则保留现值
    （新行默认 0）。供「剪贴板全量导入」覆盖机库数量用。

    conn: 可选注入的连接——调用方持有事务时传入，在同一连接上执行且**不提交**；
    None 时用缓存连接并自动提交。返回受影响 item_id（删除/未命中返回 0）。
    """
    if quantity < 0:
        return 0

    def _do(c) -> int:
        row = c.execute(
            "SELECT id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
            (hangar_id, type_id),
        ).fetchone()
        if quantity == 0:
            if row:
                c.execute("DELETE FROM inventory_items WHERE id = ?", (row[0],))
                return int(row[0])
            return 0
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        if row:
            old_qty = int(row[1] or 0)
            old_cost = float(row[2] or 0.0)
            if cost_price is None:
                new_cost = old_cost
            elif old_cost > 0 and quantity <= old_qty:
                # 全量同步缩量或持平：保留历史加权成本，不让快照市价/0 冲毁
                new_cost = old_cost
            elif old_cost > 0 and quantity > old_qty and cost_price > 0:
                # 全量同步增量：仅对新增部分按新价加权平均
                delta = quantity - old_qty
                new_cost = (old_qty * old_cost + delta * float(cost_price)) / quantity
            elif old_cost > 0 and cost_price <= 0:
                new_cost = old_cost
            else:
                new_cost = float(cost_price)
            c.execute(
                "UPDATE inventory_items SET quantity = ?, cost_price = ?, created_at = ? WHERE id = ?",
                (quantity, round(new_cost, 2), now, row[0]),
            )
            return int(row[0])
        new_cost = float(cost_price) if cost_price is not None else 0.0
        cur = c.execute(
            """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                     VALUES (?, ?, ?, ?, ?)""",
            (hangar_id, type_id, quantity, new_cost, now),
        )
        return cur.lastrowid or 0

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as conn:
        return _do(conn)


def update_cost_price(item_id: int, cost_price: float) -> bool:
    """直接覆盖该库存行的单位成本价（参数化 UPDATE，返回是否命中）。"""
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("UPDATE inventory_items SET cost_price = ? WHERE id = ?", (round(cost_price, 2), item_id))
        return c.rowcount > 0


def get_hangar_stock(hangar_id: int) -> dict[int, int]:
    """单机库库存快照 {type_id: quantity}（quantity > 0 才计入）。

    供「启动生产计划」材料校验/扣减使用。
    """
    result: dict[int, int] = {}
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute(
            "SELECT type_id, quantity FROM inventory_items WHERE hangar_id = ? AND quantity > 0",
            (hangar_id,),
        )
        for tid, qty in c.fetchall():
            result[int(tid)] = int(qty)
    return result


def get_hangar_cost_map(hangar_id: int) -> dict[int, float]:
    """单机库物品成本快照 {type_id: 加权平均成本}。

    轻量单查询（不走 get_items 的 N+1），供撤销启动返还时按原成本回补、避免稀释。
    """
    result: dict[int, float] = {}
    with _default_db().connect("user") as conn:
        rows = conn.execute(
            "SELECT type_id, cost_price FROM inventory_items WHERE hangar_id = ?",
            (hangar_id,),
        ).fetchall()
        for tid, cost in rows:
            result[int(tid)] = float(cost or 0)
    return result


def deduct_item(hangar_id: int, type_id: int, quantity: int, *, conn=None) -> int:
    """从机库扣减 quantity，返回实际扣减量。

    不足则扣到 0（不跨负、不报错）；扣减后余量为 0 则删除该行。
    扣减不改变成本价（加权平均成本仅在 add_item 时变动）。

    conn: 可选注入的连接——调用方持有事务时传入，在同一连接上执行且**不提交**，
    由调用方统一 commit/rollback；None 时用缓存连接并提交。
    """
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
        return deducted

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as conn:
        deducted = _do(conn)
        conn.commit()
        return deducted


def remove_item(item_id: int) -> bool:
    """删除指定库存行，返回是否命中删除。"""
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        return c.rowcount > 0


def update_quantity(item_id: int, quantity: int) -> bool:
    """更新指定库存行数量；quantity == 0 时删除该行，负数返回 False。"""
    if quantity < 0:
        return False
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        if quantity == 0:
            c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        else:
            c.execute("UPDATE inventory_items SET quantity = ? WHERE id = ?", (quantity, item_id))
        return c.rowcount > 0


def move_items(item_ids: list[int], to_hangar_id: int):
    """将指定库存行移动到目标机库，并按加权平均成本合并同物品（批量查询 + executemany）。"""
    clean_ids = list(dict.fromkeys(int(i) for i in item_ids if i is not None))
    if not clean_ids:
        return
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        src_rows: list[tuple[int, int, int, float]] = []
        for batch in chunked(clean_ids):
            ph = in_placeholders(len(batch))
            c.execute(
                f"SELECT id, hangar_id, type_id, quantity, cost_price FROM inventory_items WHERE id IN ({ph})",
                batch,
            )
            for rid, hangar_id, type_id, qty, cost in c.fetchall():
                if int(hangar_id) == int(to_hangar_id):
                    continue
                src_rows.append((int(rid), int(type_id), int(qty or 0), float(cost or 0.0)))

        if not src_rows:
            return

        delete_params = [(rid,) for rid, _tid, _qty, _cost in src_rows]
        move_type_ids = list(dict.fromkeys(tid for _rid, tid, _qty, _cost in src_rows))

        existing_map: dict[int, tuple[int, int, float]] = {}
        for batch in chunked(move_type_ids):
            ph = in_placeholders(len(batch))
            c.execute(
                f"SELECT id, type_id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id IN ({ph})",
                [to_hangar_id, *batch],
            )
            for eid, tid, old_q, old_c in c.fetchall():
                existing_map[int(tid)] = (int(eid), int(old_q or 0), float(old_c or 0.0))

        # 在内存中聚合可能重复的 type_id（按原始行顺序合并加权成本）
        merged_existing: dict[int, tuple[int, int, float]] = dict(existing_map)
        new_items: dict[int, tuple[int, float]] = {}
        for _rid, tid, qty, cost in src_rows:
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
) -> bool:
    """把源机库中 type_id 的物品**按数量整体**移到目标机库，返回是否移动。

    语义与 `move_items([item_id], ...)` 一致（整行合并进目标库、目标库加权平均成本），
    但直接按 (hangar_id, type_id) 定位，省掉一次 `get_items`（它会多跑研究成本 /
    计划占用等本处不需要的重活）。`conn` 非空时在同一事务内执行且不提交。
    """
    if conn is not None:
        return _move_item_row(conn, src_hangar, type_id, target_hangar)
    with _default_db().connect("user") as own_conn:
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
) -> tuple[int, int]:
    """按导入数据应用库存变更，返回 (added, moved)。

    data: ``ImportReviewDialog.get_import_data()`` 的逐行
        ``(type_id, delta_qty, cost_price, src_hangar_id)``。
    mode:
        ``"incremental"`` 增量累加——`delta_qty > 0` 才累加，只增不减；
        ``"full"`` 全量同步——按 ``targets`` 的最终数量覆盖（对话框算出的列）。
    targets: full 模式下 ``{type_id: 最终数量}``；跨机库移动行（``src_hangar`` 非空）
        不参与全量 set，保持移动语义。
    clear_missing: full 模式的**反向差集** —— 「目标机库里有、剪贴板里没有」的既有行
        ``{type_id: 该行现有数量}``（值只作调用方核对/日志用，服务**一律清零删行**，
        要设成别的数量请走 ``targets``）。由调用方算好传进来（service 拿不到剪贴板，
        也不该反查整库）；``incremental`` 只增不减，**永远不处理**它。
        与 ``targets`` 撞车时以 ``targets`` 为准（不清零）。

    **整批共用一个事务**：逐行各自开事务时每行一次 commit（= 一次 fsync），几百行就是
    秒级卡顿。单事务下任一行失败整体回滚 —— 与「库存修正」语义一致（要么全改，要么
    不改），不会留下改了一半的库存。
    """
    added = 0
    moved = 0
    with _default_db().connect("user") as conn:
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


def get_inventory_rows(hangar_id: int, *, region_id: int = 10000002) -> list[dict]:
    """机库物品明细行 —— 名称 / 分类 / 卖价 / 可信度 / 近 7 日均量 / 卖单量。

    **与 ~~get_total_value~~ 同一口径**（同一条 ~~sell_price_reliable~~ 判据、同一个 region），
    供 AI 盘点抽屉与工具层 ~~analytics.appraise~~ 使用。~~tests/test_ai_metrics.py~~ 有一条
    断言两者合计一致 —— 改这里的取价逻辑要一并看那边。

    近 7 日均量口径与 ~~services/market_advice_service~~ 的 ~~HISTORY_DAYS~~ 同义：
    ~~[今天 - 6, 今天]~~ 的 ~~volume~~ 之和 ÷ 7；窗口内**一条记录都没有** → ~~None~~
    （「没记录」不等于「0 成交」）。

    Returns:
        每项 ~~{type_id, name, quantity, unit_price, reliable, category, cost_price,
        day_volume, sell_volume}~~，按 ~~type_id~~ 聚合（同物品多行合并数量，
        成本取数量加权平均）。
    """
    rows: list[dict] = []
    with _default_db().connect("user", "mkt", "ref") as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT ii.type_id,
                   SUM(ii.quantity) AS qty,
                   SUM(ii.quantity * ii.cost_price) / NULLIF(SUM(ii.quantity), 0) AS cost,
                   MIN(COALESCE(NULLIF(i.zh_name, ''), i.en_name,
                                CAST(ii.type_id AS TEXT))) AS name,
                   MIN(COALESCE(NULLIF(cat.zh_name, ''),
                                NULLIF(i.zh_market_group_name, ''), '其他')) AS category,
                   MIN(mp.sell_price) AS sell_price,
                   MIN(mp.buy_price) AS buy_price,
                   MIN(mp.buy_volume) AS buy_volume,
                   MIN(mp.sell_volume) AS sell_volume
            FROM inventory_items ii
            LEFT JOIN ref.item i ON i.type_id = ii.type_id
            LEFT JOIN ref.category cat ON cat.category_id = i.category_id
            LEFT JOIN mkt.market_prices mp
                   ON mp.type_id = ii.type_id AND mp.region_id = ?
            WHERE ii.hangar_id = ? AND ii.quantity > 0
            GROUP BY ii.type_id
            ORDER BY ii.type_id
            """,
            (region_id, hangar_id),
        )
        raw = cursor.fetchall()
        cursor.execute(
            """
            SELECT type_id, SUM(volume)
            FROM mkt.price_history
            WHERE region_id = ? AND date >= date('now', 'localtime', '-6 days')
            GROUP BY type_id
            """,
            (region_id,),
        )
        volumes = {int(tid): float(total or 0) for tid, total in cursor.fetchall()}

    for type_id, qty, cost, name, category, sell_price, buy_price, buy_volume, sell_volume in raw:
        price = float(sell_price) if sell_price else None
        credible = (
            sell_price_reliable(
                {
                    "sell_price": sell_price,
                    "buy_price": buy_price,
                    "buy_volume": buy_volume,
                    "sell_volume": sell_volume,
                }
            )
            if price is not None
            else None
        )
        rows.append(
            {
                "type_id": int(type_id),
                "name": str(name or type_id),
                "quantity": int(qty or 0),
                "unit_price": price,
                "reliable": credible,
                "category": str(category or "其他"),
                "cost_price": float(cost) if cost else None,
                "day_volume": (volumes[int(type_id)] / 7.0) if int(type_id) in volumes else None,
                "sell_volume": float(sell_volume) if sell_volume is not None else None,
            }
        )
    return rows


def get_total_value(hangar_id: int, price_type: str = "sell", discount: float = 0) -> dict:
    """机库估值合计。

    **不可信的市价不进合计**，两侧各按自己的盘口判断：
    - `price_type="sell"`：用 `domain.market_depth.sell_price_reliable`（三态）判卖单价。
      病灶实例：type 23165 隔热剂在 Jita 的卖侧只有 1 笔 4 件挂单 @68,000,000（买侧 200 万件
      @12 ISK），106 件库存按最低卖单价就成了 72.08 亿 ISK —— 而按买盘只值 1,272 ISK。
    - `price_type="buy"`：买单价是买盘自己报的价，只要求 `buy_price > 0` 且 `buy_volume > 0`
      （有对手盘），**不**调用以 `sell_volume` 为准的 `sell_price_reliable` —— 否则卖侧极薄的
      高流动性买单会被误判成不可信而剔除。

    不可信的行改记进 `unreliable_total` / `unreliable_count`，供仓库页说明「N 项未计入」。

    「无价」的行（判据给 `None`）**不算不可信**：它们本来就没价可估，既不进 `market_total`
    也不进 `unreliable_*` —— 否则没市价的物品（基础矿物等）会把「未计入」刷成大数字。

    Returns:
        `market_total`（可信行合计）/ `discounted_total` / `discount` / `items_with_price`
        （**有价**行数，口径不变）/ `unreliable_total`（有价但不可信的金额合计）/
        `unreliable_count`（这类行数）。
    """
    col = "sell_price" if price_type == "sell" else "buy_price"
    with _default_db().connect("user", "mkt") as conn:
        c = conn.cursor()
        c.execute(
            f"""
            SELECT ii.quantity, mkt.market_prices.{col},
                   mkt.market_prices.buy_price, mkt.market_prices.buy_volume,
                   mkt.market_prices.sell_volume
            FROM inventory_items ii
            LEFT JOIN mkt.market_prices ON mkt.market_prices.type_id = ii.type_id
            AND mkt.market_prices.region_id = 10000002
            WHERE ii.hangar_id = ?
        """,
            (hangar_id,),
        )
        total = 0.0
        count = 0
        unreliable_total = 0.0
        unreliable_count = 0
        for qty, price, buy_price, buy_volume, sell_volume in c.fetchall():
            if not price:
                continue
            count += 1
            if price_type == "sell":
                credible = sell_price_reliable(
                    {
                        "sell_price": price,
                        "buy_price": buy_price,
                        "buy_volume": buy_volume,
                        "sell_volume": sell_volume,
                    }
                )
            else:
                credible = bool(buy_volume and buy_volume > 0)
            if credible is False:
                unreliable_total += qty * price
                unreliable_count += 1
                continue
            total += qty * price
        factor = (100 - discount) / 100
        return {
            "market_total": round(total, 2),
            "discounted_total": round(total * factor, 2),
            "discount": discount,
            "items_with_price": count,
            "unreliable_total": round(unreliable_total, 2),
            "unreliable_count": unreliable_count,
        }


def add_blueprint(
    hangar_id: int,
    blueprint_type_id: int,
    is_bpo: bool = True,
    me_level: int = 0,
    te_level: int = 0,
    runs: int = 1,
    quantity: int = 1,
    notes: str = "",
    cost_per_run: float = 0.0,
    *,
    conn=None,
) -> int:
    """委托 blueprint_inventory_service.add_blueprint。"""
    return _blueprint_service.add_blueprint(
        hangar_id,
        blueprint_type_id,
        is_bpo,
        me_level,
        te_level,
        runs,
        quantity,
        notes,
        cost_per_run,
        conn=conn,
        _db=_default_db(),
    )


def get_blueprints(hangar_id: int | None = None) -> list[dict]:
    """委托 blueprint_inventory_service.get_blueprints。"""
    return _blueprint_service.get_blueprints(hangar_id, _db=_default_db())


def update_blueprint(bp_id: int, *, conn=None, **kwargs) -> bool:
    """委托 blueprint_inventory_service.update_blueprint。"""
    return _blueprint_service.update_blueprint(bp_id, conn=conn, _db=_default_db(), **kwargs)


def delete_blueprint(bp_id: int, *, conn=None) -> bool:
    """委托 blueprint_inventory_service.delete_blueprint。"""
    return _blueprint_service.delete_blueprint(bp_id, conn=conn, _db=_default_db())


def delete_blueprints_batch(ids: list[int]) -> int:
    """委托 blueprint_inventory_service.delete_blueprints_batch。"""
    return _blueprint_service.delete_blueprints_batch(ids, _db=_default_db())


def move_blueprints_to_hangar(ids: list[int], hangar_id: int) -> int:
    """委托 blueprint_inventory_service.move_blueprints_to_hangar。"""
    return _blueprint_service.move_blueprints_to_hangar(ids, hangar_id, _db=_default_db())


def update_blueprints_batch(ids: list[int], **kwargs) -> int:
    """委托 blueprint_inventory_service.update_blueprints_batch。"""
    return _blueprint_service.update_blueprints_batch(ids, _db=_default_db(), **kwargs)


def get_blueprint_product_info(blueprint_type_id: int) -> dict | None:
    """委托 blueprint_inventory_service.get_blueprint_product_info。"""
    return _blueprint_service.get_blueprint_product_info(blueprint_type_id, _db=_default_db())


def get_blueprint_product_info_batch(bp_ids: list[int]) -> dict[int, dict]:
    """委托 blueprint_inventory_service.get_blueprint_product_info_batch。"""
    return _blueprint_service.get_blueprint_product_info_batch(bp_ids, _db=_default_db())


def get_blueprint_materials_batch(bp_ids: list[int]) -> dict[int, list[tuple[int, int]]]:
    """委托 blueprint_inventory_service.get_blueprint_materials_batch。"""
    return _blueprint_service.get_blueprint_materials_batch(bp_ids, _db=_default_db())


def check_blueprint_exists(blueprint_type_id: int) -> bool:
    """委托 blueprint_inventory_service.check_blueprint_exists。"""
    return _blueprint_service.check_blueprint_exists(blueprint_type_id, _db=_default_db())


def get_blueprint_tech_levels():
    """委托 blueprint_inventory_service.get_blueprint_tech_levels。"""
    return _blueprint_service.get_blueprint_tech_levels(_db=_default_db())


def get_blueprint_reaction_ids() -> set[int]:
    """委托 blueprint_inventory_service.get_blueprint_reaction_ids。"""
    return _blueprint_service.get_blueprint_reaction_ids(_db=_default_db())


def get_stock_and_order_flags(
    type_ids: Iterable[int], db: DatabaseManager | None = None
) -> dict[int, tuple[bool, bool]]:
    """委托 blueprint_inventory_service.get_stock_and_order_flags。"""
    return _blueprint_service.get_stock_and_order_flags(type_ids, db=db or _default_db())


def get_production_state_flags(type_ids: Iterable[int], db: DatabaseManager | None = None) -> dict[int, frozenset[str]]:
    """委托 blueprint_inventory_service.get_production_state_flags。"""
    return _blueprint_service.get_production_state_flags(type_ids, db=db or _default_db())


def get_blueprint_status_map(rows: Iterable[dict[str, Any]]) -> dict[int, str]:
    """委托 blueprint_inventory_service.get_blueprint_status_map。"""
    return _blueprint_service.get_blueprint_status_map(rows, _db=_default_db())
