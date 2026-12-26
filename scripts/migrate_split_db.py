"""
数据库拆分迁移脚本 — 将旧的 items.db 拆分为三个独立数据库

用法:
    python scripts/migrate_split_db.py

从单个 items.db 导出数据到:
    - reference.db  (item, market_tree, blueprint_*, industry_*, item_dogma)
    - market.db     (market_prices, market_volume_snapshots)
    - user.db       (hangars, inventory_items, production_plans, user_skills)
"""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH, database_path

# ── Schema 定义 ──

REFERENCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS item (
    type_id INTEGER PRIMARY KEY,
    en_name TEXT,
    zh_name TEXT,
    group_id INTEGER,
    en_group_name TEXT,
    zh_group_name TEXT,
    market_group_id INTEGER,
    en_market_group_name TEXT,
    zh_market_group_name TEXT,
    volume REAL,
    iconID INTEGER
);

CREATE TABLE IF NOT EXISTS market_tree (
    market_group_id INTEGER PRIMARY KEY,
    parent_group_id INTEGER,
    en_name TEXT,
    zh_name TEXT,
    icon_id INTEGER
);

CREATE TABLE IF NOT EXISTS blueprint_activities (
    blueprint_type_id INTEGER,
    activity TEXT,
    time INTEGER,
    max_production_limit INTEGER DEFAULT 1,
    PRIMARY KEY (blueprint_type_id, activity)
);

CREATE TABLE IF NOT EXISTS blueprint_materials (
    blueprint_type_id INTEGER,
    activity TEXT,
    material_type_id INTEGER,
    quantity INTEGER,
    wastefactor INTEGER DEFAULT 10,
    PRIMARY KEY (blueprint_type_id, activity, material_type_id)
);

CREATE TABLE IF NOT EXISTS blueprint_products (
    blueprint_type_id INTEGER,
    activity TEXT,
    product_type_id INTEGER,
    quantity INTEGER DEFAULT 1,
    probability REAL DEFAULT 1.0,
    PRIMARY KEY (blueprint_type_id, activity, product_type_id)
);

CREATE TABLE IF NOT EXISTS blueprint_skills (
    blueprint_type_id INTEGER,
    activity TEXT,
    skill_type_id INTEGER,
    level INTEGER,
    PRIMARY KEY (blueprint_type_id, activity, skill_type_id)
);

CREATE TABLE IF NOT EXISTS industry_system_costs (
    solar_system_id INTEGER,
    activity TEXT,
    cost_index REAL,
    fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (solar_system_id, activity)
);

CREATE TABLE IF NOT EXISTS industry_facilities (
    facility_id INTEGER PRIMARY KEY,
    solar_system_id INTEGER,
    type_id INTEGER,
    owner_id INTEGER,
    region_id INTEGER,
    tax REAL,
    fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS item_dogma (
    type_id INTEGER PRIMARY KEY,
    dogma_attrs TEXT,
    dogma_effects TEXT,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

MARKET_SCHEMA = """
CREATE TABLE IF NOT EXISTS market_prices (
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    buy_price REAL,
    sell_price REAL,
    adjusted_price REAL DEFAULT 0.0,
    buy_volume BIGINT DEFAULT 0,
    sell_volume BIGINT DEFAULT 0,
    fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (type_id, region_id)
);

CREATE TABLE IF NOT EXISTS market_volume_snapshots (
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    buy_price REAL DEFAULT 0,
    sell_price REAL DEFAULT 0,
    buy_volume BIGINT DEFAULT 0,
    sell_volume BIGINT DEFAULT 0,
    PRIMARY KEY (type_id, region_id, date)
);
"""

USER_SCHEMA = """
CREATE TABLE IF NOT EXISTS hangars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    notes TEXT DEFAULT ''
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

CREATE UNIQUE INDEX IF NOT EXISTS idx_inv_item ON inventory_items(hangar_id, type_id);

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
    calculated_time REAL DEFAULT 0,
    assigned_blueprint_id INTEGER DEFAULT NULL,
    mat_hangar_id INTEGER DEFAULT NULL,
    material_short TEXT DEFAULT '',
    activity TEXT DEFAULT 'manufacturing',
    decryptor_type_id INTEGER DEFAULT NULL,
    success_rate REAL DEFAULT NULL,
    research_target_level INTEGER DEFAULT 0,
    actual_output_runs INTEGER DEFAULT NULL
);

CREATE TABLE IF NOT EXISTS user_skills (
    skill_type_id INTEGER PRIMARY KEY,
    level INTEGER DEFAULT 5
);

-- 迁移完成标记：Main.py 据此判断拆分是否完整，半途中断可重跑
CREATE TABLE IF NOT EXISTS _split_migration_complete (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    completed_at TEXT DEFAULT (datetime('now'))
);
"""


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """检查表是否存在"""
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cursor.fetchone() is not None


def copy_table(src: sqlite3.Connection, dst: sqlite3.Connection, table: str):
    """从源库复制整个表到目标库"""
    if not table_exists(src, table):
        log.info(f"  ⏭ {table}: 源库中不存在")
        return

    cursor = src.execute(f"SELECT * FROM {table}")
    rows = cursor.fetchall()
    if not rows:
        log.info(f"  ⏭ {table}: 无数据")
        return

    col_names = [d[0] for d in cursor.description]
    placeholders = ",".join("?" * len(col_names))
    cols_str = ",".join(col_names)

    dst.executemany(f"INSERT OR IGNORE INTO {table} ({cols_str}) VALUES ({placeholders})", rows)
    log.info(f"  ✅ {table}: {len(rows)} 行")


def run_migration():
    """主迁移流程"""
    src_path = database_path()
    if not os.path.exists(src_path):
        log.info("旧 items.db 不存在，跳过迁移")
        return False

    log.info("=" * 50)
    log.info("  数据库拆分迁移")
    log.info(f"  来源: {src_path}")
    log.info(f"  参考库: {REF_DB_PATH}")
    log.info(f"  市场库: {MKT_DB_PATH}")
    log.info(f"  用户库: {USR_DB_PATH}")
    log.info("=" * 50)

    src_conn = sqlite3.connect(src_path)

    # ── 参考数据库 ──
    log.info("\n[1/3] 创建参考数据库 (reference.db)...")
    ref_tables = [
        "item",
        "market_tree",
        "blueprint_activities",
        "blueprint_materials",
        "blueprint_products",
        "blueprint_skills",
        "industry_system_costs",
        "industry_facilities",
        "item_dogma",
    ]
    ref_conn = sqlite3.connect(REF_DB_PATH)
    ref_conn.executescript(REFERENCE_SCHEMA)
    for table in ref_tables:
        copy_table(src_conn, ref_conn, table)
    ref_conn.commit()
    ref_conn.close()

    # ── 市场数据库 ──
    log.info("\n[2/3] 创建市场数据库 (market.db)...")
    mkt_tables = ["market_prices", "market_volume_snapshots"]
    mkt_conn = sqlite3.connect(MKT_DB_PATH)
    mkt_conn.executescript(MARKET_SCHEMA)
    for table in mkt_tables:
        copy_table(src_conn, mkt_conn, table)
    mkt_conn.commit()
    mkt_conn.close()

    # ── 用户数据库 ──
    log.info("\n[3/3] 创建用户数据库 (user.db)...")
    user_tables = ["hangars", "inventory_items", "production_plans", "user_skills"]
    usr_conn = sqlite3.connect(USR_DB_PATH)
    usr_conn.executescript(USER_SCHEMA)
    for table in user_tables:
        copy_table(src_conn, usr_conn, table)
    usr_conn.commit()
    # 迁移完成标记（半途中断重跑：Main.py 检查该标记决定是否跳过）
    usr_conn.execute("INSERT OR REPLACE INTO _split_migration_complete (id, completed_at) VALUES (1, datetime('now'))")
    usr_conn.commit()
    usr_conn.close()

    src_conn.close()

    # ── 统计 ──
    log.info("\n" + "=" * 50)
    log.info("  迁移完成！")
    log.info(f"  reference.db: {os.path.getsize(REF_DB_PATH) / 1024 / 1024:.1f} MB")
    log.info(f"  market.db:    {os.path.getsize(MKT_DB_PATH) / 1024 / 1024:.1f} MB")
    log.info(f"  user.db:      {os.path.getsize(USR_DB_PATH) / 1024 / 1024:.1f} MB")
    log.info("=" * 50)
    return True


def _migrate_split_db():
    """数据库拆分迁移：将旧 items.db 拆分为 reference.db / market.db / user.db

    只在旧 DB 存在且拆分未完成（无 _split_migration_complete 标记）时执行。
    半途中断后重跑：CREATE IF NOT EXISTS + INSERT OR IGNORE 幂等，可续传。
    迁移完成后 items.db 保留不动（作为备份），所有新代码读写三个新库。
    """
    import sqlite3

    old_db = database_path()
    if not os.path.exists(old_db):
        return
    # 以完成标记为准，而非「三个库文件都存在」（半迁移的库文件已存在但数据不完整）
    if os.path.exists(USR_DB_PATH):
        conn = None
        try:
            conn = sqlite3.connect(USR_DB_PATH)
            row = conn.execute("SELECT 1 FROM _split_migration_complete WHERE id = 1").fetchone()
            if row:
                return
        except sqlite3.Error:
            pass  # 标记表不存在（旧库/半迁移）→ 继续迁移
        finally:
            if conn is not None:
                conn.close()

    log.info("检测到旧版 items.db，正在迁移到拆分数据库...")
    try:
        run_migration()
    except Exception:
        log.exception("数据库拆分迁移失败")
        # 不阻止启动，后续仍可手动运行迁移脚本


def _migrate_blueprint_db():
    """将蓝图表从 reference.db 分离到 blueprint.db。

    原子性：按完整 DDL 建表复制（保留主键/约束/索引）→ wal_checkpoint(TRUNCATE) →
    DETACH → os.replace 替换正式文件 → 单独事务删旧表 + VACUUM。
    """
    import re
    import sqlite3

    if not os.path.exists(REF_DB_PATH):
        return
    if os.path.exists(BP_DB_PATH):
        return

    bp_tables = ["blueprint_activities", "blueprint_materials", "blueprint_products", "blueprint_skills"]

    conn = sqlite3.connect(REF_DB_PATH)
    try:
        c = conn.cursor()
        placeholders = ",".join("?" * len(bp_tables))
        c.execute(
            f"SELECT name FROM sqlite_master WHERE type='table' AND name IN ({placeholders})",
            bp_tables,
        )
        existing = {r[0] for r in c.fetchall()}

        if not existing:
            return

        tmp_path = f"{BP_DB_PATH}.tmp"
        for stale in (tmp_path, f"{tmp_path}-wal", f"{tmp_path}-shm"):
            if os.path.exists(stale):
                os.remove(stale)

        log.info("正在将蓝图表迁移到 blueprint.db...")
        safe_tmp = tmp_path.replace("\\", "/").replace("'", "''")
        conn.execute(f"ATTACH DATABASE '{safe_tmp}' AS bp_db")
        attached = True
        try:
            conn.execute("PRAGMA bp_db.journal_mode=WAL")

            for table in bp_tables:
                if table not in existing:
                    continue
                ddl_row = conn.execute(
                    "SELECT sql FROM main.sqlite_master WHERE type='table' AND name=?",
                    (table,),
                ).fetchone()
                if ddl_row and ddl_row[0]:
                    bp_ddl = re.sub(
                        r"^(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)",
                        r"\1bp_db.",
                        ddl_row[0].strip(),
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    conn.execute(bp_ddl)
                    conn.execute(f"INSERT INTO bp_db.{table} SELECT * FROM main.{table}")
                else:
                    conn.execute(f"CREATE TABLE bp_db.{table} AS SELECT * FROM main.{table}")

                idx_rows = conn.execute(
                    "SELECT sql FROM main.sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                    (table,),
                ).fetchall()
                for (idx_sql,) in idx_rows:
                    bp_idx = re.sub(
                        r"^(CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?)",
                        r"\1bp_db.",
                        idx_sql.strip(),
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    conn.execute(bp_idx)
                log.info("  已迁移: %s", table)

            conn.commit()
            conn.execute("PRAGMA bp_db.wal_checkpoint(TRUNCATE)")
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            if attached:
                if conn.in_transaction:
                    conn.rollback()
                conn.execute("DETACH DATABASE bp_db")

        os.replace(tmp_path, BP_DB_PATH)

        for table in bp_tables:
            if table in existing:
                conn.execute(f"DROP TABLE main.{table}")
        conn.commit()
        conn.execute("VACUUM")
        log.info("蓝图数据库迁移完成")
    finally:
        conn.close()


if __name__ == "__main__":
    from core.logger import set_debug

    set_debug(True)
    run_migration()
