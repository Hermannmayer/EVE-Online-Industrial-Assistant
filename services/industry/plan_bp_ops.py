"""计划蓝图绑定基础读写与占位符叶模块（消除 plan_bp_binding 三模块互导环）。"""

from __future__ import annotations

from core.constants import PLAN_TERMINAL_STATUSES
from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders


def _container():
    return get_container()


def _placeholders(values: tuple[str, ...]) -> str:
    """状态集合 → 参数化 `IN (...)` 占位串。"""
    return ",".join("?" for _ in values)


def blueprint_line_capacity(quantity: int | None) -> int:
    """一条蓝图记录能覆盖几条并行产线 = 该行份数（quantity）。"""
    return max(0, int(quantity or 0))


def binding_line_need(activity: str | None, parallels: int) -> int:
    """返回某活动需要绑定的蓝图线数（BPO 独占规则固定 1 条）。"""
    from services.industry.plan_job_kinds import RULE_BPO_ONLY, input_blueprint_rule

    if input_blueprint_rule(activity) == RULE_BPO_ONLY:
        return 1
    return max(int(parallels or 1), 1)


def get_plan_blueprints(plan_id: int, *, conn=None) -> list[int]:
    """读取计划绑定的全部蓝图 ID（按 blueprint_id 排序）。"""
    if not plan_id:
        return []
    try:
        if conn is not None:
            rows = conn.execute(
                "SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = ? ORDER BY blueprint_id",
                (int(plan_id),),
            ).fetchall()
            return [int(r[0]) for r in rows]
        with get_container().db.connect("user") as owned:
            rows = owned.execute(
                "SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = ? ORDER BY blueprint_id",
                (int(plan_id),),
            ).fetchall()
            return [int(r[0]) for r in rows]
    except Exception:
        log.debug("读取 plan_blueprint_bindings 失败 plan_id=%s", plan_id, exc_info=True)
        return []


def get_plan_binding_state(plan_id: int) -> dict:
    """返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

    `need` 按活动算（`binding_line_need`）：制造/反应/发明 = 并行条数；
    拷贝/研究 = 1（`parallels` 对拷贝是**产出份数**，不是产线数 —— 当成产线数会误报
    「还差 N 张 BPO」并卡住启动，见 03-6）。
    供 UI（蓝图列差几张显示/选择弹窗）与启动校验共用；关联表缺失时回退旧单值列。
    """
    from services.industry.plan_bp_binding_analysis import evaluate_binding_coverage

    with _container().db.connect("user") as conn:
        prow = conn.execute(
            "SELECT COALESCE(runs,1), COALESCE(parallels,1), COALESCE(activity,'manufacturing') "
            "FROM production_plans WHERE id=?",
            (plan_id,),
        ).fetchone()
        runs = max(int(prow[0]), 1) if prow else 1
        parallels = max(int(prow[1]), 1) if prow else 1
        activity = str(prow[2] or "manufacturing") if prow else "manufacturing"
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


def find_available_blueprints(conn, blueprint_type_id: int) -> list[dict]:
    """按蓝图类型列出库存蓝图（含占用标注/可用流程）。"""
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


def bind_blueprints(
    plan_id: int,
    blueprint_ids: list[int],
    *,
    runs_by_bp: dict[int, int] | None = None,
    conn=None,
) -> bool:
    """全量替换绑定：一条产线一张蓝图。"""
    if not plan_id:
        return False
    import sqlite3
    from contextlib import nullcontext

    tx_ctx = nullcontext(conn) if conn is not None else get_container().db.write_transaction("user")
    with tx_ctx as c:
        prow = c.execute(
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
            for bid, qty, is_bpo in c.execute(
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
                cur = c.execute(
                    "SELECT COUNT(*) FROM plan_blueprint_bindings b "
                    "JOIN production_plans pp ON pp.id=b.plan_id "
                    f"WHERE b.blueprint_id IN ({ph}) AND b.plan_id<>? "
                    f"AND pp.status NOT IN ({term_ph})",
                    (*batch, plan_id, *PLAN_TERMINAL_STATUSES),
                )
                if cur.fetchone()[0] > 0:
                    return False
        try:
            c.execute("DELETE FROM plan_blueprint_bindings WHERE plan_id=?", (plan_id,))
            for bp_id in blueprint_ids:
                per_bp_runs = max(1, int(runs_by_bp.get(int(bp_id), runs))) if runs_by_bp else runs
                c.execute(
                    "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
                    (plan_id, bp_id, per_bp_runs),
                )
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            log.debug("旧库无 plan_blueprint_bindings 表，仅写单列", exc_info=True)
        first = blueprint_ids[0] if blueprint_ids else None
        c.execute("UPDATE production_plans SET assigned_blueprint_id=? WHERE id=?", (first, plan_id))
    return True


__all__ = [
    "_container",
    "_occupied_ids",
    "_placeholders",
    "bind_blueprints",
    "binding_line_need",
    "blueprint_line_capacity",
    "find_available_blueprints",
    "get_plan_binding_state",
    "get_plan_blueprints",
]
