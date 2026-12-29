"""旧版 user.db 升级迁移回归门禁 — 用纯 SQL 构造早期库并验证完整升级链路与 API 只读可用性。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from services.infra import database_manager, schema_migrations


def _build_legacy_v1_user_db(db_path: Path) -> None:
    """在临时路径用纯 SQL 构造 PRAGMA user_version=1 的早期 user.db 样本。"""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        conn.executescript(
            """
            PRAGMA user_version = 1;

            CREATE TABLE hangars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hangar_id INTEGER NOT NULL,
                type_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                cost_price REAL DEFAULT 0,
                created_at TEXT
            );

            CREATE TABLE user_blueprints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hangar_id INTEGER NOT NULL,
                blueprint_type_id INTEGER NOT NULL,
                is_bpo INTEGER NOT NULL DEFAULT 1,
                me_level INTEGER NOT NULL DEFAULT 0,
                te_level INTEGER NOT NULL DEFAULT 0,
                runs INTEGER NOT NULL DEFAULT 1,
                quantity INTEGER NOT NULL DEFAULT 1,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE production_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_type_id INTEGER NOT NULL,
                product_name TEXT,
                blueprint_type_id INTEGER,
                runs INTEGER DEFAULT 1,
                parallels INTEGER DEFAULT 1,
                me_level INTEGER DEFAULT 0,
                te_level INTEGER DEFAULT 0,
                mat_hub TEXT DEFAULT 'Jita',
                sell_hub TEXT DEFAULT 'Jita',
                facility TEXT DEFAULT '',
                char_name TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                profit REAL DEFAULT 0,
                margin REAL DEFAULT 0,
                score REAL DEFAULT 0,
                material_cost REAL DEFAULT 0,
                created_at TEXT,
                started_at TEXT,
                completed_at TEXT
            );

            INSERT INTO hangars (id, name, notes) VALUES (1, 'Jita Main', 'legacy hangar');
            INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at)
            VALUES
                (1, 34, 150000, 4.5, '2025-01-01T00:00:00'),
                (1, 35, 42000, 12.0, '2025-01-01T00:00:00');

            INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes)
            VALUES
                (1, 687, 1, 10, 20, -1, 1, 'legacy bpo'),
                (1, 11568, 0, 2, 4, 10, 2, 'legacy bpc');

            INSERT INTO production_plans (
                id, product_type_id, product_name, blueprint_type_id, runs, parallels,
                me_level, te_level, status, profit, margin, material_cost, created_at
            )
            VALUES
                (101, 587, 'Rifter', 687, 5, 1, 10, 20, 'pending', 125000.0, 0.18, 500000.0, '2025-01-02T00:00:00'),
                (102, 620, 'Osprey', 621, 2, 1, 8, 16, 'ready', 450000.0, 0.22, 1200000.0, '2025-01-03T00:00:00');
            """
        )
        conn.commit()
    finally:
        conn.close()


def _build_minimal_support_dbs(db_dir: Path) -> None:
    """构造最小 reference/blueprint/market 表结构，模拟老玩家本地配套基础库。"""
    ref_conn = sqlite3.connect(str(db_dir / "reference.db"), timeout=30.0)
    try:
        ref_conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS item (
                type_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT,
                name TEXT,
                volume REAL DEFAULT 1.0,
                market_group_id INTEGER
            );
            INSERT OR IGNORE INTO item (type_id, zh_name, en_name, name, volume) VALUES
                (34, '三钛合金', 'Tritanium', '三钛合金', 0.01),
                (35, '类银超金属', 'Pyerite', '类银超金属', 0.01),
                (587, '裂谷级', 'Rifter', '裂谷级', 27289.0),
                (620, '鱼鹰级', 'Osprey', '鱼鹰级', 115000.0);
            """
        )
        ref_conn.commit()
    finally:
        ref_conn.close()

    bp_conn = sqlite3.connect(str(db_dir / "blueprint.db"), timeout=30.0)
    try:
        bp_conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS blueprint_products (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                product_type_id INTEGER,
                quantity INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS blueprint_activities (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                time INTEGER DEFAULT 600
            );
            CREATE TABLE IF NOT EXISTS blueprint_materials (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                material_type_id INTEGER,
                quantity INTEGER DEFAULT 1,
                wastefactor REAL DEFAULT 0.1
            );
            """
        )
        bp_conn.commit()
    finally:
        bp_conn.close()

    mkt_conn = sqlite3.connect(str(db_dir / "market.db"), timeout=30.0)
    try:
        mkt_conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS market_prices (
                region_id INTEGER,
                type_id INTEGER,
                sell_price REAL DEFAULT 0,
                buy_price REAL DEFAULT 0,
                sell_volume INTEGER DEFAULT 0,
                buy_volume INTEGER DEFAULT 0,
                adjusted_price REAL DEFAULT 0,
                fetch_time TEXT
            );
            """
        )
        mkt_conn.commit()
    finally:
        mkt_conn.close()


def test_legacy_user_db_migrates_cleanly_and_preserves_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """早期 v1 user.db 必须无异常升至最新版本，100% 保留业务记录且接口不报 500。"""
    app_root = tmp_path / "legacy_player_root"
    user_db = app_root / "database" / "user.db"
    _build_legacy_v1_user_db(user_db)
    _build_minimal_support_dbs(app_root / "database")

    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(app_root))
    for alias, filename in (
        ("ref", "reference.db"),
        ("mkt", "market.db"),
        ("user", "user.db"),
        ("bp", "blueprint.db"),
    ):
        target = str(app_root / "database" / filename)
        monkeypatch.setitem(schema_migrations._DB_PATH_MAP, alias, target)
        monkeypatch.setitem(database_manager.DB_PATH_MAP, alias, target)

    result = schema_migrations.ensure_schema("user")
    assert result.get("failed") is not True, f"迁移失败: {result}"
    assert result["before"] == 1
    assert result["after"] == schema_migrations.DB_SCHEMA_VERSIONS["user"]
    assert (app_root / "database" / "backups").exists()

    conn = sqlite3.connect(str(user_db), timeout=30.0)
    try:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        assert version == schema_migrations.DB_SCHEMA_VERSIONS["user"]

        hangar_rows = conn.execute("SELECT id, name, notes FROM hangars").fetchall()
        assert hangar_rows == [(1, "Jita Main", "legacy hangar")]

        inv_rows = conn.execute("SELECT type_id, quantity FROM inventory_items ORDER BY type_id").fetchall()
        assert inv_rows == [(34, 150000), (35, 42000)]

        bp_rows = conn.execute(
            "SELECT blueprint_type_id, is_bpo, runs, cost_per_run FROM user_blueprints ORDER BY blueprint_type_id"
        ).fetchall()
        assert bp_rows == [(687, 1, 0, 0.0), (11568, 0, 10, 0.0)]

        plan_rows = conn.execute(
            "SELECT id, product_type_id, product_name, status, facility_cost_mult FROM production_plans ORDER BY id"
        ).fetchall()
        assert plan_rows == [
            (101, 587, "裂谷级", "pending", 1.0),
            (102, 620, "鱼鹰级", "ready", 1.0),
        ]

        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        for expected_table in ("plan_blueprint_bindings", "esi_tokens", "open_orders", "kv_settings"):
            assert expected_table in tables
    finally:
        conn.close()

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.ensure_deferred_routes()
        for path in ("/api/system/hangars", "/api/inventory/items", "/api/industry/plans"):
            resp = client.get(path)
            assert resp.status_code < 500, f"{path} 返回 {resp.status_code}: {resp.text[:200]}"
