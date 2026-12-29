"""57196900 系统审计修复回归测试（P0 / P1 / P2 关键链路）。"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest


def test_bridged_async_write_lock_cancel_does_not_leak_base_lock() -> None:
    """P0 #2: 异步写锁等待期间被 CancelledError 取消时，不能永久泄漏底层 threading.Lock。"""
    from services.infra.db_locks import _BridgedAsyncWriteLock

    base = threading.Lock()
    base.acquire()

    async def _run() -> None:
        lock = _BridgedAsyncWriteLock(asyncio.Lock(), base)
        task = asyncio.create_task(lock.acquire())
        await asyncio.sleep(0.03)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # 释放主线程持有的锁后，被取消的后台等待线程拿到锁应立即释放
        base.release()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if base.acquire(blocking=False):
                base.release()
                return
            await asyncio.sleep(0.01)
        pytest.fail("底层 threading.Lock 在协程取消后被永久泄漏")

    asyncio.run(_run())


def test_evaluate_binding_coverage_mixed_bpo_and_short_bpc() -> None:
    """P1 #8 & #9: 混绑 BPO + 流程不足 BPC 必须报缺口；叠放 BPC 按单份 runs_used 应就绪。"""
    from services.industry.plan_bp_binding_analysis import evaluate_binding_coverage

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, is_bpo INTEGER, runs INTEGER, quantity INTEGER)"
    )
    conn.execute("INSERT INTO user_blueprints VALUES (1, 1, 0, 1)")  # 1 张 BPO
    conn.execute("INSERT INTO user_blueprints VALUES (2, 0, 5, 1)")  # 1 张 5 流程 BPC（不足 10）
    conn.execute("INSERT INTO user_blueprints VALUES (3, 0, 10, 3)")  # 3 张叠放 10 流程 BPC

    # 混绑 BPO + 短流程 BPC：parallels=2, runs=10 -> 不允许放行
    mixed = evaluate_binding_coverage(conn, [1, 2], parallels=2, runs=10, runs_map={1: 10, 2: 10})
    assert mixed["ready"] is False
    assert mixed["missing_runs"] == 5
    assert mixed["per_copy_short"] == (2, 10)

    # 叠放 BPC：runs_used 存单份 10，parallels=3 -> 覆盖 3 线共 30 流程
    stacked = evaluate_binding_coverage(conn, [3], parallels=3, runs=10, runs_map={3: 10})
    assert stacked["ready"] is True
    assert stacked["total_bound_runs"] == 30
    assert stacked["missing_runs"] == 0


def test_settings_patch_filters_internal_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P1 #7: PATCH /api/system/settings 必须过滤 settings_version / last_backup_date 等内部键。"""
    from api.routes.system import settings as settings_route
    from services.infra import user_settings

    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(user_settings, "SETTINGS_PATH", str(settings_file))
    user_settings._invalidate_settings_cache()
    user_settings.save_settings({"settings_version": 1, "last_backup_date": "2026-01-01"})

    settings_route.patch_settings(
        {
            "settings_version": 999,
            "last_backup_date": "1999-01-01",
            "arbitrary_unknown_key": "injected",
            "font_size": 15,
        }
    )
    saved = user_settings.load_settings()
    assert saved["settings_version"] == 1
    assert saved["last_backup_date"] == "2026-01-01"
    assert "arbitrary_unknown_key" not in saved
    assert saved["font_size"] == 15


def test_watchlist_per_alert_type_cooldown_and_net_spread_sell_broker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P1 #14 & #17 & P2 #26: price_change 不吞 buy_below；net_spread 扣卖方中介费；note=None 可清空。"""
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager
    from services.market import watchlist_manager

    monkeypatch.setitem(DB_PATH_MAP, "ref", str(tmp_path / "ref.db"))
    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(tmp_path / "mkt.db"))
    monkeypatch.setitem(DB_PATH_MAP, "user", str(tmp_path / "usr.db"))
    monkeypatch.setitem(DB_PATH_MAP, "bp", str(tmp_path / "bp.db"))
    db = DatabaseManager()
    with db.connect("ref") as conn:
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
        conn.execute("INSERT INTO item VALUES (34, '三钛合金', 'Tritanium')")
    with db.connect("mkt") as conn:
        conn.execute("CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL)")
        conn.execute("INSERT INTO market_prices VALUES (34, 10000002, 100.0, 108.0)")

    monkeypatch.setattr(watchlist_manager, "_db", lambda: db)
    watchlist_manager._CONDITION_COOLDOWN.clear()
    watchlist_manager._ENSURED_DB_PATHS.clear()
    watchlist_manager.init_db()

    wid = watchlist_manager.add_to_watchlist(34, 10000002, note="初始备注")
    assert wid is not None
    # P2 #26: 显式传 note=None 清空备注
    assert watchlist_manager.update_watchlist_item(wid, note=None) is True
    with db.connect("user") as conn:
        assert conn.execute("SELECT note FROM watchlist_items WHERE id = ?", (wid,)).fetchone()[0] is None

    # 先种入初始价 (100 / 108)，再设 min_net_spread_pct=1.0（扣买卖各 3% 中介费 + 3.375% 税后实际净价差 < 0）
    watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    watchlist_manager.update_thresholds(
        wid,
        buy_threshold=90.0,
        sell_threshold=None,
        min_net_spread_pct=1.0,
        buy_trigger_mode="buy",
    )

    # 第一次小幅波动（buy=95 > 90）：触发 price_change，但净价差扣除卖方中介费后为负不触发 net_spread
    with db.connect("mkt") as conn:
        conn.execute("UPDATE market_prices SET buy_price=95.0, sell_price=103.0 WHERE type_id=34")
    c1 = watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    types1 = {c["alert_type"] for c in c1}
    assert "price_change" in types1
    assert "net_spread" not in types1

    # 仍在 60 分钟冷却内，买价跌破 90：price_change 被冷却，但 buy_below 不能被吞掉
    with db.connect("mkt") as conn:
        conn.execute("UPDATE market_prices SET buy_price=85.0, sell_price=103.0 WHERE type_id=34")
    c2 = watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    types2 = {c["alert_type"] for c in c2}
    assert "buy_below" in types2
    assert "price_change" not in types2


def test_watchlist_default_sell_trigger_and_duplicate_add_preserves_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """默认 buy_trigger_mode='sell' 按卖一价触发买入预警，重复加入保留已有阈值和备注。"""
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager
    from services.market import watchlist_manager

    monkeypatch.setitem(DB_PATH_MAP, "ref", str(tmp_path / "ref.db"))
    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(tmp_path / "mkt.db"))
    monkeypatch.setitem(DB_PATH_MAP, "user", str(tmp_path / "usr.db"))
    monkeypatch.setitem(DB_PATH_MAP, "bp", str(tmp_path / "bp.db"))
    db = DatabaseManager()
    with db.connect("ref") as conn:
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
        conn.execute("INSERT INTO item VALUES (34, '三钛合金', 'Tritanium')")
    with db.connect("mkt") as conn:
        conn.execute("CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL)")
        conn.execute("INSERT INTO market_prices VALUES (34, 10000002, 100.0, 108.0)")

    monkeypatch.setattr(watchlist_manager, "_db", lambda: db)
    watchlist_manager._CONDITION_COOLDOWN.clear()
    watchlist_manager._ENSURED_DB_PATHS.clear()
    watchlist_manager.init_db()

    wid = watchlist_manager.add_to_watchlist(34, 10000002, note="初始备注", buy_threshold=95.0)
    # 重复加入不得覆盖已有阈值和备注
    wid_dup = watchlist_manager.add_to_watchlist(34, 10000002, note="新备注", buy_threshold=50.0)
    assert wid_dup == wid
    with db.connect("user") as conn:
        note, buy_th, mode = conn.execute(
            "SELECT note, price_threshold_buy, buy_trigger_mode FROM watchlist_items WHERE id = ?", (wid,)
        ).fetchone()
    assert note == "初始备注"
    assert buy_th == 95.0
    assert mode == "sell"

    # 仅买一跌破 95（卖一 105 未跌破）→ 默认 sell 模式不触发 buy_below
    watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    with db.connect("mkt") as conn:
        conn.execute("UPDATE market_prices SET buy_price=85.0, sell_price=105.0 WHERE type_id=34")
    c1 = watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    assert "buy_below" not in {c["alert_type"] for c in c1}

    # 卖一也跌破 95 → 触发 buy_below
    with db.connect("mkt") as conn:
        conn.execute("UPDATE market_prices SET buy_price=85.0, sell_price=92.0 WHERE type_id=34")
    c2 = watchlist_manager.check_price_changes(cooldown_minutes=60.0)
    assert "buy_below" in {c["alert_type"] for c in c2}


def test_undo_ai_proposal_keeps_stack_entry_on_failure() -> None:
    """P1 #16: undo_ai_proposal 回滚异常时不得提前弹出 _UNDO_STACK，允许后续重试。"""
    from api.routes.ai import proposals

    token = "undo-test-token-57196900"
    with proposals._PROPOSAL_LOCK:
        proposals._UNDO_STACK.clear()
        proposals._LAST_APPLIED_ACTION.clear()
        proposals._UNDO_STACK.append({"kind": "watchlist", "ids": [1], "undo_token": token, "pid": ""})

    with patch.object(proposals, "_rollback_undo_record", side_effect=RuntimeError("db busy")):
        res = proposals.undo_ai_proposal({"undo_token": token})
    assert res["ok"] is False
    with proposals._PROPOSAL_LOCK:
        assert len(proposals._UNDO_STACK) == 1
        assert proposals._UNDO_STACK[0]["undo_token"] == token
        proposals._UNDO_STACK.clear()


def test_has_db_meta_groups_invalidates_on_cache_generation() -> None:
    """P2 #29: has_db_meta_groups 随 data_sync_service.bump_cache_generation() 自动失效。"""
    from api.routes.contract_trade import station_trading
    from services.esi import data_sync_service

    station_trading._HAS_DB_META_GROUPS = None
    calls = {"n": 0}

    class _FakeDB:
        def query_one(self, _alias: str, _sql: str):
            calls["n"] += 1
            return {"cnt": 0 if calls["n"] == 1 else 5}

    with patch.object(station_trading, "get_db", return_value=_FakeDB()):
        assert station_trading.has_db_meta_groups() is False
        assert station_trading.has_db_meta_groups() is False
        assert calls["n"] == 1
        data_sync_service.bump_cache_generation(_emit=False)
        assert station_trading.has_db_meta_groups() is True
        assert calls["n"] == 2
