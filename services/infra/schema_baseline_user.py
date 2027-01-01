"""user.db v29 单一洁净基线 DDL：供新安装、E2E 合成库与测试库共用，避免重放历史增量迁移。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS

USER_BASELINE_VERSION = 33

USER_BASELINE_DDL = """
CREATE TABLE IF NOT EXISTS hangars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    notes TEXT DEFAULT '',
    solar_system_id INTEGER DEFAULT NULL,
    facility_type TEXT DEFAULT NULL,
    facility_tax REAL DEFAULT NULL,
    rigs TEXT DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hangar_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 0,
    cost_price REAL DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY (hangar_id) REFERENCES hangars(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_blueprints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hangar_id INTEGER NOT NULL,
    blueprint_type_id INTEGER NOT NULL,
    is_bpo INTEGER NOT NULL DEFAULT 1,
    me_level INTEGER NOT NULL DEFAULT 0,
    te_level INTEGER NOT NULL DEFAULT 0,
    runs INTEGER NOT NULL DEFAULT 1,
    quantity INTEGER NOT NULL DEFAULT 1,
    notes TEXT DEFAULT '',
    cost_per_run REAL DEFAULT 0,
    esi_item_id INTEGER,
    esi_source TEXT,
    FOREIGN KEY (hangar_id) REFERENCES hangars(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS production_plans (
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
    completed_at TEXT,
    facility_cost_mult REAL DEFAULT 1.0,
    calculated_time REAL DEFAULT 0,
    notes TEXT DEFAULT '',
    group_number INTEGER DEFAULT 0,
    sub_level INTEGER DEFAULT 0,
    output_location TEXT DEFAULT '',
    market_margin REAL DEFAULT 0,
    personal_margin REAL DEFAULT 0,
    daily_output REAL DEFAULT 0,
    materials_ready INTEGER DEFAULT 0,
    iskph REAL DEFAULT 0,
    deposit_hangar_id INTEGER DEFAULT NULL,
    deposited INTEGER DEFAULT 0,
    assigned_blueprint_id INTEGER DEFAULT NULL,
    mat_hangar_id INTEGER DEFAULT NULL,
    material_short TEXT DEFAULT '',
    deducted_materials TEXT DEFAULT '',
    material_cost_snapshot TEXT DEFAULT '',
    solar_system_id INTEGER DEFAULT NULL,
    source_mother_ids TEXT DEFAULT '',
    component_parent_type_id INTEGER DEFAULT NULL,
    demand INTEGER DEFAULT 0,
    activity TEXT DEFAULT 'manufacturing',
    decryptor_type_id INTEGER DEFAULT NULL,
    success_rate REAL DEFAULT NULL,
    research_target_level INTEGER DEFAULT 0,
    actual_output_runs INTEGER DEFAULT NULL,
    bp_attempt_short INTEGER DEFAULT NULL,
    subitem_cost_snapshot TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS plan_blueprint_bindings (
    plan_id INTEGER NOT NULL,
    blueprint_id INTEGER NOT NULL,
    runs_used INTEGER DEFAULT 0,
    PRIMARY KEY (plan_id, blueprint_id)
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    sell_price REAL,
    buy_price REAL,
    snapshot_time TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(type_id, region_id, snapshot_time)
);

CREATE TABLE IF NOT EXISTS asset_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snap_date TEXT NOT NULL UNIQUE,
    total REAL DEFAULT 0,
    orders REAL DEFAULT 0,
    inventory REAL DEFAULT 0,
    wallet REAL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    line_value REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS open_orders (
    order_id INTEGER PRIMARY KEY,
    is_buy INTEGER DEFAULT 0,
    price REAL DEFAULT 0,
    volume_total INTEGER DEFAULT 0,
    volume_remain INTEGER DEFAULT 0,
    location_id INTEGER DEFAULT 0,
    location_name TEXT DEFAULT '',
    type_id INTEGER DEFAULT 0,
    type_name TEXT DEFAULT '',
    issued TEXT DEFAULT '',
    duration INTEGER DEFAULT 0,
    char_id INTEGER DEFAULT 0,
    is_corp INTEGER DEFAULT 0,
    imported_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    unit_cost REAL DEFAULT 0,
    escrow REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS order_events (
    order_id INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    outcome TEXT DEFAULT '',
    is_buy INTEGER DEFAULT 0,
    price REAL DEFAULT 0,
    volume INTEGER DEFAULT 0,
    delta REAL DEFAULT 0,
    type_id INTEGER DEFAULT 0,
    char_id INTEGER DEFAULT 0,
    unit_cost REAL DEFAULT 0,
    source TEXT DEFAULT 'esi',
    realized_profit REAL DEFAULT 0,
    PRIMARY KEY (order_id, applied_at)
);

CREATE TABLE IF NOT EXISTS esi_tokens (
    character_id INTEGER PRIMARY KEY,
    character_name TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    access_token TEXT,
    access_expires_at TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS watchlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL DEFAULT 10000002,
    note TEXT,
    price_threshold_buy REAL,
    price_threshold_sell REAL,
    volume_ratio_threshold REAL,
    min_net_spread_pct REAL,
    last_alert_at TEXT,
    last_buy_price REAL,
    last_sell_price REAL,
    added_price REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    buy_trigger_mode TEXT DEFAULT 'sell'
);

CREATE TABLE IF NOT EXISTS ai_trading_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    capital TEXT,
    focus TEXT,
    risk TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS ai_brief_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT,
    scope TEXT,
    category TEXT,
    direction TEXT,
    title TEXT,
    type_id INTEGER,
    item_name TEXT,
    base_price REAL
);

CREATE TABLE IF NOT EXISTS kv_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS esi_industry_jobs (
    job_id INTEGER PRIMARY KEY,
    source TEXT NOT NULL DEFAULT 'personal',
    character_id INTEGER,
    installer_id INTEGER,
    installer_name TEXT DEFAULT '',
    corporation_id INTEGER,
    activity_id INTEGER DEFAULT 0,
    blueprint_id INTEGER,
    blueprint_type_id INTEGER DEFAULT 0,
    product_type_id INTEGER DEFAULT 0,
    runs INTEGER DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    start_date TEXT,
    end_date TEXT,
    facility_id INTEGER,
    cost REAL,
    synced_at TEXT
);

CREATE TABLE IF NOT EXISTS plan_esi_job_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL UNIQUE,
    bind_mode TEXT NOT NULL DEFAULT 'auto',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS inventory_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL UNIQUE,
    hangar_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    qty_delta INTEGER NOT NULL DEFAULT 0,
    frozen_delta INTEGER NOT NULL DEFAULT 0,
    unit_cost REAL NOT NULL DEFAULT 0,
    sale_price REAL NOT NULL DEFAULT 0,
    realized_profit REAL NOT NULL DEFAULT 0,
    order_id INTEGER,
    char_id INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'esi',
    note TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS market_sources (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    short_label TEXT NOT NULL,
    full_name TEXT NOT NULL,
    region_id INTEGER NOT NULL DEFAULT 0,
    solar_system_id INTEGER NOT NULL DEFAULT 0,
    security_status REAL,
    location_id INTEGER NOT NULL DEFAULT 0,
    character_id INTEGER,
    group_tag TEXT NOT NULL DEFAULT '',
    custom_broker_fee_pct REAL,
    is_builtin INTEGER NOT NULL DEFAULT 0,
    is_benchmark INTEGER NOT NULL DEFAULT 0,
    auto_sync INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    etag TEXT NOT NULL DEFAULT '',
    expires_at TEXT NOT NULL DEFAULT '',
    last_sync_at TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'idle',
    last_error TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_inv_ledger_hangar_type_id ON inventory_ledger(hangar_id, type_id, id);
CREATE INDEX IF NOT EXISTS idx_inv_ledger_order ON inventory_ledger(order_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_inv_item ON inventory_items(hangar_id, type_id);
CREATE INDEX IF NOT EXISTS idx_inv_ledger_hangar_type ON inventory_ledger(hangar_id, type_id);
CREATE INDEX IF NOT EXISTS idx_inv_ledger_order ON inventory_ledger(order_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_type_region ON watchlist_items(type_id, region_id);
CREATE INDEX IF NOT EXISTS idx_esi_jobs_bp ON esi_industry_jobs(blueprint_id);
CREATE INDEX IF NOT EXISTS idx_esi_jobs_status ON esi_industry_jobs(status);
CREATE INDEX IF NOT EXISTS idx_open_orders_type_rem ON open_orders(type_id, volume_remain);
CREATE INDEX IF NOT EXISTS idx_plan_esi_bind_plan ON plan_esi_job_bindings(plan_id);
CREATE INDEX IF NOT EXISTS idx_prod_plans_assigned_bp ON production_plans(assigned_blueprint_id);
CREATE INDEX IF NOT EXISTS idx_prod_plans_status_sub ON production_plans(status, sub_level);
CREATE INDEX IF NOT EXISTS idx_user_bp_esi_item ON user_blueprints(esi_item_id);
"""


def init_fresh_user_db(db_path: str | Path) -> None:
    """使用单一权威基线 DDL 初始化全新 user.db 并写入 PRAGMA user_version。"""
    target = Path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0)
    try:
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.executescript(USER_BASELINE_DDL)
        for sql in FINANCIAL_LEDGER_DDL_STATEMENTS:
            conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {USER_BASELINE_VERSION}")
        conn.commit()
    finally:
        conn.close()


__all__ = ["USER_BASELINE_DDL", "USER_BASELINE_VERSION", "init_fresh_user_db"]
