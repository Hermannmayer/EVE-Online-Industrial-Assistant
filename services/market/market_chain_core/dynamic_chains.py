"""动态产业链物化刷新与读取。"""

from __future__ import annotations

from datetime import date
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db
from services.market.market_chain_core.analytics import _build_components, _daily_chg_series
from services.market.market_chain_core.chain_builder import _chain_caliber_text, _compute_chain_data
from services.market.market_chain_core.constants import (
    _CHAIN_DEFS,
    JITA_RID,
    MARKET_CHAIN_DAILY_DDL,
    MARKET_CHAIN_MEMBERS_DDL,
)
from services.market.market_chain_core.data_access import (
    _latest_history_date,
    _load_turnover_rows,
    _resolve_names_ref,
    _table_exists,
)
from services.market.market_chain_core.eligibility import _classify_chain_eligible


def refresh_chain_daily(region_id: int = JITA_RID, days: int = 180, _db=None) -> dict[str, Any]:
    """计算并物化 3 条动态产业链的日度指数与成员贡献到 `market.db`。"""
    from datetime import UTC, datetime

    now_iso = datetime.now(UTC).isoformat()
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        conn.execute(MARKET_CHAIN_DAILY_DDL)
        conn.execute(MARKET_CHAIN_MEMBERS_DDL)

        anchor_date = _latest_history_date(conn, region_id) or date.today()
        turnover_rows = _load_turnover_rows(conn, region_id, anchor_date)
        eligible_buckets = _classify_chain_eligible(conn)
        daily_rows_total = 0
        member_rows_total = 0

        for chain_def in _CHAIN_DEFS:
            chain_key = chain_def["key"]
            payload, member_rows = _compute_chain_data(
                conn,
                chain_def,
                region_id,
                days,
                anchor_date,
                conn_mgr=conn_mgr,
                turnover_rows=turnover_rows,
                eligible_ids=eligible_buckets.get(chain_key, set()) if eligible_buckets is not None else None,
            )
            conn.execute(
                "DELETE FROM market_chain_daily WHERE chain_key = ? AND region_id = ?",
                (chain_key, region_id),
            )
            conn.execute(
                "DELETE FROM market_chain_members WHERE chain_key = ? AND region_id = ?",
                (chain_key, region_id),
            )
            d_batch = [
                (
                    chain_key,
                    region_id,
                    day,
                    p_idx,
                    c_idx,
                    turn,
                    int(payload["member_count"]),
                )
                for day, p_idx, c_idx, turn in zip(
                    payload["dates"],
                    payload["product_series"],
                    payload["cost_series"],
                    payload["turnover_series"],
                    strict=True,
                )
            ]
            if d_batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO market_chain_daily
                       (chain_key, region_id, date, product_idx, cost_idx, turnover_isk, member_count)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    d_batch,
                )
                daily_rows_total += len(d_batch)

            m_batch = [(*mr, now_iso) for mr in member_rows]
            if m_batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO market_chain_members
                       (chain_key, region_id, type_id, role, chg_7d, daily_isk, contribution, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    m_batch,
                )
                member_rows_total += len(m_batch)
        conn.commit()

    return {
        "region_id": region_id,
        "days": days,
        "chains_refreshed": len(_CHAIN_DEFS),
        "daily_rows": daily_rows_total,
        "member_rows": member_rows_total,
        "updated_at": now_iso,
    }


def get_dynamic_chains(region_id: int = JITA_RID, days: int = 90, _db=None) -> list[dict[str, Any]]:
    """优先从 `market_chain_daily` 物化表快读；表不存在/空时内存实时计算（不写库）。"""
    from services.infra.ui_text import text as t

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref", "bp") as conn:
        if _table_exists(conn, "market_chain_daily") and _table_exists(conn, "market_chain_members"):
            cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM market_chain_daily WHERE region_id = ?",
                    (region_id,),
                ).fetchone()[0]
                or 0
            )
            if cnt > 0:
                anchor_date = _latest_history_date(conn, region_id) or date.today()
                day_limit = max(1, int(days))
                daily_by_chain: dict[str, list[tuple[Any, ...]]] = {}
                for row in conn.execute(
                    """SELECT chain_key, date, product_idx, cost_idx, turnover_isk, member_count
                       FROM market_chain_daily
                       WHERE region_id = ?
                       ORDER BY chain_key ASC, date DESC""",
                    (region_id,),
                ).fetchall():
                    ck_r = str(row[0])
                    bucket = daily_by_chain.setdefault(ck_r, [])
                    if len(bucket) < day_limit:
                        bucket.append(row[1:])
                for bucket in daily_by_chain.values():
                    bucket.reverse()

                members_by_chain: dict[str, list[tuple[Any, ...]]] = {}
                all_member_tids: list[int] = []
                for row in conn.execute(
                    """SELECT chain_key, type_id, role, chg_7d, daily_isk, contribution
                       FROM market_chain_members
                       WHERE region_id = ?
                       ORDER BY chain_key ASC, ABS(COALESCE(contribution, 0)) DESC, type_id ASC""",
                    (region_id,),
                ).fetchall():
                    ck_r = str(row[0])
                    members_by_chain.setdefault(ck_r, []).append(row[1:])
                    all_member_tids.append(int(row[1]))

                all_names = (
                    _resolve_names_ref(conn_mgr, list(dict.fromkeys(all_member_tids))) if all_member_tids else {}
                )

                def _idx_chg(series: list[float | None], step: int) -> float | None:
                    valid = [v for v in series if v is not None]
                    if len(valid) <= step:
                        return None
                    base_val = valid[len(valid) - 1 - step]
                    if not base_val or base_val <= 0:
                        return None
                    return round((valid[-1] / base_val - 1.0) * 100.0, 2)

                out: list[dict[str, Any]] = []
                stale_legacy_index = False
                latest_hist_iso = anchor_date.isoformat()
                expected_keys = {cd["key"] for cd in _CHAIN_DEFS}
                if not expected_keys.issubset(set(daily_by_chain.keys())):
                    stale_legacy_index = True
                for chain_def in _CHAIN_DEFS:
                    if stale_legacy_index:
                        break
                    ck = chain_def["key"]
                    rows = daily_by_chain.get(ck, [])
                    dates = [str(r[0]) for r in rows]
                    p_series = [float(r[1]) if r[1] is not None else None for r in rows]
                    c_series = [float(r[2]) if r[2] is not None else None for r in rows]
                    t_series = [float(r[3] or 0.0) for r in rows]
                    member_count = int(rows[-1][4] or 0) if rows else 0

                    # 自愈检测：旧版 100 基准物化缓存或落后于最新 price_history 日期
                    valid_p = [v for v in p_series if v is not None]
                    max_t = max(t_series) if t_series else 0.0
                    if (
                        (valid_p and max(valid_p) < 10_000.0 and max_t > 1_000_000.0)
                        or (dates and dates[-1] < latest_hist_iso)
                    ):
                        stale_legacy_index = True
                        break

                    price_only = ck == "special_ships"
                    m_rows = members_by_chain.get(ck, [])
                    # 卡片 7d/30d 指标与主图曲线 100% 同源
                    p7 = _idx_chg(p_series, 7)
                    c7 = None if price_only else _idx_chg(c_series, 7)
                    p30 = _idx_chg(p_series, 30)
                    c30 = None if price_only else _idx_chg(c_series, 30)
                    s7 = round(p7 - c7, 2) if (p7 is not None and c7 is not None) else None
                    s30 = round(p30 - c30, 2) if (p30 is not None and c30 is not None) else None
                    daily_isk = round(sum(t_series[-30:]) / len(t_series[-30:]), 2) if t_series else 0.0

                    top_movers = [
                        {
                            "type_id": int(tid),
                            "name": all_names.get(int(tid), str(tid)),
                            "role": str(role),
                            "chg_7d": float(c7_m) if c7_m is not None else None,
                            "daily_isk": float(d_isk or 0.0),
                            "contribution": float(contrib or 0.0),
                        }
                        for tid, role, c7_m, d_isk, contrib in m_rows
                    ]
                    raw_members = [(int(tid), str(role), float(d_isk or 0.0)) for tid, role, _c7, d_isk, _c in m_rows]
                    components = _build_components(
                        conn, raw_members, region_id, anchor_date, limit=60, conn_mgr=conn_mgr
                    )
                    out.append(
                        {
                            "key": ck,
                            "name": t(chain_def["name"], chain_def.get("name_en") or chain_def["name"]),
                            "subtitle": t(chain_def["subtitle"], chain_def.get("subtitle_en") or chain_def["subtitle"]),
                            "product_chg_7d": p7,
                            "cost_chg_7d": c7,
                            "spread_7d": s7,
                            "spread_30d": s30,
                            "daily_isk_turnover": daily_isk,
                            "member_count": member_count,
                            "price_only": price_only,
                            "dates": dates,
                            "product_series": p_series,
                            "cost_series": c_series,
                            "turnover_series": t_series,
                            "daily_chg_series": _daily_chg_series(p_series),
                            "top_movers": top_movers,
                            "components": components,
                            "caliber": _chain_caliber_text(region_id, ck),
                        }
                    )
                if not stale_legacy_index:
                    return out

        if not _table_exists(conn, "price_history"):
            return []
        anchor_date = _latest_history_date(conn, region_id) or date.today()
        turnover_rows = _load_turnover_rows(conn, region_id, anchor_date)
        eligible_buckets = _classify_chain_eligible(conn)
        computed = [
            _compute_chain_data(
                conn,
                cd,
                region_id,
                days,
                anchor_date,
                conn_mgr=conn_mgr,
                turnover_rows=turnover_rows,
                eligible_ids=eligible_buckets.get(cd["key"], set()) if eligible_buckets is not None else None,
            )
            for cd in _CHAIN_DEFS
        ]
        try:
            from datetime import UTC, datetime

            now_iso = datetime.now(UTC).isoformat()
            conn.execute(MARKET_CHAIN_DAILY_DDL)
            conn.execute(MARKET_CHAIN_MEMBERS_DDL)
            for cd, (payload, member_rows) in zip(_CHAIN_DEFS, computed, strict=True):
                ck = cd["key"]
                conn.execute("DELETE FROM market_chain_daily WHERE chain_key = ? AND region_id = ?", (ck, region_id))
                conn.execute("DELETE FROM market_chain_members WHERE chain_key = ? AND region_id = ?", (ck, region_id))
                d_batch = [
                    (ck, region_id, day, p_idx, c_idx, turn, int(payload["member_count"]))
                    for day, p_idx, c_idx, turn in zip(
                        payload["dates"],
                        payload["product_series"],
                        payload["cost_series"],
                        payload["turnover_series"],
                        strict=True,
                    )
                ]
                if d_batch:
                    conn.executemany(
                        """INSERT OR REPLACE INTO market_chain_daily
                           (chain_key, region_id, date, product_idx, cost_idx, turnover_isk, member_count)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        d_batch,
                    )
                m_batch = [(*mr, now_iso) for mr in member_rows]
                if m_batch:
                    conn.executemany(
                        """INSERT OR REPLACE INTO market_chain_members
                           (chain_key, region_id, type_id, role, chg_7d, daily_isk, contribution, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        m_batch,
                    )
            conn.commit()
        except Exception:
            log.debug("回写 market_chain_daily 失败（可能为只读库）region_id=%s", region_id, exc_info=True)
        return [item[0] for item in computed]
