"""蓝图绑定管理、覆盖线数校验、BPC 消耗拆分、自动绑定与重同步。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_LOCKED_STATUSES, PLAN_TERMINAL_STATUSES
from core.logger import log
from core.sql_utils import chunked, in_placeholders


def _container():
    from services.industry import plan_execution

    return plan_execution._container()


def _placeholders(values: tuple[str, ...]) -> str:
    """状态集合 → 参数化 `IN (...)` 占位串。值必须继续作为参数传入，禁止拼进 SQL。"""
    return ",".join("?" for _ in values)


def move_bindings(conn, from_plan_id: int, to_plan_id: int, blueprint_ids: list[int]) -> int:
    """把蓝图绑定关系从一条计划**挪到**另一条（不是复制）。

    不走 `bind_blueprints`：那条路径对「被其它活跃计划占用的非 BPO」整批拒绝，
    且只返回 False 不抛异常 —— 而余量行正是活跃计划，用它必然静默失败。
    必须「移动」而非「复制」：复制会让同一张 BPC 同时挂在两条活跃计划上，
    破坏「一张 BPC 只服务一条产线」的不变式，下线时会双倍消耗流程。
    """
    if not blueprint_ids:
        return 0
    ph = ",".join("?" * len(blueprint_ids))
    cur = conn.execute(
        f"UPDATE plan_blueprint_bindings SET plan_id=? WHERE plan_id=? AND blueprint_id IN ({ph})",
        [to_plan_id, from_plan_id, *blueprint_ids],
    )
    return int(cur.rowcount)


def existing_blueprint_ids(conn, bp_ids: list[int]) -> set[int]:
    """过滤出确实存在于 `user_blueprints` 的绑定 id。

    逐线计算只认存在的蓝图（`plan_service._line_levels` 的 `b in bp_level`），
    切分绑定前必须用同一口径，否则悬空绑定会让「前 N 条」与实际参与计算的线错位。
    """
    if not bp_ids:
        return set()
    ph = ",".join("?" * len(bp_ids))
    return {int(r[0]) for r in conn.execute(f"SELECT id FROM user_blueprints WHERE id IN ({ph})", list(bp_ids))}


def bind_blueprint(plan_id: int, blueprint_id: int) -> bool:
    """把一张库存蓝图绑定到计划（单条产线）。BPC 已被其他活跃计划占用时拒绝；BPO 可共享。"""
    return bind_blueprints(plan_id, [blueprint_id])


def bind_blueprints(
    plan_id: int,
    blueprint_ids: list[int],
    *,
    runs_by_bp: dict[int, int] | None = None,
    conn: Any = None,
) -> bool:
    """全量替换绑定：一条产线一张蓝图。

    勾选集即最终绑定集（先清空 plan_id 全部关联行再写入），避免换绑残留旧行：
    任一张仍是 UBP 的被其他活跃计划占用 → 拒绝整批（原绑定不动）。
    runs_used 默认取该计划 runs；传入 runs_by_bp 时允许每张蓝图记录独立分配流程数。
    绑定成功后把首个蓝图镜像到单列 assigned_blueprint_id（兼容旧单列口径消费方）。
    """
    if not plan_id:
        return False
    import sqlite3
    from contextlib import nullcontext

    tx_ctx = nullcontext(conn) if conn is not None else _container().db.write_transaction("user")
    with tx_ctx as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        if prow is None:
            return False
        runs = max(int(prow[0]), 1)
        parallels = max(int(prow[1]), 1)
        activity = str(prow[2] or "manufacturing")
        max_lines = binding_line_need(activity, parallels)
        bp_meta: dict[int, tuple[int, bool]] = {}
        unique_bp_ids = list(dict.fromkeys(blueprint_ids))
        for batch in chunked(unique_bp_ids):
            ph = in_placeholders(len(batch))
            for bid, qty, is_bpo in conn.execute(
                f"SELECT id, COALESCE(quantity, 1), is_bpo FROM user_blueprints WHERE id IN ({ph})",
                batch,
            ).fetchall():
                bp_meta[int(bid)] = (int(qty or 1), bool(is_bpo))
        kept_ids: list[int] = []
        used_cap = 0
        for bp_id in blueprint_ids:
            if used_cap >= max_lines:
                log.warning("绑定蓝图总产能超过需求产线 %d 条，截断多余蓝图", max_lines)
                break
            meta = bp_meta.get(int(bp_id))
            bp_cap = blueprint_line_capacity(meta[0]) if meta is not None else 1
            kept_ids.append(bp_id)
            used_cap += bp_cap
        blueprint_ids = kept_ids
        bpc_ids = list(
            dict.fromkeys(bp_id for bp_id in blueprint_ids if int(bp_id) in bp_meta and not bp_meta[int(bp_id)][1])
        )
        if bpc_ids:
            term_ph = _placeholders(PLAN_TERMINAL_STATUSES)
            for batch in chunked(bpc_ids):
                ph = in_placeholders(len(batch))
                cur = conn.execute(
                    "SELECT COUNT(*) FROM plan_blueprint_bindings b "
                    "JOIN production_plans pp ON pp.id=b.plan_id "
                    f"WHERE b.blueprint_id IN ({ph}) AND b.plan_id<>? "
                    f"AND pp.status NOT IN ({term_ph})",
                    (*batch, plan_id, *PLAN_TERMINAL_STATUSES),
                )
                if cur.fetchone()[0] > 0:
                    return False
        try:
            conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
            for bp_id in blueprint_ids:
                per_bp_runs = max(1, int(runs_by_bp.get(int(bp_id), runs))) if runs_by_bp else runs
                conn.execute(
                    "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                    (plan_id, bp_id, per_bp_runs),
                )
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            log.debug("旧库无 plan_blueprint_bindings 表，仅写单列", exc_info=True)
        first = blueprint_ids[0] if blueprint_ids else None
        conn.execute("UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?", (first, plan_id))
    return True


def bind_blueprints_many(bindings: list[tuple[int, list[int]]]) -> bool:
    """批量全量替换绑定多计划（一次连接/事务）。

    bindings: [(plan_id, [blueprint_id, ...]), ...]。被其他活跃计划占用的 BPC → 该计划整体跳过。
    """
    if not bindings:
        return False
    ok = True
    import sqlite3

    with _container().db.write_transaction("user") as conn:
        for plan_id, bp_ids in bindings:
            if not plan_id or not bp_ids:
                ok = False
                continue
            prow = conn.execute(
                "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
                "FROM production_plans WHERE id=?",
                (plan_id,),
            ).fetchone()
            if prow is None:
                ok = False
                continue
            runs = max(int(prow[0]), 1)
            parallels = max(int(prow[1]), 1)
            activity = str(prow[2] or "manufacturing")
            max_lines = binding_line_need(activity, parallels)
            kept_ids: list[int] = []
            used_cap = 0
            for bp_id in bp_ids:
                if used_cap >= max_lines:
                    break
                qrow = conn.execute("SELECT COALESCE(quantity, 1) FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
                bp_cap = blueprint_line_capacity(int(qrow[0] or 1)) if qrow else 1
                kept_ids.append(bp_id)
                used_cap += bp_cap
            bp_ids = kept_ids
            bad = False
            for bp_id in bp_ids:
                brow = conn.execute("SELECT is_bpo FROM user_blueprints WHERE id=?", (bp_id,)).fetchone()
                if brow is None or brow[0]:
                    continue
                cur = conn.execute(
                    "SELECT COUNT(*) FROM plan_blueprint_bindings b "
                    "JOIN production_plans pp ON pp.id=b.plan_id "
                    f"WHERE b.blueprint_id=? AND b.plan_id<>? "
                    f"AND pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})",
                    (bp_id, plan_id, *PLAN_TERMINAL_STATUSES),
                )
                if cur.fetchone()[0] > 0:
                    bad = True
                    break
            if bad:
                ok = False
                continue
            try:
                conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
                for bp_id in bp_ids:
                    conn.execute(
                        "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                        (plan_id, bp_id, runs),
                    )
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                log.debug("旧库无关联表，仅写单列", exc_info=True)
            conn.execute("UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?", (bp_ids[0], plan_id))
    return ok


def get_plan_binding_state(plan_id: int) -> dict:
    """返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

    `need` 按活动算（`binding_line_need`）：制造/反应/发明 = 并行条数；
    拷贝/研究 = 1（`parallels` 对拷贝是**产出份数**，不是产线数 —— 当成产线数会误报
    「还差 N 张 BPO」并卡住启动，见 03-6）。
    供 UI（蓝图列差几张显示/选择弹窗）与启动校验共用；关联表缺失时回退旧单值列。
    """
    with _container().db.connect("user") as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1) FROM production_plans WHERE id=?", (plan_id,)
        ).fetchone()
        runs = max(int(prow[0]), 1) if prow else 1
        parallels = max(int(prow[1]), 1) if prow else 1
        activity = _plan_activity(conn, plan_id)
        runs_map: dict[int, int] = {}
        try:
            rows = conn.execute(
                "SELECT blueprint_id, COALESCE(runs_used, ?) FROM plan_blueprint_bindings WHERE plan_id=? ORDER BY blueprint_id",
                (runs, plan_id),
            ).fetchall()
            bound = [int(r[0]) for r in rows]
            runs_map = {int(r[0]): max(1, int(r[1] or runs)) for r in rows}
        except Exception:
            log.debug("旧库无关联表，回退单值列", exc_info=True)
            row = conn.execute("SELECT assigned_blueprint_id FROM production_plans WHERE id=?", (plan_id,)).fetchone()
            bound = [int(row[0])] if row and row[0] else []
            if bound:
                runs_map[bound[0]] = runs
        cov = evaluate_binding_coverage(conn, bound, parallels, runs, activity=activity, runs_map=runs_map)
    return {
        "bound": bound,
        "runs_map": runs_map,
        "total_bound_runs": cov["total_bound_runs"],
        "total_runs_needed": cov["total_runs_needed"],
        "missing_runs": cov["missing_runs"],
        "has_bpo": cov["has_bpo"],
        "ready": cov["ready"],
        "need": cov["need"],
        "runs": runs,
        "capacity": cov["capacity"],
        "activity": activity,
    }


def get_plan_runs_map(conn, plan_id: int, default_runs: int = 1) -> dict[int, int]:
    """返回计划绑定的每张蓝图独立分配流程数 `{blueprint_id: runs_used}`；表缺失时返回空字典。"""
    if not plan_id:
        return {}
    fallback = max(1, int(default_runs or 1))
    try:
        rows = conn.execute(
            "SELECT blueprint_id, COALESCE(runs_used, ?) FROM plan_blueprint_bindings WHERE plan_id=?",
            (fallback, int(plan_id)),
        ).fetchall()
        return {int(r[0]): max(1, int(r[1] or fallback)) for r in rows}
    except Exception:
        log.debug("读取计划 %s 蓝图 runs_used 失败，返回空字典", plan_id, exc_info=True)
        return {}


def get_plan_blueprints(plan_id: int, *, conn=None) -> list[int]:
    """返回计划绑定的库存蓝图 id 列表（关联表；无关联表时回退旧单值列）。

    在已有事务/SAVEPOINT 内调用时应传入 `conn`，避免另开连接读不到未提交写入或触发自锁。
    """

    def _query(c) -> list[int]:
        try:
            rows = c.execute("SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,)).fetchall()
            if rows:
                return [r[0] for r in rows]
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        row = c.execute("SELECT assigned_blueprint_id FROM production_plans WHERE id=?", (plan_id,)).fetchone()
        return [row[0]] if row and row[0] else []

    if conn is not None:
        return _query(conn)
    with _container().db.connect("user") as c:
        return _query(c)


def _clear_plan_bindings(conn, plan_id: int) -> None:
    """清空计划的多蓝图绑定关联行（兼容旧库无关联表）。"""
    try:
        conn.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
    except Exception:
        log.debug("旧库无 plan_blueprint_bindings 表，跳过清空 plan=%s", plan_id, exc_info=True)


def release_blueprint(plan_id: int) -> bool:
    """计划取消/删除/回退时释放占用（清空关联表与旧单值列）。

    应用层模型：绑定不消耗流程，完成后才消耗——取消/回退只释放绑定、BPC 流程原样回到库存可再绑
    （与游戏"启动即扣流程"不同，提示文案需写明；已启动产线若确已在游戏中开造，须按游戏侧流程消耗为准）。
    """
    if not plan_id:
        return False
    with _container().db.connect("user") as conn:
        _clear_plan_bindings(conn, plan_id)
        conn.execute("UPDATE production_plans SET assigned_blueprint_id=NULL WHERE id=?", (plan_id,))
    return True


def get_occupied_blueprint_ids(db=None, *, exclude_plan_id: int | None = None) -> set[int]:
    """返回被活跃计划（非 completed/done）占用的 user_blueprints.id 集合。

    兼容多蓝图关联表（plan_blueprint_bindings）与旧单值列（assigned_blueprint_id）。
    exclude_plan_id: 传入计划 id 时排除其自身占用（查询本计划可选项时不把自己算作已占用）。
    """
    db_mgr = db or _container().db
    occupied: set[int] = set()
    with db_mgr.connect("user") as conn:
        try:
            rows = conn.execute(
                "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id=b.plan_id "
                f"WHERE pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
                + (" AND b.plan_id<>?" if exclude_plan_id is not None else ""),
                (*(PLAN_TERMINAL_STATUSES), *((exclude_plan_id,) if exclude_plan_id is not None else ())),
            ).fetchall()
            occupied = {r[0] for r in rows}
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        try:
            rows = conn.execute(
                "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
                f"WHERE assigned_blueprint_id IS NOT NULL AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
                + (" AND id<>?" if exclude_plan_id is not None else ""),
                (*(PLAN_TERMINAL_STATUSES), *((exclude_plan_id,) if exclude_plan_id is not None else ())),
            ).fetchall()
            occupied.update(r[0] for r in rows if r[0] is not None)
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单值列占用", exc_info=True)
    return occupied


def get_running_occupied_blueprint_ids(db=None) -> set[int]:
    """返回被已运行或待下线产线（in_progress/running/ready）占用的 user_blueprints.id 集合。"""
    db_mgr = db or _container().db
    occupied: set[int] = set()
    ph = _placeholders(PLAN_LOCKED_STATUSES)
    with db_mgr.connect("user") as conn:
        try:
            rows = conn.execute(
                "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id=b.plan_id "
                f"WHERE pp.status IN ({ph})",
                PLAN_LOCKED_STATUSES,
            ).fetchall()
            occupied = {r[0] for r in rows}
        except Exception:
            log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
        try:
            rows = conn.execute(
                "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
                f"WHERE assigned_blueprint_id IS NOT NULL AND status IN ({ph})",
                PLAN_LOCKED_STATUSES,
            ).fetchall()
            occupied.update(r[0] for r in rows if r[0] is not None)
        except Exception:
            log.debug("旧库无 production_plans 表，跳过单值列占用", exc_info=True)
    return occupied


def find_available_blueprints(conn, blueprint_type_id: int) -> list[dict]:
    """按蓝图类型列出库存蓝图（含占用标注/可用流程）。

    conn 需 ATTACH user/bp/ref。available_runs: BPO=INF，BPC=quantity×runs。
    """
    occupied = _occupied_ids(conn)
    rows = conn.execute(
        """
        SELECT ub.id, ub.hangar_id, ub.is_bpo, ub.me_level, ub.te_level,
               ub.runs, ub.quantity, ub.notes, h.name
        FROM user_blueprints ub
        LEFT JOIN hangars h ON ub.hangar_id = h.id
        WHERE ub.blueprint_type_id = ?
        ORDER BY ub.is_bpo DESC, ub.me_level DESC, ub.te_level DESC
        """,
        (blueprint_type_id,),
    ).fetchall()
    result = []
    for r in rows:
        is_bpo = bool(r[2])
        result.append(
            {
                "id": r[0],
                "hangar_id": r[1],
                "is_bpo": is_bpo,
                "me_level": r[3],
                "te_level": r[4],
                "runs": r[5],
                "quantity": r[6],
                "notes": r[7],
                "hangar_name": r[8] or "",
                "available_runs": float("inf") if is_bpo else max(0, int(r[6] or 0) * int(r[5] or 0)),
                "occupied": r[0] in occupied,
            }
        )
    return result


def _occupied_ids(conn, *, exclude_plan_id: int | None = None) -> set[int]:
    """连接内查询占用蓝图 id 集合（兼容关联表与旧单值列）。"""
    occupied: set[int] = set()
    excluded = (exclude_plan_id,) if exclude_plan_id is not None else ()
    try:
        rows = conn.execute(
            "SELECT DISTINCT b.blueprint_id FROM plan_blueprint_bindings b "
            "JOIN production_plans pp ON pp.id=b.plan_id "
            f"WHERE pp.status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
            + (" AND b.plan_id<>?" if exclude_plan_id is not None else ""),
            (*PLAN_TERMINAL_STATUSES, *excluded),
        ).fetchall()
        occupied = {r[0] for r in rows}
    except Exception:
        log.debug("旧库无 plan_blueprint_bindings 表，回退单值列", exc_info=True)
    rows = conn.execute(
        "SELECT DISTINCT assigned_blueprint_id FROM production_plans "
        f"WHERE assigned_blueprint_id IS NOT NULL AND status NOT IN ({_placeholders(PLAN_TERMINAL_STATUSES)})"
        + (" AND id<>?" if exclude_plan_id is not None else ""),
        (*PLAN_TERMINAL_STATUSES, *excluded),
    ).fetchall()
    occupied.update(r[0] for r in rows)
    return occupied


from services.industry.plan_bp_binding_analysis import (  # noqa: E402, F401
    _binding_hangar_mismatch,
    _binding_line_capacity,
    _binding_shortfall,
    _blueprint_kind_violation,
    _bp_available_runs,
    _bp_per_copy_runs,
    _plan_activity,
    binding_line_need,
    binding_shortfall,
    blueprint_line_capacity,
    evaluate_binding_coverage,
    misplaced_bound_blueprints,
    plan_blueprint_ready,
)
from services.industry.plan_bp_binding_autobind import (  # noqa: E402, F401
    _auto_bind_blueprints,
    _available_blueprint_options,
    _blueprint_capable,
    _load_plan_binding_context,
    _split_bpc_consumption,
    consume_bpc_runs,
    ensure_plan_auto_bind,
    resync_plan_bindings,
)
