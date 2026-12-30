"""测试集中式 Schema 迁移 — schema_migrations.py

覆盖审计发现：
- F9: v0 判定修复（有表但 user_version=0 的旧库应补跑迁移而非跳过）
- F15: mkt v2→v3 market_prices(fetch_time) 索引
- 幂等性：重复运行不报错
- 迁移前自动备份（VACUUM INTO 快照 + 保留策略）
- _rebuild_table 大变动重建（数据保留 / 失败回滚）
"""

import os
import sqlite3

import pytest

from services.infra import schema_migrations as sm


@pytest.fixture
def tmp_mkt_db(tmp_path, monkeypatch):
    """临时 market.db + 路径替换（注意：必须替换 _DB_PATH_MAP，ensure_schema 走它）"""
    db_path = tmp_path / "market.db"
    monkeypatch.setattr(sm, "MKT_DB_PATH", str(db_path))
    monkeypatch.setitem(sm._DB_PATH_MAP, "mkt", str(db_path))
    return db_path


def _create_mkt_v1(db_path):
    """构造 v1 的 market_prices 表（无 adjusted_price 列）"""
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE market_prices (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            buy_price REAL,
            sell_price REAL,
            buy_volume BIGINT DEFAULT 0,
            sell_volume BIGINT DEFAULT 0,
            fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (type_id, region_id)
        )
        """
    )
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()


def test_v0_db_runs_all_migrations(tmp_mkt_db):
    """有表但 user_version=0（半迁移/旧库）→ 应补跑全部迁移（v1→v4），而非跳过"""
    _create_mkt_v1(tmp_mkt_db)
    conn = sqlite3.connect(str(tmp_mkt_db))
    conn.execute("PRAGMA user_version = 0")  # 模拟版本丢失
    conn.commit()
    conn.close()

    result = sm.ensure_schema("mkt")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["mkt"], "应从 v0 补跑到最新"
    conn = sqlite3.connect(str(tmp_mkt_db))
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    cols = {r[1] for r in conn.execute("PRAGMA table_info(market_prices)")}
    idxs = {r[1] for r in conn.execute("PRAGMA index_list(market_prices)")}
    conn.close()

    assert v == sm.DB_SCHEMA_VERSIONS["mkt"]
    assert "adjusted_price" in cols, "v1→v2 的 adjusted_price 列应补上"
    assert "idx_market_prices_fetch_time" in idxs, "v2→v3 的 fetch_time 索引应补上"


def test_mkt_v2_to_v3_creates_fetch_time_index(tmp_mkt_db):
    """v2 库 → 最新版本：创建 fetch_time 与快照聚合索引。"""
    conn = sqlite3.connect(str(tmp_mkt_db))
    conn.execute(
        """
        CREATE TABLE market_prices (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            buy_price REAL,
            sell_price REAL,
            adjusted_price REAL DEFAULT 0.0,
            buy_volume BIGINT DEFAULT 0,
            sell_volume BIGINT DEFAULT 0,
            fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (type_id, region_id)
        )
        """
    )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("mkt")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["mkt"]
    assert any("索引" in s for s in result["applied"])
    conn = sqlite3.connect(str(tmp_mkt_db))
    idxs = {r[1] for r in conn.execute("PRAGMA index_list(market_prices)")}
    conn.close()
    assert "idx_market_prices_fetch_time" in idxs


def test_migrations_idempotent(tmp_mkt_db):
    """重复运行不报错（幂等）"""
    _create_mkt_v1(tmp_mkt_db)

    sm.ensure_schema("mkt")
    sm.ensure_schema("mkt")  # 第二次运行

    conn = sqlite3.connect(str(tmp_mkt_db))
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["mkt"]


def test_mkt_v3_to_v4_collects_snapshot_stats_without_an_index(tmp_mkt_db):
    """v3 库 → v4：为挂单变化聚合收集统计信息，且**不得**新建 region/date 索引。

    两件都要守：
      - 统计信息要落地（`sqlite_stat1` 里有这张表），否则规划器又回到盲扫；
      - 索引**不能**出现 —— 2026-09-26 在真实 63.8 万行库上实测，多那个索引会让
        SQLite 丢掉 join 侧主键精确定位，查询 168 ms → 5760 ms（34× 慢）。
        这条断言是防止有人「顺手补个索引」把它加回来。
    """
    conn = sqlite3.connect(str(tmp_mkt_db))
    conn.execute(
        """
        CREATE TABLE market_volume_snapshots (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            buy_volume INTEGER DEFAULT 0,
            sell_volume INTEGER DEFAULT 0,
            PRIMARY KEY (type_id, region_id, date)
        )
        """
    )
    # 必须有数据：SQLite 对**空表**的 ANALYZE 不写 sqlite_stat1 行
    conn.executemany(
        "INSERT INTO market_volume_snapshots (type_id, region_id, date, sell_volume) VALUES (?, ?, ?, ?)",
        [(1001, 10000002, "2026-09-01", 10), (1001, 10000002, "2026-09-25", 8), (1002, 10000002, "2026-09-25", 5)],
    )
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("mkt")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["mkt"]
    conn = sqlite3.connect(str(tmp_mkt_db))
    idxs = {r[1] for r in conn.execute("PRAGMA index_list(market_volume_snapshots)")}
    stats = conn.execute("SELECT COUNT(*) FROM sqlite_stat1 WHERE tbl = 'market_volume_snapshots'").fetchone()[0]
    conn.close()

    assert stats > 0, "v3→v4 应收集 market_volume_snapshots 的统计信息"
    assert "idx_market_volume_snapshots_region_date" not in idxs, (
        "该索引会让挂单变化查询慢 34 倍（见迁移函数与 AUDIT-20260926.md 的 P2-2），不要加"
    )


def test_ensure_schema_missing_db_returns_none(tmp_path, monkeypatch):
    """库文件不存在 → 返回 None 标记跳过"""
    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(tmp_path / "missing_reference.db"))
    result = sm.ensure_schema("ref")
    assert result["before"] is None
    assert result["after"] is None
    assert result.get("failed") is None  # 库缺失 ≠ 检查失败


def test_ensure_schema_failure_marks_failed(tmp_path, monkeypatch):
    """schema 检查抛异常（如强杀后的短暂 disk I/O error）→ failed=True，区别于库缺失"""

    db_path = tmp_path / "reference.db"
    sqlite3.connect(str(db_path)).close()
    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(db_path))

    def _boom(_p):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(sm, "_get_version", _boom)

    result = sm.ensure_schema("ref")
    assert result["failed"] is True
    assert result["before"] is None
    assert result["after"] is None
    assert result["applied"] == []


def test_v0_db_with_no_migrations_stamps_version(tmp_path, monkeypatch):
    """ref 库 user_version=0 且已是当前版本（无迁移）→ 必须显式写入版本号

    否则磁盘版本永远是 0，check_schema 每次启动都失败、每次都弹下载窗。
    """
    db_path = tmp_path / "reference.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    conn.close()

    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(db_path))

    result = sm.ensure_schema("ref")

    assert result["after"] == 1
    assert any("版本号" in s for s in result["applied"]), "应记录版本号初始化"
    conn = sqlite3.connect(str(db_path))
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == 1, "磁盘 user_version 应落盘为 1"

    # 二次运行不再标记（已是最新版本）
    result2 = sm.ensure_schema("ref")
    assert result2["applied"] == []


@pytest.fixture
def tmp_user_db(tmp_path, monkeypatch):
    """临时 user.db + 路径替换"""
    db_path = tmp_path / "user.db"
    monkeypatch.setitem(sm._DB_PATH_MAP, "user", str(db_path))
    return db_path


def _create_user_v3(db_path):
    """构造 v3 的 production_plans 表（基础列，无执行列）"""
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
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
            calculated_time REAL DEFAULT 0
        );
        """
    )
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()


def _create_user_v14(db_path):
    """构造 v14 的 production_plans 表（缺 v15 的 material_cost_snapshot 列）。

    直接用当前建表 DDL 剥掉 v15 新列 —— 不手抄一份 v14 全量列，避免将来加列时
    这里成为第二个需要同步的地方。剥离失败会当场断言，不会假通过。

    注：另一个 `_create_user_v12`（科研列那条线）由本文件后半段定义，用途不同，
    故本夹具改名为 v14 以免重名互相覆盖。
    """
    from repositories.plan_repository import PlanRepository

    line = "        material_cost_snapshot TEXT DEFAULT '',\n"
    assert line in PlanRepository.SCHEMA, "建表 DDL 结构变了，请同步本夹具的剥离逻辑"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(PlanRepository.SCHEMA.replace(line, ""))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    assert "material_cost_snapshot" not in cols, "夹具应模拟缺该列的 v14 库"
    conn.execute("PRAGMA user_version = 14")
    conn.commit()
    conn.close()


def test_user_v3_to_v4_adds_execution_columns(tmp_user_db):
    """user v3→v4：新增生产执行列 + 占用索引"""
    _create_user_v3(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]  # v3 库会一路补跑到最新 v20
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    idxs = {r[1] for r in conn.execute("PRAGMA index_list(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    for col in ("assigned_blueprint_id", "mat_hangar_id", "material_short"):
        assert col in cols, f"{col} 列应被 v3→v4 迁移添加"
    assert "idx_prod_plans_assigned_bp" in idxs
    for col in ("source_mother_ids", "component_parent_type_id", "demand"):
        assert col in cols, f"{col} 列应被 v11→v12 迁移添加"
    assert "material_cost_snapshot" in cols, "material_cost_snapshot 列应被 v14→v15 迁移添加"


def test_user_v14_to_v15_adds_material_cost_snapshot(tmp_user_db):
    """user v14→v15：新增启动成本快照列，且不动其它列。

    版本号说明：本迁移原登记为 v12→v13，与「科研作业列」相撞；合并时顺延到 v14→v15。
    """
    _create_user_v14(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("启动成本快照" in s for s in result["applied"]), "应执行 v14→v15 加列迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert "material_cost_snapshot" in cols
    assert "deducted_materials" in cols, "旧列不应被迁移删除"


def test_user_v3_to_v4_skips_missing_table(tmp_user_db):
    """无 production_plans 表时迁移跳过，不报错"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")
    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]


# ────────────────────────────────────────────
#  user v4 → v5：机库/计划星系列 + facility_cost_mult 迁移缺口
# ────────────────────────────────────────────


def test_user_v4_to_v5_adds_solar_system_columns(tmp_user_db):
    """v4→v5：hangars/production_plans 加 solar_system_id，production_plans 补 facility_cost_mult"""
    from tests.conftest import _create_user_v4

    _create_user_v4(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    h_cols = {r[1] for r in conn.execute("PRAGMA table_info(hangars)")}
    p_cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert "solar_system_id" in h_cols, "hangars.solar_system_id 列应被 v4→v5 迁移添加"
    assert "solar_system_id" in p_cols, "production_plans.solar_system_id 列应被 v4→v5 迁移添加"
    assert "facility_cost_mult" in p_cols, "v2→v3 遗漏的 facility_cost_mult 应在 v4→v5 补齐"
    assert any("solar_system_id" in s for s in result["applied"]), "迁移应记录星系列变更"


# ────────────────────────────────────────────
#  user v5 → v6：hangars 设施类型/设施税/改件
# ────────────────────────────────────────────


def test_user_v5_to_v6_adds_industry_columns(tmp_user_db):
    """v5→v6：hangars 加 facility_type/facility_tax/rigs"""
    from tests.conftest import _create_user_v5

    _create_user_v5(tmp_user_db)
    result = sm.ensure_schema("user")
    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    h_cols = {r[1] for r in conn.execute("PRAGMA table_info(hangars)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    for col in ("facility_type", "facility_tax", "rigs"):
        assert col in h_cols, f"{col} 列应被 v5→v6 迁移添加"


# ────────────────────────────────────────────
#  user v7 → v8：回填空星系计划（从材料机库带出）
# ────────────────────────────────────────────


def _create_user_v7_with_data(db_path):
    """构造 v7 库：hangars + production_plans（含 solar_system_id/mat_hangar_id）+ 测试数据。"""
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE hangars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            notes TEXT DEFAULT '',
            solar_system_id INTEGER DEFAULT NULL,
            facility_type TEXT DEFAULT NULL,
            facility_tax REAL DEFAULT NULL,
            rigs TEXT DEFAULT NULL
        );
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_type_id INTEGER NOT NULL,
            product_name TEXT,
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
            calculated_time REAL DEFAULT 0,
            daily_output REAL DEFAULT 0,
            deposit_hangar_id INTEGER DEFAULT NULL,
            mat_hangar_id INTEGER DEFAULT NULL,
            solar_system_id INTEGER DEFAULT NULL,
            facility_cost_mult REAL DEFAULT 1.0
        );
        """
    )
    conn.executemany(
        "INSERT INTO hangars (id, name, solar_system_id) VALUES (?,?,?)",
        [(1, "矿仓", 30000145), (2, "空仓", None)],
    )
    # A: mat_hangar=1(新加达里) 但 solar_system_id=NULL → 应回填 30000145
    # B: mat_hangar=2(机库无星系) 且 solar=NULL → 保持 NULL
    # C: solar_system_id 已手动设置 → 不覆盖
    conn.executemany(
        "INSERT INTO production_plans (id, product_type_id, product_name, mat_hangar_id, solar_system_id) "
        "VALUES (?,?,?,?,?)",
        [(1, 2001, "A", 1, None), (2, 2001, "B", 2, None), (3, 2001, "C", 1, 30000142)],
    )
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    conn.close()


def test_user_v7_to_v8_backfills_null_system(tmp_user_db):
    """v7→v8：空星系计划从材料机库带出星系回填；机库无星系保持 NULL；手动覆盖不被覆盖"""
    _create_user_v7_with_data(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("回填" in s for s in result["applied"]), "应执行 v7→v8 回填迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    rows = {r[0]: r[1] for r in conn.execute("SELECT id, solar_system_id FROM production_plans ORDER BY id")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert rows[1] == 30000145, "空星系计划应从材料机库(新加达里)带出星系"
    assert rows[2] is None, "材料机库无星系 → 保持 NULL"
    assert rows[3] == 30000142, "已手动设置的星系不应被覆盖"


# ────────────────────────────────────────────
#  user v8 → v9：修复 production_plans 缺 v2 扩展列的历史库
# ────────────────────────────────────────────


def _create_user_v8_missing_v2_columns(db_path):
    """构造 v8 库：production_plans 缺 v2 扩展列（模拟「迁移先于建表」的历史库）。

    与线上库一致：user_version=8 但 production_plans 缺
    calculated_time / deposit_hangar_id / materials_ready 等 12 列，
    运行时 SELECT/INSERT 这些列报 no such column。
    """
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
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
            completed_at TEXT,
            facility_cost_mult REAL DEFAULT 1.0,
            assigned_blueprint_id INTEGER DEFAULT NULL,
            mat_hangar_id INTEGER DEFAULT NULL,
            material_short TEXT DEFAULT '',
            solar_system_id INTEGER DEFAULT NULL
        );
        """
    )
    conn.execute("PRAGMA user_version = 8")
    conn.commit()
    conn.close()


def test_user_v8_to_v9_heals_missing_v2_columns(tmp_user_db):
    """v8→v9：对缺 v2 扩展列的历史库补列，版本升到 9"""
    _create_user_v8_missing_v2_columns(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("补齐" in s for s in result["applied"]), "应执行 v8→v9 补列迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    for col in (
        "calculated_time",
        "notes",
        "group_number",
        "sub_level",
        "output_location",
        "market_margin",
        "personal_margin",
        "daily_output",
        "materials_ready",
        "iskph",
        "deposit_hangar_id",
        "deposited",
    ):
        assert col in cols, f"{col} 列应被 v8→v9 迁移补上"


# ────────────────────────────────────────────
#  user v9 → v10：production_plans 扣减快照列（撤销精确返还）
# ────────────────────────────────────────────


def _create_user_v9(db_path):
    """构造 v9 库：production_plans 完整 v9 列（含 v2 扩展列，无 deducted_materials）"""
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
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
            solar_system_id INTEGER DEFAULT NULL
        );
        """
    )
    conn.execute("PRAGMA user_version = 9")
    conn.commit()
    conn.close()


def test_user_v9_to_v10_adds_deducted_materials(tmp_user_db):
    """v9→v11：production_plans 新增 deducted_materials 扣减快照列，版本升到 10"""
    _create_user_v9(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("扣减快照" in s for s in result["applied"]), "应执行 v9→v11 扣减快照迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert "deducted_materials" in cols, "deducted_materials 列应被 v9→v11 迁移添加"


# ────────────────────────────────────────────
#  迁移前自动备份
# ────────────────────────────────────────────


def _backup_dir(tmp_user_db) -> str:
    return str(tmp_user_db.parent / "backups")


def test_migration_creates_pre_migration_backup(tmp_user_db):
    """迁移前自动备份：构造 v9 库 → 迁移到 v11，备份存在且为迁移前版本 v9"""
    _create_user_v9(tmp_user_db)
    assert not os.path.exists(_backup_dir(tmp_user_db)), "迁移前不应有备份"

    result = sm.ensure_schema("user")

    backups = sorted(os.listdir(_backup_dir(tmp_user_db)))
    assert len(backups) == 1
    backup_path = os.path.join(_backup_dir(tmp_user_db), backups[0])
    assert result["backup"] == backup_path, "返回 dict 应带 backup 键"
    conn = sqlite3.connect(backup_path)
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == 9, "备份应是迁移前的版本快照"


def test_no_backup_when_already_current(tmp_user_db):
    """库已是最新版本 → 不触发备份"""
    conn = sqlite3.connect(str(tmp_user_db))
    # 用常量而不是写死数字：本用例的语义就是「已经最新」，写死会随每次迁移失效
    conn.execute(f"PRAGMA user_version = {sm.DB_SCHEMA_VERSIONS['user']}")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["applied"] == []
    assert result["backup"] is None
    assert not os.path.exists(_backup_dir(tmp_user_db))


def test_backup_cleanup_keeps_latest_n(tmp_path):
    """保留最近 BACKUP_KEEP 份，删除更早的"""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for i in range(sm.BACKUP_KEEP + 2):
        p = backup_dir / f"user-2026010{i}.db"
        p.write_bytes(b"x")
        os.utime(p, (i, i))  # mtime 递增，i 越大越新

    sm._cleanup_old_backups(str(backup_dir), "user-*.db")

    remaining = sorted(backup_dir.glob("user-*.db"))
    assert len(remaining) == sm.BACKUP_KEEP
    assert remaining[-1].name == "user-20260106.db", "应保留最新（mtime 最大）的份数"


# ────────────────────────────────────────────
#  _rebuild_table 大变动重建
# ────────────────────────────────────────────


def test_rebuild_table_preserves_data_and_adds_column(tmp_user_db):
    """重建表加列：数据保留、新列存在且填默认值"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("CREATE TABLE widget (id INTEGER PRIMARY KEY, name TEXT, qty INTEGER)")
    conn.executemany("INSERT INTO widget (name, qty) VALUES (?,?)", [("a", 1), ("b", 2)])
    conn.commit()
    conn.close()

    sm._rebuild_table(
        str(tmp_user_db),
        "widget",
        create_sql="CREATE TABLE widget (id INTEGER PRIMARY KEY, name TEXT, qty INTEGER, unit_price REAL DEFAULT 0)",
        copy_columns=["id", "name", "qty"],
    )

    conn = sqlite3.connect(str(tmp_user_db))
    rows = conn.execute("SELECT id, name, qty, unit_price FROM widget ORDER BY id").fetchall()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(widget)")}
    conn.close()
    assert rows == [(1, "a", 1, 0), (2, "b", 2, 0)]
    assert "unit_price" in cols


def test_rebuild_table_rolls_back_on_failure(tmp_user_db):
    """create_sql 非法 → 整体回滚，原表与数据完好，无 __old 残留"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("CREATE TABLE widget (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO widget (name) VALUES ('keep')")
    conn.commit()
    conn.close()

    with pytest.raises(sqlite3.OperationalError):
        sm._rebuild_table(
            str(tmp_user_db),
            "widget",
            create_sql="CREATE TABLE widget (id INTEGER PRIMARY KEY, bogus COLUMN)",  # 非法 DDL
            copy_columns=["id", "name"],
        )

    conn = sqlite3.connect(str(tmp_user_db))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    rows = conn.execute("SELECT name FROM widget").fetchall()
    conn.close()
    assert "widget" in tables
    assert "widget__old" not in tables, "失败后不应残留 __old 表"
    assert rows == [("keep",)], "原数据应完好"


# ────────────────────────────────────────────
#  user v12 → v13：科研作业列
# ────────────────────────────────────────────


def _create_user_v12(db_path):
    """构造 v12 的 production_plans（含到 v11→v12 为止的全部列，缺 v13 科研列）。"""
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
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
            deducted_materials TEXT DEFAULT '',
            solar_system_id INTEGER DEFAULT NULL,
            source_mother_ids TEXT DEFAULT '',
            component_parent_type_id INTEGER DEFAULT NULL,
            demand INTEGER DEFAULT 0
        );
        """
    )
    # 迁移前的旧行：必须是制造作业，且行为不变
    conn.execute(
        "INSERT INTO production_plans (product_type_id, product_name, runs, status, material_cost) "
        "VALUES (2001, '渡鸦级', 3, 'pending', 12345.0)"
    )
    conn.execute("PRAGMA user_version = 12")
    conn.commit()
    conn.close()


def test_user_v12_to_v13_adds_research_columns(tmp_user_db):
    """user v12→v13：新增 5 个科研作业列"""
    _create_user_v12(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    for col in (
        "activity",
        "decryptor_type_id",
        "success_rate",
        "research_target_level",
        "actual_output_runs",
    ):
        assert col in cols, col


def test_user_v12_to_v13_existing_rows_default_to_manufacturing(tmp_user_db):
    """旧行补跑迁移后 activity='manufacturing'，其余科研列为 NULL/0（行为不变）"""
    _create_user_v12(tmp_user_db)

    sm.ensure_schema("user")

    conn = sqlite3.connect(str(tmp_user_db))
    row = conn.execute(
        "SELECT product_type_id, runs, status, material_cost, activity, "
        "decryptor_type_id, success_rate, research_target_level, actual_output_runs "
        "FROM production_plans"
    ).fetchone()
    conn.close()
    assert row == (2001, 3, "pending", 12345.0, "manufacturing", None, None, 0, None)


def _create_user_v15_with_negative_runs(db_path):
    """构造 v15 库：user_blueprints 含 3 行 runs=-1（真原图）+ 两个对照行。

    对照行 1：普通拷贝 runs=4000，不应被动。
    对照行 2：is_bpo=1 却带非零 runs（未来守卫覆盖的非规范形态）。
    """
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE user_blueprints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hangar_id INTEGER, blueprint_type_id INTEGER, is_bpo INTEGER,
            me_level INTEGER, te_level INTEGER, runs INTEGER,
            quantity INTEGER, notes TEXT DEFAULT ''
        )
        """
    )
    insert = (
        "INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    )
    for _ in range(3):
        conn.execute(insert, (1, 3001, 0, 10, 20, -1, 1, ""))
    conn.execute(insert, (1, 3001, 0, 10, 20, 4000, 1, "对照"))
    conn.execute(insert, (1, 3002, 1, 0, 0, 7, 1, "未来守卫"))
    conn.execute("PRAGMA user_version = 15")
    conn.commit()
    conn.close()


def test_user_v15_to_v16_promotes_negative_runs_to_bpo(tmp_user_db):
    """user v15→v16：runs<0 的行判为原图（is_bpo=1 且 runs 归一 0）。"""
    _create_user_v15_with_negative_runs(tmp_user_db)

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("原图归一" in s for s in result["applied"]), "应执行 v15→v16 原图归一迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    boosted = conn.execute(
        "SELECT COUNT(*) FROM user_blueprints WHERE is_bpo=1 AND runs=0 AND blueprint_type_id=3001"
    ).fetchone()[0]
    untouched = conn.execute(
        "SELECT is_bpo, runs FROM user_blueprints WHERE blueprint_type_id=3001 AND notes='对照'"
    ).fetchone()
    guard = conn.execute("SELECT runs FROM user_blueprints WHERE blueprint_type_id=3002").fetchone()[0]
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert boosted == 3, "runs=-1 的行应全部升为原图"
    assert untouched == (0, 4000), "普通拷贝不应被改写"
    assert guard == 0, "is_bpo=1 的行 runs 应归一到 0"
    assert v == sm.DB_SCHEMA_VERSIONS["user"]


# ────────────────────────────────────────────
#  user v16 → v17：asset_snapshots / open_orders
# ────────────────────────────────────────────


def test_user_v16_to_v17_creates_dashboard_tables(tmp_user_db):
    """user v16→v17：新增 asset_snapshots / open_orders 两张表（仅加表，不改既有列）。"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("PRAGMA user_version = 16")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("asset_snapshots" in s for s in result["applied"]), "应执行 v16→v17 建表迁移"
    conn = sqlite3.connect(str(tmp_user_db))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    snap_cols = {r[1] for r in conn.execute("PRAGMA table_info(asset_snapshots)")}
    order_cols = {r[1] for r in conn.execute("PRAGMA table_info(open_orders)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert {"asset_snapshots", "open_orders"} <= tables
    assert {"snap_date", "total", "orders", "inventory", "wallet"} <= snap_cols
    assert {"order_id", "is_buy", "price", "volume_total", "volume_remain", "type_id"} <= order_cols


# ────────────────────────────────────────────
#  user v17 → v18：line_value 列 / order_events 表
# ────────────────────────────────────────────


def test_user_v17_to_v18_adds_line_value_and_order_events(tmp_user_db):
    """user v17→v18：asset_snapshots 加 line_value 列 + 新增 order_events 台账表。"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.executescript(sm._USER_V17_TABLES_SQL)  # 先造出一个真正的 v17 库（有那两张表）
    conn.execute("PRAGMA user_version = 17")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    snap_cols = {r[1] for r in conn.execute("PRAGMA table_info(asset_snapshots)")}
    event_cols = {r[1] for r in conn.execute("PRAGMA table_info(order_events)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert "line_value" in snap_cols, "asset_snapshots 应有 line_value 列"
    assert {"order_id", "applied_at", "outcome", "is_buy", "price", "volume", "delta"} <= event_cols


# ────────────────────────────────────────────
#  user v18 → v19：esi_tokens 表
# ────────────────────────────────────────────


def test_user_v18_to_v19_adds_esi_tokens(tmp_user_db):
    """user v18→v19：新增 esi_tokens 表（按角色绑定的 ESI 刷新令牌）。

    这张表存**不可重建**的用户数据 —— 刷新令牌丢了就得让用户重新走一次
    浏览器授权，所以它必须是真迁移，不能靠运行时 CREATE 兜底。
    """
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("PRAGMA user_version = 18")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(esi_tokens)")}
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert v == sm.DB_SCHEMA_VERSIONS["user"]
    assert {"character_id", "character_name", "refresh_token", "access_token", "access_expires_at"} <= cols
    # 用 any 而不是 applied[-1]：以后再加迁移时，最后一条就不是本次这一条了
    assert any("esi_tokens" in s for s in result["applied"])

    # 幂等：已到 v19 的库不再有任何动作
    assert sm.ensure_schema("user")["applied"] == []


def test_user_v19_to_v20_adds_order_owner_columns(tmp_user_db):
    """user v19→v20：`open_orders` 加归属列 `char_id` / `is_corp`。

    挂单有两个来源（游戏日志 / ESI）、一个账号可绑多个角色、个人单与军团单又是两份
    独立导出 —— 没有归属列时变动识别拿全表做差，会把别的组判成「已成交」，
    进而**错误增减钱包**（会算错钱，所以这条必须有测试钉住）。
    存量行补 0（归属未知）而不是编造一个角色。
    """
    from services.infra.schema_migrations import _USER_V17_TABLES_SQL

    # 用真 DDL 剥掉这两行 —— 不手抄一份 v19 全量列，否则将来加列时这里要同步第二次
    legacy = "".join(
        line
        for line in _USER_V17_TABLES_SQL.splitlines(keepends=True)
        if not line.strip().startswith(("char_id ", "is_corp "))
    )
    assert "char_id" not in legacy and "is_corp" not in legacy, "建表 DDL 结构变了，请同步本用例的剥离逻辑"

    conn = sqlite3.connect(str(tmp_user_db))
    conn.executescript(legacy)
    conn.execute("INSERT INTO open_orders (order_id, is_buy, price) VALUES (7, 0, 100.0)")
    conn.execute("PRAGMA user_version = 19")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    conn = sqlite3.connect(str(tmp_user_db))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(open_orders)")}
    row = conn.execute("SELECT char_id, is_corp FROM open_orders WHERE order_id = 7").fetchone()
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.close()
    assert version == sm.DB_SCHEMA_VERSIONS["user"]
    assert {"char_id", "is_corp"} <= cols
    assert row == (0, 0), "存量行应补 0（归属未知）"
    assert any("open_orders.char_id/is_corp" in step for step in result["applied"])

    # 幂等：已到 v20 的库不再有任何动作
    assert sm.ensure_schema("user")["applied"] == []


# ════════════════════════════════════════════
#  幂等性 / 缺表跳过 —— 参数化收敛
#
#  此前每个版本各写 1 条 *_idempotent 与 1 条 *_skips_missing_table，结构完全
#  相同（ensure_schema 两次 → applied==[] 或直接推进版本号）。这里各收敛成一条
#  参数化用例：种子函数取自本模块，lazy 放在文件末尾以避免前向引用。
# ════════════════════════════════════════════


def _create_user_v20_with_stale_names(db_path):
    """v20 库：production_plans 里既有串味的产品名，也有不该被碰的行。"""
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_type_id INTEGER NOT NULL,
            product_name TEXT,
            activity TEXT
        )
        """
    )
    conn.executemany(
        "INSERT INTO production_plans (product_type_id, product_name, activity) VALUES (?, ?, ?)",
        [
            (2001, "渡鸦级", None),  # 本来就对
            (1001, "渡鸦级", None),  # 串味（批量加入规划时被写成了第一张蓝图的产物）
            (2001, "渡鸦级", "manufacturing"),  # 显式 manufacturing，本来就对
            (1002, "Raven Blueprint", "copying"),  # 科研计划：product_type_id 是蓝图 id，绝不碰
            (9999, "查不到的东西", None),  # item 表里没有这个 type_id
        ],
    )
    conn.commit()
    conn.close()


def _create_ref_items(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    conn.executemany(
        "INSERT INTO item VALUES (?, ?, ?)",
        [(2001, "渡鸦级", "Raven"), (1001, "碳纤维", "Carbon Fiber"), (1002, "渡鸦级蓝图", "Raven Blueprint")],
    )
    conn.commit()
    conn.close()


def test_user_v20_to_v21_backfills_stale_product_names(tmp_user_db, tmp_path, monkeypatch):
    """v20→v21: 只回填**制造**计划里与 SDE 真名不符的 product_name。

    回归背景：多蓝图批量加入规划时 worker 只收一个 product_name（调用方取
    `valid[0]`），一次多选横跨多种产品时整批写成第一张蓝图的产品名 ——
    `product_type_id` 是对的，只有这个冗余展示列串味。

    这里必须钉死两条边界：**科研计划不能碰**（它的 product_type_id 存的是蓝图 id，
    名字口径与 item 表不同），**查不到 type_id 的行不能清空**。
    """
    ref_path = tmp_path / "reference.db"
    _create_ref_items(ref_path)
    from services.infra import sqlite_open

    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(ref_path))
    monkeypatch.setitem(sqlite_open.DB_PATH_MAP, "ref", str(ref_path))
    _create_user_v20_with_stale_names(tmp_user_db)

    desc = sm._migrate_user_v20_to_v21(str(tmp_user_db))
    assert "回填 1 条" in desc, desc

    conn = sqlite3.connect(str(tmp_user_db))
    names = dict(conn.execute("SELECT id, product_name FROM production_plans"))
    conn.close()

    assert names[1] == "渡鸦级", "本来就对的行不该被改"
    assert names[2] == "碳纤维", "串味的产品名要按 product_type_id 纠回来"
    assert names[3] == "渡鸦级"
    assert names[4] == "Raven Blueprint", "科研计划的产品名不该被 item 表覆盖"
    assert names[5] == "查不到的东西", "item 表没有该 type_id 时不能把名字清空"

    # 幂等：再跑一次没有可改的行
    assert "回填 0 条" in sm._migrate_user_v20_to_v21(str(tmp_user_db))


def test_user_v20_to_v21_skips_without_reference_db(tmp_user_db, tmp_path, monkeypatch):
    from services.infra import sqlite_open

    monkeypatch.setitem(sm._DB_PATH_MAP, "ref", str(tmp_path / "missing-reference.db"))
    monkeypatch.setitem(sqlite_open.DB_PATH_MAP, "ref", str(tmp_path / "missing-reference.db"))
    _create_user_v20_with_stale_names(tmp_user_db)
    assert "跳过" in sm._migrate_user_v20_to_v21(str(tmp_user_db))


def test_user_v22_to_v23_adds_bp_attempt_short(tmp_user_db):
    """v22→v23：production_plans 新增 ``bp_attempt_short``（发明强制完成的尝试流程缺口审计列）。

    03-3：启动按「声明尝试数 = runs×parallels」扣料，完成就必须消耗同样多的输入流程。
    强制放行时缺口写本列留痕，否则每次强制完成都是「静默少扣」。存量行必须 NULL
    （「未发生缺口」），不能用 0 —— 0 会被读成「缺口为 0」。
    """
    conn = sqlite3.connect(str(tmp_user_db))
    conn.executescript(
        """
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT DEFAULT 'pending'
        );
        INSERT INTO production_plans (status) VALUES ('pending');
        """
    )
    conn.execute("PRAGMA user_version = 22")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("bp_attempt_short" in s for s in result["applied"]), result["applied"]
    conn = sqlite3.connect(str(tmp_user_db))
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
        old_value = conn.execute("SELECT bp_attempt_short FROM production_plans").fetchone()[0]
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    assert "bp_attempt_short" in cols
    assert old_value is None, "存量行必须留 NULL（未发生缺口）"
    assert version == sm.DB_SCHEMA_VERSIONS["user"]

    # 幂等：重复运行不再产生迁移
    assert sm.ensure_schema("user")["applied"] == []
    assert "新增 0 列" in sm._migrate_user_v22_to_v23(str(tmp_user_db))


def test_user_v23_to_v24_adds_subitem_cost_snapshot(tmp_user_db):
    """v23→v24：production_plans 新增 ``subitem_cost_snapshot``（子项自制成本固化）。

    03-11：母项成本依赖同组子项计划行；子项行删除后没有 snapshot 会回退买入市价 →
    成本偏高。存量行必须是**空串**（= 未固化过；读端按无 snapshot 处理）。
    幂等：重复运行不再加列。
    """
    conn = sqlite3.connect(str(tmp_user_db))
    conn.executescript(
        """
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT DEFAULT 'pending'
        );
        INSERT INTO production_plans (status) VALUES ('pending');
        """
    )
    conn.execute("PRAGMA user_version = 23")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("subitem_cost_snapshot" in s for s in result["applied"]), result["applied"]
    conn = sqlite3.connect(str(tmp_user_db))
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(production_plans)")}
        old_value = conn.execute("SELECT subitem_cost_snapshot FROM production_plans").fetchone()[0]
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()
    assert "subitem_cost_snapshot" in cols
    assert old_value == "", "存量行留空串 = 未固化过（读端按无 snapshot 处理）"
    assert version == sm.DB_SCHEMA_VERSIONS["user"]

    # 幂等：重复运行不再产生迁移
    assert sm.ensure_schema("user")["applied"] == []
    assert "新增 0 列" in sm._migrate_user_v23_to_v24(str(tmp_user_db))


def _seed_v3(path):
    _create_user_v3(path)


def _seed_v4(path):
    from tests.conftest import _create_user_v4

    _create_user_v4(path)


def _seed_v5(path):
    from tests.conftest import _create_user_v5

    _create_user_v5(path)


def _seed_v8(path):
    _create_user_v8_missing_v2_columns(path)


def _seed_v12(path):
    _create_user_v12(path)


def _seed_v13_stamped(path):
    """v12 表结构 + user_version=13（版本先行，科研列缺失）→ 走 v13→v14 修复。"""
    _create_user_v12(path)
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA user_version = 13")
    conn.commit()
    conn.close()


def _seed_v15_negative_runs(path):
    _create_user_v15_with_negative_runs(path)


def _seed_v16(path):
    """空库 + user_version=16 → 触发 v16→v17 建表迁移。"""
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA user_version = 16")
    conn.commit()
    conn.close()


@pytest.mark.parametrize("seed", [_seed_v3, _seed_v4, _seed_v5])
def test_user_add_column_migrations_idempotent(tmp_user_db, seed):
    """重复运行 ensure_schema：不报错，且不重复加列。"""
    seed(tmp_user_db)

    sm.ensure_schema("user")
    result2 = sm.ensure_schema("user")

    assert result2["applied"] == []
    conn = sqlite3.connect(str(tmp_user_db))
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    cols = {
        t: [r[1] for r in conn.execute("PRAGMA table_info(t)")] for t in ("production_plans", "hangars") if t in tables
    }
    conn.close()
    # 加列迁移的共性：目标列在第二次运行后仍只有一份（未重复添加）
    for t, tcols in cols.items():
        assert len(tcols) == len(set(tcols)), f"{t} 出现重复列名"


@pytest.mark.parametrize("seed", [_seed_v8, _seed_v12, _seed_v13_stamped, _seed_v15_negative_runs, _seed_v16])
def test_user_data_migrations_idempotent(tmp_user_db, seed):
    """重复运行 ensure_schema（含回填/补列/原图归一数据迁移）→ 第二次无变更。"""
    seed(tmp_user_db)

    sm.ensure_schema("user")
    result2 = sm.ensure_schema("user")

    assert result2["applied"] == []


@pytest.mark.parametrize(
    "pragma",
    ["PRAGMA user_version = 3", "PRAGMA user_version = 4", "PRAGMA user_version = 5", "PRAGMA user_version = 9"],
)
def test_user_migrations_skip_when_no_tables(tmp_user_db, pragma):
    """库为空（无表）时迁移跳过、不抛异常，且版本推进到最新。"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute(pragma)
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert result["applied"], "应记录迁移（即便无表可改）"


def test_user_v15_to_v16_skips_missing_table(tmp_user_db):
    """无 user_blueprints 表的库 → 跳过原图归一，但不阻断版本推进。"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("PRAGMA user_version = 15")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert any("跳过" in s for s in result["applied"])


def _set_user_version(db_path, version: int) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    conn.close()


def _user_version(db_path) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def test_user_migration_blocked_when_backup_fails(tmp_user_db, monkeypatch):
    """备份失败 → user.db 不迁移（不可重建的用户库没有快照就不许动）"""
    _set_user_version(tmp_user_db, 17)
    monkeypatch.setattr(sm, "_backup_db", lambda _p: None)

    result = sm.ensure_schema("user")

    assert result["failed"] is True
    assert result["applied"] == []
    assert _user_version(tmp_user_db) == 17, "阻断时版本号不得前进"


def test_mkt_migration_continues_when_backup_fails(tmp_mkt_db, monkeypatch):
    """缓存库是重建得来的 → 备份失败不阻断（与 user 的刻意区别）"""
    _create_mkt_v1(tmp_mkt_db)
    monkeypatch.setattr(sm, "_backup_db", lambda _p: None)

    result = sm.ensure_schema("mkt")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["mkt"]
    assert not result.get("failed")


def test_missing_migration_function_does_not_advance_version(tmp_user_db, monkeypatch):
    """迁移函数缺失 → 停在原版本并报错，绝不静默把旧库标成最新版"""
    _set_user_version(tmp_user_db, 17)
    monkeypatch.setattr(sm, "_backup_db", lambda p: f"{p}.bak")
    monkeypatch.setitem(sm._MIGRATIONS["user"], 17, None)

    result = sm.ensure_schema("user")

    assert result["failed"] is True
    assert result["applied"] == []
    assert _user_version(tmp_user_db) == 17


def test_bp_v2_to_v3_adds_lookup_indexes(tmp_path, monkeypatch):
    """bp v2→v3：补蓝图表查找索引（逐件研究成本实测 3.92ms → 0.10ms），重复运行幂等"""
    db_path = tmp_path / "blueprint.db"
    monkeypatch.setitem(sm._DB_PATH_MAP, "bp", str(db_path))
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT,
            material_type_id INTEGER, quantity INTEGER, wastefactor INTEGER,
            PRIMARY KEY (blueprint_type_id, activity, material_type_id));
        CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT,
            product_type_id INTEGER, quantity INTEGER, probability REAL,
            PRIMARY KEY (blueprint_type_id, activity, product_type_id));
        CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER,
            PRIMARY KEY (blueprint_type_id, activity));
        """
    )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("bp")

    conn = sqlite3.connect(str(db_path))
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    conn.close()
    assert {"idx_bp_materials_bp_act", "idx_bp_products_prod_act", "idx_bp_activities_bp"} <= names
    assert result["after"] == 3
    assert sm.ensure_schema("bp")["applied"] == []  # 幂等


def test_mkt_v5_to_v6_creates_index_daily_and_ai_cache(tmp_mkt_db):
    """mkt v5→v6：创建 market_index_daily 物化表及索引、price_history(region_id, date) 索引与 ai_brief_cache。"""
    conn = sqlite3.connect(str(tmp_mkt_db))
    conn.execute(
        """
        CREATE TABLE price_history (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            average REAL,
            volume INTEGER,
            PRIMARY KEY (type_id, region_id, date)
        )
        """
    )
    conn.execute("PRAGMA user_version = 5")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("mkt")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["mkt"]
    assert not result.get("failed")
    conn = sqlite3.connect(str(tmp_mkt_db))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    conn.close()
    assert {"market_index_daily", "ai_brief_cache"} <= tables
    assert {"idx_market_index_daily_region_date", "idx_price_history_region_date"} <= indexes
    assert sm.ensure_schema("mkt")["applied"] == []  # 幂等


def test_user_v24_to_v25_drops_duplicate_index_and_consolidates_tables(tmp_user_db):
    """user v24→v25：删除重复索引 idx_prod_plans_bp，保留 idx_prod_plans_assigned_bp 并收口运行期建表。"""
    conn = sqlite3.connect(str(tmp_user_db))
    conn.execute("CREATE TABLE production_plans (id INTEGER PRIMARY KEY, assigned_blueprint_id INTEGER)")
    conn.execute("CREATE INDEX idx_prod_plans_bp ON production_plans(assigned_blueprint_id)")
    conn.execute("CREATE INDEX idx_prod_plans_assigned_bp ON production_plans(assigned_blueprint_id)")
    conn.execute("PRAGMA user_version = 24")
    conn.commit()
    conn.close()

    result = sm.ensure_schema("user")

    assert result["after"] == sm.DB_SCHEMA_VERSIONS["user"]
    assert not result.get("failed")
    conn = sqlite3.connect(str(tmp_user_db))
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    conn.close()
    assert "idx_prod_plans_bp" not in indexes
    assert "idx_prod_plans_assigned_bp" in indexes
    assert {
        "watchlist_items",
        "hangars",
        "inventory_items",
        "user_blueprints",
        "ai_trading_profile",
        "ai_brief_history",
    } <= tables
    assert sm.ensure_schema("user")["applied"] == []  # 幂等


def test_fresh_user_baseline_initializes_v29_with_all_core_tables(tmp_user_db):
    """洁净基线 DDL：新建 user.db 直接达到 v29，包含全部核心表与关键列且重复 ensure_schema 幂等。"""
    sm.init_fresh_user_db(tmp_user_db)
    conn = sqlite3.connect(str(tmp_user_db))
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    watchlist_cols = {r[1] for r in conn.execute("PRAGMA table_info(watchlist_items)")}
    open_orders_cols = {r[1] for r in conn.execute("PRAGMA table_info(open_orders)")}
    order_events_cols = {r[1] for r in conn.execute("PRAGMA table_info(order_events)")}
    conn.close()

    assert version == sm.DB_SCHEMA_VERSIONS["user"] == sm.USER_BASELINE_VERSION
    assert {
        "hangars",
        "inventory_items",
        "user_blueprints",
        "production_plans",
        "plan_blueprint_bindings",
        "price_snapshots",
        "asset_snapshots",
        "open_orders",
        "order_events",
        "esi_tokens",
        "watchlist_items",
        "ai_trading_profile",
        "ai_brief_history",
        "kv_settings",
        "esi_industry_jobs",
        "plan_esi_job_bindings",
        "inventory_ledger",
    } <= tables
    assert "buy_trigger_mode" in watchlist_cols
    assert {"unit_cost", "escrow"} <= open_orders_cols
    assert {"type_id", "char_id", "unit_cost", "source", "realized_profit"} <= order_events_cols
    assert sm.ensure_schema("user")["applied"] == []
