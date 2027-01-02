"""P1 统一 ESI 同步编排、角色身份自动对齐、机库缓存同步与挂单撤单校验回归测试。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from services.esi import esi_reconcile_service, unified_esi_sync
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.storage import esi_hangar_sync_service, hangar_service, order_inventory_bridge


class _ConnCtx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, exc_type: Any, _exc: Any, _tb: Any) -> None:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self._conn.close()


class _FakeDB:
    def __init__(self, path: Path) -> None:
        self._path = str(path)

    def connect(self, alias: str, *_args: Any, **_kwargs: Any) -> _ConnCtx:
        assert alias == "user"
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return _ConnCtx(conn)


class _FakeContainer:
    def __init__(self, path: Path) -> None:
        self.db = _FakeDB(path)


def test_bound_hangar_sync_respects_cache_ttl_and_force(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = tmp_path / "hangar_config.json"
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    fresh_ts = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    hangar_service.save_hangar_esi_binding(
        5,
        {
            "mode": "personal",
            "char_id": 1001,
            "location_id": 60003760,
            "location_flag": "Hangar",
            "last_synced_at": fresh_ts,
        },
    )

    skipped = esi_hangar_sync_service.sync_single_bound_hangar(5, force=False, cache_ttl_seconds=3600)
    assert skipped["ok"] is True
    assert skipped["reason"] == "cache_fresh"
    assert skipped["skipped"] == 1

    calls: list[int] = []

    def _fake_fetch(**kwargs: Any) -> dict[str, Any]:
        calls.append(1)
        return {
            "ok": True,
            "groups": [{"location_id": 60003760, "location_flag": "Hangar", "division": "Hangar", "items": []}],
        }

    monkeypatch.setattr(esi_hangar_sync_service, "fetch_and_group_esi_inventory", _fake_fetch)
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "apply_groups_to_hangar",
        lambda **_kw: {"ok": True, "applied": 2, "skipped": 0, "message": "ok"},
    )
    forced = esi_hangar_sync_service.sync_single_bound_hangar(5, force=True, refresh_snapshot=False)
    assert forced["ok"] is True
    assert forced["applied"] == 4
    assert len(calls) == 2


def test_sync_all_bound_hangars_priority_and_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = tmp_path / "hangar_config.json"
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    fresh_ts = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    hangar_service.save_hangar_esi_binding(
        1, {"mode": "personal", "char_id": 1001, "location_id": 60003760, "last_synced_at": fresh_ts}
    )
    hangar_service.save_hangar_esi_binding(
        2, {"mode": "personal", "char_id": 1001, "location_id": 60008494, "last_synced_at": fresh_ts}
    )

    seen: list[tuple[int, bool]] = []

    def _fake_single(hid: int, *, force: bool = False, **_kw: Any) -> dict[str, Any]:
        seen.append((hid, force))
        if hid == 2:
            return {"ok": False, "message": "boom"}
        return {"ok": True, "applied": 1}

    monkeypatch.setattr(esi_hangar_sync_service, "sync_single_bound_hangar", _fake_single)
    res = esi_hangar_sync_service.sync_all_bound_hangars(force=False, priority_hangar_ids={1})
    assert res["ok"] is False
    assert res["synced"] == 1
    assert len(res["errors"]) == 1
    assert (1, True) in seen
    assert (2, False) in seen


def test_order_bridge_distinguishes_cancel_vs_fill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    try:
        for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
            conn.execute(stmt)
        # 归档库中有 34 号物品成交，没有 35 号物品成交
        conn.execute(
            "INSERT INTO wallet_transactions_archive "
            "(owner_type, owner_id, division, transaction_id, date_iso, type_id, quantity, unit_price, is_buy) "
            "VALUES ('character', 1001, 1, 100, '2026-12-30T10:00:00Z', 34, 10, 50.0, 0)"
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr("core.container.get_container", lambda: _FakeContainer(db_path))
    monkeypatch.setattr(order_inventory_bridge, "_get_trade_hangar_info", lambda: (None, "manual"))

    old_orders = [
        {
            "order_id": 1,
            "is_buy": 0,
            "price": 50.0,
            "volume_remain": 10,
            "type_id": 34,
            "char_id": 1001,
            "unit_cost": 30.0,
            "issued": "2026-12-30T08:00:00Z",
        },
        {
            "order_id": 2,
            "is_buy": 0,
            "price": 100.0,
            "volume_remain": 5,
            "type_id": 35,
            "char_id": 1001,
            "unit_cost": 80.0,
            "issued": "2026-12-30T08:00:00Z",
        },
    ]
    res = order_inventory_bridge.reconcile_orders_with_trade_hangar(old_orders, [], source="esi")
    by_oid = {e["order_id"]: e for e in res["events"]}
    assert by_oid[1]["outcome"] == "filled"
    assert by_oid[1]["realized_profit"] == pytest.approx(200.0)
    assert by_oid[2]["outcome"] == "cancelled"
    assert by_oid[2]["realized_profit"] == pytest.approx(0.0)
    assert by_oid[2]["delta"] == pytest.approx(0.0)


def test_unified_esi_sync_runs_all_steps_and_handles_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    priority_seen: list[set[int] | None] = []

    monkeypatch.setattr(
        "services.esi.esi_oauth_service.sync_all_characters_wallet_and_orders",
        lambda **_kw: {
            "ok": True,
            "chars": 1,
            "orders_count": 3,
            "need_sync_trade_hangar": True,
            "trade_hangar_id": 9,
            "errors": [],
        },
    )

    def _fake_hangars(*, force: bool = False, priority_hangar_ids: set[int] | None = None, **_kw: Any):
        priority_seen.append(priority_hangar_ids)
        return {"ok": True, "synced": 1, "skipped": 0, "errors": []}

    monkeypatch.setattr("services.storage.esi_hangar_sync_service.sync_all_bound_hangars", _fake_hangars)
    monkeypatch.setattr(
        "services.industry.esi_job_sync_service.fetch_sync_and_reconcile",
        lambda scope="all": {"jobs": [{"job_id": 1}], "reconcile_diffs": []},
    )
    monkeypatch.setattr(
        "services.market.financial_ledger_service.sync_financial_ledger",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("ledger offline")),
    )
    snaps: list[int] = []
    monkeypatch.setattr("services.storage.asset_snapshot_service.record_snapshot", lambda: snaps.append(1))

    res = unified_esi_sync.run_unified_esi_sync(force=False)
    assert res["status"] == "partial"
    assert res["ok"] is True
    assert priority_seen == [{9}]
    assert res["steps"]["financial_ledger"]["status"] == "error"
    assert len(snaps) == 1


def test_character_alignment_auto_and_manual(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, Any] = {
        "characters": {
            "Meyer": {"skills": {}},
            "工业1号": {"skills": {}},
        }
    }
    ownership: dict[str, Any] = {"mode": "self_only", "installer_bindings": {}}
    events: list[tuple[str, Any]] = []

    monkeypatch.setattr(esi_reconcile_service.char_config_resolver, "load_all_data", lambda: store)
    monkeypatch.setattr(
        esi_reconcile_service.char_config_resolver,
        "save_all_data",
        lambda d: store.update(d),
    )
    monkeypatch.setattr(
        esi_reconcile_service.esi_oauth_tokens,
        "list_token_rows",
        lambda: [
            {"character_id": 1001, "character_name": "meyer"},
            {"character_id": 1002, "character_name": "Alt Builder"},
        ],
    )
    monkeypatch.setattr(esi_reconcile_service.esi_job_dedup, "get_ownership_config", lambda: ownership)
    monkeypatch.setattr(
        esi_reconcile_service.esi_job_dedup,
        "save_ownership_config",
        lambda installer_bindings=None, **_kw: ownership.update({"installer_bindings": installer_bindings}),
    )
    monkeypatch.setattr(
        esi_reconcile_service.get_event_bus(),
        "publish",
        lambda evt, payload: events.append((evt, payload)),
    )

    insp = esi_reconcile_service.inspect_character_alignment()
    assert len(insp["auto_matchable"]) == 1
    assert insp["auto_matchable"][0]["local_name"] == "Meyer"
    assert len(insp["unlinked_local"]) == 1
    assert len(insp["unlinked_esi"]) == 2

    done = esi_reconcile_service.align_characters(mappings={"工业1号": 1002}, auto_match=True)
    assert done["updated_count"] == 2
    assert store["characters"]["Meyer"]["esi_character_id"] == 1001
    assert store["characters"]["工业1号"]["esi_character_id"] == 1002
    assert ownership["installer_bindings"] == {"1001": "Meyer", "1002": "工业1号"}
    assert len(events) == 1


def test_unified_esi_sync_orders_ledger_before_wallet_and_propagates_industry_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_order: list[str] = []

    def _fake_ledger(**_kw: Any) -> dict[str, Any]:
        call_order.append("financial_ledger")
        return {"ok": True, "transactions_added": 2, "journals_added": 3}

    def _fake_wallet(**_kw: Any) -> dict[str, Any]:
        call_order.append("wallet_orders")
        return {"ok": True, "chars": 1, "orders_count": 1, "errors": []}

    monkeypatch.setattr("services.market.financial_ledger_service.sync_financial_ledger", _fake_ledger)
    monkeypatch.setattr("services.esi.esi_oauth_service.sync_all_characters_wallet_and_orders", _fake_wallet)
    monkeypatch.setattr(
        "services.storage.esi_hangar_sync_service.sync_all_bound_hangars",
        lambda **_kw: {"ok": True, "synced": 0, "skipped": 0, "errors": []},
    )
    monkeypatch.setattr(
        "services.industry.esi_job_sync_service.fetch_sync_and_reconcile",
        lambda scope="all": {"ok": True, "jobs": [{"job_id": 1}], "reconcile_diffs": [], "errors": ["军团403"]},
    )
    monkeypatch.setattr("services.storage.asset_snapshot_service.record_snapshot", lambda: None)

    res_partial = unified_esi_sync.run_unified_esi_sync(force=False)
    assert call_order == ["financial_ledger", "wallet_orders"]
    assert res_partial["steps"]["industry_jobs"]["status"] == "partial"
    assert "军团403" in res_partial["errors"]

    monkeypatch.setattr(
        "services.industry.esi_job_sync_service.fetch_sync_and_reconcile",
        lambda scope="all": {"ok": False, "jobs": [], "reconcile_diffs": [], "errors": ["尚未绑定任何 ESI 角色"]},
    )
    res_err = unified_esi_sync.run_unified_esi_sync(steps=["industry_jobs"], force=False)
    assert res_err["status"] == "error"
    assert res_err["ok"] is False
    assert res_err["steps"]["industry_jobs"]["status"] == "error"
    assert "尚未绑定任何 ESI 角色" in res_err["errors"]


def test_corp_force_refresh_invalidates_corp_cache_and_passes_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.esi import asset_tree_resolver

    cfg_path = tmp_path / "hangar_config.json"
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    hangar_service.save_hangar_esi_binding(
        7,
        {
            "mode": "corp",
            "char_id": 1001,
            "corporation_id": 980001,
            "location_id": 60003760,
            "location_flag": "CorpSAG1",
        },
    )

    asset_tree_resolver.put_cached_tree(
        "corp", 980001, {"parent_map": {999: (60003760, "CorpSAG1", 0)}, "divisions": {}}
    )
    invalidated_calls: list[tuple[str | None, int | None]] = []
    orig_invalidate = asset_tree_resolver.invalidate_asset_tree_cache

    def _spy_invalidate(scope: str | None = None, owner_id: int | None = None) -> None:
        invalidated_calls.append((scope, owner_id))
        orig_invalidate(scope, owner_id)

    monkeypatch.setattr(esi_hangar_sync_service, "invalidate_asset_tree_cache", _spy_invalidate)
    monkeypatch.setattr(
        esi_hangar_sync_service.esi_oauth_service,
        "fetch_corp_assets",
        lambda _cid: {"ok": True, "character_id": 1001, "corporation_id": 980001, "items": [], "divisions": {}},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service.esi_oauth_service,
        "fetch_corp_blueprints",
        lambda _cid: {"ok": True, "character_id": 1001, "corporation_id": 980001, "items": [], "divisions": {}},
    )

    fetched_flags: list[bool] = []
    orig_fetch = esi_hangar_sync_service.fetch_and_group_esi_inventory

    def _spy_fetch(**kwargs: Any) -> dict[str, Any]:
        fetched_flags.append(bool(kwargs.get("force_refresh")))
        return orig_fetch(**kwargs)

    monkeypatch.setattr(esi_hangar_sync_service, "fetch_and_group_esi_inventory", _spy_fetch)
    res = esi_hangar_sync_service.sync_single_bound_hangar(7, kind="blueprints", force=True, refresh_snapshot=False)
    assert res["ok"] is True
    assert fetched_flags == [True]
    assert ("corp", 980001) in invalidated_calls
    assert ("corp", 1001) not in invalidated_calls
