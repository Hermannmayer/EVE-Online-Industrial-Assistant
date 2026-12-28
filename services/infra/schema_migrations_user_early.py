"""user 库早期 schema 迁移函数（v4→v15）与 production_plans v2 扩展列定义。"""

import sqlite3

# production_plans 的 v2 扩展列（v2→v3 首次加入；v8→v9 对「迁移先于建表」的历史库重新补齐）
_PRODUCTION_PLANS_V2_EXT_COLUMNS: list[tuple[str, str]] = [
    ("calculated_time", "REAL DEFAULT 0"),
    ("notes", "TEXT DEFAULT ''"),
    ("group_number", "INTEGER DEFAULT 0"),
    ("sub_level", "INTEGER DEFAULT 0"),
    ("output_location", "TEXT DEFAULT ''"),
    ("market_margin", "REAL DEFAULT 0"),
    ("personal_margin", "REAL DEFAULT 0"),
    ("daily_output", "REAL DEFAULT 0"),
    ("materials_ready", "INTEGER DEFAULT 0"),
    ("iskph", "REAL DEFAULT 0"),
    ("deposit_hangar_id", "INTEGER DEFAULT NULL"),
    ("deposited", "INTEGER DEFAULT 0"),
]


def _migrate_user_v4_to_v5(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v4→v5: hangars/production_plans 加 solar_system_id，并补 v2→v3 遗漏的 facility_cost_mult。

    facility_cost_mult 此前仅存在于 CREATE TABLE 路径，ALTER 迁移遗漏；
    老库在此一并补齐，避免成本计算读到 NULL。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "hangars") and not _sm._table_exists(c, "production_plans"):
            return "hangars/production_plans 表不存在，跳过"
        net = 0
        net += _sm._add_columns(db_path, "hangars", [("solar_system_id", "INTEGER DEFAULT NULL")], conn=c)
        net += _sm._add_columns(
            db_path,
            "production_plans",
            [
                ("solar_system_id", "INTEGER DEFAULT NULL"),
                ("facility_cost_mult", "REAL DEFAULT 1.0"),
            ],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"机库/计划加 solar_system_id (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v5_to_v6(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v5→v6: hangars 加设施类型/设施税/改件 JSON 列（机库级工业配置）"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "hangars"):
            return "hangars 表不存在，跳过"
        net = _sm._add_columns(
            db_path,
            "hangars",
            [
                ("facility_type", "TEXT DEFAULT NULL"),
                ("facility_tax", "REAL DEFAULT NULL"),
                ("rigs", "TEXT DEFAULT NULL"),
            ],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"hangars 工业配置列 (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v6_to_v7(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v6→v7: plan_blueprint_bindings 多蓝图绑定表（一条计划绑定多张库存蓝图）"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute(
            "CREATE TABLE IF NOT EXISTS plan_blueprint_bindings ("
            "plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER DEFAULT 0, "
            "PRIMARY KEY (plan_id, blueprint_id))"
        )
        if own_conn:
            c.commit()
        return "新增 plan_blueprint_bindings 多蓝图绑定表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v7_to_v8(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v7→v8: 回填 production_plans 空星系快照（从材料机库带出）。

    修复成本核算用错星系（空快照 → 回退 sell_hub=吉他 SCI）的历史数据：
    只填补 solar_system_id 为空且有材料机库的计划；机库无星系/未绑定 → 保持 NULL。
    幂等：只 UPDATE 为 NULL 的行，重复运行不产生变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "production_plans") or not _sm._table_exists(c, "hangars"):
            return "production_plans/hangars 表不存在，跳过"
        cur = c.execute(
            """
            UPDATE production_plans
            SET solar_system_id = (
                SELECT solar_system_id FROM hangars WHERE hangars.id = production_plans.mat_hangar_id
            )
            WHERE solar_system_id IS NULL AND mat_hangar_id IS NOT NULL
              AND EXISTS (
                  SELECT 1 FROM hangars
                  WHERE hangars.id = production_plans.mat_hangar_id AND solar_system_id IS NOT NULL
              )
            """
        )
        if own_conn:
            c.commit()
        return f"回填 {cur.rowcount} 条空星系计划"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v8_to_v9(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v8→v9: 对缺失 v2 扩展列的 production_plans 重新补列。

    成因：v2→v3 迁移在 production_plans 尚未建表时运行会跳过加列但仍升版本，
    之后按 CREATE TABLE 路径（industry_view.PLAN_DB_SCHEMA）建出的表缺这 12 列，
    运行时报 no such column（倒计时补算 / 建计划 / 完成入库均受影响）。
    幂等：已存在的列跳过，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "production_plans"):
            return "production_plans 表不存在，跳过"
        net = _sm._add_columns(db_path, "production_plans", _PRODUCTION_PLANS_V2_EXT_COLUMNS, conn=c)
        if own_conn:
            c.commit()
        return f"production_plans 补齐 v2 扩展列 (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v9_to_v10(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v9→v10: production_plans 新增 deducted_materials 列（启动扣减快照，撤销精确返还）。

    撤销返还不再依赖评分重算（评分失败时静默丢材料），
    改为 start_plan 持久化实际扣减 {type_id: qty} JSON，cancel_plan 直接读快照。
    幂等：已存在的列跳过，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "production_plans"):
            return "production_plans 表不存在，跳过"
        net = _sm._add_columns(db_path, "production_plans", [("deducted_materials", "TEXT DEFAULT ''")], conn=c)
        if own_conn:
            c.commit()
        return f"production_plans 扣减快照列 (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v10_to_v11(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v10→v11: price_snapshots 表从 UI 层收口到集中迁移。

    该表用于保存计划价格快照，此前由 IndustryPage.init_plan_db 直接创建。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS price_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                sell_price REAL,
                buy_price REAL,
                snapshot_time TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                UNIQUE(type_id, region_id, snapshot_time)
            )
            """
        )
        if own_conn:
            c.commit()
        return "新增 price_snapshots 表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v11_to_v12(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v11→v12: production_plans 增引用式子项需求列（共享合并 / 母项联动重算）。

    - source_mother_ids: 逗号分隔的母项 plan id（子项被哪些母项引用；空=普通计划/叶子）。
    - component_parent_type_id: 共享树内父组件 type_id（层级/级联删除/采购排除单表推导）。
    - demand: 全局聚合需求（跨所有引用母项）。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        added = _sm._add_columns(
            db_path,
            "production_plans",
            [
                ("source_mother_ids", "TEXT DEFAULT ''"),
                ("component_parent_type_id", "INTEGER DEFAULT NULL"),
                ("demand", "INTEGER DEFAULT 0"),
            ],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"新增引用式子项需求列 {added} 个"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v12_to_v13(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v12→v13: production_plans 增科研作业列（拷贝/发明/ME-TE 研究并入计划）。

    - activity: 作业类型；旧行默认 'manufacturing'（行为完全不变）。
      取值见 domain.research：manufacturing / copying / invention /
      researching_material_efficiency / researching_time_efficiency。
    - decryptor_type_id: 发明用解码器（8 种，见 domain.research.DECRYPTORS）；NULL=不使用。
    - success_rate: 发明的用户覆盖成功率；NULL=按技能算。
    - research_target_level: ME/TE 研究的目标等级。
    - actual_output_runs: 发明完成后手填的实际产出流程；
      NULL=未回填（按期望值估算），0=发明失败，>0=实际拿到的流程数。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        added = _sm._add_columns(
            db_path,
            "production_plans",
            [
                ("activity", "TEXT DEFAULT 'manufacturing'"),
                ("decryptor_type_id", "INTEGER DEFAULT NULL"),
                ("success_rate", "REAL DEFAULT NULL"),
                ("research_target_level", "INTEGER DEFAULT 0"),
                ("actual_output_runs", "INTEGER DEFAULT NULL"),
            ],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"新增科研作业列 {added} 个"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v13_to_v14(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v13→v14: 修复「user_version 已是 13、但科研作业列不存在」的历史库。

    成因：科研列被登记为 v12→v13，而某些库的版本号已先行到 13（例如外部
    以更高版本号运行过、或版本号与迁移函数错配）。此时 v12→v13 **不会执行**
    （ensure_schema 只跑 version < target 的迁移），列永久缺失且版本已前进 ——
    与 v8→v9 修「迁移先于建表」的缺口是同一类问题（见该函数注释）。

    本迁移幂等重放加列，并把可能为 NULL 的 activity 回填成 manufacturing。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        added = _sm._add_columns(
            db_path,
            "production_plans",
            [
                ("activity", "TEXT DEFAULT 'manufacturing'"),
                ("decryptor_type_id", "INTEGER DEFAULT NULL"),
                ("success_rate", "REAL DEFAULT NULL"),
                ("research_target_level", "INTEGER DEFAULT 0"),
                ("actual_output_runs", "INTEGER DEFAULT NULL"),
            ],
            conn=c,
        )
        backfilled = 0
        if _sm._table_exists(c, "production_plans"):
            cur = c.execute(
                "UPDATE production_plans SET activity='manufacturing' WHERE activity IS NULL OR activity=''"
            )
            backfilled = cur.rowcount or 0
        if own_conn:
            c.commit()
        return f"补齐科研作业列 {added} 个，回填 activity {backfilled} 行"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v14_to_v15(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v14→v15: production_plans 新增 material_cost_snapshot 列（启动时成本快照）。

    版本号说明：本迁移原登记为 v12→v13，与「科研作业列」相撞；合并时顺延到 v14→v15，
    使 v12 的老库依次跑完 12→13→14→15，已到 13/14 的库也能补上本列。

    入库/撤销改用**启动那一刻**的真实成本，不再被在产期间的价格重算改写：
    - 重算白名单含 in_progress（industry_view._auto_calculate_plans），会改写 material_cost
    - complete_plan 原先读 material_cost → 下线时按「最后一次重算」的口径入库
    - cancel_plan 原先读「撤销那一刻」的机库加权成本 → 与扣减时不一致

    快照 JSON：``{"total": <启动时材料总成本>, "unit": {"<type_id>": <扣减时加权平均单价>}}``。
    旧计划该列为空 → 完成/撤销回退原有逻辑（向后兼容）。
    幂等：已存在的列跳过，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "production_plans"):
            return "production_plans 表不存在，跳过"
        net = _sm._add_columns(db_path, "production_plans", [("material_cost_snapshot", "TEXT DEFAULT ''")], conn=c)
        if own_conn:
            c.commit()
        return f"production_plans 启动成本快照列 (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()
