"""蓝图绑定管理、覆盖线数校验、BPC 消耗拆分、自动绑定与重同步。"""

from __future__ import annotations

from core.constants import PLAN_LOCKED_STATUSES, PLAN_TERMINAL_STATUSES
from core.logger import log
from services.industry.plan_bp_binding_analysis import (
    get_plan_binding_state as get_plan_binding_state,
)
from services.industry.plan_bp_ops import (
    _container,
    _placeholders,
    bind_blueprints,
)
from services.industry.plan_bp_ops import (
    _occupied_ids as _occupied_ids,
)
from services.industry.plan_bp_ops import (
    binding_line_need as binding_line_need,
)
from services.industry.plan_bp_ops import (
    blueprint_line_capacity as blueprint_line_capacity,
)
from services.industry.plan_bp_ops import (
    find_available_blueprints as find_available_blueprints,
)
from services.industry.plan_bp_ops import (
    get_plan_blueprints as get_plan_blueprints,
)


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


def bind_blueprints_many(bindings: list[tuple[int, list[int]]]) -> bool:
    """批量全量替换绑定多计划（一次连接/事务，复用批量化 bind_blueprints 消除 N+1）。

    bindings: [(plan_id, [blueprint_id, ...]), ...]。被其他活跃计划占用的 BPC → 该计划整体跳过。
    """
    if not bindings:
        return False
    ok = True
    with _container().db.write_transaction("user") as conn:
        for plan_id, bp_ids in bindings:
            if not plan_id or not bp_ids:
                ok = False
                continue
            if not bind_blueprints(plan_id, bp_ids, conn=conn):
                ok = False
    return ok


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


from services.industry.plan_bp_binding_analysis import (  # noqa: E402, F401
    _binding_hangar_mismatch,
    _binding_line_capacity,
    _binding_shortfall,
    _blueprint_kind_violation,
    _bp_available_runs,
    _bp_per_copy_runs,
    _plan_activity,
    binding_shortfall,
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
