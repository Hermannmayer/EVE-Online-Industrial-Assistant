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
from services.market.market_chain_core.constants import HUB_REGION_NAMES
from services.market.market_chain_core.data_access import (
    _chunks,
    _item_columns,
    _resolve_names_ref,
    _table_exists_in,
)
from services.market.market_chain_core.eligibility import _select_basket


def _default_chain_me(chain_key: str, activity: str) -> int:
    """按 EVE 行业基准返回各产业链材料效率 ME（T1 制造=10，T2 制造=2，其余与反应=0）。"""
    if str(activity).lower() == "reaction":
        return 0
    if chain_key == "t1_ships":
        return 10
    if chain_key == "t2_ships_gear":
        return 2
    return 0


def _chain_caliber_text(region_id: int, chain_key: str) -> str:
    """按区域与产业链生成准确的动态口径说明（不硬编码 Jita）。"""
    from services.infra.ui_text import text as t

    zh_hub, en_hub = HUB_REGION_NAMES.get(int(region_id), (f"区域 {region_id}", f"Region {region_id}"))
    if chain_key == "special_ships":
        return t(
            f"{zh_hub} 30日真实日均吞吐量固定篮子（25%权重上限，纯价格走势，不含伪 BOM 成本）",
            f"{en_hub} 30-day real daily throughput fixed basket (25% cap, price-only, no synthetic BOM cost)",
        )
    me_label_zh = "T1 ME10" if chain_key == "t1_ships" else ("T2 ME2" if chain_key == "t2_ships_gear" else "ME0")
    extra_zh = "，不含 BPC/LP 成本" if chain_key == "faction_ships_gear" else ""
    extra_en = ", excl. BPC/LP cost" if chain_key == "faction_ships_gear" else ""
    return t(
        f"{zh_hub} 30日真实日均吞吐量固定篮子（25%权重上限，一层直接材料 {me_label_zh}{extra_zh}，单位 ISK）",
        f"{en_hub} 30-day real daily throughput fixed basket (25% cap, Tier-1 direct {me_label_zh}{extra_en}, ISK)",
    )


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
    price_only = chain_key == "special_ships"
    caliber_text = _chain_caliber_text(region_id, chain_key)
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
            "price_only": price_only,
            "dates": [],
            "product_series": [],
            "cost_series": [],
            "turnover_series": [],
            "daily_chg_series": [],
            "top_movers": [],
            "components": [],
            "caliber": caliber_text,
        }
        return empty, []

    prod_ids = [tid for tid, _ in basket]

    # 收集蓝图直接材料（special_ships 为纯价格走势不建伪 BOM；其他链按 EVE 行业基准 ME + max(1, ceil)）
    prod_bom_map: dict[int, tuple[int, list[tuple[int, float]]]] = {}
    cap_comp_ids: set[int] = set()
    if (
        not price_only
        and _table_exists_in(conn, "bp", "blueprint_products")
        and _table_exists_in(conn, "bp", "blueprint_materials")
    ):
        from services.industry.bom_cost_engine import _calc_effective_qty, batch_load_product_materials

        pm_map = batch_load_product_materials(
            conn, prod_ids, activities=("manufacturing", "reaction"), bp_schema="bp", ref_schema="ref"
        )
        all_mat_ids: set[int] = set()
        for pid in prod_ids:
            entry = pm_map.get(pid)
            if not entry:
                continue
            _bp_tid, out_qty, act_name, mats = entry
            chain_me = _default_chain_me(chain_key, str(act_name or "manufacturing"))
            clean_mats: list[tuple[int, float]] = []
            for mid, qty in mats:
                raw_q = float(qty or 0.0)
                if raw_q <= 0:
                    continue
                eff_q = float(_calc_effective_qty(max(1, int(round(raw_q))), me=chain_me, runs=1))
                clean_mats.append((int(mid), eff_q))
            if not clean_mats:
                continue
            prod_bom_map[pid] = (max(1, int(out_qty or 1)), clean_mats)
            for mid, _ in clean_mats:
                all_mat_ids.add(mid)

        if chain_key == "t1_ships" and all_mat_ids and _table_exists_in(conn, "ref", "item"):
            cols = _item_columns(conn)
            sel_cols = [
                "type_id",
                "group_id" if "group_id" in cols else "NULL",
                "zh_name" if "zh_name" in cols else "''",
                "en_name" if "en_name" in cols else "''",
            ]
            for chunk in _chunks(list(all_mat_ids)):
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
            if cap_comp_ids:
                filtered_bom: dict[int, tuple[int, list[tuple[int, float]]]] = {}
                for pid, (out_qty, clean_mats) in prod_bom_map.items():
                    kept = [(mid, qty) for mid, qty in clean_mats if mid not in cap_comp_ids]
                    if kept:
                        filtered_bom[pid] = (out_qty, kept)
                prod_bom_map = filtered_bom

    # 成对对齐：仅对有有效蓝图材料的成品计算绝对 ISK 篮子（无任何蓝图时回退原篮子，cost_series 为 None）
    paired_basket = [(pid, turn) for pid, turn in basket if pid in prod_bom_map]
    effective_basket = paired_basket if paired_basket else basket
    prod_weights = _cap_weights(dict(effective_basket))
    paired_mat_ids: set[int] = {
        mid for pid, _ in effective_basket if pid in prod_bom_map for mid, _ in prod_bom_map[pid][1]
    }
    basket_prod_ids = [pid for pid, _ in basket]

    all_ids = sorted(set(basket_prod_ids) | paired_mat_ids)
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

    # 真实日均吞吐量固定篮子（25% 单品权重上限）：fixed_qty[i] = (weight[i] * total_daily_turnover) / latest_price[i]
    total_daily_turnover = sum(turn for _, turn in effective_basket) / 30.0
    fixed_qty: dict[int, float] = {}
    for pid, _ in effective_basket:
        w = prod_weights.get(pid, 0.0)
        s = price_by_tid.get(pid)
        if w > 0 and s and total_daily_turnover > 0:
            latest_p = s[max(s.keys())]
            if latest_p > 0:
                fixed_qty[pid] = (w * total_daily_turnover) / latest_p

    # 以 fixed_qty 与最新材料均价折算原料价值权重（用于 top_movers 加性分解）
    mat_isk_weights: dict[int, float] = {}
    for pid, fq in fixed_qty.items():
        bom_entry = prod_bom_map.get(pid)
        if not bom_entry:
            continue
        out_qty, clean_mats = bom_entry
        for mid, qty in clean_mats:
            series = price_by_tid.get(mid)
            if not series:
                continue
            last_price = series[max(series.keys())]
            if last_price > 0 and qty > 0:
                mat_isk_weights[mid] = mat_isk_weights.get(mid, 0.0) + fq * (qty / out_qty) * last_price
    mat_weights = _cap_weights(mat_isk_weights)

    dates = sorted({d for pid in basket_prod_ids for d in price_by_tid.get(pid, {})})
    active_pids = [pid for pid in fixed_qty if pid in price_by_tid]

    # 初始化前值填充（用各物品最早可见均价避免首日缺数跳崖）
    last_prod_val: dict[int, float] = {}
    for pid in active_pids:
        s = price_by_tid[pid]
        last_prod_val[pid] = s[min(s.keys())]

    last_mat_val: dict[int, float] = {}
    for mid in paired_mat_ids:
        s = price_by_tid.get(mid)
        if s:
            last_mat_val[mid] = s[min(s.keys())]

    product_series: list[float | None] = []
    cost_series: list[float | None] = []
    turnover_series: list[float] = []

    for d in dates:
        p_sum = 0.0
        c_sum = 0.0
        has_prod = False
        has_cost = False
        turn_sum = 0.0

        for pid in basket_prod_ids:
            turn_sum += turn_by_tid.get(pid, {}).get(d, 0.0)

        for mid in paired_mat_ids:
            mp = price_by_tid.get(mid, {}).get(d)
            if mp is not None:
                last_mat_val[mid] = mp

        for pid in active_pids:
            fq = fixed_qty[pid]
            pp = price_by_tid.get(pid, {}).get(d)
            if pp is not None:
                last_prod_val[pid] = pp
            pv = last_prod_val.get(pid)
            if pv is not None and pv > 0:
                p_sum += fq * pv
                has_prod = True

            bom_entry = prod_bom_map.get(pid)
            if bom_entry:
                out_qty, clean_mats = bom_entry
                unit_cost = 0.0
                mat_hit = False
                for mid, qty in clean_mats:
                    mv = last_mat_val.get(mid)
                    if mv is not None and mv > 0:
                        unit_cost += qty * mv
                        mat_hit = True
                if mat_hit:
                    c_sum += fq * (unit_cost / out_qty)
                    has_cost = True

        product_series.append(round(p_sum, 2) if has_prod else None)
        cost_series.append(round(c_sum, 2) if has_cost else None)
        turnover_series.append(round(turn_sum, 2))

    # 计算 7d/30d 指数变化
    def _idx_chg(series: list[float | None], step: int) -> float | None:
        valid = [v for v in series if v is not None]
        if len(valid) <= step:
            return None
        base_val = valid[len(valid) - 1 - step]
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
    # 卡片 7d/30d 指标与主图曲线 100% 同源，杜绝正负号打架
    prod_chg_7: float | None = _idx_chg(product_series, 7)
    cost_chg_7: float | None = None if price_only else _idx_chg(cost_series, 7)
    spread_7 = (
        round(prod_chg_7 - cost_chg_7, 2) if (prod_chg_7 is not None and cost_chg_7 is not None) else None
    )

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

    # 原料贡献拆解（pure price 链无原料贡献）
    top_mats = [] if price_only else sorted(mat_weights.items(), key=lambda kv: -kv[1])[:20]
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
        "price_only": price_only,
        "dates": dates,
        "product_series": product_series,
        "cost_series": cost_series,
        "turnover_series": turnover_series,
        "daily_chg_series": _daily_chg_series(product_series),
        "top_movers": top_movers,
        "components": components,
        "caliber": caliber_text,
    }
    return payload, member_rows
