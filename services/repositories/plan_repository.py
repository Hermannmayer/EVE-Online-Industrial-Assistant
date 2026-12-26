"""生产计划 CRUD 仓库"""

from __future__ import annotations

from datetime import UTC, datetime

from core.logger import log
from core.sql_utils import chunked, in_placeholders


class PlanRepository:
    """生产计划表的增删改查"""

    def __init__(self, db):
        self._db = db

    # 允许通过动态更新写入的列白名单，防止任意字段名拼接进 SQL。
    ALLOWED_FIELDS = frozenset(
        {
            "product_type_id",
            "product_name",
            "blueprint_type_id",
            "runs",
            "parallels",
            "me_level",
            "te_level",
            "mat_hub",
            "sell_hub",
            "facility",
            "char_name",
            "status",
            "profit",
            "margin",
            "score",
            "material_cost",
            "created_at",
            "started_at",
            "completed_at",
            "facility_cost_mult",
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
            "assigned_blueprint_id",
            "mat_hangar_id",
            "material_short",
            "deducted_materials",
            "material_cost_snapshot",
            "solar_system_id",
            "source_mother_ids",
            "component_parent_type_id",
            "demand",
            # v13 科研作业列
            "activity",
            "decryptor_type_id",
            "success_rate",
            "research_target_level",
            "actual_output_runs",
            # v23 发明强制完成的尝试流程缺口（审计列）
            "bp_attempt_short",
            # v24 子项自制成本固化（母项删除子项后仍按自制价折算）
            "subitem_cost_snapshot",
        }
    )

    SCHEMA = """CREATE TABLE IF NOT EXISTS production_plans (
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
    );"""

    def ensure_table(self):
        with self._db.connect("user") as conn:
            for stmt in self.SCHEMA.split(";"):
                s = stmt.strip()
                if s:
                    conn.execute(s)

    def get_by_id(self, plan_id: int) -> dict | None:
        with self._db.connect("user") as conn:
            r = conn.execute("SELECT * FROM production_plans WHERE id = ?", (plan_id,)).fetchone()
            return dict(r) if r else None

    def get_bp_attempt_short(self, plan_id: int) -> int:
        try:
            with self._db.connect("user") as conn:
                row = conn.execute(
                    "SELECT COALESCE(bp_attempt_short, 0) FROM production_plans WHERE id = ?",
                    (int(plan_id),),
                ).fetchone()
            return int(row[0] or 0) if row else 0
        except Exception:
            log.debug("services/repositories/plan_repository.py:146 suppressed exception", exc_info=True)
            return 0

    def get_all_sub_plans(self) -> list[dict]:
        with self._db.connect("user") as conn:
            rows = conn.execute(
                "SELECT id, product_type_id, group_number, sub_level, component_parent_type_id, status, product_name "
                "FROM production_plans WHERE sub_level > 0"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_statuses_by_ids(self, plan_ids: list[int]) -> dict[int, str]:
        ids = [int(pid) for pid in plan_ids]
        if not ids:
            return {}
        statuses: dict[int, str] = {}
        with self._db.connect("user") as conn:
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                placeholders = ",".join("?" for _ in chunk)
                for pid, status in conn.execute(
                    f"SELECT id, status FROM production_plans WHERE id IN ({placeholders})",
                    chunk,
                ).fetchall():
                    statuses[int(pid)] = str(status or "").lower()
        return statuses

    def get_all(self, status: str | None = None) -> list[dict]:
        with self._db.connect("user") as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM production_plans WHERE status = ? ORDER BY created_at DESC, id ASC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM production_plans ORDER BY created_at DESC, id ASC").fetchall()
            return [dict(r) for r in rows]

    def find_by_group_product(self, group_number: int, product_type_id: int) -> int | None:
        """按分组号+产品查找已存在的子计划 id。"""
        with self._db.connect("user") as conn:
            r = conn.execute(
                "SELECT id FROM production_plans WHERE group_number=? AND product_type_id=? LIMIT 1",
                (group_number, product_type_id),
            ).fetchone()
            return int(r[0]) if r else None

    def save(self, plan: dict) -> int:
        with self._db.connect("user") as conn:
            now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
            c = conn.cursor()
            c.execute(
                """INSERT INTO production_plans
                   (product_type_id, product_name, blueprint_type_id, runs, parallels,
                    me_level, te_level, mat_hub, sell_hub, facility, char_name,
                    status, profit, margin, score, material_cost, created_at, materials_ready)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                (
                    plan.get("product_type_id"),
                    plan.get("product_name"),
                    plan.get("blueprint_type_id"),
                    plan.get("runs", 1),
                    plan.get("parallels", 1),
                    plan.get("me_level", 0),
                    plan.get("te_level", 0),
                    plan.get("mat_hub", "Jita"),
                    plan.get("sell_hub", "Jita"),
                    plan.get("facility", ""),
                    plan.get("char_name", ""),
                    plan.get("status", "pending"),
                    plan.get("profit", 0),
                    plan.get("margin", 0),
                    plan.get("score", 0),
                    plan.get("material_cost", 0),
                    now,
                ),
            )
            return c.lastrowid or 0

    @staticmethod
    def _allowed_fields(fields: dict) -> dict:
        return {k: v for k, v in fields.items() if k in PlanRepository.ALLOWED_FIELDS}

    def update(self, plan_id: int, **fields) -> bool:
        fields = self._allowed_fields(fields)
        if not fields:
            return False
        with self._db.connect("user") as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            vals = list(fields.values()) + [plan_id]
            cur = conn.execute(f"UPDATE production_plans SET {sets} WHERE id = ?", vals)
            return bool(cur.rowcount > 0)

    def update_many(self, plan_ids: list[int], **fields) -> int:
        """批量更新多条计划的同一组字段（列名来自内部，参数化值）。返回受影响行数。"""
        fields = self._allowed_fields(fields)
        if not plan_ids or not fields:
            return 0
        total = 0
        with self._db.connect("user") as conn:
            sets = ", ".join(f"{k} = ?" for k in fields)
            field_vals = list(fields.values())
            for batch in chunked(plan_ids):
                ph = in_placeholders(len(batch))
                cur = conn.execute(f"UPDATE production_plans SET {sets} WHERE id IN ({ph})", field_vals + batch)
                total += int(cur.rowcount)
        return total

    def update_batch(self, rows: list[tuple[int, dict]]) -> int:
        """批量异构更新：rows = [(plan_id, {field: value}), ...]，单连接单事务。返回更新行数。"""
        if not rows:
            return 0
        total = 0
        with self._db.connect("user") as conn:
            for plan_id, fields in rows:
                fields = self._allowed_fields(fields)
                if not fields:
                    continue
                sets = ", ".join(f"{k} = ?" for k in fields)
                vals = list(fields.values()) + [plan_id]
                cur = conn.execute(f"UPDATE production_plans SET {sets} WHERE id = ?", vals)
                total += int(cur.rowcount)
        return total

    def insert_child_plan(
        self,
        *,
        product_type_id: int,
        product_name: str,
        blueprint_type_id: int,
        runs: int,
        parallels: int,
        me_level: int,
        te_level: int,
        group_number: int,
        sub_level: int,
        mat_hangar_id: int | None,
        solar_system_id: int | None,
        deposit_hangar_id: int | None = None,
        source_mother_ids: str = "",
        component_parent_type_id: int | None = None,
        demand: int = 0,
        facility: str = "",
        char_name: str = "",
    ) -> int:
        """插入一条拆解子计划（含分组/层级/机库/引用式需求字段与继承的设施/角色）。"""
        with self._db.connect("user") as conn:
            cur = conn.execute(
                """
                INSERT INTO production_plans
                (product_type_id, product_name, blueprint_type_id, runs, parallels, me_level, te_level,
                 status, group_number, sub_level, mat_hangar_id, solar_system_id, deposit_hangar_id,
                 materials_ready, source_mother_ids, component_parent_type_id, demand, facility, char_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    product_type_id,
                    product_name,
                    blueprint_type_id,
                    runs,
                    parallels,
                    me_level,
                    te_level,
                    group_number,
                    sub_level,
                    mat_hangar_id,
                    solar_system_id,
                    deposit_hangar_id,
                    source_mother_ids,
                    component_parent_type_id,
                    demand,
                    facility,
                    char_name,
                ),
            )
            return int(cur.lastrowid or 0)

    # ── 部分启动拆分：余量行 ──────────────────────────────
    # 从源行复制「结构/展示/派生」列，重置「执行」列。**逐列显式列出**，
    # 不用 SELECT *：否则以后加列会静默漏写、让新列取 DEFAULT。
    _SPLIT_COPY_COLUMNS = (
        "product_type_id",
        "product_name",
        "blueprint_type_id",
        "runs",
        "me_level",
        "te_level",
        "mat_hub",
        "sell_hub",
        "facility",
        "char_name",
        "profit",
        "margin",
        "score",
        "material_cost",
        "created_at",
        "facility_cost_mult",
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
        "mat_hangar_id",
        "solar_system_id",
        "component_parent_type_id",
        "demand",
        "activity",
        "decryptor_type_id",
        "success_rate",
        "research_target_level",
        # v24：部分启动拆行时，母项的「子项成本固化」必须跟着走 —— 否则余量行重算会
        # 丢掉已固化的自制成本、回退市价，两半母项成本口径分叉。
        "subitem_cost_snapshot",
    )
    # 重置列（括号内为写死的初值）：执行态一律清空，与 cancel_plan 的口径一致
    _SPLIT_RESET = (
        ("status", "'pending'"),
        ("parallels", "?"),
        ("assigned_blueprint_id", "?"),
        ("started_at", "NULL"),
        ("completed_at", "NULL"),
        ("deposited", "0"),
        ("material_short", "''"),
        ("deducted_materials", "''"),
        ("material_cost_snapshot", "''"),
        # ⚠️ 必须置空：source_mother_ids 决定 _is_shared_child，照抄会让余量行
        # 被 group_and_sort_plans 提升进「共享组件」区
        ("source_mother_ids", "''"),
        ("actual_output_runs", "NULL"),
    )

    def insert_split_remainder(
        self,
        plan_id: int,
        *,
        parallels: int,
        assigned_blueprint_id: int | None = None,
        conn=None,
    ) -> int:
        """复制 plan_id 的结构列，生成「部分启动」的未启动余量行（pending），返回新行 id。

        与 `insert_child_plan` 不同，这里**不重建任何业务字段**（分组/需求/机库全部照抄），
        也**不调用 ensure_plan_auto_bind** —— 余量行的蓝图绑定由调用方精确迁移，
        自动绑定会多绑/抢图。`conn` 传入时复用调用方事务且不提交。
        """

        def _do(c) -> int:
            cols = [*self._SPLIT_COPY_COLUMNS, *(name for name, _ in self._SPLIT_RESET)]
            select = ", ".join(self._SPLIT_COPY_COLUMNS)
            literals = ", ".join(expr for _, expr in self._SPLIT_RESET)
            cur = c.execute(
                f"INSERT INTO production_plans ({', '.join(cols)}) "
                f"SELECT {select}, {literals} FROM production_plans WHERE id = ?",
                (parallels, assigned_blueprint_id, plan_id),
            )
            return int(cur.lastrowid or 0)

        if conn is not None:
            return _do(conn)
        with self._db.connect("user") as conn:
            return _do(conn)

    def _snapshot_child_costs_before_delete(self, plan_ids: list[int]) -> None:
        """删除前把「子项自制成本」固化到引用它的母项（审计 03-11）。

        UI 手动删行是子项行消失的一条主路径：不固化的话，母项重算拿不到子项制造价 →
        回退买入市价，成本偏高、利润被吃掉。**失败不阻断删除**（记日志跳过）。
        """
        ids = [int(pid) for pid in plan_ids if pid]
        if not ids:
            return
        try:
            from services.industry.plan_execution import snapshot_subitem_costs

            children = []
            with self._db.connect("user") as conn:
                for batch in chunked(ids):
                    ph = in_placeholders(len(batch))
                    cur = conn.execute(f"SELECT * FROM production_plans WHERE id IN ({ph})", batch)
                    cols = [d[0] for d in cur.description]
                    for row in cur.fetchall():
                        row_dict = dict(zip(cols, row, strict=False))
                        if row_dict.get("sub_level", 0):
                            children.append(row_dict)
            if children:
                snapshot_subitem_costs(children)
        except Exception:
            log.exception("删除计划前固化子项成本失败（跳过，不阻断删除） ids=%s", ids)

    def delete_many(self, plan_ids: list[int]) -> int:
        """批量删除计划并同步清理蓝图绑定关联表。返回删除行数。"""
        if not plan_ids:
            return 0
        ids = list(plan_ids)
        self._snapshot_child_costs_before_delete(ids)
        total = 0
        with self._db.connect("user") as conn:
            has_bindings = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_blueprint_bindings'"
            ).fetchone()
            for batch in chunked(ids):
                ph = in_placeholders(len(batch))
                if has_bindings:
                    conn.execute(f"DELETE FROM plan_blueprint_bindings WHERE plan_id IN ({ph})", batch)
                cur = conn.execute(f"DELETE FROM production_plans WHERE id IN ({ph})", batch)
                total += int(cur.rowcount)
        return total

    def delete(self, plan_id: int) -> bool:
        self._snapshot_child_costs_before_delete([plan_id])
        with self._db.connect("user") as conn:
            # 清理蓝图绑定关联表（若表存在），避免孤儿占用
            has_bindings = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_blueprint_bindings'"
            ).fetchone()
            if has_bindings:
                conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id = ?", (plan_id,))
            cur = conn.execute("DELETE FROM production_plans WHERE id = ?", (plan_id,))
            return bool(cur.rowcount > 0)
