"""Phase 1 回归测试：网络客户端限流与三态、物品/价格分块查询及 Worker 生命周期。"""

from __future__ import annotations

import asyncio
import sqlite3
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest

from services import price_refresh_service as prs
from services.client import APIClient
from services.importers import getitems
from ui_qml.workers.industry_page_workers import PlanPriceRefreshWorker
from ui_qml.workers.lifecycle import _DETACHED, detach_worker, drop_worker, wait_detached

pytestmark = pytest.mark.fast


def _make_mock_resp(status: int = 200, text: str = "{}", headers: dict | None = None):
    mock = AsyncMock()
    mock.status = status
    mock.text = AsyncMock(return_value=text)
    mock.json = AsyncMock(side_effect=ValueError("invalid json"))
    mock.headers = headers or {}
    if status >= 400:
        err = aiohttp.ClientResponseError(status=status, request_info=Mock(), history=())
        mock.raise_for_status = Mock(side_effect=err)
    else:
        mock.raise_for_status = Mock()
    mock.__aenter__.return_value = mock
    mock.__aexit__.return_value = None
    return mock


class TestClientPhase1:
    def test_400_401_403_and_long_429_do_not_retry(self):
        async def run():
            for status in (400, 401, 403):
                client = APIClient(retries=3)
                async with client:
                    client.session.get = Mock(return_value=_make_mock_resp(status=status))
                    assert await client.fetch("https://esi.example.com/x") is None
                    assert client.session.get.call_count == 1

                    client.session.get.reset_mock()
                    assert await client.fetch_state("https://esi.example.com/x") == (None, None, {})
                    assert client.session.get.call_count == 1

            client = APIClient(retries=3)
            async with client:
                long_429 = _make_mock_resp(status=429, headers={"Retry-After": "600"})
                client.session.get = Mock(return_value=long_429)
                assert await client.fetch("https://esi.example.com/x") is None
                assert client.session.get.call_count == 1

        asyncio.run(run())

    def test_error_limit_and_420_trigger_backoff(self):
        sleeps: list[float] = []

        async def _fake_sleep(sec: float) -> None:
            sleeps.append(sec)

        async def run():
            client = APIClient(retries=2)
            async with client:
                r_420 = _make_mock_resp(status=420, headers={"X-ESI-Error-Limit-Reset": "12"})
                r_low = _make_mock_resp(
                    status=200,
                    text='{"ok": true}',
                    headers={"X-ESI-Error-Limit-Remain": "3", "X-ESI-Error-Limit-Reset": "7"},
                )
                client.session.get = Mock(side_effect=[r_420, r_low])
                with patch("services.client.asyncio.sleep", _fake_sleep):
                    res = await client.fetch("https://esi.example.com/x")
                assert res == {"ok": True}

        asyncio.run(run())
        assert sleeps == [12, 7]

    def test_json_decode_error_and_non_list_fetch_state(self):
        async def run():
            client = APIClient(retries=3)
            async with client:
                client.session.get = Mock(return_value=_make_mock_resp(status=200, text="<html>bad</html>"))
                assert await client.fetch("https://esi.example.com/x") is None
                assert client.session.get.call_count == 1

                client.session.get = Mock(return_value=_make_mock_resp(status=200, text='{"not": "a list"}'))
                assert await client.fetch_state("https://esi.example.com/x") == (None, None, {})

        asyncio.run(run())


class TestGetItemsPhase1:
    def test_write_items_preserves_meta_and_resolves_int_mkt_group(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {
                    34: {
                        "name": {"en": "Tritanium", "zh": "三钛合金"},
                        "groupID": 18,
                        "marketGroupID": 1857,
                        "volume": 0.01,
                    }
                }
            if name == "groupIDs.yaml":
                return {18: {"name": {"en": "Mineral", "zh": "矿物"}}}
            if name == "marketGroups.yaml":
                return {1857: {"name": {"en": "Minerals", "zh": "矿物"}, "iconID": 22}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, meta_group_id, category_id) VALUES (34, '', 1, 4)")
            conn.commit()
            conn.close()

            await getitems.write_items()

            conn = sqlite3.connect(ref_db)
            row = conn.execute(
                "SELECT zh_name, iconID, meta_group_id, category_id FROM item WHERE type_id=34"
            ).fetchone()
            conn.close()
            assert row == ("三钛合金", 22, 1, 4)

        asyncio.run(run())

    def test_fill_missing_blueprint_names_chunks_and_attaches_safely(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        bp_db = tmp_path / "blueprint.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))
        monkeypatch.setattr("core.paths.blueprint_db_path", lambda: str(bp_db))

        bp_ids = list(range(1000, 2100))
        bconn = sqlite3.connect(bp_db)
        bconn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER)")
        bconn.executemany("INSERT INTO blueprint_activities VALUES (?)", [(i,) for i in bp_ids])
        bconn.commit()
        bconn.close()

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {1000: {"name": {"en": "BP 1000", "zh": "蓝图 1000"}}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, zh_name) VALUES (1000, '', '')")
            conn.commit()
            conn.close()

            await getitems.fill_missing_blueprint_names()

            conn = sqlite3.connect(ref_db)
            row = conn.execute("SELECT en_name, zh_name FROM item WHERE type_id=1000").fetchone()
            conn.close()
            assert row == ("BP 1000", "蓝图 1000")

        asyncio.run(run())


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


class TestWorkersAndLifecyclePhase1:
    def test_plan_price_refresh_worker_maps_failed_ids_deterministically(self, tmp_path, monkeypatch):
        mkt_db = tmp_path / "market.db"
        monkeypatch.setattr(prs, "MKT_DB", str(mkt_db))
        conn = sqlite3.connect(mkt_db)
        conn.execute(
            """CREATE TABLE market_prices (
                type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT
            )"""
        )
        conn.commit()
        conn.close()

        class _FakeClient:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            async def fetch_state(self, url: str):
                if "type_id=10" in url:
                    return None, None, {}
                return 200, [{"price": 100.0, "volume_remain": 5}], {}

        monkeypatch.setattr("services.client.APIClient", _FakeClient)
        worker = PlanPriceRefreshWorker({10, 200})
        saved = asyncio.run(worker._fetch_and_save())
        assert saved == 1
        assert worker._failed_count == 1

        conn = sqlite3.connect(mkt_db)
        rows = conn.execute("SELECT type_id FROM market_prices").fetchall()
        conn.close()
        assert rows == [(200,)]

    def test_lifecycle_deletes_detached_worker_and_cancels_consistently(self):
        class _FakeSignal:
            def __init__(self):
                self._callbacks = []

            def connect(self, cb):
                self._callbacks.append(cb)

            def emit(self):
                for cb in list(self._callbacks):
                    cb()

        class _FakeWorker:
            def __init__(self, running: bool = True, finish_on_wait: bool = False):
                self._running = running
                self._finish_on_wait = finish_on_wait
                self.cancelled = False
                self.interrupted = False
                self.deleted = False
                self.parent = object()
                self.finished = _FakeSignal()

            def isRunning(self):
                return self._running

            def cancel(self):
                self.cancelled = True

            def requestInterruption(self):
                self.interrupted = True

            def wait(self, _ms: int):
                if self._finish_on_wait:
                    self._running = False
                    return True
                return False

            def setParent(self, p):
                self.parent = p

            def deleteLater(self):
                self.deleted = True

        w1 = _FakeWorker(running=True, finish_on_wait=False)
        detach_worker(w1, cancel=True)
        assert w1.cancelled and w1.interrupted
        assert w1.parent is None
        assert w1 in _DETACHED

        w1._running = False
        w1.finished.emit()
        assert w1 not in _DETACHED
        assert w1.deleted

        w2 = _FakeWorker(running=True, finish_on_wait=False)
        drop_worker(w2, cancel=True, wait_ms=10)
        assert w2.cancelled and w2.interrupted
        assert w2 in _DETACHED
        w2._running = False
        assert wait_detached(timeout_ms=100) == 0
        assert w2.deleted
