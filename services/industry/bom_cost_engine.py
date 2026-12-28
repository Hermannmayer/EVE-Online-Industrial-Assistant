"""共享批量 BOM 预计算引擎（制造 / 反应 / BPC 缺料清单）。

供 `services/market_chain_service.py` 与 `services/importers/getlpstore.py` 复用：
- 批量预加载 `blueprint_products`、`blueprint_materials`、`market_prices` 及可选 `industry_system_indices`
  （表缺失时安全回退 `0.0`）。
- 使用精确 EVE 单轮 ME 公式：`max(1, math.ceil(base_qty * (1.0 - me / 100.0)))`，
  支持多轮次 `runs`、安装费按 `domain.formulas.calc_job_cost_fees` 的加法结构计算，
  EIV 优先取 ESI `adjusted_price`，缺失或非正时回退材料市价 `unit_p`。
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterable, Iterator
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.logger import log
from domain.formulas import SCC_SURCHARGE, calc_job_cost_fees
from services.infra.database_manager import get_db

JITA_RID: int = int(TRADE_HUB_IDS["Jita"])
_SQL_PARAM_CHUNK = 900


def _chunks(ids: list[int]) -> Iterator[list[int]]:
    for start in range(0, len(ids), _SQL_PARAM_CHUNK):
        yield ids[start : start + _SQL_PARAM_CHUNK]


def _table_exists(conn: sqlite3.Connection, table_name: str, schema: str = "main") -> bool:
    try:
        return (
            conn.execute(
                f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
                (table_name,),
            ).fetchone()
            is not None
        )
    except Exception:
        log.debug("services/bom_cost_engine.py:39 suppressed exception", exc_info=True)
        return False


def _calc_effective_qty(base_qty: float, runs: int = 1, me: float = 10.0) -> int:
    """精确 EVE ME 公式：单轮 `max(1, ceil(base_qty * (1 - me/100)))`，多轮 `max(runs, ceil(base_qty * runs * (1 - me/100)))`."""
    r = max(1, int(runs))
    me_clamped = max(0.0, min(10.0, float(me)))
    if base_qty <= 0:
        return 0
    return max(r, math.ceil(float(base_qty) * r * (1.0 - me_clamped / 100.0)))


def _resolve_system_cost_index(
    conn: sqlite3.Connection,
    solar_system_id: int | None,
    activity: str = "manufacturing",
    *,
    schema: str = "ref",
) -> float:
    """读取 `industry_system_costs`（兼容旧名 `industry_system_indices`）；缺失时安全返回 0.0。"""
    if not solar_system_id:
        return 0.0
    table = (
        "industry_system_costs"
        if _table_exists(conn, "industry_system_costs", schema=schema)
        else ("industry_system_indices" if _table_exists(conn, "industry_system_indices", schema=schema) else "")
    )
    if not table:
        return 0.0
    prefix = "" if schema == "main" else f"{schema}."
    try:
        row = conn.execute(
            f"SELECT cost_index FROM {prefix}{table} WHERE solar_system_id = ? AND activity = ? LIMIT 1",
            (int(solar_system_id), str(activity)),
        ).fetchone()
        if row and row[0] is not None:
            return max(0.0, float(row[0]))
    except Exception:
        log.debug("services/bom_cost_engine.py:71 suppressed exception", exc_info=True)
    return 0.0


def batch_load_blueprint_products(
    conn: sqlite3.Connection,
    product_ids: Iterable[int],
    activity: str = "manufacturing",
    *,
    bp_schema: str = "bp",
    ref_schema: str = "ref",
) -> dict[int, tuple[int, int]]:
    """批量加载 `product_type_id -> (blueprint_type_id, output_qty)`（优先非测试蓝图、确定性排序）。"""
    unique_pids = sorted({int(pid) for pid in product_ids if pid and int(pid) > 0})
    if not unique_pids or not _table_exists(conn, "blueprint_products", schema=bp_schema):
        return {}
    bp_prefix = "" if bp_schema == "main" else f"{bp_schema}."
    has_item = _table_exists(conn, "item", schema=ref_schema)
    ref_prefix = "" if ref_schema == "main" else f"{ref_schema}."
    best: dict[int, tuple[int, int, int]] = {}  # pid -> (is_test, bp_tid, out_qty)

    for chunk in _chunks(unique_pids):
        ph = ",".join("?" * len(chunk))
        if has_item:
            sql = f"""SELECT bp.product_type_id, bp.blueprint_type_id, bp.quantity,
                             CASE WHEN COALESCE(i.en_name, '') LIKE 'Test %'
                                       OR COALESCE(i.zh_name, '') LIKE '%测试%'
                                  THEN 1 ELSE 0 END AS is_test
                      FROM {bp_prefix}blueprint_products bp
                      LEFT JOIN {ref_prefix}item i ON i.type_id = bp.blueprint_type_id
                      WHERE bp.activity = ? AND bp.product_type_id IN ({ph})"""
        else:
            sql = f"""SELECT bp.product_type_id, bp.blueprint_type_id, bp.quantity, 0 AS is_test
                      FROM {bp_prefix}blueprint_products bp
                      WHERE bp.activity = ? AND bp.product_type_id IN ({ph})"""
        try:
            rows = conn.execute(sql, (activity, *chunk)).fetchall()
        except Exception:
            log.debug("批量加载 blueprint_products 失败", exc_info=True)
            rows = []
        for pid_raw, bp_raw, qty_raw, is_test_raw in rows:
            if pid_raw is None or bp_raw is None:
                continue
            pid_i = int(pid_raw)
            cand = (int(is_test_raw or 0), int(bp_raw), max(1, int(qty_raw or 1)))
            prev = best.get(pid_i)
            if prev is None or (cand[0], cand[1]) < (prev[0], prev[1]):
                best[pid_i] = cand
    return {pid: (bp_tid, out_qty) for pid, (_is_test, bp_tid, out_qty) in best.items()}


def batch_load_blueprint_materials(
    conn: sqlite3.Connection,
    blueprint_ids: Iterable[int],
    activity: str = "manufacturing",
    *,
    bp_schema: str = "bp",
) -> dict[int, list[tuple[int, float]]]:
    """批量加载 `blueprint_type_id -> [(material_type_id, base_qty), ...]`。"""
    unique_bpids = sorted({int(bid) for bid in blueprint_ids if bid and int(bid) > 0})
    if not unique_bpids or not _table_exists(conn, "blueprint_materials", schema=bp_schema):
        return {}
    bp_prefix = "" if bp_schema == "main" else f"{bp_schema}."
    out: dict[int, list[tuple[int, float]]] = {}
    for chunk in _chunks(unique_bpids):
        ph = ",".join("?" * len(chunk))
        try:
            rows = conn.execute(
                f"""SELECT blueprint_type_id, material_type_id, quantity
                    FROM {bp_prefix}blueprint_materials
                    WHERE activity = ? AND blueprint_type_id IN ({ph})""",
                (activity, *chunk),
            ).fetchall()
        except Exception:
            log.debug("批量加载 blueprint_materials 失败", exc_info=True)
            rows = []
        for bp_raw, mat_raw, qty_raw in rows:
            if bp_raw is None or mat_raw is None:
                continue
            qty_f = float(qty_raw or 0.0)
            if qty_f > 0:
                out.setdefault(int(bp_raw), []).append((int(mat_raw), qty_f))
    return out


def batch_load_product_materials(
    conn: sqlite3.Connection,
    product_ids: Iterable[int],
    *,
    activities: tuple[str, ...] = ("manufacturing", "reaction"),
    bp_schema: str = "bp",
    ref_schema: str = "ref",
) -> dict[int, tuple[int, int, str, list[tuple[int, float]]]]:
    """按活动优先级批量加载 `product_type_id -> (blueprint_type_id, output_qty, activity, [(mat_id, qty)])`。"""
    remaining = sorted({int(pid) for pid in product_ids if pid and int(pid) > 0})
    result: dict[int, tuple[int, int, str, list[tuple[int, float]]]] = {}
    for act in activities:
        if not remaining:
            break
        bp_map = batch_load_blueprint_products(
            conn, remaining, activity=act, bp_schema=bp_schema, ref_schema=ref_schema
        )
        if not bp_map:
            continue
        mats_map = batch_load_blueprint_materials(
            conn, [bp_tid for bp_tid, _ in bp_map.values()], activity=act, bp_schema=bp_schema
        )
        next_remaining: list[int] = []
        for pid in remaining:
            info = bp_map.get(pid)
            if info:
                mats = mats_map.get(info[0])
                if mats:
                    result[pid] = (info[0], info[1], act, mats)
                    continue
            next_remaining.append(pid)
        remaining = next_remaining
    return result


def _batch_load_prices(
    conn: sqlite3.Connection,
    type_ids: Iterable[int],
    region_id: int,
    *,
    mkt_schema: str = "mkt",
) -> dict[int, tuple[float, float]]:
    """批量加载 `{type_id: (buy_price, sell_price)}`。"""
    unique_tids = sorted({int(t) for t in type_ids if t and int(t) > 0})
    if not unique_tids or not _table_exists(conn, "market_prices", schema=mkt_schema):
        return {}
    prefix = "" if mkt_schema == "main" else f"{mkt_schema}."
    out: dict[int, tuple[float, float]] = {}
    for chunk in _chunks(unique_tids):
        ph = ",".join("?" * len(chunk))
        try:
            rows = conn.execute(
                f"SELECT type_id, buy_price, sell_price FROM {prefix}market_prices "
                f"WHERE region_id = ? AND type_id IN ({ph})",
                (int(region_id), *chunk),
            ).fetchall()
        except Exception:
            log.debug("批量加载 market_prices 失败", exc_info=True)
            rows = []
        for tid_raw, buy_raw, sell_raw in rows:
            out[int(tid_raw)] = (float(buy_raw or 0.0), float(sell_raw or 0.0))
    return out


def _batch_load_adjusted_prices(
    conn: sqlite3.Connection,
    type_ids: Iterable[int],
    *,
    mkt_schema: str = "mkt",
) -> dict[int, float]:
    """批量加载 `{type_id: adjusted_price}`（仅正值）。

    `adjusted_price` 是 ESI 全服口径的 EIV 估值，不按星域过滤，与
    `MarketRepository.get_adjusted_prices` 同口径；旧库缺列时返回空字典，
    调用方回退材料市价。
    """
    unique_tids = sorted({int(t) for t in type_ids if t and int(t) > 0})
    if not unique_tids or not _table_exists(conn, "market_prices", schema=mkt_schema):
        return {}
    prefix = "" if mkt_schema == "main" else f"{mkt_schema}."
    out: dict[int, float] = {}
    for chunk in _chunks(unique_tids):
        ph = ",".join("?" * len(chunk))
        try:
            rows = conn.execute(
                f"SELECT type_id, adjusted_price FROM {prefix}market_prices "
                f"WHERE type_id IN ({ph}) AND adjusted_price > 0",
                chunk,
            ).fetchall()
        except sqlite3.OperationalError:
            return {}
        for tid_raw, adj_raw in rows:
            if tid_raw is None or adj_raw is None:
                continue
            adj_p = float(adj_raw)
            if adj_p > 0:
                out[int(tid_raw)] = adj_p
    return out


def _batch_load_names(
    conn: sqlite3.Connection,
    type_ids: Iterable[int],
    *,
    ref_schema: str = "ref",
) -> dict[int, str]:
    """批量加载物品名称（中文优先，回退英文，最终回退 str(type_id)）。"""
    unique_tids = sorted({int(t) for t in type_ids if t and int(t) > 0})
    if not unique_tids or not _table_exists(conn, "item", schema=ref_schema):
        return {}
    prefix = "" if ref_schema == "main" else f"{ref_schema}."
    try:
        cols = {str(r[1]) for r in conn.execute(f"PRAGMA {ref_schema}.table_info(item)").fetchall()}
    except Exception:
        log.debug("读取 item 表结构失败", exc_info=True)
        cols = set()
    sel_zh = "COALESCE(zh_name, '')" if "zh_name" in cols else "''"
    sel_en = "COALESCE(en_name, '')" if "en_name" in cols else "''"
    out: dict[int, str] = {}
    for chunk in _chunks(unique_tids):
        ph = ",".join("?" * len(chunk))
        try:
            rows = conn.execute(
                f"SELECT type_id, {sel_zh}, {sel_en} FROM {prefix}item WHERE type_id IN ({ph})",
                chunk,
            ).fetchall()
        except Exception:
            log.debug("批量加载 item 名称失败", exc_info=True)
            rows = []
        for tid_raw, zh_raw, en_raw in rows:
            tid = int(tid_raw)
            name = str(zh_raw or "").strip() or str(en_raw or "").strip() or str(tid)
            out[tid] = name
    return out


def batch_compute_bom_costs(
    type_ids: Iterable[int],
    region_id: int = JITA_RID,
    me: float = 10,
    system_cost_index: float = 0.0,
    facility_tax: float = 0.01,
    use_buy_for_materials: bool = False,
    *,
    runs: int = 1,
    activity: str = "manufacturing",
    solar_system_id: int | None = None,
    structure_cost_mult: float = 1.0,
    _db=None,
) -> dict[int, dict[str, Any]]:
    """批量预计算一批产物 `type_ids` 的单件 BOM 成本与安装费。

    安装费按 EVE 加法公式 `EIV × (SCI × structure_cost_mult + facility_tax + SCC_SURCHARGE)`，
    其中 `facility_tax` 与 `system_cost_index` 为小数费率（0.01 = 1%）；
    `EIV = Σ(ME0 基础用量 × adjusted_price)`，材料缺 `adjusted_price` 时该项改用材料市价 `unit_p`。

    返回 `{type_id: {"blueprint_type_id", "output_qty", "material_cost_unit",
    "install_fee_unit", "total_unit_cost", "materials": [{"type_id", "name",
    "qty", "unit_price", "total_price"}]}}`。
    """
    unique_pids = sorted({int(pid) for pid in type_ids if pid and int(pid) > 0})
    if not unique_pids:
        return {}

    eff_runs = max(1, int(runs))
    eff_tax = max(0.0, float(facility_tax))
    eff_struct_mult = max(0.0, float(structure_cost_mult))
    conn_mgr = _db or get_db()

    with conn_mgr.connect("bp", "mkt", "ref") as conn:
        if not (
            _table_exists(conn, "blueprint_products", schema="main")
            and _table_exists(conn, "blueprint_materials", schema="main")
        ):
            return {}

        cost_idx = float(system_cost_index or 0.0)
        if cost_idx <= 0.0 and solar_system_id:
            cost_idx = _resolve_system_cost_index(conn, solar_system_id, activity=activity, schema="ref")

        pid_to_bp = batch_load_blueprint_products(
            conn, unique_pids, activity=activity, bp_schema="main", ref_schema="ref"
        )
        if not pid_to_bp:
            return {}

        bp_ids = [bp_tid for bp_tid, _ in pid_to_bp.values()]
        bp_mats = batch_load_blueprint_materials(conn, bp_ids, activity=activity, bp_schema="main")
        if not bp_mats:
            return {}

        all_mat_ids: set[int] = set()
        for mats in bp_mats.values():
            for mid, _qty in mats:
                all_mat_ids.add(mid)

        prices = _batch_load_prices(conn, all_mat_ids, region_id, mkt_schema="mkt")
        adjusted_prices = _batch_load_adjusted_prices(conn, all_mat_ids, mkt_schema="mkt")
        names = _batch_load_names(conn, all_mat_ids, ref_schema="ref")

        out: dict[int, dict[str, Any]] = {}
        for pid, (bp_tid, out_qty) in pid_to_bp.items():
            bp_mat_list = bp_mats.get(bp_tid)
            if not bp_mat_list:
                continue
            mat_entries: list[dict[str, Any]] = []
            batch_mat_cost = 0.0
            batch_eiv = 0.0
            for mid, base_qty in bp_mat_list:
                eff_qty = _calc_effective_qty(base_qty, runs=eff_runs, me=me)
                buy_p, sell_p = prices.get(mid, (0.0, 0.0))
                if use_buy_for_materials:
                    unit_p = buy_p if buy_p > 0 else sell_p
                else:
                    unit_p = sell_p if sell_p > 0 else buy_p
                adjusted_p = adjusted_prices.get(mid, 0.0)
                eiv_unit_p = adjusted_p if adjusted_p > 0 else unit_p
                total_p = unit_p * eff_qty
                batch_mat_cost += total_p
                batch_eiv += base_qty * eff_runs * eiv_unit_p
                mat_entries.append(
                    {
                        "type_id": mid,
                        "name": names.get(mid, str(mid)),
                        "qty": eff_qty,
                        "unit_price": round(unit_p, 2),
                        "total_price": round(total_p, 2),
                    }
                )
            total_out = max(1, int(out_qty)) * eff_runs
            mat_cost_unit = batch_mat_cost / total_out
            install_fee_batch = calc_job_cost_fees(
                eiv=batch_eiv,
                sci=max(0.0, cost_idx),
                structure_mult=eff_struct_mult,
                facility_tax=eff_tax,
                scc=SCC_SURCHARGE,
                alpha_tax=0.0,
            )["total_fee"]
            install_fee_unit = install_fee_batch / total_out
            total_unit = mat_cost_unit + install_fee_unit
            out[pid] = {
                "blueprint_type_id": bp_tid,
                "output_qty": max(1, int(out_qty)),
                "material_cost_unit": round(mat_cost_unit, 2),
                "install_fee_unit": round(install_fee_unit, 2),
                "total_unit_cost": round(total_unit, 2),
                "materials": mat_entries,
            }
        return out


def get_item_bom_cost(
    type_id: int,
    region_id: int = JITA_RID,
    me: float = 10,
    system_cost_index: float = 0.0,
    *,
    facility_tax: float = 0.01,
    use_buy_for_materials: bool = False,
    structure_cost_mult: float = 1.0,
    _db=None,
) -> dict[str, Any] | None:
    """获取单个产物的 BOM 成本明细；不可制造或无配方时返回 `None`。"""
    res = batch_compute_bom_costs(
        [int(type_id)],
        region_id=region_id,
        me=me,
        system_cost_index=system_cost_index,
        facility_tax=facility_tax,
        use_buy_for_materials=use_buy_for_materials,
        structure_cost_mult=structure_cost_mult,
        _db=_db,
    )
    return res.get(int(type_id))


def get_bpc_material_gaps(
    bpc_type_id: int,
    hangar_id: int | None = None,
    region_id: int = JITA_RID,
    runs: int = 1,
    me: float = 0,
    *,
    _db=None,
) -> dict[str, Any]:
    """计算指定 BPC（蓝图 `type_id`）的缺料清单与 EVE Multibuy 文本。

    返回 `{"bpc_type_id", "product_type_id", "product_name", "output_qty",
    "materials": [{"type_id", "name", "required_qty", "in_hangar_qty",
    "missing_qty", "unit_price", "missing_cost"}], "total_missing_cost",
    "multibuy_text"}`。
    """
    bp_tid = int(bpc_type_id)
    eff_runs = max(1, int(runs))
    empty: dict[str, Any] = {
        "bpc_type_id": bp_tid,
        "product_type_id": 0,
        "product_name": "",
        "output_qty": 0,
        "materials": [],
        "total_missing_cost": 0.0,
        "multibuy_text": "",
    }
    if bp_tid <= 0:
        return empty

    conn_mgr = _db or get_db()
    with conn_mgr.connect("bp", "mkt", "ref", "user") as conn:
        if not (
            _table_exists(conn, "blueprint_products", schema="main")
            and _table_exists(conn, "blueprint_materials", schema="main")
        ):
            return empty

        prod_row = conn.execute(
            """SELECT product_type_id, quantity, activity
               FROM blueprint_products
               WHERE blueprint_type_id = ?
               ORDER BY CASE WHEN activity = 'manufacturing' THEN 0 ELSE 1 END
               LIMIT 1""",
            (bp_tid,),
        ).fetchone()
        if not prod_row or prod_row[0] is None:
            return empty

        product_tid = int(prod_row[0])
        out_qty = max(1, int(prod_row[1] or 1)) * eff_runs
        activity = str(prod_row[2] or "manufacturing")

        mat_rows = conn.execute(
            """SELECT material_type_id, quantity
               FROM blueprint_materials
               WHERE blueprint_type_id = ? AND activity = ?""",
            (bp_tid, activity),
        ).fetchall()
        if not mat_rows:
            return {
                **empty,
                "product_type_id": product_tid,
                "output_qty": out_qty,
            }

        req_mats: list[tuple[int, int]] = []
        mat_ids: list[int] = []
        for mat_raw, qty_raw in mat_rows:
            if mat_raw is None:
                continue
            mid = int(mat_raw)
            req_q = _calc_effective_qty(float(qty_raw or 0.0), runs=eff_runs, me=me)
            if req_q > 0:
                req_mats.append((mid, req_q))
                mat_ids.append(mid)

        prices = _batch_load_prices(conn, mat_ids, region_id, mkt_schema="mkt")
        names = _batch_load_names(conn, [*mat_ids, product_tid], ref_schema="ref")

        hangar_qty: dict[int, int] = {}
        has_hangar_data = False
        if mat_ids and _table_exists(conn, "inventory_items", schema="user"):
            try:
                for chunk in _chunks(sorted(set(mat_ids))):
                    ph = ",".join("?" * len(chunk))
                    if hangar_id is not None:
                        rows = conn.execute(
                            f"SELECT type_id, SUM(quantity) FROM user.inventory_items "
                            f"WHERE hangar_id = ? AND quantity > 0 AND type_id IN ({ph}) GROUP BY type_id",
                            (int(hangar_id), *chunk),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            f"SELECT type_id, SUM(quantity) FROM user.inventory_items "
                            f"WHERE quantity > 0 AND type_id IN ({ph}) GROUP BY type_id",
                            chunk,
                        ).fetchall()
                    for tid_raw, q_raw in rows:
                        q_int = int(q_raw or 0)
                        if q_int > 0:
                            has_hangar_data = True
                            hangar_qty[int(tid_raw)] = q_int
            except Exception:
                log.debug("services/bom_cost_engine.py:478 suppressed exception", exc_info=True)

        materials_out: list[dict[str, Any]] = []
        total_missing_cost = 0.0
        multibuy_lines: list[str] = []
        for mid, req_q in req_mats:
            in_h = hangar_qty.get(mid, 0)
            missing_q = max(0, req_q - in_h)
            buy_p, sell_p = prices.get(mid, (0.0, 0.0))
            unit_p = sell_p if sell_p > 0 else buy_p
            miss_cost = unit_p * missing_q
            total_missing_cost += miss_cost
            mname = names.get(mid, str(mid))
            materials_out.append(
                {
                    "type_id": mid,
                    "name": mname,
                    "required_qty": req_q,
                    "in_hangar_qty": in_h,
                    "missing_qty": missing_q,
                    "unit_price": round(unit_p, 2),
                    "missing_cost": round(miss_cost, 2),
                }
            )
            mb_qty = missing_q if has_hangar_data else req_q
            if mb_qty > 0:
                multibuy_lines.append(f"{mname} {mb_qty}")

        return {
            "bpc_type_id": bp_tid,
            "product_type_id": product_tid,
            "product_name": names.get(product_tid, str(product_tid)),
            "output_qty": out_qty,
            "materials": materials_out,
            "total_missing_cost": round(total_missing_cost, 2),
            "multibuy_text": "\n".join(multibuy_lines),
        }


__all__ = [
    "JITA_RID",
    "batch_compute_bom_costs",
    "batch_load_blueprint_materials",
    "batch_load_blueprint_products",
    "batch_load_product_materials",
    "get_bpc_material_gaps",
    "get_item_bom_cost",
]
