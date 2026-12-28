"""市场宏观板块与计划预警模块：板块矩阵、异动筛选、计划影响与 AI 触发器。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core` 与 `services.market.market_barometer_service`。
"""
# ruff: noqa: E402

from __future__ import annotations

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
_MACRO_MATRIX_LOCK = threading.Lock()
_MACRO_MATRIX_TTL_SEC = 600.0
_MACRO_MATRIX_MAX_SIZE = 16


def clear_market_chain_caches() -> None:
    """清空市场产业链服务的进程级只读缓存（同步新行情后调用）。"""
    with _MACRO_MATRIX_LOCK:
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
        if _db is None:
            with _MACRO_MATRIX_LOCK:
                cached_entry = _MACRO_MATRIX_CACHE.get(cache_key)
                if cached_entry is not None:
                    cached_ts, cached_val = cached_entry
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
            with _MACRO_MATRIX_LOCK:
                _MACRO_MATRIX_CACHE[cache_key] = (time.monotonic(), result)
                _MACRO_MATRIX_CACHE.move_to_end(cache_key)
                while len(_MACRO_MATRIX_CACHE) > _MACRO_MATRIX_MAX_SIZE:
                    _MACRO_MATRIX_CACHE.popitem(last=False)
        return result


from .market_macro_movers import (  # noqa: E402
    _MATERIAL_CATEGORY_IDS as _MATERIAL_CATEGORY_IDS,
)
from .market_macro_movers import (
    _MATERIAL_GROUP_IDS as _MATERIAL_GROUP_IDS,
)
from .market_macro_movers import (
    get_filtered_movers as get_filtered_movers,
)
from .market_macro_movers import (
    get_plan_cost_impacts as get_plan_cost_impacts,
)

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
            with _TRIGGER_LOCK:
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
