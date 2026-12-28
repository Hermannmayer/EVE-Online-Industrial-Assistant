"""宏观板块矩阵历史行情 SQL 聚合辅助模块（无窗口函数纯 GROUP BY + 精确主键点查）。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from services.market.market_chain_core import _chunks, _pct_change_from_series


def _window_pct_sql(
    r_sum: float | None,
    r_cnt: int,
    b_sum: float | None,
    b_cnt: int,
    first_p: float | None,
    last_p: float | None,
) -> float | None:
    """根据 SQL 窗口聚合结果计算涨跌幅，与 `_pct_change_from_series` 口径完全一致。"""
    if r_cnt and b_cnt and r_sum is not None and b_sum is not None:
        b_avg = b_sum / b_cnt
        if b_avg > 0:
            return round(((r_sum / r_cnt) / b_avg - 1.0) * 100.0, 2)
    if r_cnt >= 2 and first_p is not None and last_p is not None and first_p > 0:
        return round((last_p / first_p - 1.0) * 100.0, 2)
    return None


def _fallback_python_stats(
    conn,
    region_id: int,
    tids: list[int],
    anchor: date,
    start_180: str,
    start_30: str,
    end_s: str,
) -> dict[int, tuple[float, float, float | None, float | None, float | None, float | None]]:
    """仅对含时间后缀或停盘缺前一日等极少数物品回退纯 Python 计算，保证与原字典口径分毫不差。"""
    if not tids:
        return {}
    out: dict[int, tuple[float, float, float | None, float | None, float | None, float | None]] = {}
    ph = ",".join("?" * len(tids))
    pts_map: dict[int, list[tuple[str, float, float]]] = {}
    turn_map: dict[int, float] = {}
    for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
        f"""SELECT type_id, date, average, volume FROM price_history
            WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
            ORDER BY type_id, date""",
        (region_id, *tids, start_180, end_s),
    ).fetchall():
        tid_i = int(tid_raw)
        day_s = str(day_raw)[:10]
        avg_f, vol_f = float(avg_raw or 0.0), float(vol_raw or 0.0)
        pts_map.setdefault(tid_i, []).append((day_s, avg_f, vol_f))
        if day_s >= start_30:
            turn_map[tid_i] = turn_map.get(tid_i, 0.0) + avg_f * vol_f
    for tid_i, pts in pts_map.items():
        dp_map = {d: p for d, p, _ in pts}
        c1 = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2) if (len(pts) >= 2 and pts[-2][1] > 0) else None
        out[tid_i] = (
            pts[-1][1],
            turn_map.get(tid_i, 0.0),
            c1,
            _pct_change_from_series(dp_map, anchor, 7),
            _pct_change_from_series(dp_map, anchor, 30),
            _pct_change_from_series(dp_map, anchor, 90),
        )
    return out


def query_sector_history_stats(
    conn,
    region_id: int,
    type_ids: list[int],
    anchor: date,
) -> dict[int, tuple[float, float, float | None, float | None, float | None, float | None]]:
    """无窗口函数纯 GROUP BY 单趟聚合计算最新价、30d 成交额与 1d/7d/30d/90d 涨跌幅。"""
    if not type_ids:
        return {}
    end_s = anchor.isoformat()
    start_180 = (anchor - timedelta(days=179)).isoformat()
    start_30 = (anchor - timedelta(days=29)).isoformat()
    s7, b7_s, b7_e = (
        (anchor - timedelta(days=6)).isoformat(),
        (anchor - timedelta(days=13)).isoformat(),
        (anchor - timedelta(days=7)).isoformat(),
    )
    s30, b30_s, b30_e = start_30, (anchor - timedelta(days=59)).isoformat(), (anchor - timedelta(days=30)).isoformat()
    s90, b90_s, b90_e = (anchor - timedelta(days=89)).isoformat(), start_180, (anchor - timedelta(days=90)).isoformat()
    out: dict[int, tuple[float, float, float | None, float | None, float | None, float | None]] = {}

    for chunk in _chunks(type_ids):
        ph = ",".join("?" * len(chunk))
        sql = f"""
            SELECT type_id,
                   COUNT(*),
                   MAX(CASE WHEN length(date) > 10 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN date >= ? THEN average * volume ELSE 0.0 END),
                   MAX(date),
                   MAX(CASE WHEN date < ? THEN date END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   MIN(CASE WHEN date BETWEEN ? AND ? THEN date END),
                   MAX(CASE WHEN date BETWEEN ? AND ? THEN date END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   MIN(CASE WHEN date BETWEEN ? AND ? THEN date END),
                   MAX(CASE WHEN date BETWEEN ? AND ? THEN date END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   SUM(CASE WHEN date BETWEEN ? AND ? THEN average END),
                   COUNT(CASE WHEN date BETWEEN ? AND ? THEN 1 END),
                   MIN(CASE WHEN date BETWEEN ? AND ? THEN date END),
                   MAX(CASE WHEN date BETWEEN ? AND ? THEN date END)
            FROM price_history
            WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
            GROUP BY type_id
        """
        params: tuple[Any, ...] = (
            start_30,
            end_s,
            s7,
            end_s,
            s7,
            end_s,
            b7_s,
            b7_e,
            b7_s,
            b7_e,
            s7,
            end_s,
            s7,
            end_s,
            s30,
            end_s,
            s30,
            end_s,
            b30_s,
            b30_e,
            b30_s,
            b30_e,
            s30,
            end_s,
            s30,
            end_s,
            s90,
            end_s,
            s90,
            end_s,
            b90_s,
            b90_e,
            b90_s,
            b90_e,
            s90,
            end_s,
            s90,
            end_s,
            region_id,
            *chunk,
            start_180,
            end_s,
        )
        rows = conn.execute(sql, params).fetchall()
        fallback_tids: list[int] = []
        point_keys: set[tuple[int, str]] = set()
        agg_rows: dict[int, tuple[Any, ...]] = {}
        for r in rows:
            tid_i = int(r[0])
            cnt = int(r[1] or 0)
            has_long_date = int(r[2] or 0) == 1
            max_d = str(r[4]) if r[4] else ""
            if has_long_date or (cnt >= 2 and max_d < end_s):
                fallback_tids.append(tid_i)
                continue
            agg_rows[tid_i] = r
            if max_d:
                point_keys.add((tid_i, max_d))
            if cnt >= 2 and r[5]:
                point_keys.add((tid_i, str(r[5])))
            for r_cnt_i, b_cnt_i, min_i, max_i in ((7, 9, 10, 11), (13, 15, 16, 17), (19, 21, 22, 23)):
                if int(r[r_cnt_i] or 0) >= 2 and int(r[b_cnt_i] or 0) == 0:
                    if r[min_i]:
                        point_keys.add((tid_i, str(r[min_i])))
                    if r[max_i]:
                        point_keys.add((tid_i, str(r[max_i])))

        if fallback_tids:
            out.update(_fallback_python_stats(conn, region_id, fallback_tids, anchor, start_180, start_30, end_s))

        point_prices: dict[tuple[int, str], float] = {}
        if point_keys:
            p_tids = sorted({k[0] for k in point_keys})
            p_dates = sorted({k[1] for k in point_keys})
            tph, dph = ",".join("?" * len(p_tids)), ",".join("?" * len(p_dates))
            for tid_raw, dt_raw, avg_raw in conn.execute(
                f"""SELECT type_id, date, average FROM price_history
                    WHERE region_id = ? AND type_id IN ({tph}) AND date IN ({dph}) AND average > 0""",
                (region_id, *p_tids, *p_dates),
            ).fetchall():
                point_prices[(int(tid_raw), str(dt_raw))] = float(avg_raw or 0.0)

        for tid_i, r in agg_rows.items():
            latest_p = point_prices.get((tid_i, str(r[4])), 0.0) if r[4] else 0.0
            prev_p = point_prices.get((tid_i, str(r[5]))) if (int(r[1] or 0) >= 2 and r[5]) else None
            c1 = round((latest_p / prev_p - 1.0) * 100.0, 2) if (prev_p is not None and prev_p > 0) else None
            c7 = _window_pct_sql(
                r[6],
                int(r[7] or 0),
                r[8],
                int(r[9] or 0),
                point_prices.get((tid_i, str(r[10]))),
                point_prices.get((tid_i, str(r[11]))),
            )
            c30 = _window_pct_sql(
                r[12],
                int(r[13] or 0),
                r[14],
                int(r[15] or 0),
                point_prices.get((tid_i, str(r[16]))),
                point_prices.get((tid_i, str(r[17]))),
            )
            c90 = _window_pct_sql(
                r[18],
                int(r[19] or 0),
                r[20],
                int(r[21] or 0),
                point_prices.get((tid_i, str(r[22]))),
                point_prices.get((tid_i, str(r[23]))),
            )
            out[tid_i] = (latest_p, float(r[3] or 0.0), c1, c7, c30, c90)
    return out
