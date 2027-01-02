"""P0 本地数据与 ESI 无缝衔接核心回归测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from core.container import get_container
from services.esi import esi_wallet_archive
from services.industry import esi_job_sync_service
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.market import financial_cost_bridge, financial_ledger_enrichment
from services.storage import esi_blueprint_reconcile, hangar_service


def _init_user_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS hangars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                notes TEXT DEFAULT '',
                solar_system_id INTEGER,
                facility_type TEXT,
                facility_tax REAL,
                rigs TEXT
            );
            CREATE TABLE IF NOT EXISTS inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hangar_id INTEGER NOT NULL,
                type_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                cost_price REAL NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS inventory_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT UNIQUE,
                hangar_id INTEGER NOT NULL,
                type_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                qty_delta INTEGER NOT NULL,
                unit_cost REAL NOT NULL DEFAULT 0,
                source TEXT DEFAULT '',
                note TEXT DEFAULT '',
                occurred_at TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS user_blueprints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hangar_id INTEGER NOT NULL,
                blueprint_type_id INTEGER NOT NULL,
                is_bpo INTEGER NOT NULL DEFAULT 0,
                me_level INTEGER NOT NULL DEFAULT 0,
                te_level INTEGER NOT NULL DEFAULT 0,
                runs INTEGER NOT NULL DEFAULT 0,
                quantity INTEGER NOT NULL DEFAULT 1,
                notes TEXT DEFAULT '',
                cost_per_run REAL NOT NULL DEFAULT 0,
                esi_item_id INTEGER,
                esi_source TEXT
            );
            CREATE TABLE IF NOT EXISTS production_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_type_id INTEGER NOT NULL,
                product_name TEXT DEFAULT '',
                blueprint_type_id INTEGER,
                runs INTEGER DEFAULT 1,
                parallels INTEGER DEFAULT 1,
                me_level INTEGER DEFAULT 0,
                te_level INTEGER DEFAULT 0,
                activity TEXT DEFAULT 'manufacturing',
                status TEXT DEFAULT 'pending',
                mat_hangar_id INTEGER,
                deposit_hangar_id INTEGER,
                solar_system_id INTEGER,
                facility TEXT,
                char_name TEXT DEFAULT '',
                assigned_blueprint_id INTEGER,
                material_short TEXT DEFAULT '',
                deducted_materials TEXT DEFAULT '',
                material_cost_snapshot TEXT DEFAULT '',
                installation_fee REAL DEFAULT 0,
                started_at TEXT,
                completed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS plan_blueprint_bindings (
                plan_id INTEGER NOT NULL,
                blueprint_id INTEGER NOT NULL,
                runs_used INTEGER DEFAULT 1,
                PRIMARY KEY (plan_id, blueprint_id)
            );
            CREATE TABLE IF NOT EXISTS plan_esi_job_bindings (
                job_id INTEGER PRIMARY KEY,
                plan_id INTEGER NOT NULL,
                bind_mode TEXT DEFAULT 'manual',
                created_at TEXT DEFAULT ''
            );
            """
        )
        for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()


class _FakeDB:
    def __init__(self, user_db_path: Path) -> None:
        self._user = str(user_db_path)

    def connect(self, alias: str, *_args: Any, **_kwargs: Any):
        assert alias == "user"
        conn = sqlite3.connect(self._user)
        conn.row_factory = sqlite3.Row
        return _ConnCtx(conn)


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


class _FakeContainer:
    def __init__(self, user_db_path: Path) -> None:
        self.db = _FakeDB(user_db_path)


@pytest.fixture
def isolated_user_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "user.db"
    cfg_path = tmp_path / "hangar_config.json"
    _init_user_db(db_path)
    fake = _FakeContainer(db_path)
    monkeypatch.setattr(financial_cost_bridge, "get_container", lambda: fake)
    monkeypatch.setattr(esi_wallet_archive, "get_container", lambda: fake)
    monkeypatch.setattr(esi_blueprint_reconcile, "get_container", lambda: fake)
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    monkeypatch.setattr(
        "services.market.financial_ledger_service.get_container",
        lambda: fake,
    )
    monkeypatch.setattr(
        "services.storage.esi_hangar_sync_service.get_container",
        lambda: fake,
    )
    _ = get_container
    return db_path


def test_is_esi_bound_hangar_and_local_plan_cost_lot(isolated_user_db: Path) -> None:
    hangar_service.save_hangar_esi_binding(
        1, {"mode": "personal", "char_id": 1001, "location_id": 60003760, "location_flag": "Hangar"}
    )
    assert financial_cost_bridge.is_esi_bound_hangar(1) is True
    assert financial_cost_bridge.is_esi_bound_hangar(2) is False

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        assert financial_cost_bridge.record_local_plan_cost_lot(
            conn,
            plan_id=42,
            product_type_id=587,
            quantity=10,
            unit_cost=125000.0,
            installation_fee=5000.0,
        )
        # 幂等覆写
        assert financial_cost_bridge.record_local_plan_cost_lot(
            conn,
            plan_id=42,
            product_type_id=587,
            quantity=10,
            unit_cost=130000.0,
            installation_fee=6000.0,
        )
        conn.commit()
        rows = conn.execute(
            "SELECT source_kind, unit_cost, included_job_tax FROM cost_lot_entries WHERE source_ref_id = 42"
        ).fetchall()
        assert rows == [("local_plan_output", 130000.0, 6000.0)]
    finally:
        conn.close()


def test_import_and_clear_local_inventory_opening_lots(isolated_user_db: Path) -> None:
    conn = sqlite3.connect(str(isolated_user_db))
    try:
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 34, 100, 4.0)")
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (2, 34, 300, 8.0)")
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 35, 10, 0.0)")
        conn.execute(
            "INSERT INTO wallet_transactions_archive "
            "(owner_type, owner_id, division, transaction_id, date_iso, type_id, quantity, unit_price, is_buy) "
            "VALUES ('character', 1001, 1, 9001, '2026-12-01T12:00:00Z', 34, 50, 10.0, 0)"
        )
        conn.commit()
    finally:
        conn.close()

    res = financial_cost_bridge.import_local_inventory_opening_lots()
    assert res["ok"] is True
    assert res["imported"] == 1
    assert res["occurred_at"] == "2026-12-01T11:59:59Z"

    costs = financial_cost_bridge.lookup_ledger_unit_costs({34, 35})
    assert costs[34] == pytest.approx(7.0)
    assert 35 not in costs

    cleared = financial_cost_bridge.clear_local_inventory_opening_lots()
    assert cleared == {"ok": True, "removed": 1}


def test_esi_sync_backfills_zero_cost_from_ledger(isolated_user_db: Path) -> None:
    from services.storage.esi_hangar_sync_service import apply_items_preserve_cost

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        conn.execute(
            "INSERT INTO cost_lot_entries "
            "(owner_type, owner_id, type_id, quantity, unit_cost, source_kind, source_ref_id, occurred_at) "
            "VALUES ('character', 1001, 34, 1000, 5.5, 'market_buy', 1, '2026-12-01T00:00:00Z')"
        )
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 34, 100, 0.0)")
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 35, 50, 9.9)")
        conn.commit()
    finally:
        conn.close()

    applied = apply_items_preserve_cost(1, {34: 250, 35: 80}, "full")
    assert applied == 2

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        rows = dict(conn.execute("SELECT type_id, cost_price FROM inventory_items WHERE hangar_id = 1").fetchall())
        assert rows[34] == pytest.approx(5.5)
        assert rows[35] == pytest.approx(9.9)
    finally:
        conn.close()


def test_blueprint_smart_reconcile_claims_bpc_and_upgraded_bpo(
    isolated_user_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.storage import blueprint_inventory_service

    def _fake_update(bp_id: int, *, conn: sqlite3.Connection, **kwargs: Any) -> bool:
        conn.execute(
            "UPDATE user_blueprints SET is_bpo=?, me_level=?, te_level=?, runs=?, quantity=?, notes=? WHERE id=?",
            (
                1 if kwargs.get("is_bpo") else 0,
                int(kwargs.get("me_level") or 0),
                int(kwargs.get("te_level") or 0),
                int(kwargs.get("runs") or 0),
                int(kwargs.get("quantity") or 1),
                str(kwargs.get("notes") or ""),
                int(bp_id),
            ),
        )
        return True

    def _fake_add(**kwargs: Any) -> int:
        c = kwargs["conn"]
        cur = c.execute(
            "INSERT INTO user_blueprints "
            "(hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                int(kwargs["hangar_id"]),
                int(kwargs["blueprint_type_id"]),
                1 if kwargs["is_bpo"] else 0,
                int(kwargs["me_level"]),
                int(kwargs["te_level"]),
                int(kwargs["runs"]),
                int(kwargs["quantity"]),
                str(kwargs["notes"]),
                float(kwargs.get("cost_per_run") or 0.0),
            ),
        )
        return int(cur.lastrowid or 0)

    monkeypatch.setattr(blueprint_inventory_service, "update_blueprint", _fake_update)
    monkeypatch.setattr(blueprint_inventory_service, "add_blueprint", _fake_add)

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        # 手工 BPC（带成本和绑定）
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, cost_per_run) "
            "VALUES (10, 1, 687, 0, 10, 20, 5, 1, 250000.0)"
        )
        # 手工 BPO（ME8 TE16，研究升级后 ESI 为 ME10 TE20）
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, cost_per_run) "
            "VALUES (11, 1, 787, 1, 8, 16, 0, 1, 0.0)"
        )
        conn.execute("INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (99, 10, 5)")
        conn.commit()
    finally:
        conn.close()

    applied, skipped = esi_blueprint_reconcile.apply_blueprints_smart_reconcile(
        hangar_id=1,
        scope="personal",
        mode="full",
        chosen_groups=[
            {
                "division": "Hangar",
                "items": [
                    {
                        "item_id": 50001,
                        "blueprint_type_id": 687,
                        "is_bpo": False,
                        "me_level": 10,
                        "te_level": 20,
                        "runs": 5,
                        "quantity": 1,
                    },
                    {
                        "item_id": 50002,
                        "blueprint_type_id": 787,
                        "is_bpo": True,
                        "me_level": 10,
                        "te_level": 20,
                        "runs": 0,
                        "quantity": 1,
                    },
                ],
            }
        ],
    )
    assert applied == 2
    assert skipped == 0

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        rows = conn.execute(
            "SELECT id, me_level, te_level, cost_per_run, esi_item_id FROM user_blueprints ORDER BY id"
        ).fetchall()
        assert len(rows) == 2
        assert rows[0] == (10, 10, 20, 250000.0, 50001)
        assert rows[1] == (11, 10, 20, 0.0, 50002)
        bind = conn.execute("SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = 99").fetchone()
        assert bind == (10,)
    finally:
        conn.close()


def test_dedup_merge_duplicate_blueprints_migrates_bindings(isolated_user_db: Path) -> None:
    conn = sqlite3.connect(str(isolated_user_db))
    try:
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, cost_per_run) "
            "VALUES (1, 1, 687, 0, 10, 20, 5, 1, 180000.0)"
        )
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, cost_per_run, esi_item_id, notes) "
            "VALUES (2, 1, 687, 0, 10, 20, 5, 1, 0.0, 99999, 'ESI:personal:Hangar:id=99999')"
        )
        conn.execute("INSERT INTO production_plans (id, product_type_id, assigned_blueprint_id) VALUES (7, 587, 1)")
        conn.execute("INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (7, 1, 5)")
        conn.commit()
    finally:
        conn.close()

    preview = esi_blueprint_reconcile.preview_and_merge_duplicate_blueprints(hangar_id=1, dry_run=True)
    assert preview["merged"] == 0
    assert len(preview["pairs"]) == 1

    done = esi_blueprint_reconcile.preview_and_merge_duplicate_blueprints(hangar_id=1, dry_run=False)
    assert done["merged"] == 1

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        rows = conn.execute("SELECT id, cost_per_run, esi_item_id FROM user_blueprints").fetchall()
        assert rows == [(2, 180000.0, 99999)]
        assert conn.execute("SELECT assigned_blueprint_id FROM production_plans WHERE id = 7").fetchone() == (2,)
        assert conn.execute("SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = 7").fetchone() == (2,)
    finally:
        conn.close()


def test_reconcile_detects_pending_started_in_game(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(esi_job_sync_service, "get_ignored_reconcile_keys", lambda: set())
    jobs = [
        {
            "job_id": 777,
            "product_type_id": 587,
            "blueprint_type_id": 687,
            "product_name": "裂谷级",
            "activity_id": 1,
            "status": "active",
        }
    ]
    plans = [
        {
            "id": 12,
            "product_type_id": 587,
            "product_name": "裂谷级",
            "activity": "manufacturing",
            "status": "pending",
        }
    ]
    diffs = esi_job_sync_service.reconcile_with_local(jobs, plans, {})
    assert any(
        d["kind"] == "pending_started_in_game" and d["plan_ids"] == [12] and d["job_ids"] == [777] for d in diffs
    )


def test_backfill_industrial_uses_bound_plan_snapshot(isolated_user_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = sqlite3.connect(str(isolated_user_db))
    try:
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, runs, parallels, activity, material_cost_snapshot, installation_fee, completed_at) "
            "VALUES (55, 587, 2, 1, 'manufacturing', ?, 1000.0, '2026-12-20T10:00:00Z')",
            (json.dumps({"total": 200000.0, "unit": {}}),),
        )
        conn.execute("INSERT INTO plan_esi_job_bindings (job_id, plan_id) VALUES (888, 55)")
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(financial_ledger_enrichment, "get_container", lambda: _FakeContainer(isolated_user_db))
    monkeypatch.setattr("services.esi.esi_oauth_tokens.list_token_rows", lambda: [{"character_id": 1001}])
    monkeypatch.setattr(
        "services.esi.esi_oauth_resources.fetch_personal_industry_jobs",
        lambda _cid, include_completed=True: {
            "ok": True,
            "items": [
                {
                    "job_id": 888,
                    "blueprint_type_id": 687,
                    "product_type_id": 587,
                    "activity_id": 1,
                    "runs": 2,
                    "status": "delivered",
                    "end_date": "2026-12-20T10:00:00Z",
                }
            ],
        },
    )
    monkeypatch.setattr(financial_ledger_enrichment, "_load_bp_meta", lambda _ids: ({}, {}))
    monkeypatch.setattr(financial_ledger_enrichment, "_load_market_ref_prices_local", lambda _ids: {})

    res = financial_ledger_enrichment.backfill_industrial_cost_lots(include_corp=False)
    assert res["ok"] is True
    assert res["jobs_backfilled"] >= 1

    conn = sqlite3.connect(str(isolated_user_db))
    try:
        row = conn.execute(
            "SELECT source_kind, source_ref_id, quantity, unit_cost, included_job_tax FROM cost_lot_entries"
        ).fetchone()
        assert row == ("local_plan_output", 55, 2.0, 100500.0, 1000.0)
    finally:
        conn.close()
