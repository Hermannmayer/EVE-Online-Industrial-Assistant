"""
集中式数据库 Schema 版本管理 — PRAGMA user_version

架构：洁净基线 DDL（schema_baseline_user.py）+ 历史增量迁移链（v1–v25 归档只读）。
用法: ensure_all_schemas() 在 Main.py 启动时调用。
所有 schema 变更必须在此注册迁移函数，不得在业务代码中写 ALTER TABLE。

版本号: 整数，从 1 开始。PRAGMA user_version = 0 视为"未知旧库"（空库直接套用基线 DDL）。

自动备份: 每次检测到需要迁移的库，先 VACUUM INTO 一份快照到
<库目录>/backups/ 下（保留最近 BACKUP_KEEP 份），迁移失败/回滚后可手动恢复。
"""

import glob
import inspect
import os
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime

from core.logger import log
from core.paths import (
    BP_DB_PATH as BP_DB_PATH,
)
from core.paths import (
    MKT_DB_PATH as MKT_DB_PATH,
)
from core.paths import (
    REF_DB_PATH as REF_DB_PATH,
)
from core.paths import (
    USR_DB_PATH as USR_DB_PATH,
)
from services.infra.schema_baseline_user import (
    USER_BASELINE_DDL,
    USER_BASELINE_VERSION,
    init_fresh_user_db,
)
from services.infra.schema_migrations_mkt_bp import (
    _MKT_V6_TABLES_SQL,
    _migrate_bp_v1_to_v2,
    _migrate_bp_v2_to_v3,
    _migrate_mkt_v1_to_v2,
    _migrate_mkt_v2_to_v3,
    _migrate_mkt_v3_to_v4,
    _migrate_mkt_v4_to_v5,
    _migrate_mkt_v5_to_v6,
)
from services.infra.schema_migrations_user_early import (
    _PRODUCTION_PLANS_V2_EXT_COLUMNS,
    _migrate_user_v4_to_v5,
    _migrate_user_v5_to_v6,
    _migrate_user_v6_to_v7,
    _migrate_user_v7_to_v8,
    _migrate_user_v8_to_v9,
    _migrate_user_v9_to_v10,
    _migrate_user_v10_to_v11,
    _migrate_user_v11_to_v12,
    _migrate_user_v12_to_v13,
    _migrate_user_v13_to_v14,
    _migrate_user_v14_to_v15,
)
from services.infra.schema_migrations_user_late import (
    _ORDER_EVENTS_SQL,
    _USER_V17_TABLES_SQL,
    _USER_V25_TABLES_SQL,
    ESI_TOKENS_SQL,
    _migrate_user_v15_to_v16,
    _migrate_user_v16_to_v17,
    _migrate_user_v17_to_v18,
    _migrate_user_v18_to_v19,
    _migrate_user_v19_to_v20,
    _migrate_user_v20_to_v21,
    _migrate_user_v21_to_v22,
    _migrate_user_v22_to_v23,
    _migrate_user_v23_to_v24,
    _migrate_user_v24_to_v25,
    _migrate_user_v25_to_v26,
    _migrate_user_v26_to_v27,
    _migrate_user_v27_to_v28,
    _migrate_user_v28_to_v29,
    _migrate_user_v29_to_v30,
    _migrate_user_v30_to_v31,
)
from services.infra.sqlite_open import DB_PATH_MAP as _DB_PATH_MAP

# 迁移前自动备份保留份数
BACKUP_KEEP = 5

# ── 当前 Schema 版本 ──
# 每次有 schema 变更时加 1
DB_SCHEMA_VERSIONS: dict[str, int] = {
    "ref": 1,
    "mkt": 6,  # v1→v2: adjusted_price 列; v2→v3: market_prices(fetch_time) 索引; v3→v4: market_volume_snapshots 统计信息（**不建索引**，理由见迁移函数）; v4→v5: market_prices(region_id, type_id) 索引; v5→v6: market_index_daily 物化表及索引 + price_history(region_id, date) 索引 + ai_brief_cache 表
    "user": 31,  # v1→v2: user_blueprints.cost_per_run;  v2→v3: production_plans 扩展列;  v3→v4: production_plans 执行列;  v4→v5: 机库/计划星系列 + facility_cost_mult 补齐;  v5→v6: hangars 设施类型/设施税/改件;  v6→v7: plan_blueprint_bindings 多蓝图绑定表;  v7→v8: 回填空星系计划（从材料机库带出）;  v8→v9: 修复 production_plans 缺 v2 扩展列的历史库;  v9→v10: production_plans 扣减快照列（撤销精确返还）;  v10→v11: price_snapshots 表收口到迁移;  v11→v12: production_plans 引用式子项需求列（source_mother_ids/component_parent_type_id/demand，共享合并+母项联动重算）;  v12→v13: production_plans 科研作业列（activity/decryptor_type_id/success_rate/research_target_level/actual_output_runs）;  v13→v14: 修复「版本已到 13 但科研列缺失」的历史库;  v14→v15: production_plans 启动成本快照列（material_cost_snapshot，入库/撤销按启动时成本）;  v15→v16: user_blueprints 原图权威化（runs<0 → is_bpo=1/runs=0，-1 退场）;  v16→v17: asset_snapshots / open_orders 表;  v17→v18: asset_snapshots.line_value 列（运行中产线价值）+ order_events 台账表;  v18→v19: esi_tokens 表（按角色绑定的 ESI 刷新令牌）;  v19→v20: open_orders 归属列（char_id/is_corp —— 挂单变动按「角色 × 军团单」分组比较，多来源并存时不再互相误判成交）;  v20→v21: 回填制造计划的 product_name（多蓝图批量加入规划时整批写成第一张蓝图产品名的历史脏数据）;  v21→v22: watchlist_items.added_price（加入关注时的 Jita 卖价，取不到留 NULL）;  v22→v23: production_plans.bp_attempt_short（发明强制完成的尝试流程缺口审计列）;  v23→v24: production_plans.subitem_cost_snapshot（子项删除前固化自制成本，母项成本不回落市价）;  v24→v25: 删除重复索引 idx_prod_plans_bp 并收口 watchlist/inventory/ai_trading_profile/ai_brief_history 表结构;  v25→v26: kv_settings 键值配置表;  v26→v27: watchlist_items.buy_trigger_mode;  v27→v28: user_blueprints ESI 列 + esi_industry_jobs + plan_esi_job_bindings;  v28→v29: open_orders 补 unit_cost/escrow + order_events 补 type_id/char_id/unit_cost/source/realized_profit;  v29→v30: 追加式幂等账本表 inventory_ledger;  v30→v31: 存量库存期初账本流水回填与重放复合索引
    "bp": 3,  # v1→v2: blueprint_materials.wastefactor 列;  v2→v3: 蓝图表查找索引（逐件研究成本 37×）
}

# ── 迁移函数 ──
# 签名: (db_path: str) -> str  返回人类可读描述


@contextmanager
def _with_conn(db_path: str, conn: sqlite3.Connection | None):
    """复用传入连接或打开新连接；仅在自建连接时负责关闭。"""
    own_conn = conn is None
    c: sqlite3.Connection = _open(db_path) if conn is None else conn
    try:
        yield c, own_conn
    finally:
        if own_conn:
            c.close()


def _exec_statements(conn: sqlite3.Connection, sql: str) -> None:
    """在当前事务内逐条执行分号分隔的 SQL 语句（避免 executescript 隐式提交）。"""
    for raw in sql.split(";"):
        stmt = raw.strip()
        if stmt:
            conn.execute(stmt)


def _make_add_columns_migration(
    table: str,
    columns: list[tuple[str, str]],
    label: str,
    *,
    post_sql: tuple[str, ...] = (),
) -> Callable[..., str]:
    """构建幂等加列迁移函数（表不存在时跳过，可选附带建索引等后续 SQL）。"""

    def _migrate(db_path: str, conn: sqlite3.Connection | None = None) -> str:
        with _with_conn(db_path, conn) as (c, own_conn):
            if not _table_exists(c, table):
                return f"{table} 表不存在，跳过"
            net = _add_columns(db_path, table, columns, conn=c)
            for sql in post_sql:
                c.execute(sql)
            if own_conn:
                c.commit()
            return f"{label} (新增 {net} 列)"

    return _migrate


def _make_ddl_migration(statements: tuple[str, ...], label: str) -> Callable[..., str]:
    """构建幂等 DDL 迁移函数。"""

    def _migrate(db_path: str, conn: sqlite3.Connection | None = None) -> str:
        with _with_conn(db_path, conn) as (c, own_conn):
            for sql in statements:
                c.execute(sql)
            if own_conn:
                c.commit()
            return label

    return _migrate


_migrate_user_v1_to_v2 = _make_add_columns_migration(
    "user_blueprints",
    [("cost_per_run", "REAL DEFAULT 0")],
    "新增 cost_per_run 列",
)

_migrate_user_v2_to_v3 = _make_add_columns_migration(
    "production_plans",
    _PRODUCTION_PLANS_V2_EXT_COLUMNS,
    "production_plans 扩展列",
)

_migrate_user_v3_to_v4 = _make_add_columns_migration(
    "production_plans",
    [
        ("assigned_blueprint_id", "INTEGER DEFAULT NULL"),
        ("mat_hangar_id", "INTEGER DEFAULT NULL"),
        ("material_short", "TEXT DEFAULT ''"),
    ],
    "production_plans 执行列",
    post_sql=("CREATE INDEX IF NOT EXISTS idx_prod_plans_assigned_bp ON production_plans(assigned_blueprint_id)",),
)


# ── 迁移函数注册 ──
# {库别名: {起始版本: 迁移函数}}
_MIGRATIONS: dict[str, dict[int, Callable[..., str]]] = {
    "mkt": {
        1: _migrate_mkt_v1_to_v2,
        2: _migrate_mkt_v2_to_v3,
        3: _migrate_mkt_v3_to_v4,
        4: _migrate_mkt_v4_to_v5,
        5: _migrate_mkt_v5_to_v6,
    },
    "user": {
        1: _migrate_user_v1_to_v2,
        2: _migrate_user_v2_to_v3,
        3: _migrate_user_v3_to_v4,
        4: _migrate_user_v4_to_v5,
        5: _migrate_user_v5_to_v6,
        6: _migrate_user_v6_to_v7,
        7: _migrate_user_v7_to_v8,
        8: _migrate_user_v8_to_v9,
        9: _migrate_user_v9_to_v10,
        10: _migrate_user_v10_to_v11,
        11: _migrate_user_v11_to_v12,
        12: _migrate_user_v12_to_v13,
        13: _migrate_user_v13_to_v14,
        14: _migrate_user_v14_to_v15,
        15: _migrate_user_v15_to_v16,
        16: _migrate_user_v16_to_v17,
        17: _migrate_user_v17_to_v18,
        18: _migrate_user_v18_to_v19,
        19: _migrate_user_v19_to_v20,
        20: _migrate_user_v20_to_v21,
        21: _migrate_user_v21_to_v22,
        22: _migrate_user_v22_to_v23,
        23: _migrate_user_v23_to_v24,
        24: _migrate_user_v24_to_v25,
        25: _migrate_user_v25_to_v26,
        26: _migrate_user_v26_to_v27,
        27: _migrate_user_v27_to_v28,
        28: _migrate_user_v28_to_v29,
        29: _migrate_user_v29_to_v30,
        30: _migrate_user_v30_to_v31,
    },
    "bp": {
        1: _migrate_bp_v1_to_v2,
        2: _migrate_bp_v2_to_v3,
    },
}


# ═══════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    """检查连接中是否存在指定表"""
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return cur.fetchone() is not None


#: 幂等性能复合索引（启动检查时确保就绪，避免只读库或历史库报错）。
_PERF_INDEXES: dict[str, tuple[tuple[str, str], ...]] = {
    "mkt": (
        (
            "market_prices",
            "CREATE INDEX IF NOT EXISTS idx_market_prices_type_region ON market_prices(type_id, region_id)",
        ),
        (
            "market_index_daily",
            "CREATE INDEX IF NOT EXISTS idx_market_index_daily_region_date ON market_index_daily(region_id, date)",
        ),
    ),
    "ref": (
        (
            "industry_system_costs",
            "CREATE INDEX IF NOT EXISTS idx_isc_sys_act ON industry_system_costs(solar_system_id, activity)",
        ),
    ),
    "user": (
        (
            "production_plans",
            "CREATE INDEX IF NOT EXISTS idx_prod_plans_status_sub ON production_plans(status, sub_level)",
        ),
        (
            "open_orders",
            "CREATE INDEX IF NOT EXISTS idx_open_orders_type_rem ON open_orders(type_id, volume_remain)",
        ),
    ),
}


def _ensure_perf_indexes(db_alias: str, conn: sqlite3.Connection) -> None:
    """幂等创建复合性能索引；只读库或表/列缺失时安全跳过。"""
    specs = _PERF_INDEXES.get(db_alias, ())
    if not specs:
        return
    changed = False
    for table, ddl in specs:
        try:
            if not _table_exists(conn, table):
                continue
            conn.execute(ddl)
            changed = True
        except sqlite3.OperationalError:
            log.debug("跳过性能索引创建 db=%s table=%s", db_alias, table, exc_info=True)
    if changed:
        try:
            conn.commit()
        except sqlite3.OperationalError:
            log.debug("提交性能索引失败 db=%s", db_alias, exc_info=True)


def _add_columns(
    db_path: str,
    table: str,
    columns: list[tuple[str, str]],
    conn: sqlite3.Connection | None = None,
) -> int:
    """批量 ADD COLUMN，忽略已存在的列。返回实际新增的列数。

    表不存在时**留痕后跳过**（返回 0）：迁移函数可能跑在尚未建表的旧/临时库上，
    静默跳过会让「迁移跑完但列没补上」无从排查（06-3 审计要求 warning）。
    """
    added = 0
    own_conn = conn is None
    c: sqlite3.Connection = _open(db_path) if conn is None else conn
    try:
        if not _table_exists(c, table):
            log.warning(
                "补列跳过：表 %s 不存在（待补 %d 列：%s）",
                table,
                len(columns),
                ",".join(name for name, _type in columns),
            )
            return 0
        for col_name, col_type in columns:
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                added += 1
            except sqlite3.OperationalError as e:
                if "duplicate" in str(e).lower():
                    continue
                raise
        if own_conn:
            c.commit()
        return added
    finally:
        if own_conn:
            c.close()


def _open(db_path: str) -> sqlite3.Connection:
    """打开连接（带 busy_timeout=30000，容忍启动期短暂写锁/被强杀后的句柄未释放）"""
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def _get_version(db_path: str) -> int:
    """读取 PRAGMA user_version"""
    conn = _open(db_path)
    try:
        v = conn.execute("PRAGMA user_version").fetchone()[0]
        return int(v)
    finally:
        conn.close()


def _set_version(db_path: str, version: int):
    """写入 PRAGMA user_version"""
    conn = _open(db_path)
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _backup_db(db_path: str) -> str | None:
    """迁移前对库做一致快照（VACUUM INTO），返回备份文件路径；失败返回 None。

    备份目录跟随库文件（<库目录>/backups/），打包环境与测试临时库自动各归其位。
    保留最近 BACKUP_KEEP 份；备份失败不阻断迁移（仅告警）。
    """
    try:
        backup_dir = os.path.join(os.path.dirname(db_path), "backups")
        os.makedirs(backup_dir, exist_ok=True)
        base = os.path.basename(db_path)
        name, _ = os.path.splitext(base)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = os.path.join(backup_dir, f"{name}-{ts}.db")
        if os.path.exists(target):  # 秒级时间戳冲突（几乎不可能）
            os.unlink(target)
        conn = _open(db_path)
        try:
            conn.execute("VACUUM INTO ?", (target,))
        finally:
            conn.close()
        _cleanup_old_backups(backup_dir, f"{name}-*.db")
        log.info("  💾 已备份 %s → %s", base, target)
        return target
    except Exception:
        log.warning("  ⚠️ 迁移前备份失败（不阻断迁移）: %s", db_path, exc_info=True)
        return None


def _cleanup_old_backups(backup_dir: str, pattern: str, keep: int = BACKUP_KEEP) -> None:
    """保留最近 keep 份备份，删除更早的。删除失败仅告警，不阻断。"""
    try:
        backups = sorted(
            glob.glob(os.path.join(backup_dir, pattern)),
            key=os.path.getmtime,
            reverse=True,
        )
    except OSError:
        return
    for old in backups[keep:]:
        try:
            os.remove(old)
        except OSError:
            log.warning("  ⚠️ 清理旧备份失败: %s", old, exc_info=True)


def _rebuild_table(db_path: str, table: str, create_sql: str, copy_columns: list[str]) -> None:
    """大变动迁移：重建表结构并保留数据（改列类型/拆表/合并/重命名列）。

    SQLite 的 ALTER TABLE 只支持加列；要改列类型/拆表/合并时必须走
    建新表→复制→换名的标准流程。本函数在单个事务内完成：
    旧表改名 → 建新表 → INSERT...SELECT 复制 → 删旧表。
    ALTER/DROP 在 SQLite 中均可回滚，任一步失败整体回滚，原表与数据完好。
    幂等可重入：失败已回滚，无 __old 残留。

    Args:
        db_path: 库文件路径
        table: 要重建的表名（create_sql 必须建同名表）
        create_sql: 新表完整 CREATE TABLE 语句
        copy_columns: 需从旧表复制的列名列表（新表须含这些列；新列留默认值）
    """
    old_table = f"{table}__old"
    cols = ", ".join(copy_columns)
    conn = _open(db_path)
    try:
        conn.execute("BEGIN")
        conn.execute(f"ALTER TABLE {table} RENAME TO {old_table}")
        conn.execute(create_sql)
        conn.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM {old_table}")
        conn.execute(f"DROP TABLE {old_table}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ═══════════════════════════════════════════
#  公开 API
# ═══════════════════════════════════════════


def _restore_from_backup(db_path: str, backup_path: str) -> bool:
    """从迁移前备份恢复目标库（用于迁移失败回滚）。"""
    if not backup_path or not os.path.exists(backup_path):
        return False
    tmp_restore = f"{db_path}.restore.tmp"
    try:
        if os.path.exists(tmp_restore):
            os.remove(tmp_restore)
        shutil.copyfile(backup_path, tmp_restore)
        with open(tmp_restore, "r+b") as f:
            f.flush()
            os.fsync(f.fileno())
        from services.infra.db_backup import replace_db_with_wal_guard

        replace_db_with_wal_guard(tmp_restore, db_path)
        return True
    except Exception:
        # 吞的是 OSError：回滚失败时由上层继续读取真实磁盘版本
        if os.path.exists(tmp_restore):
            try:
                os.remove(tmp_restore)
            except OSError:
                log.debug("清理临时回滚文件失败: %s", tmp_restore, exc_info=True)
        log.exception("  ❌ 迁移失败后从备份回滚失败: %s ← %s", db_path, backup_path)
        return False


def _read_disk_version_safe(db_path: str) -> int | None:
    """安全读取磁盘上的真实 PRAGMA user_version，读取失败返回 None。"""
    try:
        return _get_version(db_path)
    except Exception:
        # 吞的是 sqlite3.Error / OSError：诊断回读失败时返回 None
        log.debug("services/schema_migrations.py:1319 suppressed exception", exc_info=True)
        return None


def ensure_schema(db_alias: str) -> dict:
    """检查并迁移单个库的 schema。

    Args:
        db_alias: 库别名 ('ref', 'mkt', 'user', 'bp')

    Returns:
        {"before": int|None, "after": int|None, "applied": list[str], "failed": bool}
        before/after 为 None 表示库文件不存在或检查失败（跳过）；failed=True 表示
        检查/迁移过程抛异常（区别于「库缺失」）。
    """
    db_path = _DB_PATH_MAP.get(db_alias)
    if not db_path or not os.path.exists(db_path):
        return {"before": None, "after": None, "applied": [], "backup": None}

    on_disk: int | None = None
    backup: str | None = None
    applied: list[str] = []
    conn: sqlite3.Connection | None = None
    try:
        current = DB_SCHEMA_VERSIONS.get(db_alias, 1)
        on_disk = _get_version(db_path)

        if on_disk == 0:
            if db_alias == "user":
                probe = _open(db_path)
                try:
                    has_tables = (
                        probe.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
                        ).fetchone()
                        is not None
                    )
                    if not has_tables:
                        probe.executescript(USER_BASELINE_DDL)
                        probe.execute(f"PRAGMA user_version = {current}")
                        probe.commit()
                        _ensure_perf_indexes(db_alias, probe)
                        return {
                            "before": 0,
                            "after": current,
                            "applied": [f"v0→v{current}: 应用洁净基线 DDL"],
                            "backup": None,
                        }
                finally:
                    probe.close()
            on_disk = 1

        if on_disk > current:
            log.warning("  ⚠️ %s: 数据库版本 v%s > 代码版本 v%s，跳过", db_alias, on_disk, current)
            return {"before": on_disk, "after": on_disk, "applied": [], "backup": None}

        if on_disk < current:
            backup = _backup_db(db_path)
            if backup is None and db_alias == "user":
                log.error("  ❌ user: 迁移前备份失败，已阻断迁移（用户库没有可回滚快照时不继续）")
                return {"before": on_disk, "after": on_disk, "applied": [], "failed": True, "backup": None}

        conn = _open(db_path)
        for v in range(on_disk, current):
            mig = _MIGRATIONS.get(db_alias, {}).get(v)
            if not mig:
                log.error("  ❌ %s: 缺少 v%s→v%s 的迁移函数，已停止迁移（版本号保持 v%s）", db_alias, v, v + 1, v)
                if conn.in_transaction:
                    conn.rollback()
                conn.close()
                conn = None
                if backup and _restore_from_backup(db_path, backup):
                    applied = []
                actual_after = _read_disk_version_safe(db_path)
                return {
                    "before": on_disk,
                    "after": actual_after,
                    "applied": applied,
                    "failed": True,
                    "backup": backup,
                }
            if "conn" in inspect.signature(mig).parameters:
                desc = mig(db_path, conn=conn)
            else:
                desc = mig(db_path)
            conn.execute(f"PRAGMA user_version = {v + 1}")
            conn.commit()
            applied.append(f"v{v}→v{v + 1}: {desc}")

        if int(conn.execute("PRAGMA user_version").fetchone()[0]) == 0:
            conn.execute(f"PRAGMA user_version = {current}")
            conn.commit()
            applied.append(f"v0→v{current}: 初始化版本号")

        after = int(conn.execute("PRAGMA user_version").fetchone()[0])
        _ensure_perf_indexes(db_alias, conn)
        return {"before": on_disk, "after": after, "applied": applied, "backup": backup}

    except Exception:
        if conn is not None:
            try:
                if conn.in_transaction:
                    conn.rollback()
            except Exception:
                # 吞的是 sqlite3.Error：异常处理路径中确保释放连接
                log.debug("services/schema_migrations.py:1403 suppressed exception", exc_info=True)
            try:
                conn.close()
            except Exception:
                # 吞的是 sqlite3.Error：异常处理路径中确保释放连接
                log.debug("services/schema_migrations.py:1408 suppressed exception", exc_info=True)
            conn = None
        if backup and _restore_from_backup(db_path, backup):
            applied = []
        actual_after = _read_disk_version_safe(db_path) if on_disk is not None else None
        log.exception("  ❌ %s: Schema 检查/迁移失败", db_alias)
        return {
            "before": on_disk,
            "after": actual_after,
            "applied": applied,
            "failed": True,
            "backup": backup,
        }
    finally:
        if conn is not None:
            conn.close()


def ensure_all_schemas() -> dict[str, dict]:
    """遍历所有 4 个库，执行必要的 schema 迁移。

    Returns:
        {别名: {"before": int|None, "after": int|None, "applied": [str]}}
        方便 Main.py 展示日志。
    """
    results: dict[str, dict] = {}
    for alias in DB_SCHEMA_VERSIONS:
        results[alias] = ensure_schema(alias)
    user_db_path = _DB_PATH_MAP.get("user")
    if user_db_path and os.path.exists(user_db_path):
        from repositories.plan_repository import PlanRepository

        conn = sqlite3.connect(user_db_path, timeout=30)
        try:
            conn.executescript(PlanRepository.SCHEMA)
            conn.commit()
        finally:
            conn.close()
    return results


def get_db_version(db_alias: str) -> int | None:
    """读取当前库的磁盘版本号（诊断用）"""
    db_path = _DB_PATH_MAP.get(db_alias)
    if not db_path or not os.path.exists(db_path):
        return None
    try:
        return _get_version(db_path)
    except Exception:
        # 吞的是「库文件损坏/权限/版本表异常」：诊断函数按「未知版本」返回 None，不抛给调用方
        log.warning("读取数据库 schema 版本失败 db_path=%s", db_path, exc_info=True)
        return None


def get_expected_version(db_alias: str) -> int | None:
    """返回代码中定义的预期版本号（诊断用）"""
    return DB_SCHEMA_VERSIONS.get(db_alias)


__all__ = [
    "BACKUP_KEEP",
    "DB_SCHEMA_VERSIONS",
    "ESI_TOKENS_SQL",
    "USER_BASELINE_DDL",
    "USER_BASELINE_VERSION",
    "_MIGRATIONS",
    "_MKT_V6_TABLES_SQL",
    "_ORDER_EVENTS_SQL",
    "_PRODUCTION_PLANS_V2_EXT_COLUMNS",
    "_USER_V17_TABLES_SQL",
    "_USER_V25_TABLES_SQL",
    "_add_columns",
    "_ensure_perf_indexes",
    "_migrate_bp_v1_to_v2",
    "_migrate_bp_v2_to_v3",
    "_migrate_mkt_v1_to_v2",
    "_migrate_mkt_v2_to_v3",
    "_migrate_mkt_v3_to_v4",
    "_migrate_mkt_v4_to_v5",
    "_migrate_mkt_v5_to_v6",
    "_migrate_user_v1_to_v2",
    "_migrate_user_v2_to_v3",
    "_migrate_user_v3_to_v4",
    "_migrate_user_v4_to_v5",
    "_migrate_user_v5_to_v6",
    "_migrate_user_v6_to_v7",
    "_migrate_user_v7_to_v8",
    "_migrate_user_v8_to_v9",
    "_migrate_user_v9_to_v10",
    "_migrate_user_v10_to_v11",
    "_migrate_user_v11_to_v12",
    "_migrate_user_v12_to_v13",
    "_migrate_user_v13_to_v14",
    "_migrate_user_v14_to_v15",
    "_migrate_user_v15_to_v16",
    "_migrate_user_v16_to_v17",
    "_migrate_user_v17_to_v18",
    "_migrate_user_v18_to_v19",
    "_migrate_user_v19_to_v20",
    "_migrate_user_v20_to_v21",
    "_migrate_user_v21_to_v22",
    "_migrate_user_v22_to_v23",
    "_migrate_user_v23_to_v24",
    "_migrate_user_v24_to_v25",
    "_migrate_user_v25_to_v26",
    "_migrate_user_v26_to_v27",
    "ensure_all_schemas",
    "ensure_schema",
    "get_db_version",
    "get_expected_version",
    "init_fresh_user_db",
]
