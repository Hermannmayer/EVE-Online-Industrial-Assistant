"""产业链产物与原料目录检索。"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from services.infra.database_manager import get_db
from services.market.market_chain_core.analytics import (
    _batch_manufacturing_margins,
    _pct_change_from_series,
)
from services.market.market_chain_core.constants import JITA_RID
from services.market.market_chain_core.data_access import (
    _chunks,
    _item_columns,
    _latest_history_date,
    _table_exists,
    _table_exists_in,
)
from services.market.market_chain_core.eligibility import (
    _classify_chain_eligible,
    _select_basket,
)


def search_chain_catalog(
    chain_key: str,
    region_id: int = JITA_RID,
    query: str = "",
    role: str = "product",
    limit: int = 200,
    _db=None,
) -> list[dict[str, Any]]:
    """全量检索某条产业链下的产物或上游原料目录。

    - `role == "product"`: 使用与 `_select_basket` 完全一致的分类规则 `_classify_chain_eligible` 覆盖 `ref.item` 全量候选。
    - `role == "material"`: 返回该链的上游 BOM 原料列表（优先读 `market_chain_members`，否则从篮子蓝图现场汇总）。
    返回字段：`type_id`, `name`, `en_name`, `role`, `price`, `chg_1d`, `chg_7d`, `daily_isk`, `contribution`。
    """
    role_key = "material" if str(role or "").strip().lower() == "material" else "product"
    q_low = str(query or "").strip().lower()
    cap = max(1, int(limit))

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        has_ref = _table_exists_in(conn, "ref", "item")
        has_hist = _table_exists(conn, "price_history")
        has_mp = _table_exists(conn, "market_prices")
        if not has_ref:
            return []

        anchor = _latest_history_date(conn, region_id) if has_hist else None
        contrib_map: dict[int, float] = {}
        mat_weight_hint: dict[int, float] = {}
        if _table_exists(conn, "market_chain_members"):
            for tid_raw, d_isk_raw, contrib_raw in conn.execute(
                "SELECT type_id, daily_isk, contribution FROM market_chain_members "
                "WHERE chain_key = ? AND region_id = ? AND role = ?",
                (chain_key, region_id, role_key),
            ).fetchall():
                tid_i = int(tid_raw)
                contrib_map[tid_i] = float(contrib_raw or 0.0)
                if role_key == "material":
                    mat_weight_hint[tid_i] = float(d_isk_raw or 0.0)

        target_ids: set[int] = set()
        if role_key == "product":
            buckets = _classify_chain_eligible(conn)
            if buckets is not None:
                target_ids = set(buckets.get(chain_key, set()))
        else:
            if mat_weight_hint:
                target_ids = set(mat_weight_hint.keys())
            elif (
                has_hist
                and anchor is not None
                and _table_exists_in(conn, "bp", "blueprint_products")
                and _table_exists_in(conn, "bp", "blueprint_materials")
            ):
                from services.industry.bom_cost_engine import batch_load_product_materials

                basket = _select_basket(conn, chain_key, region_id, anchor)
                pm_map = batch_load_product_materials(
                    conn,
                    [pid for pid, _turn in basket],
                    activities=("manufacturing", "reaction"),
                    bp_schema="bp",
                    ref_schema="ref",
                )
                for _pid, (_bp_tid, _out_qty, _act, mats) in pm_map.items():
                    for mat_id, qty in mats:
                        mid = int(mat_id)
                        target_ids.add(mid)
                        mat_weight_hint[mid] = mat_weight_hint.get(mid, 0.0) + float(qty or 0.0)

        if not target_ids:
            return []

        cols = _item_columns(conn)
        has_zh = "zh_name" in cols
        has_en = "en_name" in cols
        sel_zh = "COALESCE(zh_name, '')" if has_zh else "''"
        sel_en = "COALESCE(en_name, '')" if has_en else "''"

        name_map: dict[int, tuple[str, str]] = {}
        for chunk in _chunks(sorted(target_ids)):
            ph = ",".join("?" * len(chunk))
            for tid_raw, zh_raw, en_raw in conn.execute(
                f"SELECT type_id, {sel_zh}, {sel_en} FROM ref.item WHERE type_id IN ({ph})",
                chunk,
            ).fetchall():
                zh_s = str(zh_raw or "").strip()
                en_s = str(en_raw or "").strip()
                if q_low and (q_low not in zh_s.lower()) and (q_low not in en_s.lower()):
                    continue
                name_map[int(tid_raw)] = (zh_s or en_s or str(tid_raw), en_s)

        if not name_map:
            return []

        matched_ids = sorted(name_map.keys())
        mp_sell: dict[int, float] = {}
        if has_mp:
            for chunk in _chunks(matched_ids):
                ph = ",".join("?" * len(chunk))
                for tid_raw, sell_raw, buy_raw in conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = ? AND type_id IN ({ph})",
                    (region_id, *chunk),
                ).fetchall():
                    sell_f = float(sell_raw or 0.0)
                    buy_f = float(buy_raw or 0.0)
                    if sell_f > 0:
                        mp_sell[int(tid_raw)] = sell_f
                    elif buy_f > 0:
                        mp_sell[int(tid_raw)] = buy_f

        hist_pts: dict[int, list[tuple[str, float, float]]] = {}
        daily_isk_map: dict[int, float] = {}
        if has_hist and anchor is not None:
            start_30 = (anchor - timedelta(days=29)).isoformat()
            end_s = anchor.isoformat()
            for chunk in _chunks(matched_ids):
                ph = ",".join("?" * len(chunk))
                for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
                    f"""SELECT type_id, date, average, volume FROM price_history
                        WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                        ORDER BY type_id, date""",
                    (region_id, *chunk, start_30, end_s),
                ).fetchall():
                    tid_i = int(tid_raw)
                    avg_f = float(avg_raw or 0.0)
                    vol_f = float(vol_raw or 0.0)
                    hist_pts.setdefault(tid_i, []).append((str(day_raw)[:10], avg_f, vol_f))
                    daily_isk_map[tid_i] = daily_isk_map.get(tid_i, 0.0) + (avg_f * vol_f) / 30.0

        rows: list[dict[str, Any]] = []
        for tid in matched_ids:
            zh_name, en_name = name_map[tid]
            pts = hist_pts.get(tid, [])
            sell_p = mp_sell.get(tid)
            hist_last = pts[-1][1] if pts else None
            price_val: float | None = (
                round(sell_p, 2)
                if (sell_p is not None and sell_p > 0)
                else (round(hist_last, 2) if hist_last else None)
            )
            chg_1d: float | None = None
            if len(pts) >= 2 and pts[-2][1] > 0:
                chg_1d = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2)
            chg_7d: float | None = None
            if pts and anchor is not None:
                chg_7d = _pct_change_from_series({d: p for d, p, _ in pts}, anchor, 7)
            d_isk = round(daily_isk_map.get(tid, 0.0), 2)
            rows.append(
                {
                    "type_id": tid,
                    "name": zh_name,
                    "en_name": en_name,
                    "role": role_key,
                    "price": price_val,
                    "chg_1d": chg_1d,
                    "chg_7d": chg_7d,
                    "daily_isk": d_isk,
                    "contribution": round(contrib_map.get(tid, 0.0), 2),
                }
            )

        if role_key == "material":
            rows.sort(
                key=lambda r: (
                    -mat_weight_hint.get(int(r["type_id"]), 0.0),
                    -float(r["daily_isk"]),
                    int(r["type_id"]),
                )
            )
            result = rows[:cap]
            for r in result:
                r["build_cost"] = None
                r["margin_pct"] = None
            return result

        rows.sort(
            key=lambda r: (
                -float(r["daily_isk"]),
                -(float(r["price"]) if r["price"] is not None else 0.0),
                int(r["type_id"]),
            )
        )
        result = rows[:cap]
        prod_ids = [int(r["type_id"]) for r in result]
        prod_prices: dict[int, float | None] = {
            int(r["type_id"]): (float(r["price"]) if r["price"] is not None else None) for r in result
        }
        margin_map = _batch_manufacturing_margins(conn, prod_ids, region_id, prod_prices)
        for r in result:
            bc, mp = margin_map.get(int(r["type_id"]), (None, None))
            r["build_cost"] = bc
            r["margin_pct"] = mp
        return result
