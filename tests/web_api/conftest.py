"""Web/FastAPI 专属测试共享夹具（独立于桌面 UI 测试，不依赖桌面 UI 控件）。"""

from __future__ import annotations

import sqlite3
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api import app as api_app
from api import events as api_events
from services.ai import ai_settings
from services.esi import char_config_resolver
from services.infra import database_manager, db_backup, schema_migrations, user_settings
from services.infra.event_bus import get_event_bus
from services.infra.schema_migrations import DB_SCHEMA_VERSIONS, ensure_schema
from services.market import trade_cart_service

# 最小 1x1 合法 PNG 字节
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00"
    b"\x01\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _init_minimal_ref_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            zh_name TEXT,
            en_name TEXT,
            en_group_name TEXT,
            zh_group_name TEXT,
            en_market_group_name TEXT,
            zh_market_group_name TEXT,
            volume REAL DEFAULT 1.0,
            iconID INTEGER,
            meta_group_id INTEGER DEFAULT 1,
            market_group_id INTEGER,
            group_id INTEGER,
            category_id INTEGER,
            portion_size INTEGER DEFAULT 1
        );
        CREATE TABLE industry_system_costs (
            solar_system_id INTEGER,
            activity TEXT,
            cost_index REAL
        );
        CREATE TABLE market_tree (
            market_group_id INTEGER PRIMARY KEY,
            parent_group_id INTEGER,
            zh_name TEXT,
            en_name TEXT
        );
        CREATE TABLE industry_systems (
            solar_system_id INTEGER PRIMARY KEY,
            solar_system_name TEXT,
            region_id INTEGER,
            security REAL
        );
        CREATE TABLE industry_facilities (
            facility_id INTEGER PRIMARY KEY,
            name TEXT,
            solar_system_id INTEGER,
            region_id INTEGER,
            type_id INTEGER
        );
        CREATE TABLE item_dogma (
            type_id INTEGER PRIMARY KEY,
            dogma_attrs TEXT
        );
        CREATE TABLE systems (
            system_id INTEGER PRIMARY KEY,
            system_name TEXT,
            region_id INTEGER,
            security_status REAL
        );
        CREATE TABLE solar_system (
            solar_system_id INTEGER PRIMARY KEY,
            solar_system_name TEXT,
            region_id INTEGER,
            security REAL
        );
        CREATE TABLE reprocessing_materials (
            type_id INTEGER,
            material_type_id INTEGER,
            quantity INTEGER
        );
        INSERT INTO reprocessing_materials VALUES (587, 34, 1000);
        INSERT INTO systems VALUES (30000142, 'Jita', 10000002, 0.95);
        INSERT INTO systems VALUES (30002187, 'Amarr', 10000043, 1.0);
        INSERT INTO solar_system VALUES (30000142, 'Jita', 10000002, 0.95);
        INSERT INTO solar_system VALUES (30002187, 'Amarr', 10000043, 1.0);
        INSERT INTO market_tree VALUES (4, NULL, '舰船', 'Ships');
        INSERT INTO market_tree VALUES (19, NULL, '贸易货物', 'Trade Goods');
        INSERT INTO market_tree VALUES (100, 4, '护卫舰', 'Frigates');
        INSERT INTO item (type_id, zh_name, en_name, en_group_name, zh_group_name, volume, market_group_id, category_id, portion_size)
            VALUES (34, '三钛合金', 'Tritanium', 'Mineral', '矿物', 0.01, 19, 4, 1);
        INSERT INTO item (type_id, zh_name, en_name, en_group_name, zh_group_name, volume, market_group_id, category_id, portion_size)
            VALUES (35, '类银超金属', 'Pyerite', 'Mineral', '矿物', 0.01, 19, 4, 1);
        INSERT INTO item (type_id, zh_name, en_name, en_group_name, zh_group_name, volume, market_group_id, category_id, portion_size)
            VALUES (587, '裂谷级', 'Rifter', 'Frigate', '护卫舰', 27500, 100, 6, 1);
        INSERT INTO item (type_id, zh_name, en_name, en_group_name, zh_group_name, volume, market_group_id, category_id, portion_size)
            VALUES (787, '裂谷级蓝图', 'Rifter Blueprint', 'Frigate Blueprint', '护卫舰蓝图', 0.01, NULL, 9, 1);
        INSERT INTO industry_systems VALUES (30000142, 'Jita', 10000002, 0.95);
        INSERT INTO industry_systems VALUES (30002187, 'Amarr', 10000043, 1.0);
        INSERT INTO industry_system_costs VALUES (30000142, 'manufacturing', 0.04);
        """
    )
    conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSIONS['ref']}")
    conn.commit()
    conn.close()


def _init_minimal_mkt_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE market_prices (
            type_id INTEGER,
            region_id INTEGER,
            buy_price REAL,
            sell_price REAL,
            adjusted_price REAL DEFAULT 0.0,
            buy_volume INTEGER DEFAULT 0,
            sell_volume INTEGER DEFAULT 0,
            fetch_time TEXT
        );
        CREATE TABLE market_volume_snapshots (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            buy_price REAL DEFAULT 0,
            sell_price REAL DEFAULT 0,
            buy_volume BIGINT DEFAULT 0,
            sell_volume BIGINT DEFAULT 0,
            PRIMARY KEY (type_id, region_id, date)
        );
        CREATE TABLE price_history (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            average REAL DEFAULT 0,
            highest REAL DEFAULT 0,
            lowest REAL DEFAULT 0,
            volume INTEGER DEFAULT 0,
            order_count INTEGER DEFAULT 0,
            fetched_at TEXT,
            etag TEXT,
            PRIMARY KEY (type_id, region_id, date)
        );
        INSERT INTO market_prices VALUES (34, 10000002, 4.0, 5.0, 4.5, 100000, 100000, '2026-12-24 04:50:00');
        INSERT INTO market_prices VALUES (35, 10000002, 8.0, 10.0, 9.0, 50000, 50000, '2026-12-24 04:50:00');
        INSERT INTO market_prices VALUES (587, 10000002, 350000, 400000, 380000, 120, 80, '2026-12-24 04:50:00');
        INSERT INTO market_prices VALUES (587, 10000043, 390000, 450000, 410000, 40, 30, '2026-12-24 04:50:00');
        INSERT INTO market_prices VALUES (34, 10000043, 6.0, 7.0, 6.5, 80000, 90000, '2026-12-24 04:50:00');
        """
    )
    conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSIONS['mkt']}")
    conn.commit()
    conn.close()


def _init_minimal_bp_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE blueprint_activities (
            blueprint_type_id INTEGER,
            activity TEXT,
            time INTEGER,
            max_production_limit INTEGER DEFAULT 10
        );
        CREATE TABLE blueprint_products (
            blueprint_type_id INTEGER,
            activity TEXT,
            product_type_id INTEGER,
            quantity INTEGER
        );
        CREATE TABLE blueprint_materials (
            blueprint_type_id INTEGER,
            activity TEXT,
            material_type_id INTEGER,
            quantity INTEGER,
            wastefactor INTEGER DEFAULT 10
        );
        CREATE TABLE blueprint_skills (
            blueprint_type_id INTEGER,
            activity TEXT,
            skill_type_id INTEGER,
            level INTEGER,
            PRIMARY KEY (blueprint_type_id, activity, skill_type_id)
        );
        INSERT INTO blueprint_activities VALUES (787, 'manufacturing', 3600, 10);
        INSERT INTO blueprint_activities VALUES (787, 'copying', 1800, 10);
        INSERT INTO blueprint_activities VALUES (787, 'research_material', 2400, 10);
        INSERT INTO blueprint_activities VALUES (787, 'research_time', 2400, 10);
        INSERT INTO blueprint_products VALUES (787, 'manufacturing', 587, 1);
        INSERT INTO blueprint_materials VALUES (787, 'manufacturing', 34, 20000, 10);
        INSERT INTO blueprint_materials VALUES (787, 'manufacturing', 35, 10000, 10);
        """
    )
    conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSIONS['bp']}")
    conn.commit()
    conn.close()


@pytest.fixture
def isolated_web_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[dict[str, Any]]:
    """构造完全隔离的 Web/API 测试环境（4 库 + 配置文件 + 图标目录 + TestClient）。"""
    db_dir = tmp_path / "database"
    data_dir = tmp_path / "data"
    icon_dir = data_dir / "caches" / "icons"
    backup_dir = db_dir / "backups" / "user"
    db_dir.mkdir(parents=True, exist_ok=True)
    icon_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    ref_db = db_dir / "reference.db"
    mkt_db = db_dir / "market.db"
    bp_db = db_dir / "blueprint.db"
    usr_db = db_dir / "user.db"

    _init_minimal_ref_db(ref_db)
    _init_minimal_mkt_db(mkt_db)
    _init_minimal_bp_db(bp_db)

    # 先创建空 user.db（置版本 0）并把 schema_migrations 指向临时库，再运行正式迁移建齐全部用户表
    conn = sqlite3.connect(str(usr_db))
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    conn.close()

    # 写入测试图标
    (icon_dir / "34.png").write_bytes(TINY_PNG)

    db_map = {"ref": str(ref_db), "mkt": str(mkt_db), "bp": str(bp_db), "user": str(usr_db)}
    fresh_db = database_manager.DatabaseManager()

    monkeypatch.setattr(schema_migrations, "_DB_PATH_MAP", db_map)
    monkeypatch.setattr(database_manager, "DB_PATH_MAP", db_map)
    monkeypatch.setattr(database_manager, "_db_manager", fresh_db)
    mig_res = ensure_schema("user")
    assert not mig_res.get("failed"), f"临时 user.db 迁移失败: {mig_res}"
    from services.repositories.plan_repository import PlanRepository

    PlanRepository(fresh_db).ensure_table()
    monkeypatch.setattr(user_settings, "SETTINGS_PATH", str(data_dir / "settings.json"))
    monkeypatch.setattr(char_config_resolver, "char_config_path", lambda: str(data_dir / "char_config.json"))
    monkeypatch.setattr(trade_cart_service, "trade_cart_file", lambda: str(data_dir / "trade_cart.json"))
    monkeypatch.setattr(db_backup, "backup_dir", lambda: str(backup_dir))
    if hasattr(ai_settings, "ai_config_path"):
        monkeypatch.setattr(ai_settings, "ai_config_path", lambda: str(data_dir / "ai_config.json"))
    import api.routes.contract_trade as ct_route

    monkeypatch.setattr(ct_route._cart, "_path", str(data_dir / "trade_cart.json"))
    ct_route._cart._items = []
    ct_route._cart._groups = []
    if hasattr(ct_route._cart, "_loaded"):
        ct_route._cart._loaded = False

    # 补齐路径模块中的图标目录引用（若 api.app 已导入 ICON_DIR）
    import core.paths as core_paths

    monkeypatch.setattr(core_paths, "ICON_DIR", str(icon_dir))
    monkeypatch.setattr(core_paths, "icon_cache_dir", lambda: str(icon_dir))
    if hasattr(api_app, "ICON_DIR"):
        monkeypatch.setattr(api_app, "ICON_DIR", str(icon_dir))
    from api.routes.query import _common as query_common

    monkeypatch.setattr(query_common, "_ICON_PRESENT_IDS", set())
    monkeypatch.setattr(query_common, "_ICON_CACHE_LOADED_AT", 0.0)

    # 替换 api.routes.system / api.scheduler / bootstrap 等模块级 USR_DB_PATH 引用
    import api.routes.system as sys_route

    if hasattr(sys_route, "USR_DB_PATH"):
        monkeypatch.setattr(sys_route, "USR_DB_PATH", str(usr_db))

    # 清空 bootstrap 容器缓存，确保指向 fresh_db
    import bootstrap.container as bc

    if hasattr(bc, "_container"):
        monkeypatch.setattr(bc, "_container", None)

    # 收集事件总线与 SSE 广播
    bus_events: list[tuple[str, dict[str, Any]]] = []
    sse_events: list[tuple[str, dict[str, Any]]] = []

    orig_publish = api_events.publish_event

    def _capture_sse(name: str, payload: dict[str, Any] | None = None) -> None:
        sse_events.append((name, dict(payload or {})))
        orig_publish(name, payload)

    monkeypatch.setattr(api_events, "publish_event", _capture_sse)
    for evt_mod in ("api.routes.contract_trade", "api.routes.system", "api.routes.industry", "api.routes.inventory"):
        mod = sys.modules.get(evt_mod)
        if mod is not None and hasattr(mod, "publish_event"):
            monkeypatch.setattr(mod, "publish_event", _capture_sse)

    bus = get_event_bus()
    from services.infra.event_bus import (
        EVENT_CHAR_CONFIG_CHANGED,
        EVENT_HANGAR_CONFIG_CHANGED,
        EVENT_INVENTORY_CHANGED,
        EVENT_PLANS_CHANGED,
        EVENT_PRICES_UPDATED,
        EVENT_WATCHLIST_CHANGED,
    )

    unsubs = []

    def _make_bus_handler(event_name: str):
        return lambda payload: bus_events.append((event_name, dict(payload or {})))

    for evt_name in (
        EVENT_PRICES_UPDATED,
        EVENT_INVENTORY_CHANGED,
        EVENT_PLANS_CHANGED,
        EVENT_HANGAR_CONFIG_CHANGED,
        EVENT_CHAR_CONFIG_CHANGED,
        EVENT_WATCHLIST_CHANGED,
    ):
        unsubs.append(bus.subscribe(evt_name, _make_bus_handler(evt_name)))

    # 避免 FastAPI lifespan 启动后台定时线程
    app = api_app.create_app(web_dist=tmp_path / "no_dist")
    client = TestClient(app)

    try:
        yield {
            "client": client,
            "tmp_path": tmp_path,
            "db": fresh_db,
            "db_map": db_map,
            "icon_dir": icon_dir,
            "backup_dir": backup_dir,
            "data_dir": data_dir,
            "bus_events": bus_events,
            "sse_events": sse_events,
        }
    finally:
        for unsub in unsubs:
            if callable(unsub):
                unsub()
        fresh_db.close_all()
