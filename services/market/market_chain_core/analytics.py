"""产业链指标与成分表格：K 线、权重、涨幅、制造毛利与成分行。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from services.market.market_chain_core.constants import _MEMBER_WEIGHT_CAP
from services.market.market_chain_core.data_access import (
    _batch_blueprint_products,
    _chunks,
    _item_columns,
    _resolve_names_ref,
    _table_exists,
    _table_exists_in,
)


def _daily_chg_series(product_series: list[float | None]) -> list[float]:
    """根据指数序列计算日涨跌幅（%），首日或缺失/零基值为 0.0。"""
    out: list[float] = []
    prev: float | None = None
    for val in product_series:
        if prev is None or val is None or prev <= 0:
            out.append(0.0)
        else:
            out.append(round((val / prev - 1.0) * 100.0, 2))
        if val is not None and val > 0:
            prev = val
    return out


def _build_candles(rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    """把 `(date, average, highest, lowest, volume, order_count)` 升序行转为股票级 K 线列表。"""
    candles: list[dict[str, Any]] = []
    prev_close: float | None = None
    for r in rows:
        day_s = str(r[0])[:10]
        close = float(r[1] or 0.0)
        if close <= 0:
            continue
        open_p = prev_close if (prev_close is not None and prev_close > 0) else close
        high_raw = float(r[2] or close)
        high = max(high_raw, open_p, close)
        low_raw = float(r[3] or 0.0)
        low = min(low_raw, open_p, close) if low_raw > 0 else min(open_p, close)
        vol = float(r[4] or 0.0)
        turnover = round(close * vol, 2)
        chg_pct = round((close / open_p - 1.0) * 100.0, 2) if open_p > 0 else 0.0
        candles.append(
            {
                "date": day_s,
                "open": round(open_p, 2),
                "close": round(close, 2),
                "high": round(high, 2),
                "low": round(low, 2),
                "volume": vol,
                "turnover": turnover,
                "chg_pct": chg_pct,
            }
        )
        prev_close = close
    return candles


def _cap_weights(raw_weights: dict[int, float], cap: float = _MEMBER_WEIGHT_CAP) -> dict[int, float]:
    """将权重归一化并施加单成分上限（如 25%）。"""
    total = sum(v for v in raw_weights.values() if v > 0)
    if total <= 0:
        return {}
    weights = {k: v / total for k, v in raw_weights.items() if v > 0}
    if len(weights) * cap < 1.0 - 1e-9:
        # 成分数不足以同时满足上限与和为 1（例如 ≤3 个成分）时直接均权或保持归一化
        return weights
    for _ in range(10):
        capped_keys = [k for k, w in weights.items() if w > cap]
        if not capped_keys:
            break
        free_keys = [k for k in weights if k not in capped_keys]
        if not free_keys:
            break
        excess = sum(weights[k] - cap for k in capped_keys)
        for k in capped_keys:
            weights[k] = cap
        free_sum = sum(weights[k] for k in free_keys)
        if free_sum <= 0:
            break
        for k in free_keys:
            weights[k] += excess * (weights[k] / free_sum)
    s = sum(weights.values())
    return {k: v / s for k, v in weights.items()} if s > 0 else {}


def _pct_change_from_series(date_price: dict[str, float], anchor: date, window_days: int) -> float | None:
    if not date_price:
        return None
    end_s = anchor.isoformat()
    start_s = (anchor - timedelta(days=window_days - 1)).isoformat()
    base_start_s = (anchor - timedelta(days=2 * window_days - 1)).isoformat()
    base_end_s = (anchor - timedelta(days=window_days)).isoformat()
    recent = [p for d, p in date_price.items() if start_s <= d <= end_s and p > 0]
    base = [p for d, p in date_price.items() if base_start_s <= d <= base_end_s and p > 0]
    if recent and base:
        b_avg = sum(base) / len(base)
        if b_avg > 0:
            return round((sum(recent) / len(recent) / b_avg - 1.0) * 100.0, 2)
    # 兜底：窗口点不足时取区间首尾
    in_win = sorted((d, p) for d, p in date_price.items() if start_s <= d <= end_s and p > 0)
    if len(in_win) >= 2 and in_win[0][1] > 0:
        return round((in_win[-1][1] / in_win[0][1] - 1.0) * 100.0, 2)
    return None


def _default_item_me(conn, product_ids: list[int]) -> dict[int, int]:
    """按 EVE 行业基准推导各成品默认 ME（T1 常规=10，T2=2，势力/旗舰/T3/特殊=0）。"""
    out: dict[int, int] = {}
    if not product_ids or not _table_exists_in(conn, "ref", "item"):
        return out
    from services.market.market_chain_core.constants import _CAPITAL_SHIP_GROUP_IDS, _T2_SHIP_GROUP_IDS

    cols = _item_columns(conn)
    sel_cols = [
        "type_id",
        "meta_group_id" if "meta_group_id" in cols else "NULL",
        "group_id" if "group_id" in cols else "NULL",
        "en_name" if "en_name" in cols else "''",
        "zh_name" if "zh_name" in cols else "''",
    ]
    cap_groups = set(_CAPITAL_SHIP_GROUP_IDS)
    t2_groups = set(_T2_SHIP_GROUP_IDS)
    for chunk in _chunks(product_ids):
        ph = ",".join("?" * len(chunk))
        for tid_raw, meta_raw, grp_raw, en_raw, zh_raw in conn.execute(
            f"SELECT {', '.join(sel_cols)} FROM ref.item WHERE type_id IN ({ph})",
            chunk,
        ).fetchall():
            tid_i = int(tid_raw)
            meta_i = int(meta_raw) if meta_raw is not None else None
            grp_i = int(grp_raw) if grp_raw is not None else None
            en_s = str(en_raw or "")
            zh_s = str(zh_raw or "")
            if grp_i in cap_groups or grp_i in (963, 1305) or meta_i == 4:
                out[tid_i] = 0
            elif meta_i == 2 or grp_i in t2_groups or en_s.endswith(" II") or zh_s.endswith(" II"):
                out[tid_i] = 2
            else:
                out[tid_i] = 10
    return out


def _batch_manufacturing_margins(
    conn,
    product_ids: list[int],
    region_id: int,
    sell_prices: dict[int, float | None],
    *,
    me_factor: float | None = None,
    tax_rate: float | None = None,
) -> dict[int, tuple[float | None, float | None]]:
    """批量估算产品制造单件成本（EVE 行业基准 ME + `max(1, ceil)` 铁律）与销售毛利率（%）。

    缺少蓝图、材料或任一材料卖价时，对应项返回 `(None, None)`。
    """
    unique_pids = sorted({int(pid) for pid in product_ids if int(pid) > 0})
    if not unique_pids:
        return {}
    if not (
        _table_exists_in(conn, "bp", "blueprint_products")
        and _table_exists_in(conn, "bp", "blueprint_materials")
        and _table_exists(conn, "market_prices")
    ):
        return {}

    from core.eve_formulas import SALES_TAX_BASE
    from services.industry.bom_cost_engine import _calc_effective_qty

    eff_tax = (float(SALES_TAX_BASE) / 100.0) if tax_rate is None else max(0.0, float(tax_rate))
    item_me_map = _default_item_me(conn, unique_pids) if me_factor is None else {}

    pid_to_bp = _batch_blueprint_products(conn, unique_pids, "manufacturing")

    if not pid_to_bp:
        return {}

    bp_ids = sorted({bp_tid for bp_tid, _ in pid_to_bp.values()})
    bp_mats: dict[int, list[tuple[int, float]]] = {}
    mat_ids: set[int] = set()
    for chunk in _chunks(bp_ids):
        ph = ",".join("?" * len(chunk))
        for bp_tid, mat_tid, mqty in conn.execute(
            f"""SELECT blueprint_type_id, material_type_id, quantity
                FROM bp.blueprint_materials
                WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})""",
            chunk,
        ).fetchall():
            if bp_tid is None or mat_tid is None:
                continue
            mid = int(mat_tid)
            qty_f = float(mqty or 0.0)
            if qty_f > 0:
                bp_mats.setdefault(int(bp_tid), []).append((mid, qty_f))
                mat_ids.add(mid)

    if not mat_ids:
        return {}

    mat_sell: dict[int, float] = {}
    for chunk in _chunks(sorted(mat_ids)):
        ph = ",".join("?" * len(chunk))
        for tid_raw, sell_raw in conn.execute(
            f"SELECT type_id, sell_price FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
            (region_id, *chunk),
        ).fetchall():
            sf = float(sell_raw or 0.0)
            if sf > 0:
                mat_sell[int(tid_raw)] = sf

    out: dict[int, tuple[float | None, float | None]] = {}
    for pid, (bp_tid, out_qty) in pid_to_bp.items():
        mats = bp_mats.get(bp_tid)
        if not mats:
            out[pid] = (None, None)
            continue
        total_cost = 0.0
        missing = False
        eff_me = (
            int(round(max(0.0, min(10.0, (1.0 - me_factor) * 100.0))))
            if me_factor is not None
            else item_me_map.get(pid, 10)
        )
        for mid, qty_f in mats:
            mp = mat_sell.get(mid)
            if mp is None or mp <= 0:
                missing = True
                break
            eff_qty = _calc_effective_qty(max(1, int(round(qty_f))), me=eff_me, runs=1)
            total_cost += float(eff_qty) * mp
        if missing or total_cost <= 0:
            out[pid] = (None, None)
            continue
        unit_cost = round(total_cost / out_qty, 2)
        sp = sell_prices.get(pid)
        margin: float | None = None
        if sp is not None and sp > 0:
            margin = round((sp * (1.0 - eff_tax) - unit_cost) / sp * 100.0, 2)
        out[pid] = (unit_cost, margin)
    return out


def _build_components(
    conn,
    raw_members: list[tuple[int, str, float]],
    region_id: int,
    anchor_date: date,
    *,
    limit: int = 20,
    conn_mgr=None,
) -> list[dict[str, Any]]:
    """构造股票板块式成分股表格行：`{type_id, name, role, price, chg_1d, chg_7d, chg_30d, daily_isk, vol_ratio, build_cost, margin_pct}`。"""
    if not raw_members:
        return []
    sliced = raw_members[: max(0, int(limit))]
    tids = sorted({int(tid) for tid, _, _ in sliced})
    start_60 = (anchor_date - timedelta(days=59)).isoformat()
    end_s = anchor_date.isoformat()

    hist_p: dict[int, list[tuple[str, float, float]]] = {}
    if _table_exists(conn, "price_history"):
        for chunk in _chunks(tids):
            ph = ",".join("?" * len(chunk))
            for tid, day, avg, vol in conn.execute(
                f"""SELECT type_id, date, average, volume FROM price_history
                    WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                    ORDER BY type_id, date""",
                (region_id, *chunk, start_60, end_s),
            ).fetchall():
                hist_p.setdefault(int(tid), []).append((str(day)[:10], float(avg or 0.0), float(vol or 0.0)))

    prod_ids = [int(tid) for tid, role, _ in sliced if str(role) == "product"]
    mp_sell: dict[int, float | None] = {}
    if prod_ids and _table_exists(conn, "market_prices"):
        for chunk in _chunks(sorted(set(prod_ids))):
            ph = ",".join("?" * len(chunk))
            for tid_raw, sell_raw in conn.execute(
                f"SELECT type_id, sell_price FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
                (region_id, *chunk),
            ).fetchall():
                sf = float(sell_raw or 0.0)
                if sf > 0:
                    mp_sell[int(tid_raw)] = sf
    for pid in prod_ids:
        if pid not in mp_sell:
            pts_p = hist_p.get(pid, [])
            mp_sell[pid] = float(pts_p[-1][1]) if pts_p else None
    margin_map = _batch_manufacturing_margins(conn, prod_ids, region_id, mp_sell) if prod_ids else {}

    names = _resolve_names_ref(conn_mgr, tids) if conn_mgr is not None else {}
    rows: list[dict[str, Any]] = []
    for tid, role, daily_isk in sliced:
        tid_i = int(tid)
        role_s = str(role)
        pts = hist_p.get(tid_i, [])
        price_val: float | None = round(pts[-1][1], 2) if pts else None
        chg_1d: float | None = None
        if len(pts) >= 2 and pts[-2][1] > 0:
            chg_1d = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
        dp_map = {d: p for d, p, _ in pts}
        chg_7d = _pct_change_from_series(dp_map, anchor_date, 7)
        chg_30d = _pct_change_from_series(dp_map, anchor_date, 30)
        vol_ratio: float | None = None
        if len(pts) >= 2:
            vols = [v for _, _, v in pts[-30:] if v > 0]
            if vols:
                avg_v = sum(vols) / len(vols)
                if avg_v > 0:
                    vol_ratio = round(pts[-1][2] / avg_v, 2)
        build_cost: float | None = None
        margin_pct: float | None = None
        if role_s == "product":
            build_cost, margin_pct = margin_map.get(tid_i, (None, None))
        rows.append(
            {
                "type_id": tid_i,
                "name": names.get(tid_i, str(tid_i)),
                "role": role_s,
                "price": price_val,
                "chg_1d": chg_1d,
                "chg_7d": chg_7d,
                "chg_30d": chg_30d,
                "daily_isk": round(float(daily_isk or 0.0), 2),
                "vol_ratio": vol_ratio,
                "build_cost": build_cost,
                "margin_pct": margin_pct,
            }
        )
    return rows
