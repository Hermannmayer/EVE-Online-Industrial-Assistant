"""F16 存储加固回归：Parquet SQL 路径转义、替换前释放 DuckDB 句柄与买价估值区分。"""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

import pytest

from services.storage import history_parquet_store as hps


def _seed_history(db_path: Path) -> None:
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
        conn.executemany(
            "INSERT INTO price_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (34, 10000002, "2026-09-08", 4.0, 4.5, 3.8, 1000, 10, "2026-09-10T00:00:00+00:00", None),
                (34, 10000002, "2026-09-09", 4.1, 4.6, 3.9, 1050, 11, "2026-09-10T00:00:00+00:00", None),
                (34, 10000002, "2026-09-10", 4.2, 4.7, 4.0, 1100, 12, "2026-09-10T00:00:00+00:00", None),
            ],
        )
        conn.commit()
    finally:
        conn.close()


def _install_event_spies(monkeypatch, events: list[tuple[str, object]], *, watch_unlink: bool = False) -> None:
    orig_release = hps.release_idle_duckdb
    orig_replace = os.replace
    orig_unlink = Path.unlink

    def _release(*, force: bool = False) -> None:
        events.append(("release", force))
        orig_release(force=force)

    def _replace(src, dst):
        events.append(("replace", Path(src).suffix))
        return orig_replace(src, dst)

    monkeypatch.setattr(hps, "release_idle_duckdb", _release)
    monkeypatch.setattr(os, "replace", _replace)
    if watch_unlink:

        def _unlink(self, *args, **kwargs):
            if self.suffix == ".parquet":
                events.append(("unlink", self.name))
            return orig_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", _unlink)


def test_sql_quote_path_doubles_single_quotes() -> None:
    assert hps._sql_quote_path(Path("dir/it's/o'brien.parquet")) == "dir/it''s/o''brien.parquet"
    assert hps._parquet_glob(Path("a'b")) == "a''b/year_month=*/*.parquet"


def test_export_append_and_query_with_single_quote_in_path(tmp_path: Path) -> None:
    base = tmp_path / "it's storage"
    base.mkdir()
    mkt_db = base / "market's.db"
    pq_dir = base / "pa'rquet"
    _seed_history(mkt_db)

    stats = hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)
    assert stats["rows"] == 3
    assert stats["partitions"] == 1

    rows = hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert [r["date"] for r in rows] == ["2026-09-08", "2026-09-09", "2026-09-10"]
    assert hps.query_latest_history_date(10000002, parquet_dir=pq_dir) == "2026-09-10"
    assert len(hps.query_daily_weighted_index([34], 10000002, parquet_dir=pq_dir)) == 3
    assert set(hps.query_rolling_item_metrics([34], 10000002, parquet_dir=pq_dir)) == {34}

    written = hps.append_history_rows(
        [
            {
                "type_id": 34,
                "region_id": 10000002,
                "date": "2026-09-11",
                "average": 5.0,
                "highest": 5.5,
                "lowest": 4.5,
                "volume": 1200,
                "order_count": 13,
                "fetched_at": "2026-09-12T00:00:00+00:00",
                "etag": "v2",
            }
        ],
        parquet_dir=pq_dir,
    )
    assert written == 1
    rows = hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert len(rows) == 4
    assert rows[-1]["date"] == "2026-09-11"
    assert rows[-1]["average"] == pytest.approx(5.0)


def test_export_releases_shared_duckdb_before_replace(tmp_path: Path, monkeypatch) -> None:
    mkt_db = tmp_path / "market.db"
    pq_dir = tmp_path / "price_history_parquet"
    _seed_history(mkt_db)
    hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)
    hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert hps._SHARED_READ_CON is not None

    events: list[tuple[str, object]] = []
    _install_event_spies(monkeypatch, events)

    stats = hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)
    assert stats["rows"] == 3
    kinds = [kind for kind, _ in events]
    assert events[0] == ("release", True)
    assert kinds.index("release") < kinds.index("replace")
    assert hps._SHARED_READ_CON is None


def test_append_releases_shared_duckdb_before_replace_and_unlink(tmp_path: Path, monkeypatch) -> None:
    mkt_db = tmp_path / "market.db"
    pq_dir = tmp_path / "price_history_parquet"
    _seed_history(mkt_db)
    hps.export_sqlite_history_to_parquet(mkt_db, pq_dir)
    hps.query_item_history(34, 10000002, parquet_dir=pq_dir)
    assert hps._SHARED_READ_CON is not None

    part_dir = pq_dir / "year_month=2026-09"
    shutil.copyfile(part_dir / "data_0.parquet", part_dir / "data_1.parquet")

    events: list[tuple[str, object]] = []
    _install_event_spies(monkeypatch, events, watch_unlink=True)

    written = hps.append_history_rows(
        [
            {
                "type_id": 34,
                "region_id": 10000002,
                "date": "2026-09-11",
                "average": 5.0,
                "highest": 5.5,
                "lowest": 4.5,
                "volume": 1200,
                "order_count": 13,
                "fetched_at": "2026-09-12T00:00:00+00:00",
                "etag": "v2",
            }
        ],
        parquet_dir=pq_dir,
    )
    assert written == 1
    kinds = [kind for kind, _ in events]
    assert events[0] == ("release", True)
    assert kinds.index("release") < kinds.index("replace")
    assert "unlink" in kinds, "陈旧分区文件应被删除"
    assert kinds.index("release") < kinds.index("unlink")
    assert hps._SHARED_READ_CON is None
    assert len(hps.query_item_history(34, 10000002, parquet_dir=pq_dir)) == 4


@pytest.fixture
def inventory_db(temp_db, monkeypatch):
    import services.storage.inventory_manager as im

    monkeypatch.setattr(im, "_default_db", lambda: temp_db)
    im.init_db()
    return temp_db


def _seed_inventory_market(temp_db) -> None:
    with temp_db.connect("mkt") as conn:
        conn.execute("DELETE FROM market_prices")
        conn.executemany(
            "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price, "
            "buy_volume, sell_volume, fetch_time) VALUES (?, ?, ?, ?, 0, ?, ?, '2026-10-10 00:00:00')",
            [
                (1001, 10000002, 12.0, 68_000_000.0, 2_034_545, 4),
                (1002, 10000002, 8.0, 9.0, 0, 4_000_000),
                (2001, 10000002, 0.0, 0.0, 0, 0),
            ],
        )


def _seed_inventory_items(inventory_db) -> int:
    import services.storage.inventory_manager as im

    hid = im.create_hangar("F16 估值回归仓")
    im.add_item(hid, 1001, 106)
    im.add_item(hid, 1002, 10)
    im.add_item(hid, 2001, 5)
    return hid


def test_get_total_value_buy_counts_high_liquidity_buy_orders(inventory_db) -> None:
    import services.storage.inventory_manager as im

    _seed_inventory_market(inventory_db)
    hid = _seed_inventory_items(inventory_db)

    got = im.get_total_value(hid, price_type="buy", discount=10)
    assert got["items_with_price"] == 2, "有买价的行数：1001、1002；2001 无买价不计"
    assert got["market_total"] == 1272.0, "106 × 12：卖侧仅 4 件挂单也必须按买盘计入"
    assert got["discounted_total"] == 1144.8
    assert got["unreliable_total"] == 80.0, "10 × 8：买盘量 0 的买价不可信"
    assert got["unreliable_count"] == 1


def test_get_total_value_sell_still_uses_sell_price_reliable(inventory_db) -> None:
    import services.storage.inventory_manager as im

    _seed_inventory_market(inventory_db)
    hid = _seed_inventory_items(inventory_db)

    got = im.get_total_value(hid, price_type="sell")
    assert got["items_with_price"] == 2
    assert got["market_total"] == 90.0, "10 × 9：卖侧量充足的 1002 照常计入"
    assert got["unreliable_total"] == 7_208_000_000.0, "106 × 68,000,000：离群卖单价不进合计"
    assert got["unreliable_count"] == 1


def test_get_total_value_buy_never_calls_sell_price_reliable(inventory_db, monkeypatch) -> None:
    import services.storage.inventory_manager as im

    _seed_inventory_market(inventory_db)
    hid = _seed_inventory_items(inventory_db)

    def _boom(_row):
        raise AssertionError("buy 估值不应调用以 sell_volume 为准的 sell_price_reliable")

    import services.storage.inventory_queries as iq

    monkeypatch.setattr(iq, "_sell_price_reliable", _boom)
    assert im.get_total_value(hid, price_type="buy")["market_total"] == 1272.0
    with pytest.raises(AssertionError):
        im.get_total_value(hid, price_type="sell")
