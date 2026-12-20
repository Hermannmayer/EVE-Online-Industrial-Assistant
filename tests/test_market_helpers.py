"""市场浏览器筛选、大盘区间统计、价格刷新落库与候选搜索测试。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from domain.eve_tick import next_undercut_price, round_eve_price, undercut_net_margin
from services import market_browser_service as mbs
from services import price_refresh_service as prs
from services.ui_data_service import query_suggest_items

JITA = 10000002
GROUP_ID = 19


# ── 辅助函数与夹具 ──


@pytest.fixture
def svc(temp_db, monkeypatch):
    """把市场浏览服务的 `get_container` 指向临时库管理器。"""
    stub = type("C", (), {"db": temp_db})()
    monkeypatch.setattr(mbs, "get_container", lambda: stub)
    return temp_db


def _seed_market_browser(db) -> set[int]:
    items = [(8000 + i, f"a{i}", f"NonMfg{i}", 1.0, GROUP_ID) for i in range(1, 6)]
    items += [(9000 + i, f"z{i}", f"Mfg{i}", 1.0, GROUP_ID) for i in range(1, 4)]
    with db.connect("ref") as conn:
        conn.executemany(
            "INSERT INTO item (type_id, zh_name, en_name, volume, market_group_id) VALUES (?,?,?,?,?)",
            items,
        )
    with db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (5001, 'manufacturing', 9001, 1)")
        conn.execute("INSERT INTO blueprint_products VALUES (5002, 'manufacturing', 9002, 1)")
        conn.execute("INSERT INTO blueprint_products VALUES (5003, 'reaction', 9003, 1)")
        return {r[0] for r in conn.execute("SELECT DISTINCT product_type_id FROM blueprint_products")}


def _raw_series() -> list[dict]:
    dates = ("2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09", "2026-03-10")

    def line(key: str, label: str, values: tuple[float, ...]) -> dict:
        return {
            "key": key,
            "label": label,
            "points": [{"date": day, "value": value} for day, value in zip(dates, values, strict=True)],
        }

    return [
        line("mpi", "矿物指数 (MPI)", (100.0, 110.0, 120.0, 90.0, 105.0)),
        line("pppi", "初级投入品 (PPPI)", (100.0, 110.0, 120.0, 130.0, 140.0)),
        {
            "key": "sppi",
            "label": "次级投入品 (SPPI)",
            "points": [{"date": dates[0], "value": 7.0}],
        },
        line("cpi", "消费品 (CPI)", (0.0, 100.0, 110.0, 120.0, 130.0)),
    ]


def _new_bridge(monkeypatch):
    import ui_qml.bridge.market_pulse_bridge as mpb

    monkeypatch.setattr(mpb, "_index_service", lambda: SimpleNamespace(JITA_RID=JITA))
    monkeypatch.setattr(mpb, "_load_cached_payload", lambda region_id: {})
    monkeypatch.setattr(mpb, "_read_settings", lambda: {})
    return mpb.MarketPulseBridge(None)


@pytest.fixture
def bridge(monkeypatch):
    pulse = _new_bridge(monkeypatch)
    pulse._apply_indices([], _raw_series())
    return pulse


def _make_price_db(tmp_path, monkeypatch) -> str:
    path = tmp_path / "market.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "adjusted_price REAL DEFAULT 0, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(prs, "MKT_DB", str(path))
    return str(path)


def _write_prices(path: str, rows: list[tuple]) -> None:
    conn = sqlite3.connect(path)
    conn.executemany("INSERT INTO market_prices VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def _read_prices(path: str) -> dict[int, tuple]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "SELECT type_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time "
            "FROM market_prices"
        ).fetchall()
    finally:
        conn.close()
    return {r[0]: r for r in rows}


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _build_suggest_items(db_manager) -> None:
    with db_manager.connect("ref") as conn:
        conn.execute(
            "CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT,"
            " en_group_name TEXT, zh_group_name TEXT, volume REAL, group_id INTEGER, category_id INTEGER)"
        )
        conn.executemany(
            "INSERT INTO item VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (17715, "毒蜥级", "Gila", "Gila 级舰船", "毒蜥级舰船", 101000.0, 10, 6),
                (17716, "毒蜥级蓝图", "Gila Blueprint", "蓝图", "蓝图", 0.01, 20, 9),
                (17922, "警惕级", "Vigilant", "Gila 级舰船", "毒蜥级舰船", 118000.0, 10, 6),
                (17923, "某某的毒蜥级", "Someone's Gila", "Gila 级舰船", "毒蜥级舰船", 1.0, 11, 6),
                (43624, "♦ 毒蜥级", "♦ Gila", "♦ 巡洋舰", "♦ 巡洋舰", 101000.0, 1813, 11),
                (46056, "♦ 毒蜥级", "♦ Gila", "♦ 巡洋舰", "♦ 巡洋舰", 101000.0, 1813, 11),
            ],
        )


def _names(rows: list) -> set[str]:
    return {str(r[1] or r[2]) for r in rows}


def _zhs(rows: list) -> set[str]:
    return {str(r[2] or r[1]) for r in rows}


# ════════════════════════════════════════════════════════════════
#  1. 市场浏览器可制造筛选下推（services/market_browser_service.py）
# ════════════════════════════════════════════════════════════════


def test_manufacturable_only_does_not_let_limit_drop_products(svc, monkeypatch):
    products = _seed_market_browser(svc)
    monkeypatch.setattr(mbs, "_LIMIT", " ORDER BY i.zh_name LIMIT 4")

    truncated = mbs.fetch_items([GROUP_ID], JITA)
    assert [r["z"] for r in truncated] == ["a1", "a2", "a3", "a4"]
    assert {r["id"] for r in truncated} & products == set(), "截断后客户端过滤一个可制造物品都不剩"

    rows = mbs.fetch_items([GROUP_ID], JITA, True)
    assert [r["z"] for r in rows] == ["z1", "z2", "z3"]
    assert {r["id"] for r in rows} <= products


# ════════════════════════════════════════════════════════════════
#  2. 市场大盘区间统计（MarketPulseBridge.rangeStats）
# ════════════════════════════════════════════════════════════════


def test_range_stats_normal_window(bridge):
    stats = bridge.rangeStats(1, 3)

    assert stats["ok"] is True
    assert (stats["fromDate"], stats["toDate"], stats["days"]) == ("2026-03-05", "2026-03-09", 3)
    assert [row["key"] for row in stats["rows"]] == ["mpi", "pppi", "sppi", "cpi"]

    mpi = stats["rows"][0]
    assert (mpi["label"], mpi["token"]) == ("矿物指数 (MPI)", "PRIMARY")
    assert (mpi["chgText"], mpi["chgToken"]) == ("-18.18%", "ACCENT_RED")
    assert (mpi["highText"], mpi["lowText"], mpi["rangeText"]) == ("120.00", "90.00", "33.33%")

    pppi = stats["rows"][1]
    assert (pppi["chgText"], pppi["chgToken"]) == ("+18.18%", "ACCENT_GREEN")
    assert (pppi["highText"], pppi["lowText"], pppi["rangeText"]) == ("130.00", "110.00", "18.18%")

    sppi = stats["rows"][2]
    assert (sppi["chgText"], sppi["chgToken"]) == ("—", "TEXT_SECONDARY")
    assert (sppi["highText"], sppi["lowText"], sppi["rangeText"]) == ("—", "—", "—")


def test_range_stats_single_point_and_zero_base_windows(bridge):
    single = bridge.rangeStats(2, 2)
    assert single["ok"] is True and single["days"] == 1
    assert (single["fromDate"], single["toDate"]) == ("2026-03-06", "2026-03-06")
    mpi = single["rows"][0]
    assert (mpi["chgText"], mpi["chgToken"]) == ("—", "TEXT_SECONDARY")
    assert (mpi["highText"], mpi["lowText"], mpi["rangeText"]) == ("120.00", "120.00", "0.00%")

    zero_base = bridge.rangeStats(0, 1)["rows"][3]
    assert (zero_base["chgText"], zero_base["chgToken"]) == ("—", "TEXT_SECONDARY")
    assert (zero_base["highText"], zero_base["lowText"], zero_base["rangeText"]) == ("100.00", "0.00", "—")


@pytest.mark.parametrize(
    ("from_index", "to_index", "expected_dates", "expected_days"),
    [
        (4, 1, ("2026-03-05", "2026-03-10"), 4),
        (99, -5, ("2026-03-04", "2026-03-10"), 5),
        (0, 99, ("2026-03-04", "2026-03-10"), 5),
        (-9, -3, ("2026-03-04", "2026-03-04"), 1),
    ],
)
def test_range_stats_clamps_out_of_range_indices(bridge, from_index, to_index, expected_dates, expected_days):
    stats = bridge.rangeStats(from_index, to_index)

    assert stats["ok"] is True
    assert (stats["fromDate"], stats["toDate"]) == expected_dates
    assert stats["days"] == expected_days


def test_range_stats_without_series_is_not_ok(monkeypatch):
    assert _new_bridge(monkeypatch).rangeStats(0, 3) == {"ok": False, "rows": []}


def test_range_stats_uses_raw_points_not_ma7(bridge):
    raw = bridge.rangeStats(1, 3)
    bridge.setShowMa7(True)
    assert bridge.rangeStats(1, 3) == raw


# ════════════════════════════════════════════════════════════════
#  3. 价格刷新与落库（services/price_refresh_service.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_check_stale_judges_missing_fresh_expired_and_malformed(tmp_path, monkeypatch):
    path = _make_price_db(tmp_path, monkeypatch)
    now = datetime.now(UTC)
    _write_prices(
        path,
        [
            (1, JITA, 1.0, 2.0, 0.0, 1, 1, _fmt_time(now)),
            (2, JITA, 1.0, 2.0, 0.0, 1, 1, _fmt_time(now - timedelta(seconds=prs.CACHE_TTL_SECONDS + 60))),
            (3, 10000043, 1.0, 2.0, 0.0, 1, 1, _fmt_time(now)),
            (4, JITA, 1.0, 2.0, 0.0, 1, 1, "not-a-date"),
        ],
    )
    assert await prs.check_stale_type_ids(set()) == set()
    assert await prs.check_stale_type_ids({1, 2, 3, 4, 5}) == {2, 3, 4, 5}


@pytest.mark.asyncio
async def test_save_inserts_missing_and_updates_existing_keeping_adjusted(tmp_path, monkeypatch):
    path = _make_price_db(tmp_path, monkeypatch)
    _write_prices(path, [(7, JITA, 1.0, 2.0, 3.5, 1, 1, "2026-01-01 00:00:00")])
    written = await prs.save_refreshed_prices(
        {
            6: {"buy_price": 1.0, "sell_price": 2.0, "buy_volume": 3, "sell_volume": 4},
            7: {"buy_price": 10.0, "sell_price": 20.0, "buy_volume": 5, "sell_volume": 6},
        }
    )
    assert written == 2
    rows = _read_prices(path)
    assert rows[6][1:3] == (1.0, 2.0) and rows[6][3] == 0.0 and rows[6][4:6] == (3, 4) and rows[6][6]
    assert rows[7][1:3] == (10.0, 20.0) and rows[7][4:6] == (5, 6)
    assert rows[7][3] == 3.5, "adjusted_price 不在刷新范围，必须保留原值"
    assert rows[7][6] != "2026-01-01 00:00:00"


# ════════════════════════════════════════════════════════════════
#  4. 候选搜索（services/ui_data_service.query_suggest_items）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
class TestQuerySuggestItems:
    def test_matches_name_prefix_only(self, db_manager):
        _build_suggest_items(db_manager)
        assert _names(query_suggest_items("gila", db=db_manager)) == {"Gila", "Gila Blueprint"}

    def test_does_not_expand_to_the_whole_group(self, db_manager):
        _build_suggest_items(db_manager)
        assert "Vigilant" not in _names(query_suggest_items("gila", db=db_manager))

    def test_type_id_is_exact(self, db_manager):
        _build_suggest_items(db_manager)
        assert _names(query_suggest_items("17715", db=db_manager)) == {"Gila"}

    def test_chinese_query_matches_chinese_name_prefix(self, db_manager):
        _build_suggest_items(db_manager)
        assert _zhs(query_suggest_items("毒蜥级", db=db_manager)) == {"毒蜥级", "毒蜥级蓝图"}

    def test_junk_category_is_excluded(self, db_manager):
        _build_suggest_items(db_manager)
        assert [r for r in query_suggest_items("毒蜥级", db=db_manager) if "♦" in str(r[1] or "")] == []
        assert query_suggest_items("♦", db=db_manager) == []
        assert "Gila" in _names(query_suggest_items("毒蜥级", db=db_manager))

    def test_is_not_truncated(self, db_manager):
        _build_suggest_items(db_manager)
        with db_manager.connect("ref") as conn:
            conn.executemany(
                "INSERT INTO item VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(90000 + i, f"测试物{i}", f"TestItem{i}", "组", "组", 1.0, 99, 7) for i in range(25)],
            )
        assert len(query_suggest_items("测试物", db=db_manager)) == 25, "25 条前缀匹配必须全部返回（原先截成 10）"


# ── Merged from test_phase3_features.py (EVE tick & undercut) ──

def test_round_eve_price() -> None:
    assert round_eve_price(0.0) == 0.0
    assert round_eve_price(-12.3) == 0.0
    assert round_eve_price(float("nan")) == 0.0
    assert round_eve_price(123456.0) == 123500.0
    assert round_eve_price(999.94) == 999.9
    assert round_eve_price(999.96) == 1000.0
    assert round_eve_price(100.04) == 100.0


def test_next_undercut_price_sell_and_buy_boundaries() -> None:
    assert next_undercut_price(1000.0, side="sell") == 999.9
    assert next_undercut_price(999.9, side="sell") == 999.8
    assert next_undercut_price(100.0, side="sell") == 99.99
    assert next_undercut_price(1001.0, side="sell") == 1000.0

    assert next_undercut_price(999.9, side="buy") == 1000.0
    assert next_undercut_price(99.99, side="buy") == 100.0
    assert next_undercut_price(1000.0, side="buy") == 1001.0
    assert next_undercut_price(0.0, side="sell") == 0.0

    with pytest.raises(ValueError):
        next_undercut_price(100.0, side="invalid")


def test_undercut_net_margin() -> None:
    margin = undercut_net_margin(
        1000.0,
        800.0,
        broker_rate=0.03,
        sales_tax_rate=0.02,
    )
    assert margin == pytest.approx((1000.0 * 0.95 - 800.0) / 1000.0)
    assert undercut_net_margin(0.0, 100.0) == 0.0
