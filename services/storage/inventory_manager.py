"""库存管理数据层 — 物品入库 / 加权平均成本 / 委托机库、蓝图、查询与批量操作子模块。"""

import sqlite3
from collections.abc import Iterable
from typing import Any

from core.container import get_container
from core.logger import log
from domain.market_depth import sell_price_reliable
from services.infra.database_manager import DatabaseManager
from services.storage import blueprint_inventory_service as _blueprint_service
from services.storage import hangar_service as _hangar_service
from services.storage import inventory_ops as _ops
from services.storage import inventory_queries as _queries
from services.storage.blueprint_inventory_service import (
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
from services.storage.hangar_service import (
    _DEFAULT_HANGAR_SETTING_KEYS,
    DEFAULT_HANGARS,
)

__all__ = [
    "BLUEPRINT_STATUSES",
    "BLUEPRINT_STATUS_COPYING",
    "BLUEPRINT_STATUS_INVENTION",
    "BLUEPRINT_STATUS_MANUFACTURING",
    "BLUEPRINT_STATUS_ORDERED",
    "BLUEPRINT_STATUS_STOCKED",
    "DEFAULT_HANGARS",
    "SCHEMA",
    "STATE_BPC_INVENTABLE",
    "STATE_BPO",
    "STATE_IN_PLAN",
    "STATE_NO_BLUEPRINT",
    "STATE_STOCKED",
    "_CATEGORY_STATUS",
    "_DEFAULT_HANGAR_SETTING_KEYS",
    "_INIT_DB_PATHS",
    "_IN_BATCH_SIZE",
    "_RUNNING_PLAN_STATUSES",
    "_db_file_key",
    "_default_db",
    "_in_batches",
    "_listed_type_ids",
    "_move_item_between_hangars",
    "_move_item_row",
    "_stocked_type_ids",
    "add_blueprint",
    "add_item",
    "apply_inventory_import",
    "check_blueprint_exists",
    "create_hangar",
    "deduct_item",
    "delete_blueprint",
    "delete_blueprints_batch",
    "delete_hangar",
    "format_blueprint_status",
    "get_blueprint_materials_batch",
    "get_blueprint_product_info",
    "get_blueprint_product_info_batch",
    "get_blueprint_reaction_ids",
    "get_blueprint_status_map",
    "get_blueprint_tech_levels",
    "get_blueprints",
    "get_default_mat_hangar_and_system",
    "get_default_finished_hangar_id",
    "get_default_mat_hangar_system_id",
    "get_hangar_config",
    "get_hangar_cost_map",
    "get_hangar_name",
    "get_hangar_stock",
    "get_hangar_system_id",
    "get_hangars",
    "get_inventory_cost_map",
    "get_inventory_rows",
    "get_item_price",
    "get_items",
    "get_production_state_flags",
    "get_stock_and_order_flags",
    "get_total_value",
    "hangar_references",
    "init_db",
    "move_blueprints_to_hangar",
    "move_items",
    "remove_item",
    "rename_hangar",
    "repoint_hangar_references",
    "sell_price_reliable",
    "set_item_quantity",
    "update_blueprint",
    "update_blueprints_batch",
    "update_cost_price",
    "update_hangar_config",
    "update_hangar_system",
    "update_quantity",
]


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
        log.debug("services/inventory_manager.py suppressed exception", exc_info=True)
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


def get_default_finished_hangar_id() -> int | None:
    """委托 hangar_service.get_default_finished_hangar_id。"""
    return _hangar_service.get_default_finished_hangar_id()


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
    """委托 inventory_queries.get_items。"""
    return _queries.get_items(hangar_id, include_derived=include_derived, need_ids=need_ids, _db=_default_db())


def get_item_price(type_id: int) -> float | None:
    """委托 inventory_queries.get_item_price。"""
    return _queries.get_item_price(type_id, _db=_default_db())


def get_inventory_cost_map(_db: DatabaseManager | None = None) -> dict[int, tuple[int, float]]:
    """委托 inventory_queries.get_inventory_cost_map。"""
    return _queries.get_inventory_cost_map(_db=_db or _default_db())


def get_hangar_stock(hangar_id: int) -> dict[int, int]:
    """委托 inventory_queries.get_hangar_stock。"""
    return _queries.get_hangar_stock(hangar_id, _db=_default_db())


def get_hangar_cost_map(hangar_id: int) -> dict[int, float]:
    """委托 inventory_queries.get_hangar_cost_map。"""
    return _queries.get_hangar_cost_map(hangar_id, _db=_default_db())


def get_inventory_rows(hangar_id: int, *, region_id: int = 10000002) -> list[dict]:
    """委托 inventory_queries.get_inventory_rows。"""
    return _queries.get_inventory_rows(hangar_id, region_id=region_id, _db=_default_db())


def get_total_value(hangar_id: int, price_type: str = "sell", discount: float = 0) -> dict:
    """委托 inventory_queries.get_total_value。"""
    return _queries.get_total_value(hangar_id, price_type=price_type, discount=discount, _db=_default_db())


def add_item(hangar_id: int, type_id: int, quantity: int, cost_price: float = 0, *, conn=None) -> int:
    """委托 inventory_ops.add_item。"""
    return _ops.add_item(hangar_id, type_id, quantity, cost_price, conn=conn, _db=_default_db())


def set_item_quantity(
    hangar_id: int,
    type_id: int,
    quantity: int,
    cost_price: float | None = None,
    *,
    conn=None,
) -> int:
    """委托 inventory_ops.set_item_quantity。"""
    return _ops.set_item_quantity(hangar_id, type_id, quantity, cost_price, conn=conn, _db=_default_db())


def update_cost_price(item_id: int, cost_price: float) -> bool:
    """直接覆盖该库存行的单位成本价（参数化 UPDATE + 账本调整，返回是否命中）。"""
    from domain.inventory_ledger import LedgerEventType

    rounded = round(cost_price, 2)
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        row = c.execute("SELECT hangar_id, type_id FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
        c.execute("UPDATE inventory_items SET cost_price = ? WHERE id = ?", (rounded, item_id))
        if c.rowcount > 0 and row:
            _ops._record_ledger(
                c.connection,
                int(row[0]),
                int(row[1]),
                LedgerEventType.STOCK_ADJUST,
                0,
                max(0.0, rounded),
                note="update_cost_price",
            )
        return c.rowcount > 0


def deduct_item(hangar_id: int, type_id: int, quantity: int, *, conn=None) -> int:
    """委托 inventory_ops.deduct_item。"""
    return _ops.deduct_item(hangar_id, type_id, quantity, conn=conn, _db=_default_db())


def remove_item(item_id: int) -> bool:
    """删除指定库存行并记账 STOCK_OUT，返回是否命中删除。"""
    from domain.inventory_ledger import LedgerEventType

    with _default_db().connect("user") as conn:
        c = conn.cursor()
        row = c.execute("SELECT hangar_id, type_id, quantity FROM inventory_items WHERE id = ?", (item_id,)).fetchone()
        c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        if c.rowcount > 0 and row and int(row[2] or 0) > 0:
            _ops._record_ledger(
                c.connection,
                int(row[0]),
                int(row[1]),
                LedgerEventType.STOCK_OUT,
                -int(row[2]),
                0.0,
                note="remove_item",
            )
        return c.rowcount > 0


def update_quantity(item_id: int, quantity: int) -> bool:
    """更新指定库存行数量并记账 STOCK_ADJUST；quantity == 0 时删除该行，负数返回 False。"""
    if quantity < 0:
        return False
    from domain.inventory_ledger import LedgerEventType

    with _default_db().connect("user") as conn:
        c = conn.cursor()
        row = c.execute(
            "SELECT hangar_id, type_id, quantity, cost_price FROM inventory_items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if quantity == 0:
            c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        else:
            c.execute("UPDATE inventory_items SET quantity = ? WHERE id = ?", (quantity, item_id))
        if c.rowcount > 0 and row:
            old_qty = int(row[2] or 0)
            delta = int(quantity) - old_qty
            if delta != 0:
                _ops._record_ledger(
                    c.connection,
                    int(row[0]),
                    int(row[1]),
                    LedgerEventType.STOCK_ADJUST,
                    delta,
                    float(row[3] or 0.0),
                    note="update_quantity",
                )
        return c.rowcount > 0


def move_items(item_ids: list[int], to_hangar_id: int):
    """委托 inventory_ops.move_items。"""
    return _ops.move_items(item_ids, to_hangar_id, _db=_default_db())


def _move_item_between_hangars(
    src_hangar: int,
    type_id: int,
    target_hangar: int,
    *,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """委托 inventory_ops._move_item_between_hangars。"""
    return _ops._move_item_between_hangars(src_hangar, type_id, target_hangar, conn=conn, _db=_default_db())


def _move_item_row(conn: sqlite3.Connection, src_hangar: int, type_id: int, target_hangar: int) -> bool:
    """委托 inventory_ops._move_item_row。"""
    return _ops._move_item_row(conn, src_hangar, type_id, target_hangar)


def apply_inventory_import(
    hangar_id: int,
    data: list[tuple[int, int, float, int | None]],
    mode: str,
    targets: dict[int, int] | None = None,
    clear_missing: dict[int, int] | None = None,
) -> tuple[int, int]:
    """委托 inventory_ops.apply_inventory_import。"""
    return _ops.apply_inventory_import(
        hangar_id, data, mode, targets=targets, clear_missing=clear_missing, _db=_default_db()
    )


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
