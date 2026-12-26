"""DuckDB + Parquet 历史行情引擎与 SQLite 等价性回归测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from services.storage import history_parquet_store as hps


def _seed_sqlite_history(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE price_history (
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                average REAL NOT NULL,
                highest REAL NOT NULL DEFAULT 0,
                lowest REAL NOT NULL DEFAULT 0,
                volume INTEGER NOT NULL DEFAULT 0,
                order_count INTEGER NOT NULL DEFAULT 0,
                fetched_at TEXT NOT NULL,
                etag TEXT,
                PRIMARY KEY (type_id, region_id, date)
            )
            """
        )
        rows = []
        # 构造跨月、双星域、双物品共 20 天数据
        dates = [f"2026-08-{d:02d}" for d in range(22, 32)] + [f"2026-09-{d:02d}" for d in range(1, 11)]
        for i, dt in enumerate(dates):
            rows.append(
                (
                    34,
                    10000002,
                    dt,
                    4.0 + i * 0.1,
                    4.5 + i * 0.1,
                    3.8 + i * 0.1,
                    1000 + i * 50,
                    10 + i,
                    "2026-09-10T00:00:00+00:00",
                    None,
                )
            )
            rows.append(
                (
                    35,
                    10000002,
                    dt,
                    10.0 + i * 0.2,
                    10.5 + i * 0.2,
                    9.5 + i * 0.2,
                    500 + i * 20,
                    5 + i,
                    "2026-09-10T00:00:00+00:00",
                    None,
                )
            )
            rows.append((34, 10000043, dt, 5.0 + i * 0.05, 5.2, 4.8, 300, 3, "2026-09-10T00:00:00+00:00", None))
        conn.executemany("INSERT INTO price_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()


def test_export_and_query_equivalence(tmp_path: Path) -> None:
    mkt_db = tmp_path / "market.db"
    pq_dir = tmp_path / "price_history_parquet"
    _seed_sqlite_history(mkt_db)

    stats = hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)
    assert stats["rows"] == 60
    assert stats["partitions"] == 2
    assert stats["parquet_bytes"] > 0
    assert hps.has_parquet_history(pq_dir) is True
    assert hps.query_latest_history_date(10000002, parquet_dir=pq_dir) == "2026-09-10"

    # 与 SQLite 原始查询逐字段等价
    conn = sqlite3.connect(str(mkt_db))
    try:
        sql_rows = conn.execute(
            "SELECT date, average, highest, lowest, volume, order_count "
            "FROM price_history WHERE type_id = 34 AND region_id = 10000002 ORDER BY date ASC"
        ).fetchall()
    finally:
        conn.close()
    pq_rows = hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert len(pq_rows) == len(sql_rows)
    for got, exp in zip(pq_rows, sql_rows, strict=True):
        assert got["date"] == exp[0]
        assert got["average"] == pytest.approx(exp[1])
        assert got["highest"] == pytest.approx(exp[2])
        assert got["lowest"] == pytest.approx(exp[3])
        assert got["volume"] == exp[4]
        assert got["order_count"] == exp[5]


def test_window_index_and_rolling_metrics(tmp_path: Path) -> None:
    mkt_db = tmp_path / "market.db"
    pq_dir = tmp_path / "price_history_parquet"
    _seed_sqlite_history(mkt_db)
    hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)

    idx = hps.query_daily_weighted_index([34, 35], 10000002, ma_window=7, parquet_dir=pq_dir)
    assert len(idx) == 20
    # 首日手工验算：(4.0*1000 + 10.0*500) / 1500 = 6.0
    assert idx[0]["weighted_avg"] == pytest.approx(6.0)
    assert idx[0]["item_count"] == 2
    assert idx[0]["total_volume"] == 1500
    assert idx[6]["ma"] == pytest.approx(sum(r["weighted_avg"] for r in idx[:7]) / 7.0)

    metrics = hps.query_rolling_item_metrics([34, 35], 10000002, days=30, parquet_dir=pq_dir)
    assert set(metrics.keys()) == {34, 35}
    m34 = metrics[34]
    assert m34["latest_date"] == "2026-09-10"
    assert m34["latest_price"] == pytest.approx(5.9)
    # 第 7 天（rn=7）对应 i=13 => 4.0 + 1.3 = 5.3
    assert m34["change_7d_pct"] == pytest.approx((5.9 - 5.3) / 5.3 * 100.0)


def test_append_history_rows_deduplicates(tmp_path: Path) -> None:
    mkt_db = tmp_path / "market.db"
    pq_dir = tmp_path / "price_history_parquet"
    _seed_sqlite_history(mkt_db)
    hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)

    hps.append_history_rows(
        [
            {
                "type_id": 34,
                "region_id": 10000002,
                "date": "2026-09-10",
                "average": 99.5,
                "highest": 100.0,
                "lowest": 99.0,
                "volume": 777,
                "order_count": 7,
                "fetched_at": "2026-09-11T00:00:00+00:00",
                "etag": "v2",
            },
            {
                "type_id": 34,
                "region_id": 10000002,
                "date": "2026-09-11",
                "average": 101.0,
                "highest": 102.0,
                "lowest": 100.0,
                "volume": 888,
                "order_count": 8,
                "fetched_at": "2026-09-11T00:00:00+00:00",
                "etag": "v2",
            },
        ],
        parquet_dir=pq_dir,
    )
    rows = hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert len(rows) == 21
    by_date = {r["date"]: r for r in rows}
    assert by_date["2026-09-10"]["average"] == pytest.approx(99.5)
    assert by_date["2026-09-11"]["average"] == pytest.approx(101.0)
