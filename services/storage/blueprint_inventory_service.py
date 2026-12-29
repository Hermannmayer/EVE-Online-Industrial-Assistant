"""蓝图库存数据层 — 用户蓝图 CRUD、批量移动/更新、产物/材料批量查询与状态标记。"""

import sqlite3
from collections.abc import Iterable, Iterator
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.industry.plan_category import (
    CATEGORY_COPYING,
    CATEGORY_INVENTION,
    CATEGORY_MANUFACTURING,
    category_for_activity,
)
from services.industry.plan_job_kinds import is_science
from services.infra import user_settings
from services.infra.database_manager import DatabaseManager


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。"""
    return get_container().db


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
    _db: DatabaseManager | None = None,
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
    with (_db or _default_db()).connect("user") as conn:
        return _do(conn)


def get_blueprints(hangar_id: int | None = None, *, _db: DatabaseManager | None = None) -> list[dict]:
    """获取用户蓝图列表，可指定机库或全部。"""
    with (_db or _default_db()).connect("user", "ref") as conn:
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


def update_blueprint(bp_id: int, *, conn=None, _db: DatabaseManager | None = None, **kwargs) -> bool:
    """更新蓝图属性，kwargs 可含 is_bpo, me_level, te_level, runs, quantity, notes, hangar_id。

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
    with (_db or _default_db()).connect("user") as c:
        return _do(c)


def delete_blueprint(bp_id: int, *, conn=None, _db: DatabaseManager | None = None) -> bool:
    """删除蓝图。conn 传入时在同一连接执行且不提交（由调用方统一事务）。"""

    def _do(c) -> bool:
        try:
            c.execute("DELETE FROM plan_blueprint_bindings WHERE blueprint_id=?", (bp_id,))
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            log.debug("旧库无 plan_blueprint_bindings 表，跳过清理", exc_info=True)
        try:
            c.execute("UPDATE production_plans SET assigned_blueprint_id=NULL WHERE assigned_blueprint_id=?", (bp_id,))
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            log.debug("旧库无 production_plans 表，跳过单列清理", exc_info=True)
        cur = c.execute("DELETE FROM user_blueprints WHERE id = ?", (bp_id,))
        return bool(cur.rowcount > 0)

    if conn is not None:
        return _do(conn)
    with (_db or _default_db()).connect("user") as conn:
        return _do(conn)


def delete_blueprints_batch(ids: list[int], *, _db: DatabaseManager | None = None) -> int:
    """批量删除蓝图，返回删除行数。"""
    if not ids:
        return 0
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        deleted = 0
        for batch in chunked(ids):
            placeholders = in_placeholders(len(batch))
            try:
                c.execute(f"DELETE FROM plan_blueprint_bindings WHERE blueprint_id IN ({placeholders})", tuple(batch))
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                log.debug("旧库无 plan_blueprint_bindings 表，跳过清理", exc_info=True)
            try:
                c.execute(
                    f"UPDATE production_plans SET assigned_blueprint_id=NULL WHERE assigned_blueprint_id IN ({placeholders})",
                    tuple(batch),
                )
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                log.debug("旧库无 production_plans 表，跳过单列清理", exc_info=True)
            c.execute(f"DELETE FROM user_blueprints WHERE id IN ({placeholders})", tuple(batch))
            deleted += c.rowcount
        return deleted


def move_blueprints_to_hangar(ids: list[int], hangar_id: int, *, _db: DatabaseManager | None = None) -> int:
    """批量移动蓝图到目标机库。"""
    if not ids:
        return 0
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        updated = 0
        for batch in chunked(ids):
            placeholders = in_placeholders(len(batch))
            c.execute(f"UPDATE user_blueprints SET hangar_id = ? WHERE id IN ({placeholders})", (hangar_id, *batch))
            updated += c.rowcount
        return updated


def update_blueprints_batch(ids: list[int], *, _db: DatabaseManager | None = None, **kwargs) -> int:
    """批量更新蓝图属性（me_level, te_level, runs, cost_per_run）。"""
    if not ids or not kwargs:
        return 0
    allowed = {"me_level", "te_level", "runs", "cost_per_run"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return 0
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        sets = ", ".join(f"{k} = ?" for k in updates)
        updated = 0
        for batch in chunked(ids):
            placeholders = in_placeholders(len(batch))
            vals = list(updates.values()) + batch
            c.execute(f"UPDATE user_blueprints SET {sets} WHERE id IN ({placeholders})", vals)
            updated += c.rowcount
        return updated


def get_blueprint_product_info(blueprint_type_id: int, *, _db: DatabaseManager | None = None) -> dict | None:
    """获取蓝图的产物信息（名称、产量、制造时间）。"""
    from services.infra.name_resolver import resolve_item_name

    with (_db or _default_db()).connect("bp", "ref") as conn:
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


def get_blueprint_product_info_batch(bp_ids: list[int], *, _db: DatabaseManager | None = None) -> dict[int, dict]:
    """批量获取蓝图产物信息，返回 {blueprint_type_id: {product_type_id, product_name, product_quantity, base_time}}。"""
    from services.infra.name_resolver import resolve_item_names_batch

    if not bp_ids:
        return {}
    rows: dict[int, tuple[int, int, object]] = {}
    with (_db or _default_db()).connect("bp", "ref") as conn:
        c = conn.cursor()
        for batch in chunked(list(dict.fromkeys(bp_ids))):
            placeholders = in_placeholders(len(batch))
            c.execute(
                f"""
                SELECT bp.blueprint_type_id, bp.product_type_id, bp.quantity, ba.time
                FROM blueprint_products bp
                JOIN blueprint_activities ba ON ba.blueprint_type_id = bp.blueprint_type_id
                    AND ba.activity = bp.activity
                WHERE bp.blueprint_type_id IN ({placeholders}) AND bp.activity = 'manufacturing'
            """,
                tuple(batch),
            )
            for bpid, prod_id, prod_qty, base_time in c.fetchall():
                rows[bpid] = (prod_id, prod_qty, base_time)
        names = resolve_item_names_batch(conn, [prod_id for prod_id, _, _ in rows.values()])
    return {
        bpid: {
            "product_type_id": prod_id,
            "product_name": names.get(prod_id, str(prod_id)),
            "product_quantity": prod_qty or 1,
            "base_time": base_time,
        }
        for bpid, (prod_id, prod_qty, base_time) in rows.items()
    }


def get_blueprint_materials_batch(
    bp_ids: list[int], *, _db: DatabaseManager | None = None
) -> dict[int, list[tuple[int, int]]]:
    """批量获取蓝图材料，返回 {blueprint_type_id: [(material_type_id, quantity), ...]}。"""
    if not bp_ids:
        return {}
    result: dict[int, list[tuple[int, int]]] = {bpid: [] for bpid in bp_ids}
    with (_db or _default_db()).connect("bp") as conn:
        c = conn.cursor()
        for batch in chunked(list(dict.fromkeys(bp_ids))):
            placeholders = in_placeholders(len(batch))
            c.execute(
                f"""
                SELECT blueprint_type_id, material_type_id, quantity
                FROM blueprint_materials
                WHERE blueprint_type_id IN ({placeholders}) AND activity = 'manufacturing'
            """,
                tuple(batch),
            )
            for bpid, mid, qty in c.fetchall():
                result.setdefault(bpid, []).append((mid, qty))
    return result


def check_blueprint_exists(blueprint_type_id: int, *, _db: DatabaseManager | None = None) -> bool:
    """检查用户蓝图库中是否已存在指定类型的蓝图。"""
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM user_blueprints WHERE blueprint_type_id = ?", (blueprint_type_id,))
        return bool(c.fetchone()[0])


def get_blueprint_tech_levels(*, _db: DatabaseManager | None = None):
    """从 reference.db 获取各蓝图的科技等级。

    返回 dict[blueprint_type_id, int] — 1=T1, 2=T2, 3=T3

    T3 的判定口径（2026-10-17 修）：**发明输入是「古文物类」物品**的产物。
    古文物在 SDE 里只有 `invention` 活动（没有 manufacturing/copying），例如
    「完整的船体舱段」(30752) → 金鹏/圣卒/海神/洛基级 T3 船体蓝图。旧口径
    「invention 产物再作为 invention 输入」（T3 从 T2 BPC 发明）在真实 SDE 上
    **恒为空**（实测 t3_ids=0），导致 72 张 T3 蓝图全部被误判成 T2。
    """
    levels = {}
    with (_db or _default_db()).connect("bp") as conn:
        c = conn.cursor()
        c.execute("SELECT DISTINCT product_type_id FROM blueprint_products WHERE activity = 'invention'")
        t2_ids = {r[0] for r in c.fetchall()}
        c.execute(
            "SELECT DISTINCT bp.product_type_id FROM blueprint_products bp"
            " WHERE bp.activity = 'invention' AND NOT EXISTS ("
            "   SELECT 1 FROM blueprint_activities ba"
            "   WHERE ba.blueprint_type_id = bp.blueprint_type_id"
            "     AND ba.activity IN ('manufacturing', 'copying'))"
        )
        t3_ids = {r[0] for r in c.fetchall()}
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


def get_blueprint_reaction_ids(*, _db: DatabaseManager | None = None) -> set[int]:
    """获取所有反应公式的 blueprint_type_id。"""
    with (_db or _default_db()).connect("bp") as conn:
        c = conn.cursor()
        c.execute("SELECT DISTINCT blueprint_type_id FROM blueprint_activities WHERE activity = 'reaction'")
        return {r[0] for r in c.fetchall()}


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

_STATUS_LABELS_EN: dict[str, str] = {
    BLUEPRINT_STATUS_STOCKED: "In stock",
    BLUEPRINT_STATUS_ORDERED: "Listed",
    BLUEPRINT_STATUS_INVENTION: "Inventing",
    BLUEPRINT_STATUS_COPYING: "Copying",
    BLUEPRINT_STATUS_MANUFACTURING: "Manufacturing",
}

_RUNNING_PLAN_STATUSES: tuple[str, ...] = PLAN_RUNNING_STATUSES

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
    english = user_settings.get_language() == "en-US"
    return " · ".join((_STATUS_LABELS_EN.get(s, s) if english else s) for s in BLUEPRINT_STATUSES if s in hit) or "-"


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


STATE_NO_BLUEPRINT = "no_blueprint"
STATE_BPO = "bpo"
STATE_BPC_INVENTABLE = "bpc_inventable"
STATE_STOCKED = "stocked"
STATE_IN_PLAN = "in_plan"


def get_production_state_flags(type_ids: Iterable[int], db: DatabaseManager | None = None) -> dict[int, frozenset[str]]:
    """批量取「这个产物现在处于什么状态」：`{product_type_id: {标记…}}`。

    完整说明见 docs/dev/module-notes.md 的 services/inventory_manager.py :: get_production_state_flags 一节。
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
            if product_id in flags and not is_science(activity):
                flags[int(product_id)].add(STATE_IN_PLAN)
        try:
            has_esi_jobs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='esi_industry_jobs'"
            ).fetchone()
            if has_esi_jobs:
                for act_id, product_id in conn.execute(
                    "SELECT DISTINCT activity_id, product_type_id FROM esi_industry_jobs "
                    "WHERE status IN ('active', 'ready') AND product_type_id > 0"
                ).fetchall():
                    if int(product_id) in flags and int(act_id or 0) in (1, 9, 11):
                        flags[int(product_id)].add(STATE_IN_PLAN)
        except Exception:
            log.debug("合并 ESI 在制产线状态标记跳过", exc_info=True)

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
                    if bp_id in copyable_bps:
                        flags[product_id].add(STATE_BPO)
                    continue
                if int(quantity or 0) <= 0 or int(runs or 0) <= 0:
                    continue
                if bp_id in inventable_bps:
                    flags[product_id].add(STATE_BPC_INVENTABLE)
        for tid in ids:
            if tid not in owned_products:
                flags[tid].add(STATE_NO_BLUEPRINT)

    return {tid: frozenset(hit) for tid, hit in flags.items() if hit}


def get_blueprint_status_map(rows: Iterable[dict[str, Any]], *, _db: DatabaseManager | None = None) -> dict[int, str]:
    """批量取蓝图「状态」列显示串，返回 `{user_blueprints.id: 显示串}`。

    完整说明见 docs/dev/module-notes.md 的 services/inventory_manager.py :: get_blueprint_status_map 一节。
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

    with (_db or _default_db()).connect("user", "bp") as conn:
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

        status_placeholders = in_placeholders(len(_RUNNING_PLAN_STATUSES))
        plan_rows = []
        for batch in chunked(row_ids):
            row_placeholders = in_placeholders(len(batch))
            plan_rows.extend(
                conn.execute(
                    f"SELECT COALESCE(b.blueprint_id, pp.assigned_blueprint_id) AS ub_id, pp.activity "
                    f"FROM production_plans pp "
                    f"LEFT JOIN plan_blueprint_bindings b ON b.plan_id = pp.id "
                    f"WHERE pp.status IN ({status_placeholders}) "
                    f"AND COALESCE(b.blueprint_id, pp.assigned_blueprint_id) IN ({row_placeholders})",
                    (*_RUNNING_PLAN_STATUSES, *batch),
                ).fetchall()
            )
        blank_activity_ids: list[int] = []
        for ub_id, activity in plan_rows:
            if not str(activity or "").strip():
                blank_activity_ids.append(int(ub_id))
                continue
            text = _CATEGORY_STATUS.get(category_for_activity(activity))
            if text:
                _add(int(ub_id), text)

        if blank_activity_ids:
            from services.industry.plan_category import load_category_map

            bp_types = sorted({bp_type_by_row.get(row_id, 0) for row_id in blank_activity_ids} - {0})
            if bp_types:
                category_by_bp_type = load_category_map(conn, bp_types)
                for row_id in blank_activity_ids:
                    text = _CATEGORY_STATUS.get(category_by_bp_type.get(bp_type_by_row.get(row_id, 0), ""))
                    if text:
                        _add(row_id, text)

    return {row_id: format_blueprint_status(hits[row_id]) for row_id in row_ids}
