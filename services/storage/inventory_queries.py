"""库存只读查询、成本快照汇总与机库估值计算。"""

from __future__ import annotations

import sqlite3

from core.constants import PLAN_LOCKED_STATUSES
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain.formulas import calc_material_for_runs
from domain.market_depth import sell_price_reliable as _domain_sell_price_reliable
from services.infra.database_manager import DatabaseManager
from services.infra.terminology import term
from services.storage.blueprint_reader import get_blueprint_products


def _sell_price_reliable(row: dict) -> bool | None:
    """直接调用 domain.market_depth.sell_price_reliable。"""
    return _domain_sell_price_reliable(row)


def _resolve_db(_db: DatabaseManager | None) -> DatabaseManager:
    """优先使用注入的 _db，否则从容器获取默认 DatabaseManager。"""
    return _db if _db is not None else get_container().db


def get_items(
    hangar_id: int,
    *,
    include_derived: bool = True,
    need_ids: set[int] | None = None,
    _db: DatabaseManager | None = None,
) -> list[dict]:
    """机库物品列表。

    include_derived=False 只取基础字段（数量/成本/名称/卖单价），跳过计划占用聚合 ——
    供「粘贴导入预览」这类只用数量/名称的调用方。
    need_ids 非空时只返回这些 type_id 的行。
    """
    with _resolve_db(_db).connect("user", "ref", "mkt", "bp") as conn:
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
        try:
            if need_ids:
                rows = []
                for batch in chunked(sorted(need_ids)):
                    placeholders = in_placeholders(len(batch))
                    c.execute(f"{base_sql} AND ii.type_id IN ({placeholders})", [hangar_id, *batch])
                    rows.extend(c.fetchall())
            else:
                c.execute(base_sql, [hangar_id])
                rows = c.fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            log.debug("跨库库存联查缺表，降级为仅查 inventory_items", exc_info=True)
            fallback_sql = """
                SELECT ii.id, ii.type_id, ii.quantity, ii.cost_price,
                       NULL, NULL, NULL, NULL, NULL, NULL
                FROM inventory_items ii
                WHERE ii.hangar_id = ?
            """
            try:
                if need_ids:
                    rows = []
                    for batch in chunked(sorted(need_ids)):
                        placeholders = in_placeholders(len(batch))
                        c.execute(f"{fallback_sql} AND ii.type_id IN ({placeholders})", [hangar_id, *batch])
                        rows.extend(c.fetchall())
                else:
                    c.execute(fallback_sql, [hangar_id])
                    rows = c.fetchall()
            except sqlite3.OperationalError as fb_exc:
                if "no such table" in str(fb_exc).lower():
                    log.debug("inventory_items 表尚未初始化，返回空列表", exc_info=True)
                    return []
                raise
        type_ids = list(dict.fromkeys(r[1] for r in rows))
        usage_map: dict[int, tuple[int, int]] = {}
        if include_derived and type_ids:
            try:
                from services.industry.hangar_industry_config import resolve_hangar_industry_config

                plan_cols = {str(r[1]) for r in c.execute("PRAGMA table_info(production_plans)").fetchall()}
                if not plan_cols:
                    plan_rows = []
                else:
                    act_expr = (
                        "COALESCE(NULLIF(activity, ''), 'manufacturing')"
                        if "activity" in plan_cols
                        else "'manufacturing'"
                    )
                    me_expr = "COALESCE(me_level, 0)" if "me_level" in plan_cols else "0"
                    hid_expr = "mat_hangar_id" if "mat_hangar_id" in plan_cols else "NULL"
                    sys_expr = "solar_system_id" if "solar_system_id" in plan_cols else "NULL"
                    where_hid = "mat_hangar_id = ? AND " if "mat_hangar_id" in plan_cols else ""
                    params_q: tuple[object, ...] = (
                        (hangar_id, *PLAN_LOCKED_STATUSES)
                        if "mat_hangar_id" in plan_cols
                        else tuple(PLAN_LOCKED_STATUSES)
                    )
                    plan_rows = c.execute(
                        f"""
                        SELECT id, product_type_id, runs, parallels,
                               {act_expr} AS activity,
                               {me_expr} AS me_level,
                               COALESCE(status, '') AS status,
                               {hid_expr}, {sys_expr}
                        FROM production_plans
                        WHERE {where_hid}status IN ('pending', {in_placeholders(len(PLAN_LOCKED_STATUSES))})
                        """,
                        params_q,
                    ).fetchall()
                need_set = set(type_ids)
                bp_cache: dict[tuple[int, str], tuple[int, int, int] | None] = {}
                mat_cache: dict[tuple[int, str], list[tuple[int, int]]] = {}
                hangar_cfg_cache: dict[tuple[int | None, str, int, int | None], float] = {}
                for (
                    _pid,
                    prod_tid,
                    p_runs,
                    p_par,
                    p_act,
                    p_me,
                    p_status,
                    p_hid,
                    p_sys,
                ) in plan_rows:
                    if not prod_tid:
                        continue
                    act = str(p_act or "manufacturing")
                    key = (int(prod_tid), act)
                    if key not in bp_cache:
                        bp_cache[key] = get_blueprint_products(c.connection, key[0], key[1])
                    bp_info = bp_cache[key]
                    if not bp_info:
                        continue
                    bp_tid = int(bp_info[0])
                    mat_key = (bp_tid, act)
                    if mat_key not in mat_cache:
                        mat_cache[mat_key] = [
                            (int(mr[0]), int(mr[1] or 0))
                            for mr in c.execute(
                                "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                                "WHERE blueprint_type_id = ? AND activity = ?",
                                mat_key,
                            ).fetchall()
                        ]
                    mats = mat_cache[mat_key]
                    if not mats:
                        continue
                    cfg_key = (int(p_hid) if p_hid else None, act, int(prod_tid), int(p_sys) if p_sys else None)
                    if cfg_key not in hangar_cfg_cache:
                        cfg = resolve_hangar_industry_config(
                            cfg_key[0],
                            activity=act,
                            product_type_id=cfg_key[2],
                            system_id=cfg_key[3],
                            _db=_resolve_db(_db),
                        )
                        hangar_cfg_cache[cfg_key] = float(cfg.get("structure_mat_saving") or 1.0)
                    mat_saving = hangar_cfg_cache[cfg_key]
                    eff_me = 0 if act == "reaction" else int(p_me or 0)
                    runs_i = max(1, int(p_runs or 1))
                    par_i = max(1, int(p_par or 1))
                    is_pending = str(p_status or "") == "pending"
                    for mid, base_qty in mats:
                        if mid not in need_set or base_qty <= 0:
                            continue
                        qty_need = (
                            calc_material_for_runs(
                                base_qty,
                                me_level=eff_me,
                                runs=runs_i,
                                structure_mat_saving=mat_saving if act != "reaction" else 1.0,
                            )
                            * par_i
                        )
                        old_p, old_a = usage_map.get(mid, (0, 0))
                        if is_pending:
                            usage_map[mid] = (old_p + int(qty_need), old_a)
                        else:
                            usage_map[mid] = (old_p, old_a + int(qty_need))
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower() and "no such column" not in str(exc).lower():
                    raise
                log.debug("蓝图或计划表尚未初始化，跳过库存占用聚合", exc_info=True)
                usage_map = {}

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
                    "price_credible": _sell_price_reliable(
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


def get_item_price(type_id: int, *, _db: DatabaseManager | None = None) -> float | None:
    """获取 Jita 星域物品最低卖单价，无数据时返回 None。"""
    with _resolve_db(_db).connect("mkt") as conn:
        c = conn.cursor()
        c.execute("SELECT sell_price FROM market_prices WHERE type_id = ? AND region_id = 10000002 LIMIT 1", (type_id,))
        r = c.fetchone()
        return r[0] if r else None


def _ledger_positions_if_populated(conn, hangar_id: int | None = None):
    """若 ``inventory_ledger`` 表存在且包含记录，则重放账本作为单一真相源；否则返回 None 以兼容裸插夹具。"""
    has_tbl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_ledger'").fetchone()
    if not has_tbl:
        return None
    if hangar_id is None:
        has_row = conn.execute("SELECT 1 FROM inventory_ledger LIMIT 1").fetchone()
    else:
        has_row = conn.execute("SELECT 1 FROM inventory_ledger WHERE hangar_id = ? LIMIT 1", (hangar_id,)).fetchone()
    if not has_row:
        return None
    from repositories.inventory_ledger_repo import InventoryLedgerRepository

    db_file = ""
    try:
        db_row = conn.execute("PRAGMA database_list").fetchone()
        if db_row and len(db_row) >= 3:
            db_file = str(db_row[2] or "")
    except Exception:
        db_file = ""
    return InventoryLedgerRepository(db_file).compute_positions(hangar_id=hangar_id, conn=conn)


def get_inventory_cost_map(_db: DatabaseManager | None = None) -> dict[int, tuple[int, float]]:
    """跨机库汇总各物品库存数量与加权平均成本（按机库判断：有账本机库走重放，未迁移机库读快照）。

    零成本库存（cost_price 为 0 或 NULL）也计入库存，加权成本按 0 处理；
    quantity <= 0 的行不计入（视为无库存）。

    Args:
        _db: 可选注入的 DatabaseManager（便于测试）；None 时用模块级单例。

    Returns:
        {type_id: (总数量, 加权平均成本)}，仅含 quantity > 0 的物品。
    """
    result: dict[int, tuple[int, float]] = {}
    with _resolve_db(_db).connect("user") as conn:
        positions = _ledger_positions_if_populated(conn)
        if positions is not None:
            ledger_hangars = {hid for (hid, _tid) in positions}
            totals: dict[int, tuple[int, float]] = {}
            for (_hid, tid), pos in positions.items():
                if pos.available_qty <= 0:
                    continue
                old_q, old_val = totals.get(tid, (0, 0.0))
                totals[tid] = (old_q + pos.available_qty, old_val + pos.available_qty * pos.avg_unit_cost)
            if ledger_hangars:
                ph = in_placeholders(len(ledger_hangars))
                legacy_rows = conn.execute(
                    f"""
                    SELECT type_id, quantity, COALESCE(cost_price, 0)
                    FROM inventory_items
                    WHERE quantity > 0 AND hangar_id NOT IN ({ph})
                    """,
                    tuple(sorted(ledger_hangars)),
                ).fetchall()
                for tid, qty, cost in legacy_rows:
                    q = int(qty or 0)
                    if q <= 0:
                        continue
                    old_q, old_val = totals.get(int(tid), (0, 0.0))
                    totals[int(tid)] = (old_q + q, old_val + q * float(cost or 0.0))
            return {tid: (qty, val / qty) for tid, (qty, val) in totals.items() if qty > 0}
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


def get_hangar_stock(hangar_id: int, *, _db: DatabaseManager | None = None) -> dict[int, int]:
    """单机库库存快照 {type_id: quantity}（优先重放 inventory_ledger；quantity > 0 才计入）。

    供「启动生产计划」材料校验/扣减使用。
    """
    result: dict[int, int] = {}
    with _resolve_db(_db).connect("user") as conn:
        positions = _ledger_positions_if_populated(conn, hangar_id=hangar_id)
        if positions is not None:
            return {tid: pos.available_qty for (_hid, tid), pos in positions.items() if pos.available_qty > 0}
        c = conn.cursor()
        c.execute(
            "SELECT type_id, quantity FROM inventory_items WHERE hangar_id = ? AND quantity > 0",
            (hangar_id,),
        )
        for tid, qty in c.fetchall():
            result[int(tid)] = int(qty)
    return result


def get_hangar_cost_map(hangar_id: int, *, _db: DatabaseManager | None = None) -> dict[int, float]:
    """单机库物品成本快照 {type_id: 加权平均成本}（优先重放 inventory_ledger）。

    轻量单查询（不走 get_items 的 N+1），供撤销启动返还时按原成本回补、避免稀释。
    """
    result: dict[int, float] = {}
    with _resolve_db(_db).connect("user") as conn:
        positions = _ledger_positions_if_populated(conn, hangar_id=hangar_id)
        if positions is not None:
            return {tid: pos.avg_unit_cost for (_hid, tid), pos in positions.items() if pos.available_qty > 0}
        rows = conn.execute(
            "SELECT type_id, cost_price FROM inventory_items WHERE hangar_id = ?",
            (hangar_id,),
        ).fetchall()
        for tid, cost in rows:
            result[int(tid)] = float(cost or 0)
    return result


def get_inventory_rows(
    hangar_id: int,
    *,
    region_id: int = 10000002,
    _db: DatabaseManager | None = None,
) -> list[dict]:
    """机库物品明细行 —— 名称 / 分类 / 卖价 / 可信度 / 近 7 日均量 / 卖单量。

    与 ``get_total_value`` 同一口径（同一条 ``sell_price_reliable`` 判据、同一个 region），
    供 AI 盘点抽屉与工具层 ``analytics.appraise`` 使用。

    Returns:
        每项 ``{type_id, name, quantity, unit_price, reliable, category, cost_price,
        day_volume, sell_volume}``，按 ``type_id`` 聚合（同物品多行合并数量，
        成本取数量加权平均）。
    """
    rows: list[dict] = []
    with _resolve_db(_db).connect("user", "mkt", "ref") as conn:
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
            _sell_price_reliable(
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


def get_total_value(
    hangar_id: int,
    price_type: str = "sell",
    discount: float = 0,
    *,
    _db: DatabaseManager | None = None,
) -> dict:
    """机库估值合计。

    不可信的市价不进合计，两侧各按自己的盘口判断：
    - `price_type="sell"`：用 `domain.market_depth.sell_price_reliable`（三态）判卖单价。
    - `price_type="buy"`：买单价只要求 `buy_price > 0` 且 `buy_volume > 0`。

    不可信的行改记进 `unreliable_total` / `unreliable_count`；无价行（`None`）不计入两者。

    Returns:
        `market_total` / `discounted_total` / `discount` / `items_with_price` /
        `unreliable_total` / `unreliable_count`。
    """
    col = "sell_price" if price_type == "sell" else "buy_price"
    try:
        with _resolve_db(_db).connect("user", "mkt") as conn:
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
            rows = c.fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            log.debug("库存或行情表尚未初始化，估值降级为 0", exc_info=True)
            return {
                "market_total": 0.0,
                "discounted_total": 0.0,
                "discount": discount,
                "items_with_price": 0,
                "unreliable_total": 0.0,
                "unreliable_count": 0,
            }
        raise
    total = 0.0
    count = 0
    unreliable_total = 0.0
    unreliable_count = 0
    for qty, price, buy_price, buy_volume, sell_volume in rows:
        if not price:
            continue
        count += 1
        if price_type == "sell":
            credible = _sell_price_reliable(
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
