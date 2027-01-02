"""Phase 4.1 热点优化黄金向量数值等价回归测试。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from services.market import logistics, logistics_routing, market_macro_alerts
from services.market.market_chain_core import (
    JITA_RID,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
    _pct_change_from_series,
)


def test_compute_safe_routes_batch_matches_single_route_exactly(monkeypatch) -> None:
    """批量路由在三种模式、黑名单、高危击杀目标、白名单及不可达星系下须与逐对单查完全一致。"""
    graph = {
        1: {2, 3},
        2: {1, 4, 5},
        3: {1, 6},
        4: {2, 7},
        5: {2, 6, 7},
        6: {3, 5, 8},
        7: {4, 5, 8},
        8: {6, 7},
        9: {10},
        10: {9},
    }
    security = {
        1: 0.9,
        2: 0.7,
        3: 0.3,
        4: 0.6,
        5: 0.2,
        6: 0.8,
        7: 0.5,
        8: 0.9,
        9: 0.8,
        10: 0.8,
    }
    monkeypatch.setattr(logistics, "_load_gate_graph", lambda: (graph, security))
    monkeypatch.setattr(logistics_routing, "_load_gate_graph", lambda: (graph, security))

    pairs = [
        (1, 1),
        (1, 0),
        (0, 8),
        (1, 8),
        (1, 3),
        (1, 5),
        (1, 7),
        (1, 6),
        (1, 9),
        (2, 8),
        (2, 5),
        (2, 6),
        (7, 1),
    ]
    kill_map = {4: (8, 2), 5: (0, 0), 6: (6, 1), 3: (3, 0)}
    avoid_systems = {6}
    safe_whitelist = {5}

    for mode in ("highsec", "safe_shortcut", "shortest"):
        batch = logistics.compute_safe_routes_batch(
            pairs,
            highsec_only=(mode == "highsec"),
            avoid_systems=avoid_systems,
            gank_kill_threshold=5,
            kill_map=kill_map,
            route_mode=mode,
            safe_whitelist=safe_whitelist,
            shortcut_max_kills=1,
        )
        assert set(batch.keys()) == set(pairs)
        for src, dst in pairs:
            single = logistics.compute_safe_route(
                src,
                dst,
                highsec_only=(mode == "highsec"),
                avoid_systems=avoid_systems,
                gank_kill_threshold=5,
                kill_map=kill_map,
                route_mode=mode,
                safe_whitelist=safe_whitelist,
                shortcut_max_kills=1,
            )
            assert batch[(src, dst)] == single, f"mode={mode} pair=({src},{dst})"


class _PairDb:
    def __init__(self, mkt_path: Path, ref_path: Path) -> None:
        self.mkt_path = mkt_path
        self.ref_path = ref_path

    @contextmanager
    def connect(self, *_names: str):
        conn = sqlite3.connect(str(self.mkt_path))
        conn.execute(f"ATTACH DATABASE '{self.ref_path.as_posix()}' AS ref")
        try:
            yield conn
        finally:
            conn.close()


def _python_reference_matrix(db: _PairDb, region_id: int) -> dict:
    """独立纯 Python 参考实现，用于核对 SQLite CTE 下推结果分毫不差。"""
    with db.connect("mkt", "ref") as conn:
        anchor_row = conn.execute("SELECT MAX(date) FROM price_history WHERE region_id = ?", (region_id,)).fetchone()
        anchor = date.fromisoformat(str(anchor_row[0])[:10])
        start_180 = (anchor - timedelta(days=179)).isoformat()
        start_30 = (anchor - timedelta(days=29)).isoformat()
        end_s = anchor.isoformat()

        sector_items: dict[str, list[int]] = {}
        sector_names: dict[int, str] = {}
        all_tids: set[int] = set()
        for sec in market_macro_alerts._MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            tids_for_sec: list[int] = []
            if "type_ids" in sec:
                tlist = tuple(sec["type_ids"])
                ph = ",".join("?" * len(tlist))
                sql = f"SELECT type_id, COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT)) FROM ref.item WHERE type_id IN ({ph})"
                for tid_raw, nm_raw in conn.execute(sql, tlist).fetchall():
                    tid_i = int(tid_raw)
                    tids_for_sec.append(tid_i)
                    sector_names[tid_i] = str(nm_raw)
                    all_tids.add(tid_i)
            elif "group_ids" in sec:
                glist = tuple(sec["group_ids"])
                ph = ",".join("?" * len(glist))
                sql = f"SELECT type_id, COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT)) FROM ref.item WHERE group_id IN ({ph})"
                for tid_raw, nm_raw in conn.execute(sql, glist).fetchall():
                    tid_i = int(tid_raw)
                    tids_for_sec.append(tid_i)
                    sector_names[tid_i] = str(nm_raw)
                    all_tids.add(tid_i)
            elif "category_id" in sec:
                sql = "SELECT type_id, COALESCE(NULLIF(zh_name, ''), NULLIF(en_name, ''), CAST(type_id AS TEXT)) FROM ref.item WHERE category_id = ?"
                for tid_raw, nm_raw in conn.execute(sql, (int(sec["category_id"]),)).fetchall():
                    tid_i = int(tid_raw)
                    tids_for_sec.append(tid_i)
                    sector_names[tid_i] = str(nm_raw)
                    all_tids.add(tid_i)
            sector_items[skey] = tids_for_sec

        hist_map: dict[int, list[tuple[str, float, float]]] = {}
        turn_30_map: dict[int, float] = {}
        ph = ",".join("?" * len(all_tids))
        for tid_raw, day_raw, avg_raw, vol_raw in conn.execute(
            f"""SELECT type_id, date, average, volume FROM price_history
                WHERE region_id = ? AND type_id IN ({ph}) AND date BETWEEN ? AND ? AND average > 0
                ORDER BY type_id, date""",
            (region_id, *sorted(all_tids), start_180, end_s),
        ).fetchall():
            tid_i = int(tid_raw)
            day_s = str(day_raw)[:10]
            avg_f = float(avg_raw or 0.0)
            vol_f = float(vol_raw or 0.0)
            hist_map.setdefault(tid_i, []).append((day_s, avg_f, vol_f))
            if day_s >= start_30:
                turn_30_map[tid_i] = turn_30_map.get(tid_i, 0.0) + avg_f * vol_f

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

        sectors_out = []
        for sec in market_macro_alerts._MACRO_SECTOR_DEFS:
            skey = str(sec["key"])
            item_stats: list[dict[str, Any]] = []
            w_num = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            w_den = {1: 0.0, 7: 0.0, 30: 0.0, 90: 0.0}
            total_daily_isk = 0.0
            for tid in sector_items.get(skey, []):
                pts = hist_map.get(tid)
                if not pts:
                    continue
                d_isk = turn_30_map.get(tid, 0.0) / 30.0
                total_daily_isk += d_isk
                weight = d_isk if d_isk > 0 else 1.0
                dp_map = {d: p for d, p, _ in pts}
                c1 = round((pts[-1][1] / pts[-2][1] - 1.0) * 100.0, 2) if (len(pts) >= 2 and pts[-2][1] > 0) else None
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
                    "name": str(sec["name"]),
                    "is_global_plex": skey == "plex_sp",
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
        return {"region_id": region_id, "updated_date": anchor.isoformat(), "sectors": sectors_out}


def test_macro_sector_matrix_sql_pushdown_matches_python_reference(tmp_path: Path, monkeypatch) -> None:
    """SQLite CTE 下推的宏观板块矩阵须与纯 Python 参考实现逐字段完全一致。"""
    mkt_path = tmp_path / "mkt.db"
    ref_path = tmp_path / "ref.db"
    with sqlite3.connect(str(ref_path)) as conn:
        conn.execute(
            "CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT, group_id INTEGER, category_id INTEGER)"
        )
        conn.executemany(
            "INSERT INTO item VALUES (?, ?, ?, ?, ?)",
            [
                (PLEX_TYPE_ID, "伊甸币", "PLEX", 1875, 17),
                (34, "三钛合金", "Tritanium", 18, 4),
                (35, "类晶体胶矿", "Pyerite", 18, 4),
                (36, "类银超金属", "Mexallon", 18, 4),
                (37, "同位聚合体", "Isogen", 18, 4),
            ],
        )
    anchor = date(2026, 6, 1)
    with sqlite3.connect(str(mkt_path)) as conn:
        conn.execute(
            "CREATE TABLE price_history (type_id INTEGER, region_id INTEGER, date TEXT, average REAL, volume INTEGER, PRIMARY KEY (type_id, region_id, date))"
        )
        rows = []
        # 34: 完整 180 天双窗均价数据
        for i in range(180):
            d = (anchor - timedelta(days=i)).isoformat()
            rows.append((34, JITA_RID, d, 5.0 + (i % 7) * 0.13 + i * 0.005, 1000 + i * 10))
        # 35: 仅近 4 天数据（触发 7d 兜底首尾、30d/90d 兜底）
        for i, p in enumerate((12.5, 11.0, 10.5, 10.0)):
            rows.append((35, JITA_RID, (anchor - timedelta(days=i)).isoformat(), p, 500))
        # 36: 单点且 volume=0（chg 全 None，weight=1.0 路径）
        rows.append((36, JITA_RID, anchor.isoformat(), 42.0, 0))
        # 37: 同日两行带时间后缀（验证 rn_last/rn_day 与 Python dict 覆盖等价）
        rows.append((37, JITA_RID, f"{anchor.isoformat()}T08:00:00", 100.0, 10))
        rows.append((37, JITA_RID, f"{anchor.isoformat()}T20:00:00", 120.0, 20))
        rows.append((37, JITA_RID, (anchor - timedelta(days=5)).isoformat(), 80.0, 5))
        # PLEX 跨区兜底
        for i in range(40):
            d = (anchor - timedelta(days=i)).isoformat()
            rows.append((PLEX_TYPE_ID, PLEX_REGION_ID, d, 5_000_000.0 + i * 12_345.0, 200))
        conn.executemany("INSERT INTO price_history VALUES (?, ?, ?, ?, ?)", rows)

    db = _PairDb(mkt_path, ref_path)
    monkeypatch.setattr(market_macro_alerts, "_get_cached_accelerator_types", lambda _conn: [])
    actual = market_macro_alerts.get_macro_sector_matrix(JITA_RID, _db=db)
    expected = _python_reference_matrix(db, JITA_RID)
    assert actual == expected
