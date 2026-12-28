"""市场异动筛选与计划成本影响分析模块（由 market_macro_alerts.py 拆分）。"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from services.infra.database_manager import get_db
from services.market.market_chain_core import (
    JITA_RID,
    _batch_blueprint_products,
    _chunks,
    _item_columns,
    _latest_history_date,
    _pct_change_from_series,
    _resolve_names_ref,
    _table_exists,
    _table_exists_in,
)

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
            act = str(act_raw or "manufacturing").strip() or "manufacturing"
            me_factor = 1.0 if act == "reaction" else 1.0 - me_lvl / 100.0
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
