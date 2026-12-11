"""Phase 0 采集同步、ESI Token 与后台 Worker P0 最小复现回归测试。"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.importers import getblueprints, getcontracts, getprices, sde_cache
from services.init_service import STEPS, InitService, StepStatus
from ui_qml.workers import esi_skill_worker, init_workers, lifecycle, order_workers, startup_worker


@pytest.mark.asyncio
async def test_save_prices_merges_fields_and_preserves_adjusted_price(tmp_path, monkeypatch):
    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    await getprices.init_db()

    baseline = {
        34: {
            "buy_price": 4.0,
            "sell_price": 5.0,
            "adjusted_price": 4.56,
            "buy_volume": 0,
            "sell_volume": 0,
        }
    }
    order_prices = {
        10000002: {
            34: {
                "buy_price": 4.2,
                "sell_price": 4.8,
                "buy_volume": 1000,
                "sell_volume": 2000,
            }
        }
    }
    written = await getprices.save_prices(baseline, order_prices, region_ids=[10000002], complete_regions={10000002})
    assert written == 1

    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT buy_price, sell_price, adjusted_price FROM market_prices WHERE type_id = 34 AND region_id = 10000002"
    ).fetchone()
    conn.close()
    assert row == (4.2, 4.8, 4.56)


@pytest.mark.asyncio
async def test_fetch_orders_detailed_marks_incomplete_when_discover_pages_fails(tmp_path, monkeypatch):
    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    await getprices.init_db()

    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price) VALUES (34, 10000002, 5.0, 6.0, 5.5)"
    )
    conn.commit()
    conn.close()

    client = MagicMock()
    client.fetch_raw = AsyncMock(return_value=[])
    with (
        patch("services.importers.getprices.APIClient") as mock_api,
        patch("services.importers.getprices.discover_pages", AsyncMock(return_value={})),
    ):
        mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
        order_prices, complete_regions = await getprices.fetch_orders_detailed([("Jita", 10000002)])

    assert 10000002 not in complete_regions
    await getprices.save_prices({}, order_prices, region_ids=[10000002], complete_regions=complete_regions)

    conn = sqlite3.connect(db_path)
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


def test_sde_cache_json_zip_validation_and_https_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv(sde_cache.SDE_ZIP_URL_ENV, "http://insecure.example.com/sde.zip")
    with pytest.raises(ValueError, match="https://"):
        sde_cache._resolve_sde_zip_url_sync()

    monkeypatch.setattr(sde_cache, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(sde_cache, "_DISK_CACHE_SIZE_THRESHOLD", 0)
    sde_cache.clear_yaml_cache()

    yaml_file = tmp_path / "sample.yaml"
    yaml_file.write_text("34:\n  name: Tritanium\n", encoding="utf-8")
    loaded = sde_cache.load_yaml("sample.yaml")
    assert loaded[34]["name"] == "Tritanium"
    assert (tmp_path / "sample.json").exists()
    assert not (tmp_path / "sample.pkl").exists()

    sde_cache.clear_yaml_cache()
    loaded_from_json = sde_cache.load_yaml("sample.yaml")
    assert loaded_from_json == loaded

    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("blueprints.yaml", "A" * 200_000)

    monkeypatch.setattr(sde_cache, "_MAX_ZIP_COMPRESSION_RATIO", 5)
    with zipfile.ZipFile(bomb_zip, "r") as zf:
        with pytest.raises(ValueError, match="压缩比过高"):
            sde_cache.extract_zip_member_atomic(zf, "blueprints.yaml", str(tmp_path / "out.yaml"))

    monkeypatch.setattr(sde_cache, "_MAX_ZIP_COMPRESSION_RATIO", 10000)
    monkeypatch.setattr(getblueprints, "SDE_ZIP_PATH", str(bomb_zip))
    monkeypatch.setattr(getblueprints, "CACHE_FILE", str(tmp_path / "bp.yaml"))
    out_path = getblueprints._extract_blueprints_yaml()
    assert (tmp_path / "bp.yaml").exists()
    assert out_path == str(tmp_path / "bp.yaml")


@pytest.mark.asyncio
async def test_esi_token_encryption_and_refresh_lock_prevents_stale_delete(tmp_path, monkeypatch):
    db_path = tmp_path / "user.db"
    def conn_factory(_alias):
        return sqlite3.connect(str(db_path))

    class _FakeDb:
        def direct_connect(self, alias):
            c = conn_factory(alias)
            c.row_factory = sqlite3.Row
            return c

    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(db=_FakeDb()))

    esi_skill_worker.save_token_row(1001, "Tester", "ref_old", "acc_old", "2000-01-01T00:00:00Z")
    raw_conn = sqlite3.connect(str(db_path))
    stored = raw_conn.execute(
        "SELECT refresh_token, access_token FROM esi_tokens WHERE character_id = 1001"
    ).fetchone()
    assert stored[0] != "ref_old" and stored[0].startswith(("dpapi:", "b64:"))
    assert stored[1] != "acc_old" and stored[1].startswith(("dpapi:", "b64:"))

    raw_conn.execute(
        "INSERT INTO esi_tokens (character_id, character_name, refresh_token, access_token, access_expires_at) "
        "VALUES (1002, 'Legacy', 'plain_ref', 'plain_acc', '2099-01-01T00:00:00Z')"
    )
    raw_conn.commit()
    raw_conn.close()

    legacy = esi_skill_worker.load_token_row("Legacy")
    assert legacy is not None
    assert legacy["refresh_token"] == "plain_ref"
    assert legacy["access_token"] == "plain_acc"

    async def fake_post_token(_client, data):
        if data["refresh_token"] == "ref_old":
            esi_skill_worker.save_token_row(1001, "Tester", "ref_new", "acc_new", "2099-01-01T00:00:00Z")
            raise esi_skill_worker._TokenError("invalid_grant", "stale token", 400)
        return {}

    worker = esi_skill_worker.EsiSkillImportWorker("Tester")
    with patch.object(esi_skill_worker, "_post_token", side_effect=fake_post_token):
        access, cid, _name = await worker._obtain_token(MagicMock(), "Tester", allow_browser=False)

    assert access == "acc_new"
    assert cid == 1001
    row_after = esi_skill_worker.load_token_row_by_id(1001)
    assert row_after is not None
    assert row_after["refresh_token"] == "ref_new"


def test_lifecycle_detach_rechecks_running_and_wait_detached_uses_wait(monkeypatch):
    lifecycle._DETACHED.clear()

    class _StoppedWorker:
        finished = SimpleNamespace(connect=lambda _cb: None)

        def setParent(self, _p):
            pass

        def isRunning(self):
            return False

    stopped_worker = _StoppedWorker()
    lifecycle._detach(stopped_worker)
    assert stopped_worker not in lifecycle._DETACHED

    waited = []
    running = True

    class _ActiveWorker:
        def wait(self, ms):
            waited.append(ms)
            nonlocal running
            running = False
            return True

        def isRunning(self):
            return running

    active = _ActiveWorker()
    lifecycle._DETACHED.add(active)
    monkeypatch.setattr(time, "sleep", lambda _s: pytest.fail("wait_detached 不应调用 time.sleep"))
    remaining = lifecycle.wait_detached(timeout_ms=500)
    assert remaining == 0
    assert waited and waited[0] > 0


def test_init_service_cancel_cross_thread_and_startup_worker_failure(monkeypatch):
    assert not hasattr(init_workers.InitServiceWorker, "retry")
    assert not hasattr(init_workers.InitServiceWorker, "retry_all_failed")

    service = InitService()
    results = []
    service.all_completed.connect(lambda ok, msg: results.append((ok, msg)))
    service.on_all_completed = lambda ok, msg: results.append((ok, msg))

    started = threading.Event()
    release = threading.Event()

    async def fake_step(_key):
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return True, "ok"

    def run_bg():
        with (
            patch.object(service, "_run_step", side_effect=fake_step),
            patch.object(service, "check_network", new=AsyncMock(return_value=True)),
            patch.object(service, "_prepare_ref_db_for_parallel", new=lambda: None),
        ):
            service.start(["schema"])

    t = threading.Thread(target=run_bg)
    t.start()
    assert started.wait(timeout=2.0)
    service.cancel()
    release.set()
    t.join(timeout=2.0)

    assert service.get_status()["schema"] == StepStatus.CANCELLED
    assert any(ok is False for ok, _msg in results)
    assert all(ok is False for ok, _msg in results)

    emitted = []
    sw = startup_worker.StartupCheckWorker()
    sw.finished_all.connect(lambda ready, missing: emitted.append((ready, missing)))
    monkeypatch.setattr(sw, "_run_migrations", lambda: (_ for _ in ()).throw(RuntimeError("db error")))
    sw.run()
    assert len(emitted) == 1
    assert emitted[0][0] is False
    assert emitted[0][1] == [s.key for s in STEPS]


@pytest.mark.asyncio
async def test_order_worker_failure_raises_and_shared_coroutine_holds_no_qthread():
    client = MagicMock()
    client.fetch_state = AsyncMock(return_value=(None, None, {}))

    worker = order_workers.OrderFetchWorker(34, 10000002)
    with pytest.raises(RuntimeError, match="订单拉取失败"):
        await worker._fetch_orders(client)

    captured_locals = []

    def fake_run_coroutine_threadsafe(coro, _loop):
        captured_locals.append(dict(coro.cr_frame.f_locals))
        coro.close()
        fut = MagicMock()
        fut.result.side_effect = RuntimeError("订单拉取失败（网络/限流），请稍后重试")
        return fut

    errors = []
    finished = []
    worker.error_signal.connect(lambda tid, msg: errors.append((tid, msg)))
    worker.finished_signal.connect(lambda tid, b, s: finished.append((tid, b, s)))

    with (
        patch.object(order_workers, "_shared_loop", return_value=MagicMock()),
        patch.object(order_workers.asyncio, "run_coroutine_threadsafe", side_effect=fake_run_coroutine_threadsafe),
    ):
        worker.run()

    assert len(errors) == 1
    assert finished == []
    assert len(captured_locals) == 1
    assert "self" not in captured_locals[0]
    assert not any(isinstance(v, order_workers.OrderFetchWorker) for v in captured_locals[0].values())
