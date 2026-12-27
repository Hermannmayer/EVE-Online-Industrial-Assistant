"""F15 回归：EVE Ref 归档 URL、空解析不写归档元数据、UTC 日期窗口与异动榜锚定本地最新日期。"""

import bz2
from datetime import UTC, date, datetime, timedelta

import pytest

from services.importers import everef_history, getprices
from services.market.market_movers_service import get_filtered_movers, get_movers
from services.market.price_history import PRICE_HISTORY_DDL

pytestmark = pytest.mark.fast

REGION = 10000002


def _archive(rows: str) -> bytes:
    header = "date,region_id,type_id,average,highest,lowest,order_count,volume\n"
    return bz2.compress((header + rows).encode("utf-8"))


def test_everef_archive_urls_agree_without_extra_date_segment():
    day = "2026-01-02"
    expected = "https://data.everef.net/market-history/2026/market-history-2026-01-02.csv.bz2"
    assert getprices.EVEREF_HISTORY_URL.format(year=day[:4], date=day) == expected
    assert everef_history.EVEREF_HISTORY_URL.format(year=day[:4], date_str=day) == expected


def test_sync_everef_history_retries_day_when_no_rows_parsed(temp_db, monkeypatch):
    calls: list[str] = []

    def fake_download(url, **_kwargs):
        calls.append(url)
        return _archive("2026-01-02,10000001,34,5,6,4,10,100\n")

    monkeypatch.setattr(everef_history, "_download_archive", fake_download)
    first = everef_history.sync_everef_history(region_ids=[REGION], days=1, _db=temp_db)
    second = everef_history.sync_everef_history(region_ids=[REGION], days=1, _db=temp_db)
    assert first["rows_written"] == second["rows_written"] == 0
    assert len(calls) == 2
    with temp_db.connect("mkt") as conn:
        assert conn.execute("SELECT COUNT(*) FROM history_archive_meta").fetchone()[0] == 0


def test_sync_everef_history_records_meta_for_imported_day(temp_db, monkeypatch):
    day = datetime.now(UTC).date().isoformat()
    monkeypatch.setattr(
        everef_history,
        "_download_archive",
        lambda url, **_kwargs: _archive(f"{day},{REGION},34,5,6,4,10,100\n"),
    )
    result = everef_history.sync_everef_history(region_ids=[REGION], days=1, _db=temp_db)
    assert result["rows_written"] == 1
    with temp_db.connect("mkt") as conn:
        assert conn.execute("SELECT COUNT(*) FROM history_archive_meta").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM price_history WHERE date = ?", (day,)).fetchone()[0] == 1


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2001, 1, 2, 23, 0, tzinfo=UTC)


def test_sync_everef_history_windows_on_utc_date(temp_db, monkeypatch):
    monkeypatch.setattr(everef_history, "datetime", _FixedDatetime)
    urls: list[str] = []

    def fake_download(url, **_kwargs):
        urls.append(url)
        return None

    monkeypatch.setattr(everef_history, "_download_archive", fake_download)
    everef_history.sync_everef_history(region_ids=[REGION], days=1, _db=temp_db)
    assert urls == ["https://data.everef.net/market-history/2001/market-history-2001-01-02.csv.bz2"]


def test_movers_anchor_on_latest_history_date(temp_db):
    anchor = date(2020, 1, 6)
    with temp_db.connect("mkt") as conn:
        conn.execute(PRICE_HISTORY_DDL)
        for offset in range(6):
            day = (anchor - timedelta(days=offset)).isoformat()
            avg = 12.0 if offset < 3 else 10.0
            conn.execute(
                "INSERT INTO price_history (type_id, region_id, date, average, highest, lowest, "
                "volume, order_count, fetched_at) VALUES (2001, ?, ?, ?, ?, ?, 100, 1, '2020-01-06T00:00:00+00:00')",
                (REGION, day, avg, avg, avg),
            )
    rows = get_movers(days=3, limit=10, _db=temp_db)
    assert [r["typeId"] for r in rows] == [2001]
    assert rows[0]["chg"] == pytest.approx(20.0)
    filtered = get_filtered_movers(days=3, min_daily_isk=0.0, limit=10, _db=temp_db)
    assert [r["type_id"] for r in filtered["gainers"]] == [2001]
