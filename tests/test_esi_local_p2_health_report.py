"""P2 本地数据与 ESI 衔接健康度诊断报告与期初成本导入/撤回回归测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from services.esi import esi_reconcile_service
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.market import financial_cost_bridge
from services.storage import esi_blueprint_reconcile, hangar_service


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


def test_health_report_detects_all_five_dimensions_and_opening_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "user.db"
    cfg_path = tmp_path / "hangar_config.json"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            """
            CREATE TABLE hangars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                notes TEXT DEFAULT '',
                solar_system_id INTEGER,
                facility_type TEXT,
                facility_tax REAL,
                rigs TEXT
            );
            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hangar_id INTEGER NOT NULL,
                type_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                cost_price REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE user_blueprints (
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
            CREATE TABLE production_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_type_id INTEGER NOT NULL,
                status TEXT DEFAULT 'pending'
            );
            CREATE TABLE esi_industry_jobs (
                job_id INTEGER PRIMARY KEY,
                product_type_id INTEGER NOT NULL,
                status TEXT DEFAULT 'active'
            );
            CREATE TABLE plan_esi_job_bindings (
                job_id INTEGER PRIMARY KEY,
                plan_id INTEGER NOT NULL
            );
            INSERT INTO hangars (id, name) VALUES (1, '旧手工仓'), (2, 'ESI 同步仓');
            INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 34, 1000, 5.2);
            INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, cost_per_run)
                VALUES (1, 1, 687, 0, 10, 20, 5, 1, 100000.0);
            INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, esi_item_id, notes)
                VALUES (2, 1, 687, 0, 10, 20, 5, 1, 90001, 'ESI:personal:Hangar:id=90001');
            INSERT INTO production_plans (id, product_type_id, status) VALUES (10, 587, 'pending');
            INSERT INTO production_plans (id, product_type_id, status) VALUES (11, 588, 'in_progress');
            INSERT INTO esi_industry_jobs (job_id, product_type_id, status) VALUES (700, 587, 'active');
            """
        )
        for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()

    fake = _FakeContainer(db_path)
    monkeypatch.setattr("core.container.get_container", lambda: fake)
    monkeypatch.setattr(financial_cost_bridge, "get_container", lambda: fake)
    monkeypatch.setattr(esi_blueprint_reconcile, "get_container", lambda: fake)
    monkeypatch.setattr(hangar_service, "_default_db", lambda: fake.db)
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    hangar_service.save_hangar_esi_binding(2, {"mode": "personal", "char_id": 1001, "location_id": 60003760})
    monkeypatch.setattr(
        esi_reconcile_service.char_config_resolver,
        "load_all_data",
        lambda: {"characters": {"Meyer": {"skills": {}}, "小号昵称": {"skills": {}}}},
    )
    monkeypatch.setattr(
        esi_reconcile_service.esi_oauth_tokens,
        "list_token_rows",
        lambda: [{"character_id": 1001, "character_name": "meyer"}],
    )

    rep = esi_reconcile_service.get_esi_local_health_report()
    assert rep["ok"] is True
    assert rep["esi_configured"] is True
    assert rep["characters"]["auto_matchable_count"] == 1
    assert rep["characters"]["unlinked_local_count"] == 1
    assert rep["manual_hangars"]["esi_bound_count"] == 1
    assert rep["manual_hangars"]["manual_with_stock_count"] == 1
    assert rep["duplicate_blueprints"]["duplicate_count"] == 1
    assert rep["industry_plans"]["unbound_active_plans"] == 1
    assert rep["industry_plans"]["pending_started_count"] == 1
    assert rep["ledger_costs"]["local_cost_item_count"] == 1
    assert rep["ledger_costs"]["opening_lots_count"] == 0
    assert rep["issue_count"] == 5

    # 导入并撤回期初成本后，报告计数正确更新
    imp = financial_cost_bridge.import_local_inventory_opening_lots()
    assert imp["imported"] == 1
    rep_after = esi_reconcile_service.get_esi_local_health_report()
    assert rep_after["ledger_costs"]["opening_lots_count"] == 1
    assert rep_after["issue_count"] == 4

    clr = financial_cost_bridge.clear_local_inventory_opening_lots()
    assert clr["removed"] == 1
    rep_cleared = esi_reconcile_service.get_esi_local_health_report()
    assert rep_cleared["ledger_costs"]["opening_lots_count"] == 0
