"""合同、价格、历史行情采集与价格刷新服务测试。"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.importers import getcontracts, getprices, getprices_constants
from services.importers.getcontracts import (
    CONTRACT_TYPE_MAP,
    _fetch_issuer_names_async,
    list_contracts_needing_items,
    save_contract_list,
    save_items_batch,
)
from services.importers.getcontracts import init_db as init_contracts_db
from services.market import price_refresh_service as prs
from services.market.price_history import NOT_MODIFIED

_MOCK_CONTRACT = {
    "contract_id": 100001,
    "type": "item_exchange",
    "title": "Test",
    "price": 5000000.0,
    "reward": 0.0,
    "collateral": 1000000.0,
    "volume": 5000.0,
    "days_to_complete": 7,
    "issuer_id": 90000001,
    "issuer_corporation_id": 98000001,
    "date_issued": "2026-06-01T12:00:00Z",
    "date_expired": "2026-07-01T12:00:00Z",
    "start_location_id": 60003760,
    "end_location_id": 60008494,
    "for_corporation": False,
}
_MOCK_ITEM = {
    "record_id": 1,
    "item_id": 1234567890,
    "type_id": 2001,
    "quantity": 100,
    "is_blueprint_copy": False,
    "is_included": True,
    "material_efficiency": 0,
    "time_efficiency": 0,
    "runs": 1,
}

_REGION = 10000002
_PLEX = getprices.PLEX_TYPE_ID
_HIST_CANDIDATES = [1, 2, 3, 4, 5, 6, _PLEX]
_GOOD_ENTRY = [{"date": "2026-09-30", "average": 5.5, "highest": 6.0, "lowest": 5.0, "volume": 120, "order_count": 8}]


@pytest.fixture
def market_db_path(tmp_path, monkeypatch) -> str:
    """提供隔离的 market.db 路径并绑定 getprices 常量。"""
    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    monkeypatch.setattr(getprices_constants, "DATABASE_PATH", db_path)
    return db_path


class TestContractsAndPrices:
    @pytest.mark.asyncio
    async def test_contracts_schema_rebuild_relist_and_runs(self, tmp_path):
        db_path = str(tmp_path / "market_c.db")
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE public_contracts (contract_id INTEGER PRIMARY KEY, region_id INTEGER, type TEXT, status TEXT NOT NULL, days_completed INTEGER, fetch_time TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO public_contracts VALUES (1, 10000002, 'item_exchange', '', 0, 'old')")
        conn.commit()
        conn.close()

        with patch("services.importers.getcontracts.DATABASE_PATH", db_path):
            await init_contracts_db()
            conn = sqlite3.connect(db_path)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(public_contracts)")}
            assert "buyout" in cols and "status" not in cols
            assert conn.execute("SELECT COUNT(*) FROM public_contracts").fetchone()[0] == 0
            conn.close()

            keep = {**_MOCK_CONTRACT, "contract_id": 1}
            gone = {**_MOCK_CONTRACT, "contract_id": 2, "type": "auction", "buyout": 9e9, "price": 9e9}
            courier = {**_MOCK_CONTRACT, "contract_id": 3, "type": "courier"}
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T1")
            await save_items_batch({1: [{**_MOCK_ITEM, "is_blueprint_copy": True, "runs": 42}]}, "T1-items")
            assert await save_contract_list(10000002, [], complete=False, fetch_time="T2") == 0
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T2")

            assert list_contracts_needing_items(10000002, "item_exchange", limit=10) == []
            assert list_contracts_needing_items(10000002, "auction", limit=10) == [2]
            assert list_contracts_needing_items(10000002, "courier", limit=10) == []

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT items_fetched_at FROM public_contracts WHERE contract_id=1").fetchone() == (
            "T1-items",
        )
        assert conn.execute("SELECT runs, item_id FROM contract_items WHERE contract_id=1").fetchone() == (
            42,
            1234567890,
        )
        conn.close()
        assert CONTRACT_TYPE_MAP["item_exchange"] == "物品交换"

    @pytest.mark.asyncio
    async def test_contract_issuer_names_fallback(self, tmp_path):
        db_path = str(tmp_path / "issuers.db")
        client = MagicMock()
        client.post = AsyncMock(side_effect=[None, [{"id": 11, "name": "张三", "category": "character"}], None])
        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=client)
        session.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("services.importers.getcontracts.DATABASE_PATH", db_path),
            patch("services.importers.getcontracts_fetch.APIClient", MagicMock(return_value=session)),
        ):
            await init_contracts_db()
            written = await _fetch_issuer_names_async([11, 12])

        assert written == 1
        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT name FROM contract_issuers WHERE issuer_id = 11").fetchone() == ("张三",)
        assert conn.execute("SELECT COUNT(*) FROM contract_issuers").fetchone() == (1,)
        conn.close()

    @pytest.mark.asyncio
    async def test_prices_aggregation_and_failed_region_protection(self, market_db_path):
        getprices._PAGE_CACHE.clear()
        buy_data = [
            {"type_id": 1001, "price": 4.5, "volume_remain": 100, "is_buy_order": True},
            {"type_id": 1001, "price": 5.0, "volume_remain": 200, "is_buy_order": True},
            {"type_id": 2002, "price": 10.0, "volume_remain": 50, "is_buy_order": True},
        ]
        sell_data = [
            {"type_id": 1001, "price": 7.0, "volume_remain": 150, "is_buy_order": False},
            {"type_id": 1001, "price": 6.0, "volume_remain": 300, "is_buy_order": False},
        ]
        client = MagicMock()
        with (
            patch(
                "services.importers.getprices_orders.discover_pages",
                AsyncMock(return_value={"10000002_buy": 1, "10000002_sell": 1}),
            ),
            patch(
                "services.importers.getprices_orders._fetch_order_pages_detailed",
                AsyncMock(side_effect=lambda c, r, ot, tp: (buy_data if ot == "buy" else sell_data, True)),
            ),
            patch("services.importers.getprices_orders.APIClient") as mock_api,
        ):
            mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
            mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
            res = await getprices.fetch_orders(regions=[("Jita", 10000002)])
        assert res[10000002][1001] == {"buy_price": 5.0, "sell_price": 6.0, "buy_volume": 300, "sell_volume": 450}
        assert res[10000002][2002]["sell_price"] == 0.0

        await getprices.init_db()
        conn = sqlite3.connect(market_db_path)
        conn.execute("INSERT INTO market_prices VALUES (1, 10000043, 9.0, 10.0, 9.5, 1, 1, 'old')")
        conn.commit()
        conn.close()
        baseline = {
            1: {"buy_price": 1.0, "sell_price": 2.0, "adjusted_price": 1.5, "buy_volume": 10, "sell_volume": 20}
        }
        cnt = await getprices.save_prices(
            baseline,
            {
                10000002: {
                    1: {
                        "buy_price": 1.1,
                        "sell_price": 2.1,
                        "adjusted_price": 1.6,
                        "buy_volume": 11,
                        "sell_volume": 21,
                    }
                }
            },
            region_ids=[10000002, 10000043],
        )
        assert cnt == 1
        assert await getprices.save_prices(baseline, {10000002: {}}, region_ids=[10000002]) == 0

        conn = sqlite3.connect(market_db_path)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000043").fetchone() == (9.0,)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000002").fetchone() == (1.1,)
        conn.close()

        order_prices = {10000002: {"a": {}}, 10000043: {"b": {}}}
        assert list(getprices._complete_regions_only(order_prices, {10000002})) == [10000002]


class _HistoryHarness:
    def __init__(self, fetched_rows=None, history=None, active_by_region=None):
        def _cursor(rows):
            cur = MagicMock()
            cur.fetchall = AsyncMock(return_value=list(rows))
            cur.close = AsyncMock()
            return cur

        async def _execute(sql, params=()):
            if "FROM market_prices" in sql:
                return _cursor([(t,) for t in (active_by_region or {}).get(int(params[0]), [])])
            return _cursor(fetched_rows or [])

        self.db = MagicMock(execute=AsyncMock(side_effect=_execute), executemany=AsyncMock(), commit=AsyncMock())
        self.cm = AsyncMock(__aenter__=AsyncMock(return_value=self.db), __aexit__=AsyncMock(return_value=False))
        self.fetch_history = AsyncMock(side_effect=history)
        client = MagicMock(
            limiter=MagicMock(acquire=AsyncMock()),
            semaphore=MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False)),
            session=MagicMock(),
        )
        self.api = MagicMock()
        self.api.return_value.__aenter__ = AsyncMock(return_value=client)
        self.api.return_value.__aexit__ = AsyncMock(return_value=False)
        bp_cur = MagicMock(fetchall=MagicMock(return_value=[(5,), (6,)]))
        bp_conn = MagicMock(execute=MagicMock(return_value=bp_cur))
        self.container = MagicMock()
        self.container.blueprint_repo.get_all_product_ids = MagicMock(
            side_effect=lambda act: [1, 2, 3] if act == "manufacturing" else [4]
        )
        self.container.db.connect.return_value.__enter__.return_value = bp_conn
        self._stack = ExitStack()

    def __enter__(self):
        self._stack.enter_context(patch("services.importers.getprices.aiosqlite.connect", return_value=self.cm))
        self._stack.enter_context(patch("services.importers.getprices_history.aiosqlite.connect", return_value=self.cm))
        self._stack.enter_context(patch("services.importers.getprices.APIClient", self.api))
        self._stack.enter_context(patch("services.importers.getprices_history.APIClient", self.api))
        self._stack.enter_context(patch("services.importers.getprices.fetch_history", self.fetch_history))
        self._stack.enter_context(patch("services.importers.getprices_history.fetch_history", self.fetch_history))
        self._stack.enter_context(patch("services.importers.getprices.get_container", return_value=self.container))
        self._stack.enter_context(
            patch("services.importers.getprices_history.get_container", return_value=self.container)
        )
        return self

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)


class TestHistoryImport:
    @pytest.mark.asyncio
    async def test_ttl_and_active_prefilter(self):
        now = datetime.now(UTC).isoformat()
        with _HistoryHarness(fetched_rows=[(t, now) for t in _HIST_CANDIDATES]) as h:
            assert (
                await getprices.fetch_and_save_histories(getprices.TRADE_REGIONS, use_everef=False, full_scan=True) == 0
            )
        h.fetch_history.assert_not_awaited()
        h.api.assert_not_called()

        stale = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(2, stale)], history=lambda *a, **kw: None, active_by_region={_REGION: [1]}
        ) as h2:
            await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True)
        assert {(c.args[1], c.args[0]) for c in h2.fetch_history.await_args_list} == {
            (_REGION, 1),
            (_REGION, 2),
            (getprices.PLEX_REGION_ID, _PLEX),
        }

    @pytest.mark.asyncio
    async def test_failure_isolation_trim_and_304(self):
        async def _hist(tid, region_id, session=None, **kw):
            if tid == 1:
                return _GOOD_ENTRY
            if tid == 2:
                return None
            raise TimeoutError("timeout")

        with _HistoryHarness(history=_hist) as h:
            written = await getprices.fetch_and_save_histories(
                getprices.TRADE_REGIONS, use_everef=False, full_scan=True
            )
        assert written == len(getprices.TRADE_REGIONS)
        deletes = [c for c in h.db.execute.await_args_list if c.args and "DELETE FROM price_history" in c.args[0]]
        assert len(deletes) == len(getprices.TRADE_REGIONS)

        stale = (datetime.now(UTC) - timedelta(days=3)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(t, stale, '"etag-1"') for t in _HIST_CANDIDATES],
            history=AsyncMock(return_value=NOT_MODIFIED),
        ) as h3:
            assert await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True) == 0
        assert h3.db.executemany.await_count == 0
        updates = [
            c for c in h3.db.execute.await_args_list if c.args and "UPDATE price_history SET fetched_at" in c.args[0]
        ]
        assert len(updates) == len(_HIST_CANDIDATES)

    @pytest.mark.asyncio
    async def test_global_price_snapshot_only_writes_anchor_types(self):
        with _HistoryHarness() as h:
            baseline = {t: {"buy_price": 10.0 + t, "adjusted_price": 1.0} for t in (44992, 34, 999999)}
            written = await getprices.save_global_price_snapshot(baseline, day="2026-10-05")
        rows = h.db.executemany.await_args.args[1]
        assert (
            written == len(rows) == 1 and rows[0][:2] == (44992, "2026-10-05") and rows[0][2] == pytest.approx(45002.0)
        )

        with _HistoryHarness() as h2:
            assert await getprices.save_global_price_snapshot({}) == 0
        h2.db.executemany.assert_not_awaited()


@pytest.mark.asyncio
async def test_save_prices_merges_fields_and_preserves_adjusted_price(market_db_path):
    await getprices.init_db()
    baseline = {34: {"buy_price": 4.0, "sell_price": 5.0, "adjusted_price": 4.56, "buy_volume": 0, "sell_volume": 0}}
    order_prices = {10000002: {34: {"buy_price": 4.2, "sell_price": 4.8, "buy_volume": 1000, "sell_volume": 2000}}}
    written = await getprices.save_prices(baseline, order_prices, region_ids=[10000002], complete_regions={10000002})
    assert written == 1

    conn = sqlite3.connect(market_db_path)
    row = conn.execute(
        "SELECT buy_price, sell_price, adjusted_price FROM market_prices WHERE type_id = 34 AND region_id = 10000002"
    ).fetchone()
    conn.close()
    assert row == (4.2, 4.8, 4.56)


@pytest.mark.asyncio
async def test_fetch_orders_detailed_marks_incomplete_when_discover_pages_fails(market_db_path):
    await getprices.init_db()
    conn = sqlite3.connect(market_db_path)
    conn.execute(
        "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price) VALUES (34, 10000002, 5.0, 6.0, 5.5)"
    )
    conn.commit()
    conn.close()

    client = MagicMock()
    client.fetch_raw = AsyncMock(return_value=[])
    with (
        patch("services.importers.getprices_orders.APIClient") as mock_api,
        patch("services.importers.getprices_orders.discover_pages", AsyncMock(return_value={})),
    ):
        mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
        order_prices, complete_regions = await getprices.fetch_orders_detailed([("Jita", 10000002)])

    assert 10000002 not in complete_regions
    await getprices.save_prices({}, order_prices, region_ids=[10000002], complete_regions=complete_regions)

    conn = sqlite3.connect(market_db_path)
    row = conn.execute("SELECT buy_price, sell_price FROM market_prices WHERE type_id = 34").fetchone()
    conn.close()
    assert row == (5.0, 6.0)


@pytest.mark.asyncio
async def test_fetch_contract_pages_uses_fetch_state_once_and_fails_cleanly():
    session = MagicMock()
    session.fetch_raw = AsyncMock()
    session.get_headers = AsyncMock()
    session.fetch_state = AsyncMock(return_value=(200, [{"contract_id": 1}], {"X-Pages": "1"}))

    contracts, complete = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert complete is True
    assert len(contracts) == 1
    assert session.fetch_state.await_count == 1
    session.fetch_raw.assert_not_awaited()
    session.get_headers.assert_not_awaited()

    session.fetch_state = AsyncMock(return_value=(503, None, {}))
    contracts_fail, complete_fail = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert contracts_fail == []
    assert complete_fail is False


class TestPriceRefreshServicePhase1:
    def test_check_stale_type_ids_chunks_and_filters_region(self, tmp_path, monkeypatch):
        mkt_db = tmp_path / "market.db"
        monkeypatch.setattr(prs, "MKT_DB", str(mkt_db))

        conn = sqlite3.connect(mkt_db)
        conn.execute(
            """CREATE TABLE market_prices (
                type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT
            )"""
        )
        conn.execute("INSERT INTO market_prices VALUES (1, 10000002, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.execute("INSERT INTO market_prices VALUES (2, 10000043, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.commit()
        conn.close()

        all_ids = set(range(1, 1205))
        stale_jita = asyncio.run(prs.check_stale_type_ids(all_ids))
        assert 1 not in stale_jita
        assert 2 in stale_jita
        assert len(stale_jita) == len(all_ids) - 1

        stale_amarr = asyncio.run(prs.check_stale_type_ids(all_ids, region_id=10000043))
        assert 2 not in stale_amarr
        assert 1 in stale_amarr
