"""user 库后期 schema 迁移函数（v15→v26）与相关表结构 DDL 常量。"""

import os
import sqlite3

# v16→v17：资产快照 + 挂单两张表（物品查询页空闲态仪表盘）。
# 单一事实来源：迁移函数与测试共用同一段 DDL，避免测试手抄副本与迁移漂移。
_USER_V17_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS asset_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snap_date TEXT NOT NULL UNIQUE,          -- YYYY-MM-DD（本地日期），每天一行
    total REAL DEFAULT 0,                    -- 总资产（库存 + 挂单 + 钱包）
    orders REAL DEFAULT 0,                   -- 挂单金额（卖单按 sell 价、买单按 buy 价）
    inventory REAL DEFAULT 0,                -- 库存材料金额
    wallet REAL DEFAULT 0,                   -- 钱包余额（用户手填）
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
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
    char_id INTEGER DEFAULT 0,               -- 挂单归属角色（ESI 给 character_id；日志导出取 charID 列；启发式解析取不到时为 0）
    is_corp INTEGER DEFAULT 0,               -- 军团单标记（个人单/军团单是两份独立导出，混着比会把对方判成「已成交」）
    imported_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


# 订单变动台账（v17→v18）。与 `services/asset_snapshot_service.SCHEMA` 的同名表保持一致
# （那边用 IF NOT EXISTS 兜底新库/测试，两边重复执行幂等）。
_ORDER_EVENTS_SQL = """
CREATE TABLE IF NOT EXISTS order_events (
    order_id INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    outcome TEXT DEFAULT '',        -- filled / cancelled
    is_buy INTEGER DEFAULT 0,
    price REAL DEFAULT 0,
    volume INTEGER DEFAULT 0,
    delta REAL DEFAULT 0,           -- 本次对钱包余额的增减（ISK，正=加）
    PRIMARY KEY (order_id, applied_at)
);
"""


# ESI OAuth 刷新令牌（v18→v19）。**不可重建的用户数据** —— 丢了就得让用户
# 重新走一遍浏览器授权，所以放 user.db 而不是 settings.json。
# 每次刷新后必须把响应里的 refresh_token 原样写回：CCP 文档明说返回的令牌
# 可能和提交的不同（会启用轮换），只存第一次那个迟早失效。
# 使用方也会执行同一段 DDL 兜底：
# `sqlite3.connect` 会创建空库文件，全新安装时它可能晚于 schema 迁移才出现。
ESI_TOKENS_SQL = """
CREATE TABLE IF NOT EXISTS esi_tokens (
    character_id INTEGER PRIMARY KEY,
    character_name TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    access_token TEXT,
    access_expires_at TEXT,                -- %Y-%m-%dT%H:%M:%SZ，读时比较，剩 <60s 即刷新
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


_USER_V25_TABLES_SQL = """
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
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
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
CREATE UNIQUE INDEX IF NOT EXISTS idx_inv_item ON inventory_items(hangar_id, type_id);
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
    FOREIGN KEY (hangar_id) REFERENCES hangars(id) ON DELETE CASCADE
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
"""


def _migrate_user_v15_to_v16(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v15→v16: user_blueprints 原图权威化（runs<0 → is_bpo=1, runs=0）。

    游戏里原图的「流程数」列本就显示 -1，故 `runs < 0` 即原图。归一后
    `is_bpo` 成为「原图」的唯一权威（该状态永不消耗、永不删除），`runs` 恒为
    非负。解析侧同步把 `runs<0` 与英文 Original 判为原图，使「粘贴 → 落库」
    成为不动点（见 domain/blueprint_sync.normalize_clipboard_attr），否则下次
    剪贴板全量同步会按 is_bpo 不同把本迁移的结果删旧插新。

    第二条 UPDATE 是未来守卫：把任何 `is_bpo=1` 却带非零 runs 的行一并归一
    （现库命中 0 行），保证原图行的形态唯一。
    幂等：重复运行两条 UPDATE 各命中 0 行。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "user_blueprints"):
            return "user_blueprints 表不存在，跳过"
        neg = c.execute("UPDATE user_blueprints SET is_bpo=1, runs=0 WHERE runs < 0").rowcount
        norm = c.execute("UPDATE user_blueprints SET runs=0 WHERE is_bpo=1 AND runs <> 0").rowcount
        if own_conn:
            c.commit()
    finally:
        if own_conn:
            c.close()
    return f"原图归一：runs<0 → is_bpo=1/runs=0 共 {neg} 行；is_bpo=1 行 runs 归一 {norm} 行"


def _migrate_user_v16_to_v17(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v16→v17: 新增 asset_snapshots（每日资产快照）与 open_orders（挂单）两张表。

    供「物品查询页空闲态仪表盘」使用：资产折线图按天记录总资产/挂单/库存/钱包，
    挂单列表从游戏导出的本地订单文件导入。仅加表，不改既有列。
    幂等：CREATE TABLE IF NOT EXISTS，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        _sm._exec_statements(c, _USER_V17_TABLES_SQL)
        if own_conn:
            c.commit()
        return "新增 asset_snapshots / open_orders 表"
    except sqlite3.OperationalError as e:
        if "duplicate" in str(e).lower():
            return "asset_snapshots / open_orders 表已存在（跳过）"
        raise
    finally:
        if own_conn:
            c.close()


def _migrate_user_v17_to_v18(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v17→v18: asset_snapshots 新增 line_value 列 + 新增 order_events 台账表。

    - ``line_value``：资产折线图第 5 条线「运行中产线价值」（只取制造中产线的
      材料占用 × 卖单价）。存量行的历史值补 0 —— 那一天没记过这条线，不该编造。
    - ``order_events``：用户确认「订单变动」（成交 / 手动撤销）后落一条台账。
      **只做记录**，不参与任何计算 —— 钱包余额的增减是当次动作做的，台账是事后可查的凭据。
      ``order_id`` 不设外键：挂单随时会被清掉，台账要留得住。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        net = _sm._add_columns(db_path, "asset_snapshots", [("line_value", "REAL DEFAULT 0")], conn=c)
        _sm._exec_statements(c, _ORDER_EVENTS_SQL)
        if own_conn:
            c.commit()
        return f"asset_snapshots.line_value (新增 {net} 列) + order_events 表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v18_to_v19(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v18→v19: 新增 esi_tokens 表（按角色绑定 ESI 刷新令牌）。

    每个角色一行，主键是 ESI 的 character_id。只加表，不改既有列。
    幂等：CREATE TABLE IF NOT EXISTS，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        _sm._exec_statements(c, ESI_TOKENS_SQL)
        if own_conn:
            c.commit()
        return "新增 esi_tokens 表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v19_to_v20(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v19→v20: open_orders 加归属列 ``char_id`` / ``is_corp``。

    挂单有两个来源（游戏日志导出、ESI），一个账号还能绑多个角色，而变动识别是拿
    「表里现有的全部」和「本次拿到的全部」做差 —— 不分组就会把别的角色、或另一份
    导出（个人单 / 军团单）里的挂单判成「已成交」，进而**错误增减钱包**。

    存量行补 0（归属未知），所以升级后首次导入时这些老行不参与比较 —— 表现为
    **漏报一次而不是误扣**；``order_id`` 是主键（``INSERT OR REPLACE``），第一遍
    导入就把它们改写成真值，第二遍起恢复正常。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        net = _sm._add_columns(
            db_path,
            "open_orders",
            [("char_id", "INTEGER DEFAULT 0"), ("is_corp", "INTEGER DEFAULT 0")],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"open_orders.char_id/is_corp (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v20_to_v21(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v20→v21: 回填制造计划的 ``product_name``（按 ``product_type_id`` 取 SDE 权威名）。

    成因：多蓝图批量加入规划时，worker 只收一个 ``product_name``（调用方取
    ``valid[0]``），而一次多选可以横跨**多种产品** —— 于是整批行都写成第一张蓝图的
    产品名。``product_type_id`` 一直是对的，只有这个冗余展示列串味，所以界面上表现成
    「几条不同产品的产线名字全变成同一个」（实测用户库 3 行「索敌增强器 II」/
    「中型工业核心 II」被写成「金星 II」）。代码侧已修。

    **只碰制造计划**：科研计划（``activity`` 为 copying/invention/…）的
    ``product_type_id`` 存的是**蓝图 id**、``product_name`` 是蓝图名，与 ``item``
    表的口径不是一回事（``services/research_plans.py``），改了反而会弄坏。

    幂等：只 UPDATE 与 SDE 真名不同的行；reference.db 缺失或查不到该 type_id 时跳过。
    """
    from services.infra import schema_migrations as _sm

    ref_path = _sm._DB_PATH_MAP["ref"]
    if not os.path.exists(ref_path):
        return "reference.db 不存在，跳过"
    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "production_plans"):
            return "production_plans 表不存在，跳过"
        if c.in_transaction:
            c.commit()
        c.execute("ATTACH DATABASE ? AS refdb", (ref_path,))
        try:
            if not c.execute("SELECT 1 FROM refdb.sqlite_master WHERE type='table' AND name='item'").fetchone():
                return "reference.db 没有 item 表，跳过"
            cur = c.execute(
                """
                UPDATE production_plans
                   SET product_name = (
                       SELECT COALESCE(NULLIF(TRIM(i.zh_name), ''), i.en_name)
                         FROM refdb.item i
                        WHERE i.type_id = production_plans.product_type_id
                   )
                 WHERE (activity IS NULL OR activity = 'manufacturing')
                   AND EXISTS (
                       SELECT 1 FROM refdb.item i
                        WHERE i.type_id = production_plans.product_type_id
                          AND COALESCE(NULLIF(TRIM(i.zh_name), ''), i.en_name)
                              IS NOT production_plans.product_name
                   )
                """
            )
            changed = cur.rowcount
            c.commit()
        finally:
            if c.in_transaction:
                c.rollback()
            c.execute("DETACH DATABASE refdb")
        return f"回填 {changed} 条制造计划的产品名"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v21_to_v22(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v21→v22: watchlist_items 新增 ``added_price`` 列（加入关注时的 Jita 卖价）。

    关注表要显示「加入时 → 现在」的涨跌，`added_price` 是那一端的锚点。
    存量行**一律留 NULL**：加入时的价格在过去没记过，编不出来；读端见到 NULL 就不显示涨跌。
    取不到价格时写 NULL 而不是 0 —— 0 会被读端当成「那时卖 0 ISK」，涨跌算成无穷大。
    幂等：已存在的列跳过，重复运行无变化。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if not _sm._table_exists(c, "watchlist_items"):
            return "watchlist_items 表不存在，跳过"
        net = _sm._add_columns(db_path, "watchlist_items", [("added_price", "REAL DEFAULT NULL")], conn=c)
        if own_conn:
            c.commit()
        return f"watchlist_items.added_price (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v22_to_v23(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v22→v23: production_plans 新增 ``bp_attempt_short``（发明强制完成的尝试流程缺口）。

    03-3：启动按「声明尝试数 = runs×parallels」扣材料，完成就必须消耗同样多的输入流程。
    绑定 BPC 可用流程不足时，非强制完成会拒绝；用户明确强制放行时把缺口
    （声明尝试数 − 实际可用流程）写进本列留痕，不再静默少扣后直接 completed。
    **存量行一律 NULL**（= 无缺口/未发生），不误标历史计划。
    幂等：列已存在的库跳过（`_add_columns` 吞 duplicate）。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        net = _sm._add_columns(db_path, "production_plans", [("bp_attempt_short", "INTEGER DEFAULT NULL")], conn=c)
        if own_conn:
            c.commit()
        return f"production_plans.bp_attempt_short (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v23_to_v24(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v23→v24: production_plans 新增 ``subitem_cost_snapshot``（子项自制成本固化）。

    03-11：母项成本依赖同组子项计划行（`plan_metrics.mother_subitem_cost_map`）；子项行
    被删除（母项下线自动清理 / 手动删行）后取不到自制价，母项成本回退**买入市价** →
    偏高、利润被吃掉。删除前把子项「单件自制成本 + 覆盖数量」固化进母项本列，读端优先
    用现算子项、缺失类型从 snapshot 回退，口径与删除前一致。
    格式：``{"<product_type_id>": {"unit_cost": float, "covered_qty": float|null}}``。
    **存量行留空串**（= 没发生过固化的老计划），读端按无 snapshot 处理。
    幂等：列已存在的库跳过（`_add_columns` 吞 duplicate）。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        net = _sm._add_columns(db_path, "production_plans", [("subitem_cost_snapshot", "TEXT DEFAULT ''")], conn=c)
        if own_conn:
            c.commit()
        return f"production_plans.subitem_cost_snapshot (新增 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v24_to_v25(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v24→v25: 删除重复索引 idx_prod_plans_bp，收口 watchlist / inventory / AI 表结构。

    - 删除与 ``idx_prod_plans_assigned_bp`` 完全重复的 ``idx_prod_plans_bp``。
    - 将此前分散在 ``watchlist_manager.py`` / ``inventory_manager.py`` / ``ai_bridge.py``
      的运行期建表收口到集中迁移（幂等 IF NOT EXISTS + 补齐可选列）。
    """
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute("DROP INDEX IF EXISTS idx_prod_plans_bp")
        if _sm._table_exists(c, "production_plans"):
            plan_cols = {str(r[1]) for r in c.execute("PRAGMA table_info(production_plans)").fetchall()}
            if "assigned_blueprint_id" in plan_cols:
                c.execute(
                    "CREATE INDEX IF NOT EXISTS idx_prod_plans_assigned_bp ON production_plans(assigned_blueprint_id)"
                )
        _sm._exec_statements(c, _USER_V25_TABLES_SQL)
        net = 0
        net += _sm._add_columns(
            db_path,
            "watchlist_items",
            [
                ("volume_ratio_threshold", "REAL"),
                ("min_net_spread_pct", "REAL"),
                ("last_alert_at", "TEXT"),
                ("added_price", "REAL DEFAULT NULL"),
            ],
            conn=c,
        )
        c.execute(
            """DELETE FROM watchlist_items
               WHERE id NOT IN (
                   SELECT MAX(id) FROM watchlist_items GROUP BY type_id, region_id
               )"""
        )
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_type_region ON watchlist_items(type_id, region_id)")
        net += _sm._add_columns(
            db_path,
            "ai_brief_history",
            [
                ("direction", "TEXT"),
                ("scope", "TEXT"),
            ],
            conn=c,
        )
        if own_conn:
            c.commit()
        return f"删除重复索引 idx_prod_plans_bp + 收口 watchlist/inventory/ai 表 (补齐 {net} 列)"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v25_to_v26(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v25→v26: 新增 kv_settings 键值配置表。"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS kv_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        if own_conn:
            c.commit()
        return "新增 kv_settings 键值配置表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v26_to_v27(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v26→v27: 为 watchlist_items 增加 buy_trigger_mode 列（默认 'sell'，支持卖一/买一触发切换）。"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if _sm._table_exists(c, "watchlist_items"):
            _sm._add_columns(
                db_path,
                "watchlist_items",
                [("buy_trigger_mode", "TEXT DEFAULT 'sell'")],
                conn=c,
            )
        if own_conn:
            c.commit()
        return "watchlist_items 新增 buy_trigger_mode 列（默认 sell）"
    finally:
        if own_conn:
            c.close()


ESI_INDUSTRY_JOBS_SQL = """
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
)
"""

PLAN_ESI_JOB_BINDINGS_SQL = """
CREATE TABLE IF NOT EXISTS plan_esi_job_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL UNIQUE,
    bind_mode TEXT NOT NULL DEFAULT 'auto',
    created_at TEXT
)
"""


def _migrate_user_v27_to_v28(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v27→v28: user_blueprints 补 esi_item_id/esi_source 列，新建 esi_industry_jobs 与 plan_esi_job_bindings 表。"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if _sm._table_exists(c, "user_blueprints"):
            _sm._add_columns(
                db_path,
                "user_blueprints",
                [("esi_item_id", "INTEGER"), ("esi_source", "TEXT")],
                conn=c,
            )
            c.execute("CREATE INDEX IF NOT EXISTS idx_user_bp_esi_item ON user_blueprints(esi_item_id)")
        c.execute(ESI_INDUSTRY_JOBS_SQL)
        c.execute(PLAN_ESI_JOB_BINDINGS_SQL)
        c.execute("CREATE INDEX IF NOT EXISTS idx_esi_jobs_status ON esi_industry_jobs(status)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_esi_jobs_bp ON esi_industry_jobs(blueprint_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_plan_esi_bind_plan ON plan_esi_job_bindings(plan_id)")
        if own_conn:
            c.commit()
        return "user_blueprints 新增 ESI 列并新建 esi_industry_jobs / plan_esi_job_bindings 表"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v28_to_v29(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v28→v29: open_orders 补 unit_cost/escrow 列，order_events 补 type_id/char_id/unit_cost/source/realized_profit 列。"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        if _sm._table_exists(c, "open_orders"):
            _sm._add_columns(
                db_path,
                "open_orders",
                [("unit_cost", "REAL DEFAULT 0"), ("escrow", "REAL DEFAULT 0")],
                conn=c,
            )
        if _sm._table_exists(c, "order_events"):
            _sm._add_columns(
                db_path,
                "order_events",
                [
                    ("type_id", "INTEGER DEFAULT 0"),
                    ("char_id", "INTEGER DEFAULT 0"),
                    ("unit_cost", "REAL DEFAULT 0"),
                    ("source", "TEXT DEFAULT 'esi'"),
                    ("realized_profit", "REAL DEFAULT 0"),
                ],
                conn=c,
            )
        if own_conn:
            c.commit()
        return "open_orders 新增 unit_cost/escrow 列，order_events 新增 type_id/char_id/unit_cost/source/realized_profit 列"
    finally:
        if own_conn:
            c.close()


INVENTORY_LEDGER_DDL = """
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
)
"""


def _migrate_user_v29_to_v30(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v29→v30: 新增追加式幂等账本表 inventory_ledger 及查询索引。"""
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute(INVENTORY_LEDGER_DDL)
        c.execute("CREATE INDEX IF NOT EXISTS idx_inv_ledger_hangar_type ON inventory_ledger(hangar_id, type_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_inv_ledger_order ON inventory_ledger(order_id)")
        if own_conn:
            c.commit()
        return "新建追加式幂等账本表 inventory_ledger 及查询索引"
    finally:
        if own_conn:
            c.close()


def _migrate_user_v30_to_v31(db_path: str, conn: sqlite3.Connection | None = None) -> str:
    """v30→v31: 为存量 inventory_items 幂等补写期初账本流水并建立重放复合索引。"""
    from domain.inventory_ledger import LedgerEventType, make_idempotency_key
    from services.infra import schema_migrations as _sm

    own_conn = conn is None
    c: sqlite3.Connection = _sm._open(db_path) if conn is None else conn
    try:
        c.execute(INVENTORY_LEDGER_DDL)
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_inv_ledger_hangar_type_id ON inventory_ledger(hangar_id, type_id, id)"
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_inv_ledger_order ON inventory_ledger(order_id)")
        inserted = 0
        has_inv = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_items'").fetchone()
        if has_inv:
            rows = c.execute(
                "SELECT hangar_id, type_id, quantity, cost_price, COALESCE(created_at, datetime('now')) "
                "FROM inventory_items WHERE quantity > 0"
            ).fetchall()
            for hangar_id, type_id, qty, cost, created_at in rows:
                hid, tid = int(hangar_id), int(type_id)
                idem = make_idempotency_key("opening_balance", hid, tid)
                cur = c.execute(
                    """INSERT OR IGNORE INTO inventory_ledger (
                        idempotency_key, hangar_id, type_id, event_type,
                        qty_delta, frozen_delta, unit_cost, sale_price, realized_profit,
                        order_id, char_id, source, note, occurred_at
                    ) VALUES (?, ?, ?, ?, ?, 0, ?, 0, 0, NULL, 0, 'migration_v31', '期初存量导入', ?)""",
                    (idem, hid, tid, LedgerEventType.STOCK_IN.value, int(qty), float(cost or 0.0), str(created_at)),
                )
                if cur.rowcount == 1:
                    inserted += 1
        if own_conn:
            c.commit()
        return f"补写存量期初账本流水 {inserted} 条并建立重放复合索引"
    finally:
        if own_conn:
            c.close()
