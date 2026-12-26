"""单条动态产业链的指数与成分贡献计算。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from services.market.market_chain_core.analytics import (
    _build_components,
    _cap_weights,
    _daily_chg_series,
    _pct_change_from_series,
)
from services.market.market_chain_core.data_access import (
    _chunks,
    _item_columns,
    _resolve_names_ref,
    _table_exists_in,
)
from services.market.market_chain_core.eligibility import _select_basket


def _compute_chain_data(
    conn,
    chain_def: dict[str, str],
    region_id: int,
    days: int,
    anchor_date: date,
    conn_mgr=None,
    turnover_rows: list[tuple[int, float]] | None = None,
    eligible_ids: set[int] | None = None,
) -> tuple[dict[str, Any], list[tuple[Any, ...]]]:
    """计算单条动态产业链的时间序列与成分贡献。"""
    from services.infra.ui_text import text as t

    chain_key = chain_def["key"]
    basket = _select_basket(
        conn,
        chain_key,
        region_id,
        anchor_date,
        turnover_rows=turnover_rows,
        eligible_ids=eligible_ids,
    )
    if not basket:
        empty: dict[str, Any] = {
            "key": chain_key,
            "name": t(chain_def["name"], chain_def.get("name_en") or chain_def["name"]),
            "subtitle": t(chain_def["subtitle"], chain_def.get("subtitle_en") or chain_def["subtitle"]),
            "product_chg_7d": None,
            "cost_chg_7d": None,
            "spread_7d": None,
            "spread_30d": None,
            "daily_isk_turnover": 0.0,
            "member_count": 0,
            "dates": [],
            "product_series": [],
            "cost_series": [],
            "turnover_series": [],
            "daily_chg_series": [],
            "top_movers": [],
            "components": [],
            "caliber": t(
                "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
                "Jita 30-day turnover dynamic basket (25% weight cap, base = 100)",
            ),
        }
        return empty, []

    prod_ids = [tid for tid, _ in basket]
    prod_weights = _cap_weights(dict(basket))

    # 收集蓝图直接材料（manufacturing 优先，否则 reaction —— 批量预加载消除 N+1）
    mat_weights_raw: dict[int, float] = {}
    if _table_exists_in(conn, "bp", "blueprint_products") and _table_exists_in(conn, "bp", "blueprint_materials"):
        from services.industry.bom_cost_engine import batch_load_product_materials

        pm_map = batch_load_product_materials(
            conn, prod_ids, activities=("manufacturing", "reaction"), bp_schema="bp", ref_schema="ref"
        )
        for pid in prod_ids:
            pw = prod_weights.get(pid, 0.0)
            entry = pm_map.get(pid)
            if not entry:
                continue
            _bp_tid, _out_qty, _act, mats = entry
            for mat_id, qty in mats:
                mat_weights_raw[int(mat_id)] = mat_weights_raw.get(int(mat_id), 0.0) + float(qty or 0.0) * pw

        if chain_key == "t1_ships" and mat_weights_raw and _table_exists_in(conn, "ref", "item"):
            cols = _item_columns(conn)
            sel_cols = [
                "type_id",
                "group_id" if "group_id" in cols else "NULL",
                "zh_name" if "zh_name" in cols else "''",
                "en_name" if "en_name" in cols else "''",
            ]
            cap_comp_ids: set[int] = set()
            for chunk in _chunks(list(mat_weights_raw.keys())):
                ph = ",".join("?" * len(chunk))
                for tid_raw, grp_raw, zh_raw, en_raw in conn.execute(
                    f"SELECT {', '.join(sel_cols)} FROM ref.item WHERE type_id IN ({ph})",
                    chunk,
                ).fetchall():
                    grp_i = int(grp_raw) if grp_raw is not None else None
                    zh_s = str(zh_raw or "")
                    en_s = str(en_raw or "")
                    if grp_i == 873 or zh_s.startswith("旗舰级") or en_s.startswith("Capital "):
                        cap_comp_ids.add(int(tid_raw))
            for cid in cap_comp_ids:
                mat_weights_raw.pop(cid, None)

    all_ids = sorted(set(prod_ids) | set(mat_weights_raw.keys()))
    start_date = (anchor_date - timedelta(days=max(1, int(days)) - 1)).isoformat()
    end_date = anchor_date.isoformat()

    price_by_tid: dict[int, dict[str, float]] = {}
    turn_by_tid: dict[int, dict[str, float]] = {}
    for chunk in _chunks(all_ids):
        ph = ",".join("?" * len(chunk))
        for tid, day, avg, vol in conn.execute(
            f"""SELECT type_id, date, average, volume FROM price_history
                WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ?
                ORDER BY date""",
            (region_id, *chunk, start_date, end_date),
        ).fetchall():
            avg_f = float(avg or 0.0)
            vol_f = float(vol or 0.0)
            if avg_f <= 0:
                continue
            tid_i = int(tid)
            day_s = str(day)[:10]
            price_by_tid.setdefault(tid_i, {})[day_s] = avg_f
            turn_by_tid.setdefault(tid_i, {})[day_s] = avg_f * vol_f

    # 以每个材料最新均价折算材料权重
    mat_isk_weights: dict[int, float] = {}
    for mid, w_qty in mat_weights_raw.items():
        series = price_by_tid.get(mid)
        if not series:
            continue
        last_price = series[max(series.keys())]
        if last_price > 0 and w_qty > 0:
            mat_isk_weights[mid] = w_qty * last_price
    mat_weights = _cap_weights(mat_isk_weights)

    dates = sorted({d for pid in prod_ids for d in price_by_tid.get(pid, {})})
    if not dates:
        dates = []

    prod_base: dict[int, float] = {}
    for pid in prod_ids:
        s = price_by_tid.get(pid)
        if s:
            prod_base[pid] = s[min(s.keys())]

    mat_base: dict[int, float] = {}
    for mid in mat_weights:
        s = price_by_tid.get(mid)
        if s:
            mat_base[mid] = s[min(s.keys())]

    product_series: list[float | None] = []
    cost_series: list[float | None] = []
    turnover_series: list[float] = []
    last_prod_val: dict[int, float] = dict(prod_base)
    last_mat_val: dict[int, float] = dict(mat_base)

    for d in dates:
        p_num = 0.0
        p_den = 0.0
        turn_sum = 0.0
        for pid in prod_ids:
            w = prod_weights.get(pid, 0.0)
            p = price_by_tid.get(pid, {}).get(d)
            if p is not None:
                last_prod_val[pid] = p
            turn_sum += turn_by_tid.get(pid, {}).get(d, 0.0)
            if w > 0 and pid in prod_base and prod_base[pid] > 0 and pid in last_prod_val:
                p_num += w * (last_prod_val[pid] / prod_base[pid] * 100.0)
                p_den += w
        product_series.append(round(p_num / p_den, 2) if p_den > 0 else None)

        c_num = 0.0
        c_den = 0.0
        for mid, w in mat_weights.items():
            p = price_by_tid.get(mid, {}).get(d)
            if p is not None:
                last_mat_val[mid] = p
            if w > 0 and mid in mat_base and mat_base[mid] > 0 and mid in last_mat_val:
                c_num += w * (last_mat_val[mid] / mat_base[mid] * 100.0)
                c_den += w
        cost_series.append(round(c_num / c_den, 2) if c_den > 0 else None)
        turnover_series.append(round(turn_sum, 2))

    # 计算 7d/30d 指数变化
    def _idx_chg(series: list[float | None], step: int) -> float | None:
        valid = [v for v in series if v is not None]
        if len(valid) < 2:
            return None
        base_idx = max(0, len(valid) - 1 - step)
        base_val = valid[base_idx]
        if not base_val or base_val <= 0:
            return None
        return round((valid[-1] / base_val - 1.0) * 100.0, 2)

    prod_chg_30 = _idx_chg(product_series, 30)
    cost_chg_30 = _idx_chg(cost_series, 30)
    spread_30 = round(prod_chg_30 - cost_chg_30, 2) if (prod_chg_30 is not None and cost_chg_30 is not None) else None

    daily_isk_turnover = round(sum(turn for _, turn in basket) / 30.0, 2)
    member_rows: list[tuple[Any, ...]] = []
    top_movers: list[dict[str, Any]] = []
    raw_members_for_comp: list[tuple[int, str, float]] = []

    # 精确加性分解（产物侧）：仅在拥有有效 7d 涨跌的篮子成员上重新归一化权重
    prod_chg_map: dict[int, float | None] = {
        pid: _pct_change_from_series(price_by_tid.get(pid, {}), anchor_date, 7) for pid, _ in basket
    }
    valid_p_wsum = sum(
        prod_weights.get(pid, 0.0)
        for pid, c in prod_chg_map.items()
        if c is not None and prod_weights.get(pid, 0.0) > 0
    )
    norm_p_weights: dict[int, float] = (
        {
            pid: prod_weights[pid] / valid_p_wsum
            for pid, c in prod_chg_map.items()
            if c is not None and prod_weights.get(pid, 0.0) > 0
        }
        if valid_p_wsum > 0
        else {}
    )
    p_terms: list[float] = []
    for pid, w in norm_p_weights.items():
        c_val = prod_chg_map[pid]
        if c_val is not None:
            p_terms.append(w * c_val)
    prod_chg_7: float | None = round(sum(p_terms), 2) if p_terms else _idx_chg(product_series, 7)

    for pid, turn in basket:
        chg_7 = prod_chg_map.get(pid)
        contrib = round(norm_p_weights[pid] * float(chg_7), 2) if (chg_7 is not None and pid in norm_p_weights) else 0.0
        d_isk = round(turn / 30.0, 2)
        member_rows.append((chain_key, region_id, pid, "product", chg_7, d_isk, contrib))
        raw_members_for_comp.append((pid, "product", d_isk))
        top_movers.append(
            {
                "type_id": pid,
                "name": str(pid),
                "role": "product",
                "chg_7d": chg_7,
                "daily_isk": d_isk,
                "contribution": contrib,
            }
        )

    # 精确加性分解（原料侧）：活跃加权原料 Top 20，在有效 7d 成员上重新归一化权重
    top_mats = sorted(mat_weights.items(), key=lambda kv: -kv[1])[:20]
    mat_chg_map: dict[int, float | None] = {
        mid: _pct_change_from_series(price_by_tid.get(mid, {}), anchor_date, 7) for mid, _ in top_mats
    }
    mat_w_map = dict(top_mats)
    valid_m_wsum = sum(
        mat_w_map.get(mid, 0.0) for mid, c in mat_chg_map.items() if c is not None and mat_w_map.get(mid, 0.0) > 0
    )
    norm_m_weights: dict[int, float] = (
        {
            mid: mat_w_map[mid] / valid_m_wsum
            for mid, c in mat_chg_map.items()
            if c is not None and mat_w_map.get(mid, 0.0) > 0
        }
        if valid_m_wsum > 0
        else {}
    )
    m_terms: list[float] = []
    for mid, w in norm_m_weights.items():
        c_val = mat_chg_map[mid]
        if c_val is not None:
            m_terms.append(w * c_val)
    cost_chg_7: float | None = round(sum(m_terms), 2) if m_terms else _idx_chg(cost_series, 7)
    spread_7 = round(prod_chg_7 - cost_chg_7, 2) if (prod_chg_7 is not None and cost_chg_7 is not None) else None

    for mid, _w in top_mats:
        chg_7 = mat_chg_map.get(mid)
        contrib = round(norm_m_weights[mid] * float(chg_7), 2) if (chg_7 is not None and mid in norm_m_weights) else 0.0
        m_turn_30 = sum(
            v for d, v in turn_by_tid.get(mid, {}).items() if d >= (anchor_date - timedelta(days=29)).isoformat()
        )
        d_isk = round(m_turn_30 / 30.0, 2)
        member_rows.append((chain_key, region_id, mid, "material", chg_7, d_isk, contrib))
        raw_members_for_comp.append((mid, "material", d_isk))
        top_movers.append(
            {
                "type_id": mid,
                "name": str(mid),
                "role": "material",
                "chg_7d": chg_7,
                "daily_isk": d_isk,
                "contribution": contrib,
            }
        )

    top_movers.sort(key=lambda r: (-abs(float(r["contribution"] or 0.0)), int(r["type_id"])))
    names = (
        _resolve_names_ref(conn_mgr, [int(r["type_id"]) for r in top_movers])
        if (top_movers and conn_mgr is not None)
        else {}
    )
    for row in top_movers:
        row["name"] = names.get(int(row["type_id"]), str(row["type_id"]))

    components = _build_components(conn, raw_members_for_comp, region_id, anchor_date, limit=60, conn_mgr=conn_mgr)
    payload = {
        "key": chain_key,
        "name": t(chain_def["name"], chain_def.get("name_en") or chain_def["name"]),
        "subtitle": t(chain_def["subtitle"], chain_def.get("subtitle_en") or chain_def["subtitle"]),
        "product_chg_7d": prod_chg_7,
        "cost_chg_7d": cost_chg_7,
        "spread_7d": spread_7,
        "spread_30d": spread_30,
        "daily_isk_turnover": daily_isk_turnover,
        "member_count": len(prod_ids),
        "dates": dates,
        "product_series": product_series,
        "cost_series": cost_series,
        "turnover_series": turnover_series,
        "daily_chg_series": _daily_chg_series(product_series),
        "top_movers": top_movers,
        "components": components,
        "caliber": t(
            "Jita 30日成交额动态篮子（25%权重上限，基准=100）",
            "Jita 30-day turnover dynamic basket (25% weight cap, base = 100)",
        ),
    }
    return payload, member_rows
