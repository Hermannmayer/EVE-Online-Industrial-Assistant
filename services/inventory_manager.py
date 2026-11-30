"""
库存管理数据层 — 机库 CRUD / 物品入库 / 加权平均成本 / 移动
"""

import json
import sqlite3
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any

from core.constants import PLAN_LOCKED_STATUSES, PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log
from domain.market_depth import sell_price_reliable
from services.database_manager import DatabaseManager
from services.plan_category import (
    CATEGORY_COPYING,
    CATEGORY_INVENTION,
    CATEGORY_MANUFACTURING,
    category_for_activity,
)
from services.plan_job_kinds import is_science
from services.terminology import term


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。"""
    return get_container().db


# ── Schema ──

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

DEFAULT_HANGARS = ["矿仓", "组件仓", "产品仓", "通用仓库"]


def init_db():
    with _default_db().connect("user") as conn:
        conn.executescript(SCHEMA)
        # 新建库的 cost_per_run 已在 SCHEMA 里（上表）；历史库由
        # `schema_migrations` user v1→v2 的 ALTER 补列（两条建库路径必须同形）。
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM hangars")
        if c.fetchone()[0] == 0:
            for name in DEFAULT_HANGARS:
                c.execute("INSERT INTO hangars (name) VALUES (?)", (name,))
            conn.commit()


# 注意：蓝图名称补拉由 InitWizard「蓝图数据」步骤中的
# run_blueprint_update() 末尾自动调用 fill_missing_blueprint_names()，
# 不需要在启动时冗余触发。


def get_hangars() -> list[dict]:
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("SELECT id, name, notes, solar_system_id, facility_type, facility_tax, rigs FROM hangars ORDER BY id")
        return [
            {
                "id": r[0],
                "name": r[1],
                "notes": r[2],
                "solar_system_id": r[3],
                "facility_type": r[4],
                "facility_tax": r[5],
                "rigs": r[6],
            }
            for r in c.fetchall()
        ]


def create_hangar(name: str, solar_system_id: int | None = None) -> int:
    try:
        with _default_db().connect("user") as conn:
            c = conn.cursor()
            c.execute("INSERT INTO hangars (name, solar_system_id) VALUES (?, ?)", (name, solar_system_id))
            return c.lastrowid or 0
    except Exception:
        # 吞的是写库异常（INSERT hangars 失败）：返回 -1 是既有错误码，但写库失败必须留堆栈
        log.exception("创建机库失败 name=%s", name)
        return -1


def rename_hangar(hangar_id: int, name: str) -> bool:
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("UPDATE hangars SET name = ? WHERE id = ?", (name, hangar_id))
        return c.rowcount > 0


def update_hangar_system(hangar_id: int, solar_system_id: int | None) -> bool:
    """设置机库所在星系（None 清除）。"""
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("UPDATE hangars SET solar_system_id = ? WHERE id = ?", (solar_system_id, hangar_id))
        return c.rowcount > 0


def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None = None) -> int | None:
    """读取机库所在星系的 solar_system_id（无机库/未设置返回 None）。"""
    if not hangar_id:
        return None
    conn_mgr = _db or _default_db()
    with conn_mgr.connect("user") as conn:
        row = conn.execute("SELECT solar_system_id FROM hangars WHERE id = ?", (hangar_id,)).fetchone()
        return row[0] if row and row[0] is not None else None


def get_hangar_name(hangar_id: int | None) -> str:
    """读取机库名称（无机库/未设置返回空串）。"""
    if not hangar_id:
        return ""
    try:
        with _default_db().connect("user") as conn:
            row = conn.execute("SELECT name FROM hangars WHERE id = ?", (hangar_id,)).fetchone()
            return row[0] if row else ""
    except Exception:
        # 吞的是 sqlite 查询异常：返回空串是展示层降级，不阻断调用方
        log.warning("读取机库名失败 id=%s", hangar_id, exc_info=True)
        return ""


def get_default_mat_hangar_and_system() -> tuple[int | None, int | None]:
    """返回 (默认材料机库 id, 其所在星系 id)。settings 未配置/读取失败 → (None, None)。

    供新建计划/加单写路径同时写 mat_hangar_id + solar_system_id 使用。
    星系查询失败（如 hangars 表未就绪）时降级返回 (机库 id, None)，不抛异常。
    """
    from services import user_settings

    try:
        settings = user_settings.load_settings()
    except Exception:
        # 吞的是用户设置读取/解析异常：返回 (None, None) 是既有降级（按未设置处理）
        log.warning("读取默认材料机库设置失败，按未设置处理", exc_info=True)
        return None, None
    hid = settings.get("default_mat_hangar_id")
    try:
        return hid, get_hangar_system_id(hid)
    except Exception:
        # 吞的是机库星系查询异常（如 hangars/solar_system 表未就绪）：降级返回 (机库 id, None)
        log.warning("读取机库星系失败 hid=%s", hid, exc_info=True)
        return hid, None


def get_default_mat_hangar_system_id() -> int | None:
    """从 settings.json 默认材料机库带出星系（无计划上下文的 SCI 依据）。"""
    return get_default_mat_hangar_and_system()[1]


def update_hangar_config(
    hangar_id: int,
    facility_type: str | None,
    facility_tax: float | None,
    rigs: list[int] | None,
) -> bool:
    """更新机库工业配置（设施类型/设施税/改件）。rigs 存 JSON 数组。"""
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE hangars SET facility_type=?, facility_tax=?, rigs=? WHERE id=?",
            (facility_type, facility_tax, json.dumps(rigs or []) if rigs is not None else None, hangar_id),
        )
        return c.rowcount > 0


def get_hangar_config(hangar_id: int | None) -> dict:
    """读取机库工业配置 {facility_type, facility_tax, rigs: list[int]}；无机库/未配置返回默认。"""
    default: dict = {"facility_type": None, "facility_tax": None, "rigs": []}
    if not hangar_id:
        return default
    with _default_db().connect("user") as conn:
        row = conn.execute(
            "SELECT facility_type, facility_tax, rigs FROM hangars WHERE id = ?",
            (hangar_id,),
        ).fetchone()
    if not row:
        return default
    try:
        rigs = json.loads(row[2]) if row[2] else []
        rigs = [int(r) for r in rigs] if isinstance(rigs, list) else []
    except (ValueError, TypeError):
        rigs = []
    return {"facility_type": row[0], "facility_tax": row[1], "rigs": rigs}


# 默认机库设置键 → 提示用中文名（删除机库时检查引用）
_DEFAULT_HANGAR_SETTING_KEYS: dict[str, str] = {
    "default_research_hangar_id": "默认科研机库",
    "default_mat_hangar_id": "默认材料机库",
    "default_deposit_hangar_id": "默认产出机库",
    "default_trade_hangar_id": "默认商业机库",
}


def hangar_references(hangar_id: int) -> list[str]:
    """返回引用该机库的位置描述，如 ['默认材料机库', '3 条计划的材料机库']。

    用于删除机库前提示用户——删除会留下悬空引用（物品/蓝图由
    ON DELETE CASCADE 连带删除，但 settings 与计划的机库列不会）。
    """
    from services import user_settings

    refs: list[str] = []
    settings = user_settings.load_settings()
    for key, label in _DEFAULT_HANGAR_SETTING_KEYS.items():
        val = settings.get(key)
        if val is not None and int(val) == hangar_id:
            refs.append(label)

    with _default_db().connect("user") as conn:
        mat_plans = conn.execute(
            "SELECT COUNT(*) FROM production_plans WHERE mat_hangar_id = ?", (hangar_id,)
        ).fetchone()[0]
        dep_plans = conn.execute(
            "SELECT COUNT(*) FROM production_plans WHERE deposit_hangar_id = ?", (hangar_id,)
        ).fetchone()[0]
    if mat_plans:
        refs.append(f"{mat_plans} 条计划的材料机库")
    if dep_plans:
        refs.append(f"{dep_plans} 条计划的产出机库")
    return refs


def repoint_hangar_references(old_id: int, new_id: int) -> int:
    """把指向 old_id 的引用改指到 new_id，返回改动处数。

    材料机库改指时同步 `production_plans.solar_system_id`：评分链路优先用计划的
    星系快照算系统成本指数，只改机库会让 SCI 与设施加成错配。
    """
    from services import user_settings

    changed = 0
    settings = user_settings.load_settings()
    for key in _DEFAULT_HANGAR_SETTING_KEYS:
        val = settings.get(key)
        if val is not None and int(val) == old_id:
            user_settings.set_default_hangar_id(key, new_id)
            changed += 1

    new_system = get_hangar_system_id(new_id)
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE production_plans SET mat_hangar_id = ?, solar_system_id = ? WHERE mat_hangar_id = ?",
            (new_id, new_system, old_id),
        )
        changed += c.rowcount
        c.execute(
            "UPDATE production_plans SET deposit_hangar_id = ? WHERE deposit_hangar_id = ?",
            (new_id, old_id),
        )
        changed += c.rowcount
    return changed


def delete_hangar(hangar_id: int, *, repoint_to: int | None = None) -> bool:
    """删除机库及其物品（蓝图/物品由 ON DELETE CASCADE 连带删除）。

    repoint_to 非空时先把引用改指到该机库（见 repoint_hangar_references），
    避免留下悬空引用——历史上悬空引用会导致默认机库设置在下次保存时被静默清空。
    """
    if repoint_to is not None:
        repoint_hangar_references(hangar_id, repoint_to)
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("DELETE FROM inventory_items WHERE hangar_id = ?", (hangar_id,))
        c.execute("DELETE FROM hangars WHERE id = ?", (hangar_id,))
        return c.rowcount > 0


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
        sql = """
            SELECT ii.id, ii.type_id, ii.quantity, ii.cost_price,
                   i.zh_name, i.en_name,
                   mp.sell_price, mp.buy_price, mp.buy_volume, mp.sell_volume
            FROM inventory_items ii
            LEFT JOIN ref.item i ON ii.type_id = i.type_id
            LEFT JOIN mkt.market_prices mp ON mp.type_id = i.type_id
                AND mp.region_id = 10000002
            WHERE ii.hangar_id = ?
            """
        params: list[object] = [hangar_id]
        if need_ids:
            placeholders = ",".join("?" * len(need_ids))
            sql += f" AND ii.type_id IN ({placeholders})"
            params.extend(sorted(need_ids))
        c.execute(sql, params)
        rows = c.fetchall()
        type_ids = [r[1] for r in rows]
        # 生产计划占用批量聚合：pending 为待启动预留；在产/待下线（PLAN_LOCKED）已物理扣减，作核对参考
        usage_map: dict[int, tuple[int, int]] = {}
        if include_derived and type_ids:
            placeholders = ",".join("?" * len(type_ids))
            locked_placeholders = ",".join("?" * len(PLAN_LOCKED_STATUSES))
            c.execute(
                f"""
                SELECT bm.material_type_id,
                    COALESCE(SUM(CASE WHEN pp.status = 'pending'
                                     THEN bm.quantity * pp.runs * pp.parallels ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN pp.status IN ({locked_placeholders})
                                     THEN bm.quantity * pp.runs * pp.parallels ELSE 0 END), 0)
                FROM production_plans pp
                JOIN bp.blueprint_products bp ON bp.product_type_id = pp.product_type_id
                    AND bp.activity = 'manufacturing'
                JOIN bp.blueprint_materials bm ON bm.blueprint_type_id = bp.blueprint_type_id
                    AND bm.activity = 'manufacturing'
                WHERE bm.material_type_id IN ({placeholders})
                GROUP BY bm.material_type_id
            """,
                (*PLAN_LOCKED_STATUSES, *type_ids),
            )
            for row in c.fetchall():
                usage_map[int(row[0])] = (int(row[1] or 0), int(row[2] or 0))

        items = []
        for r in rows:
            tid = r[1]
            # 名称统一：terminology.item_overrides 优先（基础矿物 34-40 等不在 item 表，仅在此注册）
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
                    # True 可信 / False 有价但立不住 / None 无卖价（三态语义见
                    # domain/market_depth.sell_price_reliable）—— 仓库页据此标「估值可信」，
                    # 并保证底部总额与该列口径一致（见 get_total_value）。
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
        # 名称排序（terminology 覆盖项 SQL 无法排序，Python 端统一排）
        items.sort(key=lambda it: it["display_name"])
        return items


def get_item_price(type_id: int) -> float | None:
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
            "SELECT id, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
            (hangar_id, type_id),
        ).fetchone()
        if quantity == 0:
            if row:
                c.execute("DELETE FROM inventory_items WHERE id = ?", (row[0],))
                return int(row[0])
            return 0
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        new_cost = cost_price if cost_price is not None else ((row[1] or 0) if row else 0)
        if row:
            c.execute(
                "UPDATE inventory_items SET quantity = ?, cost_price = ?, created_at = ? WHERE id = ?",
                (quantity, round(new_cost, 2), now, row[0]),
            )
            return int(row[0])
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
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
        return c.rowcount > 0


def update_quantity(item_id: int, quantity: int) -> bool:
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
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        for item_id in item_ids:
            c.execute("SELECT hangar_id, type_id, quantity, cost_price FROM inventory_items WHERE id = ?", (item_id,))
            row = c.fetchone()
            if not row or row[0] == to_hangar_id:
                continue
            _, type_id, qty, cost = row
            c.execute("DELETE FROM inventory_items WHERE id = ?", (item_id,))
            c.execute(
                "SELECT id, quantity, cost_price FROM inventory_items WHERE hangar_id = ? AND type_id = ?",
                (to_hangar_id, type_id),
            )
            existing = c.fetchone()
            if existing:
                tid, old_q, old_c = existing
                old_c = old_c or 0
                total_q = old_q + qty
                avg_cost = (old_q * old_c + qty * cost) / total_q if total_q > 0 else 0
                c.execute(
                    "UPDATE inventory_items SET quantity = ?, cost_price = ? WHERE id = ?",
                    (total_q, round(avg_cost, 2), tid),
                )
            else:
                c.execute(
                    """INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
                             VALUES (?, ?, ?, ?, datetime('now'))""",
                    (to_hangar_id, type_id, qty, cost),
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
            # 反向差集：剪贴板里根本没有的既有行 → 数量归零（`set_item_quantity` 见 0 就 DELETE）。
            # 保留原成本价（传 None）；与剪贴板目标撞车时跳过，避免把用户刚 set 的值清掉。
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
                # 成本价为 0 与「没填成本」同义：都当作不知道，避免把倒挂刷成满屏
                "cost_price": float(cost) if cost else None,
                "day_volume": (volumes[int(type_id)] / 7.0) if int(type_id) in volumes else None,
                "sell_volume": float(sell_volume) if sell_volume is not None else None,
            }
        )
    return rows


def get_total_value(hangar_id: int, price_type: str = "sell", discount: float = 0) -> dict:
    """机库估值合计。

    **不可信的市价不进合计**：判据是 `domain.market_depth.sell_price_reliable`（三态）。
    病灶实例：type 23165 隔热剂在 Jita 的卖侧只有 1 笔 4 件挂单 @68,000,000（买侧 200 万件
    @12 ISK），106 件库存按最低卖单价就成了 72.08 亿 ISK —— 而按买盘只值 1,272 ISK。
    这类行改记进 `unreliable_total` / `unreliable_count`，供仓库页说明「N 项未计入」。

    「无卖价」的行（判据给 `None`）**不算不可信**：它们本来就没价可估，既不进 `market_total`
    也不进 `unreliable_*` —— 否则没市价的物品（基础矿物等）会把「未计入」刷成大数字。

    为什么 `price_type="buy"` 也走同一判据：判据的语义是「这一行的市价能不能拿去估值」，
    两个方向都是估值；且同一函数服务两侧，只对 sell 特判会留下一条悄悄涨价的口子。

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
            credible = sell_price_reliable(
                {
                    "sell_price": price,
                    "buy_price": buy_price,
                    "buy_volume": buy_volume,
                    "sell_volume": sell_volume,
                }
            )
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


# ── 用户蓝图管理 ──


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
    """新增蓝图。conn 传入时在同一连接执行且不提交（由调用方统一事务）。

    ``cost_per_run``：发明的期望单流程成本（T2 BPC 用；T1/原图留 0）。
    """

    def _do(c) -> int:
        cur = c.execute(
            """INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo,
                     me_level, te_level, runs, quantity, notes, cost_per_run)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                hangar_id,
                blueprint_type_id,
                int(is_bpo),
                me_level,
                te_level,
                runs,
                quantity,
                notes,
                float(cost_per_run or 0.0),
            ),
        )
        return cur.lastrowid or 0

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as conn:
        return _do(conn)


def get_blueprints(hangar_id: int | None = None) -> list[dict]:
    """获取用户蓝图列表，可指定机库或全部"""
    with _default_db().connect("user", "ref") as conn:
        c = conn.cursor()
        if hangar_id is not None:
            c.execute(
                """SELECT ub.id, ub.hangar_id, ub.blueprint_type_id, ub.is_bpo,
                         ub.me_level, ub.te_level, ub.runs, ub.quantity, ub.notes,
                         i.zh_name, i.en_name, ub.cost_per_run
                         FROM user_blueprints ub
                         LEFT JOIN ref.item i ON ub.blueprint_type_id = i.type_id
                         WHERE ub.hangar_id = ?
                         ORDER BY i.zh_name""",
                (hangar_id,),
            )
        else:
            c.execute("""SELECT ub.id, ub.hangar_id, ub.blueprint_type_id, ub.is_bpo,
                         ub.me_level, ub.te_level, ub.runs, ub.quantity, ub.notes,
                         i.zh_name, i.en_name, ub.cost_per_run
                         FROM user_blueprints ub
                         LEFT JOIN ref.item i ON ub.blueprint_type_id = i.type_id
                         ORDER BY i.zh_name""")
        return [
            {
                "id": r[0],
                "hangar_id": r[1],
                "blueprint_type_id": r[2],
                "is_bpo": bool(r[3]),
                "me_level": r[4],
                "te_level": r[5],
                "runs": r[6],
                "quantity": r[7],
                "notes": r[8],
                "zh_name": r[9] or "",
                "en_name": r[10] or "",
                "cost_per_run": float(r[11] or 0.0),
            }
            for r in c.fetchall()
        ]


def update_blueprint(bp_id: int, *, conn=None, **kwargs) -> bool:
    """更新蓝图属性，kwargs 可含 is_bpo, me_level, te_level, runs, quantity, notes

    conn 传入时在同一连接执行且不提交（由调用方统一事务）——蓝图剪贴板同步
    需要在「更新既有行」与「增删」之间保持单一事务，不能各自开连接提交。
    """
    allowed = {"is_bpo", "me_level", "te_level", "runs", "quantity", "notes", "hangar_id"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return False
    if "is_bpo" in updates:
        updates["is_bpo"] = int(updates["is_bpo"])

    def _do(c) -> bool:
        sets = ", ".join(f"{k} = ?" for k in updates)
        vals = list(updates.values()) + [bp_id]
        cur = c.execute(f"UPDATE user_blueprints SET {sets} WHERE id = ?", vals)
        return bool(cur.rowcount > 0)

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as c:
        return _do(c)


def delete_blueprint(bp_id: int, *, conn=None) -> bool:
    """删除蓝图。conn 传入时在同一连接执行且不提交（由调用方统一事务）。"""

    def _do(c) -> bool:
        try:
            c.execute("DELETE FROM plan_blueprint_bindings WHERE blueprint_id=?", (bp_id,))
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，跳过清理", exc_info=True)
        # 清理引用该蓝图的旧单值列镜像，避免悬空引用（修 E）；无 production_plans 表时跳过
        try:
            c.execute("UPDATE production_plans SET assigned_blueprint_id=NULL WHERE assigned_blueprint_id=?", (bp_id,))
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单列清理", exc_info=True)
        cur = c.execute("DELETE FROM user_blueprints WHERE id = ?", (bp_id,))
        return bool(cur.rowcount > 0)

    if conn is not None:
        return _do(conn)
    with _default_db().connect("user") as conn:
        return _do(conn)


def delete_blueprints_batch(ids: list[int]) -> int:
    """批量删除蓝图，返回删除行数"""
    if not ids:
        return 0
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        placeholders = ",".join("?" * len(ids))
        try:
            c.execute(f"DELETE FROM plan_blueprint_bindings WHERE blueprint_id IN ({placeholders})", tuple(ids))
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，跳过清理", exc_info=True)
        try:
            c.execute(
                f"UPDATE production_plans SET assigned_blueprint_id=NULL WHERE assigned_blueprint_id IN ({placeholders})",
                tuple(ids),
            )
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单列清理", exc_info=True)
        c.execute(f"DELETE FROM user_blueprints WHERE id IN ({placeholders})", tuple(ids))
        return c.rowcount


def move_blueprints_to_hangar(ids: list[int], hangar_id: int) -> int:
    """批量移动蓝图到目标机库"""
    if not ids:
        return 0
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        placeholders = ",".join("?" * len(ids))
        c.execute(f"UPDATE user_blueprints SET hangar_id = ? WHERE id IN ({placeholders})", (hangar_id, *ids))
        return c.rowcount


def update_blueprints_batch(ids: list[int], **kwargs) -> int:
    """批量更新蓝图属性（me_level, te_level, runs, cost_per_run 等）"""
    if not ids or not kwargs:
        return 0
    allowed = {"me_level", "te_level", "runs", "cost_per_run"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return 0
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        sets = ", ".join(f"{k} = ?" for k in updates)
        placeholders = ",".join("?" * len(ids))
        vals = list(updates.values()) + ids
        c.execute(f"UPDATE user_blueprints SET {sets} WHERE id IN ({placeholders})", vals)
        return c.rowcount


def get_blueprint_product_info(blueprint_type_id: int) -> dict | None:
    """获取蓝图的产物信息（名称、产量、制造时间）"""
    from services.name_resolver import resolve_item_name

    with _default_db().connect("bp", "ref") as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT bp.product_type_id, bp.quantity, ba.time
            FROM blueprint_products bp
            JOIN blueprint_activities ba ON ba.blueprint_type_id = bp.blueprint_type_id
                AND ba.activity = bp.activity
            WHERE bp.blueprint_type_id = ? AND bp.activity = 'manufacturing'
            LIMIT 1
        """,
            (blueprint_type_id,),
        )
        row = c.fetchone()
        if not row:
            return None
        prod_id, prod_qty, base_time = row
        prod_name = resolve_item_name(c, prod_id)
        return {
            "product_type_id": prod_id,
            "product_name": prod_name,
            "product_quantity": prod_qty or 1,
            "base_time": base_time,
        }


def get_blueprint_product_info_batch(bp_ids: list[int]) -> dict[int, dict]:
    """批量获取蓝图产物信息，返回 {blueprint_type_id: {product_type_id, product_name, product_quantity, base_time}}"""
    from services.name_resolver import resolve_item_name

    if not bp_ids:
        return {}
    result = {}
    with _default_db().connect("bp", "ref") as conn:
        c = conn.cursor()
        placeholders = ",".join("?" * len(bp_ids))
        c.execute(
            f"""
            SELECT bp.blueprint_type_id, bp.product_type_id, bp.quantity, ba.time
            FROM blueprint_products bp
            JOIN blueprint_activities ba ON ba.blueprint_type_id = bp.blueprint_type_id
                AND ba.activity = bp.activity
            WHERE bp.blueprint_type_id IN ({placeholders}) AND bp.activity = 'manufacturing'
        """,
            tuple(bp_ids),
        )
        for bpid, prod_id, prod_qty, base_time in c.fetchall():
            prod_name = resolve_item_name(c, prod_id)
            result[bpid] = {
                "product_type_id": prod_id,
                "product_name": prod_name,
                "product_quantity": prod_qty or 1,
                "base_time": base_time,
            }
    return result


def get_blueprint_materials_batch(bp_ids: list[int]) -> dict[int, list[tuple[int, int]]]:
    """批量获取蓝图材料，返回 {blueprint_type_id: [(material_type_id, quantity), ...]}"""
    if not bp_ids:
        return {}
    result: dict[int, list[tuple[int, int]]] = {bpid: [] for bpid in bp_ids}
    with _default_db().connect("bp") as conn:
        c = conn.cursor()
        placeholders = ",".join("?" * len(bp_ids))
        c.execute(
            f"""
            SELECT blueprint_type_id, material_type_id, quantity
            FROM blueprint_materials
            WHERE blueprint_type_id IN ({placeholders}) AND activity = 'manufacturing'
        """,
            tuple(bp_ids),
        )
        for bpid, mid, qty in c.fetchall():
            result.setdefault(bpid, []).append((mid, qty))
    return result


def check_blueprint_exists(blueprint_type_id: int) -> bool:
    """检查用户蓝图库中是否已存在指定类型的蓝图"""
    with _default_db().connect("user") as conn:
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM user_blueprints WHERE blueprint_type_id = ?", (blueprint_type_id,))
        return bool(c.fetchone()[0])


def get_blueprint_tech_levels():
    """从 reference.db 获取各蓝图的科技等级

    返回 dict[blueprint_type_id, int] — 1=T1, 2=T2, 3=T3

    T3 的判定口径（2026-10-17 修）：**发明输入是「古文物类」物品**的产物。
    古文物在 SDE 里只有 `invention` 活动（没有 manufacturing/copying），例如
    「完整的船体舱段」(30752) → 金鹏/圣卒/海神/洛基级 T3 船体蓝图。旧口径
    「invention 产物再作为 invention 输入」（T3 从 T2 BPC 发明）在真实 SDE 上
    **恒为空**（实测 t3_ids=0），导致 72 张 T3 蓝图全部被误判成 T2。
    """
    levels = {}
    with _default_db().connect("bp") as conn:
        c = conn.cursor()
        # T2: 作为 invention 产物的 blueprint_type_id（含 T3 产物，下列再用 t3_ids 覆盖）
        c.execute("SELECT DISTINCT product_type_id FROM blueprint_products WHERE activity = 'invention'")
        t2_ids = {r[0] for r in c.fetchall()}
        # T3: 输入（古文物类）只有 invention 活动、没有 manufacturing/copying 的发明产物
        c.execute(
            "SELECT DISTINCT bp.product_type_id FROM blueprint_products bp"
            " WHERE bp.activity = 'invention' AND NOT EXISTS ("
            "   SELECT 1 FROM blueprint_activities ba"
            "   WHERE ba.blueprint_type_id = bp.blueprint_type_id"
            "     AND ba.activity IN ('manufacturing', 'copying'))"
        )
        t3_ids = {r[0] for r in c.fetchall()}
        # 所有有 manufacturing 活动的蓝图
        c.execute(
            "SELECT DISTINCT blueprint_type_id"
            " FROM blueprint_activities"
            " WHERE activity IN ('manufacturing', 'reaction')"
        )
        for (bpid,) in c.fetchall():
            if bpid in t3_ids:
                levels[bpid] = 3
            elif bpid in t2_ids:
                levels[bpid] = 2
            else:
                levels[bpid] = 1
    return levels


def get_blueprint_reaction_ids() -> set[int]:
    """获取所有反应公式的 blueprint_type_id"""
    with _default_db().connect("bp") as conn:
        c = conn.cursor()
        c.execute("SELECT DISTINCT blueprint_type_id FROM blueprint_activities WHERE activity = 'reaction'")
        return {r[0] for r in c.fetchall()}


# ── 蓝图「状态」列 ──────────────────────────────────────────────
# 顺序 = 展示顺序（用户列举顺序），别改；显示串同时是该列的排序键。

BLUEPRINT_STATUS_STOCKED = "库中有成品"
BLUEPRINT_STATUS_ORDERED = "有挂单"
BLUEPRINT_STATUS_INVENTION = "正在发明"
BLUEPRINT_STATUS_COPYING = "正在拷贝"
BLUEPRINT_STATUS_MANUFACTURING = "正在制造"

BLUEPRINT_STATUSES: tuple[str, ...] = (
    BLUEPRINT_STATUS_STOCKED,
    BLUEPRINT_STATUS_ORDERED,
    BLUEPRINT_STATUS_INVENTION,
    BLUEPRINT_STATUS_COPYING,
    BLUEPRINT_STATUS_MANUFACTURING,
)

#: 「正在」只算在跑的计划（与 `plan_service.load_running` 同口径）；pending（待排）不算
_RUNNING_PLAN_STATUSES: tuple[str, ...] = PLAN_RUNNING_STATUSES

#: plan_category 类别 → 状态文本。反应/研究不在用户列举的状态里，不显示。
_CATEGORY_STATUS: dict[str, str] = {
    CATEGORY_MANUFACTURING: BLUEPRINT_STATUS_MANUFACTURING,
    CATEGORY_COPYING: BLUEPRINT_STATUS_COPYING,
    CATEGORY_INVENTION: BLUEPRINT_STATUS_INVENTION,
}


def format_blueprint_status(statuses: Iterable[str]) -> str:
    """状态集合 → 显示串：按 `BLUEPRINT_STATUSES` 顺序以 ` · ` 连接；全未命中 → `-`。

    纯函数（无 DB）。显示串同时是「状态」列的排序键，所以顺序必须稳定。
    """
    hit = set(statuses)
    return " · ".join(s for s in BLUEPRINT_STATUSES if s in hit) or "-"


# ── 库存 / 挂单标记 ────────────────────────────────────────────
# 「库中有成品」「有挂单」两条口径的唯一实现：仓库页的状态列（`get_blueprint_status_map`）
# 与可制造物品窗口的库存标记（`get_stock_and_order_flags`）共用，不写第二套 SQL。

#: `IN (...)` 分批上限（SQLite 变量上限 999，留余量）
_IN_BATCH_SIZE = 900


def _in_batches(type_ids: list[int]) -> Iterator[list[int]]:
    for start in range(0, len(type_ids), _IN_BATCH_SIZE):
        yield type_ids[start : start + _IN_BATCH_SIZE]


def _stocked_type_ids(conn: sqlite3.Connection, type_ids: list[int]) -> set[int]:
    """库中有成品：`inventory_items.quantity > 0`，**全部机库合计**（不限当前机库）。"""
    out: set[int] = set()
    for batch in _in_batches(type_ids):
        placeholders = ",".join("?" * len(batch))
        out.update(
            row[0]
            for row in conn.execute(
                f"SELECT DISTINCT type_id FROM inventory_items WHERE quantity > 0 AND type_id IN ({placeholders})",
                batch,
            ).fetchall()
        )
    return out


def _listed_type_ids(conn: sqlite3.Connection, type_ids: list[int]) -> set[int]:
    """有挂单：`open_orders.volume_remain > 0`，**买单卖单都算**（没筛 `is_buy`）。"""
    out: set[int] = set()
    for batch in _in_batches(type_ids):
        placeholders = ",".join("?" * len(batch))
        out.update(
            row[0]
            for row in conn.execute(
                f"SELECT DISTINCT type_id FROM open_orders WHERE volume_remain > 0 AND type_id IN ({placeholders})",
                batch,
            ).fetchall()
        )
    return out


def get_stock_and_order_flags(
    type_ids: Iterable[int], db: DatabaseManager | None = None
) -> dict[int, tuple[bool, bool]]:
    """批量取 `{type_id: (库中有, 有挂单)}`，只含命中项（未命中视为 `(False, False)`）。

    口径与仓库页「状态」列逐字一致（`inventory_items.quantity > 0` 全机库合计、
    `open_orders.volume_remain > 0` 不筛买卖方向）。空输入 → `{}`；
    `db` 缺省走 `_default_db()`（测试可注入）。
    """
    ids = sorted({int(t) for t in type_ids})
    if not ids:
        return {}
    with (db or _default_db()).connect("user") as conn:
        stocked = _stocked_type_ids(conn, ids)
        listed = _listed_type_ids(conn, ids)
    return {tid: (tid in stocked, tid in listed) for tid in ids if tid in stocked or tid in listed}


#: 「状态」筛选项的标记键（可制造物品窗口用；它把这几个并进「库存」同一个下拉）
STATE_NO_BLUEPRINT = "no_blueprint"
STATE_BPO = "bpo"
STATE_BPC_INVENTABLE = "bpc_inventable"
STATE_STOCKED = "stocked"
STATE_IN_PLAN = "in_plan"


def get_production_state_flags(type_ids: Iterable[int], db: DatabaseManager | None = None) -> dict[int, frozenset[str]]:
    """批量取「这个产物现在处于什么状态」：`{product_type_id: {标记…}}`。

    供可制造物品窗口的「库存 / 状态」下拉使用（用户要求并进一个下拉，不新开筛选），
    一次算清这几件事（键见 `STATE_*`）：

    - `no_blueprint`：**我们没有任何**该产物的制造/反应蓝图（该产物在 SDE 里可制造，指的是自持情况）；
    - `bpo`：持有该产物的**原图**（`user_blueprints.is_bpo = 1`）且该蓝图有拷贝活动 → 待拷贝；
    - `bpc_inventable`：持有该产物的**拷贝**（`is_bpo = 0`、可用流程 `quantity × runs > 0`），
      且该蓝图在 SDE 里**可作发明输入**（`blueprint_products.activity='invention'`）→ 待发明；
    - `stocked`：仓库里有该产物（与仓库页状态列同一口径，复用 `_stocked_type_ids`）；
    - `in_plan`：该产物在一条**在跑**的生产计划里（`_RUNNING_PLAN_STATUSES`，待排不算）。

    ⚠️ 关联口径四处讲究：
    1. 蓝图 → 产物走 `bp.blueprint_products`（`activity IN ('manufacturing','reaction')`），**不是**按
       `user_blueprints.product_type_id`（那张表没有这一列，桥是另外补的）。反应产物只有 `reaction`
       行 —— 只认 `manufacturing` 会把它们全判成「无蓝图」（与 `blueprint_repository` 的口径一致）。
    2. 在跑计划按 `production_plans.product_type_id` 关联（该列由 `insert_plan` 写入）；
       **不能**用 `blueprint_type_id`（从不写、全 NULL，见 `get_blueprint_status_map` 的告诫）。
       科研作业（`is_science`：拷贝/发明/ME-TE 研究）的 `product_type_id` 是**蓝图**，必须排掉，
       否则「正在拷贝某蓝图」会被算成「正在制造该物品」。
    3. 「能不能拷」= `blueprint_activities` 有 `activity='copying'` 行。库里**没有**「剩余可拷贝次数」
       字段（原图 `runs` 恒 0；`max_production_limit` 是单次拷贝的流程上限，不是消耗计数），
       所以「待拷贝」只能到这一步。
    4. 「能不能发明」= 该蓝图有 `activity='invention'` 的产物行（发明作业的输入是这张 T1/T2 蓝图，
       产物是上一级蓝图）。两张判定集合都按**全表一次**取，避免逐行单点查的 N+1。
    """
    ids = sorted({int(t) for t in type_ids})
    if not ids:
        return {}

    flags: dict[int, set[str]] = {tid: set() for tid in ids}
    with (db or _default_db()).connect("user") as conn:
        for tid in _stocked_type_ids(conn, ids):
            if tid in flags:
                flags[tid].add(STATE_STOCKED)
        status_placeholders = ",".join("?" * len(_RUNNING_PLAN_STATUSES))
        for activity, product_id in conn.execute(
            f"SELECT DISTINCT activity, product_type_id FROM production_plans WHERE status IN ({status_placeholders})",
            _RUNNING_PLAN_STATUSES,
        ).fetchall():
            # 科研作业（拷贝/发明/ME-TE 研究）的 `product_type_id` 是**蓝图**，不是物品：
            # 不排掉的话「正在拷贝某蓝图」会被算成「正在制造该物品」。
            if product_id in flags and not is_science(activity):
                flags[int(product_id)].add(STATE_IN_PLAN)

    # 蓝图侧要跨库（user_blueprints 在 user.db，blueprint_products 在 blueprint.db）。
    # 「能不能拷 / 能不能发明」各自一条**全表**小查询先取成集合，再逐行判 —— 逐行单点查
    # 就是 N+1（产物上千，`blueprint_products` 只有千余行，全表取一次更便宜）。
    with (db or _default_db()).connect("user", "bp") as conn:
        copyable_bps: set[int] = {
            int(row[0])
            for row in conn.execute(
                "SELECT DISTINCT blueprint_type_id FROM blueprint_activities WHERE activity = 'copying'"
            ).fetchall()
        }
        inventable_bps: set[int] = {
            int(row[0])
            for row in conn.execute(
                "SELECT DISTINCT blueprint_type_id FROM blueprint_products WHERE activity = 'invention'"
            ).fetchall()
        }
        owned_products: set[int] = set()
        for batch in _in_batches(ids):
            placeholders = ",".join("?" * len(batch))
            rows = conn.execute(
                f"SELECT ub.is_bpo, ub.runs, ub.quantity, bpr.product_type_id, ub.blueprint_type_id "
                f"FROM user_blueprints ub "
                f"JOIN blueprint_products bpr ON bpr.blueprint_type_id = ub.blueprint_type_id "
                f"  AND bpr.activity IN ('manufacturing', 'reaction') "
                f"WHERE bpr.product_type_id IN ({placeholders})",
                batch,
            ).fetchall()
            for is_bpo, runs, quantity, product_id, blueprint_type_id in rows:
                product_id = int(product_id)
                if product_id not in flags:
                    continue
                owned_products.add(product_id)
                bp_id = int(blueprint_type_id)
                if is_bpo:
                    # 原图（`is_bpo=1` 时 `runs` 恒 0，见 docs/dev/data.md 的不变量）。
                    # ⚠️ 库**没有**「剩余可拷贝次数」：可实现的判据只有「是原图 ∧ 该蓝图存在拷贝活动」
                    # （`max_production_limit` 是单次拷贝的流程上限，不是消耗计数）。
                    if bp_id in copyable_bps:
                        flags[product_id].add(STATE_BPO)
                    continue
                # 拷贝：可用流程 = `quantity × runs`（`plan_execution._bp_available_runs` 同口径）
                if int(quantity or 0) <= 0 or int(runs or 0) <= 0:
                    continue  # 用尽的拷贝：既不能造也不能发明
                if bp_id in inventable_bps:
                    flags[product_id].add(STATE_BPC_INVENTABLE)
        for tid in ids:
            if tid not in owned_products:
                flags[tid].add(STATE_NO_BLUEPRINT)

    return {tid: frozenset(hit) for tid, hit in flags.items() if hit}


def get_blueprint_status_map(rows: Iterable[dict[str, Any]]) -> dict[int, str]:
    """批量取蓝图「状态」列显示串，返回 `{user_blueprints.id: 显示串}`。

    入参是 `get_blueprints()` 的行（读 `id` / `blueprint_type_id` / `product_type_id`
    三个键；后两个由桥补全）。按**蓝图行**打标 —— 正在被作业占用的往往是具体那一份
    BPC，同型号的其它份不该跟着显示「正在制造」（与「（占用中）」同粒度）。

    蓝图表 1300+ 行，**必须批量**：一次 `connect("user", "bp")` 内 3 条
    `SELECT ... WHERE ... IN (...)`：

    1. `inventory_items`（全部机库合计，不限当前机库）→ 库中有成品
    2. `open_orders`（买单卖单都算）→ 有挂单
    3. `production_plans LEFT JOIN plan_blueprint_bindings`
       （`COALESCE(b.blueprint_id, pp.assigned_blueprint_id)`，与 `plan_service`
       的绑定口径同一套）→ 正在发明 / 拷贝 / 制造

    ⚠️ 第 3 条**不能**按 `production_plans.blueprint_type_id` 关联：那一列
    `insert_plan`/`insert_plans_batch` 从不写，真实库里全为 NULL（2026-10 实测），
    照它关联「正在*」恒空。

    `activity` 为空的历史行再走一次 `plan_category.load_category_map` 蓝图反查
    （`plan_service._enrich_rows` 的既有口径，不写第二套）—— 实测当前库 0 行走这里。
    """
    product_by_row: dict[int, int | None] = {}
    bp_type_by_row: dict[int, int] = {}
    for row in rows:
        row_id = row.get("id")
        if not row_id:
            continue
        product_by_row[int(row_id)] = row.get("product_type_id")
        bp_type_by_row[int(row_id)] = int(row.get("blueprint_type_id") or 0)
    if not product_by_row:
        return {}

    row_ids = sorted(product_by_row)
    product_ids = sorted({p for p in product_by_row.values() if p})
    hits: dict[int, list[str]] = {row_id: [] for row_id in row_ids}

    def _add(row_id: int, text: str) -> None:
        if text not in hits[row_id]:
            hits[row_id].append(text)

    with _default_db().connect("user", "bp") as conn:
        if product_ids:
            stocked = _stocked_type_ids(conn, product_ids)
            listed = _listed_type_ids(conn, product_ids)
            for row_id in row_ids:
                product_id = product_by_row.get(row_id)
                if product_id is None:
                    continue
                if product_id in stocked:
                    _add(row_id, BLUEPRINT_STATUS_STOCKED)
                if product_id in listed:
                    _add(row_id, BLUEPRINT_STATUS_ORDERED)

        row_placeholders = ",".join("?" * len(row_ids))
        status_placeholders = ",".join("?" * len(_RUNNING_PLAN_STATUSES))
        plan_rows = conn.execute(
            f"SELECT COALESCE(b.blueprint_id, pp.assigned_blueprint_id) AS ub_id, pp.activity "
            f"FROM production_plans pp "
            f"LEFT JOIN plan_blueprint_bindings b ON b.plan_id = pp.id "
            f"WHERE pp.status IN ({status_placeholders}) "
            f"AND COALESCE(b.blueprint_id, pp.assigned_blueprint_id) IN ({row_placeholders})",
            (*_RUNNING_PLAN_STATUSES, *row_ids),
        ).fetchall()
        blank_activity_ids: list[int] = []
        for ub_id, activity in plan_rows:
            if not str(activity or "").strip():
                blank_activity_ids.append(int(ub_id))
                continue
            text = _CATEGORY_STATUS.get(category_for_activity(activity))
            if text:
                _add(int(ub_id), text)

        if blank_activity_ids:
            # 历史行兜底：与 `plan_service._enrich_rows` 同一套蓝图反查（不写第二套）
            from services.plan_category import load_category_map

            bp_types = sorted({bp_type_by_row.get(row_id, 0) for row_id in blank_activity_ids} - {0})
            if bp_types:
                category_by_bp_type = load_category_map(conn, bp_types)
                for row_id in blank_activity_ids:
                    text = _CATEGORY_STATUS.get(category_by_bp_type.get(bp_type_by_row.get(row_id, 0), ""))
                    if text:
                        _add(row_id, text)

    return {row_id: format_blueprint_status(hits[row_id]) for row_id in row_ids}
