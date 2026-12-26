"""市场宏观板块与计划预警模块：板块矩阵、异动筛选、计划影响与 AI 触发器。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core` 与 `services.market.market_barometer_service`。
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db
from services.infra.name_resolver import pick_item_name
from services.market.market_barometer_service import (
    _get_cached_accelerator_types,
    clear_accel_type_cache,
    get_economic_barometer,
)
from services.market.market_chain_core import (
    JITA_RID,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
    SKILL_INJECTOR_TYPE_ID,
    _batch_blueprint_products,
    _chunks,
    _item_columns,
    _latest_history_date,
    _pct_change_from_series,
    _resolve_names_ref,
    _table_exists,
    _table_exists_in,
    get_dynamic_chains,
)


def get_affected_plan_alerts(
    region_id: int = JITA_RID,
    days: int = 7,
    limit: int = 20,
    _db=None,
) -> list[dict[str, Any]]:
    """交叉检查活跃生产计划材料与机库库存，返回近 `days` 天涨跌 |chg| >= 3% 的影响告警。"""
    from core.constants import PLAN_ACTIVE_STATUSES
    from services.infra.ui_text import text as t

    conn_mgr = _db or get_db()
    with conn_mgr.connect("user", "mkt", "ref", "bp") as conn:
        if not _table_exists(conn, "price_history", schema="mkt"):
            return []

        tracked: dict[int, dict[str, Any]] = {}

        if _table_exists_in(conn, "main", "inventory_items"):
            for tid, qty in conn.execute(
                "SELECT type_id, SUM(quantity) FROM inventory_items WHERE quantity > 0 GROUP BY type_id"
            ).fetchall():
                tid_i = int(tid)
                tracked[tid_i] = {
                    "inventory_qty": float(qty or 0.0),
                    "plan_qty": 0.0,
                    "source": "inventory",
                    "plan_names": [],
                }

        if _table_exists_in(conn, "main", "production_plans"):
            ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
            plans = conn.execute(
                f"SELECT product_type_id, product_name, runs, activity FROM production_plans WHERE status IN ({ph})",
                tuple(PLAN_ACTIVE_STATUSES),
            ).fetchall()
            has_bp = _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(
                conn, "bp", "blueprint_materials"
            )
            if has_bp and plans:
                act_to_pids: dict[str, set[int]] = {}
                for prod_id, _prod_name, _runs, activity in plans:
                    if prod_id:
                        act = str(activity or "manufacturing").strip() or "manufacturing"
                        act_to_pids.setdefault(act, set()).add(int(prod_id))
                bp_lookup: dict[tuple[int, str], tuple[int, int]] = {}
                for act, pids in act_to_pids.items():
                    for pid_k, bp_info in _batch_blueprint_products(conn, sorted(pids), act).items():
                        bp_lookup[(pid_k, act)] = bp_info
                bp_mats_map: dict[tuple[int, str], list[tuple[int, float]]] = {}
                act_to_bpids: dict[str, set[int]] = {}
                for (_pid_k, act), (bp_tid, _out_q) in bp_lookup.items():
                    act_to_bpids.setdefault(act, set()).add(bp_tid)
                for act, bp_ids in act_to_bpids.items():
                    for chunk in _chunks(sorted(bp_ids)):
                        bph = ",".join("?" * len(chunk))
                        for bp_tid_raw, mat_raw, mqty_raw in conn.execute(
                            f"SELECT blueprint_type_id, material_type_id, quantity FROM bp.blueprint_materials "
                            f"WHERE activity = ? AND blueprint_type_id IN ({bph})",
                            (act, *chunk),
                        ).fetchall():
                            if bp_tid_raw is not None and mat_raw is not None:
                                bp_mats_map.setdefault((int(bp_tid_raw), act), []).append(
                                    (int(mat_raw), float(mqty_raw or 0.0))
                                )

                for prod_id, prod_name, runs, activity in plans:
                    if not prod_id:
                        continue
                    runs_f = float(runs or 1)
                    act = str(activity or "manufacturing").strip() or "manufacturing"
                    pname = str(prod_name or prod_id)
                    bp_info_opt = bp_lookup.get((int(prod_id), act))
                    if not bp_info_opt:
                        continue
                    mats = bp_mats_map.get((bp_info_opt[0], act), [])
                    for mat_id, mqty in mats:
                        entry = tracked.setdefault(
                            mat_id,
                            {
                                "inventory_qty": 0.0,
                                "plan_qty": 0.0,
                                "source": "plan",
                                "plan_names": [],
                            },
                        )
                        entry["source"] = "plan"
                        entry["plan_qty"] = float(entry["plan_qty"]) + mqty * runs_f
                        names_list: list[str] = entry["plan_names"]  # type: ignore[assignment]
                        if pname not in names_list:
                            names_list.append(pname)

        if not tracked:
            return []

        anchor = _latest_history_date(conn, region_id, schema="mkt") or date.today()
        start_s = (anchor - timedelta(days=2 * max(1, int(days)) - 1)).isoformat()
        end_s = anchor.isoformat()

        tids = sorted(tracked.keys())
        series_map: dict[int, dict[str, float]] = {}
        for chunk in _chunks(tids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg in conn.execute(
                f"""SELECT type_id, date, average FROM mkt.price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY date""",
                (region_id, *chunk, start_s, end_s),
            ).fetchall():
                series_map.setdefault(int(tid), {})[str(day)[:10]] = float(avg)

        alerts: list[dict[str, Any]] = []
        for tid, info in tracked.items():
            s = series_map.get(tid)
            if not s:
                continue
            chg = _pct_change_from_series(s, anchor, max(1, int(days)))
            if chg is None or abs(chg) < 3.0:
                continue
            latest_price = s[max(s.keys())]
            inv_qty = float(info["inventory_qty"])
            plan_qty = float(info["plan_qty"])
            if plan_qty > 0 and plan_qty >= inv_qty:
                dom_qty = plan_qty
                if chg > 0:
                    impact_direction = "adverse"
                    impact_label = t("补料承压", "Restock cost pressure")
                else:
                    impact_direction = "favorable"
                    impact_label = t("补料降本", "Restock cost relief")
                source_str = "plan"
                source_label = t("制造计划", "Manufacturing plans")
            else:
                dom_qty = inv_qty
                if chg > 0:
                    impact_direction = "favorable"
                    impact_label = t("库存增值", "Inventory value up")
                else:
                    impact_direction = "adverse"
                    impact_label = t("库存缩水", "Inventory value down")
                source_str = "inventory"
                source_label = t("机库库存", "Hangar stock")
            impact_isk = round(latest_price * dom_qty * (chg / 100.0), 2)
            alerts.append(
                {
                    "type_id": tid,
                    "name": str(tid),
                    "source": source_str,
                    "source_label": source_label,
                    "chg_pct": chg,
                    "inventory_qty": round(inv_qty, 2),
                    "plan_qty": round(plan_qty, 2),
                    "qty": round(dom_qty, 2),
                    "impact_direction": impact_direction,
                    "impact_label": impact_label,
                    "impact_isk": impact_isk,
                    "plan_names": list(info["plan_names"]),
                }
            )

        alerts.sort(key=lambda a: (-abs(float(a["impact_isk"])), int(a["type_id"])))
        top_alerts = alerts[: max(0, int(limit))]
        if top_alerts:
            names = _resolve_names_ref(conn_mgr, [int(a["type_id"]) for a in top_alerts])
            for alert in top_alerts:
                alert["name"] = names.get(int(alert["type_id"]), str(alert["type_id"]))
        return top_alerts


#: 宏观行业矩阵 6 大板块定义（每类默认展示 6-8 个核心代表，并支持展开查看全部成分）
_MACRO_SECTOR_DEFS: tuple[dict[str, Any], ...] = (
    {
        "key": "minerals",
        "name": "基础矿物",
        "name_en": "Base minerals",
        "group_ids": (18,),
        "benchmark_limit": 8,
    },
    {
        "key": "moon_reactions",
        "name": "月矿与反应材",
        "name_en": "Moon ore and reaction materials",
        "group_ids": (427, 428, 429, 712, 974),
        "benchmark_limit": 8,
    },
    {"key": "pi", "name": "行星产物 PI", "name_en": "Planetary products (PI)", "category_id": 43, "benchmark_limit": 8},
    {
        "key": "ice_fuel",
        "name": "冰矿与燃料块",
        "name_en": "Ice and fuel blocks",
        "group_ids": (423, 1136),
        "benchmark_limit": 8,
    },
    {
        "key": "plex_sp",
        "name": "PLEX 与技能生态",
        "name_en": "PLEX and skill ecosystem",
        "type_ids": (44992, 40519, 40520, 45635),
        "include_accelerators": True,
        "benchmark_limit": 6,
    },
    {
        "key": "consumables",
        "name": "弹药与消耗品",
        "name_en": "Ammunition and consumables",
        "category_id": 8,
        "benchmark_limit": 8,
    },
)

_MACRO_MATRIX_CACHE: OrderedDict[tuple[int, str, str], tuple[float, dict[str, Any]]] = OrderedDict()
_MACRO_MATRIX_TTL_SEC = 600.0
_MACRO_MATRIX_MAX_SIZE = 16


def clear_market_chain_caches() -> None:
    """清空市场产业链服务的进程级只读缓存（同步新行情后调用）。"""
    _MACRO_MATRIX_CACHE.clear()
    clear_accel_type_cache()


def get_macro_sector_matrix(region_id: int = JITA_RID, _db=None) -> dict[str, Any]:
    """计算 6 大宏观板块的成交额加权 1d / 7d / 30d / 90d 涨跌矩阵与基准标的（带锚点日期缓存）。"""
    from services.infra.ui_text import is_english, language

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        has_hist = _table_exists(conn, "price_history")
        has_ref = _table_exists_in(conn, "ref", "item")
        if not has_hist or not has_ref:
            return {"region_id": region_id, "updated_date": None, "sectors": []}

        anchor = _latest_history_date(conn, region_id) or _latest_history_date(conn, PLEX_REGION_ID)
        if anchor is None:
            return {"region_id": region_id, "updated_date": None, "sectors": []}

        cache_key = (int(region_id), anchor.isoformat(), language())
        if _db is None and cache_key in _MACRO_MATRIX_CACHE:
            cached_ts, cached_val = _MACRO_MATRIX_CACHE[cache_key]
            if (time.monotonic() - cached_ts) < _MACRO_MATRIX_TTL_SEC:
                _MACRO_MATRIX_CACHE.move_to_end(cache_key)
                return cached_val
            _MACRO_MATRIX_CACHE.pop(cache_key, None)

        cols = _item_columns(conn)
        has_zh = "zh_name" in cols
        has_en = "en_name" in cols
        has_grp = "group_id" in cols
        has_cat = "category_id" in cols

        sector_items: dict[str, list[int]] = {}
        sector_names: dict[int, str] = {}
        all_tids: set[int] = set()

        if has_zh and has_en:
            name_expr = (
                "COALESCE(NULLIF(en_name, ''), NULLIF(zh_name, ''), CAST(type_id AS TEXT))"
                if is_english()
                else "COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT))"
            )
        else:
            name_expr = "COALESCE(NULLIF(zh_name, ''), CAST(type_id AS TEXT))" if has_zh else "CAST(type_id AS TEXT)"

        for sec in _MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            sql: str | None = None
            params: tuple[Any, ...] = ()
            if "type_ids" in sec:
                tlist = tuple(sec["type_ids"])
                ph = ",".join("?" * len(tlist))
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE type_id IN ({ph})"
                params = tlist
            elif "group_ids" in sec and has_grp:
                glist = tuple(sec["group_ids"])
                ph = ",".join("?" * len(glist))
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE group_id IN ({ph})"
                params = glist
            elif "category_id" in sec and has_cat:
                sql = f"SELECT type_id, {name_expr} FROM ref.item WHERE category_id = ?"
                params = (int(sec["category_id"]),)

            tids_for_sec: list[int] = []
            if sql is not None:
                for tid_raw, nm_raw in conn.execute(sql, params).fetchall():
                    tid_i = int(tid_raw)
                    tids_for_sec.append(tid_i)
                    sector_names[tid_i] = str(nm_raw or tid_i)
                    all_tids.add(tid_i)
            if sec.get("include_accelerators"):
                for tid_i, nm_raw, en_raw in _get_cached_accelerator_types(conn)[:12]:
                    if tid_i not in tids_for_sec:
                        tids_for_sec.append(tid_i)
                        sector_names[tid_i] = pick_item_name(nm_raw, en_raw) or str(tid_i)
                        all_tids.add(tid_i)
            sector_items[skey] = tids_for_sec

        start_180 = (anchor - timedelta(days=179)).isoformat()
        start_30 = (anchor - timedelta(days=29)).isoformat()
        end_s = anchor.isoformat()

        hist_map: dict[int, list[tuple[str, float, float]]] = {}
        turn_30_map: dict[int, float] = {}
        for chunk in _chunks(sorted(all_tids)):
            ph = ",".join("?" * len(chunk))
            for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
                f"""SELECT type_id, date, average, volume FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY type_id, date""",
                (region_id, *chunk, start_180, end_s),
            ).fetchall():
                tid_i = int(tid_raw)
                day_s = str(day_raw)[:10]
                avg_f = float(avg_raw or 0.0)
                vol_f = float(vol_raw or 0.0)
                hist_map.setdefault(tid_i, []).append((day_s, avg_f, vol_f))
                if day_s >= start_30:
                    turn_30_map[tid_i] = turn_30_map.get(tid_i, 0.0) + avg_f * vol_f

        # PLEX 全域市场兜底
        if PLEX_TYPE_ID not in hist_map and region_id != PLEX_REGION_ID:
            for day_raw, avg_raw, vol_raw in conn.execute(
                """SELECT date, average, volume FROM price_history
                   WHERE region_id = ? AND type_id = ? AND date BETWEEN ? AND ? AND average > 0
                   ORDER BY date""",
                (PLEX_REGION_ID, PLEX_TYPE_ID, start_180, end_s),
            ).fetchall():
                day_s = str(day_raw)[:10]
                avg_f = float(avg_raw or 0.0)
                vol_f = float(vol_raw or 0.0)
                hist_map.setdefault(PLEX_TYPE_ID, []).append((day_s, avg_f, vol_f))
                if day_s >= start_30:
                    turn_30_map[PLEX_TYPE_ID] = turn_30_map.get(PLEX_TYPE_ID, 0.0) + avg_f * vol_f

        sectors_out: list[dict[str, Any]] = []
        for sec in _MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            tids_for_sec = sector_items.get(skey, [])
            item_stats: list[dict[str, Any]] = []

            w_num = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            w_den = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            total_daily_isk = 0.0

            for tid in tids_for_sec:
                pts = hist_map.get(tid)
                if not pts:
                    continue
                d_isk = turn_30_map.get(tid, 0.0) / 30.0
                total_daily_isk += d_isk
                weight = d_isk if d_isk > 0 else 1.0
                dp_map = {d: p for d, p, _ in pts}
                c1: float | None = None
                if len(pts) >= 2 and pts[-2][1] > 0:
                    c1 = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
                c7 = _pct_change_from_series(dp_map, anchor, 7)
                c30 = _pct_change_from_series(dp_map, anchor, 30)
                c90 = _pct_change_from_series(dp_map, anchor, 90)
                for win, val in ((1, c1), (7, c7), (30, c30), (90, c90)):
                    if val is not None:
                        w_num[win] += weight * val
                        w_den[win] += weight
                item_stats.append(
                    {
                        "type_id": tid,
                        "name": sector_names.get(tid, str(tid)),
                        "price": round(pts[-1][1], 2),
                        "chg_1d": c1,
                        "chg_7d": c7,
                        "chg_30d": c30,
                        "daily_isk": round(d_isk, 2),
                    }
                )

            item_stats.sort(key=lambda x: (-float(x["daily_isk"]), int(x["type_id"])))
            for it in item_stats:
                it["weight_pct"] = (
                    round(float(it["daily_isk"]) / total_daily_isk * 100.0, 2) if total_daily_isk > 0 else 0.0
                )
            bench_limit = int(sec.get("benchmark_limit") or 8)
            sectors_out.append(
                {
                    "key": skey,
                    "name": str(sec.get("name_en") or sec["name"]) if is_english() else str(sec["name"]),
                    "item_count": len(item_stats),
                    "daily_isk_30d": round(total_daily_isk, 2),
                    "chg_1d": round(w_num[1] / w_den[1], 2) if w_den[1] > 0 else None,
                    "chg_7d": round(w_num[7] / w_den[7], 2) if w_den[7] > 0 else None,
                    "chg_30d": round(w_num[30] / w_den[30], 2) if w_den[30] > 0 else None,
                    "chg_90d": round(w_num[90] / w_den[90], 2) if w_den[90] > 0 else None,
                    "benchmarks": item_stats[:bench_limit],
                    "all_items": item_stats[:40],
                }
            )

        result = {
            "region_id": region_id,
            "updated_date": anchor.isoformat(),
            "sectors": sectors_out,
        }
        if _db is None:
            _MACRO_MATRIX_CACHE[cache_key] = (time.monotonic(), result)
            _MACRO_MATRIX_CACHE.move_to_end(cache_key)
            while len(_MACRO_MATRIX_CACHE) > _MACRO_MATRIX_MAX_SIZE:
                _MACRO_MATRIX_CACHE.popitem(last=False)
        return result


#: 原料回调信号适用的 group_id / category_id（矿物、月矿/反应材、冰矿/燃料块、材料与行星产物 PI）
_MATERIAL_GROUP_IDS: frozenset[int] = frozenset({18, 423, 427, 428, 429, 712, 974, 1136})
_MATERIAL_CATEGORY_IDS: frozenset[int] = frozenset({4, 43})


def get_filtered_movers(
    region_id: int = JITA_RID,
    min_daily_isk: float = 500_000_000.0,
    sales_tax_pct: float | None = None,
    broker_fee_pct: float | None = None,
    limit: int = 20,
    _db=None,
) -> dict[str, Any]:
    """交易机会信号 v2（兼容旧版 `gainers`/`losers`/`spread_expanders` 键并新增 3 类信号）。

    新增信号列表：
    - `pullback_materials`: 高流动性原料（矿物/PI/月矿/反应材/冰矿）近 7 日回调 `chg_7d <= -2.0%`
    - `volume_spikes`: 高流动性物品今日成交量 / 近 7 日均量 `>= 2.0x`
    - `net_spread_ops`: 高流动性物品扣税净价差 `spread_pct - (sales_tax + 2*broker_fee) >= 4.0%`
    """
    from core.eve_formulas import BROKER_FEE_BASE, SALES_TAX_BASE
    from services.infra.ui_text import text as t

    tax_pct = float(SALES_TAX_BASE) if sales_tax_pct is None else max(0.0, float(sales_tax_pct))
    broker_pct = float(BROKER_FEE_BASE) if broker_fee_pct is None else max(0.0, float(broker_fee_pct))
    fee_total_pct = tax_pct + 2.0 * broker_pct
    top = max(0, int(limit))
    min_d = max(0.0, float(min_daily_isk))

    def _empty() -> dict[str, Any]:
        return {
            "gainers": [],
            "losers": [],
            "spread_expanders": [],
            "pullback_materials": [],
            "volume_spikes": [],
            "net_spread_ops": [],
            "min_daily_isk": min_d,
            "sales_tax_pct": tax_pct,
            "broker_fee_pct": broker_pct,
        }

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        if not _table_exists(conn, "price_history"):
            return _empty()

        anchor = _latest_history_date(conn, region_id)
        if anchor is None:
            return _empty()

        start_30 = (anchor - timedelta(days=29)).isoformat()
        end_s = anchor.isoformat()

        rows = conn.execute(
            """SELECT type_id, date, average, volume FROM price_history
               WHERE region_id = ? AND date BETWEEN ? AND ? AND average > 0
               ORDER BY type_id, date""",
            (region_id, start_30, end_s),
        ).fetchall()
        if not rows:
            return _empty()

        by_type: dict[int, list[tuple[str, float, float]]] = {}
        for tid_raw, day_raw, avg_raw, vol_raw in rows:
            by_type.setdefault(int(tid_raw), []).append(
                (str(day_raw)[:10], float(avg_raw or 0.0), float(vol_raw or 0.0))
            )

        # 读取最新挂单价差
        spread_map: dict[int, tuple[float, float]] = {}
        if _table_exists(conn, "market_prices"):
            for tid_raw, buy_raw, sell_raw in conn.execute(
                "SELECT type_id, buy_price, sell_price FROM market_prices WHERE region_id = ?",
                (region_id,),
            ).fetchall():
                bp = float(buy_raw or 0.0)
                sp = float(sell_raw or 0.0)
                if sp > 0 and bp > 0 and sp >= bp:
                    raw_spread = (sp - bp) / sp * 100.0
                    net_spread = raw_spread - fee_total_pct
                    spread_map[int(tid_raw)] = (raw_spread, net_spread)

        # 识别原料类物品
        material_ids: set[int] = set()
        if _table_exists_in(conn, "ref", "item"):
            cols = _item_columns(conn)
            has_grp = "group_id" in cols
            has_cat = "category_id" in cols
            if has_grp or has_cat:
                sel_g = "group_id" if has_grp else "NULL"
                sel_c = "category_id" if has_cat else "NULL"
                for chunk in _chunks(sorted(by_type.keys())):
                    ph = ",".join("?" * len(chunk))
                    for tid_raw, grp_raw, cat_raw in conn.execute(
                        f"SELECT type_id, {sel_g}, {sel_c} FROM ref.item WHERE type_id IN ({ph})",
                        chunk,
                    ).fetchall():
                        grp_i = int(grp_raw) if grp_raw is not None else -1
                        cat_i = int(cat_raw) if cat_raw is not None else -1
                        if grp_i in _MATERIAL_GROUP_IDS or cat_i in _MATERIAL_CATEGORY_IDS:
                            material_ids.add(int(tid_raw))

        qualified: list[dict[str, Any]] = []
        for tid, day_rows in by_type.items():
            daily_isk = sum(avg * vol for _d, avg, vol in day_rows) / 30.0
            if daily_isk < min_d:
                continue

            latest_price = day_rows[-1][1]
            latest_vol = day_rows[-1][2]
            dp_map = {d: p for d, p, _v in day_rows}
            chg_7d = _pct_change_from_series(dp_map, anchor, 7)

            # 今日量 vs 近 7 日均量（优先剔除今日避免自稀释）
            prev_vols = [v for _d, _a, v in day_rows[-8:-1] if v > 0]
            if not prev_vols:
                prev_vols = [v for _d, _a, v in day_rows[-7:] if v > 0]
            avg_vol_7d = (sum(prev_vols) / len(prev_vols)) if prev_vols else 0.0
            vol_ratio = (latest_vol / avg_vol_7d) if avg_vol_7d > 0 else None

            spread_pair = spread_map.get(tid)
            spread_pct = round(spread_pair[0], 2) if spread_pair is not None else None
            net_spread_pct = round(spread_pair[1], 2) if spread_pair is not None else None
            min_30d = min(p for _d, p, _v in day_rows if p > 0)

            qualified.append(
                {
                    "type_id": tid,
                    "name": str(tid),
                    "chg_pct": chg_7d if chg_7d is not None else 0.0,
                    "chg_7d": chg_7d,
                    "price": round(latest_price, 2),
                    "daily_isk": round(daily_isk, 2),
                    "vol_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
                    "volume_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
                    "spread_pct": spread_pct,
                    "net_spread_pct": net_spread_pct,
                    "is_thin": len(day_rows) < 5,
                    "is_material": tid in material_ids,
                    "near_30d_low": latest_price <= min_30d * 1.05,
                    "signal_note": "",
                }
            )

        def _clone(row: dict[str, Any], note: str = "") -> dict[str, Any]:
            out = {k: v for k, v in row.items() if k not in ("is_material", "near_30d_low")}
            out["signal_note"] = note
            return out

        gainers = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["chg_7d"] is not None and r["chg_7d"] > 0),
                key=lambda r: (-float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        losers = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["chg_7d"] is not None and r["chg_7d"] < 0),
                key=lambda r: (float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        spread_expanders = [
            _clone(r)
            for r in sorted(
                (r for r in qualified if r["spread_pct"] is not None and r["spread_pct"] > 0),
                key=lambda r: (-float(r["spread_pct"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]
        pullback_materials = [
            _clone(
                r,
                t("近7日回调，接近30日低位", "Pulled back 7d, near 30d low")
                if r["near_30d_low"]
                else t(
                    f"近7日回调 {float(r['chg_7d']):.1f}%",
                    f"Pulled back {float(r['chg_7d']):.1f}% in 7d",
                ),
            )
            for r in sorted(
                (r for r in qualified if r["is_material"] and r["chg_7d"] is not None and r["chg_7d"] <= -2.0),
                key=lambda r: (float(r["chg_7d"]), int(r["type_id"])),
            )[:top]
        ]
        volume_spikes = [
            _clone(
                r,
                t(
                    f"放量 {float(r['volume_ratio']):.1f}x",
                    f"Volume spike {float(r['volume_ratio']):.1f}x",
                ),
            )
            for r in sorted(
                (r for r in qualified if r["volume_ratio"] is not None and r["volume_ratio"] >= 2.0),
                key=lambda r: (-float(r["volume_ratio"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]
        net_spread_ops = [
            _clone(
                r,
                t(
                    f"扣税净价差 +{float(r['net_spread_pct']):.1f}%",
                    f"After-tax net spread +{float(r['net_spread_pct']):.1f}%",
                ),
            )
            for r in sorted(
                (r for r in qualified if r["net_spread_pct"] is not None and r["net_spread_pct"] >= 4.0),
                key=lambda r: (-float(r["net_spread_pct"]), -float(r["daily_isk"]), int(r["type_id"])),
            )[:top]
        ]

        buckets = (gainers, losers, spread_expanders, pullback_materials, volume_spikes, net_spread_ops)
        all_ids = sorted({int(r["type_id"]) for b in buckets for r in b})
        if all_ids:
            names = _resolve_names_ref(conn_mgr, all_ids)
            for b in buckets:
                for row in b:
                    row["name"] = names.get(int(row["type_id"]), str(row["type_id"]))

        return {
            "gainers": gainers,
            "losers": losers,
            "spread_expanders": spread_expanders,
            "pullback_materials": pullback_materials,
            "volume_spikes": volume_spikes,
            "net_spread_ops": net_spread_ops,
            "min_daily_isk": min_d,
            "sales_tax_pct": tax_pct,
            "broker_fee_pct": broker_pct,
        }


def get_plan_cost_impacts(
    region_id: int = JITA_RID,
    limit: int = 20,
    _db=None,
) -> list[dict[str, Any]]:
    """我的生产计划成本冲击 v2：对比每个活跃计划近 7 日 BOM 成本变动与产物价格变动。

    返回按 `|bom_delta_isk|` 降序排列的列表；无计划或缺表时安全返回 `[]`。
    """
    from core.constants import PLAN_ACTIVE_STATUSES

    conn_mgr = _db or get_db()
    with conn_mgr.connect("user", "mkt", "ref", "bp") as conn:
        if not _table_exists_in(conn, "main", "production_plans"):
            return []
        has_hist = _table_exists(conn, "price_history", schema="mkt")
        has_mp = _table_exists(conn, "market_prices", schema="mkt")
        has_bp = _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(
            conn, "bp", "blueprint_materials"
        )
        if not has_bp or (not has_hist and not has_mp):
            return []

        plan_cols = {str(r[1]) for r in conn.execute("PRAGMA main.table_info(production_plans)").fetchall()}
        sel_name = "product_name" if "product_name" in plan_cols else "''"
        sel_me = "me_level" if "me_level" in plan_cols else "0"
        sel_act = "activity" if "activity" in plan_cols else "'manufacturing'"
        sel_id = "id" if "id" in plan_cols else "rowid"

        if "status" in plan_cols:
            ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
            plans = conn.execute(
                f"SELECT {sel_id}, product_type_id, {sel_name}, runs, {sel_me}, {sel_act} "
                f"FROM production_plans WHERE status IN ({ph})",
                tuple(PLAN_ACTIVE_STATUSES),
            ).fetchall()
        else:
            plans = conn.execute(
                f"SELECT {sel_id}, product_type_id, {sel_name}, runs, {sel_me}, {sel_act} FROM production_plans"
            ).fetchall()

        if not plans:
            return []

        act_to_pids: dict[str, set[int]] = {}
        for _pid_raw, prod_raw, _pname_raw, _runs_raw, _me_raw, act_raw in plans:
            if prod_raw:
                act = str(act_raw or "manufacturing").strip() or "manufacturing"
                act_to_pids.setdefault(act, set()).add(int(prod_raw))
        bp_lookup: dict[tuple[int, str], tuple[int, int]] = {}
        for act, pids in act_to_pids.items():
            for pid_k, bp_info in _batch_blueprint_products(conn, sorted(pids), act).items():
                bp_lookup[(pid_k, act)] = bp_info

        bp_mats_map: dict[tuple[int, str], list[tuple[int, float]]] = {}
        act_to_bpids: dict[str, set[int]] = {}
        for (_pid_k, act), (bp_tid, _out_q) in bp_lookup.items():
            act_to_bpids.setdefault(act, set()).add(bp_tid)
        for act, bp_ids in act_to_bpids.items():
            for chunk in _chunks(sorted(bp_ids)):
                bph = ",".join("?" * len(chunk))
                for bp_tid_raw, mat_raw, mqty_raw in conn.execute(
                    f"SELECT blueprint_type_id, material_type_id, quantity FROM bp.blueprint_materials "
                    f"WHERE activity = ? AND blueprint_type_id IN ({bph})",
                    (act, *chunk),
                ).fetchall():
                    if bp_tid_raw is not None and mat_raw is not None:
                        qty_f = float(mqty_raw or 0.0)
                        if qty_f > 0:
                            bp_mats_map.setdefault((int(bp_tid_raw), act), []).append((int(mat_raw), qty_f))

        plan_specs: list[dict[str, Any]] = []
        all_tids: set[int] = set()
        for pid_raw, prod_raw, pname_raw, runs_raw, me_raw, act_raw in plans:
            if not prod_raw:
                continue
            prod_tid = int(prod_raw)
            runs_f = max(1.0, float(runs_raw or 1))
            me_lvl = max(0.0, min(10.0, float(me_raw or 0)))
            me_factor = 1.0 - me_lvl / 100.0
            act = str(act_raw or "manufacturing").strip() or "manufacturing"
            bp_info_opt = bp_lookup.get((prod_tid, act))
            if not bp_info_opt:
                continue
            bp_tid, out_qty = bp_info_opt
            mats = bp_mats_map.get((bp_tid, act), [])
            if not mats:
                continue
            mat_list = [(mid, float(max(runs_f, math.ceil(base_qty * runs_f * me_factor)))) for mid, base_qty in mats]
            all_tids.add(prod_tid)
            for mid, _q in mat_list:
                all_tids.add(mid)
            plan_specs.append(
                {
                    "plan_id": int(pid_raw or 0),
                    "product_type_id": prod_tid,
                    "product_name": str(pname_raw or "").strip(),
                    "runs": int(runs_f) if runs_f.is_integer() else round(runs_f, 2),
                    "runs_f": runs_f,
                    "out_qty": max(1, int(out_qty or 1)),
                    "me": int(me_lvl) if me_lvl.is_integer() else round(me_lvl, 1),
                    "activity": act,
                    "materials": mat_list,
                }
            )

        if not plan_specs:
            return []

        anchor = _latest_history_date(conn, region_id, schema="mkt") if has_hist else date.today()
        if anchor is None:
            anchor = date.today()
        target_7d = (anchor - timedelta(days=7)).isoformat()
        start_scan = (anchor - timedelta(days=14)).isoformat()
        end_scan = anchor.isoformat()

        hist_map: dict[int, list[tuple[str, float]]] = {}
        if has_hist:
            for chunk in _chunks(sorted(all_tids)):
                ph = ",".join("?" * len(chunk))
                for tid_raw, day_raw, avg_raw in conn.execute(
                    f"""SELECT type_id, date, average FROM mkt.price_history
                        WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                        ORDER BY type_id, date""",
                    (region_id, *chunk, start_scan, end_scan),
                ).fetchall():
                    hist_map.setdefault(int(tid_raw), []).append((str(day_raw)[:10], float(avg_raw)))

        mp_sell: dict[int, float] = {}
        if has_mp:
            for chunk in _chunks(sorted(all_tids)):
                ph = ",".join("?" * len(chunk))
                for tid_raw, sell_raw in conn.execute(
                    f"SELECT type_id, sell_price FROM mkt.market_prices WHERE region_id = ? AND type_id IN ({ph})",
                    (region_id, *chunk),
                ).fetchall():
                    sf = float(sell_raw or 0.0)
                    if sf > 0:
                        mp_sell[int(tid_raw)] = sf

        def _pair_prices(tid: int) -> tuple[float | None, float | None]:
            pts = hist_map.get(tid, [])
            p_now: float | None = pts[-1][1] if pts else mp_sell.get(tid)
            p_7d: float | None = None
            if pts:
                before = [p for d, p in pts if d <= target_7d]
                p_7d = before[-1] if before else pts[0][1]
            return p_now, p_7d

        names = _resolve_names_ref(conn_mgr, sorted(all_tids))
        results: list[dict[str, Any]] = []
        for spec in plan_specs:
            prod_tid = int(spec["product_type_id"])
            runs_f = float(spec["runs_f"])
            out_qty = int(spec["out_qty"])
            bom_cost_now = 0.0
            bom_cost_7d = 0.0
            bom_delta_isk = 0.0

            top_driver_tid: int | None = None
            top_driver_delta = 0.0
            top_driver_chg: float | None = None

            for mid, eff_qty in spec["materials"]:
                m_now, m_7d = _pair_prices(mid)
                if m_now is None or m_now <= 0:
                    continue
                bom_cost_now += eff_qty * m_now
                if m_7d is not None and m_7d > 0:
                    mat_d = eff_qty * (m_now - m_7d)
                    bom_cost_7d += eff_qty * m_7d
                    bom_delta_isk += mat_d
                    if top_driver_tid is None or abs(mat_d) > abs(top_driver_delta):
                        top_driver_tid = mid
                        top_driver_delta = mat_d
                        top_driver_chg = round((m_now / m_7d - 1.0) * 100.0, 2)
                else:
                    bom_cost_7d += eff_qty * m_now

            prod_now, prod_7d = _pair_prices(prod_tid)
            prod_delta_isk: float | None = None
            prod_chg_7d: float | None = None
            if prod_now is not None and prod_7d is not None and prod_7d > 0:
                prod_delta_isk = round(prod_now - prod_7d, 2)
                prod_chg_7d = round((prod_now / prod_7d - 1.0) * 100.0, 2)

            bom_delta_pct: float | None = round(bom_delta_isk / bom_cost_7d * 100.0, 2) if bom_cost_7d > 0 else None
            net_impact_isk = round((prod_delta_isk or 0.0) * out_qty * runs_f - bom_delta_isk, 2)
            disp_name = spec["product_name"] or names.get(prod_tid, str(prod_tid))

            results.append(
                {
                    "plan_id": int(spec["plan_id"]),
                    "product_type_id": prod_tid,
                    "product_name": disp_name,
                    "plan_name": disp_name,
                    "runs": spec["runs"],
                    "out_qty": out_qty,
                    "me": spec["me"],
                    "bom_cost_now": round(bom_cost_now, 2),
                    "bom_delta_isk": round(bom_delta_isk, 2),
                    "bom_delta_pct": bom_delta_pct,
                    "product_price_now": round(prod_now, 2) if prod_now is not None else None,
                    "product_delta_isk": prod_delta_isk,
                    "product_chg_7d": prod_chg_7d,
                    "net_impact_isk": net_impact_isk,
                    "top_driver_type_id": top_driver_tid,
                    "top_driver_name": names.get(top_driver_tid, str(top_driver_tid))
                    if top_driver_tid is not None
                    else "",
                    "top_driver_chg_7d": top_driver_chg,
                    "top_driver_chg_pct": top_driver_chg,
                    "top_driver_delta_isk": round(top_driver_delta, 2) if top_driver_tid is not None else 0.0,
                }
            )

        results.sort(key=lambda r: (-abs(float(r["bom_delta_isk"])), int(r["plan_id"])))
        return results[: max(0, int(limit))]


_LAST_SP_SIGN: dict[int, int] = {}


_TRIGGER_LAST_FIRED: dict[tuple[int, str, int, str], tuple[float, float]] = {}
_TRIGGER_LOCK = threading.Lock()
_TRIGGER_COOLDOWN_SECONDS = 1800.0


def _should_fire_persistent_trigger(
    key: tuple[int, str, int, str],
    value: float,
    now_ts: float,
    *,
    min_delta: float,
    cooldown: float = _TRIGGER_COOLDOWN_SECONDS,
) -> bool:
    """持久化告警去抖：30 分钟冷却期内若数值变化未达阈值则抑制重复触发。"""
    with _TRIGGER_LOCK:
        prev = _TRIGGER_LAST_FIRED.get(key)
        if prev is None:
            _TRIGGER_LAST_FIRED[key] = (now_ts, value)
            return True
        last_ts, last_val = prev
        if (now_ts - last_ts) >= cooldown or abs(value - last_val) >= min_delta:
            _TRIGGER_LAST_FIRED[key] = (now_ts, value)
            return True
        return False


def compute_ai_alert_triggers(
    region_id: int = JITA_RID,
    hangar_id: int | None = None,
    *,
    _db=None,
) -> dict[str, Any]:
    """0-Token 纯本地规则引擎：检测 4 类高价值工业/市场异动触发器。

    1. 关注列表阈值触发（买价 ≤ 阈值 / 卖价 ≥ 阈值）
    2. 活跃生产计划主料近 7 日涨幅 ≥ 5%（复用 `get_plan_cost_impacts`）
    3. 脑浆农场月度净利润符号翻转或显著盈亏状态（复用 `get_economic_barometer`）
    4. 动态产业链工业剪刀差突破 ±3pp（复用 `get_dynamic_chains`）

    返回 `{"count": int, "triggers": list[dict], "summary": str}`（`triggers` 最多 8 条）。
    """
    from services.infra.ui_text import text as t

    rid = int(region_id)
    _ = hangar_id
    conn_mgr = _db or get_db()
    triggers: list[dict[str, Any]] = []
    now_ts = time.monotonic()

    # 1) Watchlist threshold breach
    try:
        with conn_mgr.connect("user", "mkt", "ref") as conn:
            if _table_exists_in(conn, "main", "watchlist_items") and _table_exists(conn, "market_prices", schema="mkt"):
                rows = conn.execute(
                    """SELECT wi.type_id, wi.price_threshold_buy, wi.price_threshold_sell,
                              mp.buy_price, mp.sell_price, i.zh_name, i.en_name
                       FROM watchlist_items wi
                       LEFT JOIN mkt.market_prices mp
                         ON mp.type_id = wi.type_id
                        AND mp.region_id = wi.region_id
                        AND mp.fetch_time = (
                            SELECT MAX(mp2.fetch_time)
                            FROM mkt.market_prices mp2
                            WHERE mp2.type_id = wi.type_id AND mp2.region_id = wi.region_id
                        )
                       LEFT JOIN ref.item i ON i.type_id = wi.type_id
                       WHERE wi.region_id = ?""",
                    (rid,),
                ).fetchall()
                for tid_raw, buy_th_raw, sell_th_raw, buy_p_raw, sell_p_raw, zh_raw, en_raw in rows:
                    name = pick_item_name(zh_raw, en_raw) or str(tid_raw)
                    buy_p = float(buy_p_raw or 0.0)
                    sell_p = float(sell_p_raw or 0.0)
                    buy_th = float(buy_th_raw or 0.0)
                    sell_th = float(sell_th_raw or 0.0)
                    if buy_th > 0 and buy_p > 0 and buy_p <= buy_th:
                        triggers.append(
                            {
                                "kind": "watchlist_buy",
                                "severity": "info",
                                "type_id": int(tid_raw),
                                "title": t(f"{name} 触及进料预警", f"{name} hit the buy alert"),
                                "detail": t(
                                    f"买价 {buy_p:,.2f} ≤ 阈值 {buy_th:,.2f}",
                                    f"Buy price {buy_p:,.2f} ≤ threshold {buy_th:,.2f}",
                                ),
                            }
                        )
                    if sell_th > 0 and sell_p > 0 and sell_p >= sell_th:
                        triggers.append(
                            {
                                "kind": "watchlist_sell",
                                "severity": "warn",
                                "type_id": int(tid_raw),
                                "title": t(f"{name} 触及止盈预警", f"{name} hit the sell alert"),
                                "detail": t(
                                    f"卖价 {sell_p:,.2f} ≥ 阈值 {sell_th:,.2f}",
                                    f"Sell price {sell_p:,.2f} ≥ threshold {sell_th:,.2f}",
                                ),
                            }
                        )
    except Exception:
        log.debug("compute_ai_alert_triggers: 关注列表阈值检测失败 (region_id=%s)", rid, exc_info=True)

    # 2) Active manufacturing plan primary material surge >= 5%
    try:
        impacts = get_plan_cost_impacts(region_id=rid, limit=10, _db=conn_mgr)
        for imp in impacts:
            chg = imp.get("top_driver_chg_7d")
            if chg is not None and float(chg) >= 5.0:
                driver_name = str(
                    imp.get("top_driver_name") or imp.get("top_driver_type_id") or t("主料", "Main material")
                )
                plan_name = str(imp.get("product_name") or imp.get("plan_name") or "")
                triggers.append(
                    {
                        "kind": "plan_material_surge",
                        "severity": "warn",
                        "type_id": int(imp.get("top_driver_type_id") or 0),
                        "title": t(
                            f"计划「{plan_name}」主料 {driver_name} +{float(chg):.1f}%",
                            f'Plan "{plan_name}" main material {driver_name} +{float(chg):.1f}%',
                        ),
                        "detail": t(
                            f"BOM 成本变动 {float(imp.get('bom_delta_isk') or 0.0):+,.0f} ISK",
                            f"BOM cost change {float(imp.get('bom_delta_isk') or 0.0):+,.0f} ISK",
                        ),
                    }
                )
    except Exception:
        log.debug("compute_ai_alert_triggers: 活跃计划主料异动检测失败 (region_id=%s)", rid, exc_info=True)

    # 3) SP farm monthly net profit sign flip
    try:
        baro = get_economic_barometer(region_id=rid, _db=conn_mgr)
        sp_net = baro.get("skill_farm_monthly_net") if isinstance(baro, dict) else None
        if sp_net is not None:
            sp_val = float(sp_net)
            cur_sign = 1 if sp_val > 0 else (-1 if sp_val < 0 else 0)
            prev_sign = _LAST_SP_SIGN.get(rid)
            _LAST_SP_SIGN[rid] = cur_sign
            if prev_sign is not None and prev_sign != cur_sign:
                direction = (
                    t("转正盈利", "turned profitable")
                    if cur_sign > 0
                    else (t("转负亏损", "turned to a loss") if cur_sign < 0 else t("归零", "back to zero"))
                )
                triggers.append(
                    {
                        "kind": "sp_farm_sign_flip",
                        "severity": "warn" if cur_sign < 0 else "info",
                        "type_id": SKILL_INJECTOR_TYPE_ID,
                        "title": t(
                            f"脑浆农场月净利{direction}",
                            f"SP farm monthly net profit {direction}",
                        ),
                        "detail": t(
                            f"当前 {sp_val / 1e6:+,.1f}M ISK/月",
                            f"Currently {sp_val / 1e6:+,.1f}M ISK/month",
                        ),
                    }
                )
            elif abs(sp_val) <= 50_000_000.0:
                if _should_fire_persistent_trigger(
                    (rid, "sp_farm_breakeven", SKILL_INJECTOR_TYPE_ID, ""),
                    sp_val,
                    now_ts,
                    min_delta=10_000_000.0,
                ):
                    triggers.append(
                        {
                            "kind": "sp_farm_breakeven",
                            "severity": "info",
                            "type_id": SKILL_INJECTOR_TYPE_ID,
                            "title": t("脑浆农场逼近盈亏平衡线", "SP farm approaching break-even"),
                            "detail": t(
                                f"当前 {sp_val / 1e6:+,.1f}M ISK/月",
                                f"Currently {sp_val / 1e6:+,.1f}M ISK/month",
                            ),
                        }
                    )
    except Exception:
        log.debug("compute_ai_alert_triggers: 脑浆农场盈亏检测失败 (region_id=%s)", rid, exc_info=True)

    # 4) Industrial scissors spread crossing ±3pp
    try:
        chains = get_dynamic_chains(region_id=rid, days=30, _db=conn_mgr)
        for ch in chains:
            s7 = ch.get("spread_7d")
            if s7 is not None and abs(float(s7)) >= 3.0:
                cname = str(ch.get("name") or ch.get("chain_key") or "")
                ckey = str(ch.get("chain_key") or ch.get("key") or cname)
                s_val = float(s7)
                if _should_fire_persistent_trigger(
                    (rid, "chain_spread_cross", 0, ckey),
                    s_val,
                    now_ts,
                    min_delta=1.0,
                ):
                    triggers.append(
                        {
                            "kind": "chain_spread_cross",
                            "severity": "info" if s_val > 0 else "warn",
                            "type_id": 0,
                            "title": t(
                                f"{cname} 7日剪刀差 {s_val:+.2f}pp",
                                f"{cname} 7-day scissors spread {s_val:+.2f}pp",
                            ),
                            "detail": t(
                                "成品与原料走势显著分化（≥ ±3pp）",
                                "Finished-goods and material trends diverged significantly (≥ ±3pp)",
                            ),
                        }
                    )
    except Exception:
        log.debug("compute_ai_alert_triggers: 产业链剪刀差检测失败 (region_id=%s)", rid, exc_info=True)

    _severity_rank = {"warn": 0, "info": 1}
    triggers.sort(key=lambda t: _severity_rank.get(str(t.get("severity") or ""), 2))
    top_triggers = triggers[:8]
    summary = " · ".join(t["title"] for t in top_triggers[:4]) if top_triggers else ""
    return {
        "count": len(triggers),
        "triggers": top_triggers,
        "summary": summary,
    }
